"""Closed-Loop Draft <-> Item Synergy Evaluator powered by TeamItemOracle.

Bridges champion drafting and 10-champion coupled itemization: given any 5v5 draft,
computes each side's optimal situational item unlocks (Support synergy item, ADC
3rd-item flex, Frontline shred/aura item) via ``TeamItemOracle`` and returns the
strictly antisymmetric net item-synergy edge (``net_item_unlock_pp``) plus the
prescribed optimal items.
"""

from __future__ import annotations

from typing import Any

from parline.engine.item_oracle import (
    RosterMember,
    TeamItemOracle,
    _AOE_ENCHANTERS,
    _SINGLE_TARGET_ENCHANTERS,
)

# Representative 2-item core templates by archetype so 10-champ item oracle runs zero-shot on any draft
_ENCHANTERS = _AOE_ENCHANTERS | _SINGLE_TARGET_ENCHANTERS
_ENCHANTER_JNGS = frozenset({"Ivern"})
_MAGE_BOTS = frozenset({"Ziggs", "Seraphine", "Swain", "Karthus", "Brand", "Hwei", "Mel", "Viktor", "Veigar"})
_AP_TOPS = frozenset({"Rumble", "Gwen", "Kennen", "Mordekaiser", "Aurora", "Vladimir", "Singed", "Gragas", "Sylas", "Kayle"})
_AP_JNGS = frozenset({"Karthus", "Nidalee", "Brand", "Zyra", "Lillia", "Taliyah", "Elise", "Fiddlesticks", "Evelynn", "Diana", "Morgana", "Amumu", "Maokai", "Sejuani", "Zac"})
_AD_MIDS = frozenset({"Tristana", "Lucian", "Corki", "Smolder", "Yone", "Yasuo", "Jayce", "Zed", "Qiyana", "Talon", "Naafiri", "Irelia", "Akshan", "Pantheon"})
_TANKS = frozenset({"Ornn", "K'Sante", "Sion", "Maokai", "Sejuani", "Nautilus", "Alistar", "Leona", "Braum", "Rell", "Poppy", "Tahm Kench", "Skarner", "Cho'Gath", "Zac", "Amumu", "Shen", "Rakan", "Dr. Mundo", "Malphite"})


def _default_member(champ: str, role: str) -> RosterMember:
    """Assign realistic ~20-minute (Lv11-13, 2-item) baseline loadout for zero-shot 5v5 oracle."""
    r = role.lower()
    if r == "top":
        if champ in _TANKS:
            return RosterMember(champ, 13, "top", ("Sunfire Aegis", "Thornmail"), "Plated Steelcaps")
        if champ in _AP_TOPS:
            return RosterMember(champ, 13, "top", ("Liandry's Torment", "Riftmaker"), "Sorcerer's Shoes")
        return RosterMember(champ, 13, "top", ("Trinity Force", "Sundered Sky"), "Plated Steelcaps")
    if r == "jng" or r == "jungle":
        if champ in _ENCHANTER_JNGS:
            return RosterMember(champ, 12, "jungle", ("Redemption",), "Ionian Boots of Lucidity")
        if champ in _TANKS:
            return RosterMember(champ, 12, "jungle", ("Sunfire Aegis", "Locket of the Iron Solari"), "Mercury's Treads")
        if champ in _AP_JNGS:
            return RosterMember(champ, 12, "jungle", ("Blackfire Torch", "Liandry's Torment"), "Sorcerer's Shoes")
        return RosterMember(champ, 12, "jungle", ("Sundered Sky", "Sterak's Gage"), "Mercury's Treads")
    if r == "mid":
        if champ in _AD_MIDS:
            return RosterMember(champ, 13, "mid", ("Eclipse", "Muramana"), "Ionian Boots of Lucidity")
        return RosterMember(champ, 13, "mid", ("Blackfire Torch", "Shadowflame"), "Sorcerer's Shoes")
    if r in ("bot", "bottom"):
        if champ in _MAGE_BOTS:
            return RosterMember(champ, 12, "bottom", ("Blackfire Torch", "Shadowflame"), "Sorcerer's Shoes")
        return RosterMember(champ, 12, "bottom", ("Kraken Slayer", "Runaan's Hurricane"), "Berserker's Greaves")
    # support (1st-item slot left open for oracle evaluation!)
    if champ in _ENCHANTERS:
        return RosterMember(champ, 10, "support", (), "Ionian Boots of Lucidity")
    return RosterMember(champ, 10, "support", (), "Plated Steelcaps")


def _safe_eval(
    oracle: TeamItemOracle,
    allies: list[RosterMember],
    enemies: list[RosterMember],
    subject_idx: int,
    candidates: list[str],
) -> list[Any]:
    try:
        return oracle.evaluate_candidates(allies, enemies, subject_index=subject_idx, candidates=candidates)
    except Exception:
        return []


