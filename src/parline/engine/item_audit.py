"""Pro Itemization Blunder Auditor & Item-Spike Power Clock Engine.

Powered directly by ``TeamItemOracle`` and ``league-combat-calculator``:
  1. Pro Item-Blunder Audit: evaluates real completed items from live GRID pro games against
     each role's situational candidate pool in the exact 10-champion fight, quantifying exact
     win-probability left on the table (``blunder_pp``) by role, item slot, and league.
  2. Item-Spike Power Clocks: evaluates exact 5v5 combat power across component vs completed-item
     milestones (0.5 -> 1.0 -> 1.5 -> 2.0 -> 2.5 -> 3.0 items), pricing exact 90-second completion
     windows (e.g., Blue completes 2-item or 3-item IE/Abyssal/Void spike while Red sits on components).
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from parline.roles import ROLE_ORDER
from parline.engine.closed_loop import (
    _AD_MIDS,
    _AP_JNGS,
    _AP_TOPS,
    _ENCHANTERS,
    _MAGE_BOTS,
    _TANKS,
)
from parline.engine.item_oracle import (
    RosterMember,
    TeamItemOracle,
    _eval_member_vs_enemies,
    _resolve_profile,
)

# Role-specific situational combat flex candidate pools (canonical calculator names).
# Unmodeled non-stat actives (Guardian Angel revive, Zhonya's stasis, Banshee's spellshield,
# Mikael's CC cleanse) are intentionally excluded: static combat math cannot price their actives
# and pro GA/Zhonya's purchases carry heavy win-more bounty-protection selection bias (59% raw WR).
_ADC_FLEX = (
    "Infinity Edge", "Lord Dominik's Regards", "Mortal Reminder",
    "Bloodthirster", "Rapid Firecannon", "Phantom Dancer", "The Collector",
    "Runaan's Hurricane", "Navori Flickerblade", "Immortal Shieldbow", "Yun Tal Wildarrows",
)
_MAGE_FLEX = (
    "Rabadon's Deathcap", "Void Staff", "Cryptbloom", "Shadowflame",
    "Morellonomicon", "Liandry's Torment", "Horizon Focus", "Cosmic Drive", "Stormsurge",
)
_ENCHANTER_FLEX = (
    "Ardent Censer", "Staff of Flowing Water", "Moonstone Renewer",
    "Redemption", "Locket of the Iron Solari", "Echoes of Helia",
)
_TANK_SUP_FLEX = (
    "Locket of the Iron Solari", "Abyssal Mask", "Thornmail", "Frozen Heart",
    "Redemption", "Knight's Vow", "Zeke's Convergence", "Randuin's Omen",
)
_TANK_FRONT_FLEX = (
    "Thornmail", "Frozen Heart", "Randuin's Omen", "Kaenic Rookern",
    "Force of Nature", "Jak'Sho, The Protean", "Abyssal Mask", "Spirit Visage", "Dead Man's Plate",
)
_BRUISER_FLEX = (
    "Sterak's Gage", "Black Cleaver", "Death's Dance", "Maw of Malmortius",
    "Sundered Sky", "Spear of Shojin", "Chempunk Chainsword", "Edge of Night",
)

_ALL_POOLS = (
    ("adc_flex", set(_ADC_FLEX), list(_ADC_FLEX)),
    ("mage_flex", set(_MAGE_FLEX), list(_MAGE_FLEX)),
    ("enchanter_flex", set(_ENCHANTER_FLEX), list(_ENCHANTER_FLEX)),
    ("tank_sup_flex", set(_TANK_SUP_FLEX), list(_TANK_SUP_FLEX)),
    ("tank_front_flex", set(_TANK_FRONT_FLEX), list(_TANK_FRONT_FLEX)),
    ("bruiser_flex", set(_BRUISER_FLEX), list(_BRUISER_FLEX)),
)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


class ProItemAuditor:
    """Audits real pro inventories for causal item blunders & computes item-spike power clocks."""

    def __init__(self, *, fight_duration: float = 10.0):
        self.oracle = TeamItemOracle(fight_duration=fight_duration)
        self.fight_duration = float(fight_duration)

    def audit_pro_game(
        self,
        blue_roster: Sequence[RosterMember],
        red_roster: Sequence[RosterMember],
        *,
        blue_won: bool,
        meta: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Audit every situational flex item purchased across all 10 players in one pro game."""
        decisions: list[dict[str, Any]] = []
        meta_base = dict(meta or {})

        for side_lbl, allies, enemies, side_won in (
            ("blue", list(blue_roster), list(red_roster), blue_won),
            ("red", list(red_roster), list(blue_roster), not blue_won),
        ):
            for idx_p, m in enumerate(allies):
                # Find the player's situational flex item matching their role archetype
                role_l = m.role.lower()
                if role_l in ("bot", "bottom"):
                    pool_tag, pool_set, pool_list = (
                        ("mage_flex", set(_MAGE_FLEX), list(_MAGE_FLEX))
                        if m.champion in _MAGE_BOTS
                        else ("adc_flex", set(_ADC_FLEX), list(_ADC_FLEX))
                    )
                elif role_l == "sup" or role_l == "support":
                    pool_tag, pool_set, pool_list = (
                        ("enchanter_flex", set(_ENCHANTER_FLEX), list(_ENCHANTER_FLEX))
                        if m.champion in _ENCHANTERS
                        else ("tank_sup_flex", set(_TANK_SUP_FLEX), list(_TANK_SUP_FLEX))
                    )
                elif role_l == "mid":
                    pool_tag, pool_set, pool_list = (
                        ("bruiser_flex", set(_BRUISER_FLEX), list(_BRUISER_FLEX))
                        if m.champion in _AD_MIDS
                        else ("mage_flex", set(_MAGE_FLEX), list(_MAGE_FLEX))
                    )
                else:
                    # Top / Jng
                    if m.champion in _TANKS:
                        pool_tag, pool_set, pool_list = ("tank_front_flex", set(_TANK_FRONT_FLEX), list(_TANK_FRONT_FLEX))
                    elif (role_l == "top" and m.champion in _AP_TOPS) or (role_l in ("jng", "jungle") and m.champion in _AP_JNGS):
                        pool_tag, pool_set, pool_list = ("mage_flex", set(_MAGE_FLEX), list(_MAGE_FLEX))
                    else:
                        pool_tag, pool_set, pool_list = ("bruiser_flex", set(_BRUISER_FLEX), list(_BRUISER_FLEX))

                # Pick the LAST purchased item in this player's inventory belonging to their flex pool
                matching = [it for it in m.items if it in pool_set]
                if not matching:
                    continue
                actual_item = matching[-1]
                # Remove that single flex item from the player's base inventory and evaluate counterfactuals!
                base_items = list(m.items)
                base_items.remove(actual_item)
                m_base = RosterMember(m.champion, m.level, m.role, tuple(base_items), m.boots)
                allies_cf = list(allies)
                allies_cf[idx_p] = m_base

                # Candidates = pool items not already in base_items (always include actual_item!)
                cands = [it for it in pool_list if it not in base_items]
                if actual_item not in cands:
                    cands.append(actual_item)
                # Keep top 7 representative items including actual_item for fast audit
                if len(cands) > 7:
                    cands = [actual_item] + [c for c in cands if c != actual_item][:6]

                try:
                    scores = self.oracle.evaluate_candidates(allies_cf, enemies, subject_index=idx_p, candidates=cands)
                except Exception:
                    continue
                if len(scores) < 3:
                    continue

                rank_map = {s.item_name: (ri + 1, s) for ri, s in enumerate(scores)}
                if actual_item not in rank_map:
                    continue
                act_rank, act_sc = rank_map[actual_item]
                best_sc = scores[0]
                blunder_pp = max(0.0, float(best_sc.delta_w_pp - act_sc.delta_w_pp))
                decisions.append({
                    **meta_base,
                    "side": side_lbl,
                    "role": role_l,
                    "pool": pool_tag,
                    "champion": m.champion,
                    "actual_item": actual_item,
                    "best_item": best_sc.item_name,
                    "oracle_rank": act_rank,
                    "n_cands": len(scores),
                    "actual_dw_pp": round(float(act_sc.delta_w_pp), 2),
                    "best_dw_pp": round(float(best_sc.delta_w_pp), 2),
                    "blunder_pp": round(blunder_pp, 2),
                    "actual_val2500": round(float(act_sc.value_per_2500g), 1),
                    "best_val2500": round(float(best_sc.value_per_2500g), 1),
                    "won": bool(side_won),
                })
        return decisions

    def compute_item_spike_clocks(
        self,
        blue_5: Sequence[str],
        red_5: Sequence[str],
    ) -> dict[str, Any]:
        """Compute exact 5v5 combat power across 0.5 -> 1 -> 1.5 -> 2 -> 2.5 -> 3 item milestones
        AND asymmetric item-completion spike windows (e.g. Blue hits 2.0 items vs Red at 1.5 items!).
        """
        def _build_stage(ch: str, role: str, stage: str, *, lvl_stage: str | None = None) -> RosterMember:
            # Stage -> (level, item_tuple, boots); lvl_stage lets asymmetric completion windows hold levels EQUAL!
            lvl_map = {"0.5": 7, "1.0": 9, "1.5": 11, "2.0": 12, "2.5": 14, "3.0": 15}
            lvl = lvl_map[lvl_stage or stage]
            if role == "sup":
                lvl = max(6, lvl - 2)
            # Archetype progression: component -> 1-item -> 1.5 -> 2-item -> 2.5 -> 3-item
            if role == "bot" and ch not in _MAGE_BOTS:
                prog = {
                    "0.5": (("Noonquiver", "B. F. Sword"), "Boots"),
                    "1.0": (("Kraken Slayer",), "Berserker's Greaves"),
                    "1.5": (("Kraken Slayer", "Zeal", "Pickaxe"), "Berserker's Greaves"),
                    "2.0": (("Kraken Slayer", "Runaan's Hurricane"), "Berserker's Greaves"),
                    "2.5": (("Kraken Slayer", "Runaan's Hurricane", "B. F. Sword", "Cloak of Agility"), "Berserker's Greaves"),
                    "3.0": (("Kraken Slayer", "Runaan's Hurricane", "Infinity Edge"), "Berserker's Greaves"),
                }
            elif role == "sup" and ch in _ENCHANTERS:
                prog = {
                    "0.5": (("Forbidden Idol", "Bandleglass Mirror"), "Boots"),
                    "1.0": (("Redemption",), "Ionian Boots of Lucidity"),
                    "1.5": (("Redemption", "Forbidden Idol"), "Ionian Boots of Lucidity"),
                    "2.0": (("Redemption", "Ardent Censer"), "Ionian Boots of Lucidity"),
                    "2.5": (("Redemption", "Ardent Censer", "Amplifying Tome"), "Ionian Boots of Lucidity"),
                    "3.0": (("Redemption", "Ardent Censer", "Staff of Flowing Water"), "Ionian Boots of Lucidity"),
                }
            elif role == "sup" or ch in _TANKS:
                prog = {
                    "0.5": (("Bami's Cinder", "Cloth Armor"), "Boots"),
                    "1.0": (("Sunfire Aegis",), "Plated Steelcaps"),
                    "1.5": (("Sunfire Aegis", "Bramble Vest", "Negatron Cloak"), "Plated Steelcaps"),
                    "2.0": (("Sunfire Aegis", "Abyssal Mask"), "Plated Steelcaps"),
                    "2.5": (("Sunfire Aegis", "Abyssal Mask", "Warden's Mail"), "Plated Steelcaps"),
                    "3.0": (("Sunfire Aegis", "Abyssal Mask", "Thornmail"), "Plated Steelcaps"),
                }
            elif (role == "mid" and ch not in _AD_MIDS) or (role == "top" and ch in _AP_TOPS) or (role == "jng" and ch in _AP_JNGS) or (role == "bot" and ch in _MAGE_BOTS):
                prog = {
                    "0.5": (("Lost Chapter", "Amplifying Tome"), "Boots"),
                    "1.0": (("Blackfire Torch",), "Sorcerer's Shoes"),
                    "1.5": (("Blackfire Torch", "Hextech Alternator", "Needlessly Large Rod"), "Sorcerer's Shoes"),
                    "2.0": (("Blackfire Torch", "Shadowflame"), "Sorcerer's Shoes"),
                    "2.5": (("Blackfire Torch", "Shadowflame", "Needlessly Large Rod", "Blighting Jewel"), "Sorcerer's Shoes"),
                    "3.0": (("Blackfire Torch", "Shadowflame", "Rabadon's Deathcap"), "Sorcerer's Shoes"),
                }
            else:
                prog = {
                    "0.5": (("Phage", "Sheen"), "Boots"),
                    "1.0": (("Trinity Force",), "Plated Steelcaps"),
                    "1.5": (("Trinity Force", "Caulfield's Warhammer", "Ruby Crystal"), "Plated Steelcaps"),
                    "2.0": (("Trinity Force", "Sundered Sky"), "Plated Steelcaps"),
                    "2.5": (("Trinity Force", "Sundered Sky", "Tunneler", "Pickaxe"), "Plated Steelcaps"),
                    "3.0": (("Trinity Force", "Sundered Sky", "Sterak's Gage"), "Plated Steelcaps"),
                }
            items, boots = prog[stage]
            return RosterMember(ch, lvl, "bottom" if role == "bot" else ("jungle" if role == "jng" else ("support" if role == "sup" else role)), items, boots)

        def _eval_pair(b_stage: str, r_stage: str, *, shared_lvl_stage: str | None = None) -> dict[str, float]:
            b_ros = [_build_stage(blue_5[i], ROLE_ORDER[i], b_stage, lvl_stage=shared_lvl_stage) for i in range(5)]
            r_ros = [_build_stage(red_5[i], ROLE_ORDER[i], r_stage, lvl_stage=shared_lvl_stage) for i in range(5)]
            b_prof = [_resolve_profile(m) for m in b_ros]
            r_prof = [_resolve_profile(m) for m in r_ros]
            b_ev = [_eval_member_vs_enemies(m, r_prof, fight_duration=self.fight_duration) for m in b_ros]
            r_ev = [_eval_member_vs_enemies(m, b_prof, fight_duration=self.fight_duration) for m in r_ros]
            b_dmg = sum(e["total_damage"] for e in b_ev)
            r_dmg = sum(e["total_damage"] for e in r_ev)
            b_hp = sum(p["health"] for p in b_prof) + sum(e["self_healing"] for e in b_ev)
            r_hp = sum(p["health"] for p in r_prof) + sum(e["self_healing"] for e in r_ev)
            # Symmetric Lanchester kill-rate ratio
            b_rate = b_dmg / max(1.0, r_hp)
            r_rate = r_dmg / max(1.0, b_hp)
            log_edge = math.log(max(1e-6, b_rate) / max(1e-6, r_rate))
            return {
                "blue_dps_ratio_pct": round((b_rate / max(1e-6, r_rate) - 1.0) * 100.0, 1),
                "blue_fight_win_pct": round(_sigmoid(log_edge * 1.6) * 100.0, 1),
                "blue_total_dmg": round(b_dmg, 0),
                "red_total_dmg": round(r_dmg, 0),
            }

        even_curve = {}
        for st in ("0.5", "1.0", "1.5", "2.0", "2.5", "3.0"):
            even_curve[st] = _eval_pair(st, st)

        # Asymmetric EQUAL-LEVEL item-completion spike windows (90s recall window: completed item vs components at identical level!)
        spike_windows = {
            "blue_1item_vs_red_0.5": _eval_pair("1.0", "0.5", shared_lvl_stage="1.0"),
            "blue_2item_vs_red_1.5": _eval_pair("2.0", "1.5", shared_lvl_stage="2.0"),
            "blue_3item_vs_red_2.5": _eval_pair("3.0", "2.5", shared_lvl_stage="3.0"),
            "red_1item_vs_blue_0.5": _eval_pair("0.5", "1.0", shared_lvl_stage="1.0"),
            "red_2item_vs_blue_1.5": _eval_pair("1.5", "2.0", shared_lvl_stage="2.0"),
            "red_3item_vs_blue_2.5": _eval_pair("2.5", "3.0", shared_lvl_stage="3.0"),
        }
        return {
            "blue": list(blue_5),
            "red": list(red_5),
            "even_item_curve": even_curve,
            "asymmetric_spike_windows": spike_windows,
        }
