"""First-Principles Champion Mechanics & Multi-Stage Combat Extractor (Zero Empirical Data).

Extracts exact, empirical-free champion attributes and combat curves for all 173 champions
directly from ``league-combat-calculator``:
  1. Exact Riot base stats, level growth, attack windup, roles & attributeRatings (champions.json)
  2. Exact Riot game binary spell tags & mechanics (data/bin/characters/*.bin.json):
     - Trait_Ranged_Piercing (goes through minions/frontline)
     - Trait_Ranged_StopsFirstHit (bodyblockable by minions/tanks)
     - Trait_Ranged_Zone / Trait_Target_Area / Trait_CreateTerrain / Trait_Trap (space control)
     - Trait_PlayerSelectedDashDirection / PositiveEffect_Teleport (mobility/blinks)
     - Trait_ImmobilizingCCSpell / PositiveEffect_MoveBlock / Trait_KnockBack (CC/peel)
     - Trait_Untargetable / Trait_Immune / Trait_Parry / Trait_CCImmune / Trait_Invisibility
     - Trait_AttackReset / Trait_AttackBuff_Duration / Trait_Pet / Trait_AoE / Trait_Shield / Trait_ActiveHeal
  3. Exact multi-stage Rust combat kernel simulations (run_fight, deterministic=True) across:
     - Lv3 (0 items): 3.0s short trade & 8.0s all-in
     - Lv6 (0 items): 3.5s burst all-in & 10.0s skirmish
     - Lv9 (1 item), Lv13 (2 items), Lv16 (3 items), Lv18 (4 items): 10s vs squishy & vs tank
     using purely kit-derived archetype builds & exact Season 2026 item gold costs from items.json!
  4. Derived first-principles elasticities: gold elasticity, late capstone slope, tank-shred ratio,
     burst-vs-sustained ratio, Lv6 ult spike ratio, waveclear DPS, jungle clear physics, and
     true attack/spell/effective combat range.

Produces ``data/calc_physics_v2.json`` — ZERO pro games, ZERO win rates, ZERO empirical lookups!

Run:
    uv run python scripts/extract_calc_physics.py
"""

from __future__ import annotations

import atexit
import json
import math
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CALC_ROOT = Path(os.environ.get("PARLINE_CALC_ROOT", str(ROOT.parent / "league-combat-calculator")))
CALC_SRC = CALC_ROOT / "src"
if str(CALC_SRC) not in sys.path:
    sys.path.insert(0, str(CALC_SRC))

OUT_PATH = ROOT / "data" / "calc_physics_v2.json"
ABILITY_PATH = ROOT / "data" / "ability_features.json"
ROLE_ECON_PATH = ROOT / "data" / "role_economy_physics.json"


def _isolate_rust_kernel() -> None:
    from calculator import rust_kernel as _rk  # type: ignore[import-not-found]
    for src in _rk._lib_candidates():
        if src.is_file():
            dst = Path(tempfile.gettempdir()) / f"parline_extract_lcc_{os.getpid()}{src.suffix}"
            shutil.copy2(src, dst)
            atexit.register(lambda p=dst: p.unlink(missing_ok=True))
            _rk._lib_candidates = lambda _p=dst: (_p,)  # type: ignore[assignment]
            _rk._LIB = _rk._load_library()
            break


_isolate_rust_kernel()
from calculator.data_fetcher import fetch_champion_data, get_champion, get_item_by_name  # noqa: E402
from calculator.fight_params import FightParams  # noqa: E402
from calculator.optimizer_candidates import item_gold  # noqa: E402
from calculator.pipeline import run_fight  # noqa: E402
from calculator.stats import resolve_pre_combat_stats  # noqa: E402


# Literal Riot kit rules (game rules, zero empirical data)
_RANGED_FORM_ATK: dict[str, float] = {
    "Jayce": 500.0,
    "Gnar": 450.0,
    "Nidalee": 525.0,
    "Elise": 550.0,
    "Kayle": 525.0,
}
_RANGE_STEROID_BONUS: dict[str, float] = {
    "Jinx": 150.0,
    "Kog'Maw": 170.0,
    "Tristana": 110.0,
    "Twitch": 140.0,
    "Senna": 80.0,
    "Kindred": 65.0,
    "Aphelios": 50.0,
    "Azir": 160.0,  # Sand soldier attack reach
}
_INFINITE_STACKERS = frozenset({
    "Smolder", "Aurelion Sol", "Veigar", "Senna", "Nasus", "Kindred",
    "Sion", "Cho'Gath", "Bel'Veth", "Kayle", "Kassadin", "Syndra", "Swain", "Thresh",
})
_GOLD_PASSIVE_15M: dict[str, float] = {
    "Twisted Fate": 420.0,
    "Gangplank": 280.0,
    "Draven": 180.0,
    "Pyke": 150.0,
}
_GLOBAL_REACH: dict[str, float] = {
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
    "Aurora": 0.25,
    "Kai'Sa": 0.30,
    "Jinx": 0.25,
    "Ezreal": 0.25,
}

# Purely kit-archetype 4-item progressions using exact Season 2026 calculator items
_ARCHETYPE_BUILDS: dict[str, tuple[str, ...]] = {
    "enchanter": ("Moonstone Renewer", "Redemption", "Ardent Censer", "Dawncore"),
    "tank_sup": ("Locket of the Iron Solari", "Knight's Vow", "Zeke's Convergence", "Thornmail"),
    "tank": ("Sunfire Aegis", "Thornmail", "Jak'Sho, The Protean", "Randuin's Omen"),
    "ap_bruiser": ("Liandry's Torment", "Riftmaker", "Zhonya's Hourglass", "Void Staff"),
    "ap_skirmisher": ("Nashor's Tooth", "Riftmaker", "Rabadon's Deathcap", "Zhonya's Hourglass"),
    "ap_dps": ("Nashor's Tooth", "Shadowflame", "Rabadon's Deathcap", "Void Staff"),
    "ap_mage": ("Blackfire Torch", "Shadowflame", "Rabadon's Deathcap", "Void Staff"),
    "ap_assassin": ("Lich Bane", "Shadowflame", "Zhonya's Hourglass", "Rabadon's Deathcap"),
    "ad_marksman_crit": ("Kraken Slayer", "Phantom Dancer", "Infinity Edge", "Lord Dominik's Regards"),
    "ad_marksman_caster": ("Trinity Force", "Muramana", "Serylda's Grudge", "Edge of Night"),
    "ad_bruiser": ("Trinity Force", "Sundered Sky", "Sterak's Gage", "Death's Dance"),
    "ad_assassin": ("Eclipse", "Youmuu's Ghostblade", "Serylda's Grudge", "Edge of Night"),
}


