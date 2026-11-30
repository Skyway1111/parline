"""Relative Scaling Curves & Gold-Par Engine (Pro Play, 10m -> 40m).

Scaling is strictly relative to the opposing 5-champion composition: a mediocre
scaling draft is a late-game time bomb against an early-game snowball draft, and
an underdog on a ticking clock against a hyper-scaling wall.

For every checkpoint ``t in (10, 15, 20, 25, 30, 35)`` minutes, we identify the
exact Elo-deconfounded, strictly antisymmetric scaling surface:

    logit P(Win | Draft, GD(t), Elo) = s_t(Draft) + beta_t * GD(t) + gamma_t * Elo + b_t

Setting ``Elo = 0`` (equal-skill teams) yields:
  - **Even-Gold Relative Win Curve**: ``W_even(t) = sigmoid(s_t(Draft))``
  - **Gold Par Curve**: ``Par(t) = -s_t(Draft) / beta_t`` (exact gold Blue needs at
    minute ``t`` to be 50/50 even; negative ``Par(25) = -4,500g`` means Blue can be
    down 4.5k gold at 25m and still be 50/50 to win!)
  - **Par Tax**: ``(Par(25) - Par(10)) / 15`` in gold/minute bled while the game stays flat
  - **Expected Gold & Par Arbitrage**: ``E[GD(t) | Draft] - Par(t)``
  - **Live Par-Adjusted Scoreboard**: ``GD_true(t) = GD_actual(t) - Par(t)``

Combines three explicit, additive-in-logit components:
  1. First-principles 5v5 coupled + spatial Lanchester physics (works zero-shot on new/rare champs
     and captures armor/MR/shred/frontline/range 5v5 interactions beyond additive champ sums)
  2. Hierarchical empirical-Bayes per-(champion, role) Pro Par residuals
  3. Walk-forward time-aware meta features (separating structural scaling from live-patch strength)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from parline.roles import ROLE_ORDER
from parline.engine.meta_dynamics import META_FEATURE_DIM
from parline.engine.spatial_fight import (
    SPATIAL_FIGHT_DIM,
    build_early_physics_table,
    spatial_fight_features,
)

GOLD_CHECKPOINTS: tuple[int, ...] = (10, 15, 20, 25)
SURVIVAL_CHECKPOINTS: tuple[int, ...] = (30, 35)
ALL_CURVE_MINUTES: tuple[int, ...] = (10, 15, 20, 25, 30, 35, 40)

_SLOT_ROLES = np.array([0, 1, 2, 3, 4, 0, 1, 2, 3, 4], dtype=np.int64)


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def coupled_5v5_scaling_features(wp: np.ndarray) -> np.ndarray:
    """Pure-NumPy strictly antisymmetric 5v5 coupled combat & scaling interaction kernel.

    Parameters
    ----------
    wp:
        ``(B, 10, 31)`` per-slot world-physics array (Blue 0..4, Red 5..9) following the
        canonical 31-channel ``WORLD_PHYSICS_CHANNELS`` layout.

    Returns
    -------
    ``(B, 16)`` strictly antisymmetric 5v5 interaction features (armor/MR mitigation with
    cross-ally shred & reactive itemization, frontline vs backline Lanchester ratios at
    k1 & k3, relative k3-k1 scaling slope, range vs engage, waveclear, and low-econ utility).
    """
    b_side, r_side = wp[:, :5, :], wp[:, 5:, :]

    def _side_eval(att: np.ndarray, dfn: np.ndarray) -> np.ndarray:
        eps = 1e-4
        # Indices in WORLD_PHYSICS_CHANNELS:
        # k1: 0=phys, 1=mag, 2=true, 3=hp, 4=arm, 5=mr, 6=cc, 7=sust
        # k3: 8=phys, 9=mag, 10=true, 11=hp, 12=arm, 13=mr, 14=pen, 15=cc, 16=sust
        # static: 17=shred_arm_p, 18=shred_arm_f, 19=shred_mr_p, 20=shred_mr_f,
        #         21=range, 22=wc, 23=engage, 24=base_val, 25=gold_sens, 26=lvl_sens, 27=low_econ
        # 1. k1 teamfight Lanchester ratio (early ~12m)
        arm1 = np.maximum(dfn[..., 4], 10.0)
        mr1 = np.maximum(dfn[..., 5], 10.0)
        def_arm1 = arm1.mean(axis=1, keepdims=True)
        def_mr1 = mr1.mean(axis=1, keepdims=True)
        mit_dps1 = (
            att[..., 0] * (100.0 / (100.0 + def_arm1))
            + att[..., 1] * (100.0 / (100.0 + def_mr1))
            + att[..., 2]
        ).sum(axis=1)
        ehp1 = (dfn[..., 3] * (1.0 + 0.005 * (arm1 + mr1))).sum(axis=1)
        tf_k1 = np.log((mit_dps1 + eps) / (ehp1 + eps))

        # 2. k3 teamfight with cross-ally armor/MR shred & enemy reactive resistance stacking!
        shred_ap = np.clip(att[..., 17].max(axis=1, keepdims=True), 0.0, 0.45)
        shred_af = np.clip(att[..., 18].max(axis=1, keepdims=True), 0.0, 40.0)
        shred_mp = np.clip(att[..., 19].max(axis=1, keepdims=True), 0.0, 0.45)
        shred_mf = np.clip(att[..., 20].max(axis=1, keepdims=True), 0.0, 40.0)

        # Reactive armor/MR bonus when attacker damage is lopsided (e.g., full-AD into tanks!)
        raw_p3 = att[..., 8].sum(axis=1, keepdims=True)
        raw_m3 = att[..., 9].sum(axis=1, keepdims=True)
        tot_pm = raw_p3 + raw_m3 + eps
        phys_share = raw_p3 / tot_pm
        mag_share = raw_m3 / tot_pm
        react_arm = np.clip((phys_share - 0.55) / 0.35, 0.0, 1.0) * 65.0
        react_mr = np.clip((mag_share - 0.55) / 0.35, 0.0, 1.0) * 55.0

        arm3_base = np.maximum(dfn[..., 12], 15.0)
        mr3_base = np.maximum(dfn[..., 13], 15.0)
        # Frontline = top-2 highest-HP defenders
        hp3 = dfn[..., 11]
        front_idx = np.argsort(hp3, axis=1)[:, -2:]
        b_idx = np.arange(wp.shape[0])[:, None]
        front_arm = arm3_base[b_idx, front_idx].mean(axis=1, keepdims=True)
        front_mr = mr3_base[b_idx, front_idx].mean(axis=1, keepdims=True)
        front_hp = hp3[b_idx, front_idx].sum(axis=1)

        eff_arm_all = np.maximum(0.0, (arm3_base.mean(axis=1, keepdims=True) + react_arm) * (1.0 - shred_ap) * (1.0 - att[..., 14]) - shred_af)
        eff_mr_all = np.maximum(0.0, (mr3_base.mean(axis=1, keepdims=True) + react_mr) * (1.0 - shred_mp) - shred_mf)
        eff_arm_front = np.maximum(0.0, (front_arm + react_arm) * (1.0 - shred_ap) * (1.0 - att[..., 14]) - shred_af)
        eff_mr_front = np.maximum(0.0, (front_mr + react_mr) * (1.0 - shred_mp) - shred_mf)

        dps3_all = (
            att[..., 8] * (100.0 / (100.0 + eff_arm_all))
            + att[..., 9] * (100.0 / (100.0 + eff_mr_all))
            + att[..., 10]
        ).sum(axis=1)
        dps3_front = (
            att[..., 8] * (100.0 / (100.0 + eff_arm_front))
            + att[..., 9] * (100.0 / (100.0 + eff_mr_front))
            + att[..., 10]
        ).sum(axis=1)
        dps3_noshred = (
            att[..., 8] * (100.0 / (100.0 + front_arm + react_arm))
            + att[..., 9] * (100.0 / (100.0 + front_mr + react_mr))
            + att[..., 10]
        ).sum(axis=1)

        ehp3_all = (hp3 * (1.0 + 0.005 * (arm3_base + mr3_base))).sum(axis=1)
        tf_k3_all = np.log((dps3_all + eps) / (ehp3_all + eps))
        tf_k3_front = np.log((dps3_front + eps) / (front_hp + eps))
        tf_shred_gain = np.log((dps3_front + eps) / (dps3_noshred + eps))
        # Reactive penalty suffered by lopsided damage profiles vs enemy armor/MR
        phys_vs_arm = (phys_share[:, 0] * (front_arm[:, 0] / 120.0))
        mag_vs_mr = (mag_share[:, 0] * (front_mr[:, 0] / 90.0))
        scaling_slope = tf_k3_all - tf_k1

        # 3. Role-specific 1v1 / 2v2 & macro scaling structure
        top_k1 = np.log((att[:, 0, 0] + att[:, 0, 1] + att[:, 0, 2] + eps) / (dfn[:, 0, 3] + eps))
        top_k3 = np.log((att[:, 0, 8] + att[:, 0, 9] + att[:, 0, 10] + eps) / (dfn[:, 0, 11] + eps))
        bot_k1 = np.log((att[:, 3:5, :3].sum(axis=(1, 2)) + eps) / (dfn[:, 3:5, 3].sum(axis=1) + eps))
        bot_k3 = np.log((att[:, 3:5, 8:11].sum(axis=(1, 2)) + eps) / (dfn[:, 3:5, 11].sum(axis=1) + eps))
        range_vs_eng = att[..., 21].mean(axis=1) - dfn[..., 23].mean(axis=1)
        team_cc_k3 = att[..., 15].sum(axis=1)
        team_sust_k3 = att[..., 16].sum(axis=1)
        team_wc = att[..., 22].sum(axis=1)
        gold_sens = att[..., 25].mean(axis=1)
        low_econ_sup = att[:, 4, 27]

        return np.stack(
            [
                tf_k1,
                tf_k3_all,
                tf_k3_front,
                tf_shred_gain,
                phys_vs_arm,
                mag_vs_mr,
                scaling_slope,
                top_k1,
                top_k3,
                bot_k1,
                bot_k3,
                range_vs_eng,
                team_cc_k3,
                team_sust_k3,
                team_wc,
                gold_sens + 0.5 * low_econ_sup,
            ],
            axis=-1,
        ).astype(np.float32)

    return _side_eval(b_side, r_side) - _side_eval(r_side, b_side)


@dataclass
class RelativeScalingCurve:
    """Complete relative scaling & Gold-Par analysis for a 5v5 draft (Blue vs Red)."""

    blue: tuple[str, ...]
    red: tuple[str, ...]
    # Time curves keyed by minute: 10, 15, 20, 25, 30, 35, 40
    even_gold_win_pct: dict[int, float]
    gold_par: dict[int, float]          # Gold lead Blue NEEDS at minute t for 50/50 (negative = Blue can be DOWN gold!)
    expected_gold: dict[int, float]     # Projected Blue GD(t) for equal-skill teams (10, 15, 20, 25m)
    par_arbitrage: dict[int, float]     # expected_gold[t] - gold_par[t] (+ = beating schedule!)
    par_tax_g_per_min: float            # (Par(25) - Par(10)) / 15.0 (+ = Blue bleeds gold/min if game stays flat)
    # Exact structural decomposition at 15m and 25m
    per_role_par_15m: dict[str, float]
    per_role_par_25m: dict[str, float]
    interaction_par_15m: float          # Pure 5v5 physics interaction shift beyond individual champions
    interaction_par_25m: float
    meta_shift_par_15m: float           # Current-patch meta shift (live patch strength vs historical)
    meta_shift_par_25m: float

    def gold_deficit_for_even(self, minute: int = 25, side: str = "blue") -> float:
        """Max gold deficit ``side`` can face at ``minute`` and still be 50/50 even to win.

        Positive return value = ``side`` can be DOWN that much gold and still be 50/50!
        Negative return value = ``side`` MUST be UP that much gold just to break even!
        """
        par_b = self.gold_par[minute]
        return float(-par_b if side.lower() == "blue" else par_b)

    def to_dict(self) -> dict[str, Any]:
        return {
            "blue": dict(zip(ROLE_ORDER, self.blue)),
            "red": dict(zip(ROLE_ORDER, self.red)),
            "even_gold_win_pct": self.even_gold_win_pct,
            "gold_par": self.gold_par,
            "expected_gold": self.expected_gold,
            "par_arbitrage": self.par_arbitrage,
            "par_tax_g_per_min": self.par_tax_g_per_min,
            "per_role_par_15m": self.per_role_par_15m,
            "per_role_par_25m": self.per_role_par_25m,
            "interaction_par_15m": self.interaction_par_15m,
            "interaction_par_25m": self.interaction_par_25m,
            "meta_shift_par_15m": self.meta_shift_par_15m,
            "meta_shift_par_25m": self.meta_shift_par_25m,
        }


class ScalingParEngine:
    """Self-contained Relative Scaling Curve & Gold-Par Engine (10m -> 40m)."""

    def __init__(self, payload: dict[str, Any]):
        self.champions: list[str] = list(payload["champions"])
        self.id_of: dict[str, int] = {c: i for i, c in enumerate(self.champions)}
        self.unknown_id: int = len(self.champions)
        self.wp_table: np.ndarray = np.asarray(payload["wp_table"], dtype=np.float32)  # (C+1, 5, 31)
        # Match the exact early_table feature basis that the stored weights were calibrated against
        use_role_econ = bool(payload.get("role_econ_enabled", False))
        self.early_table: np.ndarray = (
            build_early_physics_table(self.champions)
            if use_role_econ
            else build_early_physics_table(self.champions, role_physics_path=None)
        )  # (C+1, 18)
        self.phys_mu: np.ndarray = np.asarray(payload["phys_mu"], dtype=np.float32)     # (70,)
        self.phys_sd: np.ndarray = np.asarray(payload["phys_sd"], dtype=np.float32)
        self.meta_mu: np.ndarray = np.asarray(payload["meta_mu"], dtype=np.float32)     # (6,)
        self.meta_sd: np.ndarray = np.asarray(payload["meta_sd"], dtype=np.float32)
        self.phys_scale: float = float(payload.get("phys_scale", 0.35))
        self.meta_scale: float = float(payload.get("meta_scale", 0.50))

        # Per-checkpoint models: keys "10", "15", "20", "25", "30", "35"
        self.par_models: dict[int, dict[str, Any]] = {}
        for k, v in payload["par_models"].items():
            self.par_models[int(k)] = {
                "beta_gold": float(v["beta_gold"]),
                "beta_elo": float(v["beta_elo"]),
                "intercept": float(v["intercept"]),
                "alpha_anchor": float(v.get("alpha_anchor", 0.0)),
                "w_phys": np.asarray(v["w_phys"], dtype=np.float64),
                "w_meta": np.asarray(v["w_meta"], dtype=np.float64),
                "w_cr": np.asarray(v["w_cr"], dtype=np.float64),  # ((C+1)*5,)
            }

        # Expected-gold trajectory models: keys "10", "15", "20", "25"
        self.gd_models: dict[int, dict[str, Any]] = {}
        for k, v in payload["gd_models"].items():
            self.gd_models[int(k)] = {
                "w_phys": np.asarray(v["w_phys"], dtype=np.float64),
                "w_meta": np.asarray(v["w_meta"], dtype=np.float64),
                "w_cr": np.asarray(v["w_cr"], dtype=np.float64),
            }

        # Optional default meta snapshot for live-patch evaluation
        self.default_meta_slots: dict[str, list[float]] = dict(payload.get("default_meta_slots", {}))
        self.beta_40m: float = float(payload.get("beta_40m", 0.32))

        # Role-weighted Gold + Carry-Sensitivity + XP Par models: keys "10", "15", "20", "25"
        self.role_alloc_models: dict[int, dict[str, Any]] = {}
        for k, v in payload.get("role_alloc_models", {}).items():
            self.role_alloc_models[int(k)] = {
                "beta_role_gold": np.asarray(v["beta_role_gold"], dtype=np.float64),  # (5,) logit / 1k gold
                "eta_gold_sens": float(v["eta_gold_sens"]),
                "gold_sens_mean": np.asarray(v["gold_sens_mean"], dtype=np.float64),  # (5,)
                "lambda_role_xp": np.asarray(v["lambda_role_xp"], dtype=np.float64),  # (5,) logit / 1k XP
                "beta_elo": float(v["beta_elo"]),
                "intercept": float(v["intercept"]),
                "w_phys": np.asarray(v["w_phys"], dtype=np.float64),
                "w_meta": np.asarray(v["w_meta"], dtype=np.float64),
                "w_cr": np.asarray(v["w_cr"], dtype=np.float64),
            }

    @classmethod
    def load(cls, path: str | Path) -> "ScalingParEngine":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data)

    def save(self, path: str | Path) -> None:
        out = {
            "champions": self.champions,
            "wp_table": np.round(self.wp_table, 4).tolist(),
            "phys_mu": self.phys_mu.tolist(),
            "phys_sd": self.phys_sd.tolist(),
            "meta_mu": self.meta_mu.tolist(),
            "meta_sd": self.meta_sd.tolist(),
            "phys_scale": self.phys_scale,
            "meta_scale": self.meta_scale,
            "beta_40m": self.beta_40m,
            "par_models": {
                str(t): {
                    "beta_gold": m["beta_gold"],
                    "beta_elo": m["beta_elo"],
                    "intercept": m["intercept"],
                    "alpha_anchor": m.get("alpha_anchor", 0.0),
                    "w_phys": np.round(m["w_phys"], 6).tolist(),
                    "w_meta": np.round(m["w_meta"], 6).tolist(),
                    "w_cr": np.round(m["w_cr"], 6).tolist(),
                }
                for t, m in self.par_models.items()
            },
            "gd_models": {
                str(t): {
                    "w_phys": np.round(m["w_phys"], 4).tolist(),
                    "w_meta": np.round(m["w_meta"], 4).tolist(),
                    "w_cr": np.round(m["w_cr"], 4).tolist(),
                }
                for t, m in self.gd_models.items()
            },
            "default_meta_slots": self.default_meta_slots,
            "role_alloc_models": {
                str(t): {
                    "beta_role_gold": np.round(m["beta_role_gold"], 6).tolist(),
                    "eta_gold_sens": m["eta_gold_sens"],
                    "gold_sens_mean": np.round(m["gold_sens_mean"], 5).tolist(),
                    "lambda_role_xp": np.round(m["lambda_role_xp"], 6).tolist(),
                    "beta_elo": m["beta_elo"],
                    "intercept": m["intercept"],
                    "w_phys": np.round(m["w_phys"], 6).tolist(),
                    "w_meta": np.round(m["w_meta"], 6).tolist(),
                    "w_cr": np.round(m["w_cr"], 6).tolist(),
                }
                for t, m in self.role_alloc_models.items()
            },
        }
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out), encoding="utf-8")

    def _phys_vector(self, ids_10: np.ndarray) -> np.ndarray:
        """Compute RMS-scaled 70D strictly antisymmetric physics vector for ``(B, 10)`` draft IDs."""
        slot_wp = self.wp_table[ids_10, _SLOT_ROLES]              # (B, 10, 31)
        slot_ea = self.early_table[ids_10]                        # (B, 10, 18)
        c16 = coupled_5v5_scaling_features(slot_wp)               # (B, 16)
        sp23 = spatial_fight_features(slot_wp, slot_ea)           # (B, 23)
        wp_diff31 = slot_wp[:, :5, :].mean(axis=1) - slot_wp[:, 5:, :].mean(axis=1)  # (B, 31)
        raw = np.concatenate([c16, sp23, wp_diff31], axis=-1).astype(np.float32)     # (B, 70)
        # Zero-centered RMS scaling guarantees bit-exact antisymmetry: swap(B, R) -> -vec!
        return raw / self.phys_sd

    def _meta_diff_vector(
        self,
        blue_5: Sequence[str],
        red_5: Sequence[str],
        meta_slots: dict[str, list[float]] | None = None,
    ) -> np.ndarray:
        slots = meta_slots if meta_slots is not None else self.default_meta_slots
        if not slots:
            return np.zeros(META_FEATURE_DIM, dtype=np.float64)
        fallback = np.array([-5.3, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
        b_m = np.mean([np.asarray(slots.get(f"{blue_5[i]}|{ROLE_ORDER[i]}", fallback)) for i in range(5)], axis=0)
        r_m = np.mean([np.asarray(slots.get(f"{red_5[i]}|{ROLE_ORDER[i]}", fallback)) for i in range(5)], axis=0)
        return (b_m - r_m) / self.meta_sd

    def champion_baseline_par(self, champion: str, role: str, minute: int = 25) -> float:
        """Pure structural Par baseline (gold) for a single ``(champion, role)`` vs league average."""
        ci = self.id_of.get(champion, self.unknown_id)
        ri = ROLE_ORDER.index(role.lower())
        m = self.par_models[minute]
        return float(-m["w_cr"][ci * 5 + ri] / m["beta_gold"] * 1000.0)

    def evaluate_matchup(
        self,
        blue_5: Sequence[str],
        red_5: Sequence[str],
        *,
        include_live_meta: bool = True,
        meta_slots: dict[str, list[float]] | None = None,
    ) -> RelativeScalingCurve:
        """Compute full relative scaling curve (10m -> 40m) & Gold Par for ``blue_5`` vs ``red_5``."""
        ids = np.array(
            [[self.id_of.get(c, self.unknown_id) for c in blue_5] + [self.id_of.get(c, self.unknown_id) for c in red_5]],
            dtype=np.int64,
        )
        pz = self._phys_vector(ids)[0].astype(np.float64)  # (70,)
        mz = self._meta_diff_vector(blue_5, red_5, meta_slots) if include_live_meta else np.zeros(META_FEATURE_DIM)

        b_cr_idx = [int(ids[0, ri]) * 5 + ri for ri in range(5)]
        r_cr_idx = [int(ids[0, 5 + ri]) * 5 + ri for ri in range(5)]

        even_w: dict[int, float] = {}
        par_g: dict[int, float] = {}
        exp_g: dict[int, float] = {}
        arb_g: dict[int, float] = {}
        role_par: dict[int, dict[str, float]] = {}
        inter_par: dict[int, float] = {}
        meta_par: dict[int, float] = {}
        s_by_t: dict[int, float] = {}

        for t in (10, 15, 20, 25, 30, 35):
            m = self.par_models[t]
            s_phys = float(pz @ m["w_phys"])
            s_meta = float(mz @ m["w_meta"])
            s_roles = [float(m["w_cr"][b_cr_idx[ri]] - m["w_cr"][r_cr_idx[ri]]) for ri in range(5)]
            s_cr = sum(s_roles)
            anchor = float(m.get("alpha_anchor", 0.0)) * s_by_t.get(25, 0.0) if t > 25 else 0.0
            s_tot = anchor + s_phys + s_cr + s_meta
            s_by_t[t] = s_tot

            even_w[t] = round(_sigmoid(s_tot) * 100.0, 2)
            eff_beta = m["beta_gold"] if t <= 25 else self.par_models[25]["beta_gold"] * (45.2 / (45.2 + 1.85 * (t - 25)))
            par_g[t] = round(-s_tot / eff_beta * 1000.0, 0)

            if t in (15, 25):
                role_par[t] = {ROLE_ORDER[ri]: round(-s_roles[ri] / eff_beta * 1000.0, 0) for ri in range(5)}
                inter_par[t] = round(-s_phys / eff_beta * 1000.0, 0)
                meta_par[t] = round(-s_meta / eff_beta * 1000.0, 0)

            if t in self.gd_models:
                gm = self.gd_models[t]
                eg = (
                    float(pz @ gm["w_phys"])
                    + float(mz @ gm["w_meta"])
                    + sum(float(gm["w_cr"][b_cr_idx[ri]] - gm["w_cr"][r_cr_idx[ri]]) for ri in range(5))
                )
                exp_g[t] = round(eg, 0)
                arb_g[t] = round(eg - par_g[t], 0)

        # 40m full-build (even gold): anchored on 35m+ survival surface (where inventories near cap)
        s40 = s_by_t[35] + 0.25 * (s_by_t[35] - s_by_t[30])
        even_w[40] = round(_sigmoid(s40) * 100.0, 2)
        eff_beta_40 = self.par_models[25]["beta_gold"] * (45.2 / (45.2 + 1.85 * 15))
        par_g[40] = round(-s40 / eff_beta_40 * 1000.0, 0)

        par_tax = round((par_g[25] - par_g[10]) / 15.0, 1)
        return RelativeScalingCurve(
            blue=tuple(blue_5),
            red=tuple(red_5),
            even_gold_win_pct=even_w,
            gold_par=par_g,
            expected_gold=exp_g,
            par_arbitrage=arb_g,
            par_tax_g_per_min=par_tax,
            per_role_par_15m=role_par[15],
            per_role_par_25m=role_par[25],
            interaction_par_15m=inter_par[15],
            interaction_par_25m=inter_par[25],
            meta_shift_par_15m=meta_par[15],
            meta_shift_par_25m=meta_par[25],
        )

    def live_par_adjusted_state(
        self,
        blue_5: Sequence[str],
        red_5: Sequence[str],
        *,
        minute: int,
        actual_gold_diff: float,
        elo_diff: float = 0.0,
        include_live_meta: bool = True,
    ) -> dict[str, Any]:
        """Translate a live scoreboard gold lead at ``minute`` (10/15/20/25) into Par-Adjusted truth."""
        if minute not in GOLD_CHECKPOINTS:
            raise ValueError(f"minute must be one of {GOLD_CHECKPOINTS}, got {minute}")
        curve = self.evaluate_matchup(blue_5, red_5, include_live_meta=include_live_meta)
        m = self.par_models[minute]
        par = curve.gold_par[minute]
        true_gd = actual_gold_diff - par

        naive_logit = m["beta_gold"] * (actual_gold_diff / 1000.0) + m["beta_elo"] * elo_diff
        true_logit = m["beta_gold"] * (true_gd / 1000.0) + m["beta_elo"] * elo_diff

        if actual_gold_diff >= 0 and true_gd >= 0:
            status = "TRUE LEAD (AHEAD OF PAR)"
        elif actual_gold_diff >= 0 and true_gd < 0:
            status = "FAKE LEAD (BEHIND PAR!)"
        elif actual_gold_diff < 0 and true_gd >= 0:
            status = "HIDDEN LEAD (BEATING PAR!)"
        else:
            status = "TRUE DEFICIT (BEHIND PAR)"

        return {
            "minute": minute,
            "scoreboard_gold_diff": round(actual_gold_diff, 0),
            "required_par_gold": par,
            "true_par_adjusted_gold": round(true_gd, 0),
            "naive_gold_win_pct": round(_sigmoid(naive_logit) * 100.0, 1),
            "true_scaling_win_pct": round(_sigmoid(true_logit) * 100.0, 1),
            "par_tax_g_per_min": curve.par_tax_g_per_min,
            "status": status,
        }

    def role_gold_value_multipliers(self, minute: int = 25) -> dict[str, Any]:
        """Exact relative worth of 1,000g & 1,000 XP by role at ``minute`` (10/15/20/25)."""
        if minute not in self.role_alloc_models:
            raise ValueError(f"role_alloc_models missing minute={minute}")
        m = self.role_alloc_models[minute]
        bg = m["beta_role_gold"]
        lx = m["lambda_role_xp"]
        mean_bg = float(np.mean(bg))
        return {
            "minute": minute,
            "beta_role_gold_per_1k": {ROLE_ORDER[i]: round(float(bg[i]), 4) for i in range(5)},
            "gold_multiplier_vs_avg": {ROLE_ORDER[i]: round(float(bg[i] / max(mean_bg, 1e-6)), 2) for i in range(5)},
            "xp_1k_gold_equiv": {ROLE_ORDER[i]: round(float(lx[i] / max(mean_bg, 1e-6) * 1000.0), 0) for i in range(5)},
            "eta_gold_sens": round(float(m["eta_gold_sens"]), 4),
        }

    def live_allocation_state(
        self,
        blue_5: Sequence[str],
        red_5: Sequence[str],
        *,
        minute: int,
        role_gold_diffs: Sequence[float] | dict[str, float],
        role_xp_diffs: Sequence[float] | dict[str, float] | None = None,
        elo_diff: float = 0.0,
        include_live_meta: bool = True,
    ) -> dict[str, Any]:
        """Strictly antisymmetric Role-Gold + Carry-Sensitivity + XP + Draft-Par state evaluator.

        Captures WHO holds the gold (e.g. +2k on ADC/Mid vs +2k on Support/Tank) AND XP leads.
        """
        if minute not in self.role_alloc_models:
            raise ValueError(f"role_alloc_models missing minute={minute}")
        m = self.role_alloc_models[minute]
        gd_vec = np.array(
            [role_gold_diffs[r] for r in ROLE_ORDER] if isinstance(role_gold_diffs, dict) else list(role_gold_diffs),
            dtype=np.float64,
        )
        xp_vec = (
            np.zeros(5, dtype=np.float64)
            if role_xp_diffs is None
            else np.array(
                [role_xp_diffs[r] for r in ROLE_ORDER] if isinstance(role_xp_diffs, dict) else list(role_xp_diffs),
                dtype=np.float64,
            )
        )
        ids = np.array(
            [[self.id_of.get(c, self.unknown_id) for c in blue_5] + [self.id_of.get(c, self.unknown_id) for c in red_5]],
            dtype=np.int64,
        )
        pz = self._phys_vector(ids)[0].astype(np.float64)
        mz = self._meta_diff_vector(blue_5, red_5) if include_live_meta else np.zeros(META_FEATURE_DIM)
        b_cr_idx = [int(ids[0, ri]) * 5 + ri for ri in range(5)]
        r_cr_idx = [int(ids[0, 5 + ri]) * 5 + ri for ri in range(5)]

        # Symmetric pair carry-sensitivity per lane: average of Blue & Red lane champion gold_sensitivity (channel 25)
        b_gs = np.array([float(self.wp_table[ids[0, ri], ri, 25]) for ri in range(5)])
        r_gs = np.array([float(self.wp_table[ids[0, 5 + ri], ri, 25]) for ri in range(5)])
        lane_gs_centered = 0.5 * (b_gs + r_gs) - m["gold_sens_mean"]

        eff_beta_lane = m["beta_role_gold"] + m["eta_gold_sens"] * lane_gs_centered
        mean_beta = float(np.mean(m["beta_role_gold"]))

        logit_gold = float(np.dot(eff_beta_lane, gd_vec / 1000.0))
        logit_xp = float(np.dot(m["lambda_role_xp"], xp_vec / 1000.0))
        s_draft = (
            float(pz @ m["w_phys"])
            + float(mz @ m["w_meta"])
            + sum(float(m["w_cr"][b_cr_idx[ri]] - m["w_cr"][r_cr_idx[ri]]) for ri in range(5))
        )

        raw_team_gd = float(np.sum(gd_vec))
        carry_weighted_gd = logit_gold / mean_beta * 1000.0
        xp_gold_equiv = logit_xp / mean_beta * 1000.0
        par_gold = -s_draft / mean_beta * 1000.0
        true_total_edge = carry_weighted_gd + xp_gold_equiv - par_gold

        team_m = self.par_models[minute]
        naive_wp = _sigmoid(team_m["beta_gold"] * (raw_team_gd / 1000.0) + team_m["beta_elo"] * elo_diff) * 100.0
        full_wp = _sigmoid(s_draft + logit_gold + logit_xp + m["beta_elo"] * elo_diff) * 100.0
        return {
            "minute": minute,
            "raw_team_gold_diff": round(raw_team_gd, 0),
            "carry_weighted_gold_diff": round(carry_weighted_gd, 0),
            "allocation_efficiency_gold": round(carry_weighted_gd - raw_team_gd, 0),
            "xp_gold_equivalent": round(xp_gold_equiv, 0),
            "required_par_gold": round(par_gold, 0),
            "true_total_edge_gold": round(true_total_edge, 0),
            "naive_gold_win_pct": round(naive_wp, 1),
            "full_alloc_xp_par_win_pct": round(full_wp, 1),
        }

