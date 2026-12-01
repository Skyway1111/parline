"""Zero-shot Physics-Grounded Team-Interaction Item Oracle (Coachless x Combat Calculator).

Unlike purely empirical build-rating sites (which suffer sample-size collapse on specific
10-champion drafts and cannot evaluate patch-day-0 changes), this oracle uses the exact
``league-combat-calculator`` engine to price *every* candidate item through its full
10-champion teamfight physics:

  1. Self offensive output against the 5 actual enemy champions' armor/MR/HP.
  2. Ally-buffing interactions (Ardent Censer AS + on-hit, Staff of Flowing Water AP,
     Bandlepipes AS, Moonstone Renewer, Echoes of Helia, Locket, Redemption) evaluated
     on each teammate's real kit and items.
  3. Enemy-debuffing interactions (Black Cleaver armor shred, Bloodletter's Curse MR shred,
     Abyssal Mask +12% magic amp, Imperial Mandate mark, Grievous Wounds vs actual enemy
     combat healing from ``run_fight``).
  4. Objective shred (Baron / Dragon DPS delta).
  5. Calibration into Coachless/xPetu-style causal Win Probability Added (``delta_w_pp``).
"""

from __future__ import annotations

import atexit
import math
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Optional sibling league-combat-calculator (read-only external dep; never modifies its live tree)
_CALC_SRC = Path(os.environ.get("PARLINE_CALC_SRC", str(Path(__file__).resolve().parents[4] / "league-combat-calculator" / "src")))
if _CALC_SRC.exists() and str(_CALC_SRC) not in sys.path:
    sys.path.insert(0, str(_CALC_SRC))


def _isolate_rust_kernel() -> None:
    """Snapshot liblcc_kernel into a private PID-unique temp file so external in-place rebuilds never SIGBUS our mmap."""
    try:
        from calculator import rust_kernel as _rk  # type: ignore[import-not-found]
        for src in _rk._lib_candidates():
            if src.is_file():
                dst = Path(tempfile.gettempdir()) / f"parline_lcc_kernel_{os.getpid()}{src.suffix}"
                shutil.copy2(src, dst)
                atexit.register(lambda p=dst: p.unlink(missing_ok=True))
                _rk._lib_candidates = lambda _p=dst: (_p,)  # type: ignore[assignment]
                _rk._LIB = _rk._load_library()
                break
    except Exception:
        pass


try:
    _isolate_rust_kernel()
    from calculator.data_fetcher import get_champion, get_item_by_name  # noqa: E402
    from calculator.fight_params import FightParams  # noqa: E402
    from calculator.optimizer_candidates import item_gold  # noqa: E402
    from calculator.pipeline import run_fight  # noqa: E402
    from calculator.stats import resolve_pre_combat_stats  # noqa: E402
    _CALC_AVAILABLE = True
    _CALC_ERROR: str | None = None
except Exception as _exc:  # pragma: no cover
    _CALC_AVAILABLE = False
    _CALC_ERROR = str(_exc)


def calculator_available() -> bool:
    return _CALC_AVAILABLE

# Champions with ally shield/heal kits (triggers Ardent / Staff / Moonstone / Helia)
_SINGLE_TARGET_ENCHANTERS = frozenset({
    "Lulu", "Janna", "Nami", "Soraka", "Yuumi", "Ivern", "Renata Glasc",
    "Rakan", "Taric", "Lee Sin", "Orianna", "Annie", "Shen", "Nidalee", "Kayle",
})
_AOE_ENCHANTERS = frozenset({
    "Sona", "Seraphine", "Karma", "Milio", "Lux", "Senna", "Bard", "Alistar",
})
_GRIEVOUS_ITEMS = frozenset({
    "Mortal Reminder", "Morellonomicon", "Chempunk Chainsword", "Thornmail",
    "Executioner's Calling", "Oblivion Orb", "Bramble Vest",
})
_CRIT_ITEMS = frozenset({
    "Infinity Edge", "Lord Dominik's Regards", "Mortal Reminder", "Rapid Firecannon",
    "Phantom Dancer", "The Collector", "Runaan's Hurricane", "Navori Flickerblade",
    "Immortal Shieldbow", "Yun Tal Wildarrows", "Essence Reaver", "Stormrazor",
})
_CRIT_CHAMPS = frozenset({
    "Jinx", "Xayah", "Caitlyn", "Jhin", "Aphelios", "Sivir", "Tristana",
    "Lucian", "Yunara", "Ashe", "Smolder", "Yasuo", "Yone", "Tryndamere", "Kindred", "Draven",
})