def _classify_kit_archetype(cd: dict[str, Any], ab: dict[str, Any]) -> str:
    """Purely first-principles archetype classification from Riot roles, stats, and kit ratios."""
    roles = set(cd.get("roles") or [])
    cname = str(cd.get("name") or "")
    adaptive = str(cd.get("adaptiveType") or "PHYSICAL_DAMAGE")
    atk_type = str(cd.get("attackType") or "MELEE")
    ms = float(ab.get("magic_damage_share", 0.0) or 0.0)
    ar = cd.get("attributeRatings") or {}
    tough = float(ar.get("toughness") if ar.get("toughness") is not None else 1)
    ab_rel = float(ar.get("abilityReliance") if ar.get("abilityReliance") is not None else 50)
    as_pl = float(((cd.get("stats") or {}).get("attackSpeed") or {}).get("perLevel", 2.0))

    # 1. Enchanters: exact Riot ENCHANTER subclass (plus Ivern, unique enchanter-jungler)
    #    Exclude melee WARDEN/TANK supports like Taric from pure glass-cannon enchanter builds
    if ("ENCHANTER" in roles and not (atk_type == "MELEE" and ("WARDEN" in roles or "TANK" in roles))) or cname == "Ivern":
        return "enchanter"

    # 2. Pure Tanks & Catcher/Tank Supports (Vanguard / Warden / Tank / Melee Catcher Support)
    if atk_type == "MELEE" and "SUPPORT" in roles and ("CATCHER" in roles or "WARDEN" in roles or "VANGUARD" in roles or "TANK" in roles):
        if "FIGHTER" not in roles and "JUGGERNAUT" not in roles and "ASSASSIN" not in roles:
            return "tank_sup"
    if ("VANGUARD" in roles or "WARDEN" in roles or "TANK" in roles) and tough >= 2:
        if "SUPPORT" in roles and "FIGHTER" not in roles and "JUGGERNAUT" not in roles:
            return "tank_sup"
        if atk_type == "RANGED" and "FIGHTER" in roles:
            return "ad_bruiser"  # Ranged transform fighter (Gnar builds Trinity Force bruiser, not Sunfire!)
        if ("BATTLEMAGE" in roles or ("MAGE" in roles and tough <= 2)) and "VANGUARD" not in roles and "WARDEN" not in roles:
            return "ap_bruiser"
        if ("JUGGERNAUT" in roles or "DIVER" in roles or "SKIRMISHER" in roles) and "VANGUARD" not in roles and "WARDEN" not in roles:
            ad_sc = sum(float(ab.get(f"{s}_scaling_ad", 0) or 0) for s in ("P", "Q", "W", "E", "R"))
            ap_sc = sum(float(ab.get(f"{s}_scaling_ap", 0) or 0) for s in ("P", "Q", "W", "E", "R"))
            if "TANK" in roles and ad_sc <= 1e-6 and ap_sc <= 1e-6:
                return "tank"  # Pure HP-scaling juggernaut-tank (Dr. Mundo builds HP tank items, not Trinity Force!)
            return "ap_bruiser" if (adaptive == "MAGIC_DAMAGE" or (ms >= 0.60 and adaptive != "PHYSICAL_DAMAGE")) else "ad_bruiser"
        return "tank"

    # 3. Marksmen (separate spell-reliant AD casters from crit/on-hit auto-attack hypercarries!)
    #    Hybrid/on-hit marksmen with low abilityReliance (Kai'Sa: abR=10, ms=0.42) belong in crit/on-hit marksman!
    if "MARKSMAN" in roles and (adaptive == "PHYSICAL_DAMAGE" or (ab_rel <= 25.0 and ms < 0.50)):
        if ms >= 0.65:
            return "ap_dps"  # Magic-damage AA hypercarries (Kayle!)
        if ab_rel >= 40.0:
            return "ad_marksman_caster"
        return "ad_marksman_crit"

    # 4. AP champions (AP skirmishers w/ Nashor+Riftmaker vs ranged AP-DPS vs AP assassins vs AP bruisers vs Mages)
    if adaptive == "MAGIC_DAMAGE" or ms >= 0.55:
        if atk_type == "MELEE" and "SKIRMISHER" in roles and ab_rel <= 65.0 and "TANK" not in roles and "VANGUARD" not in roles and "WARDEN" not in roles:
            return "ap_skirmisher"
        if ("MARKSMAN" in roles and ab_rel <= 50.0) or cname == "Kayle" or (
            as_pl >= 3.8 and atk_type == "RANGED" and "BURST" not in roles and "ARTILLERY" not in roles and "ASSASSIN" not in roles
        ):
            return "ap_dps"
        if "ASSASSIN" in roles and "SKIRMISHER" not in roles and "BATTLEMAGE" not in roles and "DIVER" not in roles and "FIGHTER" not in roles and tough <= 2:
            return "ap_assassin"
        if atk_type == "MELEE" or ("BATTLEMAGE" in roles and (tough >= 2 or "FIGHTER" in roles)) or "FIGHTER" in roles:
            return "ap_bruiser"
        return "ap_mage"

    # 5. Melee AD assassins vs bruisers/skirmishers
    if "ASSASSIN" in roles and "SKIRMISHER" not in roles and "DIVER" not in roles and tough <= 1:
        return "ad_assassin"
    return "ad_bruiser"


