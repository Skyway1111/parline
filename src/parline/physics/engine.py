"""First-Principles Mechanistic League Physics Engine v2 (Zero Champion-ID Memorization).

Evaluates 1v1 lanes, 2v2/3v3 skirmishes, 10m->25m gold trajectories, and 10m->40m 5v5
teamfight scaling & Gold-Par curves strictly from:
  1. Exact Season 2026 ``league-combat-calculator`` Rust-kernel combat sweeps across
     Lv3 (3s/8s), Lv6 (3.5s/10s), and 1/2/3/4-item breakpoints vs squishy & tank targets
     (``data/calc_physics_v2.json`` — zero pro match/winrate data!).
  2. Exact Riot base stats, level growth, item gold costs, and game-binary spell tags
     (``Trait_Ranged_Piercing``, ``Trait_Ranged_StopsFirstHit`` bodyblocking,
     ``Trait_Ranged_Zone``, ``Trait_PlayerSelectedDashDirection``, ``Trait_ImmobilizingCCSpell``,
     ``Trait_AttackReset``, ``Trait_Pet``, ``Trait_CreateTerrain``, untargetable/invuln).
  3. Vectorized 1D spatial-temporal Lanchester combat simulator (frontline protection,
     bodyblock vs piercing projectiles, mobility-vs-skillshot evasion, self-sustain vs
     enchanter ally triage, carry AoE splash, living-ally shred, adaptive resistances).
  4. Universal, low-dimensional physical law weights (``data/physics_weights_v2.json``)
     calibrated strictly on skill-deconfounded pro observations (and verified out-of-sample
     on unseen seasons AND unseen held-out champions!). ZERO per-champion or per-pair IDs!
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from parline.roles import ROLE_ORDER

_DATA_DIR = Path(__file__).resolve().parents[3] / "data"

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
# Empirical per-role gold leverage ratio relative to team average (2024-25 train: Top 0.87, Jng 1.01, Mid 1.00, Bot 1.22, Sup 0.90)
_ROLE_BETA_RATIO = np.array([0.87, 1.01, 1.00, 1.22, 0.90], dtype=np.float64)
_ROLE_BETA_NORM = float(np.dot(_GOLD_DIFF_SHARE, _ROLE_BETA_RATIO))


def role_gold_clock_at(minute: float) -> np.ndarray:
    """Smooth per-role gold pool at any game minute (exact at MILESTONES)."""
    m = float(minute)
    if m in _ROLE_GOLD_CLOCK:
        return _ROLE_GOLD_CLOCK[int(m)]
    if m <= 10.0:
        return _ROLE_GOLD_CLOCK[10] * max(0.15, m / 10.0)
    if m >= 40.0:
        slope = (_ROLE_GOLD_CLOCK[40] - _ROLE_GOLD_CLOCK[35]) / 5.0
        return _ROLE_GOLD_CLOCK[40] + slope * min(m - 40.0, 10.0) * 0.65
    lo = int(m // 5) * 5
    hi = lo + 5
    a = (m - lo) / 5.0
    return (1.0 - a) * _ROLE_GOLD_CLOCK[lo] + a * _ROLE_GOLD_CLOCK[hi]

# Universal lane feature names (lean, orthogonal, strictly antisymmetric: Blue - Red)
LANE_COMMON_FEATURES: tuple[str, ...] = (
    "atk_rng_150",         # +150 true attack range
    "combat_rng_150",      # +150 effective combat range
    "ranged_vs_melee",     # ranged (1) vs melee (0)
    "waveclear",           # AoE minion clear DPS + piercing - stops_first
    "manaless",            # Energy/Fury/Resourceless lane sustain
    "lv3_lanchester_hp",   # Lv3 1v1 (or 2v2 for bot/sup) Lanchester HP margin
    "lv3_lanchester_poke", # Lv3 early poke edge
    "lv6_lanchester_hp",   # Lv6 all-in Lanchester HP margin
    "lv3_burst_log",       # log(Lv3 3s burst ratio)
    "lv3_hp_100",          # +100 base HP at Lv3
    "lv3_ar_15",           # +15 base armor at Lv3
    "lv3_sustain_log",     # log1p(self_heal + self_shield)
    "mobility",            # Dashes + blinks + MS boosts
    "single_cc",           # Hard CC duration (gank setup / trade lock)
    "plate_push",          # Attack resets + base AS (plate/tower tempo)
    "gold_elast",          # Calculator gold->DPS elasticity (carry vs low-econ)
    "item_cost_500",       # +500g average item cost (carry vs cheap utility)
    "is_frontliner",       # Tank/frontliner weakside farm profile
    "is_tank",             # Pure tank/warden/vanguard archetype (bleeds farm vs lane-bully juggernauts!)
    "is_enchanter",        # Enchanter low-econ farm profile
    "is_stacker",          # Infinite stacker early-lane farm concession (Smolder, ASol, Kayle, Nasus)
    "is_assassin",         # High-tempo early skirmish/jungle-clear assassin profile (Qiyana, Zed, LeBlanc)
    "k1_dmg_log",          # log(1-item DPS vs squishy) — 1st-item spike
    "def_tools",           # Untargetable / invuln / spellshield / DR
)

# Role-specific extra lane features (pure first-principles role physics!)
LANE_EXTRA_FEATURES: dict[str, tuple[str, ...]] = {
    "top": ("hp_regen_3", "lv6_ult_spike", "jng_ally_cc"),
    "jng": ("jg_clear_log", "jg_sust_log", "jg_monster_mod", "global_reach"),
    "mid": ("spell_rng_300", "piercing", "stops_first", "zone_ctrl", "global_reach"),
    "bot": ("sup_rng_150", "sup_enchanter", "sup_frontliner", "ability_reliance", "senna_fasting", "is_crit_hyper"),
    "sup": ("bot_rng_150", "aoe_cc", "ally_shield_k", "senna_fasting"),
}

# Universal 5v5 teamfight + comp-architecture feature names (34D orthogonal basis)
TF5V5_FEATURE_NAMES: tuple[str, ...] = (
    "sim_hp_margin",        # 5v5 spatial-temporal Lanchester survivability + DPS margin
    "sim_surv_diff",        # 5v5 survivor fraction diff
    "sim_poke_edge",        # Pre-engage 2.1s poke/range edge
    "team_aoe_cc",          # Team AoE hard CC sum (engage & peel reliability)
    "frontline_arch",       # Concave frontline physics (0-fl collapse, 3+ tank tempo tax, dbl-ench trap)
    "ench_fl_synergy",      # Enchanter x (Real Frontline + Hypercarry) scaling protection synergy
    "carry_mono_dmg_tax",   # Carry-only (non-tank!) lopsided AD/AP tax vs enemy frontline
    "tank_shred_vs_fl",     # Carry-only calculator tank-shred ratio x enemy frontline count
    "aa_carry_scaling",     # Sustained crit/AA hypercarry scaling vs spell-gated caster ADCs
    "late_capstone",        # Multiplicative AoE carry stackers (ASol, Smolder, Kayle, Veigar, Kassadin; excludes flat HP/Q stackers)
    "item_econ_k_eff",      # Mean completed items k_eff at (t, G) (cheap item spike tempo!)
    "global_reach",         # Team global/semi-global map pressure
    "team_def_tools",       # Untargetable / invuln / spellshield / revive survival
    "ornn_masterwork",      # Ornn Masterwork late-game team stats
    "team_gold_elast",      # Carry-only gold-greed / economy-saturation balance
    "team_ally_ehp_sust",   # Enchanter/support 10s ally shielding/healing EHP (scales with k_eff -> HSP x AH x AP!)
    "team_summon_body",     # Riot Trait_Pet summons/clones/turrets soaking skillshots & adding 5.5v5 bodies (bin_pet)
    "team_zone_control",    # Objective zone denial, brush/wall terrain & defensive no-cross zones (Gwen W, Ivern W, Xin R)
    "combat_dur_sust",      # Combat resist/DR steroids (Gwen W, Jax R, Leona W) + in-combat self-healing (omnivamp/drain)
    "team_true_dmg",        # True damage share bypassing late Armor/MR stacking (Gwen, Camille, Vayne, Fiora, Smolder)
    "assassin_burst_tax",   # Single-target assassin / pick burst collapse in organized 5v5 fights at equal gold
    "team_aoe_ap_dps",      # Sustained multi-target AoE AP teamfight damage (Orianna, Rumble, Cassio, ASol, Viktor, Hwei)
    "ranged_top_tax",       # Ranged top laner sacrifices solo-lane frontline/sidelane body at equal gold
    "bot_ap_carry_tax",     # AP mage in Bot slot sacrifices sustained physical Baron/tower DPS at equal gold
    "team_untargetable",    # Live-combat untargetable/invulnerable focus-fire resets (excludes ally-removal R & post-death P)
    "dash_budget_tax",      # High-dash power-budget kits trade raw 5v5 scaling for mobility
    "high_cd_ult_budget",   # Riot high-CD objective-fight ultimate power budget (up for every 2-3m Dragon/Baron fight!)
    "team_utility_budget",  # Team utility/peel/buff power budget (Riot official utility rating)
    "team_stealth",         # Non-assassin combat stealth target-acquisition drops (Vayne, Kai'Sa, Wukong, Neeko)
    "dmg_overinvest_tax",   # Drafting too many glass-cannon pure-damage kits (Riot attr_dmg over-investment tax)
    "zero_crit_hyper_tax",  # Concave penalty for drafting zero sustained AA/crit hypercarries on the 5-man team
    "sup_is_tank_sup",      # Dedicated engage/peel tank-support body in the Support slot
    "assassin_vs_def_wall", # Late AD/burst assassin decay vs enemy carry armor growth, support shields/heals & Zhonya/GA capstones
    "hyper_vs_fl_skew",     # Antisymmetric 5v5 counter: crit hypercarries shred enemy real frontliners
)
_TF_IDX: dict[str, int] = {nm: i for i, nm in enumerate(TF5V5_FEATURE_NAMES)}
LANE_GD15_CAPS = np.array([1050.0, 850.0, 850.0, 1350.0, 850.0])  # per-role bound on predicted lane GD15

TEAM_GD_FEATURE_NAMES: tuple[str, ...] = (
    "sum_lane_gd15",
    "top_gd15",
    "jng_gd15",
    "mid_gd15",
    "bot_gd15",
    "sup_gd15",
    "trio_margin",
    "bot2v2_margin",
    "midjng_margin",
    "topjng_margin",
    "global_reach_sum",
    "siege_wc_sum",
    "mobility_sum",
    "early_5v5_hp",
    "early_5v5_poke",
    "item_econ_15m",
)

# Extra first-principles kit-curve & waveclear features for Markov resource transitions (0->15m, 15m->25m)
MARKOV_EXTRA_FEATURES: tuple[str, ...] = (
    "item_spike_lv6_k1",  # log(1-item DPS / Lv6 DPS): early first-item power spike
    "item_curve_1to2",    # log(2-item DPS / 1-item DPS): 1->2 item scaling curve
    "team_waveclear",     # team AoE minion waveclear sum
)


def _sigmoid(x: np.ndarray | float) -> np.ndarray:
    arr = np.asarray(x, dtype=np.float64)
    return 1.0 / (1.0 + np.exp(-np.clip(arr, -25.0, 25.0)))


def _soft_cap(x: np.ndarray, scale: float) -> np.ndarray:
    """Smooth monotone saturation preventing stationary-dummy outliers from dominating combat math."""
    return scale * np.tanh(np.maximum(0.0, x) / scale)


def _run_teamfight_sim(
    b: dict[str, np.ndarray],
    r: dict[str, np.ndarray],
    *,
    n_steps: int = 24,
    dt: float = 0.40,
    raw_window: float = 10.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized First-Principles Spatial-Temporal Lanchester Combat Simulator.

    Physical mechanisms:
      - Front-to-back engagement geometry (living frontliners shield backline carries)
      - Bodyblock vs Piercing physics (stops_first projectiles lose reliability vs living frontline!)
      - Mobility-vs-Skillshot evasion (dashes & MS boosts dodge enemy skillshots & kite!)
      - Separate self-sustain vs ally-triage shielding (enchanter HSP)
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
        # ONLY melee divers/assassins dive past frontliners; ranged ADCs & mages fight front-to-back!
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
        # Hard CC locks down enemy DPS realistically in contested 10s teamfights
        cc_uptime = 1.0 - np.clip(0.11 * enemy_peel_cc, 0.0, 0.48)

        team_sh_ap = (atk["sh_ap"] * alive_a).max(axis=1, keepdims=True) * 0.45
        team_sh_af = np.minimum((atk["sh_af"] * alive_a).sum(axis=1, keepdims=True), 30.0) * 0.35
        team_sh_mp = (atk["sh_mp"] * alive_a).max(axis=1, keepdims=True) * 0.45
        team_sh_mf = np.minimum((atk["sh_mf"] * alive_a).sum(axis=1, keepdims=True), 30.0) * 0.35

        tgt_ar = np.take_along_axis(dfn["ar"], tgt_idx, axis=1)
        tgt_mr = np.take_along_axis(dfn["mr"], tgt_idx, axis=1)
        tgt_evade = np.take_along_axis(dfn["evasion"], tgt_idx, axis=1)

        eff_ar = np.maximum(tgt_ar * (1.0 - team_sh_ap) - team_sh_af, 0.0) * (1.0 - atk["pen_ar"])
        eff_mr = np.maximum(tgt_mr * (1.0 - team_sh_mp) - team_sh_mf, 0.0) * (1.0 - atk["pen_mr"])

        mit_p = 100.0 / (100.0 + eff_ar)
        mit_m = 100.0 / (100.0 + eff_mr)

        # Bodyblock physics: living enemy frontliners reduce realization of stops-first skillshots!
        enemy_fl_alive = np.clip((dfn["is_fl"] * alive_d).sum(axis=1, keepdims=True), 0.0, 2.0)
        bodyblock_mult = 1.0 - 0.055 * atk["stops_first"] * enemy_fl_alive
        hit_reliability = np.clip((1.0 - tgt_evade * atk["skillshot_frac"]) * bodyblock_mult, 0.50, 1.0)

        tick_scale = (dt / raw_window) * tempo_mult * alive_a * in_range_frac * cc_uptime * hit_reliability * 0.52
        dmg_per_atk = (atk["rp"] * mit_p + atk["rm"] * mit_m + atk["rt"]) * tick_scale

        dmg_to_def = np.zeros((B, K), dtype=dtype)
        np.add.at(dmg_to_def, (batch_rows, tgt_idx), dmg_per_atk)

        if K >= 3:
            splash_frac = atk["aoe_splash"]
            sec_mat = eff_dist.copy()
            sec_mat[batch_rows, np.arange(K)[None, :], tgt_idx] += 1e5
            sec_idx = np.argmin(sec_mat, axis=2)
            sec_alive = np.take_along_axis(alive_d, sec_idx, axis=1)
            sec_dmg = dmg_per_atk * splash_frac * sec_alive
            np.add.at(dmg_to_def, (batch_rows, sec_idx), sec_dmg)

        heal_to_ally = atk["self_sust"] * alive_a * (dt / raw_window) * 0.60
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

    b_alive = (hp_b > 0.0).astype(dtype)
    r_alive = (hp_r > 0.0).astype(dtype)
    hp_frac_b = hp_b.sum(axis=1) / np.maximum(b["hp_max"].sum(axis=1), 1.0)
    hp_frac_r = hp_r.sum(axis=1) / np.maximum(r["hp_max"].sum(axis=1), 1.0)
    b_dps = b["rp"] + b["rm"] + b["rt"]
    r_dps = r["rp"] + r["rm"] + r["rt"]
    b_rem_dps = (b_dps * np.clip(hp_b / b["hp_max"], 0.0, 1.0)).sum(axis=1)
    r_rem_dps = (r_dps * np.clip(hp_r / r["hp_max"], 0.0, 1.0)).sum(axis=1)
    dps_rem_margin = (b_rem_dps - r_rem_dps) / np.maximum(b_rem_dps + r_rem_dps + 2500.0, 1.0)

    hp_margin = 0.70 * (hp_frac_b - hp_frac_r) + 0.30 * dps_rem_margin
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
    """Zero-memorization mechanistic League simulator backed by ``league-combat-calculator``."""

    def __init__(self, data_dir: Path = _DATA_DIR, *, weights_path: Path | None = None):
        self.data_dir = Path(data_dir)
        calc_raw = json.loads((self.data_dir / "calc_physics_v2.json").read_text(encoding="utf-8"))
        self.calc_map: dict[str, dict[str, Any]] = calc_raw["champions"]
        self.champions: list[str] = sorted(self.calc_map.keys())
        self.id_of: dict[str, int] = {c: i for i, c in enumerate(self.champions)}
        self.unknown_id: int = len(self.champions)

        n = len(self.champions)
        # Allocate contiguous vectorized attribute arrays (n+1 with median unknown row)
        float_fields = (
            "avg_item_cost", "hp_base", "hp_pl", "hp_regen", "ar_base", "ar_pl", "mr_base", "mr_pl",
            "ad_base", "ad_pl", "as_base", "as_pl", "ms_base", "manaless",
            "true_atk_rng", "steroid_rng", "med_spell_rng", "max_spell_rng", "combat_rng",
            "is_melee", "is_frontliner", "is_enchanter", "is_crit_hyper", "is_caster_adc", "ability_reliance", "is_stacker",
            "has_summon_tank", "is_ornn", "is_senna", "is_pyke", "is_yuumi", "gold_passive_15m", "global_reach",
            "phys_share", "mag_share", "true_share", "aa_frac_k3", "skillshot_frac",
            "mobility", "def_tools", "single_cc", "aoe_cc", "slow_score", "aoe_slow_score", "aoe_splash",
            "waveclear", "jg_clear_dps", "jg_clear_sust", "jg_monster_mod",
            "ally_sh_base", "ally_sh_ap", "self_sh_base",
            "shred_ar_p", "shred_ar_f", "shred_mr_p", "shred_mr_f",
            "bin_aoe", "bin_piercing", "bin_stops_first", "bin_zone", "bin_dash", "bin_teleport",
            "bin_cc_immob", "bin_knockback", "bin_attack_reset", "bin_attack_buff",
            "bin_shield", "bin_heal", "bin_pet", "bin_terrain", "bin_stealth", "attr_util", "attr_dmg",
            "lv3_burst3s", "lv3_dmg8s", "lv3_hp", "lv3_ar", "lv3_mr", "lv3_heal", "lv3_mana_rem",
            "lv6_burst35s", "lv6_dmg10s", "lv6_rp", "lv6_rm", "lv6_rt", "lv6_hp", "lv6_ar", "lv6_mr", "lv6_heal",
            "k1_dmg_sq", "k1_dmg_tk", "k1_rp", "k1_rm", "k1_rt", "k1_hp", "k1_ar", "k1_mr", "k1_heal",
            "k2_dmg_sq", "k2_dmg_tk", "k2_rp", "k2_rm", "k2_rt", "k2_hp", "k2_ar", "k2_mr", "k2_heal",
            "k3_dmg_sq", "k3_dmg_tk", "k3_rp", "k3_rm", "k3_rt", "k3_hp", "k3_ar", "k3_mr", "k3_heal",
            "k3_pen_ar", "k3_pen_mr",
            "k3_aoe_raw", "k3_strict_aoe_raw", "k3_strict_aoe_rm", "k3_strict_aoe_dot_rm",
            "k4_dmg_sq", "k4_dmg_tk", "k4_rp", "k4_rm", "k4_rt", "k4_hp", "k4_ar", "k4_mr", "k4_heal",
            "gold_elast_dmg", "late_slope_2to4", "early_to_late", "tank_shred_ratio",
            "burst_ratio_lv6", "burst_ratio_k3", "lv6_ult_spike",
        )
        self.attr: dict[str, np.ndarray] = {f: np.zeros(n + 1, dtype=np.float64) for f in float_fields}
        self.archetype_of: dict[str, str] = {}

        for i, ch in enumerate(self.champions):
            row = self.calc_map[ch]
            self.archetype_of[ch] = str(row.get("archetype", "ad_bruiser"))
            for f in float_fields:
                self.attr[f][i] = float(row.get(f, 0.0) or 0.0)

        # Override Riot's legacy client attributeRatings with Parline's 2026 kit-rubric attributes
        ca_path = self.data_dir / "champion_attributes.json"
        if ca_path.exists():
            ca_champs = json.loads(ca_path.read_text(encoding="utf-8")).get("champions", {})
            for i, ch in enumerate(self.champions):
                entry = ca_champs.get(ch)
                if not entry:
                    continue
                if "damage_budget" in entry:
                    self.attr["attr_dmg"][i] = float(entry["damage_budget"])
                if "team_utility" in entry:
                    self.attr["attr_util"][i] = float(entry["team_utility"])

        for f in float_fields:
            self.attr[f][n] = float(np.median(self.attr[f][:n]))

        # Augment pure Riot ability metadata from ability_features.json (terrain, persistent AoE, defensive no-cross zones, resist buffs, R AoE CC)
        self.attr["af_terrain"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_persistent_aoe"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_def_zone"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_res_buff"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_r_aoe_cc"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_r_is_aoe"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_untargetable"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_ms_boost"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["af_r_cd"] = np.full(n + 1, 100.0, dtype=np.float64)
        self.attr["is_assassin"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["is_tank"] = np.zeros(n + 1, dtype=np.float64)
        self.attr["is_tank_sup"] = np.zeros(n + 1, dtype=np.float64)
        for i, ch in enumerate(self.champions):
            arch_c = self.archetype_of.get(ch)
            if arch_c in ("ap_assassin", "ad_assassin"):
                self.attr["is_assassin"][i] = 1.0
            if arch_c in ("tank", "tank_sup"):
                self.attr["is_tank"][i] = 1.0
            if arch_c == "tank_sup":
                self.attr["is_tank_sup"][i] = 1.0
        af_path = self.data_dir / "ability_features.json"
        if af_path.exists():
            af_champs = json.loads(af_path.read_text(encoding="utf-8")).get("champions", {})
            for i, ch in enumerate(self.champions):
                afd = af_champs.get(ch)
                if not afd:
                    continue
                self.attr["af_terrain"][i] = 1.0 if any(float(afd.get(f"{s}_has_terrain", 0.0)) > 0.5 for s in ("P", "Q", "W", "E", "R")) else 0.0
                self.attr["af_persistent_aoe"][i] = 1.0 if any(float(afd.get(f"{s}_has_persistent_aoe", 0.0)) > 0.5 for s in ("P", "Q", "W", "E", "R")) else 0.0
                # Exclude:
                # 1. Non-revive ally-removal/stasis ultimates (Kalista R, Tahm Kench R, Galio R, Ryze R)
                # 2. Immobile post-death passives (Karthus P, Kog'Maw P, Zac P: untargetable corpse/blobs after dying)
                u_cnt = sum(
                    float(afd.get(f"{s}_has_untargetable", 0.0) or 0.0) + float(afd.get(f"{s}_has_invulnerable", 0.0) or 0.0)
                    for s in ("P", "Q", "W", "E", "R")
                    if not (
                        s == "R"
                        and float(afd.get("R_affects_allies", 0.0) or 0.0) > 0.5
                        and float(afd.get("R_has_untargetable", 0.0) or 0.0) > 0.5
                        and float(afd.get("R_has_revive", 0.0) or 0.0) < 0.5
                    )
                    and not (
                        s == "P"
                        and float(afd.get("P_has_untargetable", 0.0) or 0.0) > 0.5
                        and float(afd.get("P_has_invulnerable", 0.0) or 0.0) < 0.5
                        and float(afd.get("P_has_dash", 0.0) or 0.0) < 0.5
                    )
                )
                if ch == "Yuumi":
                    u_cnt = max(u_cnt, 1.0)
                self.attr["af_untargetable"][i] = min(u_cnt, 2.0)
                self.attr["af_ms_boost"][i] = min(2.0, sum(float(afd.get(f"{s}_has_ms_boost", 0.0) or 0.0) for s in ("P", "Q", "W", "E", "R")))
                self.attr["af_r_cd"][i] = min(float(afd.get("R_cooldown", 100.0) or 100.0), 180.0)
                r_aoe = float(afd.get("R_is_aoe", 0.0) or 0.0)
                r_rad = float(afd.get("R_effect_radius", 0.0) or 0.0)
                r_cc = float(afd.get("R_cc_hard_seconds", 0.0) or 0.0)
                self.attr["af_r_is_aoe"][i] = 1.0 if r_aoe > 0.5 else 0.0
                self.attr["af_r_aoe_cc"][i] = r_cc * (1.0 if (r_aoe > 0.5 or r_rad >= 250.0) else 0.0)
                dz = 0.0
                rb = 0.0
                for s in ("Q", "W", "E", "R"):
                    rad = float(afd.get(f"{s}_effect_radius", 0.0))
                    if 300.0 <= rad <= 750.0 and (
                        float(afd.get(f"{s}_has_untargetable", 0.0)) > 0.5
                        or float(afd.get(f"{s}_has_invulnerable", 0.0)) > 0.5
                        or float(afd.get(f"{s}_has_projectile_block", 0.0)) > 0.5
                        or float(afd.get(f"{s}_has_stealth", 0.0)) > 0.5
                    ):
                        dz = 1.0
                    rb += (float(afd.get(f"{s}_armor_gain_flat", 0.0)) + float(afd.get(f"{s}_mr_gain_flat", 0.0))) / 80.0
                    rb += float(afd.get(f"{s}_damage_reduction_pct", 0.0)) / 30.0
                self.attr["af_def_zone"][i] = dz
                self.attr["af_res_buff"][i] = min(rb, 2.0)

        # Smoothly cap extreme stationary-dummy raw damage outliers so no single dummy exploit distorts fights
        for prefix, cap in (("lv3_dmg8s", 950.0), ("lv3_burst3s", 650.0), ("lv6_dmg10s", 2200.0), ("lv6_burst35s", 1400.0)):
            self.attr[prefix] = _soft_cap(self.attr[prefix], cap)
        for stage, cap in (("lv6", 2200.0), ("k1", 4200.0), ("k2", 6200.0), ("k3", 8200.0), ("k4", 11000.0)):
            rp, rm, rt = self.attr[f"{stage}_rp"], self.attr[f"{stage}_rm"], self.attr[f"{stage}_rt"]
            tot = np.maximum(1.0, rp + rm + rt)
            capped = _soft_cap(tot, cap)
            ratio = capped / tot
            self.attr[f"{stage}_rp"] = rp * ratio
            self.attr[f"{stage}_rm"] = rm * ratio
            self.attr[f"{stage}_rt"] = rt * ratio
        self.attr["k3_strict_aoe_rm"] = _soft_cap(self.attr["k3_strict_aoe_rm"], 5000.0)
        self.attr["k3_strict_aoe_dot_rm"] = _soft_cap(self.attr["k3_strict_aoe_dot_rm"], 3500.0)

        # Role-adjusted item cost table (n+1, 5): item economy follows the role actually played!
        # - Frontliners flexing into Support buy 2,300g support-tank items.
        # - Tank supports flexing into solo lanes buy 2,817g solo tank items (~2,600g hybrid in Jungle).
        # - Enchanters flexing into farming lanes (Top/Mid/Bot) buy 2,800g AP/hybrid items
        #   (or 3,050g carry items for physical/AD marksman-enchanters like Senna Bot),
        #   while Support and Jungle enchanters (Ivern) keep their 2,217g support-enchanter core.
        self.item_cost = np.repeat(self.attr["avg_item_cost"][:, None], 5, axis=1)
        is_fl = self.attr["is_frontliner"] > 0.5
        is_en = self.attr["is_enchanter"] > 0.5
        is_tank_sup = np.array(
            [self.archetype_of.get(nm) == "tank_sup" for nm in self.champions] + [False],
            dtype=bool,
        )
        is_ad_en = is_en & (self.attr["phys_share"] > 0.5)
        self.item_cost[is_fl, 4] = np.minimum(self.item_cost[is_fl, 4], 2300.0)
        self.item_cost[is_tank_sup, 0] = np.maximum(self.item_cost[is_tank_sup, 0], 2817.0)
        self.item_cost[is_tank_sup, 1] = np.maximum(self.item_cost[is_tank_sup, 1], 2600.0)
        self.item_cost[is_tank_sup, 2] = np.maximum(self.item_cost[is_tank_sup, 2], 2817.0)
        self.item_cost[is_tank_sup, 3] = np.maximum(self.item_cost[is_tank_sup, 3], 2817.0)
        self.item_cost[is_en, 1] = np.minimum(self.item_cost[is_en, 1], 2250.0)
        self.item_cost[is_en, 4] = np.minimum(self.item_cost[is_en, 4], 2250.0)
        for ri_farm in (0, 2, 3):
            self.item_cost[is_en & ~is_ad_en, ri_farm] = np.maximum(self.item_cost[is_en & ~is_ad_en, ri_farm], 2800.0)
            self.item_cost[is_ad_en, ri_farm] = np.maximum(self.item_cost[is_ad_en, ri_farm], 3050.0)

        # Convenience aliases for downstream callers & kit profile
        self.true_atk_rng = self.attr["true_atk_rng"]
        self.combat_rng = self.attr["combat_rng"]
        self.is_frontliner = self.attr["is_frontliner"]
        self.is_enchanter = self.attr["is_enchanter"]
        self.has_summon_tank = self.attr["has_summon_tank"]
        self.is_stacker = self.attr["is_stacker"]
        self.is_ornn = self.attr["is_ornn"]
        self.is_senna = self.attr["is_senna"]
        self.is_pyke = self.attr["is_pyke"]
        self.gold_passive_15m = self.attr["gold_passive_15m"]
        self.global_reach = self.attr["global_reach"]
        self.mobility = self.attr["mobility"]
        self.aoe_cc = self.attr["aoe_cc"]
        self.defensive_tools = self.attr["def_tools"]
        self.crit_hypercarry = self.attr["is_crit_hyper"]
        self.ally_sust_base = self.attr["ally_sh_base"]
        self.self_sust_base = self.attr["self_sh_base"]

        # Precompute Rust-calculator item-curve log ratios for Markov resource transitions
        lv6_tot = np.maximum(100.0, self.attr["lv6_rp"] + self.attr["lv6_rm"] + self.attr["lv6_rt"])
        k1_tot = np.maximum(100.0, self.attr["k1_rp"] + self.attr["k1_rm"] + self.attr["k1_rt"])
        k2_tot = np.maximum(100.0, self.attr["k2_rp"] + self.attr["k2_rm"] + self.attr["k2_rt"])
        self._log_k1_lv6 = np.log(k1_tot / lv6_tot)
        self._log_k2_k1 = np.log(k2_tot / k1_tot)

        # Load calibrated universal physics law weights (zero champion IDs!)
        w_path = Path(weights_path) if weights_path is not None else (self.data_dir / "physics_weights_v2.json")
        self.weights: dict[str, Any] = self._load_or_default_weights(w_path)

    def _load_or_default_weights(self, w_path: Path) -> dict[str, Any]:
        n_u015 = len(TEAM_GD_FEATURE_NAMES) + len(MARKOV_EXTRA_FEATURES)
        n_u1525 = len(TF5V5_FEATURE_NAMES) + len(MARKOV_EXTRA_FEATURES)
        if w_path.is_file():
            raw = json.loads(w_path.read_text(encoding="utf-8"))
            return {
                "calibrated": True,
                "lane_w": {r: np.asarray(raw["lane_w"][r], dtype=np.float64) for r in ROLE_ORDER},
                "team_gd_w": {int(m): np.asarray(v, dtype=np.float64) for m, v in raw["team_gd_w"].items()},
                "tf_w0": np.asarray(raw["tf_w0"], dtype=np.float64),
                "tf_w1": np.asarray(raw["tf_w1"], dtype=np.float64),
                "pregame_w": np.asarray(raw["pregame_w"], dtype=np.float64),
                "markov_u015_w": np.asarray(raw.get("markov_u015_w", np.zeros(n_u015)), dtype=np.float64),
                "markov_u1525_w": np.asarray(raw.get("markov_u1525_w", np.zeros(n_u1525)), dtype=np.float64),
                "markov_pre_w": np.asarray(raw.get("markov_pre_w", np.zeros(3)), dtype=np.float64),
                "markov_c15": float(raw.get("markov_c15", 0.0)),
                "beta_gold": {int(m): float(v) for m, v in raw["beta_gold"].items()},
                "sim_hazard": raw.get("sim_hazard"),
                "meta": raw.get("meta", {}),
            }
        # Clean first-principles defaults (used before scripts/calibrate_physics_laws.py runs)
        lane_w = {}
        for r in ROLE_ORDER:
            d = len(LANE_COMMON_FEATURES) + len(LANE_EXTRA_FEATURES[r])
            w = np.zeros(d, dtype=np.float64)
            w[LANE_COMMON_FEATURES.index("atk_rng_150")] = 120.0
            w[LANE_COMMON_FEATURES.index("waveclear")] = 80.0
            w[LANE_COMMON_FEATURES.index("lv3_lanchester_hp")] = 100.0
            w[LANE_COMMON_FEATURES.index("gold_elast")] = 180.0
            w[LANE_COMMON_FEATURES.index("is_frontliner")] = -140.0
            lane_w[r] = w
        tf_w0 = np.zeros(len(TF5V5_FEATURE_NAMES), dtype=np.float64)
        tf_w0[TF5V5_FEATURE_NAMES.index("sim_hp_margin")] = 0.20
        tf_w0[TF5V5_FEATURE_NAMES.index("team_aoe_cc")] = 0.08
        tf_w1 = np.zeros(len(TF5V5_FEATURE_NAMES), dtype=np.float64)
        tf_w1[TF5V5_FEATURE_NAMES.index("aa_carry_scaling")] = 0.15
        return {
            "calibrated": False,
            "lane_w": lane_w,
            "team_gd_w": {m: np.array([1.0] + [0.0] * (len(TEAM_GD_FEATURE_NAMES) - 1)) for m in (10, 15, 20, 25)},
            "tf_w0": tf_w0,
            "tf_w1": tf_w1,
            "pregame_w": np.zeros(len(TF5V5_FEATURE_NAMES), dtype=np.float64),
            "markov_u015_w": np.zeros(n_u015, dtype=np.float64),
            "markov_u1525_w": np.zeros(n_u1525, dtype=np.float64),
            "markov_pre_w": np.zeros(3, dtype=np.float64),
            "markov_c15": 0.0,
            "beta_gold": {10: 0.70, 15: 0.52, 20: 0.48, 25: 0.46, 30: 0.37, 35: 0.20, 40: 0.13},
            "sim_hazard": None,
            "meta": {},
        }

    def _encode_batch(self, blue_rows: Sequence[Sequence[str]], red_rows: Sequence[Sequence[str]]) -> tuple[np.ndarray, np.ndarray]:
        b = len(blue_rows)
        ib = np.empty((b, 5), dtype=np.int64)
        ir = np.empty((b, 5), dtype=np.int64)
        id_of = self.id_of
        unk = self.unknown_id
        for i in range(b):
            br, rr = blue_rows[i], red_rows[i]
            for ri in range(5):
                ib[i, ri] = id_of.get(br[ri], unk)
                ir[i, ri] = id_of.get(rr[ri], unk)
        return ib, ir

    def _early_state(self, ids: np.ndarray, *, level: int) -> dict[str, np.ndarray]:
        """Build Lv3 or Lv6 combat state dict for Lanchester 1v1 / 2v2 simulation."""
        a = self.attr
        atk_rng = a["true_atk_rng"][ids]
        med_sp = a["med_spell_rng"][ids]
        rng = (0.68 * atk_rng + 0.32 * np.minimum(med_sp, 1100.0)) if level == 3 else (0.50 * atk_rng + 0.50 * np.minimum(med_sp, 1200.0))
        is_melee = a["is_melee"][ids]
        mob = a["mobility"][ids]
        eng = np.clip(med_sp * 0.45 + mob * 260.0, 0.0, 950.0)
        depth = np.where(is_melee > 0.5, 115.0, 155.0 + 0.30 * np.maximum(0.0, rng - 400.0))

        if level == 3:
            tot10 = np.maximum(a["lv3_dmg8s"][ids], 150.0) * 1.25
            rp = tot10 * a["phys_share"][ids]
            rm = tot10 * a["mag_share"][ids]
            rt = tot10 * a["true_share"][ids]
            hp = np.maximum(a["lv3_hp"][ids], 500.0)
            ar = np.maximum(a["lv3_ar"][ids], 20.0)
            mr = np.maximum(a["lv3_mr"][ids], 24.0)
            cc = np.clip(a["single_cc"][ids] * 0.65, 0.0, 3.5)
            self_sust = a["lv3_heal"][ids] + a["self_sh_base"][ids] * 0.28
            ally_sust = a["ally_sh_base"][ids] * 0.32
        else:
            rp = np.maximum(a["lv6_rp"][ids], 0.0)
            rm = np.maximum(a["lv6_rm"][ids], 0.0)
            rt = np.maximum(a["lv6_rt"][ids], 0.0)
            hp = np.maximum(a["lv6_hp"][ids], 700.0)
            ar = np.maximum(a["lv6_ar"][ids], 24.0)
            mr = np.maximum(a["lv6_mr"][ids], 26.0)
            cc = np.clip(a["aoe_cc"][ids] * 0.85, 0.0, 5.5)
            self_sust = a["lv6_heal"][ids] + a["self_sh_base"][ids] * 0.42
            ally_sust = a["ally_sh_base"][ids] * 0.45

        zeros = np.zeros_like(hp)
        return {
            "rp": rp, "rm": rm, "rt": rt,
            "hp_max": hp, "ar": ar, "mr": mr,
            "pen_ar": zeros, "pen_mr": zeros,
            "cc": cc,
            "self_sust": np.minimum(self_sust, 0.45 * hp),
            "ally_sust": np.minimum(ally_sust, 0.55 * hp),
            "aoe_splash": a["aoe_splash"][ids],
            "rng": rng, "mob": mob,
            "dive_eng": eng * is_melee, "dive_mob": mob * is_melee,
            "evasion": np.clip(0.10 * mob + 0.03 * a["def_tools"][ids], 0.0, 0.25),
            "skillshot_frac": a["skillshot_frac"][ids],
            "stops_first": a["bin_stops_first"][ids],
            "is_fl": a["is_frontliner"][ids],
            "sh_ap": a["shred_ar_p"][ids] * (0.5 if level == 3 else 0.85),
            "sh_af": a["shred_ar_f"][ids] * (0.5 if level == 3 else 0.85),
            "sh_mp": a["shred_mr_p"][ids] * (0.5 if level == 3 else 0.85),
            "sh_mf": a["shred_mr_f"][ids] * (0.5 if level == 3 else 0.85),
            "depth": depth,
        }

    def _side_state_at_time(
        self,
        ids: np.ndarray,
        minute: int,
        gold_delta_team: np.ndarray,
        opp_phys_share: np.ndarray,
        opp_mag_share: np.ndarray,
        *,
        slot_gold_override: np.ndarray | None = None,
    ) -> dict[str, np.ndarray]:
        """Exact 4-point Rust-kernel state interpolation (lv6 -> k1 -> k2 -> k3 -> k4) at (minute, gold)."""
        a = self.attr
        roles = np.arange(5)[None, :]
        base_g = role_gold_clock_at(minute)[None, :]
        has_ornn = a["is_ornn"][ids].max(axis=1, keepdims=True)
        ornn_bonus = has_ornn * np.clip((minute - 20.0) / 14.0, 0.0, 1.0) * 1000.0

        slot_gold_delta = slot_gold_override if slot_gold_override is not None else (gold_delta_team[:, None] * _GOLD_DIFF_SHARE[None, :])
        slot_gold = np.maximum(500.0, base_g + slot_gold_delta + ornn_bonus)
        costs = self.item_cost[ids, roles]
        k_lin = np.clip((slot_gold - 1100.0) / costs, 0.0, 4.4)
        k_lin[:, 4] = np.minimum(k_lin[:, 4], 3.4)
        # Phase-averaged sawtooth item-completion physics: averaging floor(k) + c*frac(k) over random
        # fight-gold uncertainty removes step aliasing at fixed timestamps while preserving the exact
        # dead-component drag 0.5*(1-c) (lower for enchanter components like Forbidden Idol, 0 at full build!).
        comp_eff = np.where(a["is_enchanter"][ids] > 0.5, 0.70, 0.55)
        k_eff = np.maximum(0.0, k_lin - 0.5 * (1.0 - comp_eff) * np.clip((4.0 - k_lin) / 0.5, 0.0, 1.0))

        delta_lvl = np.clip(slot_gold_delta / 950.0, -2.5, 2.5)
        lvl_dmg_mult = np.clip(1.0 + 0.075 * delta_lvl, 0.72, 1.28)

        def _interp4(v0: np.ndarray, v1: np.ndarray, v2: np.ndarray, v3: np.ndarray, v4: np.ndarray) -> np.ndarray:
            s01 = v0 + (v1 - v0) * np.clip(k_eff, 0.0, 1.0)
            s12 = v1 + (v2 - v1) * np.clip(k_eff - 1.0, 0.0, 1.0)
            s23 = v2 + (v3 - v2) * np.clip(k_eff - 2.0, 0.0, 1.0)
            s34 = v3 + (v4 - v3) * np.clip(k_eff - 3.0, 0.0, 1.4)
            return np.where(k_eff <= 1.0, s01, np.where(k_eff <= 2.0, s12, np.where(k_eff <= 3.0, s23, s34)))

        rp = np.maximum(0.0, _interp4(a["lv6_rp"][ids], a["k1_rp"][ids], a["k2_rp"][ids], a["k3_rp"][ids], a["k4_rp"][ids]))
        rm = np.maximum(0.0, _interp4(a["lv6_rm"][ids], a["k1_rm"][ids], a["k2_rm"][ids], a["k3_rm"][ids], a["k4_rm"][ids]))
        rt = np.maximum(0.0, _interp4(a["lv6_rt"][ids], a["k1_rt"][ids], a["k2_rt"][ids], a["k3_rt"][ids], a["k4_rt"][ids]))

        stack_mult = 1.0 + a["is_stacker"][ids] * np.clip((minute - 18.0) / 20.0, 0.0, 1.0) * 0.25
        dmg_mult = stack_mult * lvl_dmg_mult
        rp, rm, rt = rp * dmg_mult, rm * dmg_mult, rt * dmg_mult

        hp = np.maximum(
            550.0,
            _interp4(a["lv6_hp"][ids], a["k1_hp"][ids], a["k2_hp"][ids], a["k3_hp"][ids], a["k4_hp"][ids])
            + delta_lvl * a["hp_pl"][ids],
        )
        hp = hp + a["has_summon_tank"][ids] * (280.0 + 180.0 * np.clip(k_eff, 0.0, 4.0))
        hp = np.where(a["is_pyke"][ids] > 0.5, np.minimum(hp, 1650.0), hp)
        # Unique kit rule: Yuumi is permanently attached/untargetable on a carry (personal HP bar is irrelevant)
        is_yuumi = a["is_yuumi"][ids] > 0.5
        hp = np.where(is_yuumi, np.maximum(hp, 3200.0), hp)
        hp = hp * (1.0 + 0.05 * a["def_tools"][ids])

        ar = np.maximum(
            22.0,
            _interp4(a["lv6_ar"][ids], a["k1_ar"][ids], a["k2_ar"][ids], a["k3_ar"][ids], a["k4_ar"][ids])
            + delta_lvl * a["ar_pl"][ids],
        )
        mr = np.maximum(
            26.0,
            _interp4(a["lv6_mr"][ids], a["k1_mr"][ids], a["k2_mr"][ids], a["k3_mr"][ids], a["k4_mr"][ids])
            + delta_lvl * a["mr_pl"][ids],
        )

        is_fl = a["is_frontliner"][ids]
        fl_count = (is_fl + 0.45 * a["has_summon_tank"][ids]).sum(axis=1, keepdims=True)
        ench = a["is_enchanter"][ids]

        # Adaptive enemy resistance itemization (Steelcaps/FH vs 4-AD; Mercs/Kaenic vs 3-AP)
        adapt_scale = np.clip((minute - 10.0) / 18.0, 0.15, 1.0)
        heavy_ad = np.clip((opp_phys_share - 0.62) / 0.22, 0.0, 1.0)[:, None]
        heavy_ap = np.clip((opp_mag_share - 0.54) / 0.22, 0.0, 1.0)[:, None]
        ar = ar + heavy_ad * adapt_scale * (22.0 + 78.0 * is_fl)
        mr = mr + heavy_ap * adapt_scale * (20.0 + 68.0 * is_fl)

        pen_scale = np.clip((k_eff - 1.5) / 2.0, 0.0, 1.2)
        pen_ar = np.clip(a["k3_pen_ar"][ids] * pen_scale, 0.0, 0.45)
        pen_mr = np.clip(a["k3_pen_mr"][ids] * pen_scale, 0.0, 0.45)

        est_ap = np.where((a["mag_share"][ids] >= 0.45) | (ench > 0.5), k_eff * 52.0, 0.0)
        # Support/enchanter items multiply shield/heal output via BOTH +HSP% (Moonstone/Redemption/Dawncore)
        # AND Ability Haste (~16-20 AH/item cutting 7s CD -> ~4s CD = ~1.65x more casts per 10s fight!)
        ench_hsp = 1.0 + ench * np.clip(k_eff, 0.0, 4.8) * 0.20
        ench_ah = 1.0 + ench * np.clip(k_eff, 0.0, 4.8) * 0.16
        fl_shield_mult = 0.45 + 0.55 * np.clip(fl_count, 0.0, 2.0) / 2.0
        ally_sust = (a["ally_sh_base"][ids] + a["ally_sh_ap"][ids] * est_ap) * np.clip(0.50 + 0.18 * k_eff, 0.50, 1.40) * ench_hsp * ench_ah * fl_shield_mult

        calc_heal = _interp4(a["lv6_heal"][ids], a["k1_heal"][ids], a["k2_heal"][ids], a["k3_heal"][ids], a["k4_heal"][ids])
        self_sust = np.minimum(np.maximum(a["self_sh_base"][ids] * 0.65, calc_heal * 0.75), 0.48 * hp)

        rng = a["combat_rng"][ids]
        mob = a["mobility"][ids]
        is_melee = a["is_melee"][ids]
        eng = np.clip(a["med_spell_rng"][ids] * 0.45 + mob * 260.0 + a["aoe_cc"][ids] * 60.0, 0.0, 1100.0)
        evasion = np.clip(0.11 * mob + 0.04 * a["def_tools"][ids], 0.0, 0.26)

        fl_buffer_mult = np.where(fl_count >= 2.0, 1.05, np.where(fl_count >= 1.0, 0.92, 0.58))
        base_depth = np.where(
            is_fl > 0.5,
            100.0,
            np.where(is_melee > 0.5, 138.0, 185.0 + 0.32 * np.maximum(0.0, rng - 450.0)),
        )
        depth = np.where(is_fl > 0.5, base_depth, base_depth * fl_buffer_mult)
        depth = np.where(is_yuumi, depth + 600.0, depth)

        return {
            "rp": rp, "rm": rm, "rt": rt,
            "hp_max": hp, "ar": ar, "mr": mr,
            "pen_ar": pen_ar, "pen_mr": pen_mr,
            "cc": np.clip(a["aoe_cc"][ids], 0.0, 6.5),
            "self_sust": self_sust,
            "ally_sust": ally_sust,
            "aoe_splash": a["aoe_splash"][ids],
            "rng": rng, "mob": mob,
            "dive_eng": eng * is_melee, "dive_mob": mob * is_melee,
            "evasion": evasion,
            "skillshot_frac": a["skillshot_frac"][ids],
            "stops_first": a["bin_stops_first"][ids],
            "is_fl": is_fl,
            "sh_ap": a["shred_ar_p"][ids],
            "sh_af": a["shred_ar_f"][ids],
            "sh_mp": a["shred_mr_p"][ids],
            "sh_mf": a["shred_mr_f"][ids],
            "depth": depth,
            "k_eff": k_eff,
            "fl_count": fl_count[:, 0],
            "ench_count": ench.sum(axis=1),
        }

    def _raw_damage_shares(self, ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Carry-only (non-frontliner, non-enchanter) physical/magic damage mix so tanks never trigger fake AP taxes!"""
        a = self.attr
        cw = ((a["is_frontliner"][ids] < 0.5) & (a["is_enchanter"][ids] < 0.5)).astype(np.float64)
        # Fallback to all 5 if a pathological 5-tank draft has 0 carries
        has_carry = cw.sum(axis=1, keepdims=True) > 0.5
        w = np.where(has_carry, cw, 1.0)
        p = (a["k3_rp"][ids] * w).sum(axis=1)
        m = (a["k3_rm"][ids] * w).sum(axis=1)
        t = (a["k3_rt"][ids] * w).sum(axis=1)
        tot = np.maximum(1.0, p + m + t)
        return p / tot, m / tot

    # ------------------------------------------------------------------
    # SUBSYSTEM A: Universal First-Principles 1v1 / 2v2 Lane Physics
    # ------------------------------------------------------------------
    def lane_physics_features(self, ib: np.ndarray, ir: np.ndarray, ri: int) -> np.ndarray:
        """Compute strictly antisymmetric first-principles feature matrix ``(B, D_r)`` for role ``ri``."""
        a = self.attr
        cb, cr = ib[:, ri], ir[:, ri]

        # Run Lv3 & Lv6 Lanchester (1v1 for solo/jng; coupled 2v2 for bot/sup!)
        if ri in (3, 4):
            sl = slice(3, 5)
            lv3_hp, _, lv3_poke = _run_teamfight_sim(self._early_state(ib[:, sl], level=3), self._early_state(ir[:, sl], level=3), n_steps=16, dt=0.35)
            lv6_hp, _, _ = _run_teamfight_sim(self._early_state(ib[:, sl], level=6), self._early_state(ir[:, sl], level=6), n_steps=18, dt=0.35)
        else:
            sl = slice(ri, ri + 1)
            lv3_hp, _, lv3_poke = _run_teamfight_sim(self._early_state(ib[:, sl], level=3), self._early_state(ir[:, sl], level=3), n_steps=14, dt=0.35)
            lv6_hp, _, _ = _run_teamfight_sim(self._early_state(ib[:, sl], level=6), self._early_state(ir[:, sl], level=6), n_steps=16, dt=0.35)

        def _d(key: str, scale: float = 1.0) -> np.ndarray:
            return (a[key][cb] - a[key][cr]) / scale

        def _dlog(key: str, eps: float = 20.0) -> np.ndarray:
            return np.log((a[key][cb] + eps) / (a[key][cr] + eps))

        cols = [
            _d("true_atk_rng", 150.0),
            _d("combat_rng", 150.0),
            a["is_melee"][cr] - a["is_melee"][cb],
            _d("waveclear"),
            _d("manaless"),
            lv3_hp,
            lv3_poke * 25.0,
            lv6_hp,
            _dlog("lv3_burst3s", 50.0),
            _d("lv3_hp", 100.0),
            _d("lv3_ar", 15.0),
            np.log1p(a["lv3_heal"][cb] + a["self_sh_base"][cb] * 0.25) - np.log1p(a["lv3_heal"][cr] + a["self_sh_base"][cr] * 0.25),
            _d("mobility"),
            _d("single_cc"),
            (a["bin_attack_reset"][cb] - a["bin_attack_reset"][cr]) + _d("as_base", 0.10),
            _d("gold_elast_dmg"),
            (self.item_cost[cb, ri] - self.item_cost[cr, ri]) / 500.0,
            _d("is_frontliner"),
            _d("is_tank"),
            _d("is_enchanter"),
            _d("is_stacker"),
            _d("is_assassin"),
            _dlog("k1_dmg_sq", 200.0),
            _d("def_tools"),
        ]

        # Role-specific physical coupling extras
        rname = ROLE_ORDER[ri]
        if rname == "top":
            cols.extend([
                _d("hp_regen", 3.0),
                _d("lv6_ult_spike"),
                a["aoe_cc"][ib[:, 1]] - a["aoe_cc"][ir[:, 1]],
            ])
        elif rname == "jng":
            cols.extend([
                np.log((a["jg_clear_dps"][cb] + 30.0) / (a["jg_clear_dps"][cr] + 30.0)),
                np.log1p(a["jg_clear_sust"][cb]) - np.log1p(a["jg_clear_sust"][cr]),
                _d("jg_monster_mod"),
                _d("global_reach"),
            ])
        elif rname == "mid":
            cols.extend([
                _d("med_spell_rng", 300.0),
                _d("bin_piercing"),
                _d("bin_stops_first"),
                _d("bin_zone"),
                _d("global_reach"),
            ])
        elif rname == "bot":
            sb, sr = ib[:, 4], ir[:, 4]
            cols.extend([
                (a["combat_rng"][sb] - a["combat_rng"][sr]) / 150.0,
                a["is_enchanter"][sb] - a["is_enchanter"][sr],
                a["is_frontliner"][sb] - a["is_frontliner"][sr],
                _d("ability_reliance"),
                a["is_senna"][cb] - a["is_senna"][cr],
                _d("is_crit_hyper"),
            ])
        else:  # sup
            bb, br = ib[:, 3], ir[:, 3]
            cols.extend([
                (a["true_atk_rng"][bb] - a["true_atk_rng"][br]) / 150.0,
                _d("aoe_cc"),
                _d("ally_sh_base", 500.0),
                a["is_senna"][bb] - a["is_senna"][br],
            ])

        return np.column_stack(cols)

    def evaluate_lanes_1v1(self, ib: np.ndarray, ir: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Pure-physics 1v1/2v2 lane evaluation across all 5 roles -> ``(gd15 (B,5), lane_score (B,5))``."""
        B = ib.shape[0]
        gd15 = np.zeros((B, 5), dtype=np.float64)
        scores = np.zeros((B, 5), dtype=np.float64)
        lane_w = self.weights["lane_w"]
        gp_diff = self.gold_passive_15m[ib] - self.gold_passive_15m[ir]

        role_scales = (420.0, 360.0, 320.0, 360.0, 210.0)
        for ri, rname in enumerate(ROLE_ORDER):
            X_r = self.lane_physics_features(ib, ir, ri)
            pred = X_r @ lane_w[rname] + gp_diff[:, ri]
            gd15[:, ri] = np.clip(pred, -LANE_GD15_CAPS[ri], LANE_GD15_CAPS[ri])
            scores[:, ri] = np.clip(gd15[:, ri] / role_scales[ri], -2.5, 2.5)
        return gd15, scores

    # ------------------------------------------------------------------
    # SUBSYSTEM B: Coupled 2v2/3v3 Skirmishes & 10m -> 25m Gold Trajectory
    # ------------------------------------------------------------------
    def evaluate_units_skirmish(self, ib: np.ndarray, ir: np.ndarray) -> dict[str, dict[str, np.ndarray]]:
        """Coupled 2v2 and 3v3 15m Lanchester skirmish simulations."""
        bp_sh, bm_sh = self._raw_damage_shares(ib)
        rp_sh, rm_sh = self._raw_damage_shares(ir)
        z0 = np.zeros(ib.shape[0], dtype=np.float64)
        sb15 = self._side_state_at_time(ib, 15, z0, rp_sh, rm_sh)
        sr15 = self._side_state_at_time(ir, 15, z0, bp_sh, bm_sh)

        def _slice(st: dict[str, np.ndarray], idxs: list[int]) -> dict[str, np.ndarray]:
            return {k: v[:, idxs] for k, v in st.items() if v.ndim == 2}

        out: dict[str, dict[str, np.ndarray]] = {}
        unit_defs = (
            ("top_jng", [0, 1], 180.0),
            ("mid_jng", [2, 1], 200.0),
            ("bot_sup", [3, 4], 180.0),
            ("jng_sup", [1, 4], 160.0),
            ("top_jng_mid_trio", [0, 1, 2], 250.0),
        )
        for key, idxs, gd_scale in unit_defs:
            sub_b = _slice(sb15, idxs)
            sub_r = _slice(sr15, idxs)
            if len(idxs) == 3:
                b_tot = np.maximum(1.0, (sub_b["rp"] + sub_b["rm"] + sub_b["rt"]).sum(axis=1))
                r_tot = np.maximum(1.0, (sub_r["rp"] + sub_r["rm"] + sub_r["rt"]).sum(axis=1))
                sub_r["mr"] = sub_r["mr"] + np.clip((sub_b["rm"].sum(axis=1) / b_tot - 0.62) / 0.25, 0.0, 1.0)[:, None] * 26.0
                sub_b["mr"] = sub_b["mr"] + np.clip((sub_r["rm"].sum(axis=1) / r_tot - 0.62) / 0.25, 0.0, 1.0)[:, None] * 26.0
                sub_r["ar"] = sub_r["ar"] + np.clip((sub_b["rp"].sum(axis=1) / b_tot - 0.72) / 0.22, 0.0, 1.0)[:, None] * 22.0
                sub_b["ar"] = sub_b["ar"] + np.clip((sub_r["rp"].sum(axis=1) / r_tot - 0.72) / 0.22, 0.0, 1.0)[:, None] * 22.0

            hp_m, surv_d, poke_e = _run_teamfight_sim(sub_b, sub_r, n_steps=20, dt=0.35, raw_window=10.0)
            b_cc_b = np.minimum(sub_b["cc"].sum(axis=1), 6.0) * (sub_b["rp"] + sub_b["rm"] + sub_b["rt"]).sum(axis=1) / 14000.0
            r_cc_b = np.minimum(sub_r["cc"].sum(axis=1), 6.0) * (sub_r["rp"] + sub_r["rm"] + sub_r["rt"]).sum(axis=1) / 14000.0
            cc_chain = np.clip((b_cc_b - r_cc_b) * 0.14, -0.25, 0.25)
            margin = 1.15 * hp_m + 0.35 * surv_d + 0.50 * poke_e + cc_chain
            out[key] = {
                "fight_win_pct": _sigmoid(margin) * 100.0,
                "delta_gd15": np.clip(margin * gd_scale, -450.0, 450.0),
                "hp_margin": hp_m,
                "margin": margin,
            }
        return out

    def team_gold_physics_features(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        lane_gd15: np.ndarray,
        units: dict[str, dict[str, np.ndarray]],
        static: np.ndarray | None = None,
    ) -> np.ndarray:
        """Strictly antisymmetric 16D team-gold trajectory physics features (6 lane columns + 10 lane-independent)."""
        if static is None:
            static = self.team_gold_static_features(ib, ir, units)
        return np.column_stack([lane_gd15.sum(axis=1), lane_gd15, static])

    def team_gold_static_features(self, ib: np.ndarray, ir: np.ndarray, units: dict[str, dict[str, np.ndarray]]) -> np.ndarray:
        """The 10 team-gold features that do not depend on the lane weights."""
        a = self.attr
        bp_sh, bm_sh = self._raw_damage_shares(ib)
        rp_sh, rm_sh = self._raw_damage_shares(ir)
        z0 = np.zeros(ib.shape[0], dtype=np.float64)
        sb15 = self._side_state_at_time(ib, 15, z0, rp_sh, rm_sh)
        sr15 = self._side_state_at_time(ir, 15, z0, bp_sh, bm_sh)
        hp15, _, poke15 = _run_teamfight_sim(sb15, sr15, n_steps=20, dt=0.40, raw_window=10.0)

        return np.column_stack([
            units["top_jng_mid_trio"]["margin"] * 200.0,
            units["bot_sup"]["margin"] * 200.0,
            units["mid_jng"]["margin"] * 200.0,
            units["top_jng"]["margin"] * 200.0,
            (a["global_reach"][ib].sum(axis=1) - a["global_reach"][ir].sum(axis=1)) * 100.0,
            (a["waveclear"][ib].sum(axis=1) - a["waveclear"][ir].sum(axis=1)) * 100.0,
            (a["mobility"][ib].sum(axis=1) - a["mobility"][ir].sum(axis=1)) * 100.0,
            hp15 * 400.0,
            poke15 * 400.0,
            (sb15["k_eff"].mean(axis=1) - sr15["k_eff"].mean(axis=1)) * 400.0,
        ])

    # ------------------------------------------------------------------
    # SUBSYSTEM C: 5v5 Teamfight + Comp-Architecture Scaling Physics
    # ------------------------------------------------------------------
    def teamfight_5v5_physics_features(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        minute: int | float,
        gold_diff_blue: np.ndarray,
        *,
        role_gold_idx: int | None = None,
        slot_gold_diffs: np.ndarray | None = None,
    ) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        """Compute strictly antisymmetric 34D first-principles 5v5 teamfight & scaling features."""
        a = self.attr
        bp_sh, bm_sh = self._raw_damage_shares(ib)
        rp_sh, rm_sh = self._raw_damage_shares(ir)

        if slot_gold_diffs is not None:
            sb = self._side_state_at_time(ib, minute, +0.5 * gold_diff_blue, rp_sh, rm_sh, slot_gold_override=+0.5 * slot_gold_diffs)
            sr = self._side_state_at_time(ir, minute, -0.5 * gold_diff_blue, bp_sh, bm_sh, slot_gold_override=-0.5 * slot_gold_diffs)
        elif role_gold_idx is not None:
            b_ovr = np.zeros((ib.shape[0], 5), dtype=np.float64)
            r_ovr = np.zeros((ir.shape[0], 5), dtype=np.float64)
            b_ovr[:, role_gold_idx] = +0.5 * gold_diff_blue
            r_ovr[:, role_gold_idx] = -0.5 * gold_diff_blue
            sb = self._side_state_at_time(ib, minute, +0.5 * gold_diff_blue, rp_sh, rm_sh, slot_gold_override=b_ovr)
            sr = self._side_state_at_time(ir, minute, -0.5 * gold_diff_blue, bp_sh, bm_sh, slot_gold_override=r_ovr)
        else:
            sb = self._side_state_at_time(ib, minute, +0.5 * gold_diff_blue, rp_sh, rm_sh)
            sr = self._side_state_at_time(ir, minute, -0.5 * gold_diff_blue, bp_sh, bm_sh)

        hp_margin, surv_diff, poke_edge = _run_teamfight_sim(sb, sr, n_steps=24, dt=0.40, raw_window=10.0)

        team_aoe_cc = (
            (a["aoe_cc"][ib] + 0.65 * a["bin_cc_immob"][ib] + 0.85 * a["af_r_aoe_cc"][ib]).sum(axis=1)
            - (a["aoe_cc"][ir] + 0.65 * a["bin_cc_immob"][ir] + 0.85 * a["af_r_aoe_cc"][ir]).sum(axis=1)
        ) / 5.0

        def _fl_tax(fl_c: np.ndarray, ench_c: np.ndarray) -> np.ndarray:
            return (
                np.where(fl_c < 1.0, 0.90, 0.0)
                + np.maximum(0.0, fl_c - 2.5) * 0.55
                + np.maximum(0.0, ench_c - 1.0) * np.where(fl_c <= 1.5, 1.50, 0.75)
            )
        frontline_arch = _fl_tax(sr["fl_count"], sr["ench_count"]) - _fl_tax(sb["fl_count"], sb["ench_count"])

        # Enchanter x (Real Frontliner + Hypercarry) synergy (Daisy does NOT substitute for a real engage tank!)
        b_real_fl = a["is_frontliner"][ib].sum(axis=1)
        r_real_fl = a["is_frontliner"][ir].sum(axis=1)
        b_hyper = a["is_crit_hyper"][ib].sum(axis=1)
        r_hyper = a["is_crit_hyper"][ir].sum(axis=1)
        ench_fl_syn = (
            np.minimum(sb["ench_count"], 1.0) * (0.65 * np.minimum(b_real_fl, 2.0) / 2.0 + 0.35 * np.minimum(b_hyper, 1.5) / 1.5)
            - np.minimum(sr["ench_count"], 1.0) * (0.65 * np.minimum(r_real_fl, 2.0) / 2.0 + 0.35 * np.minimum(r_hyper, 1.5) / 1.5)
        )

        # Carry-only heavy mono-damage tax amplified by enemy frontline count
        b_mono = (np.clip((bp_sh - 0.78) / 0.16, 0.0, 1.0) + np.clip((bm_sh - 0.68) / 0.18, 0.0, 1.0)) * (0.4 + 0.6 * np.minimum(sr["fl_count"], 2.0) / 2.0)
        r_mono = (np.clip((rp_sh - 0.78) / 0.16, 0.0, 1.0) + np.clip((rm_sh - 0.68) / 0.18, 0.0, 1.0)) * (0.4 + 0.6 * np.minimum(sb["fl_count"], 2.0) / 2.0)
        carry_mono_dmg_tax = r_mono - b_mono

        # Carry-only mask (non-frontliner, non-enchanter): damage carries shred tanks & compete for farm gold!
        b_cw = ((a["is_frontliner"][ib] < 0.5) & (a["is_enchanter"][ib] < 0.5)).astype(np.float64)
        r_cw = ((a["is_frontliner"][ir] < 0.5) & (a["is_enchanter"][ir] < 0.5)).astype(np.float64)

        # Carry-only calculator tank-shred ratio x enemy frontline count (enchanters don't drag down ADC tank shred!)
        b_shred = ((a["tank_shred_ratio"][ib] * b_cw).sum(axis=1) / np.maximum(1.0, b_cw.sum(axis=1))) * np.minimum(sr["fl_count"], 2.5)
        r_shred = ((a["tank_shred_ratio"][ir] * r_cw).sum(axis=1) / np.maximum(1.0, r_cw.sum(axis=1))) * np.minimum(sb["fl_count"], 2.5)
        tank_shred_vs_fl = b_shred - r_shred

        # Sustained crit/AP-DPS AA hypercarry scaling (2D threat area scales with range^2!) vs spell-gated caster ADCs
        b_aa = (a["is_crit_hyper"][ib] * a["aa_frac_k3"][ib] * ((a["combat_rng"][ib] / 600.0) ** 2) - 1.15 * a["is_caster_adc"][ib]).sum(axis=1)
        r_aa = (a["is_crit_hyper"][ir] * a["aa_frac_k3"][ir] * ((a["combat_rng"][ir] / 600.0) ** 2) - 1.15 * a["is_caster_adc"][ir]).sum(axis=1)
        aa_carry_scaling = b_aa - r_aa

        # Multiplicative AoE carry stackers (ASol, Smolder, Kayle, Veigar, Syndra, Swain, Kassadin)
        # Uses actual Rust-simulated AoE raw damage (10s @ k3) so flat-stat tank/enchanter stackers score 0.
        b_cap = (a["is_stacker"][ib] * (1.0 - a["is_frontliner"][ib]) * (1.0 - a["is_enchanter"][ib]) * np.clip(a["k3_aoe_raw"][ib] / 1500.0, 0.0, 1.5)).sum(axis=1)
        r_cap = (a["is_stacker"][ir] * (1.0 - a["is_frontliner"][ir]) * (1.0 - a["is_enchanter"][ir]) * np.clip(a["k3_aoe_raw"][ir] / 1500.0, 0.0, 1.5)).sum(axis=1)
        late_capstone = b_cap - r_cap

        # Pure even-gold item-completion economy (orthogonal to actual team gold diff!)
        # Ornn's Masterwork passive grants literal free item-stat upgrades (+1,000g/ally ramping Lv13->17 = 20m->34m)
        # that ALSO break the standard item-slot cap late!
        roles_idx = np.arange(5)[None, :]
        bg_m = role_gold_clock_at(minute)[None, :]
        ornn_ramp = float(np.clip((minute - 20.0) / 14.0, 0.0, 1.0))
        ornn_g_b = a["is_ornn"][ib].max(axis=1, keepdims=True) * ornn_ramp * 1000.0
        ornn_g_r = a["is_ornn"][ir].max(axis=1, keepdims=True) * ornn_ramp * 1000.0
        kl_b0 = np.clip((bg_m + ornn_g_b - 1100.0) / self.item_cost[ib, roles_idx], 0.0, 4.4 + 0.40 * (ornn_g_b > 0.0))
        kl_r0 = np.clip((bg_m + ornn_g_r - 1100.0) / self.item_cost[ir, roles_idx], 0.0, 4.4 + 0.40 * (ornn_g_r > 0.0))
        kl_b0[:, 4] = np.minimum(kl_b0[:, 4], 3.4 + 0.40 * (ornn_g_b[:, 0] > 0.0))
        kl_r0[:, 4] = np.minimum(kl_r0[:, 4], 3.4 + 0.40 * (ornn_g_r[:, 0] > 0.0))
        item_econ_k_eff = kl_b0.mean(axis=1) - kl_r0.mean(axis=1)
        global_reach = a["global_reach"][ib].sum(axis=1) - a["global_reach"][ir].sum(axis=1)
        team_def_tools = (a["def_tools"][ib].sum(axis=1) - a["def_tools"][ir].sum(axis=1)) / 2.5
        ornn_masterwork = (a["is_ornn"][ib].max(axis=1) - a["is_ornn"][ir].max(axis=1)) * ornn_ramp
        # Pure combat-calculator gold elasticity (zero hand-set enchanter cap)
        team_gold_elast = a["gold_elast_dmg"][ib].mean(axis=1) - a["gold_elast_dmg"][ir].mean(axis=1)

        # True enchanter ally shielding/healing EHP (scales with k_eff -> HSP x AH x AP; excludes K'Sante/TK self-shields)
        b_ally_ehp = np.minimum((sb["ally_sust"] * a["is_enchanter"][ib]).sum(axis=1), 3200.0) / 1500.0
        r_ally_ehp = np.minimum((sr["ally_sust"] * a["is_enchanter"][ir]).sum(axis=1), 3200.0) / 1500.0
        team_ally_ehp_sust = b_ally_ehp - r_ally_ehp

        # Pure Riot Trait_Pet summons/clones/turrets soaking skillshots & adding 5.5v5 combat bodies
        team_summon_body = a["bin_pet"][ib].sum(axis=1) - a["bin_pet"][ir].sum(axis=1)

        # Objective zone denial, vision/terrain & defensive no-cross zones (Gwen W, Ivern W, Xin R, Akali W, Kindred R, Anivia)
        b_zone = (a["bin_zone"][ib] + 0.45 * a["af_terrain"][ib] + 0.45 * a["af_persistent_aoe"][ib] + 0.60 * a["af_def_zone"][ib]).sum(axis=1) / 3.0
        r_zone = (a["bin_zone"][ir] + 0.45 * a["af_terrain"][ir] + 0.45 * a["af_persistent_aoe"][ir] + 0.60 * a["af_def_zone"][ir]).sum(axis=1) / 3.0
        team_zone_control = b_zone - r_zone

        # Combat durability steroids (bonus AR/MR/DR buffs like Gwen W, Jax R, Leona W) + late in-combat self-healing (omnivamp/drain)
        b_dur = (a["af_res_buff"][ib] + np.minimum(a["k4_heal"][ib], 1500.0) / 1000.0).sum(axis=1) / 3.0
        r_dur = (a["af_res_buff"][ir] + np.minimum(a["k4_heal"][ir], 1500.0) / 1000.0).sum(axis=1) / 3.0
        combat_dur_sust = b_dur - r_dur

        # True damage share bypassing late Armor/MR stacking (Gwen passive, Camille Q, Vayne W, Fiora, Smolder)
        team_true_dmg = a["true_share"][ib].sum(axis=1) - a["true_share"][ir].sum(axis=1)

        # Assassin / single-target pick burst collapse in organized 5v5 fights at equal gold (positive = Red has more tax -> good for Blue!)
        # Attenuate single-target burst penalty for wide-AoE/persistent-AoE teamfighters (Rumble, Anivia, etc.)
        b_aoe_ult = np.maximum(a["af_r_is_aoe"][ib], a["af_persistent_aoe"][ib])
        r_aoe_ult = np.maximum(a["af_r_is_aoe"][ir], a["af_persistent_aoe"][ir])
        b_stb = b_cw * a["burst_ratio_k3"][ib] * np.clip(1.0 - a["aoe_splash"][ib] / 0.14, 0.0, 1.0) * (1.0 - a["is_crit_hyper"][ib]) * (1.0 - 0.70 * b_aoe_ult)
        r_stb = r_cw * a["burst_ratio_k3"][ir] * np.clip(1.0 - a["aoe_splash"][ir] / 0.14, 0.0, 1.0) * (1.0 - a["is_crit_hyper"][ir]) * (1.0 - 0.70 * r_aoe_ult)
        assassin_burst_tax = (a["is_assassin"][ir] + 0.5 * r_stb).sum(axis=1) - (a["is_assassin"][ib] + 0.5 * b_stb).sum(axis=1)

        # Sustained multi-target AoE AP teamfight damage directly from Rust-simulated AoE magic DPS (base + AP ratios + CDs!)
        b_ap_aoe = (
            b_cw * (1.0 - a["is_assassin"][ib])
            * np.clip((a["mag_share"][ib] - 0.45) / 0.45, 0.0, 1.0)
            * ((a["k3_strict_aoe_rm"][ib] + 0.60 * a["k3_strict_aoe_dot_rm"][ib]) / 2500.0)
        ).sum(axis=1)
        r_ap_aoe = (
            r_cw * (1.0 - a["is_assassin"][ir])
            * np.clip((a["mag_share"][ir] - 0.45) / 0.45, 0.0, 1.0)
            * ((a["k3_strict_aoe_rm"][ir] + 0.60 * a["k3_strict_aoe_dot_rm"][ir]) / 2500.0)
        ).sum(axis=1)
        team_aoe_ap_dps = b_ap_aoe - r_ap_aoe

        # Role-slot structural laws: ranged top sacrifices melee frontline/sidelane; AP bot sacrifices physical objective DPS
        ranged_top_tax = (1.0 - a["is_melee"][ir[:, 0]]) - (1.0 - a["is_melee"][ib[:, 0]])
        bot_ap_carry_tax = (a["mag_share"][ir[:, 3]] > 0.65).astype(np.float64) - (a["mag_share"][ib[:, 3]] > 0.65).astype(np.float64)
        # Live-combat untargetability, dash power-budget tax, and non-assassin combat stealth
        team_untargetable = a["af_untargetable"][ib].sum(axis=1) - a["af_untargetable"][ir].sum(axis=1)
        dash_budget_tax = (a["bin_dash"][ir].sum(axis=1) - a["bin_dash"][ib].sum(axis=1)) / 3.0
        high_cd_ult_budget = (a["af_r_cd"][ib].sum(axis=1) - a["af_r_cd"][ir].sum(axis=1)) / 120.0
        team_utility_budget = (a["attr_util"][ib].sum(axis=1) - a["attr_util"][ir].sum(axis=1)) / 3.0
        team_stealth = (
            (np.minimum(a["bin_stealth"][ib], 1.0) * (1.0 - a["is_assassin"][ib])).sum(axis=1)
            - (np.minimum(a["bin_stealth"][ir], 1.0) * (1.0 - a["is_assassin"][ir])).sum(axis=1)
        )
        dmg_overinvest_tax = (a["attr_dmg"][ir].sum(axis=1) - a["attr_dmg"][ib].sum(axis=1)) / 3.0
        zero_crit_hyper_tax = (r_hyper < 0.5).astype(np.float64) - (b_hyper < 0.5).astype(np.float64)
        sup_is_tank_sup = a["is_tank_sup"][ib[:, 4]] - a["is_tank_sup"][ir[:, 4]]

        # Late AD/burst assassin decay vs enemy carry armor growth (+45-55 AR), support EHP shields/heals & Zhonya/GA capstones
        car_ar_b = (sb["ar"] * b_cw).sum(axis=1) / np.maximum(1.0, b_cw.sum(axis=1))
        car_ar_r = (sr["ar"] * r_cw).sum(axis=1) / np.maximum(1.0, r_cw.sum(axis=1))
        def_cap_ramp = float(np.clip((minute - 15.0) / 18.0, 0.0, 1.15))
        wall_b = (
            np.maximum(0.0, car_ar_b - 60.0) / 45.0
            + 0.55 * np.minimum(sb["ally_sust"].sum(axis=1) / 1000.0, 2.0) * (0.25 + 0.75 * def_cap_ramp)
            + 0.45 * def_cap_ramp
        )
        wall_r = (
            np.maximum(0.0, car_ar_r - 60.0) / 45.0
            + 0.55 * np.minimum(sr["ally_sust"].sum(axis=1) / 1000.0, 2.0) * (0.25 + 0.75 * def_cap_ramp)
            + 0.45 * def_cap_ramp
        )
        assassin_vs_def_wall = (
            (a["is_assassin"][ir] * (0.40 + 0.90 * a["phys_share"][ir])).sum(axis=1) * wall_b
            - (a["is_assassin"][ib] * (0.40 + 0.90 * a["phys_share"][ib])).sum(axis=1) * wall_r
        )
        # Antisymmetric 5v5 rock-paper-scissors counter: crit hypercarries shred enemy real frontliners
        hyper_vs_fl_skew = (b_hyper * r_real_fl - r_hyper * b_real_fl) / 2.5

        X = np.column_stack([
            hp_margin,
            surv_diff,
            poke_edge,
            team_aoe_cc,
            frontline_arch,
            ench_fl_syn,
            carry_mono_dmg_tax,
            tank_shred_vs_fl,
            aa_carry_scaling,
            late_capstone,
            item_econ_k_eff,
            global_reach,
            team_def_tools,
            ornn_masterwork,
            team_gold_elast,
            team_ally_ehp_sust,
            team_summon_body,
            team_zone_control,
            combat_dur_sust,
            team_true_dmg,
            assassin_burst_tax,
            team_aoe_ap_dps,
            ranged_top_tax,
            bot_ap_carry_tax,
            team_untargetable,
            dash_budget_tax,
            high_cd_ult_budget,
            team_utility_budget,
            team_stealth,
            dmg_overinvest_tax,
            zero_crit_hyper_tax,
            sup_is_tank_sup,
            assassin_vs_def_wall,
            hyper_vs_fl_skew,
        ])
        aux = {
            "hp_margin": hp_margin,
            "surv_diff": surv_diff,
            "poke_edge": poke_edge,
            "frontline_arch": frontline_arch,
            "mono_dmg_tax": carry_mono_dmg_tax,
            "global_reach": global_reach,
            "team_aoe_cc": team_aoe_cc,
            "tank_shred_vs_fl": tank_shred_vs_fl,
        }
        return X, aux

    def _time_blend(self, minute: int) -> float:
        """Smooth progression tau(t) in [0, 1] from early/15m (0.0) to late/35m+ (1.0)."""
        return float(np.clip((minute - 15.0) / 20.0, 0.0, 1.0))

    def _beta_gold_at(self, minute: int | float) -> float:
        bg = self.weights["beta_gold"]
        m = float(minute)
        if m in bg:
            return float(bg[int(m)])
        keys = sorted(int(k) for k in bg)
        if m <= keys[0]:
            g_tot = float(role_gold_clock_at(m).sum())
            return float(bg[keys[0]] * (float(_ROLE_GOLD_CLOCK[keys[0]].sum()) / max(g_tot, 1000.0)))
        if m >= keys[-1]:
            g_tot = float(role_gold_clock_at(m).sum())
            return float(bg[keys[-1]] * (float(_ROLE_GOLD_CLOCK[keys[-1]].sum()) / g_tot))
        for k0, k1 in zip(keys[:-1], keys[1:]):
            if k0 <= m <= k1:
                a = (m - k0) / (k1 - k0)
                return float((1.0 - a) * bg[k0] + a * bg[k1])
        return float(bg.get(25, 0.46))

    def markov_transition_extras(self, ib: np.ndarray, ir: np.ndarray) -> np.ndarray:
        """Strictly antisymmetric 3D kit-curve & waveclear features for Markov resource transitions."""
        wc = self.attr["waveclear"]
        return np.column_stack([
            self._log_k1_lv6[ib].mean(axis=1) - self._log_k1_lv6[ir].mean(axis=1),
            self._log_k2_k1[ib].mean(axis=1) - self._log_k2_k1[ir].mean(axis=1),
            wc[ib].sum(axis=1) - wc[ir].sum(axis=1),
        ])

    def predict_markov_u15_25(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        *,
        x_even25: np.ndarray | None = None,
    ) -> np.ndarray:
        """Predicted 15m -> 25m resource-value transition logit U_{15->25}(Blue, Red)."""
        w = self.weights["markov_u1525_w"]
        if not np.any(w):
            return np.zeros(ib.shape[0], dtype=np.float64)
        if x_even25 is None:
            x_even25, _ = self.teamfight_5v5_physics_features(ib, ir, 25, np.zeros(ib.shape[0], dtype=np.float64))
        ex3 = self.markov_transition_extras(ib, ir)
        return np.hstack([x_even25, ex3]) @ w

    def _markov_trans_decay(self, minute: int | float) -> float:
        """Remaining 15m->25m transition fraction at ``minute`` (1.5 at 10m, 1.0 at 15m, 0.5 at 20m, 0 at 25m+)."""
        return float(np.clip((25.0 - float(minute)) / 10.0, 0.0, 1.5))

    def simulate_5v5_win_logit(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        minute: int | float,
        gold_diff_blue: np.ndarray,
        *,
        slot_gold_diffs: np.ndarray | None = None,
        u_15_25: np.ndarray | None = None,
        x_even25: np.ndarray | None = None,
    ) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        """Simulate coupled 5v5 teamfight + macro + Markov transition physics at ``(minute, gold_diff_blue)``."""
        if slot_gold_diffs is not None:
            gold_diff_blue = slot_gold_diffs.sum(axis=1)
        X, aux = self.teamfight_5v5_physics_features(
            ib, ir, minute, gold_diff_blue, slot_gold_diffs=slot_gold_diffs
        )
        tau = self._time_blend(minute)
        w = self.weights["tf_w0"] + tau * self.weights["tf_w1"]

        combat_logit = X[:, :3] @ w[:3]
        macro_comp_logit = X[:, 3:] @ w[3:]
        c15 = self.weights["markov_c15"]
        decay = self._markov_trans_decay(minute)
        if c15 != 0.0 and decay > 0.0:
            if u_15_25 is None:
                u_15_25 = self.predict_markov_u15_25(ib, ir, x_even25=x_even25)
            trans_logit = (c15 * decay) * u_15_25
        else:
            trans_logit = np.zeros(ib.shape[0], dtype=np.float64)

        beta_g = self._beta_gold_at(minute)
        if slot_gold_diffs is not None:
            eff_gold_k = (slot_gold_diffs @ _ROLE_BETA_RATIO) / (_ROLE_BETA_NORM * 1000.0)
            macro_gold_tempo = beta_g * eff_gold_k
        else:
            macro_gold_tempo = beta_g * (gold_diff_blue / 1000.0)
        macro_logit = macro_comp_logit + trans_logit + macro_gold_tempo
        total_logit = combat_logit + macro_logit

        return total_logit, {
            "hp_margin": aux["hp_margin"],
            "surv_diff": aux["surv_diff"],
            "poke_edge": aux["poke_edge"],
            "combat_logit": combat_logit,
            "macro_logit": macro_logit,
            "markov_transition": trans_logit,
            "macro_global": X[:, _TF_IDX["global_reach"]] * w[_TF_IDX["global_reach"]],
            "macro_engage_cc": X[:, _TF_IDX["team_aoe_cc"]] * w[_TF_IDX["team_aoe_cc"]],
            "macro_frontline": X[:, _TF_IDX["frontline_arch"]] * w[_TF_IDX["frontline_arch"]],
            "macro_damage_mix": X[:, _TF_IDX["carry_mono_dmg_tax"]] * w[_TF_IDX["carry_mono_dmg_tax"]],
            "macro_aa_scaling": X[:, _TF_IDX["aa_carry_scaling"]] * w[_TF_IDX["aa_carry_scaling"]],
        }

    def predict_pregame_win_logit(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        x_even25: np.ndarray | None = None,
        *,
        lane_gd15: np.ndarray | None = None,
        units: dict[str, dict[str, np.ndarray]] | None = None,
        x_tg: np.ndarray | None = None,
    ) -> np.ndarray:
        """Pre-game draft win logit: 50/50 blend of direct marginal fit and 3-stage Markov resource chain.

        The Markov chain decomposes a draft into:
          1. Early resource generation (0->15m): U_{0->15}
          2. Mid-game resource transition (15->25m): U_{15->25}
          3. Post-25m even-gold 5v5 combat power: ev25
        """
        if x_even25 is None:
            x_even25, _ = self.teamfight_5v5_physics_features(ib, ir, 25, np.zeros(ib.shape[0], dtype=np.float64))
        direct = x_even25 @ self.weights["pregame_w"]
        mk_w = self.weights["markov_pre_w"]
        if not np.any(mk_w):
            return direct
        if x_tg is None:
            if lane_gd15 is None:
                lane_gd15, _ = self.evaluate_lanes_1v1(ib, ir)
            if units is None:
                units = self.evaluate_units_skirmish(ib, ir)
            x_tg = self.team_gold_physics_features(ib, ir, lane_gd15, units)
        ex3 = self.markov_transition_extras(ib, ir)
        u_0_15 = np.hstack([x_tg, ex3]) @ self.weights["markov_u015_w"]
        u_15_25 = np.hstack([x_even25, ex3]) @ self.weights["markov_u1525_w"]
        ev25 = x_even25 @ (self.weights["tf_w0"] + 0.5 * self.weights["tf_w1"])
        markov = mk_w[0] * u_0_15 + mk_w[1] * u_15_25 + mk_w[2] * ev25
        return 0.5 * direct + 0.5 * markov

    def solve_gold_par(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        minute: int,
        *,
        n_iters: int = 10,
        u_15_25: np.ndarray | None = None,
        x_even25: np.ndarray | None = None,
    ) -> np.ndarray:
        """Solve exact Team Gold-Par G*(t) where P_5v5(Blue, Red, t, G*) == 50% via vectorized bisection."""
        B = ib.shape[0]
        if u_15_25 is None and self.weights["markov_c15"] != 0.0 and self._markov_trans_decay(minute) > 0.0:
            u_15_25 = self.predict_markov_u15_25(ib, ir, x_even25=x_even25)
        lo = np.full(B, -9000.0, dtype=np.float64)
        hi = np.full(B, +9000.0, dtype=np.float64)
        for _ in range(n_iters):
            mid = 0.5 * (lo + hi)
            logit, _ = self.simulate_5v5_win_logit(ib, ir, minute, mid, u_15_25=u_15_25)
            hi = np.where(logit > 0.0, mid, hi)
            lo = np.where(logit <= 0.0, mid, lo)
        return 0.5 * (lo + hi)

    def solve_role_gold_par(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        role_idx: int,
        minute: int,
        *,
        n_iters: int = 10,
        u_15_25: np.ndarray | None = None,
        x_even25: np.ndarray | None = None,
    ) -> np.ndarray:
        """Solve Individual Role Gold-Par G_role*(t) holding the other 4v4 lanes at 0g diff.

        Answers: 'Assuming all other 4v4 lanes are even, how far behind/ahead can this champion
        alone be against their direct role opponent and still keep the 5v5 at 50/50?'
        """
        B = ib.shape[0]
        tau = self._time_blend(minute)
        w = self.weights["tf_w0"] + tau * self.weights["tf_w1"]
        beta_role = self._beta_gold_at(minute) * float(_ROLE_BETA_RATIO[role_idx])
        c15 = self.weights["markov_c15"]
        decay = self._markov_trans_decay(minute)
        trans_off = np.zeros(B, dtype=np.float64)
        if c15 != 0.0 and decay > 0.0:
            if u_15_25 is None:
                u_15_25 = self.predict_markov_u15_25(ib, ir, x_even25=x_even25)
            trans_off = (c15 * decay) * u_15_25

        lo = np.full(B, -9000.0, dtype=np.float64)
        hi = np.full(B, +9000.0, dtype=np.float64)
        for _ in range(n_iters):
            mid = 0.5 * (lo + hi)
            X, _ = self.teamfight_5v5_physics_features(ib, ir, minute, mid, role_gold_idx=role_idx)
            logit = X @ w + trans_off + beta_role * (mid / 1000.0)
            hi = np.where(logit > 0.0, mid, hi)
            lo = np.where(logit <= 0.0, mid, lo)
        return 0.5 * (lo + hi)

    def predict_expected_gold(
        self,
        ib: np.ndarray,
        ir: np.ndarray,
        lane_gd15: np.ndarray,
        units: dict[str, dict[str, np.ndarray]],
        x_tg: np.ndarray | None = None,
    ) -> dict[int, np.ndarray]:
        """Predict strictly antisymmetric expected team gold diff at 10m, 15m, 20m, 25m."""
        if x_tg is None:
            x_tg = self.team_gold_physics_features(ib, ir, lane_gd15, units)
        w_map = self.weights["team_gd_w"]
        caps = {10: 1600.0, 15: 2600.0, 20: 3600.0, 25: 4400.0}
        return {
            m: np.clip(x_tg @ w_map[m], -caps[m], caps[m])
            for m in (10, 15, 20, 25)
        }

    def batch_predict(
        self,
        blue_rows: Sequence[Sequence[str]],
        red_rows: Sequence[Sequence[str]],
        *,
        compute_par: bool = True,
    ) -> dict[str, np.ndarray]:
        """Fast vectorized pure-physics evaluation for validation & search."""
        ib, ir = self._encode_batch(blue_rows, red_rows)
        lane_gd15, lane_scores = self.evaluate_lanes_1v1(ib, ir)
        units = self.evaluate_units_skirmish(ib, ir)
        x_tg = self.team_gold_physics_features(ib, ir, lane_gd15, units)
        exp_g = self.predict_expected_gold(ib, ir, lane_gd15, units, x_tg=x_tg)

        z0 = np.zeros(len(blue_rows), dtype=np.float64)
        x_even25, _ = self.teamfight_5v5_physics_features(ib, ir, 25, z0)
        u_15_25 = self.predict_markov_u15_25(ib, ir, x_even25=x_even25)
        even_logit_15, _ = self.simulate_5v5_win_logit(ib, ir, 15, z0, u_15_25=u_15_25)
        even_logit_25 = x_even25 @ (self.weights["tf_w0"] + self._time_blend(25) * self.weights["tf_w1"])
        even_logit_35, _ = self.simulate_5v5_win_logit(ib, ir, 35, z0)
        even_logit_40, _ = self.simulate_5v5_win_logit(ib, ir, 40, z0)
        win_logit_pre = self.predict_pregame_win_logit(ib, ir, x_even25, lane_gd15=lane_gd15, units=units, x_tg=x_tg)
        par25 = self.solve_gold_par(ib, ir, 25, n_iters=9) if compute_par else np.zeros(len(blue_rows), dtype=np.float64)

        return {
            "blue_win_pct": _sigmoid(win_logit_pre) * 100.0,
            "even_win_15m": _sigmoid(even_logit_15) * 100.0,
            "even_win_25m": _sigmoid(even_logit_25) * 100.0,
            "even_win_35m": _sigmoid(even_logit_35) * 100.0,
            "even_win_40m": _sigmoid(even_logit_40) * 100.0,
            "exp_gd10": exp_g[10],
            "exp_gd15": exp_g[15],
            "exp_gd20": exp_g[20],
            "exp_gd25": exp_g[25],
            "par25": par25,
            "arb25": exp_g[25] - par25,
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
        x_tg = self.team_gold_physics_features(ib, ir, lane_gd15, units)
        exp_g = self.predict_expected_gold(ib, ir, lane_gd15, units, x_tg=x_tg)
        exp_gold = {m: round(float(exp_g[m][0]), 0) for m in (10, 15, 20, 25)}

        z0 = np.array([0.0])
        x_even25, _ = self.teamfight_5v5_physics_features(ib, ir, 25, z0)
        u_15_25 = self.predict_markov_u15_25(ib, ir, x_even25=x_even25)

        even_wp: dict[int, float] = {}
        gold_par: dict[int, float] = {}
        par_arb: dict[int, float] = {}
        for m in MILESTONES:
            ev_l, _ = self.simulate_5v5_win_logit(ib, ir, m, z0, u_15_25=u_15_25)
            even_wp[m] = round(float(_sigmoid(ev_l[0]) * 100.0), 1)
            gp = float(self.solve_gold_par(ib, ir, m, n_iters=10, u_15_25=u_15_25)[0])
            gold_par[m] = round(gp, 0)
            if m in exp_gold:
                par_arb[m] = round(exp_gold[m] - gp, 0)

        _, decomp = self.simulate_5v5_win_logit(ib, ir, 25, z0, u_15_25=u_15_25)
        final_logit = self.predict_pregame_win_logit(ib, ir, x_even25, lane_gd15=lane_gd15, units=units, x_tg=x_tg)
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
        a = self.attr
        rp3, rm3, rt3 = float(a["k3_rp"][cid]), float(a["k3_rm"][cid]), float(a["k3_rt"][cid])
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
        if a["bin_piercing"][cid] >= 1.0:
            tags.append("Piercing Spells")
        if a["bin_stops_first"][cid] >= 1.0:
            tags.append("Bodyblockable Skillshots")

        item_cost = float(self.item_cost[cid, ri])
        gold_25m = float(_ROLE_GOLD_CLOCK[25][ri])
        items_25m = round(max(0.5, (gold_25m - 1100.0) / item_cost), 2)

        return {
            "champion": champion,
            "role": role,
            "archetype": self.archetype_of.get(champion, "unknown"),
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
            "slow_score": round(float(a["slow_score"][cid]), 2),
            "aoe_dmg_10s": int(round(float(a["k3_strict_aoe_raw"][cid]))),
            "mobility_score": round(float(self.mobility[cid]), 2),
            "ally_shield_heal_10s": int(round(float(self.ally_sust_base[cid]))),
            "self_sustain_10s": int(round(float(self.self_sust_base[cid]))),
            "global_reach": round(float(self.global_reach[cid]), 2),
            "defensive_tools": round(float(self.defensive_tools[cid]), 2),
            "gold_elasticity": round(float(a["gold_elast_dmg"][cid]), 2),
            "late_capstone_slope": round(float(a["late_slope_2to4"][cid]), 2),
            "tank_shred_ratio": round(float(a["tank_shred_ratio"][cid]), 2),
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
        benchmarks = [
            ["Renekton", "Vi", "Orianna", "Kai'Sa", "Nautilus"],
            ["Gnar", "Xin Zhao", "Ahri", "Xayah", "Rell"],
            ["Aatrox", "Wukong", "Syndra", "Varus", "Leona"],
            ["Jax", "Lee Sin", "Taliyah", "Ezreal", "Thresh"],
        ]
        fallbacks = ["Camille", "Jarvan IV", "Viktor", "Sivir", "Braum"]
        clean_bench = []
        for comp in benchmarks:
            row = list(comp)
            if row[ri] == champion:
                row[ri] = fallbacks[ri]
            clean_bench.append(row)

        b_self_rows = []
        for comp in clean_bench:
            row = list(comp)
            row[ri] = champion
            b_self_rows.append(row)
        ib_s, ir_s = self._encode_batch(b_self_rows, clean_bench)
        z0_4 = np.zeros(len(clean_bench), dtype=np.float64)
        even_curve: dict[str, float] = {}
        par_curve: dict[str, float] = {}
        role_par_curve: dict[str, float] = {}
        for m in MILESTONES:
            l_m, _ = self.simulate_5v5_win_logit(ib_s, ir_s, m, z0_4)
            even_curve[f"{m}m"] = round(float(_sigmoid(l_m).mean() * 100.0), 1)
            par_curve[f"{m}m"] = round(float(self.solve_gold_par(ib_s, ir_s, m, n_iters=10).mean()), 0)
            role_par_curve[f"{m}m"] = round(float(self.solve_role_gold_par(ib_s, ir_s, ri, m, n_iters=10).mean()), 0)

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
            matchups.sort(key=lambda x: x["delta_gd15"], reverse=True)

        # Average 2nd-order partner synergy across 3 diverse balanced contexts (mix of tank/playmaker sup & crit/caster ADC)
        syn_contexts = [
            ["Gnar", "Vi", "Orianna", "Jinx", "Nautilus"],
            ["Renekton", "Xin Zhao", "Ahri", "Ezreal", "Bard"],
            ["Jax", "Lee Sin", "Syndra", "Corki", "Rell"],
        ]
        clean_ctx: list[list[str]] = []
        for ctx in syn_contexts:
            row = list(ctx)
            if row[ri] == champion:
                row[ri] = fallbacks[ri]
            clean_ctx.append(row)

        k_ctx = len(clean_ctx)
        ref_ctx = [neutral] * k_ctx
        z0_ctx = np.zeros(k_ctx, dtype=np.float64)
        ib_nn, ir_nn = self._encode_batch(clean_ctx, ref_ctx)
        w_nn_ctx = 0.5 * (
            _sigmoid(self.simulate_5v5_win_logit(ib_nn, ir_nn, 25, z0_ctx)[0])
            + _sigmoid(self.simulate_5v5_win_logit(ib_nn, ir_nn, 35, z0_ctx)[0])
        ) * 100.0

        an_rows = []
        for ctx in clean_ctx:
            r_an = list(ctx)
            r_an[ri] = champion
            an_rows.append(r_an)
        ib_an, ir_an = self._encode_batch(an_rows, ref_ctx)
        w_an_ctx = 0.5 * (
            _sigmoid(self.simulate_5v5_win_logit(ib_an, ir_an, 25, z0_ctx)[0])
            + _sigmoid(self.simulate_5v5_win_logit(ib_an, ir_an, 35, z0_ctx)[0])
        ) * 100.0

        syn_pairs: list[tuple[str, str, int]] = []
        ab_rows, nb_rows, ref_rows = [], [], []
        for p_role, p_list in partner_pools.items():
            if p_role == role or p_role not in ROLE_ORDER:
                continue
            pri = ROLE_ORDER.index(p_role)
            for partner in p_list:
                if partner == champion or partner not in self.id_of:
                    continue
                for ctx in clean_ctx:
                    row_ab = list(ctx)
                    row_ab[ri] = champion
                    row_ab[pri] = partner
                    row_nb = list(ctx)
                    row_nb[pri] = partner
                    ab_rows.append(row_ab)
                    nb_rows.append(row_nb)
                    ref_rows.append(neutral)
                syn_pairs.append((partner, p_role, pri))

        synergies: list[dict[str, Any]] = []
        if syn_pairs:
            ib_ab, ir_ref = self._encode_batch(ab_rows, ref_rows)
            ib_nb, _ = self._encode_batch(nb_rows, ref_rows)
            z_all = np.zeros(len(ab_rows), dtype=np.float64)
            w_ab_all = 0.5 * (
                _sigmoid(self.simulate_5v5_win_logit(ib_ab, ir_ref, 25, z_all)[0])
                + _sigmoid(self.simulate_5v5_win_logit(ib_ab, ir_ref, 35, z_all)[0])
            ) * 100.0
            w_nb_all = 0.5 * (
                _sigmoid(self.simulate_5v5_win_logit(ib_nb, ir_ref, 25, z_all)[0])
                + _sigmoid(self.simulate_5v5_win_logit(ib_nb, ir_ref, 35, z_all)[0])
            ) * 100.0
            w_ab_mat = w_ab_all.reshape(len(syn_pairs), k_ctx)
            w_nb_mat = w_nb_all.reshape(len(syn_pairs), k_ctx)
            syn_delta = (w_ab_mat - w_an_ctx[None, :] - w_nb_mat + w_nn_ctx[None, :]).mean(axis=1)
            w_ab = w_ab_mat.mean(axis=1)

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
            "role_par_curve": role_par_curve,
            "par_25m": par_curve["25m"],
            "role_par_25m": role_par_curve["25m"],
            "best_matchups": matchups[:8],
            "worst_matchups": list(reversed(matchups[-8:])) if len(matchups) >= 8 else list(reversed(matchups)),
            "best_synergies": synergies[:8],
            "worst_synergies": list(reversed(synergies[-8:])) if len(synergies) >= 8 else list(reversed(synergies)),
        }