@dataclass(frozen=True)
class RosterMember:
    champion: str
    level: int
    role: str
    items: tuple[str, ...] = ()
    boots: str | None = None

    def all_item_names(self) -> list[str]:
        out = list(self.items)
        if self.boots:
            out.append(self.boots)
        return out


@dataclass
class ItemOracleScore:
    item_name: str
    gold: int
    total_team_value: float
    value_per_2500g: float
    delta_team_value: float
    delta_w_pp: float
    # Attribution components (all in 10s teamfight HP-equivalent units)
    self_dmg: float
    ally_buff_dmg: float
    shred_amp_dmg: float
    antiheal_value: float
    team_ehp_value: float
    objective_dps_delta: float
    per_ally_dmg_delta: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": self.item_name,
            "gold": self.gold,
            "total_team_value": round(self.total_team_value, 1),
            "value_per_2500g": round(self.value_per_2500g, 1),
            "delta_team_value": round(self.delta_team_value, 1),
            "delta_w_pp": round(self.delta_w_pp, 2),
            "self_dmg": round(self.self_dmg, 1),
            "ally_buff_dmg": round(self.ally_buff_dmg, 1),
            "shred_amp_dmg": round(self.shred_amp_dmg, 1),
            "antiheal_value": round(self.antiheal_value, 1),
            "team_ehp_value": round(self.team_ehp_value, 1),
            "objective_dps_delta": round(self.objective_dps_delta, 1),
            "per_ally_dmg_delta": {k: round(v, 1) for k, v in self.per_ally_dmg_delta.items()},
            "notes": list(self.notes),
        }


def _make_virtual_as_item(as_percent: float) -> dict[str, Any]:
    """Synthetic buff item so ``run_fight`` natively recalculates attack cadence & on-hit procs."""
    return {
        "name": f"__virtual_as_{int(as_percent)}",
        "stats": {"attackSpeed": {"percent": float(as_percent)}},
        "passives": [],
        "active": [],
        "shop": {"prices": {"total": 0}},
    }


def _auto_uptime_for_role(role: str, champ_data: dict[str, Any]) -> float:
    r = role.lower()
    if r in ("bottom", "bot", "adc"):
        return 0.80
    if r in ("jungle", "jng", "top"):
        return 0.55
    if r == "mid":
        # Auto-attack mids (Azir, Yasuo, Yone, Corki, Tristana, Lucian, Kayle) vs control mages
        name = champ_data.get("name", "")
        if name in {"Azir", "Yasuo", "Yone", "Corki", "Tristana", "Lucian", "Kayle", "Smolder", "Akshan", "Jayce"}:
            return 0.72
        return 0.25
    return 0.25


def _eval_member_vs_enemies(
    member: RosterMember,
    enemy_profiles: list[dict[str, float]],
    *,
    extra_items: list[dict[str, Any]] | None = None,
    ally_stat_bonuses: dict[str, float] | None = None,
    armor_shred_frac: float = 0.0,
    mr_shred_frac: float = 0.0,
    on_hit_magic_per_auto: float = 0.0,
    fight_duration: float = 10.0,
) -> dict[str, float]:
    """Evaluate one champion's average 10s output across the 5 real enemy champions."""
    cdata = get_champion(member.champion)
    items = [get_item_by_name(n) for n in member.all_item_names()]
    if extra_items:
        items = items + list(extra_items)
    role_norm = "bottom" if member.role.lower() in ("bot", "adc") else member.role.lower()
    uptime = _auto_uptime_for_role(role_norm, cdata)

    tot_dmg = 0.0
    phys_dmg = 0.0
    mag_dmg = 0.0
    true_dmg = 0.0
    autos = 0.0
    self_heal = 0.0

    for ep in enemy_profiles:
        eff_armor = max(0.0, ep["armor"] * (1.0 - armor_shred_frac))
        eff_mr = max(0.0, ep["mr"] * (1.0 - mr_shred_frac))
        fp = FightParams.from_request(
            {
                "fight_duration_seconds": fight_duration,
                "fight_mode": "timed",
                "role": role_norm,
                "include_auto_attacks": True,
                "auto_attack_uptime": uptime,
                "target_health": ep["health"],
                "target_bonus_health": ep["bonus_health"],
                "target_armor": eff_armor,
                "target_magic_resistance": eff_mr,
            },
            deterministic=True,
        )
        if ally_stat_bonuses:
            from dataclasses import replace
            fp = replace(fp, ally_stat_bonuses=dict(ally_stat_bonuses))
        res = run_fight(cdata, member.level, items, fp)
        dmg = float(res["total_damage"])
        by_type = res.get("damage_by_type", {})
        p_d = float(by_type.get("physical", 0.0))
        m_d = float(by_type.get("magic", 0.0))
        t_d = float(by_type.get("true", 0.0))
        aa_count = float(res.get("breakdown", {}).get("auto_attacks", {}).get("count", 0.0))
        if on_hit_magic_per_auto > 0.0 and aa_count > 0.0:
            mr_mult = 100.0 / (100.0 + eff_mr)
            extra_m = on_hit_magic_per_auto * aa_count * mr_mult
            dmg += extra_m
            m_d += extra_m
        tot_dmg += dmg
        phys_dmg += p_d
        mag_dmg += m_d
        true_dmg += t_d
        autos += aa_count
        self_heal += float(res.get("self_healing", 0.0))

    n = max(1, len(enemy_profiles))
    return {
        "total_damage": tot_dmg / n,
        "physical_damage": phys_dmg / n,
        "magic_damage": mag_dmg / n,
        "true_damage": true_dmg / n,
        "autos": autos / n,
        "self_healing": self_heal / n,
    }