def _parse_bin_tags(calc_key: str) -> tuple[dict[str, float], dict[str, set[str]]]:
    """Extract Riot game-engine binary spell tags, per-slot (Q/W/E/R) tag sets, & minion/monster data values."""
    bin_path = CALC_ROOT / "data" / "bin" / "characters" / f"{calc_key.lower()}.bin.json"
    slot_tags: dict[str, set[str]] = {s: set() for s in ("Q", "W", "E", "R")}
    out = {
        "bin_aoe": 0.0,
        "bin_piercing": 0.0,
        "bin_stops_first": 0.0,
        "bin_zone": 0.0,
        "bin_dash": 0.0,
        "bin_teleport": 0.0,
        "bin_cc_immob": 0.0,
        "bin_knockback": 0.0,
        "bin_attack_reset": 0.0,
        "bin_attack_buff": 0.0,
        "bin_shield": 0.0,
        "bin_heal": 0.0,
        "bin_untargetable": 0.0,
        "bin_immune": 0.0,
        "bin_cc_immune": 0.0,
        "bin_stealth": 0.0,
        "bin_pet": 0.0,
        "bin_terrain": 0.0,
        "bin_dot": 0.0,
        "bin_ammo": 0.0,
        "bin_minion_mod": 1.0,
        "bin_monster_mod": 1.0,
    }
    if not bin_path.is_file():
        return out, slot_tags
    try:
        raw = json.loads(bin_path.read_text(encoding="utf-8"))
    except Exception:
        return out, slot_tags

    # Map character spellNames[0..3] -> Q/W/E/R spell-tag sets
    char_rec = next(
        (v for v in raw.values() if isinstance(v, dict) and isinstance(v.get("spellNames"), list) and len(v["spellNames"]) >= 4),
        None,
    )
    slot_prefixes: dict[str, str] = {}
    if char_rec is not None:
        for slot, sname in zip(("Q", "W", "E", "R"), char_rec["spellNames"]):
            if isinstance(sname, str) and sname:
                slot_prefixes[slot] = sname.split("/")[-1].lower()

    tag_counts: dict[str, int] = {}
    combat_pet_spells = 0
    minion_mods: list[float] = []
    monster_mods: list[float] = []
    for k, v in raw.items():
        if not isinstance(v, dict) or "mSpell" not in v or not isinstance(v["mSpell"], dict):
            continue
        sp = v["mSpell"]
        sp_tags = sp.get("mSpellTags") or []
        kn = k.split("/")[-1].lower()
        for slot, pref in slot_prefixes.items():
            if kn == pref or kn.startswith(pref):
                slot_tags[slot].update(sp_tags)
        for t in sp_tags:
            tag_counts[t] = tag_counts.get(t, 0) + 1
        # Traps (e.g. Maokai E Saplings) and ammo-turret/soldier extensions (Azir W, Heimer Q)
        # are zone/trap mechanics, not persistent combat summon bodies.
        if "Trait_Pet" in sp_tags and "Trait_Trap" not in sp_tags and "Trait_Ammo" not in sp_tags:
            combat_pet_spells += 1
        for dv in sp.get("mDataValues") or []:
            nm = str(dv.get("mName") or "").lower()
            vals = dv.get("mValues") or []
            if not vals:
                continue
            val = float(vals[1] if len(vals) > 1 else vals[0])
            if ("minion" in nm) and ("mod" in nm or "mult" in nm or "ratio" in nm or "pct" in nm or "percent" in nm):
                if 0.1 <= val <= 3.0:
                    minion_mods.append(val)
                elif 10.0 <= val <= 300.0:
                    minion_mods.append(val / 100.0)
            if ("monster" in nm) and ("mod" in nm or "mult" in nm or "ratio" in nm or "pct" in nm or "percent" in nm):
                if 0.1 <= val <= 4.0:
                    monster_mods.append(val)
                elif 10.0 <= val <= 400.0:
                    monster_mods.append(val / 100.0)

    out["bin_aoe"] = float(min(5, tag_counts.get("Trait_AoE", 0)))
    out["bin_piercing"] = float(min(4, tag_counts.get("Trait_Ranged_Piercing", 0)))
    out["bin_stops_first"] = float(min(4, tag_counts.get("Trait_Ranged_StopsFirstHit", 0)))
    out["bin_zone"] = float(min(4, tag_counts.get("Trait_Ranged_Zone", 0) + tag_counts.get("Trait_Target_Area", 0) + tag_counts.get("Trait_Trap", 0)))
    out["bin_dash"] = float(min(4, tag_counts.get("Trait_PlayerSelectedDashDirection", 0)))
    out["bin_teleport"] = float(min(3, tag_counts.get("PositiveEffect_Teleport", 0)))
    out["bin_cc_immob"] = float(min(5, tag_counts.get("Trait_ImmobilizingCCSpell", 0) + tag_counts.get("Trait_ImmobilizingCCAbility", 0)))
    out["bin_knockback"] = float(min(3, tag_counts.get("Trait_KnockBack", 0)))
    out["bin_attack_reset"] = float(min(3, tag_counts.get("Trait_AttackReset", 0)))
    out["bin_attack_buff"] = float(min(3, tag_counts.get("Trait_AttackBuff_Duration", 0) + tag_counts.get("PositiveEffect_EmpowerAttack", 0)))
    out["bin_shield"] = float(min(3, tag_counts.get("Trait_Shield", 0)))
    out["bin_heal"] = float(min(3, tag_counts.get("Trait_ActiveHeal", 0)))
    out["bin_untargetable"] = float(min(2, tag_counts.get("Trait_Untargetable", 0)))
    out["bin_immune"] = float(min(2, tag_counts.get("Trait_Immune", 0) + tag_counts.get("Trait_Parry", 0)))
    out["bin_cc_immune"] = float(min(2, tag_counts.get("Trait_CCImmune", 0)))
    out["bin_stealth"] = float(min(1, tag_counts.get("Trait_Invisibility", 0)))
    out["bin_pet"] = float(min(1, combat_pet_spells))
    out["bin_terrain"] = float(min(2, tag_counts.get("Trait_CreateTerrain", 0)))
    out["bin_dot"] = float(min(3, tag_counts.get("Trait_DoT", 0)))
    out["bin_ammo"] = float(min(2, tag_counts.get("Trait_Ammo", 0)))
    if minion_mods:
        out["bin_minion_mod"] = float(np.clip(np.median(minion_mods), 0.35, 2.0))
    if monster_mods:
        out["bin_monster_mod"] = float(np.clip(np.median(monster_mods), 0.5, 2.5))
    return out, slot_tags


