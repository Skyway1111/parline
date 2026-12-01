"""Pure First-Principles Mechanistic Physics Engine (Zero Outcome Ingestion).

Evaluates 1v1 lanes, 2v2 duos, 3v3 Grubs trios, and 5v5 teamfight scaling curves (10m -> 40m)
strictly from League of Legends game rules, kit attributes, and combat physics:
  - Exact Riot base stats & P/Q/W/E/R spell kit attributes (ability_features.json)
  - Calculator-derived zero-item Lv3/Lv6, 1-item (k1), and 3-item (k3) combat anchors
  - Role gold/XP economy clocks & archetype item-cost progress (e.g. Ivern 2,250g items on jng gold)
  - Mobility-vs-Skillshot evasion physics (dashes & MS boosts dodge enemy skillshots & reposition)
  - Separate self-sustain (bruiser/fighter combat survival) vs ally-triage shielding (enchanter HSP)
  - Concave frontline spatial protection (0 -> 1 -> 2 frontliners protects backline; 3+ tanks lacks DPS)
  - Damage-carry AoE splash & AoE CC engage/peel physics
  - Adaptive enemy resistance itemization (Steelcaps vs 4-AD, Mercs/MR vs 3-AP)
  - Physical Gold-to-XP/Level coupling & Riot gold/fasting passives (TF, GP, Draven, Senna)

Gold-Par(t) is solved directly by vectorized bisection on P_5v5(t, G*) == 50% — zero win regressions!
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from parline.engine.spatial_fight import (
    _E_AOE_WC,
    _E_ATK_RNG,
    _E_LV3_DPS,
    _E_LV6_AR,
    _E_LV6_CC,
    _E_LV6_HP,
    _E_LV6_MR,
    _E_LV6_RM,
    _E_LV6_RP,
    _E_LV6_RT,
    _E_LV6_SUST,
    _I_AR1,
    _I_AR3,
    _I_CC1,
    _I_CC3,
    _I_ENG,
    _I_GSENS,
    _I_HP1,
    _I_HP3,
    _I_LE_UTIL,
    _I_MR1,
    _I_MR3,
    _I_PEN3,
    _I_RM1,
    _I_RM3,
    _I_RP1,
    _I_RP3,
    _I_RT1,
    _I_RT3,
    _I_SH_AF,
    _I_SH_AP,
    _I_SH_MF,
    _I_SH_MP,
    _I_SU1,
    _I_SU3,
    _run_lanchester_loop,
    _unpack_early,
    build_early_physics_table,
)
from parline.roles import ROLE_ORDER

_DATA_DIR = Path(__file__).resolve().parents[3] / "data"

# League of Legends rule-based role gold clocks (passive gold + waves + camps + support quest)
MILESTONES: tuple[int, ...] = (10, 15, 20, 25, 30, 35, 40)
_ROLE_GOLD_CLOCK: dict[int, np.ndarray] = {
    10: np.array([3500.0, 3350.0, 3550.0, 3550.0, 2300.0], dtype=np.float64),
    15: np.array([5600.0, 5200.0, 5700.0, 5850.0, 3550.0], dtype=np.float64),
    20: np.array([7900.0, 7250.0, 8000.0, 8450.0, 4800.0], dtype=np.float64),
    25: np.array([10300.0, 9350.0, 10400.0, 11100.0, 6050.0], dtype=np.float64),
    30: np.array([12700.0, 11400.0, 12800.0, 13700.0, 7250.0], dtype=np.float64),
    35: np.array([15000.0, 13400.0, 15100.0, 16100.0, 8400.0], dtype=np.float64),
    40: np.array([17000.0, 15200.0, 17100.0, 17800.0, 9500.0], dtype=np.float64),
}
_GOLD_DIFF_SHARE = np.array([0.22, 0.20, 0.23, 0.26, 0.09], dtype=np.float64)

# Literal Riot kit rules (zero win data!)
_RANGED_FORM_ATK: dict[str, float] = {
    "Jayce": 500.0,
    "Gnar": 450.0,
    "Nidalee": 525.0,
    "Elise": 550.0,
    "Kayle": 525.0,
}
_RANGE_STEROID_BONUS: dict[str, float] = {
    "Jinx": 140.0,
    "Kog'Maw": 160.0,
    "Tristana": 95.0,
    "Twitch": 130.0,
    "Senna": 60.0,
    "Kindred": 60.0,
    "Aphelios": 45.0,
}
_ENCHANTERS = frozenset({
    "Ivern", "Lulu", "Milio", "Nami", "Karma", "Janna", "Soraka",
    "Renata Glasc", "Yuumi", "Sona", "Seraphine", "Zilean", "Taric",
})
_TANK_ITEMIZERS = frozenset({
    "Ornn", "K'Sante", "Sion", "Maokai", "Sejuani", "Nautilus", "Alistar",
    "Leona", "Braum", "Rell", "Poppy", "Tahm Kench", "Skarner", "Cho'Gath",
    "Zac", "Amumu", "Shen", "Rakan", "Dr. Mundo", "Malphite", "Blitzcrank",
    "Thresh", "Taric", "Galio", "Gragas", "Gnar",
})
_INFINITE_STACKERS = frozenset({
    "Smolder", "Aurelion Sol", "Veigar", "Senna", "Nasus", "Kindred", "Sion", "Cho'Gath", "Bel'Veth", "Kayle", "Kassadin",
})
_GOLD_PASSIVE_15M: dict[str, float] = {
    "Twisted Fate": 420.0,
    "Gangplank": 280.0,
    "Draven": 180.0,
    "Pyke": 150.0,
}
_GLOBAL_MAP_CHAMPS: dict[str, float] = {
    "Twisted Fate": 1.00,
    "Shen": 0.95,
    "Galio": 0.85,
    "Nocturne": 0.85,
    "Pantheon": 0.80,
    "Taliyah": 0.80,
    "Ryze": 0.70,
    "Karthus": 0.65,
    "Gangplank": 0.60,
    "Ashe": 0.55,
    "Briar": 0.45,
    "Vex": 0.45,
    "Kled": 0.50,
    "Sion": 0.40,
    "Tahm Kench": 0.35,
    "Bard": 0.50,
}


def _sigmoid(x: np.ndarray | float) -> np.ndarray:
    arr = np.asarray(x, dtype=np.float64)
    return 1.0 / (1.0 + np.exp(-np.clip(arr, -25.0, 25.0)))


def _run_teamfight_sim(
    b: dict[str, np.ndarray],
    r: dict[str, np.ndarray],
    *,
    n_steps: int = 28,
    dt: float = 0.35,
    raw_window: float = 10.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """First-Principles Spatial-Temporal Lanchester Teamfight Simulator.

    Physical mechanisms:
      - Front-to-back engagement geometry (living frontliners shield backline carries)
      - Mobility-vs-Skillshot evasion (dashes & MS boosts dodge incoming enemy skillshots!)
      - Separate self-sustain (bruiser combat survival) vs ally-triage shielding (enchanter HSP)
      - Damage-carry AoE splash in 3v3/5v5
      - Living-ally armor/MR shred, % pen, peel CC uptime lockout, permanent death cutoff
    """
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

        dist = np.abs(pos_d[:, None, :] - pos_a[:, :, None])  # (B, K_atk, K_def)
        eff_dist = dist + (1.0 - alive_d)[:, None, :] * 1e6
        hp_frac_d = np.clip(hp_d / dfn["hp_max"], 0.0, 1.0)[:, None, :]
        # ONLY melee divers/assassins dive past frontliners; ranged ADCs & mages ALWAYS hit front-to-back!
        dive_bonus = (atk["dive_eng"][:, :, None] * 0.25 + atk["dive_mob"][:, :, None] * 85.0) * (1.0 - hp_frac_d * 0.35)
        tgt_idx = np.argmin(eff_dist - dive_bonus, axis=2)  # (B, K)
        tgt_dist = np.take_along_axis(dist, tgt_idx[:, :, None], axis=2)[..., 0]

        t_now = step_idx * dt
        tempo_mult = 1.22 if t_now < 2.8 else 0.90

        enemy_peel_cc = (dfn["cc"] * alive_d).sum(axis=1, keepdims=True) / max(1.0, float(K))
        peel_slow = 1.0 / (1.0 + 0.15 * enemy_peel_cc)
        dash_speed = (atk["dive_eng"] * 0.45 + atk["mob"] * 95.0) if t_now < 2.4 else (atk["mob"] * 35.0)
        move_step = (375.0 + dash_speed) * dt * peel_slow

        out_of_range = (tgt_dist > atk["rng"]).astype(dtype) * alive_a
        new_pos_a = pos_a + direction * move_step * out_of_range

        gap = np.maximum(tgt_dist - atk["rng"], 0.0)
        in_range_frac = np.exp(-((gap / 195.0) ** 2))
        cc_uptime = 1.0 - np.clip(0.065 * enemy_peel_cc, 0.0, 0.32)

        # Realistic shred uptime (~35% average uptime across a 10s fight, not permanent global map shred!)
        team_sh_ap = (atk["sh_ap"] * alive_a).max(axis=1, keepdims=True) * 0.45
        team_sh_af = np.minimum((atk["sh_af"] * alive_a).sum(axis=1, keepdims=True), 30.0) * 0.35
        team_sh_mp = (atk["sh_mp"] * alive_a).max(axis=1, keepdims=True) * 0.45
        team_sh_mf = np.minimum((atk["sh_mf"] * alive_a).sum(axis=1, keepdims=True), 30.0) * 0.35

        tgt_ar = np.take_along_axis(dfn["ar"], tgt_idx, axis=1)
        tgt_mr = np.take_along_axis(dfn["mr"], tgt_idx, axis=1)
        tgt_evade = np.take_along_axis(dfn["evasion"], tgt_idx, axis=1)

        eff_ar = np.maximum(tgt_ar * (1.0 - team_sh_ap) - team_sh_af, 0.0) * (1.0 - atk["pen"])
        eff_mr = np.maximum(tgt_mr * (1.0 - team_sh_mp) - team_sh_mf, 0.0) * (1.0 - atk["pen"] * 0.85)

        mit_p = 100.0 / (100.0 + eff_ar)
        mit_m = 100.0 / (100.0 + eff_mr)

        # Mobility-vs-Skillshot evasion: mobile champions dodge part of incoming skillshots & kite!
        hit_reliability = 1.0 - tgt_evade * atk["skillshot_frac"]

        # Realistic teamfight DPS realization (~52% of training-dummy DPS over a contested 10s fight)
        tick_scale = (dt / raw_window) * tempo_mult * alive_a * in_range_frac * cc_uptime * hit_reliability * 0.52
        dmg_per_atk = (atk["rp"] * mit_p + atk["rm"] * mit_m + atk["rt"]) * tick_scale

        dmg_to_def = np.zeros((B, K), dtype=dtype)
        np.add.at(dmg_to_def, (batch_rows, tgt_idx), dmg_per_atk)

        # Damage-carry AoE splash in 3v3 / 5v5
        if K >= 3:
            splash_frac = atk["aoe_splash"]
            sec_mat = eff_dist.copy()
            sec_mat[batch_rows, np.arange(K)[None, :], tgt_idx] += 1e5
            sec_idx = np.argmin(sec_mat, axis=2)
            sec_alive = np.take_along_axis(alive_d, sec_idx, axis=1)
            sec_dmg = dmg_per_atk * splash_frac * sec_alive
            np.add.at(dmg_to_def, (batch_rows, sec_idx), sec_dmg)

        # 1. Self-sustain (bruiser/fighter lifesteal & self-shields -> heals ONLY self!)
        heal_to_ally = atk["self_sust"] * alive_a * (dt / raw_window) * 0.62

        # 2. Ally-triage shields/heals (Enchanters/Protectors -> protects most-threatened living ally!)
        team_ally_sust = (atk["ally_sust"] * alive_a).sum(axis=1) * (dt / raw_window) * 0.72
        hp_frac_a = np.where(hp_a > 0.0, hp_a / atk["hp_max"], 10.0)
        heal_idx = np.argmin(hp_frac_a, axis=1)
        np.add.at(heal_to_ally, (np.arange(B), heal_idx), team_ally_sust)

        poke_tick = dmg_per_atk.sum(axis=1) if t_now <= 2.1 else np.zeros(B, dtype=dtype)
        return dmg_to_def, heal_to_ally, new_pos_a, poke_tick

    for step in range(n_steps):
        dmg_to_r, heal_b, next_pos_b, pb = _side_step(b, r, pos_b, pos_r, hp_b, hp_r, step, +1.0)
        dmg_to_b, heal_r, next_pos_r, pr = _side_step(r, b, pos_r, pos_b, hp_r, hp_b, step, -1.0)
        hp_b = np.maximum(np.where(hp_b > 0.0, np.minimum(hp_b - dmg_to_b + heal_b, b["hp_max"]), hp_b), 0.0)
        hp_r = np.maximum(np.where(hp_r > 0.0, np.minimum(hp_r - dmg_to_r + heal_r, r["hp_max"]), hp_r), 0.0)
        pos_b, pos_r = next_pos_b, next_pos_r
        poke_b = poke_b + pb
        poke_r = poke_r + pr

    # Remaining combat power (weighting survivors by their combat threat, not just raw tank HP!)
    b_alive = (hp_b > 0.0).astype(dtype)
    r_alive = (hp_r > 0.0).astype(dtype)
    hp_frac_b = hp_b.sum(axis=1) / np.maximum(b["hp_max"].sum(axis=1), 1.0)
    hp_frac_r = hp_r.sum(axis=1) / np.maximum(r["hp_max"].sum(axis=1), 1.0)
    # Living carry DPS ratio at fight end: surviving carries push towers/Baron, surviving 0-damage tanks don't!
    b_dps = b["rp"] + b["rm"] + b["rt"]
    r_dps = r["rp"] + r["rm"] + r["rt"]
    b_rem_dps = (b_dps * np.clip(hp_b / b["hp_max"], 0.0, 1.0)).sum(axis=1)
    r_rem_dps = (r_dps * np.clip(hp_r / r["hp_max"], 0.0, 1.0)).sum(axis=1)
    dps_rem_margin = (b_rem_dps - r_rem_dps) / np.maximum(b_rem_dps + r_rem_dps + 2500.0, 1.0)

    hp_margin = 0.45 * (hp_frac_b - hp_frac_r) + 0.55 * dps_rem_margin
    surv_diff = (b_alive.sum(axis=1) - r_alive.sum(axis=1)) / float(K)
    poke_edge = (poke_b - poke_r) / np.maximum(b["hp_max"].sum(axis=1) + r["hp_max"].sum(axis=1), 1.0)
    return hp_margin, surv_diff, poke_edge


@dataclass
class PhysicsDraftResult:
    """Complete pure-physics evaluation of a 5v5 draft."""

    blue: list[str]
    red: list[str]
    blue_win_pct: float
    even_gold_win_pct: dict[int, float]
    gold_par: dict[int, float]
    expected_gold: dict[int, float]
    par_arbitrage: dict[int, float]
    lane_1v1: list[dict[str, Any]]
    unit_skirmishes: list[dict[str, Any]]
    damage_profiles: dict[str, Any]
    teamfight_decomp: dict[str, float]


class PurePhysicsEngine:
    """Zero-outcome mechanistic League simulator (pure NumPy, vectorized)."""

    def __init__(self, data_dir: Path = _DATA_DIR):
        self.data_dir = Path(data_dir)
        sp_raw = json.loads((self.data_dir / "scaling_par_v1.json").read_text(encoding="utf-8"))
        self.champions: list[str] = list(sp_raw["champions"])
        self.id_of: dict[str, int] = {c: i for i, c in enumerate(self.champions)}
        self.unknown_id: int = len(self.champions)
        self.wp_table: np.ndarray = np.asarray(sp_raw["wp_table"], dtype=np.float64)
        self.early_table: np.ndarray = build_early_physics_table(
            self.champions,
            role_physics_path=self.data_dir / "role_economy_physics.json",
            ability_features_path=self.data_dir / "ability_features.json",
        ).astype(np.float64)

        ab_raw = json.loads((self.data_dir / "ability_features.json").read_text(encoding="utf-8"))
        self.ability_map: dict[str, dict[str, Any]] = ab_raw.get("champions", ab_raw)
        rp_raw = json.loads((self.data_dir / "role_economy_physics.json").read_text(encoding="utf-8"))
        self.role_econ_map: dict[str, dict[str, Any]] = rp_raw.get("champions", {})

        n = len(self.champions)
        self.item_cost = np.full((n + 1, 5), 3050.0, dtype=np.float64)
        self.is_enchanter = np.zeros(n + 1, dtype=np.float64)
        self.is_frontliner = np.zeros(n + 1, dtype=np.float64)
        self.has_summon_tank = np.zeros(n + 1, dtype=np.float64)
        self.is_stacker = np.zeros(n + 1, dtype=np.float64)
        self.is_ornn = np.zeros(n + 1, dtype=np.float64)
        self.is_senna = np.zeros(n + 1, dtype=np.float64)
        self.is_pyke = np.zeros(n + 1, dtype=np.float64)
        self.gold_passive_15m = np.zeros(n + 1, dtype=np.float64)
        self.global_reach = np.zeros(n + 1, dtype=np.float64)
        self.mobility = np.zeros(n + 1, dtype=np.float64)
        self.skillshot_frac = np.full(n + 1, 0.45, dtype=np.float64)
        self.defensive_tools = np.zeros(n + 1, dtype=np.float64)
        self.siege_waveclear = np.zeros(n + 1, dtype=np.float64)
        self.magic_share = np.zeros(n + 1, dtype=np.float64)
        self.true_atk_rng = np.full(n + 1, 175.0, dtype=np.float64)
        self.combat_rng = np.full(n + 1, 220.0, dtype=np.float64)
        self.ally_sust_base = np.zeros(n + 1, dtype=np.float64)
        self.ally_sust_ap = np.zeros(n + 1, dtype=np.float64)
        self.self_sust_base = np.zeros(n + 1, dtype=np.float64)
        self.aoe_cc = np.zeros(n + 1, dtype=np.float64)
        self.aoe_splash = np.zeros(n + 1, dtype=np.float64)
        self.ap_dps_ratio = np.zeros(n + 1, dtype=np.float64)
        self.late_scaling_slope = np.full(n + 1, 0.65, dtype=np.float64)
        self.crit_hypercarry = np.zeros(n + 1, dtype=np.float64)
        self.hp_per_lvl = np.full(n + 1, 100.0, dtype=np.float64)
        self.ar_per_lvl = np.full(n + 1, 4.4, dtype=np.float64)
        self.mr_per_lvl = np.full(n + 1, 1.8, dtype=np.float64)

        for i, ch in enumerate(self.champions):
            ab = self.ability_map.get(ch, {})
            self.hp_per_lvl[i] = float(ab.get("hp_per_level", 100.0) or 100.0)
            self.ar_per_lvl[i] = float(ab.get("armor_per_level", 4.4) or 4.4)
            self.mr_per_lvl[i] = float(ab.get("mr_per_level", 1.8) or 1.8)
            ms = float(ab.get("magic_damage_share", 0.0))
            atk = _RANGED_FORM_ATK.get(ch, float(ab.get("attack_range", 175.0)))
            self.magic_share[i] = ms
            self.true_atk_rng[i] = atk

            qwe = [float(ab.get(f"{s}_target_range", 0) or 0) for s in ("Q", "W", "E")]
            qwe_valid = [r for r in qwe if 150.0 <= r <= 1800.0]
            med_sp = float(np.median(qwe_valid)) if qwe_valid else atk

            steroid = _RANGE_STEROID_BONUS.get(ch, 0.0)
            if atk <= 250.0:
                c_rng = min(275.0, atk + 45.0)
            elif ms < 0.52:
                c_rng = min(740.0, atk + steroid)
            else:
                c_rng = float(np.clip(0.45 * atk + 0.55 * med_sp, 475.0, 760.0))
            self.combat_rng[i] = c_rng

            self.is_enchanter[i] = 1.0 if ch in _ENCHANTERS else 0.0
            rp_c = self.role_econ_map.get(ch) or self.role_econ_map.get(ch.replace("'", "")) or {}
            mmods = rp_c.get("monster_mods") or {}
            # Real combat-pet summoners (Daisy, Tibbers, Maiden) contribute extra frontline soak in 5v5!
            self.has_summon_tank[i] = 1.0 if (float(mmods.get("summon_tank", 0.0)) > 0.5 and ch in {"Ivern", "Annie", "Yorick", "Malzahar"}) else 0.0
            self.is_stacker[i] = 1.0 if ch in _INFINITE_STACKERS else 0.0
            self.is_ornn[i] = 1.0 if ch == "Ornn" else 0.0
            self.is_senna[i] = 1.0 if ch == "Senna" else 0.0
            self.is_pyke[i] = 1.0 if ch == "Pyke" else 0.0
            self.gold_passive_15m[i] = _GOLD_PASSIVE_15M.get(ch, 0.0)
            self.global_reach[i] = _GLOBAL_MAP_CHAMPS.get(ch, 0.0)

            dashes = sum(float(ab.get(f"{s}_has_dash", 0.0)) for s in ("P", "Q", "W", "E", "R"))
            ms_boost = sum(float(ab.get(f"{s}_has_ms_boost", 0.0)) for s in ("P", "Q", "W", "E", "R"))
            self.mobility[i] = min(1.8, 0.50 * dashes + 0.30 * ms_boost)

            sk_cnt = sum(float(ab.get(f"{s}_is_skillshot", 0.0)) for s in ("Q", "W", "E", "R"))
            # Auto-attack ADCs rely less on skillshots (~0.25) than artillery/skillshot mages (~0.85)
            base_sk = 0.22 if (atk >= 450.0 and ms < 0.45) else 0.35
            self.skillshot_frac[i] = float(np.clip(base_sk + 0.16 * sk_cnt, 0.18, 0.90))

            def_t = sum(
                float(ab.get(f"{s}_has_untargetable", 0.0))
                + float(ab.get(f"{s}_has_invulnerable", 0.0))
                + float(ab.get(f"{s}_has_damage_reduction", 0.0))
                + float(ab.get(f"{s}_has_spellshield", 0.0))
                + float(ab.get(f"{s}_has_projectile_block", 0.0))
                + float(ab.get(f"{s}_has_revive", 0.0))
                + 0.5 * float(ab.get(f"{s}_has_unstoppable", 0.0))
                + 0.35 * float(ab.get(f"{s}_has_stealth", 0.0))
                for s in ("P", "Q", "W", "E", "R")
            )
            self.defensive_tools[i] = min(2.0, def_t)

            hp3 = float(np.median(self.wp_table[i, :, _I_HP3]))
            ar3 = float(np.median(self.wp_table[i, :, _I_AR3]))
            is_fl = 1.0 if (
                ch in _TANK_ITEMIZERS or (atk <= 250.0 and (hp3 >= 2750.0 or ar3 >= 120.0))
            ) else 0.0
            self.is_frontliner[i] = is_fl

            ally_b = 0.0
            ally_ap = 0.0
            self_b = 0.0
            aoe_cc = 0.0
            aoe_dmg = 0.0
            ap_rat_s = 0.0
            for s in ("P", "Q", "W", "E", "R"):
                cd = float(ab.get(f"{s}_cooldown", 0) or 0)
                casts = 1.0 if s in ("P", "R") else (min(3.5, 10.0 / max(cd * 0.72, 2.5)) if cd > 0 else 0.0)
                sh = (
                    float(ab.get(f"{s}_shield_amount", 0) or 0)
                    + float(ab.get(f"{s}_heal_amount", 0) or 0)
                    + float(ab.get(f"{s}_hp_gain_flat", 0) or 0)
                )
                sh_hp = float(ab.get(f"{s}_shield_hp_pct", 0) or 0) * 20.0
                ap_s = float(ab.get(f"{s}_scaling_ap", 0) or 0) / 100.0
                ad_s = float(ab.get(f"{s}_scaling_ad", 0) or 0) / 100.0
                aff = float(ab.get(f"{s}_affects_allies", 0) or 0)
                if sh + sh_hp > 0:
                    if aff > 0:
                        ally_b += (sh + sh_hp) * casts
                        ally_ap += (ap_s if sh > 0 else 0.0) * casts
                    else:
                        self_b += (sh + sh_hp) * casts

                cc_s = float(ab.get(f"{s}_cc_hard_seconds", 0) or 0)
                is_aoe = float(ab.get(f"{s}_is_aoe", 0) or 0)
                rad = float(ab.get(f"{s}_effect_radius", 0) or 0)
                if cc_s > 0:
                    aoe_cc += cc_s * (1.45 if (is_aoe > 0 or rad >= 200) else 1.0)
                # Only real high-ratio carry AoE spells get multi-target splash (not tank utility AoE!)
                base_d = float(ab.get(f"{s}_base_damage", 0) or 0)
                if is_aoe > 0 and is_fl < 0.5 and (ap_s >= 0.50 or ad_s >= 0.65 or base_d >= 220.0):
                    aoe_dmg += (1.0 + 0.30 * min(rad, 500.0) / 500.0) * (1.1 if s == "R" else 0.7)
                if ap_s > 0 and cd > 0:
                    ap_rat_s += ap_s / max(cd * 0.72, 2.0) * (1.3 if is_aoe > 0 else 1.0)

            self.ally_sust_base[i] = min(2000.0, ally_b)
            self.ally_sust_ap[i] = min(3.5, ally_ap)
            self.self_sust_base[i] = min(1800.0, self_b)
            self.aoe_cc[i] = min(7.0, aoe_cc)
            self.aoe_splash[i] = min(0.18, 0.055 * aoe_dmg)
            self.ap_dps_ratio[i] = min(1.8, ap_rat_s)

            aoe_cnt = sum(float(ab.get(f"{s}_is_aoe", 0.0)) for s in ("Q", "W", "E", "R"))
            self.siege_waveclear[i] = (0.55 * aoe_cnt / 3.0) + (0.45 * min(c_rng, 760.0) / 760.0)

            as_l = float(ab.get("as_per_level", 2.0))
            is_ranged_ad = (atk >= 450.0 and ms < 0.45 and ch not in _ENCHANTERS)
            as_growth_norm = np.clip((as_l - 1.8) / 2.2, 0.0, 1.0)
            self.crit_hypercarry[i] = 1.0 if (is_ranged_ad and (steroid > 0 or as_growth_norm >= 0.45 or self.is_stacker[i] > 0)) else (0.5 if is_ranged_ad else 0.0)

            k1_med = float(np.median(self.wp_table[i, :, _I_RP1] + self.wp_table[i, :, _I_RM1] + self.wp_table[i, :, _I_RT1]))
            k3_med = float(np.median(self.wp_table[i, :, _I_RP3] + self.wp_table[i, :, _I_RM3] + self.wp_table[i, :, _I_RT3]))
            k3_k1 = k3_med / max(k1_med, 500.0)
            gsens_med = float(np.median(self.wp_table[i, :, _I_GSENS]))
            if self.is_stacker[i] > 0 or self.crit_hypercarry[i] >= 0.9:
                self.late_scaling_slope[i] = 0.78
            elif self.is_enchanter[i] > 0 or (self.ap_dps_ratio[i] >= 0.45 and self.aoe_splash[i] >= 0.08):
                self.late_scaling_slope[i] = 0.72
            elif gsens_med >= 0.90:
                # High combat-calculator gold-sensitivity carries (Viego, Kindred, Sivir, Yone, Gwen, etc.)
                self.late_scaling_slope[i] = 0.74
            elif is_fl > 0.5 and self.aoe_cc[i] >= 3.0:
                self.late_scaling_slope[i] = 0.62
            else:
                self.late_scaling_slope[i] = float(np.clip(0.42 + 0.12 * (k3_k1 - 1.3), 0.36, 0.68))

            for ri in range(5):
                if ch in _ENCHANTERS:
                    self.item_cost[i, ri] = 2250.0
                elif ri == 4 and ch in _TANK_ITEMIZERS:
                    self.item_cost[i, ri] = 2300.0
                elif ch in _TANK_ITEMIZERS:
                    self.item_cost[i, ri] = 2750.0
                elif ri == 3 and ms < 0.48:
                    self.item_cost[i, ri] = 3100.0
                elif ri == 4:
                    self.item_cost[i, ri] = 2850.0
                else:
                    self.item_cost[i, ri] = 3050.0

        for i, ch in enumerate(self.champions):
            if ch in _RANGED_FORM_ATK:
                self.early_table[i, _E_ATK_RNG] = _RANGED_FORM_ATK[ch]

    def _encode_batch(self, blue_rows: Sequence[Sequence[str]], red_rows: Sequence[Sequence[str]]) -> tuple[np.ndarray, np.ndarray]:
        b = len(blue_rows)
        ib = np.empty((b, 5), dtype=np.int64)
        ir = np.empty((b, 5), dtype=np.int64)
        for i in range(b):
            for ri in range(5):
                ib[i, ri] = self.id_of.get(blue_rows[i][ri], self.unknown_id)
                ir[i, ri] = self.id_of.get(red_rows[i][ri], self.unknown_id)
        return ib, ir

    def _side_state_at_time(
        self,
        ids: np.ndarray,
        minute: int,
        gold_delta_team: np.ndarray,
        opp_phys_share: np.ndarray,
        opp_mag_share: np.ndarray,
    ) -> dict[str, np.ndarray]:
        roles = np.arange(5)[None, :]
        wp = self.wp_table[ids, roles]
        ea = self.early_table[ids]

        base_g = _ROLE_GOLD_CLOCK[minute][None, :]
        has_ornn = self.is_ornn[ids].max(axis=1, keepdims=True)
        ornn_bonus_per_slot = has_ornn * np.clip((minute - 22.0) / 13.0, 0.0, 1.0) * 1000.0

        slot_gold_delta = gold_delta_team[:, None] * _GOLD_DIFF_SHARE[None, :]
        slot_gold = np.maximum(500.0, base_g + slot_gold_delta + ornn_bonus_per_slot)
        costs = self.item_cost[ids, roles]
        k_eff = np.clip((slot_gold - 1100.0) / costs, 0.0, 4.35)
        k_eff[:, 4] = np.minimum(k_eff[:, 4], 3.2)

        delta_lvl = np.clip(slot_gold_delta / 950.0, -2.5, 2.5)
        lvl_dmg_mult = np.clip(1.0 + 0.075 * delta_lvl, 0.72, 1.28)
        lslope = self.late_scaling_slope[ids]

        def _interp(v0: np.ndarray, v1: np.ndarray, v3: np.ndarray, slope_mult: np.ndarray | float = 0.65) -> np.ndarray:
            seg01 = v0 + (v1 - v0) * np.clip(k_eff, 0.0, 1.0)
            seg13 = v1 + (v3 - v1) * np.clip((k_eff - 1.0) / 2.0, 0.0, 1.0)
            slope3 = np.maximum(0.0, (v3 - v1) / 2.0) * slope_mult
            seg35 = v3 + slope3 * np.maximum(0.0, k_eff - 3.0)
            return np.where(k_eff <= 1.0, seg01, np.where(k_eff <= 3.0, seg13, seg35))

        rp = np.maximum(0.0, _interp(ea[..., _E_LV6_RP], wp[..., _I_RP1], wp[..., _I_RP3], slope_mult=lslope))
        rm = np.maximum(0.0, _interp(ea[..., _E_LV6_RM], wp[..., _I_RM1], wp[..., _I_RM3], slope_mult=lslope))
        rt = np.maximum(0.0, _interp(ea[..., _E_LV6_RT], wp[..., _I_RT1], wp[..., _I_RT3], slope_mult=lslope))

        stack_mult = 1.0 + self.is_stacker[ids] * np.clip((minute - 18.0) / 20.0, 0.0, 1.0) * 0.28
        crit_mult = 1.0 + self.crit_hypercarry[ids] * np.clip((k_eff - 2.2) / 1.8, 0.0, 1.1) * 0.16
        # Ranged spell-reliant mages deliver multi-target burst/zone value understated by 10s single-dummy AA DPS
        is_ranged_mage = ((self.true_atk_rng[ids] >= 425.0) & (self.magic_share[ids] >= 0.55) & (self.is_enchanter[ids] < 0.5)).astype(np.float64)
        mage_burst_mult = 1.0 + 0.30 * is_ranged_mage * self.magic_share[ids]
        dmg_mult = stack_mult * crit_mult * lvl_dmg_mult * mage_burst_mult
        rp = rp * dmg_mult
        rm = rm * dmg_mult
        rt = rt * dmg_mult

        hp = np.maximum(500.0, _interp(ea[..., _E_LV6_HP], wp[..., _I_HP1], wp[..., _I_HP3], slope_mult=0.52) + delta_lvl * self.hp_per_lvl[ids])
        # Combat pet summoners (Daisy, Tibbers, Maiden) soak extra frontline damage in teamfights
        summon_soak = self.has_summon_tank[ids] * (280.0 + 180.0 * np.clip(k_eff, 0.0, 4.0))
        hp = hp + summon_soak
        hp = np.where(self.is_pyke[ids] > 0.5, np.minimum(hp, 1650.0), hp)

        ar = np.maximum(20.0, _interp(ea[..., _E_LV6_AR], wp[..., _I_AR1], wp[..., _I_AR3], slope_mult=0.52) + delta_lvl * self.ar_per_lvl[ids])
        mr = np.maximum(24.0, _interp(ea[..., _E_LV6_MR], wp[..., _I_MR1], wp[..., _I_MR3], slope_mult=0.48) + delta_lvl * self.mr_per_lvl[ids])

        cc = np.clip(0.50 * _interp(ea[..., _E_LV6_CC], wp[..., _I_CC1], wp[..., _I_CC3], slope_mult=0.10) + 0.50 * self.aoe_cc[ids], 0.0, 6.5)

        is_fl = self.is_frontliner[ids]
        fl_count = (is_fl + 0.45 * self.has_summon_tank[ids]).sum(axis=1, keepdims=True)  # (B, 1)

        # Enchanter ally shielding requires a real frontline to multiply effective HP!
        ench = self.is_enchanter[ids]
        est_ap = np.where(self.magic_share[ids] >= 0.45, k_eff * 68.0, 0.0)
        ench_hsp = 1.0 + ench * np.clip(k_eff, 0.0, 4.2) * 0.22
        fl_shield_mult = 0.45 + 0.55 * np.clip(fl_count, 0.0, 2.0) / 2.0
        ally_sust = (self.ally_sust_base[ids] + self.ally_sust_ap[ids] * est_ap) * np.clip(0.45 + 0.26 * k_eff, 0.45, 1.75) * ench_hsp * fl_shield_mult

        calc_sust = np.maximum(0.0, _interp(ea[..., _E_LV6_SUST], wp[..., _I_SU1], wp[..., _I_SU3], slope_mult=0.55))
        raw_self = np.where(self.ally_sust_base[ids] > 100.0, self.self_sust_base[ids], np.maximum(self.self_sust_base[ids], calc_sust * 0.80))
        self_sust = np.minimum(raw_self, 0.48 * hp)

        hp = hp * (1.0 + 0.055 * self.defensive_tools[ids])

        # Adaptive enemy resistance itemization (Steelcaps + Frozen Heart/Randuin's vs 4-AD; Mercs + Kaenic vs 3-AP)
        adapt_scale = np.clip((minute - 10.0) / 18.0, 0.15, 1.0)
        heavy_ad = np.clip((opp_phys_share - 0.62) / 0.22, 0.0, 1.0)[:, None]
        heavy_ap = np.clip((opp_mag_share - 0.54) / 0.22, 0.0, 1.0)[:, None]
        ar = ar + heavy_ad * adapt_scale * (22.0 + 78.0 * is_fl)
        mr = mr + heavy_ap * adapt_scale * (20.0 + 68.0 * is_fl)

        pen = np.clip(wp[..., _I_PEN3] * np.clip((k_eff - 1.2) / 1.8, 0.0, 1.25), 0.0, 0.55)
        rng = self.combat_rng[ids]
        mob = self.mobility[ids]
        eng = np.clip(wp[..., _I_ENG], 0.0, 1200.0) * (1.0 + 0.18 * mob)
        evasion = np.clip(0.11 * mob + 0.04 * self.defensive_tools[ids], 0.0, 0.26)

        fl_buffer_mult = np.where(fl_count >= 2.0, 1.05, np.where(fl_count >= 1.0, 0.92, 0.58))
        is_melee = (self.true_atk_rng[ids] <= 250.0)
        is_melee_f = is_melee.astype(np.float64)
        # ONLY melee divers/assassins dive past frontlines; ranged carries & mages fight front-to-back!
        dive_eng = eng * is_melee_f
        dive_mob = mob * is_melee_f
        base_depth = np.where(
            is_fl > 0.5,
            100.0,
            np.where(is_melee, 138.0, 185.0 + 0.32 * np.maximum(0.0, rng - 450.0)),
        )
        depth = np.where(is_fl > 0.5, base_depth, base_depth * fl_buffer_mult)

        return {
            "rp": rp, "rm": rm, "rt": rt,
            "hp_max": hp, "ar": ar, "mr": mr,
            "pen": pen, "cc": cc,
            "self_sust": self_sust,
            "ally_sust": ally_sust,
            "aoe_splash": self.aoe_splash[ids],
            "rng": rng, "eng": eng, "mob": mob,
            "dive_eng": dive_eng, "dive_mob": dive_mob,
            "evasion": evasion,
            "skillshot_frac": self.skillshot_frac[ids],
            "sh_ap": np.clip(wp[..., _I_SH_AP], 0.0, 0.45),
            "sh_af": np.clip(wp[..., _I_SH_AF], 0.0, 40.0),
            "sh_mp": np.clip(wp[..., _I_SH_MP], 0.0, 0.45),
            "sh_mf": np.clip(wp[..., _I_SH_MF], 0.0, 40.0),
            "depth": depth,
            "k_eff": k_eff,
            "fl_count": fl_count[:, 0],
            "ench_count": ench.sum(axis=1),
        }

    def _raw_damage_shares(self, ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        roles = np.arange(5)[None, :]
        wp = self.wp_table[ids, roles]
        p = np.maximum(0.0, wp[..., _I_RP3]).sum(axis=1)
        m = np.maximum(0.0, wp[..., _I_RM3]).sum(axis=1)
        t = np.maximum(0.0, wp[..., _I_RT3]).sum(axis=1)
        tot = np.maximum(1.0, p + m + t)
        return p / tot, m / tot

    def simulate_5v5_win_logit(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        minute: int,
        gold_diff_blue: np.ndarray,
    ) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        """Simulate a coupled 5v5 teamfight + macro layer at ``(minute, gold_diff_blue)`` -> Blue win logit."""
        bp_sh, bm_sh = self._raw_damage_shares(ib)
        rp_sh, rm_sh = self._raw_damage_shares(ir)

        sb = self._side_state_at_time(ib, minute, +0.5 * gold_diff_blue, rp_sh, rm_sh)
        sr = self._side_state_at_time(ir, minute, -0.5 * gold_diff_blue, bp_sh, bm_sh)

        hp_margin, surv_diff, poke_edge = _run_teamfight_sim(sb, sr, n_steps=28, dt=0.35, raw_window=10.0)

        # Explicit First-Principles Macro & Comp-Architecture Levers:
        # 1. Global / semi-global map reach (strongest 10m -> 25m)
        glob_w = max(0.30, 1.0 - max(0.0, minute - 20.0) / 30.0)
        macro_global = (self.global_reach[ib].sum(axis=1) - self.global_reach[ir].sum(axis=1)) * 0.08 * glob_w

        # 2. Concave Frontline Architecture:
        #    0 frontliners = facecheck collapse (-0.24)
        #    1-3 frontliners with >=2 carries = healthy pro front-to-back architecture
        #    4+ frontliners = no-damage tank stack penalty (-0.14 per extra tank beyond 3)
        #    Double-enchanter with <=1 frontliner = zero-engage trap (-0.24)
        def _fl_arch_tax(fl_c: np.ndarray, ench_c: np.ndarray) -> np.ndarray:
            no_fl = np.where(fl_c < 1.0, 0.24, 0.0)
            too_many_fl = np.maximum(0.0, fl_c - 3.0) * 0.14
            dbl_ench = np.where((ench_c >= 2.0) & (fl_c <= 1.5), 0.24, 0.0)
            return no_fl + too_many_fl + dbl_ench

        macro_frontline = _fl_arch_tax(sr["fl_count"], sr["ench_count"]) - _fl_arch_tax(sb["fl_count"], sb["ench_count"])

        # 3. Map & Objective Mobility Tempo (rotations, flanking, River/Baron access, escaping picks!)
        macro_mobility = (self.mobility[ib].sum(axis=1) - self.mobility[ir].sum(axis=1)) * 0.028

        # 4. Teamwide AoE CC engage/pick reliability
        cc_w = np.clip((minute - 10.0) / 20.0, 0.35, 1.10)
        macro_engage_cc = (self.aoe_cc[ib].sum(axis=1) - self.aoe_cc[ir].sum(axis=1)) * 0.014 * cc_w

        # 5. Enchanter + Frontline + Carry scaling synergy (protect-the-carry capstone!)
        t_late = np.clip((minute - 14.0) / 18.0, 0.10, 1.35)
        b_ench_syn = np.minimum(sb["ench_count"], 1.0) * np.minimum(sb["fl_count"], 2.0) * 0.065 * t_late
        r_ench_syn = np.minimum(sr["ench_count"], 1.0) * np.minimum(sr["fl_count"], 2.0) * 0.065 * t_late
        macro_ench_syn = b_ench_syn - r_ench_syn

        # 6. Heavy single-damage-type tax (4-AD Steelcaps/FH/Randuin's or 3-AP Mercs/Kaenic collapse)
        b_mono_tax = (np.clip((bp_sh - 0.70) / 0.16, 0.0, 1.0) * 0.18 + np.clip((bm_sh - 0.62) / 0.16, 0.0, 1.0) * 0.18) * np.clip((minute - 12.0) / 16.0, 0.2, 1.0)
        r_mono_tax = (np.clip((rp_sh - 0.70) / 0.16, 0.0, 1.0) * 0.18 + np.clip((rm_sh - 0.62) / 0.16, 0.0, 1.0) * 0.18) * np.clip((minute - 12.0) / 16.0, 0.2, 1.0)
        macro_damage_mix = r_mono_tax - b_mono_tax

        # 7. Ornn Masterwork late-game team itemization spike (+5,000g free team stats by 35m!)
        ornn_w = np.clip((minute - 22.0) / 14.0, 0.0, 1.0)
        macro_ornn = (self.is_ornn[ib].max(axis=1) - self.is_ornn[ir].max(axis=1)) * 0.18 * ornn_w

        # 8. Dimensional Lanchester Economy Law (map control, vision push, tower space, item spikes):
        #    Fractional wealth advantage ΔG / G_team(t) gives ~+0.32 total logit per +1,000g at 25m
        #    and ~+0.22 logit per +1,000g at 35m (pure dimensional analysis, zero outcome fitting!)
        g_team_total = float(_ROLE_GOLD_CLOCK[minute].sum())
        macro_gold_tempo = 11.5 * (gold_diff_blue / g_team_total)

        combat_logit = 0.42 * hp_margin + 0.16 * surv_diff + 0.25 * poke_edge
        macro_logit = (
            macro_global
            + macro_frontline
            + macro_mobility
            + macro_engage_cc
            + macro_ench_syn
            + macro_damage_mix
            + macro_ornn
            + macro_gold_tempo
        )
        total_logit = combat_logit + macro_logit

        return total_logit, {
            "hp_margin": hp_margin,
            "surv_diff": surv_diff,
            "poke_edge": poke_edge,
            "combat_logit": combat_logit,
            "macro_logit": macro_logit,
            "macro_global": macro_global,
            "macro_mobility": macro_mobility,
            "macro_engage_cc": macro_engage_cc,
            "macro_frontline": macro_frontline,
            "macro_damage_mix": macro_damage_mix,
        }

    def solve_gold_par(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        minute: int,
        *,
        n_iters: int = 10,
    ) -> np.ndarray:
        """Solve exact Gold-Par G*(t) where P_5v5(Blue, Red, t, G*) == 50% via vectorized bisection."""
        B = ib.shape[0]
        lo = np.full(B, -9000.0, dtype=np.float64)
        hi = np.full(B, +9000.0, dtype=np.float64)
        for _ in range(n_iters):
            mid = 0.5 * (lo + hi)
            logit, _ = self.simulate_5v5_win_logit(ib, ir, minute, mid)
            hi = np.where(logit > 0.0, mid, hi)
            lo = np.where(logit <= 0.0, mid, lo)
        return 0.5 * (lo + hi)

    def evaluate_lanes_1v1(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Pure-physics 1v1 lane evaluation across all 5 roles -> ``(gd15_per_role (B,5), lane_score (B,5))``."""
        B = ib.shape[0]
        roles = np.arange(5)[None, :]
        b_wp = self.wp_table[ib, roles]
        r_wp = self.wp_table[ir, roles]
        b_ea = self.early_table[ib]
        r_ea = self.early_table[ir]

        gd15 = np.zeros((B, 5), dtype=np.float64)
        scores = np.zeros((B, 5), dtype=np.float64)

        b_k1_dmg = np.maximum(1.0, b_wp[..., _I_RP1] + b_wp[..., _I_RM1] + b_wp[..., _I_RT1])
        r_k1_dmg = np.maximum(1.0, r_wp[..., _I_RP1] + r_wp[..., _I_RM1] + r_wp[..., _I_RT1])

        # TOP (0): Ranged harass + Strongside carry/plate economy vs Weakside tank + Lv3 duel
        top3_hp, _, top3_poke = _run_lanchester_loop(
            _unpack_early(b_ea[:, 0:1, :], b_wp[:, 0:1, :], level=3),
            _unpack_early(r_ea[:, 0:1, :], r_wp[:, 0:1, :], level=3),
            n_steps=16, dt=0.30,
        )
        top_rng_edge = np.clip((self.true_atk_rng[ib[:, 0]] - self.true_atk_rng[ir[:, 0]]) / 275.0, -1.3, 1.3)
        top_econ_carry = (
            0.45 * np.clip((b_wp[:, 0, _I_GSENS] - r_wp[:, 0, _I_GSENS]) / 0.85, -1.2, 1.2)
            + 0.35 * np.clip((b_k1_dmg[:, 0] - r_k1_dmg[:, 0]) / 1600.0, -1.2, 1.2)
            - 0.40 * (self.is_frontliner[ib[:, 0]] - self.is_frontliner[ir[:, 0]])
        )
        s_top = 0.50 * top_rng_edge + 0.60 * top_econ_carry + 0.16 * top3_hp + 0.14 * top3_poke
        scores[:, 0] = s_top
        gd15[:, 0] = np.clip(s_top * 520.0 + (self.gold_passive_15m[ib[:, 0]] - self.gold_passive_15m[ir[:, 0]]), -950.0, 950.0)

        # JUNGLE (1): Carry full-clear farm economy vs Low-Econ Tank/Utility camp donation
        jg_gsens = np.clip((b_wp[:, 1, _I_GSENS] - r_wp[:, 1, _I_GSENS]) / 0.70, -1.3, 1.3)
        jg_le_inv = np.clip((r_wp[:, 1, _I_LE_UTIL] - b_wp[:, 1, _I_LE_UTIL]) / 420.0, -1.2, 1.2)
        jg_k1_dps = np.clip((b_k1_dmg[:, 1] - r_k1_dmg[:, 1]) / 1400.0, -1.2, 1.2)
        jg_fl_inv = (self.is_frontliner[ir[:, 1]] + self.is_enchanter[ir[:, 1]]) - (self.is_frontliner[ib[:, 1]] + self.is_enchanter[ib[:, 1]])
        s_jg = 0.42 * jg_gsens + 0.32 * jg_le_inv + 0.30 * jg_k1_dps + 0.28 * jg_fl_inv
        scores[:, 1] = s_jg
        gd15[:, 1] = np.clip(s_jg * 430.0, -750.0, 750.0)

        # MID (2): Range + Waveclear + Carry farming economy + Loaded Dice passive
        mid3_hp, _, mid3_poke = _run_lanchester_loop(
            _unpack_early(b_ea[:, 2:3, :], b_wp[:, 2:3, :], level=3),
            _unpack_early(r_ea[:, 2:3, :], r_wp[:, 2:3, :], level=3),
            n_steps=16, dt=0.30,
        )
        mid_rng = np.clip((self.combat_rng[ib[:, 2]] - self.combat_rng[ir[:, 2]]) / 320.0, -1.2, 1.2)
        mid_wc = np.clip((b_ea[:, 2, _E_AOE_WC] - r_ea[:, 2, _E_AOE_WC]) / 2.5, -1.0, 1.0)
        mid_econ = (
            0.38 * np.clip((b_wp[:, 2, _I_GSENS] - r_wp[:, 2, _I_GSENS]) / 0.80, -1.2, 1.2)
            + 0.32 * np.clip((r_wp[:, 2, _I_LE_UTIL] - b_wp[:, 2, _I_LE_UTIL]) / 450.0, -1.0, 1.0)
            - 0.30 * (self.is_frontliner[ib[:, 2]] - self.is_frontliner[ir[:, 2]])
        )
        s_mid = 0.35 * mid_rng + 0.25 * mid_wc + 0.48 * mid_econ + 0.16 * mid3_hp + 0.14 * mid3_poke
        scores[:, 2] = s_mid
        gd15[:, 2] = np.clip(s_mid * 360.0 + (self.gold_passive_15m[ib[:, 2]] - self.gold_passive_15m[ir[:, 2]]), -800.0, 800.0)

        # BOT (3) & SUPPORT (4): 2v2 Lv3 + Range + Wave push + Senna Fasting Rule
        bot3_hp, _, bot3_poke = _run_lanchester_loop(
            _unpack_early(b_ea[:, 3:5, :], b_wp[:, 3:5, :], level=3),
            _unpack_early(r_ea[:, 3:5, :], r_wp[:, 3:5, :], level=3),
            n_steps=18, dt=0.30,
        )
        bot_rng = np.clip((self.true_atk_rng[ib[:, 3]] - self.true_atk_rng[ir[:, 3]]) / 120.0, -1.3, 1.3)
        sup_rng = np.clip((self.true_atk_rng[ib[:, 4]] - self.true_atk_rng[ir[:, 4]]) / 320.0, -1.3, 1.3)
        bot_wc = np.clip((b_ea[:, 3, _E_AOE_WC] - r_ea[:, 3, _E_AOE_WC]) / 2.2, -1.0, 1.0)
        bot_dps3 = np.clip((b_ea[:, 3, _E_LV3_DPS] - r_ea[:, 3, _E_LV3_DPS]) / 25.0, -1.1, 1.1)

        b_fasting = self.is_senna[ib[:, 3]]
        r_fasting = self.is_senna[ir[:, 3]]
        senna_bot_shift = (r_fasting - b_fasting) * 1050.0
        senna_sup_shift = (b_fasting - r_fasting) * 650.0

        s_bot = 0.42 * bot_rng + 0.25 * bot_wc + 0.22 * bot_dps3 + 0.22 * bot3_hp + 0.16 * bot3_poke
        s_sup = 0.55 * sup_rng + 0.25 * bot3_hp + 0.18 * bot3_poke
        scores[:, 3] = s_bot
        scores[:, 4] = s_sup
        gd15[:, 3] = np.clip(s_bot * 340.0 + senna_bot_shift + (self.gold_passive_15m[ib[:, 3]] - self.gold_passive_15m[ir[:, 3]]), -1350.0, 1350.0)
        gd15[:, 4] = np.clip(s_sup * 210.0 + senna_sup_shift + (self.gold_passive_15m[ib[:, 4]] - self.gold_passive_15m[ir[:, 4]]), -800.0, 800.0)

        return gd15, scores

    def evaluate_units_skirmish(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
    ) -> dict[str, dict[str, np.ndarray]]:
        """Coupled 2v2 and 3v3 15m Lanchester skirmish simulations (zero empirical tables!)."""
        bp_sh, bm_sh = self._raw_damage_shares(ib)
        rp_sh, rm_sh = self._raw_damage_shares(ir)
        z0 = np.zeros(ib.shape[0], dtype=np.float64)
        sb15 = self._side_state_at_time(ib, 15, z0, rp_sh, rm_sh)
        sr15 = self._side_state_at_time(ir, 15, z0, bp_sh, bm_sh)

        def _slice_state(st: dict[str, np.ndarray], idxs: list[int]) -> dict[str, np.ndarray]:
            return {k: v[:, idxs] for k, v in st.items() if v.ndim == 2}

        out: dict[str, dict[str, np.ndarray]] = {}
        unit_defs = (
            ("top_jng", [0, 1], 190.0),
            ("mid_jng", [2, 1], 210.0),
            ("bot_sup", [3, 4], 180.0),
            ("jng_sup", [1, 4], 160.0),
            ("top_jng_mid_trio", [0, 1, 2], 260.0),
        )
        for key, idxs, gd_scale in unit_defs:
            sub_b = _slice_state(sb15, idxs)
            sub_r = _slice_state(sr15, idxs)

            if len(idxs) == 3:
                b_m = sub_b["rm"].sum(axis=1) / np.maximum(1.0, (sub_b["rp"] + sub_b["rm"] + sub_b["rt"]).sum(axis=1))
                r_m = sub_r["rm"].sum(axis=1) / np.maximum(1.0, (sub_r["rp"] + sub_r["rm"] + sub_r["rt"]).sum(axis=1))
                b_p = sub_b["rp"].sum(axis=1) / np.maximum(1.0, (sub_b["rp"] + sub_b["rm"] + sub_b["rt"]).sum(axis=1))
                r_p = sub_r["rp"].sum(axis=1) / np.maximum(1.0, (sub_r["rp"] + sub_r["rm"] + sub_r["rt"]).sum(axis=1))
                sub_r["mr"] = sub_r["mr"] + np.clip((b_m - 0.62) / 0.25, 0.0, 1.0)[:, None] * 26.0
                sub_b["mr"] = sub_b["mr"] + np.clip((r_m - 0.62) / 0.25, 0.0, 1.0)[:, None] * 26.0
                sub_r["ar"] = sub_r["ar"] + np.clip((b_p - 0.72) / 0.22, 0.0, 1.0)[:, None] * 22.0
                sub_b["ar"] = sub_b["ar"] + np.clip((r_p - 0.72) / 0.22, 0.0, 1.0)[:, None] * 22.0

            hp_m, surv_d, poke_e = _run_teamfight_sim(sub_b, sub_r, n_steps=24, dt=0.30, raw_window=10.0)

            b_cc_burst = np.minimum(sub_b["cc"].sum(axis=1), 6.0) * (sub_b["rp"] + sub_b["rm"] + sub_b["rt"]).sum(axis=1) / 14000.0
            r_cc_burst = np.minimum(sub_r["cc"].sum(axis=1), 6.0) * (sub_r["rp"] + sub_r["rm"] + sub_r["rt"]).sum(axis=1) / 14000.0
            cc_chain = np.clip((b_cc_burst - r_cc_burst) * 0.14, -0.25, 0.25)

            margin = 1.15 * hp_m + 0.35 * surv_d + 0.50 * poke_e + cc_chain
            win_pct = _sigmoid(margin) * 100.0
            out[key] = {
                "fight_win_pct": win_pct,
                "delta_gd15": np.clip(margin * gd_scale, -450.0, 450.0),
                "hp_margin": hp_m,
            }
        return out

    def batch_predict(
        self,
        blue_rows: Sequence[Sequence[str]],
        red_rows: Sequence[Sequence[str]],
        *,
        compute_par: bool = True,
    ) -> dict[str, np.ndarray]:
        """Fast vectorized pure-physics evaluation for validation & search (~0.4ms/draft)."""
        ib, ir = self._encode_batch(blue_rows, red_rows)
        lane_gd15, lane_scores = self.evaluate_lanes_1v1(ib, ir)
        units = self.evaluate_units_skirmish(ib, ir)

        glob_gd15 = (self.global_reach[ib].sum(axis=1) - self.global_reach[ir].sum(axis=1)) * 110.0
        exp_gd15 = lane_gd15.sum(axis=1) + 0.40 * units["top_jng_mid_trio"]["delta_gd15"] + glob_gd15
        # Projected 25m gold propagates 15m lane + Grubs/global tempo (no circular 5v5 logit double-counting!)
        siege_gd = (self.siege_waveclear[ib].sum(axis=1) - self.siege_waveclear[ir].sum(axis=1)) * 90.0
        exp_gd25 = np.clip(exp_gd15 * 1.25 + siege_gd + glob_gd15 * 0.60, -2800.0, 2800.0)

        win_logit_25, _ = self.simulate_5v5_win_logit(ib, ir, 25, exp_gd25)
        even_logit_25, _ = self.simulate_5v5_win_logit(ib, ir, 25, np.zeros(len(blue_rows)))
        even_logit_40, _ = self.simulate_5v5_win_logit(ib, ir, 40, np.zeros(len(blue_rows)))
        par25 = self.solve_gold_par(ib, ir, 25, n_iters=9) if compute_par else np.zeros(len(blue_rows), dtype=np.float64)

        return {
            "blue_win_pct": _sigmoid(win_logit_25) * 100.0,
            "even_win_25m": _sigmoid(even_logit_25) * 100.0,
            "even_win_40m": _sigmoid(even_logit_40) * 100.0,
            "exp_gd15": exp_gd15,
            "exp_gd25": exp_gd25,
            "par25": par25,
            "arb25": exp_gd25 - par25,
            "lane_gd15": lane_gd15,
            "lane_scores": lane_scores,
            "trio_gd15": units["top_jng_mid_trio"]["delta_gd15"],
            "trio_win_pct": units["top_jng_mid_trio"]["fight_win_pct"],
        }

    def evaluate_draft(self, blue_5: Sequence[str], red_5: Sequence[str]) -> PhysicsDraftResult:
        """Full 10m -> 40m pure-physics breakdown for a single 5v5 draft."""
        ib, ir = self._encode_batch([blue_5], [red_5])
        lane_gd15, lane_scores = self.evaluate_lanes_1v1(ib, ir)
        units = self.evaluate_units_skirmish(ib, ir)

        glob_gd15 = float((self.global_reach[ib].sum() - self.global_reach[ir].sum()) * 110.0)
        exp15 = float(lane_gd15[0].sum() + 0.40 * units["top_jng_mid_trio"]["delta_gd15"][0] + glob_gd15)
        siege_gd = float((self.siege_waveclear[ib].sum() - self.siege_waveclear[ir].sum()) * 90.0)
        exp25 = float(np.clip(exp15 * 1.25 + siege_gd + glob_gd15 * 0.60, -2800.0, 2800.0))
        exp_gold = {
            10: round(exp15 * 0.58, 0),
            15: round(exp15, 0),
            20: round(0.5 * (exp15 + exp25), 0),
            25: round(exp25, 0),
        }

        even_wp: dict[int, float] = {}
        gold_par: dict[int, float] = {}
        par_arb: dict[int, float] = {}
        for m in MILESTONES:
            ev_l, _ = self.simulate_5v5_win_logit(ib, ir, m, np.array([0.0]))
            even_wp[m] = round(float(_sigmoid(ev_l[0]) * 100.0), 1)
            gp = float(self.solve_gold_par(ib, ir, m, n_iters=10)[0])
            gold_par[m] = round(gp, 0)
            if m in exp_gold:
                par_arb[m] = round(exp_gold[m] - gp, 0)

        final_logit, decomp = self.simulate_5v5_win_logit(ib, ir, 25, np.array([exp25]))
        blue_wp = round(float(_sigmoid(final_logit[0]) * 100.0), 2)

        lane_rows = [
            {
                "role": ROLE_ORDER[ri],
                "blue": blue_5[ri],
                "red": red_5[ri],
                "delta_gd15": round(float(lane_gd15[0, ri]), 1),
                "lane_win_pct": round(float(_sigmoid(lane_scores[0, ri] * 1.1) * 100.0), 1),
            }
            for ri in range(5)
        ]
        unit_rows = [
            {
                "unit": k,
                "fight_win_pct": round(float(v["fight_win_pct"][0]), 1),
                "delta_gd15": round(float(v["delta_gd15"][0]), 1),
            }
            for k, v in units.items()
        ]
        bp_sh, bm_sh = self._raw_damage_shares(ib)
        rp_sh, rm_sh = self._raw_damage_shares(ir)

        return PhysicsDraftResult(
            blue=list(blue_5),
            red=list(red_5),
            blue_win_pct=blue_wp,
            even_gold_win_pct=even_wp,
            gold_par=gold_par,
            expected_gold=exp_gold,
            par_arbitrage=par_arb,
            lane_1v1=lane_rows,
            unit_skirmishes=unit_rows,
            damage_profiles={
                "blue_phys_pct": round(float(bp_sh[0] * 100.0), 1),
                "blue_magic_pct": round(float(bm_sh[0] * 100.0), 1),
                "red_phys_pct": round(float(rp_sh[0] * 100.0), 1),
                "red_magic_pct": round(float(rm_sh[0] * 100.0), 1),
            },
            teamfight_decomp={k: round(float(v[0]), 3) for k, v in decomp.items()},
        )

    def get_kit_profile(self, champion: str, role: str) -> dict[str, Any]:
        """Pure-kit physical profile of a champion in a given role (zero win data)."""
        ri = ROLE_ORDER.index(role) if role in ROLE_ORDER else 0
        cid = self.id_of.get(champion, self.unknown_id)
        wp = self.wp_table[cid, ri]
        rp3, rm3, rt3 = float(max(0.0, wp[_I_RP3])), float(max(0.0, wp[_I_RM3])), float(max(0.0, wp[_I_RT3]))
        tot3 = max(1.0, rp3 + rm3 + rt3)
        tags: list[str] = []
        if self.is_frontliner[cid] > 0.5:
            tags.append("Frontliner")
        if self.is_enchanter[cid] > 0.5:
            tags.append("Enchanter")
        if self.has_summon_tank[cid] > 0.5:
            tags.append("Summon Frontline")
        if self.is_stacker[cid] > 0.5:
            tags.append("Infinite Stacker")
        if self.crit_hypercarry[cid] >= 0.9:
            tags.append("Hypercarry")
        if self.global_reach[cid] >= 0.45:
            tags.append("Global Reach")
        if self.is_ornn[cid] > 0.5:
            tags.append("Masterwork Upgrades")
        if self.is_senna[cid] > 0.5:
            tags.append("Fasting Soul Economy")
        if self.aoe_cc[cid] >= 3.5:
            tags.append("Heavy AoE CC")
        if self.mobility[cid] >= 1.1:
            tags.append("High Mobility")

        item_cost = float(self.item_cost[cid, ri])
        gold_25m = float(_ROLE_GOLD_CLOCK[25][ri])
        items_25m = round(max(0.5, (gold_25m - 1100.0) / item_cost), 2)

        return {
            "champion": champion,
            "role": role,
            "damage_mix": {
                "phys_pct": round(rp3 / tot3 * 100.0, 1),
                "magic_pct": round(rm3 / tot3 * 100.0, 1),
                "true_pct": round(rt3 / tot3 * 100.0, 1),
            },
            "attack_range": int(round(float(self.true_atk_rng[cid]))),
            "combat_range": int(round(float(self.combat_rng[cid]))),
            "item_cost": int(round(item_cost)),
            "items_at_25m": items_25m,
            "aoe_cc_sec": round(float(self.aoe_cc[cid]), 2),
            "mobility_score": round(float(self.mobility[cid]), 2),
            "ally_shield_heal_10s": int(round(float(self.ally_sust_base[cid]))),
            "self_sustain_10s": int(round(float(self.self_sust_base[cid]))),
            "global_reach": round(float(self.global_reach[cid]), 2),
            "defensive_tools": round(float(self.defensive_tools[cid]), 2),
            "is_frontliner": bool(self.is_frontliner[cid] > 0.5),
            "is_enchanter": bool(self.is_enchanter[cid] > 0.5),
            "tags": tags,
        }

    def evaluate_champion_dossier(
        self,
        champion: str,
        role: str,
        role_opponents: Sequence[str],
        partner_pools: dict[str, Sequence[str]],
    ) -> dict[str, Any]:
        """100% Pure-Physics Champion Dossier: scaling curve, 1v1 lane physics, and 2nd-order partner synergies."""
        ri = ROLE_ORDER.index(role) if role in ROLE_ORDER else 0
        # 4-comp balanced pro benchmark ensemble so no single mirror opponent skews the standalone curve!
        benchmarks = [
            ["Renekton", "Vi", "Orianna", "Kai'Sa", "Nautilus"],
            ["Gnar", "Xin Zhao", "Ahri", "Xayah", "Rell"],
            ["Aatrox", "Wukong", "Syndra", "Varus", "Leona"],
            ["Jax", "Lee Sin", "Taliyah", "Ezreal", "Thresh"],
        ]
        # Replace if champion itself appears in a benchmark slot
        fallbacks = ["Camille", "Jarvan IV", "Viktor", "Sivir", "Braum"]
        clean_bench = []
        for comp in benchmarks:
            row = list(comp)
            if row[ri] == champion:
                row[ri] = fallbacks[ri]
            clean_bench.append(row)

        # 1. Standalone 10m -> 40m Scaling Curve (averaged across 4 balanced pro comps!)
        b_self_rows = []
        for comp in clean_bench:
            row = list(comp)
            row[ri] = champion
            b_self_rows.append(row)
        ib_s, ir_s = self._encode_batch(b_self_rows, clean_bench)
        z0_4 = np.zeros(len(clean_bench), dtype=np.float64)
        even_curve: dict[str, float] = {}
        par_curve: dict[str, float] = {}
        for m in MILESTONES:
            l_m, _ = self.simulate_5v5_win_logit(ib_s, ir_s, m, z0_4)
            even_curve[f"{m}m"] = round(float(_sigmoid(l_m).mean() * 100.0), 1)
            par_curve[f"{m}m"] = round(float(self.solve_gold_par(ib_s, ir_s, m, n_iters=10).mean()), 0)

        e15, e25, e35, e40 = even_curve["15m"], even_curve["25m"], even_curve["35m"], even_curve["40m"]
        slope = e35 - e15
        if e25 < e15 - 0.8 and e40 > e25 + 1.5:
            curve_shape = "U-Shaped Capstone"
        elif slope >= 1.8:
            curve_shape = "Late-Game Scaler"
        elif slope <= -1.8:
            curve_shape = "Early-Game Tempo"
        elif e25 > e15 + 1.0 and e25 > e40 + 1.0:
            curve_shape = "Mid-Game Spike"
        else:
            curve_shape = "Balanced Curve"

        # 2. Pure-Physics 1v1 Lane Matchups against all role opponents (vectorized!)
        neutral = clean_bench[0]
        opps = [c for c in role_opponents if c != champion and c in self.id_of]
        matchups: list[dict[str, Any]] = []
        if opps:
            b_rows, r_rows = [], []
            for opp in opps:
                bb = list(neutral)
                rr = list(neutral)
                bb[ri] = champion
                rr[ri] = opp
                b_rows.append(bb)
                r_rows.append(rr)
            ib_m, ir_m = self._encode_batch(b_rows, r_rows)
            gd_m, sc_m = self.evaluate_lanes_1v1(ib_m, ir_m)
            l25_m, _ = self.simulate_5v5_win_logit(ib_m, ir_m, 25, gd_m[:, ri] * 1.15)
            for idx, opp in enumerate(opps):
                wp25 = float(_sigmoid(l25_m[idx]) * 100.0)
                matchups.append({
                    "opponent": opp,
                    "delta_gd15": round(float(gd_m[idx, ri]), 0),
                    "lane_win_pct": round(float(_sigmoid(sc_m[idx, ri] * 1.1) * 100.0), 1),
                    "delta_win_pp": round(wp25 - 50.0, 2),
                })
            matchups.sort(key=lambda x: x["delta_win_pp"], reverse=True)

        # 3. Pure-Physics 2nd-Order Partner Synergies: Δ² = W(A+B) - W(A+N) - W(N+B) + W(N+N)
        #    Balanced 2-frontline base (Gnar + Thresh) so swapping Support -> Enchanter doesn't trip 0-frontline!
        base_syn = ["Gnar", "Vi", "Orianna", "Kai'Sa", "Thresh"]
        if base_syn[ri] == champion:
            base_syn[ri] = fallbacks[ri]
        z0_1 = np.array([0.0], dtype=np.float64)
        ib_nn, ir_nn = self._encode_batch([base_syn], [neutral])
        l_nn25, _ = self.simulate_5v5_win_logit(ib_nn, ir_nn, 25, z0_1)
        l_nn35, _ = self.simulate_5v5_win_logit(ib_nn, ir_nn, 35, z0_1)
        w_nn = float(0.5 * (_sigmoid(l_nn25[0]) + _sigmoid(l_nn35[0])) * 100.0)

        b_an = list(base_syn)
        b_an[ri] = champion
        ib_an, ir_an = self._encode_batch([b_an], [neutral])
        l_an25, _ = self.simulate_5v5_win_logit(ib_an, ir_an, 25, z0_1)
        l_an35, _ = self.simulate_5v5_win_logit(ib_an, ir_an, 35, z0_1)
        w_an = float(0.5 * (_sigmoid(l_an25[0]) + _sigmoid(l_an35[0])) * 100.0)

        syn_pairs: list[tuple[str, str, int]] = []
        ab_rows, nb_rows, ref_rows = [], [], []
        for p_role, p_list in partner_pools.items():
            if p_role == role or p_role not in ROLE_ORDER:
                continue
            pri = ROLE_ORDER.index(p_role)
            for partner in p_list:
                if partner == champion or partner not in self.id_of:
                    continue
                row_ab = list(base_syn)
                row_ab[ri] = champion
                row_ab[pri] = partner
                row_nb = list(base_syn)
                row_nb[pri] = partner
                ab_rows.append(row_ab)
                nb_rows.append(row_nb)
                ref_rows.append(neutral)
                syn_pairs.append((partner, p_role, pri))

        synergies: list[dict[str, Any]] = []
        if syn_pairs:
            ib_ab, ir_ref = self._encode_batch(ab_rows, ref_rows)
            ib_nb, _ = self._encode_batch(nb_rows, ref_rows)
            z_all = np.zeros(len(syn_pairs), dtype=np.float64)
            l_ab25, _ = self.simulate_5v5_win_logit(ib_ab, ir_ref, 25, z_all)
            l_ab35, _ = self.simulate_5v5_win_logit(ib_ab, ir_ref, 35, z_all)
            l_nb25, _ = self.simulate_5v5_win_logit(ib_nb, ir_ref, 25, z_all)
            l_nb35, _ = self.simulate_5v5_win_logit(ib_nb, ir_ref, 35, z_all)
            w_ab = 0.5 * (_sigmoid(l_ab25) + _sigmoid(l_ab35)) * 100.0
            w_nb = 0.5 * (_sigmoid(l_nb25) + _sigmoid(l_nb35)) * 100.0
            syn_delta = w_ab - w_an - w_nb + w_nn

            unit_key_map = {
                frozenset(("top", "jng")): "Top + Jungle",
                frozenset(("mid", "jng")): "Mid + Jungle",
                frozenset(("bot", "sup")): "Bot + Support",
                frozenset(("jng", "sup")): "Jungle + Support",
                frozenset(("top", "mid")): "Top + Mid",
                frozenset(("mid", "sup")): "Mid + Support",
                frozenset(("top", "sup")): "Top + Support",
                frozenset(("bot", "jng")): "Bot + Jungle",
                frozenset(("top", "bot")): "Top + Bot",
                frozenset(("mid", "bot")): "Mid + Bot",
            }
            for idx, (partner, p_role, _pri) in enumerate(syn_pairs):
                synergies.append({
                    "partner": partner,
                    "partner_role": p_role,
                    "unit_label": unit_key_map.get(frozenset((role, p_role)), f"{role.title()} + {p_role.title()}"),
                    "synergy_pp": round(float(syn_delta[idx]), 2),
                    "pair_win_pct": round(float(w_ab[idx]), 1),
                })
            synergies.sort(key=lambda x: x["synergy_pp"], reverse=True)

        return {
            "kit_profile": self.get_kit_profile(champion, role),
            "curve_shape": curve_shape,
            "even_win_curve": even_curve,
            "gold_par_curve": par_curve,
            "par_25m": par_curve["25m"],
            "best_matchups": matchups[:8],
            "worst_matchups": list(reversed(matchups[-8:])) if len(matchups) >= 8 else list(reversed(matchups)),
            "best_synergies": synergies[:8],
            "worst_synergies": list(reversed(synergies[-8:])) if len(synergies) >= 8 else list(reversed(synergies)),
        }