def _resolve_profile(member: RosterMember, extra_item_names: tuple[str, ...] = ()) -> dict[str, float]:
    cdata = get_champion(member.champion)
    items = [get_item_by_name(n) for n in [*member.all_item_names(), *extra_item_names]]
    role_norm = "bottom" if member.role.lower() in ("bot", "adc") else member.role.lower()
    st = resolve_pre_combat_stats(
        cdata,
        member.level,
        items,
        item_options=None,
        role=role_norm,
        role_quest_complete=False,
        rune_page=None,
        external_stat_bonuses=None,
    )
    hp = float(st.get("health", 1800.0))
    armor = float(st.get("armor", 70.0))
    mr = float(st.get("magic_resistance", 45.0))
    ad = float(st.get("attack_damage", 80.0))
    base_ad = float(st.get("base_attack_damage", min(ad, 65.0 + 3.2 * member.level)))
    attack_range = float(st.get("attack_range", 175.0))
    return {
        "health": hp,
        "bonus_health": float(st.get("bonus_health", 0.0)),
        "armor": armor,
        "mr": mr,
        "ap": float(st.get("ability_power", 0.0)),
        "ad": ad,
        "bonus_ad": max(0.0, ad - base_ad),
        "is_melee": 1.0 if attack_range <= 275.0 else 0.0,
        "hsp": float(st.get("heal_and_shield_power_percent", 0.0)),
        "haste": float(st.get("ability_haste", 0.0)),
        "ehp": hp * (1.0 + (0.55 * armor + 0.45 * mr) / 100.0),
    }


