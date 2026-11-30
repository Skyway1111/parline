"""Empirical-Bayes + Physics-Backed 1v1 Lane Counter Matrix (strictly antisymmetric).

Captures true non-linear 1v1 matchup interactions BEYOND additive champion baselines:
  - ``delta_gd15(A vs B | role)``: exact Elo-deconfounded 15m lane gold residual
    ``GD15 - (mu_A - mu_B) - gamma_elo * Elo``
  - ``delta_win_pp(A vs B | role)``: exact Elo-deconfounded win-rate residual (pp)
  - Backed by a low-rank antisymmetric physics bilinear kernel (range, early burst,
    sustain, armor/MR, shred) so rare or newly-released matchups generalize zero-shot
    while high-sample pro counters (e.g. Jax > Camille, Ornn > Gragas, Tristana > Ahri)
    speak cleanly with optimal role-specific Empirical-Bayes shrinkage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from parline.roles import ROLE_ORDER


def _bilinear_pair_features(
    wp_a: np.ndarray,
    wp_b: np.ndarray,
    ea_a: np.ndarray,
    ea_b: np.ndarray,
) -> np.ndarray:
    """Strictly antisymmetric 10D 1v1 lane interaction kernel between champion A and B.

    Guarantees ``f(B, A) == -f(A, B)`` bit-for-bit!
    """
    eps = 1e-4

    def _dir(att_wp: np.ndarray, dfn_wp: np.ndarray, att_ea: np.ndarray, dfn_ea: np.ndarray) -> np.ndarray:
        # Range abuse: ranged (att_ea[0]=atk_range) bullying melee + low sustain (dfn_wp[7])
        range_adv = np.maximum(0.0, att_ea[..., 0] - dfn_ea[..., 0]) / 400.0
        low_sust = 1.0 / (1.0 + np.maximum(dfn_wp[..., 7], 0.0) / 150.0)
        poke_punish = range_adv * low_sust
        # Early Lv3/Lv6 kill threat vs enemy base HP/armor (ea: 2=lv3_dps, 3=lv3_burst, 4=lv3_ehp, 7=lv6_burst, 8=lv6_ehp)
        lv3_kill = np.log((att_ea[..., 3] + eps) / (dfn_ea[..., 4] + eps))
        lv6_kill = np.log((att_ea[..., 7] + eps) / (dfn_ea[..., 8] + eps))
        # Physical DPS into enemy armor vs Magic DPS into enemy MR at k1 (0=phys,1=mag,2=true,4=arm,5=mr)
        phys_vs_arm = (att_wp[..., 0] * (100.0 / (100.0 + np.maximum(dfn_wp[..., 4], 10.0)))) / (dfn_wp[..., 3] + eps)
        mag_vs_mr = (att_wp[..., 1] * (100.0 / (100.0 + np.maximum(dfn_wp[..., 5], 10.0)))) / (dfn_wp[..., 3] + eps)
        true_vs_hp = att_wp[..., 2] / (dfn_wp[..., 3] + eps)
        # Anti-tank shred vs high-HP enemy at k3 (11=hp_k3, 14=pen, 17=shred_arm_p)
        tank_shred = (att_wp[..., 14] + att_wp[..., 17]) * (dfn_wp[..., 11] / 2500.0)
        # Waveclear + range push advantage vs low waveclear defender (22=wc, 21=eff_range)
        push_pin = att_wp[..., 22] / (dfn_wp[..., 22] + 0.5)
        # Engage reach vs immobile squishy (23=engage_reach, 3=hp_k1)
        allin_punish = att_wp[..., 23] * (2000.0 / (dfn_wp[..., 3] + 500.0))
        # CC lockdown vs sustain duelist (6=cc_k1, 7=sust_k1)
        cc_vs_sust = att_wp[..., 6] * np.log1p(np.maximum(dfn_wp[..., 7], 0.0) / 100.0)
        return np.stack(
            [poke_punish, lv3_kill, lv6_kill, phys_vs_arm, mag_vs_mr, true_vs_hp, tank_shred, push_pin, allin_punish, cc_vs_sust],
            axis=-1,
        ).astype(np.float64)

    return _dir(wp_a, wp_b, ea_a, ea_b) - _dir(wp_b, wp_a, ea_b, ea_a)


class LaneCounterMatrix:
    """Strictly antisymmetric 1v1 Lane Counter Matrix (Empirical-Bayes + Physics Prior)."""

    def __init__(self, payload: dict[str, Any]):
        self.champions: list[str] = list(payload["champions"])
        self.id_of: dict[str, int] = {c: i for i, c in enumerate(self.champions)}
        self.unknown_id: int = len(self.champions)
        self.wp_table: np.ndarray = np.asarray(payload["wp_table"], dtype=np.float32)  # (C+1, 5, 31)
        self.early_table: np.ndarray = np.asarray(payload["early_table"], dtype=np.float32)  # (C+1, 18)

        # Per-role physics weights (10D) + shrinkage + dense lookup tables
        self.role_phys_sd: dict[str, np.ndarray] = {
            r: np.asarray(payload["role_phys_sd"][r], dtype=np.float64) for r in ROLE_ORDER
        }
        self.role_phys_gd_w: dict[str, np.ndarray] = {
            r: np.asarray(payload["role_phys_gd_w"][r], dtype=np.float64) for r in ROLE_ORDER
        }
        self.role_phys_win_w: dict[str, np.ndarray] = {
            r: np.asarray(payload["role_phys_win_w"][r], dtype=np.float64) for r in ROLE_ORDER
        }
        self.role_gd_weight: dict[str, float] = {r: float(payload["role_gd_weight"][r]) for r in ROLE_ORDER}
        self.role_win_weight: dict[str, float] = {r: float(payload["role_win_weight"][r]) for r in ROLE_ORDER}

        # Sparse antisymmetric pair residuals: role -> {"A|B": [gd15_resid, win_pp_resid, n_games]}
        self.pairs: dict[str, dict[str, tuple[float, float, int]]] = {r: {} for r in ROLE_ORDER}
        for r in ROLE_ORDER:
            for key, vals in payload["pairs"].get(r, {}).items():
                a, b = key.split("|", 1)
                g, w, n = float(vals[0]), float(vals[1]), int(vals[2])
                self.pairs[r][f"{a}|{b}"] = (g, w, n)
                self.pairs[r][f"{b}|{a}"] = (-g, -w, n)

    @classmethod
    def load(cls, path: str | Path) -> "LaneCounterMatrix":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: str | Path) -> None:
        # Store only canonical ordered pairs (a < b) to cut JSON size in half!
        packed_pairs: dict[str, dict[str, list[float | int]]] = {r: {} for r in ROLE_ORDER}
        for r in ROLE_ORDER:
            seen: set[tuple[str, str]] = set()
            for key, (g, w, n) in self.pairs[r].items():
                a, b = key.split("|", 1)
                canon = (a, b) if a < b else (b, a)
                if canon in seen:
                    continue
                seen.add(canon)
                sgn = 1.0 if a < b else -1.0
                if abs(g) >= 5.0 or abs(w) >= 0.15 or n >= 5:
                    packed_pairs[r][f"{canon[0]}|{canon[1]}"] = [round(sgn * g, 1), round(sgn * w, 2), int(n)]

        out = {
            "champions": self.champions,
            "wp_table": np.round(self.wp_table, 4).tolist(),
            "early_table": np.round(self.early_table, 4).tolist(),
            "role_phys_sd": {r: np.round(self.role_phys_sd[r], 5).tolist() for r in ROLE_ORDER},
            "role_phys_gd_w": {r: np.round(self.role_phys_gd_w[r], 4).tolist() for r in ROLE_ORDER},
            "role_phys_win_w": {r: np.round(self.role_phys_win_w[r], 5).tolist() for r in ROLE_ORDER},
            "role_gd_weight": self.role_gd_weight,
            "role_win_weight": self.role_win_weight,
            "pairs": packed_pairs,
        }
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out), encoding="utf-8")

    def matchup_counter(self, champ_a: str, champ_b: str, role: str) -> dict[str, float | int]:
        """Return strictly antisymmetric 1v1 counter residual for ``champ_a`` vs ``champ_b`` in ``role``."""
        if champ_a == champ_b:
            return {"delta_gd15": 0.0, "delta_win_pp": 0.0, "phys_gd15": 0.0, "emp_gd15": 0.0, "n_games": 0}
        r = role.lower()
        ri = ROLE_ORDER.index(r)
        ia = self.id_of.get(champ_a, self.unknown_id)
        ib = self.id_of.get(champ_b, self.unknown_id)
        pf = _bilinear_pair_features(
            self.wp_table[ia, ri], self.wp_table[ib, ri], self.early_table[ia], self.early_table[ib]
        ) / self.role_phys_sd[r]
        phys_g = float(pf @ self.role_phys_gd_w[r])
        phys_w = float(pf @ self.role_phys_win_w[r])

        emp = self.pairs[r].get(f"{champ_a}|{champ_b}")
        if emp is not None:
            emp_g, emp_w, n_g = emp
        else:
            emp_g, emp_w, n_g = 0.0, 0.0, 0

        tot_g = phys_g + emp_g
        tot_w = phys_w + emp_w
        return {
            "delta_gd15": round(tot_g, 1),
            "delta_win_pp": round(tot_w, 2),
            "phys_gd15": round(phys_g, 1),
            "emp_gd15": round(emp_g, 1),
            "n_games": int(n_g),
        }

    def batch_draft_counters(
        self,
        blue_rows: Sequence[Sequence[str]],
        red_rows: Sequence[Sequence[str]],
    ) -> tuple[np.ndarray, np.ndarray]:
        """Vectorized batch evaluation returning ``(weighted_counter_gd15, counter_win_pp)`` for ``B`` drafts."""
        b = len(blue_rows)
        ids_b = np.empty((b, 5), dtype=np.int64)
        ids_r = np.empty((b, 5), dtype=np.int64)
        for i in range(b):
            for ri in range(5):
                ids_b[i, ri] = self.id_of.get(blue_rows[i][ri], self.unknown_id)
                ids_r[i, ri] = self.id_of.get(red_rows[i][ri], self.unknown_id)

        tot_gd = np.zeros(b, dtype=np.float64)
        tot_win = np.zeros(b, dtype=np.float64)
        for ri, r in enumerate(ROLE_ORDER):
            wp_a = self.wp_table[ids_b[:, ri], ri]   # (B, 31)
            wp_b = self.wp_table[ids_r[:, ri], ri]
            ea_a = self.early_table[ids_b[:, ri]]    # (B, 18)
            ea_b = self.early_table[ids_r[:, ri]]
            pf = _bilinear_pair_features(wp_a, wp_b, ea_a, ea_b) / self.role_phys_sd[r]
            g_vec = pf @ self.role_phys_gd_w[r]
            w_vec = pf @ self.role_phys_win_w[r]

            rmap = self.pairs[r]
            for i in range(b):
                a, c = blue_rows[i][ri], red_rows[i][ri]
                if a == c:
                    g_vec[i] = 0.0
                    w_vec[i] = 0.0
                    continue
                emp = rmap.get(f"{a}|{c}")
                if emp is not None:
                    g_vec[i] += emp[0]
                    w_vec[i] += emp[1]

            tot_gd += self.role_gd_weight[r] * g_vec
            tot_win += self.role_win_weight[r] * w_vec

        return tot_gd, tot_win