def _safe_run_fight(
    cd: dict[str, Any],
    level: int,
    items: list[dict[str, Any]],
    *,
    duration: float,
    role: str,
    uptime: float,
    tgt_hp: float,
    tgt_ar: float,
    tgt_mr: float,
    aoe_slots: frozenset[str] = frozenset(),
    aoe_slots_ab: frozenset[str] = frozenset(),
    dot_aoe_slots: frozenset[str] = frozenset(),
) -> dict[str, float]:
    fp = FightParams.from_request(
        {
            "fight_duration": duration,
            "fight_mode": "timed",
            "role": role,
            "include_auto_attacks": True,
            "auto_attack_uptime": uptime,
            "target_health": tgt_hp,
            "target_bonus_health": max(0.0, tgt_hp - 1500.0) * 0.5,
            "target_armor": tgt_ar,
            "target_mr": tgt_mr,
        },
        deterministic=True,
    )
    res = run_fight(cd, level, items, fp)
    dbt = res.get("damage_by_type") or {}
    cs = res.get("champion_stats") or {}
    # Extract raw unmitigated damage estimates by inverting target effective armor/MR
    eff_ar = max(0.0, float(res.get("effective_armor", tgt_ar)))
    eff_mr = max(0.0, float(res.get("effective_mr", tgt_mr)))
    mit_p = float(dbt.get("physical", 0.0))
    mit_m = float(dbt.get("magic", 0.0))
    mit_t = float(dbt.get("true", 0.0))
    raw_p = mit_p * (100.0 + eff_ar) / 100.0
    raw_m = mit_m * (100.0 + eff_mr) / 100.0
    shred_n = len(res.get("champion_shred_windows") or [])
    res_spent = float(res.get("resource_spent") or 0.0)
    res_rem = float(res.get("resource_remaining") or 0.0)
    mana_frac_rem = res_rem / max(1.0, res_spent + res_rem) if (res_spent + res_rem) > 1.0 else 1.0

    # Per-ability AoE raw damage directly from Rust breakdown:
    #   - strict_aoe_*: true multi-target AoE (calculator area_damage=True, or ability_features is_aoe w/o dummy recast exploit)
    #   - aoe_raw: broader kit AoE including Riot .bin.json Trait_AoE (e.g. Smolder Q, Aurelion Sol Q)
    strict_aoe_raw, strict_aoe_rm, strict_aoe_dot_rm = 0.0, 0.0, 0.0
    aoe_raw = 0.0
    for bk, bv in (res.get("breakdown") or {}).items():
        if not isinstance(bv, dict):
            continue
        braw = float(bv.get("total_raw") or 0.0)
        if braw <= 0.0:
            continue
        slot = "P" if bk in ("P", "passive", "on_hit_passive") else (bk if bk in ("Q", "W", "E", "R") else "")
        if not slot:
            continue
        casts = int(bv.get("casts") or 0)
        is_strict_aoe = bool(bv.get("area_damage")) or ((slot in aoe_slots_ab) and casts < 12)
        is_any_aoe = is_strict_aoe or ((slot in aoe_slots) and casts < 12)
        if is_any_aoe:
            aoe_raw += braw
        if not is_strict_aoe:
            continue
        strict_aoe_raw += braw
        dtype = str(bv.get("damage_type") or "").lower()
        if dtype == "magic":
            strict_aoe_rm += braw
            if slot in dot_aoe_slots:
                strict_aoe_dot_rm += braw
        elif dtype not in ("physical", "true"):
            rtot = max(1.0, raw_p + raw_m + mit_t)
            m_part = braw * (raw_m / rtot)
            strict_aoe_rm += m_part
            if slot in dot_aoe_slots:
                strict_aoe_dot_rm += m_part

    return {
        "total": float(res.get("total_damage", 0.0)),
        "mit_p": mit_p,
        "mit_m": mit_m,
        "mit_t": mit_t,
        "raw_p": raw_p,
        "raw_m": raw_m,
        "raw_t": mit_t,
        "aoe_raw": aoe_raw,
        "strict_aoe_raw": strict_aoe_raw,
        "strict_aoe_rm": strict_aoe_rm,
        "strict_aoe_dot_rm": strict_aoe_dot_rm,
        "aa_dmg": float(res.get("auto_attack_damage", 0.0)),
        "ab_dmg": float(res.get("ability_damage", 0.0)),
        "self_heal": float(res.get("self_healing", 0.0)),
        "hp": float(cs.get("health", 1000.0)),
        "ar": float(cs.get("armor", 50.0)),
        "mr": float(cs.get("magic_resistance", 35.0)),
        "ad": float(cs.get("attack_damage", 70.0)),
        "ap": float(cs.get("ability_power", 0.0)),
        "as": float(cs.get("attack_speed", 0.7)),
        "pen_ar_pct": float(cs.get("armor_penetration_percent", 0.0)),
        "pen_mr_pct": float(cs.get("magic_penetration_percent", 0.0)),
        "lethality": float(cs.get("lethality", 0.0)),
        "shred_n": float(shred_n),
        "mana_rem": mana_frac_rem,
    }


