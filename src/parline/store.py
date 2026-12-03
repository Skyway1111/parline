"""Singleton artifact loader & analytical services for Parline v2 (Pure First-Principles Physics)."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from parline.engine import (
    DraftCoPilot,
    FearlessBo5Solver,
    ProItemAuditor,
    ScalingParEngine,
    TeamItemOracle,
    calculator_available,
)
from parline.engine.draft_analysis_board import DraftAnalysisBoard
from parline.physics import PurePhysicsEngine
from parline.roles import ROLE_ORDER

DEFAULT_DATA_DIR = Path(
    os.environ.get("PARLINE_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))
)

PRESET_MATCHUPS: list[dict[str, Any]] = [
    {
        "id": "worlds26_g4",
        "label": "Worlds 2026 Finals G4 · Gen.G vs BLG",
        "subtitle": "Gwen/Nocturne/TF/Yunara/Neeko vs Aurora/Pantheon/Akali/Xayah/Lulu",
        "blue_team": "Gen.G",
        "red_team": "BLG",
        "blue": ["Gwen", "Nocturne", "Twisted Fate", "Yunara", "Neeko"],
        "red": ["Aurora", "Pantheon", "Akali", "Xayah", "Lulu"],
    },
    {
        "id": "ivern_g4_lee",
        "label": "Fearless G4 Pocket · Ivern vs Lee Sin",
        "subtitle": "2,250g enchanter-jungle economy + Daisy/Leona frontline vs Lee Sin dive",
        "blue_team": "Ivern Comp",
        "red_team": "Lee Sin Dive",
        "blue": ["Rumble", "Ivern", "Smolder", "Jinx", "Leona"],
        "red": ["Camille", "Lee Sin", "Ryze", "Ashe", "Thresh"],
    },
    {
        "id": "four_ad_vs_tanks",
        "label": "Damage Tax · 4-AD vs Double-Tank AP",
        "subtitle": "Early 4-AD lane tempo vs Ornn/Maokai/Rell adaptive Steelcaps & Armor scaling",
        "blue_team": "4-AD Comp",
        "red_team": "Double-Tank AP",
        "blue": ["Jax", "Viego", "Yone", "Caitlyn", "Braum"],
        "red": ["Ornn", "Maokai", "Orianna", "Jinx", "Rell"],
    },
    {
        "id": "hypercarry_vs_dive",
        "label": "Scaling Clock · Jinx/Lulu vs Dive",
        "subtitle": "Front-to-back hypercarry + enchanter triage vs Ambessa/Skarner/Azir/Kai'Sa dive",
        "blue_team": "Jinx Scaling",
        "red_team": "Hard Dive",
        "blue": ["Gnar", "Xin Zhao", "Taliyah", "Jinx", "Lulu"],
        "red": ["Ambessa", "Skarner", "Azir", "Kai'Sa", "Nautilus"],
    },
]


class ParlineStore:
    """Holds all loaded v2 analytical engines, 2026 Tier-1 pro games & champion datasets in memory."""

    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self.data_dir = Path(data_dir)
        self.physics = PurePhysicsEngine(self.data_dir)
        self.scaling = ScalingParEngine.load(self.data_dir / "scaling_par_v1.json")
        self.meta_snapshot: dict[str, Any] = json.loads(
            (self.data_dir / "meta_state_latest.json").read_text(encoding="utf-8")
        )
        self.team_dna_raw: dict[str, Any] = json.loads(
            (self.data_dir / "team_dna_2026.json").read_text(encoding="utf-8")
        )
        self.player_poe_raw: dict[str, Any] = json.loads(
            (self.data_dir / "player_poe_latest.json").read_text(encoding="utf-8")
        )
        atlas_path = self.data_dir / "champion_atlas_stats.json"
        self.atlas_stats_raw: dict[str, Any] = (
            json.loads(atlas_path.read_text(encoding="utf-8"))
            if atlas_path.exists()
            else {"slots": {}, "role_averages": {}}
        )
        val_path = self.data_dir / "physics_validation_report.json"
        self.validation_report: dict[str, Any] = (
            json.loads(val_path.read_text(encoding="utf-8"))
            if val_path.exists()
            else {}
        )
        assets_path = self.data_dir / "assets_manifest.json"
        self.assets_manifest: dict[str, Any] = (
            json.loads(assets_path.read_text(encoding="utf-8"))
            if assets_path.exists()
            else {"champions": {}, "items": {}, "teams": {}}
        )

        # Raw first-principles combat calculator specs for Champion Dossier
        calc_path = self.data_dir / "calc_physics_v2.json"
        self.calc_raw: dict[str, dict[str, Any]] = (
            json.loads(calc_path.read_text(encoding="utf-8")).get("champions", {})
            if calc_path.exists()
            else {}
        )

        # 2026 Tier-1 Pro Games Index
        games_path = self.data_dir / "tier1_games_2026.json"
        if games_path.exists():
            g_raw = json.loads(games_path.read_text(encoding="utf-8"))
            self.tier1_games: list[dict[str, Any]] = g_raw.get("games", [])
            self.tier1_leagues: list[str] = g_raw.get("leagues", [])
            self.tier1_patches: list[str] = g_raw.get("patches", [])
        else:
            self.tier1_games = []
            self.tier1_leagues = []
            self.tier1_patches = []
        self.tier1_games_by_id: dict[str, dict[str, Any]] = {
            g["game_id"]: g for g in self.tier1_games
        }

        # Champion v2 Stats Index (deconfounded 2026 + 2024-2026, pilots, matchups, recent games)
        cv2_path = self.data_dir / "champion_v2_stats.json"
        if cv2_path.exists():
            cv2_raw = json.loads(cv2_path.read_text(encoding="utf-8"))
            self.champ_v2_directory: list[dict[str, Any]] = cv2_raw.get("directory", [])
            self.champ_v2_slots: dict[str, dict[str, Any]] = cv2_raw.get("slots", {})
        else:
            self.champ_v2_directory = []
            self.champ_v2_slots = {}

        self.calc_ready = calculator_available()
        self.item_oracle = TeamItemOracle(fight_duration=10.0) if self.calc_ready else None
        self.item_auditor = ProItemAuditor(fight_duration=10.0) if self.calc_ready else None

        self.copilot = DraftCoPilot(
            self.scaling,
            physics_engine=self.physics,
            meta_snapshot=self.meta_snapshot,
            item_oracle=self.item_oracle,
        )
        self.fearless = FearlessBo5Solver(self.copilot, meta_snapshot=self.meta_snapshot)
        self.board = DraftAnalysisBoard(
            self.physics,
            self.copilot.role_pools,
            self.copilot.deep_role_pools,
        )

        self.champions: list[str] = sorted(self.physics.champions)
        self.role_champions: dict[str, list[str]] = {
            r: list(self.copilot.deep_role_pools[r]) for r in ROLE_ORDER
        }

    def champion_dossier(self, champion: str, role: str | None = None) -> dict[str, Any]:
        """Complete v2 Champion Analysis: pure kit physics + calculator curves + 2026 pro reality + pilots + games."""
        if champion not in self.physics.id_of:
            raise KeyError(f"Unknown champion: {champion}")

        # Discover played roles from v2 stats (fallback to meta_snapshot)
        role_counts: list[tuple[str, float]] = []
        for r in ROLE_ORDER:
            sv2 = self.champ_v2_slots.get(f"{champion}|{r}")
            if sv2 and sv2.get("pro_all", {}).get("n", 0) > 0:
                role_counts.append((r, float(sv2["pro_all"]["n"])))
            else:
                ms = self.meta_snapshot.get("slots", {}).get(f"{champion}|{r}")
                if ms:
                    role_counts.append((r, float(ms.get("n_all", 0.0))))
        role_counts.sort(key=lambda kv: kv[1], reverse=True)
        played_roles = [r for r, _ in role_counts] or ["mid"]
        chosen_role = role if (role in ROLE_ORDER) else played_roles[0]

        role_opps = self.copilot.deep_role_pools[chosen_role][:28] or self.champions[:28]
        partner_pools = {r: self.copilot.role_pools[r][:18] for r in ROLE_ORDER if r != chosen_role}

        phys = self.physics.evaluate_champion_dossier(
            champion,
            chosen_role,
            role_opponents=role_opps,
            partner_pools=partner_pools,
        )

        curve = [
            {
                "minute": t,
                "even_win_pct": phys["even_win_curve"][f"{t}m"],
                "par_gold": phys["gold_par_curve"][f"{t}m"],
                "role_par_gold": phys["role_par_curve"][f"{t}m"],
            }
            for t in (10, 15, 20, 25, 30, 35, 40)
        ]

        # Attach rich raw combat calculator specs (zero empirical data!)
        raw_c = self.calc_raw.get(champion, {})
        calc_specs = {
            "archetype": raw_c.get("archetype", "unknown"),
            "base_stats": {
                "hp": raw_c.get("hp_base", 0),
                "hp_pl": raw_c.get("hp_pl", 0),
                "ar": raw_c.get("ar_base", 0),
                "ar_pl": raw_c.get("ar_pl", 0),
                "mr": raw_c.get("mr_base", 0),
                "mr_pl": raw_c.get("mr_pl", 0),
                "ad": raw_c.get("ad_base", 0),
                "ad_pl": raw_c.get("ad_pl", 0),
                "as": raw_c.get("as_base", 0),
                "as_pl": raw_c.get("as_pl", 0),
                "ms": raw_c.get("ms_base", 0),
                "manaless": bool(raw_c.get("manaless", 0) > 0.5),
            },
            "ranges": {
                "attack": int(round(raw_c.get("true_atk_rng", 0))),
                "steroid": int(round(raw_c.get("steroid_rng", 0))),
                "spell_med": int(round(raw_c.get("med_spell_rng", 0))),
                "spell_max": int(round(raw_c.get("max_spell_rng", 0))),
                "combat": int(round(raw_c.get("combat_rng", 0))),
            },
            "combat_stages": [
                {
                    "stage": "Lv 3",
                    "dmg_sq": round(raw_c.get("lv3_dmg8s", 0)),
                    "dmg_tk": round(raw_c.get("lv3_dmg8s", 0) * 0.65),
                    "burst": round(raw_c.get("lv3_burst3s", 0)),
                    "hp": round(raw_c.get("lv3_hp", 0)),
                    "ar": round(raw_c.get("lv3_ar", 0)),
                    "mr": round(raw_c.get("lv3_mr", 0)),
                    "heal": round(raw_c.get("lv3_heal", 0)),
                },
                {
                    "stage": "Lv 6",
                    "dmg_sq": round(raw_c.get("lv6_dmg10s", 0)),
                    "dmg_tk": round(raw_c.get("lv6_dmg10s", 0) * 0.65),
                    "burst": round(raw_c.get("lv6_burst35s", 0)),
                    "hp": round(raw_c.get("lv6_hp", 0)),
                    "ar": round(raw_c.get("lv6_ar", 0)),
                    "mr": round(raw_c.get("lv6_mr", 0)),
                    "heal": round(raw_c.get("lv6_heal", 0)),
                },
                {
                    "stage": "1 Item",
                    "dmg_sq": round(raw_c.get("k1_dmg_sq", 0)),
                    "dmg_tk": round(raw_c.get("k1_dmg_tk", 0)),
                    "burst": None,
                    "hp": round(raw_c.get("k1_hp", 0)),
                    "ar": round(raw_c.get("k1_ar", 0)),
                    "mr": round(raw_c.get("k1_mr", 0)),
                    "heal": round(raw_c.get("k1_heal", 0)),
                },
                {
                    "stage": "2 Items",
                    "dmg_sq": round(raw_c.get("k2_dmg_sq", 0)),
                    "dmg_tk": round(raw_c.get("k2_dmg_tk", 0)),
                    "burst": None,
                    "hp": round(raw_c.get("k2_hp", 0)),
                    "ar": round(raw_c.get("k2_ar", 0)),
                    "mr": round(raw_c.get("k2_mr", 0)),
                    "heal": round(raw_c.get("k2_heal", 0)),
                },
                {
                    "stage": "3 Items",
                    "dmg_sq": round(raw_c.get("k3_dmg_sq", 0)),
                    "dmg_tk": round(raw_c.get("k3_dmg_tk", 0)),
                    "burst": None,
                    "hp": round(raw_c.get("k3_hp", 0)),
                    "ar": round(raw_c.get("k3_ar", 0)),
                    "mr": round(raw_c.get("k3_mr", 0)),
                    "heal": round(raw_c.get("k3_heal", 0)),
                },
                {
                    "stage": "4 Items",
                    "dmg_sq": round(raw_c.get("k4_dmg_sq", 0)),
                    "dmg_tk": round(raw_c.get("k4_dmg_tk", 0)),
                    "burst": None,
                    "hp": round(raw_c.get("k4_hp", 0)),
                    "ar": round(raw_c.get("k4_ar", 0)),
                    "mr": round(raw_c.get("k4_mr", 0)),
                    "heal": round(raw_c.get("k4_heal", 0)),
                },
            ],
            "scaling_ratios": {
                "gold_elast_dmg": round(float(raw_c.get("gold_elast_dmg", 0)), 2),
                "late_slope_2to4": round(float(raw_c.get("late_slope_2to4", 0)), 2),
                "early_to_late": round(float(raw_c.get("early_to_late", 0)), 2),
                "tank_shred_ratio": round(float(raw_c.get("tank_shred_ratio", 0)), 2),
                "burst_ratio_lv6": round(float(raw_c.get("burst_ratio_lv6", 0)), 2),
                "burst_ratio_k3": round(float(raw_c.get("burst_ratio_k3", 0)), 2),
                "lv6_ult_spike": round(float(raw_c.get("lv6_ult_spike", 0)), 2),
                "aa_frac_k3": round(float(raw_c.get("aa_frac_k3", 0)) * 100.0, 1),
                "waveclear": round(float(raw_c.get("waveclear", 0)), 2),
                "jg_clear_dps": round(float(raw_c.get("jg_clear_dps", 0)), 1),
            },
            "mechanics": [
                lbl
                for key, lbl in (
                    ("bin_aoe", "AoE"),
                    ("bin_piercing", "Piercing"),
                    ("bin_stops_first", "Bodyblockable"),
                    ("bin_zone", "Zone Control"),
                    ("bin_dash", "Dash"),
                    ("bin_teleport", "Blink/TP"),
                    ("bin_cc_immob", "Hard CC"),
                    ("bin_knockback", "Displacement"),
                    ("bin_attack_reset", "AA Reset"),
                    ("bin_shield", "Shield"),
                    ("bin_heal", "Heal"),
                    ("bin_untargetable", "Untargetable"),
                    ("bin_immune", "Invuln"),
                    ("bin_cc_immune", "CC Immune"),
                    ("bin_stealth", "Stealth"),
                    ("bin_pet", "Pet/Summon"),
                    ("bin_terrain", "Terrain"),
                    ("bin_dot", "DoT"),
                )
                if float(raw_c.get(key, 0)) >= 0.5
                or (key == "bin_zone" and float(self.physics.attr["af_def_zone"][self.physics.id_of[champion]]) >= 0.5)
            ],
        }

        # Attach v2 pro-reality stats, pro matchup pairs, 2026 Tier-1 pilots & recent games
        slot_v2 = self.champ_v2_slots.get(f"{champion}|{chosen_role}")
        pro_pairs_map = slot_v2.get("pro_matchups", {}) if slot_v2 else {}

        def _enrich_matchups(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out = []
            for m in rows:
                emp = pro_pairs_map.get(m["opponent"])
                out.append({
                    **m,
                    "pro_n": emp["n"] if emp else 0,
                    "pro_deconf_gd15": emp["deconf_gd15"] if emp else None,
                    "pro_deconf_wr_pp": emp["deconf_wr_pp"] if emp else None,
                })
            return out

        pro_matchups_sorted = sorted(
            [{"opponent": opp, **vals} for opp, vals in pro_pairs_map.items()],
            key=lambda x: -x["n"],
        )[:16]

        raw_atlas = self.atlas_stats_raw.get("slots", {}).get(f"{champion}|{chosen_role}")
        pro_validation = raw_atlas if (raw_atlas and int(raw_atlas.get("n_games", 0)) >= 80) else None

        return {
            "champion": champion,
            "role": chosen_role,
            "played_roles": played_roles,
            "engine_mode": "pure_physics_v2",
            "curve_shape": phys["curve_shape"],
            "par_25m": phys["par_25m"],
            "role_par_25m": phys["role_par_25m"],
            "kit_profile": phys["kit_profile"],
            "calc_specs": calc_specs,
            "scaling_curve": curve,
            "best_matchups": _enrich_matchups(phys["best_matchups"]),
            "worst_matchups": _enrich_matchups(phys["worst_matchups"]),
            "best_synergies": phys["best_synergies"],
            "worst_synergies": phys["worst_synergies"],
            "pro_validation": pro_validation,
            "v2_pro_stats": {
                "meta_tag": slot_v2.get("meta_tag") if slot_v2 else None,
                "bans_2026_t1": slot_v2.get("bans_2026_t1", 0) if slot_v2 else 0,
                "pro_2026": slot_v2.get("pro_2026") if slot_v2 else None,
                "pro_all": slot_v2.get("pro_all") if slot_v2 else None,
                "pro_matchups": pro_matchups_sorted,
                "top_pilots_2026": slot_v2.get("top_pilots_2026", []) if slot_v2 else [],
                "recent_games_2026": slot_v2.get("recent_games_2026", []) if slot_v2 else [],
            },
        }


@lru_cache(maxsize=1)
def get_store() -> ParlineStore:
    return ParlineStore()