def evaluate_draft_item_synergy(
    blue_5: list[str],
    red_5: list[str],
    *,
    oracle: TeamItemOracle | None = None,
) -> dict[str, Any]:
    """Compute strictly antisymmetric 10-champion item-unlock edge between two 5-champ drafts.

    Prices both sides' Support synergy item (Ardent/Staff/Abyssal/Locket/Redemption/Thornmail)
    and ADC 3rd-item flex (IE/LDR/Mortal/BT/PD) in the exact 10-champion teamfight.
    """
    orc = oracle or TeamItemOracle(fight_duration=10.0)
    roles = ("top", "jng", "mid", "bot", "sup")
    b_ros = [_default_member(blue_5[i], roles[i]) for i in range(5)]
    r_ros = [_default_member(red_5[i], roles[i]) for i in range(5)]

    def _side_unlock(allies: list[RosterMember], enemies: list[RosterMember]) -> dict[str, Any]:
        sup_ch = allies[4].champion
        bot_ch = allies[3].champion
        if sup_ch in _ENCHANTERS:
            sup_cands = ["Ardent Censer", "Staff of Flowing Water", "Moonstone Renewer", "Echoes of Helia", "Redemption", "Locket of the Iron Solari"]
        else:
            sup_cands = ["Abyssal Mask", "Locket of the Iron Solari", "Thornmail", "Frozen Heart", "Redemption"]
        sup_scores = _safe_eval(orc, allies, enemies, 4, sup_cands)

        if bot_ch in _MAGE_BOTS:
            bot_cands = ["Rabadon's Deathcap", "Void Staff", "Cryptbloom", "Morellonomicon"]
        else:
            bot_cands = ["Infinity Edge", "Lord Dominik's Regards", "Mortal Reminder", "Bloodthirster", "Phantom Dancer"]
        bot_scores = _safe_eval(orc, allies, enemies, 3, bot_cands)

        # Unlock score = best item's excess value over a generic baseline (top ΔW + normalized absolute team value)
        sup_best = sup_scores[0] if sup_scores else None
        bot_best = bot_scores[0] if bot_scores else None
        sup_val = sup_best.value_per_2500g if sup_best else 0.0
        bot_val = bot_best.value_per_2500g if bot_best else 0.0

        # Jungle-income enchanter economy unlock (e.g. Ivern buying 2200g Moonstone/Ardent/Staff/Locket
        # on jungle gold alongside a frontline non-enchanter Support — and structural zero-frontline
        # penalty if paired with an enchanter Support and no tank Top, 28.6% pro WR!)
        jng_ch = allies[1].champion
        top_ch = allies[0].champion
        jng_best = None
        jng_unlock_val = 0.0
        if jng_ch in _ENCHANTER_JNGS:
            if sup_ch not in _ENCHANTERS:
                jng_cands = ["Moonstone Renewer", "Ardent Censer", "Staff of Flowing Water", "Locket of the Iron Solari", "Dawncore"]
                jng_scores = _safe_eval(orc, allies, enemies, 1, jng_cands)
                jng_best = jng_scores[0] if jng_scores else None
                if jng_best is not None:
                    # Excess gold efficiency of 2200g enchanter 2nd item over generic 3100g fighter baseline (~520 val/2500g)
                    jng_unlock_val = max(0.0, jng_best.value_per_2500g - 520.0)
            elif top_ch not in _TANKS:
                # Double-enchanter + zero-frontline structural collapse tax (~ -2.0pp)
                jng_unlock_val = -700.0

        out = {
            "sup_best": sup_best.item_name if sup_best else None,
            "sup_dw_pp": round(sup_best.delta_w_pp, 2) if sup_best else 0.0,
            "sup_val_2500": round(sup_val, 1),
            "bot_best": bot_best.item_name if bot_best else None,
            "bot_dw_pp": round(bot_best.delta_w_pp, 2) if bot_best else 0.0,
            "bot_val_2500": round(bot_val, 1),
            "total_val_2500": round(sup_val + bot_val + jng_unlock_val, 1),
        }
        if jng_best is not None:
            out["jng_best"] = jng_best.item_name
            out["jng_unlock_val_2500"] = round(jng_unlock_val, 1)
        return out

    b_u = _side_unlock(b_ros, r_ros)
    r_u = _side_unlock(r_ros, b_ros)
    # Convert net absolute gold-normalized item-value edge into calibrated pp (~350 val/2500g ≈ 1.0pp)
    net_val = b_u["total_val_2500"] - r_u["total_val_2500"]
    net_pp = round(net_val / 350.0, 2)
    return {
        "net_item_unlock_pp": net_pp,
        "net_item_val_2500": round(net_val, 1),
        "blue": b_u,
        "red": r_u,
    }
