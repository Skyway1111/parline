"""Pure-NumPy Vectorized Spatial-Temporal Lanchester Combat Simulator (Zero Learned Params).

Uses multi-level combat physics at:
  - Lv3 (k=0, zero items): lane priority, melee-vs-ranged attack-range punish, Lv3 2v2 bot space.
  - Lv6 (k=0, zero items): Voidgrubs (Top+Jng), River/Dragon-1 (Mid+Jng), and Bot/Top/Mid Lv6 all-in.
  - k1 (Midgame ~15m) & k3 (Lategame ~28m): full 5v5 spatial-temporal Lanchester teamfights
    with dynamic living-ally armor/MR shred, reactive tank resists, peel CC lockout, enchanter triage,
    and permanent death cutoff.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Sequence

_ABILITY_SLOTS: tuple[str, ...] = ("P", "Q", "W", "E", "R")
_GLOBAL_RANGE = 5000.0
_DATA_DIR = Path(__file__).resolve().parents[3] / "data"
_DEFAULT_ABILITY_JSON = _DATA_DIR / "ability_features.json"
_DEFAULT_ROLE_PHYSICS_JSON = _DATA_DIR / "role_economy_physics.json"

# Column indices into WORLD_PHYSICS_CHANNELS
_I_RP1, _I_RM1, _I_RT1, _I_HP1, _I_AR1, _I_MR1, _I_CC1, _I_SU1 = range(8)
_I_RP3, _I_RM3, _I_RT3, _I_HP3, _I_AR3, _I_MR3, _I_PEN3, _I_CC3, _I_SU3 = range(8, 17)
_I_SH_AP, _I_SH_AF, _I_SH_MP, _I_SH_MF, _I_RNG, _I_WC, _I_ENG = range(17, 24)
_I_BVR, _I_GSENS, _I_LSENS, _I_LE_UTIL, _I_JG_CLR, _I_JG_MOD, _I_JG_SUST = range(24, 31)

# Column indices into EARLY_PHYSICS_TABLE (18 dims per champion)
_E_LV3_DPS = 0
_E_LV3_HP = 1
_E_LV3_AR = 2
_E_LV3_MR = 3
_E_LV3_CC = 4
_E_LV3_SUST = 5
_E_LV6_RP = 6
_E_LV6_RM = 7
_E_LV6_RT = 8
_E_LV6_HP = 9
_E_LV6_AR = 10
_E_LV6_MR = 11
_E_LV6_CC = 12
_E_LV6_SUST = 13
_E_ATK_RNG = 14
_E_SPELL_RNG = 15
_E_JG_AOE = 16
_E_AOE_WC = 17

EARLY_PHYSICS_DIM = 18

SPATIAL_FIGHT_NAMES: tuple[str, ...] = (
    "sp_top_lv3_margin",
    "sp_top_lv6_margin",
    "sp_top_range_punish",
    "sp_mid_lv3_margin",
    "sp_mid_lv6_margin",
    "sp_mid_range_poke",
    "sp_bot_lv3_margin",
    "sp_bot_lv3_poke",
    "sp_bot_lv6_margin",
    "sp_bot_lv6_kill",
    "sp_bot_auto_range_edge",
    "sp_bot_wave_push",
    "sp_topjng_lv6_margin",
    "sp_grubs_tempo_edge",
    "sp_midjng_lv6_margin",
    "sp_midjng_lv6_kill",
    "sp_tf_mid_hp_margin",
    "sp_tf_mid_surv_diff",
    "sp_tf_mid_poke_edge",
    "sp_tf_late_hp_margin",
    "sp_tf_late_surv_diff",
    "sp_tf_late_poke_edge",
    "sp_tf_scaling_shift",
)
SPATIAL_FIGHT_DIM = len(SPATIAL_FIGHT_NAMES)


def build_early_physics_table(
    champ_names: Sequence[str],
    *,
    role_physics_path: str | Path | None = _DEFAULT_ROLE_PHYSICS_JSON,
    ability_features_path: str | Path = _DEFAULT_ABILITY_JSON,
) -> np.ndarray:
    """Build ``(N+1, 18)`` float32 table of zero-item Lv3/Lv6 combat stats + literal attack/spell ranges."""
    rp_path = Path(role_physics_path) if role_physics_path else None
    ab_path = Path(ability_features_path)
    econ = json.loads(rp_path.read_text(encoding="utf-8")).get("champions", {}) if (rp_path and rp_path.is_file()) else {}
    raw_ab = json.loads(ab_path.read_text(encoding="utf-8")) if ab_path.is_file() else {}
    ab_champs = raw_ab.get("champions", raw_ab) if isinstance(raw_ab, dict) else {}
    ab_norm = {k.lower().replace("'", "").replace(" ", "").replace(".", ""): v for k, v in ab_champs.items()}
    n = len(champ_names)
    table = np.zeros((n + 1, EARLY_PHYSICS_DIM), dtype=np.float32)

    for idx, cname in enumerate(champ_names):
        ce = econ.get(cname) or econ.get(cname.replace("'", "")) or {}
        lv3 = ce.get("lv3") or {}
        lv6 = ce.get("lv6") or {}

        srow = ab_champs.get(cname) or ab_norm.get(cname.lower().replace("'", "").replace(" ", "").replace(".", "")) or {}
        atk_rng = float(srow.get("attack_range", 175.0))
        slot_rngs = [float(srow.get(f"{s}_target_range", 0.0)) for s in _ABILITY_SLOTS]
        spell_rng = max((r for r in slot_rngs if r < _GLOBAL_RANGE), default=atk_rng)
        aoe_wc = sum(float(srow.get(f"{s}_is_aoe", 0.0)) for s in ("Q", "W", "E", "R"))

        table[idx, _E_LV3_DPS] = float(lv3.get("raw_dps", 95.0))
        table[idx, _E_LV3_HP] = float(lv3.get("hp", 750.0))
        table[idx, _E_LV3_AR] = float(lv3.get("armor", 40.0))
        table[idx, _E_LV3_MR] = float(lv3.get("mr", 34.0))
        table[idx, _E_LV3_CC] = float(lv3.get("cc", 0.0))
        table[idx, _E_LV3_SUST] = float(lv3.get("sustain", 0.0))

        table[idx, _E_LV6_RP] = float(lv6.get("raw_phys", 700.0))
        table[idx, _E_LV6_RM] = float(lv6.get("raw_mag", 500.0))
        table[idx, _E_LV6_RT] = float(lv6.get("raw_true", 0.0))
        table[idx, _E_LV6_HP] = float(lv6.get("hp", 1050.0))
        table[idx, _E_LV6_AR] = float(lv6.get("armor", 52.0))
        table[idx, _E_LV6_MR] = float(lv6.get("mr", 38.0))
        table[idx, _E_LV6_CC] = float(ce.get("eff_cc6", lv6.get("cc", 0.0)))
        table[idx, _E_LV6_SUST] = float(lv6.get("sustain_supp", 0.0))

        table[idx, _E_ATK_RNG] = atk_rng
        table[idx, _E_SPELL_RNG] = min(spell_rng, 1600.0)
        table[idx, _E_JG_AOE] = float(ce.get("jg_aoe_dps", 130.0))
        table[idx, _E_AOE_WC] = aoe_wc

    table[n] = np.median(table[:n], axis=0) if n > 0 else 0.0
    return table


def _run_lanchester_loop(
    b: dict[str, np.ndarray],
    r: dict[str, np.ndarray],
    *,
    n_steps: int,
    dt: float,
    raw_window: float = 10.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Core vectorized 1D spatial-temporal Lanchester loop in pure NumPy."""
    B, K = b["hp_max"].shape
    dtype = b["hp_max"].dtype
    batch_rows = np.arange(B)[:, None]

    pos_b = -b["depth"].copy()
    pos_r = r["depth"].copy()
    hp_b = b["hp_max"].copy()
    hp_r = r["hp_max"].copy()
    poke_b = np.zeros(B, dtype=dtype)
    poke_r = np.zeros(B, dtype=dtype)

    def _side_step(
        atk: dict[str, np.ndarray],
        dfn: dict[str, np.ndarray],
        pos_a: np.ndarray,
        pos_d: np.ndarray,
        hp_a: np.ndarray,
        hp_d: np.ndarray,
        step_idx: int,
        direction: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        alive_a = (hp_a > 0.0).astype(dtype)
        alive_d = (hp_d > 0.0).astype(dtype)

        dist = np.abs(pos_d[:, None, :] - pos_a[:, :, None])
        eff_dist = dist + (1.0 - alive_d)[:, None, :] * 1e6
        hp_frac_d = np.clip(hp_d / dfn["hp_max"], 0.0, 1.0)[:, None, :]
        dive_bonus = (atk["eng"][:, :, None] * 0.35) * (1.0 - hp_frac_d * 0.5)
        tgt_idx = np.argmin(eff_dist - dive_bonus, axis=2)  # (B, K)
        tgt_dist = np.take_along_axis(dist, tgt_idx[:, :, None], axis=2)[..., 0]

        t_now = step_idx * dt
        tempo_mult = 1.35 if t_now < 3.0 else 0.85

        enemy_peel_cc = (dfn["cc"] * alive_d).sum(axis=1, keepdims=True) / max(1.0, float(K))
        peel_slow = 1.0 / (1.0 + 0.22 * enemy_peel_cc)
        dash_speed = (atk["eng"] * 0.45) if t_now < 2.4 else 0.0
        move_step = (355.0 + dash_speed) * dt * peel_slow

        out_of_range = (tgt_dist > atk["rng"]).astype(dtype) * alive_a
        new_pos_a = pos_a + direction * move_step * out_of_range

        gap = np.maximum(tgt_dist - atk["rng"], 0.0)
        in_range_frac = np.exp(-((gap / 130.0) ** 2))
        cc_uptime = 1.0 - np.clip(0.085 * enemy_peel_cc, 0.0, 0.42)

        team_sh_ap = (atk["sh_ap"] * alive_a).max(axis=1, keepdims=True)
        team_sh_af = np.minimum((atk["sh_af"] * alive_a).sum(axis=1, keepdims=True), 40.0)
        team_sh_mp = (atk["sh_mp"] * alive_a).max(axis=1, keepdims=True)
        team_sh_mf = np.minimum((atk["sh_mf"] * alive_a).sum(axis=1, keepdims=True), 40.0)

        tgt_ar = np.take_along_axis(dfn["ar"], tgt_idx, axis=1)
        tgt_mr = np.take_along_axis(dfn["mr"], tgt_idx, axis=1)
        eff_ar = np.maximum(tgt_ar * (1.0 - team_sh_ap) - team_sh_af, 0.0) * (1.0 - atk["pen"])
        eff_mr = np.maximum(tgt_mr * (1.0 - team_sh_mp) - team_sh_mf, 0.0)

        mit_p = 100.0 / (100.0 + eff_ar)
        mit_m = 100.0 / (100.0 + eff_mr)

        tick_scale = (dt / raw_window) * tempo_mult * alive_a * in_range_frac * cc_uptime
        dmg_per_atk = (atk["rp"] * mit_p + atk["rm"] * mit_m + atk["rt"]) * tick_scale

        dmg_to_def = np.zeros((B, K), dtype=dtype)
        np.add.at(dmg_to_def, (batch_rows, tgt_idx), dmg_per_atk)

        team_sust = (atk["sust"] * alive_a).sum(axis=1) * (dt / raw_window) * 0.50
        hp_frac_a = np.where(hp_a > 0.0, hp_a / atk["hp_max"], 10.0)
        heal_idx = np.argmin(hp_frac_a, axis=1)
        heal_to_ally = np.zeros((B, K), dtype=dtype)
        np.add.at(heal_to_ally, (np.arange(B), heal_idx), team_sust)

        poke_tick = dmg_per_atk.sum(axis=1) if t_now <= 2.4 else np.zeros(B, dtype=dtype)
        return dmg_to_def, heal_to_ally, new_pos_a, poke_tick

    for step in range(n_steps):
        dmg_to_r, heal_b, next_pos_b, pb = _side_step(b, r, pos_b, pos_r, hp_b, hp_r, step, +1.0)
        dmg_to_b, heal_r, next_pos_r, pr = _side_step(r, b, pos_r, pos_b, hp_r, hp_b, step, -1.0)
        hp_b = np.maximum(np.where(hp_b > 0.0, np.minimum(hp_b - dmg_to_b + heal_b, b["hp_max"]), hp_b), 0.0)
        hp_r = np.maximum(np.where(hp_r > 0.0, np.minimum(hp_r - dmg_to_r + heal_r, r["hp_max"]), hp_r), 0.0)
        pos_b, pos_r = next_pos_b, next_pos_r
        poke_b = poke_b + pb
        poke_r = poke_r + pr

    hp_frac_b = hp_b.sum(axis=1) / np.maximum(b["hp_max"].sum(axis=1), 1.0)
    hp_frac_r = hp_r.sum(axis=1) / np.maximum(r["hp_max"].sum(axis=1), 1.0)
    hp_margin = hp_frac_b - hp_frac_r
    surv_diff = ((hp_b > 0.0).astype(dtype).sum(axis=1) - (hp_r > 0.0).astype(dtype).sum(axis=1)) / float(K)
    poke_edge = (poke_b - poke_r) / np.maximum(b["hp_max"].sum(axis=1) + r["hp_max"].sum(axis=1), 1.0)
    return hp_margin, surv_diff, poke_edge


def _unpack_early(early_side: np.ndarray, wp_side: np.ndarray, *, level: int) -> dict[str, np.ndarray]:
    zeros = np.zeros_like(early_side[..., 0])
    eng = np.clip(wp_side[..., _I_ENG], 0.0, 1200.0) * (0.45 if level == 3 else 0.80)
    atk_rng = np.clip(early_side[..., _E_ATK_RNG], 125.0, 700.0)
    sp_rng = np.clip(early_side[..., _E_SPELL_RNG], 125.0, 1400.0)
    eff_rng = (0.70 * atk_rng + 0.30 * sp_rng) if level == 3 else (0.50 * atk_rng + 0.50 * sp_rng)
    depth = (eff_rng - 150.0) * 0.60 + 140.0

    if level == 3:
        lv6_tot = np.maximum(early_side[..., _E_LV6_RP] + early_side[..., _E_LV6_RM] + early_side[..., _E_LV6_RT], 1.0)
        p_frac = early_side[..., _E_LV6_RP] / lv6_tot
        m_frac = early_side[..., _E_LV6_RM] / lv6_tot
        t_frac = early_side[..., _E_LV6_RT] / lv6_tot
        tot10 = np.maximum(early_side[..., _E_LV3_DPS], 20.0) * 10.0
        return {
            "rp": tot10 * p_frac,
            "rm": tot10 * m_frac,
            "rt": tot10 * t_frac,
            "hp_max": np.maximum(early_side[..., _E_LV3_HP], 450.0),
            "ar": np.maximum(early_side[..., _E_LV3_AR], 15.0),
            "mr": np.maximum(early_side[..., _E_LV3_MR], 20.0),
            "pen": zeros,
            "cc": np.clip(early_side[..., _E_LV3_CC], 0.0, 4.0),
            "sust": np.maximum(early_side[..., _E_LV3_SUST], 0.0),
            "rng": eff_rng,
            "eng": eng,
            "sh_ap": np.clip(wp_side[..., _I_SH_AP], 0.0, 0.35) * 0.5,
            "sh_af": zeros,
            "sh_mp": np.clip(wp_side[..., _I_SH_MP], 0.0, 0.35) * 0.5,
            "sh_mf": zeros,
            "depth": depth,
        }
    return {
        "rp": np.maximum(early_side[..., _E_LV6_RP], 0.0),
        "rm": np.maximum(early_side[..., _E_LV6_RM], 0.0),
        "rt": np.maximum(early_side[..., _E_LV6_RT], 0.0),
        "hp_max": np.maximum(early_side[..., _E_LV6_HP], 650.0),
        "ar": np.maximum(early_side[..., _E_LV6_AR], 20.0),
        "mr": np.maximum(early_side[..., _E_LV6_MR], 25.0),
        "pen": zeros,
        "cc": np.clip(early_side[..., _E_LV6_CC], 0.0, 5.0),
        "sust": np.maximum(early_side[..., _E_LV6_SUST], 0.0),
        "rng": eff_rng,
        "eng": eng,
        "sh_ap": np.clip(wp_side[..., _I_SH_AP], 0.0, 0.45),
        "sh_af": np.clip(wp_side[..., _I_SH_AF], 0.0, 30.0),
        "sh_mp": np.clip(wp_side[..., _I_SH_MP], 0.0, 0.45),
        "sh_mf": np.clip(wp_side[..., _I_SH_MF], 0.0, 30.0),
        "depth": depth,
    }


def _unpack_wp(side: np.ndarray, *, late: bool) -> dict[str, np.ndarray]:
    if late:
        rp, rm, rt = np.maximum(side[..., _I_RP3], 0.0), np.maximum(side[..., _I_RM3], 0.0), np.maximum(side[..., _I_RT3], 0.0)
        hp, ar, mr = np.maximum(side[..., _I_HP3], 400.0), np.maximum(side[..., _I_AR3], 10.0), np.maximum(side[..., _I_MR3], 10.0)
        pen, cc, sust = np.clip(side[..., _I_PEN3], 0.0, 0.65), np.clip(side[..., _I_CC3], 0.0, 6.0), np.maximum(side[..., _I_SU3], 0.0)
    else:
        rp, rm, rt = np.maximum(side[..., _I_RP1], 0.0), np.maximum(side[..., _I_RM1], 0.0), np.maximum(side[..., _I_RT1], 0.0)
        hp, ar, mr = np.maximum(side[..., _I_HP1], 350.0), np.maximum(side[..., _I_AR1], 10.0), np.maximum(side[..., _I_MR1], 10.0)
        pen, cc, sust = np.zeros_like(hp), np.clip(side[..., _I_CC1], 0.0, 6.0), np.maximum(side[..., _I_SU1], 0.0)
    rng = np.clip(side[..., _I_RNG], 150.0, 1200.0)
    eng = np.clip(side[..., _I_ENG], 0.0, 1500.0)
    return {
        "rp": rp, "rm": rm, "rt": rt, "hp_max": hp, "ar": ar, "mr": mr, "pen": pen,
        "cc": cc, "sust": sust, "rng": rng, "eng": eng,
        "sh_ap": np.clip(side[..., _I_SH_AP], 0.0, 0.45), "sh_af": np.clip(side[..., _I_SH_AF], 0.0, 40.0),
        "sh_mp": np.clip(side[..., _I_SH_MP], 0.0, 0.45), "sh_mf": np.clip(side[..., _I_SH_MF], 0.0, 40.0),
        "depth": (rng - 175.0) * 0.65 + 180.0,
    }


def spatial_fight_features(slot_wp: np.ndarray, slot_early: np.ndarray) -> np.ndarray:
    """Compute 23 strictly antisymmetric multi-level spatial-temporal physics features (pure NumPy)."""
    slot_wp = np.asarray(slot_wp, dtype=np.float32)
    slot_early = np.asarray(slot_early, dtype=np.float32)
    b_wp, r_wp = slot_wp[:, :5, :], slot_wp[:, 5:, :]
    b_ea, r_ea = slot_early[:, :5, :], slot_early[:, 5:, :]

    top_lv3_hp, _, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 0:1, :], b_wp[:, 0:1, :], level=3),
        _unpack_early(r_ea[:, 0:1, :], r_wp[:, 0:1, :], level=3),
        n_steps=20, dt=0.30,
    )
    top_lv6_hp, _, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 0:1, :], b_wp[:, 0:1, :], level=6),
        _unpack_early(r_ea[:, 0:1, :], r_wp[:, 0:1, :], level=6),
        n_steps=24, dt=0.30,
    )
    top_rng_punish = (b_ea[:, 0, _E_ATK_RNG] - r_ea[:, 0, _E_ATK_RNG]) / 300.0

    mid_lv3_hp, _, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 2:3, :], b_wp[:, 2:3, :], level=3),
        _unpack_early(r_ea[:, 2:3, :], r_wp[:, 2:3, :], level=3),
        n_steps=20, dt=0.30,
    )
    mid_lv6_hp, _, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 2:3, :], b_wp[:, 2:3, :], level=6),
        _unpack_early(r_ea[:, 2:3, :], r_wp[:, 2:3, :], level=6),
        n_steps=24, dt=0.30,
    )
    mid_rng_poke = (
        0.5 * (b_ea[:, 2, _E_ATK_RNG] - r_ea[:, 2, _E_ATK_RNG]) / 300.0
        + 0.5 * (b_ea[:, 2, _E_SPELL_RNG] - r_ea[:, 2, _E_SPELL_RNG]) / 500.0
    )

    bot3_hp, _, bot3_poke = _run_lanchester_loop(
        _unpack_early(b_ea[:, 3:5, :], b_wp[:, 3:5, :], level=3),
        _unpack_early(r_ea[:, 3:5, :], r_wp[:, 3:5, :], level=3),
        n_steps=22, dt=0.30,
    )
    bot6_hp, bot6_kill, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 3:5, :], b_wp[:, 3:5, :], level=6),
        _unpack_early(r_ea[:, 3:5, :], r_wp[:, 3:5, :], level=6),
        n_steps=26, dt=0.30,
    )
    bot_auto_rng = (b_ea[:, 3:5, _E_ATK_RNG].sum(axis=1) - r_ea[:, 3:5, _E_ATK_RNG].sum(axis=1)) / 400.0
    bot_wave_push = (
        0.5 * (b_ea[:, 3:5, _E_AOE_WC].sum(axis=1) - r_ea[:, 3:5, _E_AOE_WC].sum(axis=1)) / 2.5
        + 0.5 * (b_ea[:, 3:5, _E_LV3_DPS].sum(axis=1) - r_ea[:, 3:5, _E_LV3_DPS].sum(axis=1)) / 50.0
    )

    tj6_hp, _, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 0:2, :], b_wp[:, 0:2, :], level=6),
        _unpack_early(r_ea[:, 0:2, :], r_wp[:, 0:2, :], level=6),
        n_steps=26, dt=0.30,
    )
    grubs_tempo = (
        0.45 * tj6_hp
        + 0.35 * (b_ea[:, 1, _E_JG_AOE] - r_ea[:, 1, _E_JG_AOE]) / 60.0
        + 0.20 * (b_ea[:, 0, _E_AOE_WC] - r_ea[:, 0, _E_AOE_WC]) / 2.0
    )

    mj6_hp, mj6_kill, _ = _run_lanchester_loop(
        _unpack_early(b_ea[:, 1:3, :], b_wp[:, 1:3, :], level=6),
        _unpack_early(r_ea[:, 1:3, :], r_wp[:, 1:3, :], level=6),
        n_steps=26, dt=0.30,
    )

    b1, r1 = _unpack_wp(b_wp, late=False), _unpack_wp(r_wp, late=False)
    tf1_hp, tf1_surv, tf1_poke = _run_lanchester_loop(b1, r1, n_steps=32, dt=0.30)

    b3, r3 = _unpack_wp(b_wp, late=True), _unpack_wp(r_wp, late=True)
    b_ps = b3["rp"].sum(axis=1, keepdims=True) / (b3["rp"].sum(axis=1, keepdims=True) + b3["rm"].sum(axis=1, keepdims=True) + 1.0)
    r_ps = r3["rp"].sum(axis=1, keepdims=True) / (r3["rp"].sum(axis=1, keepdims=True) + r3["rm"].sum(axis=1, keepdims=True) + 1.0)
    b_fw = np.clip(b3["hp_max"] / np.maximum(b3["hp_max"].mean(axis=1, keepdims=True), 1.0), 0.5, 1.5)
    r_fw = np.clip(r3["hp_max"] / np.maximum(r3["hp_max"].mean(axis=1, keepdims=True), 1.0), 0.5, 1.5)
    b3["ar"] = b3["ar"] + 55.0 * r_ps * b_fw
    b3["mr"] = b3["mr"] + 55.0 * (1.0 - r_ps) * b_fw
    r3["ar"] = r3["ar"] + 55.0 * b_ps * r_fw
    r3["mr"] = r3["mr"] + 55.0 * (1.0 - b_ps) * r_fw
    tf3_hp, tf3_surv, tf3_poke = _run_lanchester_loop(b3, r3, n_steps=32, dt=0.30)
    tf_scale = tf3_hp - tf1_hp

    return np.stack(
        [
            top_lv3_hp, top_lv6_hp, top_rng_punish,
            mid_lv3_hp, mid_lv6_hp, mid_rng_poke,
            bot3_hp, bot3_poke, bot6_hp, bot6_kill, bot_auto_rng, bot_wave_push,
            tj6_hp, grubs_tempo,
            mj6_hp, mj6_kill,
            tf1_hp, tf1_surv, tf1_poke,
            tf3_hp, tf3_surv, tf3_poke, tf_scale,
        ],
        axis=-1,
    )