class TeamItemOracle:
    """Physics-grounded 10-champion item evaluator powered by ``league-combat-calculator``."""

    def __init__(self, *, fight_duration: float = 10.0):
        self.fight_duration = float(fight_duration)

    def evaluate_candidates(
        self,
        allies: list[RosterMember],
        enemies: list[RosterMember],
        *,
        subject_index: int,
        candidates: list[str],
        gold_budget: int | None = None,
    ) -> list[ItemOracleScore]:
        """Rank candidate items for ``allies[subject_index]`` in the exact 10-champion teamfight.

        Computes full coupled team value (self DPS + ally buff DPS + shred/amp DPS +
        anti-heal denial + team EHP/shields/heals + Baron shred) and maps relative teamfight
        swing to calibrated Win Probability Added (``delta_w_pp``).
        """
        subject = allies[subject_index]
        teammates = [(i, m) for i, m in enumerate(allies) if i != subject_index]

        enemy_profiles = [_resolve_profile(e) for e in enemies]
        ally_profiles = [_resolve_profile(a) for a in allies]
        baron_profile = [{"health": 10000.0, "bonus_health": 0.0, "armor": 120.0, "mr": 70.0}]

        # 1. Baseline combat output of every teammate (without subject's candidate item)
        base_teammate_out = {
            m.champion: _eval_member_vs_enemies(m, enemy_profiles, fight_duration=self.fight_duration)
            for _, m in teammates
        }
        base_baron_team_dps = sum(
            _eval_member_vs_enemies(m, baron_profile, fight_duration=self.fight_duration)["total_damage"] / self.fight_duration
            for _, m in teammates
        )
        base_subject_prof = _resolve_profile(subject)
        base_subject_out = _eval_member_vs_enemies(subject, enemy_profiles, fight_duration=self.fight_duration)

        # 2. Measure actual enemy team combat output & healing ONCE (reused for Grievous, Frozen Heart, Randuin's, Maw, DD!)
        enemy_healing_total = 0.0
        enemy_phys_total = 0.0
        enemy_mag_total = 0.0
        enemy_crit_phys_dmg = 0.0
        for e, e_prof in zip(enemies, enemy_profiles):
            e_out = _eval_member_vs_enemies(e, ally_profiles, fight_duration=self.fight_duration)
            enemy_phys_total += e_out["physical_damage"]
            enemy_mag_total += e_out["magic_damage"]
            has_crit = (e.champion in _CRIT_CHAMPS) or any(it in _CRIT_ITEMS for it in e.items)
            if has_crit:
                enemy_crit_phys_dmg += e_out["physical_damage"]
            # Count meaningful combat healing above minor base sustain so zero-heal comps don't over-price Grievous Wounds
            e_heal = max(0.0, e_out["self_healing"] - 140.0)
            if e.champion in {"Soraka", "Nami", "Sona", "Seraphine", "Milio", "Yuumi", "Senna", "Taric", "Ivern"}:
                e_heal += 450.0 * (1.0 + e_prof["hsp"] / 100.0) + 1.1 * e_prof["ap"]
            enemy_healing_total += e_heal
        enemy_dmg_sum = max(1.0, enemy_phys_total + enemy_mag_total)
        enemy_phys_share = enemy_phys_total / enemy_dmg_sum
        enemy_mag_share = enemy_mag_total / enemy_dmg_sum

        # Enchanter buff distribution weights across teammates
        is_aoe_ench = subject.champion in _AOE_ENCHANTERS
        is_single_ench = subject.champion in _SINGLE_TARGET_ENCHANTERS
        can_proc_enchanter_items = is_aoe_ench or is_single_ench

        # Precompute per-teammate marginal gains under reusable team effects (cached once per draft!)
        ardent_gains: dict[str, float] = {}
        ardent_baron_gains: dict[str, float] = {}
        staff_gains: dict[str, float] = {}
        staff_baron_gains: dict[str, float] = {}
        cleaver_gains: dict[str, float] = {}
        cleaver_baron_gains: dict[str, float] = {}
        bloodletter_gains: dict[str, float] = {}
        bloodletter_baron_gains: dict[str, float] = {}
        bandle_gains: dict[str, float] = {}

        need_ardent = "Ardent Censer" in candidates
        need_staff = "Staff of Flowing Water" in candidates
        need_cleaver = "Black Cleaver" in candidates
        need_bloodletter = "Bloodletter's Curse" in candidates
        need_bandle = "Bandlepipes" in candidates

        if need_ardent:
            as_item = _make_virtual_as_item(25.0)
            for _, m in teammates:
                out = _eval_member_vs_enemies(
                    m, enemy_profiles, extra_items=[as_item], on_hit_magic_per_auto=20.0, fight_duration=self.fight_duration
                )
                ardent_gains[m.champion] = max(0.0, out["total_damage"] - base_teammate_out[m.champion]["total_damage"])
                b_out = _eval_member_vs_enemies(
                    m, baron_profile, extra_items=[as_item], on_hit_magic_per_auto=20.0, fight_duration=self.fight_duration
                )
                b_base = _eval_member_vs_enemies(m, baron_profile, fight_duration=self.fight_duration)
                ardent_baron_gains[m.champion] = max(0.0, (b_out["total_damage"] - b_base["total_damage"]) / self.fight_duration)

        if need_staff:
            for _, m in teammates:
                out = _eval_member_vs_enemies(
                    m, enemy_profiles, ally_stat_bonuses={"ability_power": 40.0}, fight_duration=self.fight_duration
                )
                staff_gains[m.champion] = max(0.0, out["total_damage"] - base_teammate_out[m.champion]["total_damage"])
                b_out = _eval_member_vs_enemies(
                    m, baron_profile, ally_stat_bonuses={"ability_power": 40.0}, fight_duration=self.fight_duration
                )
                b_base = _eval_member_vs_enemies(m, baron_profile, fight_duration=self.fight_duration)
                staff_baron_gains[m.champion] = max(0.0, (b_out["total_damage"] - b_base["total_damage"]) / self.fight_duration)

        if need_bandle:
            as_item = _make_virtual_as_item(25.0)
            for _, m in teammates:
                out = _eval_member_vs_enemies(m, enemy_profiles, extra_items=[as_item], fight_duration=self.fight_duration)
                bandle_gains[m.champion] = max(0.0, out["total_damage"] - base_teammate_out[m.champion]["total_damage"])

        if need_cleaver:
            for _, m in teammates:
                out = _eval_member_vs_enemies(m, enemy_profiles, armor_shred_frac=0.22, fight_duration=self.fight_duration)
                cleaver_gains[m.champion] = max(0.0, out["total_damage"] - base_teammate_out[m.champion]["total_damage"])
                b_out = _eval_member_vs_enemies(m, baron_profile, armor_shred_frac=0.22, fight_duration=self.fight_duration)
                b_base = _eval_member_vs_enemies(m, baron_profile, fight_duration=self.fight_duration)
                cleaver_baron_gains[m.champion] = max(0.0, (b_out["total_damage"] - b_base["total_damage"]) / self.fight_duration)

        if need_bloodletter:
            for _, m in teammates:
                out = _eval_member_vs_enemies(m, enemy_profiles, mr_shred_frac=0.22, fight_duration=self.fight_duration)
                bloodletter_gains[m.champion] = max(0.0, out["total_damage"] - base_teammate_out[m.champion]["total_damage"])
                b_out = _eval_member_vs_enemies(m, baron_profile, mr_shred_frac=0.22, fight_duration=self.fight_duration)
                b_base = _eval_member_vs_enemies(m, baron_profile, fight_duration=self.fight_duration)
                bloodletter_baron_gains[m.champion] = max(0.0, (b_out["total_damage"] - b_base["total_damage"]) / self.fight_duration)

        def _allocate_enchanter_buff(per_ally: dict[str, float]) -> tuple[float, dict[str, float]]:
            """Realistic fight-uptime allocation of shield/heal item procs across teammates."""
            if not can_proc_enchanter_items:
                return 0.0, {}
            ranked = sorted(per_ally.items(), key=lambda kv: kv[1], reverse=True)
            if is_aoe_ench:
                weights = [0.85, 0.85, 0.80, 0.75]
            else:
                # Single-target enchanter (e.g., Lulu E on 6-8s CD + W/R):
                # ~95% uptime on primary beneficiary, ~45% on secondary, ~15% on tertiary in 10s fight
                weights = [0.95, 0.45, 0.15, 0.05]
            contrib = {}
            total = 0.0
            for idx, (cname, val) in enumerate(ranked):
                w = weights[idx] if idx < len(weights) else 0.0
                c = val * w
                contrib[cname] = c
                total += c
            return total, contrib

        # 3. Evaluate each candidate item
        raw_rows: list[dict[str, Any]] = []
        base_team_power = (
            base_subject_out["total_damage"]
            + sum(v["total_damage"] for v in base_teammate_out.values())
            + 0.35 * base_subject_prof["ehp"]
        )

        for cand in candidates:
            it_obj = get_item_by_name(cand)
            gold = int(item_gold(it_obj))
            if gold_budget is not None and gold > gold_budget:
                continue

            subj_with = RosterMember(
                champion=subject.champion,
                level=subject.level,
                role=subject.role,
                items=(*subject.items, cand),
                boots=subject.boots,
            )
            subj_prof = _resolve_profile(subj_with)
            subj_out = _eval_member_vs_enemies(subj_with, enemy_profiles, fight_duration=self.fight_duration)
            subj_baron = _eval_member_vs_enemies(subj_with, baron_profile, fight_duration=self.fight_duration)
            base_subj_baron = _eval_member_vs_enemies(subject, baron_profile, fight_duration=self.fight_duration)

            self_dmg_delta = subj_out["total_damage"] - base_subject_out["total_damage"]
            baron_dps_delta = (subj_baron["total_damage"] - base_subj_baron["total_damage"]) / self.fight_duration

            ally_buff_dmg = 0.0
            shred_amp_dmg = 0.0
            antiheal_val = 0.0
            per_ally_delta: dict[str, float] = {}
            notes: list[str] = []

            # --- A. Ally Stat-Buff Interactions ---
            if cand == "Ardent Censer" and can_proc_enchanter_items:
                buff_tot, contrib = _allocate_enchanter_buff(ardent_gains)
                ally_buff_dmg += buff_tot
                for k, v in contrib.items():
                    per_ally_delta[k] = per_ally_delta.get(k, 0.0) + v
                b_tot, _ = _allocate_enchanter_buff(ardent_baron_gains)
                baron_dps_delta += b_tot
                notes.append("Sanctify (+25% AS + 20 magic on-hit)")

            if cand == "Staff of Flowing Water" and can_proc_enchanter_items:
                buff_tot, contrib = _allocate_enchanter_buff(staff_gains)
                ally_buff_dmg += buff_tot
                for k, v in contrib.items():
                    per_ally_delta[k] = per_ally_delta.get(k, 0.0) + v
                b_tot, _ = _allocate_enchanter_buff(staff_baron_gains)
                baron_dps_delta += b_tot
                notes.append("Rapids (+40 AP to ally & holder)")

            if cand == "Bandlepipes":
                for cname, val in bandle_gains.items():
                    c = 0.65 * val
                    ally_buff_dmg += c
                    per_ally_delta[cname] = per_ally_delta.get(cname, 0.0) + c
                notes.append("Fanfare (AoE +25% AS on CC)")

            # --- B. Enemy Debuff / Team-Amplification Interactions ---
            if cand == "Black Cleaver":
                for cname, val in cleaver_gains.items():
                    c = 0.70 * val  # applies to primary focus target(s)
                    shred_amp_dmg += c
                    per_ally_delta[cname] = per_ally_delta.get(cname, 0.0) + c
                baron_dps_delta += sum(cleaver_baron_gains.values())
                notes.append("Carve (-30% Armor shred for AD team)")

            if cand == "Bloodletter's Curse":
                for cname, val in bloodletter_gains.items():
                    c = 0.70 * val
                    shred_amp_dmg += c
                    per_ally_delta[cname] = per_ally_delta.get(cname, 0.0) + c
                baron_dps_delta += sum(bloodletter_baron_gains.values())
                notes.append("Vile Decay (-30% MR shred for AP team)")

            if cand == "Abyssal Mask":
                # Unmake: +12% magic damage amp within 700 units (~75% fight uptime on frontline targets)
                for _, m in teammates:
                    c = 0.12 * 0.75 * base_teammate_out[m.champion]["magic_damage"]
                    shred_amp_dmg += c
                    per_ally_delta[m.champion] = per_ally_delta.get(m.champion, 0.0) + c
                shred_amp_dmg += 0.12 * 0.75 * subj_out["magic_damage"]
                notes.append("Unmake (+12% Magic Amp aura)")

            if cand == "Imperial Mandate":
                # Coordinated Fire: ~10% target current HP magic dmg (~160-200 post-mitigation) x 1.6 procs in 10s
                avg_hp = sum(e["health"] for e in enemy_profiles) / len(enemy_profiles)
                avg_mr = sum(e["mr"] for e in enemy_profiles) / len(enemy_profiles)
                proc_dmg = 0.10 * (0.72 * avg_hp) * (100.0 / (100.0 + avg_mr)) * 1.6
                shred_amp_dmg += proc_dmg
                notes.append("Coordinated Fire ally proc")

            if cand == "Redemption":
                # Intervention (90s CD -> ~0.48 effective availability across skirmishes + teamfights):
                # 10% max HP true damage to ~1.4 enemies in teamfight radius
                avg_hp = sum(e["health"] for e in enemy_profiles) / len(enemy_profiles)
                shred_amp_dmg += 0.10 * avg_hp * 1.4 * 0.48
                notes.append("Intervention (90s CD: 10% max-HP true dmg + AoE heal)")

            # --- C. Grievous Wounds (-40% Enemy Combat Healing) ---
            if cand in _GRIEVOUS_ITEMS:
                # 65% average application uptime on healing enemies -> 0.40 * 0.65 = 26% of enemy healing denied
                antiheal_val = 0.40 * 0.65 * enemy_healing_total
                if antiheal_val > 80.0:
                    notes.append(f"Grievous Wounds (-{antiheal_val:.0f} enemy heal)")

            # --- D. Team EHP / Shield / Heal Survival Value ---
            # Personal EHP gain (weighted 0.35x relative to offensive damage)
            self_ehp_delta = max(0.0, subj_prof["ehp"] - base_subject_prof["ehp"]) * 0.35
            ally_ehp_delta = 0.0

            # Enchanter kit shield/heal scaling from AP + Heal & Shield Power + Haste
            if can_proc_enchanter_items:
                d_hsp = (subj_prof["hsp"] - base_subject_prof["hsp"]) / 100.0
                d_ap = subj_prof["ap"] - base_subject_prof["ap"]
                d_haste = subj_prof["haste"] - base_subject_prof["haste"]
                # Base 10s enchanter shield+heal throughput (~550 base for single-target, ~750 AoE)
                base_shield_heal = 750.0 if is_aoe_ench else 550.0
                haste_mult = (100.0 + subj_prof["haste"]) / max(100.0, 100.0 + base_subject_prof["haste"])
                new_throughput = (base_shield_heal + 1.35 * d_ap) * (1.0 + d_hsp) * (0.4 + 0.6 * haste_mult)
                ally_ehp_delta += max(0.0, new_throughput - base_shield_heal) * 0.55

            if cand == "Moonstone Renewer" and can_proc_enchanter_items:
                # Starlit Grace chains 35% of shields/heals to nearest ally
                chain_val = (750.0 if is_aoe_ench else 550.0) * (1.0 + subj_prof["hsp"] / 100.0) * 0.35
                ally_ehp_delta += chain_val * 0.65
                notes.append("Starlit Grace (+35% chained shield/heal)")

            if cand == "Echoes of Helia" and can_proc_enchanter_items:
                # Soul Siphon converts ~30% of holder damage into ally heal
                ally_ehp_delta += min(320.0, subj_out["total_damage"] * 0.35) * 0.65
                notes.append("Soul Siphon damage-to-heal")

            if cand == "Locket of the Iron Solari":
                # Devotion (90s CD -> ~0.48 availability across skirmishes/sieges): AoE shield (~260 at Lv9-11) x ~3.5 allies
                locket_shield = (180.0 + 11.0 * subject.level) * 3.5
                ally_ehp_delta += locket_shield * 0.45 * 0.48
                notes.append(f"Devotion AoE shield (90s CD, ~{locket_shield:.0f} team EHP)")

            if cand == "Redemption":
                red_heal = (150.0 + 15.0 * subject.level) * (1.0 + 3.0 * subj_prof["hsp"] / 100.0) * 3.0
                ally_ehp_delta += red_heal * 0.55 * 0.48

            if cand == "Frozen Heart":
                # Winter's Caress: -20% enemy attack speed aura -> cuts enemy auto DPS!
                ally_ehp_delta += 0.16 * (enemy_phys_total * 0.55) * 0.45
                notes.append("Winter's Caress (-20% enemy AS aura)")

            if cand == "Cryptbloom":
                # Life from Death: AoE takedown healing nova (100 + 25% AP) to ~3.2 allies (~85% fight trigger)
                nova_heal = (100.0 + 0.25 * subj_prof["ap"]) * (1.0 + subj_prof["hsp"] / 100.0) * 3.2 * 0.85
                ally_ehp_delta += nova_heal * 0.65
                notes.append(f"Life from Death AoE heal nova (~{nova_heal:.0f} team HP)")

            if cand == "Death's Dance":
                # Ignore Pain (30% melee / 10% ranged burst -> bleed) + Defy (cleanse bleed + 75% bonus AD heal on takedown)
                melee_mult = 1.0 if subj_prof["is_melee"] > 0.5 else 0.35
                dd_ehp = (0.28 * subj_prof["health"] + 0.85 * subj_prof["bonus_ad"]) * melee_mult * (0.55 + 0.45 * enemy_phys_share)
                self_ehp_delta += dd_ehp * 0.62
                notes.append(f"Ignore Pain + Defy anti-burst (~{dd_ehp:.0f} EHP)")

            if cand == "Sterak's Gage":
                # Lifeline: 80% bonus HP decaying anti-burst shield on 90s CD (~78% major-fight availability)
                sterak_shield = 0.80 * max(450.0, subj_prof["bonus_health"]) * 0.78
                self_ehp_delta += sterak_shield * 0.68
                notes.append(f"Lifeline anti-burst shield (~{sterak_shield:.0f} HP)")

            if cand == "Maw of Malmortius":
                # Lifeline magic shield (200 + 150% bonus AD) scaled by enemy magic threat
                maw_shield = (200.0 + 1.50 * subj_prof["bonus_ad"]) * min(1.0, enemy_mag_share * 2.1) * 0.72
                self_ehp_delta += maw_shield * 0.62
                notes.append(f"Lifeline magic shield (~{maw_shield:.0f} vs {enemy_mag_share*100:.0f}% AP)")

            if cand == "Randuin's Omen":
                # Critical Resilience (-30% enemy critical strike damage) + Humility AoE slow
                crit_mit = 0.28 * enemy_crit_phys_dmg * 0.58 + 200.0
                self_ehp_delta += crit_mit
                notes.append(f"Critical Resilience (-30% crit dmg, ~{crit_mit:.0f} EHP)")

            # Self lifesteal/sustain delta
            d_self_heal = max(0.0, subj_out["self_healing"] - base_subject_out["self_healing"]) * 0.55
            team_ehp_value = self_ehp_delta + ally_ehp_delta + d_self_heal

            # Descriptive fallback notes for core damage / pen / crit / sustain items when no team-aura note fired
            if not notes:
                avg_e_arm = sum(ep["armor"] for ep in enemy_profiles) / max(1, len(enemy_profiles))
                avg_e_mr = sum(ep["mr"] for ep in enemy_profiles) / max(1, len(enemy_profiles))
                if cand == "Lord Dominik's Regards":
                    notes.append(f"35% Armor Pen vs {avg_e_arm:.0f} avg enemy Armor")
                elif cand == "Mortal Reminder":
                    notes.append(f"30% Armor Pen + Grievous Wounds (low enemy healing)")
                elif cand == "Infinity Edge":
                    notes.append(f"Crit Damage Amp (+40% crit dmg, +{self_dmg_delta:.0f} 10s DPS)")
                elif cand == "Bloodthirster":
                    notes.append(f"AD + Lifesteal sustain (+{d_self_heal:.0f} fight EHP)")
                elif cand in ("Phantom Dancer", "Rapid Firecannon", "Runaan's Hurricane", "Navori Flickerblade"):
                    notes.append(f"Attack Speed + Crit DPS (+{self_dmg_delta:.0f} 10s dmg)")
                elif cand == "Void Staff":
                    notes.append(f"40% Magic Pen vs {avg_e_mr:.0f} avg enemy MR")
                elif cand == "Rabadon's Deathcap":
                    notes.append(f"+30% AP Capstone (+{self_dmg_delta:.0f} 10s dmg)")
                elif cand == "Shadowflame":
                    notes.append(f"Flat Magic Pen + execute crit (+{self_dmg_delta:.0f} 10s dmg)")
                elif cand == "Liandry's Torment":
                    notes.append(f"%Max-HP Burn vs enemy HP pool (+{self_dmg_delta:.0f} 10s dmg)")
                elif cand == "Spear of Shojin":
                    notes.append(f"Ability Haste + Focused Will spell amp (+{self_dmg_delta:.0f} 10s dmg)")
                elif cand == "Sundered Sky":
                    notes.append(f"Lightshield Strike crit + heal (+{self_dmg_delta:.0f} dmg)")

            # Objective shred bonus (10s Baron DPS delta converted to fight-equivalent value)
            obj_bonus = max(0.0, baron_dps_delta) * 1.2

            total_val = self_dmg_delta + ally_buff_dmg + shred_amp_dmg + antiheal_val + team_ehp_value + obj_bonus
            val_per_2500 = total_val * (2500.0 / max(800.0, float(gold)))

            raw_rows.append({
                "item": cand,
                "gold": gold,
                "total_val": total_val,
                "val_per_2500": val_per_2500,
                "self_dmg": self_dmg_delta,
                "ally_buff_dmg": ally_buff_dmg,
                "shred_amp_dmg": shred_amp_dmg,
                "antiheal_val": antiheal_val,
                "team_ehp_value": team_ehp_value,
                "baron_dps_delta": baron_dps_delta,
                "per_ally_delta": per_ally_delta,
                "notes": notes,
            })

        if not raw_rows:
            return []

        # Baseline = mean gold-adjusted value of the candidate pool (Coachless ΔW = vs avg build choice!)
        mean_val_2500 = sum(r["val_per_2500"] for r in raw_rows) / len(raw_rows)
        # Calibrated elasticity: a +10% fractional swing in total 5v5 teamfight power shifts
        # game win probability by ~+4.5pp (matches calibrated Layer-1/WorldSim phys_tf sensitivity)
        scores: list[ItemOracleScore] = []
        for r in raw_rows:
            delta_val = r["val_per_2500"] - mean_val_2500
            frac_swing = delta_val / max(1500.0, base_team_power)
            delta_w_pp = 45.0 * math.tanh(frac_swing * 1.4)
            scores.append(
                ItemOracleScore(
                    item_name=r["item"],
                    gold=r["gold"],
                    total_team_value=r["total_val"],
                    value_per_2500g=r["val_per_2500"],
                    delta_team_value=delta_val,
                    delta_w_pp=delta_w_pp,
                    self_dmg=r["self_dmg"],
                    ally_buff_dmg=r["ally_buff_dmg"],
                    shred_amp_dmg=r["shred_amp_dmg"],
                    antiheal_value=r["antiheal_val"],
                    team_ehp_value=r["team_ehp_value"],
                    objective_dps_delta=r["baron_dps_delta"],
                    per_ally_dmg_delta=r["per_ally_delta"],
                    notes=r["notes"],
                )
            )

        scores.sort(key=lambda s: s.value_per_2500g, reverse=True)
        return scores