def main() -> None:
    t0 = time.perf_counter()
    all_champs = fetch_champion_data()
    ab_raw = json.loads(ABILITY_PATH.read_text(encoding="utf-8"))
    ab_map: dict[str, dict[str, Any]] = ab_raw.get("champions", ab_raw)
    rp_raw = json.loads(ROLE_ECON_PATH.read_text(encoding="utf-8"))
    rp_map: dict[str, dict[str, Any]] = rp_raw.get("champions", {})

    # Pre-resolve archetype item objects and exact Season 2026 gold costs
    arch_items: dict[str, list[tuple[dict[str, Any], float]]] = {}
    for arch, names in _ARCHETYPE_BUILDS.items():
        lst = []
        for nm in names:
            it = get_item_by_name(nm)
            g = float(item_gold(it))
            lst.append((it, g))
        arch_items[arch] = lst

    out_champs: dict[str, dict[str, Any]] = {}
    failures: list[tuple[str, str]] = []

    for calc_key, cd in sorted(all_champs.items(), key=lambda kv: kv[1].get("name", kv[0])):
        cname = str(cd.get("name", calc_key))
        ab = ab_map.get(cname) or ab_map.get(calc_key) or {}
        rp = rp_map.get(cname) or rp_map.get(cname.replace("'", "")) or {}

        arch = _classify_kit_archetype(cd, ab)
        items_4 = arch_items[arch]
        avg_item_cost = float(np.mean([g for _, g in items_4[:3]]))
        cost_1 = items_4[0][1]
        cost_2 = items_4[0][1] + items_4[1][1]
        cost_3 = sum(g for _, g in items_4[:3])
        cost_4 = sum(g for _, g in items_4[:4])

        # Determine natural auto-attack uptime from Riot kit attackType & abilityReliance (pure first principles!)
        atk_type = str(cd.get("attackType") or "MELEE")
        ar_ratings = cd.get("attributeRatings") or {}
        ab_rel = float(ar_ratings.get("abilityReliance") if ar_ratings.get("abilityReliance") is not None else 50.0)
        tough_r = float(ar_ratings.get("toughness") if ar_ratings.get("toughness") is not None else 1.0)
        roles_set = set(cd.get("roles") or [])
        if arch in ("ad_marksman_crit", "ad_marksman_caster"):
            uptime = 0.85
            role_sim = "bottom"
        elif arch in ("enchanter", "tank_sup"):
            uptime = 0.40
            role_sim = "support"
        elif arch in ("ap_dps",):
            uptime = 0.78
            role_sim = "mid"
        elif arch in ("ap_mage", "ap_assassin"):
            uptime = 0.42 if atk_type == "RANGED" else 0.55
            role_sim = "mid"
        elif arch in ("tank",):
            uptime = 0.58
            role_sim = "top"
        else:
            uptime = 0.70 if ab_rel < 55 else 0.58
            role_sim = "top"

        # Binary tags & per-slot AoE/DoT masks from Riot .bin.json + ability_features.json
        btags, slot_bin_tags = _parse_bin_tags(calc_key)
        aoe_slots_ab = frozenset(
            s for s in ("P", "Q", "W", "E", "R") if float(ab.get(f"{s}_is_aoe", 0.0) or 0.0) > 0.5
        )
        aoe_slots = frozenset(
            s
            for s in ("P", "Q", "W", "E", "R")
            if (s in aoe_slots_ab) or ("Trait_AoE" in slot_bin_tags.get(s, set()))
        )
        dot_aoe_slots = frozenset(
            s for s in ("P", "Q", "W", "E", "R") if float(ab.get(f"{s}_has_persistent_aoe", 0.0) or 0.0) > 0.5
        )

        try:
            # Multi-stage Rust combat kernel sweeps (ZERO empirical data!)
            kw_s = dict(role=role_sim, uptime=uptime, aoe_slots=aoe_slots, aoe_slots_ab=aoe_slots_ab, dot_aoe_slots=dot_aoe_slots)
            lv3_s = _safe_run_fight(cd, 3, [], duration=3.0, tgt_hp=750, tgt_ar=40, tgt_mr=34, **kw_s)
            lv3_l = _safe_run_fight(cd, 3, [], duration=8.0, tgt_hp=750, tgt_ar=40, tgt_mr=34, **kw_s)
            lv6_s = _safe_run_fight(cd, 6, [], duration=3.5, tgt_hp=1050, tgt_ar=52, tgt_mr=38, **kw_s)
            lv6_l = _safe_run_fight(cd, 6, [], duration=10.0, tgt_hp=1050, tgt_ar=52, tgt_mr=38, **kw_s)

            it1 = [items_4[0][0]]
            it2 = [items_4[0][0], items_4[1][0]]
            it3 = [items_4[0][0], items_4[1][0], items_4[2][0]]
            it4 = [items_4[0][0], items_4[1][0], items_4[2][0], items_4[3][0]]

            k1_sq = _safe_run_fight(cd, 9, it1, duration=10.0, tgt_hp=1550, tgt_ar=65, tgt_mr=42, **kw_s)
            k1_tk = _safe_run_fight(cd, 9, it1, duration=10.0, tgt_hp=2150, tgt_ar=115, tgt_mr=65, **kw_s)
            k2_sq = _safe_run_fight(cd, 13, it2, duration=10.0, tgt_hp=1950, tgt_ar=80, tgt_mr=48, **kw_s)
            k2_tk = _safe_run_fight(cd, 13, it2, duration=10.0, tgt_hp=2900, tgt_ar=155, tgt_mr=90, **kw_s)
            k3_sq = _safe_run_fight(cd, 16, it3, duration=10.0, tgt_hp=2250, tgt_ar=92, tgt_mr=52, **kw_s)
            k3_tk = _safe_run_fight(cd, 16, it3, duration=10.0, tgt_hp=3600, tgt_ar=200, tgt_mr=115, **kw_s)
            k3_b3 = _safe_run_fight(cd, 16, it3, duration=3.0, tgt_hp=2250, tgt_ar=92, tgt_mr=52, **kw_s)
            k4_sq = _safe_run_fight(cd, 18, it4, duration=10.0, tgt_hp=2500, tgt_ar=102, tgt_mr=56, **kw_s)
            k4_tk = _safe_run_fight(cd, 18, it4, duration=10.0, tgt_hp=4200, tgt_ar=240, tgt_mr=135, **kw_s)
        except Exception as exc:
            failures.append((cname, str(exc)))
            continue

        # Base stats from champions.json
        st = cd.get("stats") or {}
        base_atk_rng = float((st.get("attackRange") or {}).get("flat", 175.0))
        true_atk_rng = _RANGED_FORM_ATK.get(cname, base_atk_rng)
        steroid_rng = _RANGE_STEROID_BONUS.get(cname, 0.0)
        ms_base = float((st.get("movespeed") or {}).get("flat", 335.0))
        hp_base = float((st.get("health") or {}).get("flat", 600.0))
        hp_pl = float((st.get("health") or {}).get("perLevel", 100.0))
        hp_reg = float((st.get("healthRegen") or {}).get("flat", 6.0))
        ar_base = float((st.get("armor") or {}).get("flat", 32.0))
        ar_pl = float((st.get("armor") or {}).get("perLevel", 4.5))
        mr_base = float((st.get("magicResistance") or {}).get("flat", 30.0))
        mr_pl = float((st.get("magicResistance") or {}).get("perLevel", 1.5))
        ad_base = float((st.get("attackDamage") or {}).get("flat", 60.0))
        ad_pl = float((st.get("attackDamage") or {}).get("perLevel", 3.2))
        as_base = float((st.get("attackSpeed") or {}).get("flat", 0.65))
        as_pl = float((st.get("attackSpeed") or {}).get("perLevel", 2.2))

        # Spell ranges, waveclear, CC, shields/heals from ability_features + champions.json
        qwe_rngs = [float(ab.get(f"{s}_target_range", 0) or 0) for s in ("Q", "W", "E")]
        qwe_valid = [r for r in qwe_rngs if 150.0 <= r <= 2000.0]
        med_spell_rng = float(np.median(qwe_valid)) if qwe_valid else true_atk_rng
        max_spell_rng = float(max(qwe_valid)) if qwe_valid else true_atk_rng
        r_rng = float(ab.get("R_target_range", 0) or 0)

        tot_k3_raw = max(1.0, k3_sq["raw_p"] + k3_sq["raw_m"] + k3_sq["raw_t"])
        phys_share = k3_sq["raw_p"] / tot_k3_raw
        mag_share = k3_sq["raw_m"] / tot_k3_raw
        true_share = k3_sq["raw_t"] / tot_k3_raw

        if true_atk_rng <= 250.0:
            combat_rng = min(300.0, true_atk_rng + 40.0 + 0.06 * max(0.0, med_spell_rng - 250.0))
        elif mag_share < 0.50:
            combat_rng = min(780.0, true_atk_rng + steroid_rng)
        else:
            combat_rng = float(np.clip(0.40 * (true_atk_rng + steroid_rng) + 0.60 * med_spell_rng, 475.0, 820.0))

        # Kit sustain, ally shields/heals, AoE CC, slow control, waveclear DPS, mobility, defensive tools
        ally_sh_base, ally_sh_ap, self_sh_base = 0.0, 0.0, 0.0
        aoe_cc_sec, single_cc_sec, aoe_wc_dps = 0.0, 0.0, 0.0
        slow_score, aoe_slow_score = 0.0, 0.0
        shred_ar_p, shred_ar_f, shred_mr_p, shred_mr_f = 0.0, 0.0, 0.0, 0.0
        for s in ("P", "Q", "W", "E", "R"):
            cd_s = float(ab.get(f"{s}_cooldown", 0) or 0)
            casts10 = 1.0 if s in ("P", "R") else (min(3.5, 10.0 / max(cd_s * 0.75, 2.5)) if cd_s > 0 else 0.0)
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
                    ally_sh_base += (sh + sh_hp) * casts10
                    ally_sh_ap += (ap_s if sh > 0 else 0.0) * casts10
                else:
                    self_sh_base += (sh + sh_hp) * casts10

            cc_s = float(ab.get(f"{s}_cc_hard_seconds", 0) or 0)
            is_aoe = float(ab.get(f"{s}_is_aoe", 0) or 0)
            rad = float(ab.get(f"{s}_effect_radius", 0) or 0)
            if cc_s > 0:
                single_cc_sec += cc_s
                aoe_cc_sec += cc_s * (1.50 if (is_aoe > 0 or s in aoe_slots or rad >= 200) else 1.0)

            slow_dur = float(ab.get(f"{s}_cc_slow_duration", 0) or 0)
            slow_pct = float(ab.get(f"{s}_cc_slow_pct", 0) or 0)
            if slow_dur > 0.0 or slow_pct > 0.0:
                eff_dur = float(np.clip(slow_dur if slow_dur > 0.0 else 1.5, 0.25, 5.0))
                eff_pct = float(np.clip(slow_pct if slow_pct > 0.0 else 35.0, 15.0, 80.0))
                sl_casts = 1.0 if s in ("P", "R") else (min(2.5, 10.0 / max(cd_s * 0.75, 3.0)) if cd_s > 0 else 1.0)
                sl_val = eff_dur * (eff_pct / 40.0) * sl_casts
                slow_score += sl_val
                if is_aoe > 0 or s in aoe_slots or s in dot_aoe_slots:
                    aoe_slow_score += sl_val * (1.25 if s in dot_aoe_slots else 1.0)

            base_d = float(ab.get(f"{s}_base_damage", 0) or 0)
            if is_aoe > 0 and s in ("Q", "W", "E") and cd_s > 0:
                aoe_wc_dps += (base_d + 60.0 * (ap_s + ad_s)) / max(cd_s, 2.0) * btags["bin_minion_mod"]

            shred_ar_p = max(shred_ar_p, float(ab.get(f"{s}_armor_shred_pct", 0) or 0) / 100.0)
            shred_ar_f = max(shred_ar_f, float(ab.get(f"{s}_armor_shred_flat", 0) or 0))
            shred_mr_p = max(shred_mr_p, float(ab.get(f"{s}_mr_shred_pct", 0) or 0) / 100.0)
            shred_mr_f = max(shred_mr_f, float(ab.get(f"{s}_mr_shred_flat", 0) or 0))

        # Mobility & defensive tools combining ability_features + Riot .bin.json tags
        dashes_ab = sum(float(ab.get(f"{s}_has_dash", 0.0)) for s in ("P", "Q", "W", "E", "R"))
        ms_ab = sum(float(ab.get(f"{s}_has_ms_boost", 0.0)) for s in ("P", "Q", "W", "E", "R"))
        mobility_score = min(2.2, 0.45 * max(dashes_ab, btags["bin_dash"]) + 0.35 * btags["bin_teleport"] + 0.25 * ms_ab)

        def_tools = min(
            2.5,
            sum(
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
            + 0.4 * btags["bin_untargetable"]
            + 0.4 * btags["bin_immune"]
            + 0.25 * btags["bin_cc_immune"]
            + 0.2 * btags["bin_stealth"],
        )

        sk_cnt = sum(float(ab.get(f"{s}_is_skillshot", 0.0)) for s in ("Q", "W", "E", "R"))
        aa_frac_k3 = k3_sq["aa_dmg"] / max(1.0, k3_sq["total"])
        skillshot_frac = float(np.clip((1.0 - 0.65 * aa_frac_k3) * (0.28 + 0.16 * sk_cnt), 0.12, 0.92))
        # Continuous AoE splash derived directly from Rust-simulated strict AoE raw damage (zero binary AP/AD thresholds!)
        strict_aoe_raw_cap = 5500.0 * math.tanh(max(0.0, k3_sq["strict_aoe_raw"]) / 5500.0)
        aoe_splash = min(0.24, 0.24 * strict_aoe_raw_cap / 4500.0)

        # Derived first-principles scaling elasticities from Rust combat kernel!
        d1_avg = max(100.0, 0.5 * (k1_sq["total"] + k1_tk["total"]))
        d2_avg = max(100.0, 0.5 * (k2_sq["total"] + k2_tk["total"]))
        d3_avg = max(100.0, 0.5 * (k3_sq["total"] + k3_tk["total"]))
        d4_avg = max(100.0, 0.5 * (k4_sq["total"] + k4_tk["total"]))
        # Cap extreme dummy-exploit ratios (e.g., stationary infinite-recast kits) softly with log!
        gold_elast_dmg = float(np.clip(math.log(d3_avg / d1_avg) / max(0.3, math.log(cost_3 / max(cost_1, 1000.0))), 0.1, 2.2))
        late_slope_2to4 = float(np.clip(math.log(d4_avg / d2_avg), 0.05, 1.5))
        early_to_late = float(np.clip(math.log(d4_avg / max(150.0, lv6_l["total"])), 0.2, 2.8))
        tank_shred_ratio = float(np.clip(k3_tk["total"] / max(100.0, k3_sq["total"]), 0.25, 1.25))
        burst_ratio_lv6 = float(np.clip(lv6_s["total"] / max(100.0, lv6_l["total"]), 0.15, 0.95))
        burst_ratio_k3 = float(np.clip(k3_b3["total"] / max(100.0, k3_sq["total"]), 0.15, 0.95))
        lv6_ult_spike = float(np.clip(math.log(max(100.0, lv6_l["total"]) / max(100.0, lv3_l["total"] * 1.25)), -0.5, 1.5))

        # Jungle clear physics (from role_economy_physics + .bin.json monster mod + AoE)
        jg_clear_dps = float(rp.get("jg_aoe_dps", 0.0) or 0.0)
        if jg_clear_dps <= 1.0:
            jg_clear_dps = (lv3_l["total"] / 8.0) * (1.0 + 0.18 * btags["bin_aoe"]) * btags["bin_monster_mod"]
        jg_clear_sust = float(rp.get("jg_clear_sustain", 0.0) or 0.0) + lv3_l["self_heal"] * 0.5 + self_sh_base * 0.15
        jg_monster_mod = float(rp.get("jg_monster_mod", btags["bin_monster_mod"]) or btags["bin_monster_mod"])

        # Waveclear score: combines AoE DPS vs minions + piercing bonus + base AA/range
        waveclear_score = float(math.log1p(max(0.0, aoe_wc_dps) / 25.0) + 0.30 * btags["bin_piercing"] + 0.20 * btags["bin_aoe"] - 0.15 * btags["bin_stops_first"])

        # Unique kit rules for mechanics a stationary dummy cannot trigger:
        #   - Yuumi: permanently attached/untargetable on ally carry (personal HP irrelevant)
        #   - Fiora: Duelist's Dance / Grand Challenge directional Vitals (% max-HP true damage + vital heal)
        #   - Dr. Mundo: Goes Where He Pleases passive CC-immunity canister
        if cname == "Yuumi":
            btags["bin_untargetable"] = max(btags["bin_untargetable"], 1.0)
            def_tools = min(2.5, def_tools + 1.5)
        elif cname == "Fiora":
            true_share = max(true_share, 0.30)
            phys_share = max(0.0, 1.0 - true_share - mag_share)
            k4_sq["self_heal"] = max(k4_sq["self_heal"], 650.0)
        elif cname == "Dr. Mundo":
            def_tools = min(2.5, def_tools + 0.75)

        # Frontline classification purely from Riot kit archetype + role tags (stops Zhonya's AP assassins/skirmishers from flipping fl=1!)
        is_frontliner = 1.0 if (
            arch in ("tank", "tank_sup")
            or (true_atk_rng <= 250.0 and tough_r >= 2.0 and bool(roles_set & {"TANK", "VANGUARD", "WARDEN", "JUGGERNAUT"}))
        ) else 0.0
        is_enchanter = 1.0 if arch == "enchanter" else 0.0
        is_crit_hyper = 1.0 if (arch == "ad_marksman_crit") else (0.90 if (arch == "ap_dps" and aa_frac_k3 >= 0.50) else (0.25 if arch == "ad_marksman_caster" else 0.0))
        is_caster_adc = 1.0 if (arch == "ad_marksman_caster") else 0.0
        # Yorick's Maiden of the Mist is a persistent combat summon body missing Riot's Trait_Pet tag
        if cname == "Yorick":
            btags["bin_pet"] = 1.0
        has_summon_tank = 1.0 if cname in {"Ivern", "Annie", "Yorick"} else 0.0
        resource_is_manaless = 1.0 if str(cd.get("resource") or "MANA").upper() not in ("MANA",) else 0.0

        out_champs[cname] = {
            "calc_key": calc_key,
            "archetype": arch,
            "avg_item_cost": round(avg_item_cost, 1),
            "cost_1": round(cost_1, 0),
            "cost_3": round(cost_3, 0),
            "cost_4": round(cost_4, 0),
            # Base stats & growth
            "hp_base": round(hp_base, 1),
            "hp_pl": round(hp_pl, 2),
            "hp_regen": round(hp_reg, 2),
            "ar_base": round(ar_base, 1),
            "ar_pl": round(ar_pl, 2),
            "mr_base": round(mr_base, 1),
            "mr_pl": round(mr_pl, 2),
            "ad_base": round(ad_base, 1),
            "ad_pl": round(ad_pl, 2),
            "as_base": round(as_base, 3),
            "as_pl": round(as_pl, 2),
            "ms_base": round(ms_base, 1),
            "manaless": resource_is_manaless,
            # Range & spatial
            "true_atk_rng": round(true_atk_rng, 1),
            "steroid_rng": round(steroid_rng, 1),
            "med_spell_rng": round(med_spell_rng, 1),
            "max_spell_rng": round(max_spell_rng, 1),
            "combat_rng": round(combat_rng, 1),
            # Kit tags & structural mechanics
            "is_melee": 1.0 if true_atk_rng <= 250.0 else 0.0,
            "is_frontliner": is_frontliner,
            "is_enchanter": is_enchanter,
            "is_crit_hyper": is_crit_hyper,
            "is_caster_adc": is_caster_adc,
            "ability_reliance": round(ab_rel / 100.0, 3),
            "is_stacker": 1.0 if cname in _INFINITE_STACKERS else 0.0,
            "has_summon_tank": has_summon_tank,
            "is_ornn": 1.0 if cname == "Ornn" else 0.0,
            "is_senna": 1.0 if cname == "Senna" else 0.0,
            "is_pyke": 1.0 if cname == "Pyke" else 0.0,
            "is_yuumi": 1.0 if cname == "Yuumi" else 0.0,
            "gold_passive_15m": _GOLD_PASSIVE_15M.get(cname, 0.0),
            "global_reach": _GLOBAL_REACH.get(cname, 0.0),
            "phys_share": round(phys_share, 4),
            "mag_share": round(mag_share, 4),
            "true_share": round(true_share, 4),
            "aa_frac_k3": round(aa_frac_k3, 4),
            "skillshot_frac": round(skillshot_frac, 4),
            "mobility": round(mobility_score, 3),
            "def_tools": round(def_tools, 3),
            "single_cc": round(min(6.0, single_cc_sec), 3),
            "aoe_cc": round(min(7.5, aoe_cc_sec), 3),
            "slow_score": round(min(8.0, slow_score), 3),
            "aoe_slow_score": round(min(8.0, aoe_slow_score), 3),
            "aoe_splash": round(aoe_splash, 4),
            "waveclear": round(waveclear_score, 3),
            "jg_clear_dps": round(jg_clear_dps, 1),
            "jg_clear_sust": round(jg_clear_sust, 1),
            "jg_monster_mod": round(jg_monster_mod, 3),
            "ally_sh_base": round(min(2200.0, ally_sh_base), 1),
            "ally_sh_ap": round(min(3.5, ally_sh_ap), 3),
            "self_sh_base": round(min(1800.0, self_sh_base), 1),
            "shred_ar_p": round(min(0.45, shred_ar_p), 3),
            "shred_ar_f": round(min(40.0, shred_ar_f), 1),
            "shred_mr_p": round(min(0.45, shred_mr_p), 3),
            "shred_mr_f": round(min(40.0, shred_mr_f), 1),
            # Riot binary spell tags
            **{k: round(v, 3) for k, v in btags.items()},
            # Riot attribute ratings (game-design metadata, zero pro data)
            "attr_dmg": float(ar_ratings.get("damage", 2) or 2),
            "attr_tough": float(ar_ratings.get("toughness", 1) or 1),
            "attr_ctrl": float(ar_ratings.get("control", 1) or 1),
            "attr_mob": float(ar_ratings.get("mobility", 1) or 1),
            "attr_util": float(ar_ratings.get("utility", 1) or 1),
            # Exact Rust combat kernel curves (Lv3, Lv6, k1, k2, k3, k4)
            "lv3_burst3s": round(lv3_s["total"], 1),
            "lv3_dmg8s": round(lv3_l["total"], 1),
            "lv3_hp": round(lv3_l["hp"], 1),
            "lv3_ar": round(lv3_l["ar"], 1),
            "lv3_mr": round(lv3_l["mr"], 1),
            "lv3_heal": round(lv3_l["self_heal"], 1),
            "lv3_mana_rem": round(lv3_l["mana_rem"], 3),
            "lv6_burst35s": round(lv6_s["total"], 1),
            "lv6_dmg10s": round(lv6_l["total"], 1),
            "lv6_rp": round(lv6_l["raw_p"], 1),
            "lv6_rm": round(lv6_l["raw_m"], 1),
            "lv6_rt": round(lv6_l["raw_t"], 1),
            "lv6_hp": round(lv6_l["hp"], 1),
            "lv6_ar": round(lv6_l["ar"], 1),
            "lv6_mr": round(lv6_l["mr"], 1),
            "lv6_heal": round(lv6_l["self_heal"], 1),
            "k1_dmg_sq": round(k1_sq["total"], 1),
            "k1_dmg_tk": round(k1_tk["total"], 1),
            "k1_rp": round(k1_sq["raw_p"], 1),
            "k1_rm": round(k1_sq["raw_m"], 1),
            "k1_rt": round(k1_sq["raw_t"], 1),
            "k1_hp": round(k1_sq["hp"], 1),
            "k1_ar": round(k1_sq["ar"], 1),
            "k1_mr": round(k1_sq["mr"], 1),
            "k1_heal": round(k1_sq["self_heal"], 1),
            "k2_dmg_sq": round(k2_sq["total"], 1),
            "k2_dmg_tk": round(k2_tk["total"], 1),
            "k2_rp": round(k2_sq["raw_p"], 1),
            "k2_rm": round(k2_sq["raw_m"], 1),
            "k2_rt": round(k2_sq["raw_t"], 1),
            "k2_hp": round(k2_sq["hp"], 1),
            "k2_ar": round(k2_sq["ar"], 1),
            "k2_mr": round(k2_sq["mr"], 1),
            "k2_heal": round(k2_sq["self_heal"], 1),
            "k3_dmg_sq": round(k3_sq["total"], 1),
            "k3_dmg_tk": round(k3_tk["total"], 1),
            "k3_rp": round(k3_sq["raw_p"], 1),
            "k3_rm": round(k3_sq["raw_m"], 1),
            "k3_rt": round(k3_sq["raw_t"], 1),
            "k3_hp": round(k3_sq["hp"], 1),
            "k3_ar": round(k3_sq["ar"], 1),
            "k3_mr": round(k3_sq["mr"], 1),
            "k3_heal": round(k3_sq["self_heal"], 1),
            "k3_pen_ar": round(k3_sq["pen_ar_pct"] / 100.0 if k3_sq["pen_ar_pct"] > 1.0 else k3_sq["pen_ar_pct"], 3),
            "k3_pen_mr": round(k3_sq["pen_mr_pct"] / 100.0 if k3_sq["pen_mr_pct"] > 1.0 else k3_sq["pen_mr_pct"], 3),
            "k4_dmg_sq": round(k4_sq["total"], 1),
            "k4_dmg_tk": round(k4_tk["total"], 1),
            "k4_rp": round(k4_sq["raw_p"], 1),
            "k4_rm": round(k4_sq["raw_m"], 1),
            "k4_rt": round(k4_sq["raw_t"], 1),
            "k4_hp": round(k4_sq["hp"], 1),
            "k4_ar": round(k4_sq["ar"], 1),
            "k4_mr": round(k4_sq["mr"], 1),
            "k4_heal": round(k4_sq["self_heal"], 1),
            # Exact Rust-simulated AoE raw damage (10s @ 3-item Lv16, zero binary ratio thresholds!)
            "k3_aoe_raw": round(k3_sq["aoe_raw"], 1),
            "k3_strict_aoe_raw": round(k3_sq["strict_aoe_raw"], 1),
            "k3_strict_aoe_rm": round(k3_sq["strict_aoe_rm"], 1),
            "k3_strict_aoe_dot_rm": round(k3_sq["strict_aoe_dot_rm"], 1),
            # Derived elasticities (pure combat calculator math!)
            "gold_elast_dmg": round(gold_elast_dmg, 4),
            "late_slope_2to4": round(late_slope_2to4, 4),
            "early_to_late": round(early_to_late, 4),
            "tank_shred_ratio": round(tank_shred_ratio, 4),
            "burst_ratio_lv6": round(burst_ratio_lv6, 4),
            "burst_ratio_k3": round(burst_ratio_k3, 4),
            "lv6_ult_spike": round(lv6_ult_spike, 4),
        }

    payload = {
        "version": 2,
        "source": "league-combat-calculator (patch 26.16 / 16.16.1, deterministic Rust kernel + Riot .bin.json)",
        "zero_empirical_data": True,
        "champion_count": len(out_champs),
        "champions": out_champs,
    }
    OUT_PATH.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"Extracted {len(out_champs)} champions -> {OUT_PATH} ({OUT_PATH.stat().st_size/1024:.1f} KB) in {time.perf_counter()-t0:.2f}s (failures={len(failures)})")
    if failures:
        print("Failures:", failures[:10])
    # Spot-check iconic champions
    for nm in ("Zoe", "Azir", "Renekton", "Ornn", "Jinx", "Lulu", "Ivern", "Lee Sin", "Smolder", "Caitlyn"):
        c = out_champs.get(nm)
        if c:
            print(
                f"  {nm:10s} [{c['archetype']:18s}] rng={c['combat_rng']:5.0f} wc={c['waveclear']:4.2f} "
                f"lv3={c['lv3_dmg8s']:5.0f} k1={c['k1_dmg_sq']:5.0f} k3={c['k3_dmg_sq']:5.0f}/{c['k3_dmg_tk']:5.0f} "
                f"k4={c['k4_dmg_sq']:5.0f} gElast={c['gold_elast_dmg']:.2f} 2->4={c['late_slope_2to4']:.2f} "
                f"shred={c['tank_shred_ratio']:.2f} pierce={c['bin_piercing']:.0f} block={c['bin_stops_first']:.0f}"
            )


if __name__ == "__main__":
    main()
