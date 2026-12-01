"""Singleton artifact loader & curated presets for Parline (Pure First-Principles Physics Engine)."""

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
    {
        "id": "triple_ap_tax",
        "label": "Topside 3-AP Tax · Merc Treads Trap",
        "subtitle": "Gwen/Zyra/Orianna 3-AP topside taxed by adaptive Mercs & Kaenic MR stacking",
        "blue_team": "3-AP Topside",
        "red_team": "Balanced Dive",
        "blue": ["Gwen", "Zyra", "Orianna", "Jhin", "Nautilus"],
        "red": ["K'Sante", "Vi", "Tristana", "Kai'Sa", "Rell"],
    },
]


class ParlineStore:
    """Holds all loaded analytical engines & read-only pro validation datasets in memory."""

    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self.data_dir = Path(data_dir)
        # 100% Zero-Outcome First-Principles Physics Engine (core of Draft Lab, Atlas & Fearless!)
        self.physics = PurePhysicsEngine(self.data_dir)
        # Keep ScalingParEngine loaded strictly for champion vocabulary / role pool compatibility in Co-Pilot
        self.scaling = ScalingParEngine.load(self.data_dir / "scaling_par_v1.json")
        self.meta_snapshot: dict[str, Any] = json.loads(
            (self.data_dir / "meta_state_latest.json").read_text(encoding="utf-8")
        )
        # Empirical pro scouting tables (Team DNA & Player POE — scouting pro teams/players, NOT draft outcomes!)
        self.team_dna_raw: dict[str, Any] = json.loads(
            (self.data_dir / "team_dna_2026.json").read_text(encoding="utf-8")
        )
        self.player_poe_raw: dict[str, Any] = json.loads(
            (self.data_dir / "player_poe_latest.json").read_text(encoding="utf-8")
        )
        # Read-only Large-n Pro Validation datasets (NEVER fed into physics engine!)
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

        self.champions: list[str] = sorted(self.physics.champions)
        self.role_champions: dict[str, list[str]] = {
            r: list(self.copilot.deep_role_pools[r]) for r in ROLE_ORDER
        }

    def champion_dossier(self, champion: str, role: str | None = None) -> dict[str, Any]:
        """100% Pure-Physics Champion Dossier + optional read-only large-n Pro Reality Check."""
        if champion not in self.physics.id_of:
            raise KeyError(f"Unknown champion: {champion}")

        # Discover played roles from pro roster pool (for role selector UI only)
        slot_entries: list[tuple[str, dict[str, Any]]] = []
        for r in ROLE_ORDER:
            info = self.meta_snapshot.get("slots", {}).get(f"{champion}|{r}")
            if info:
                slot_entries.append((r, info))
        slot_entries.sort(key=lambda kv: float(kv[1].get("n_all", 0.0)), reverse=True)
        chosen_role = role if (role in ROLE_ORDER) else (slot_entries[0][0] if slot_entries else "mid")

        role_opps = self.copilot.deep_role_pools[chosen_role][:28] or self.champions[:28]
        partner_pools = {r: self.copilot.role_pools[r][:18] for r in ROLE_ORDER if r != chosen_role}

        phys = self.physics.evaluate_champion_dossier(
            champion,
            chosen_role,
            role_opponents=role_opps,
            partner_pools=partner_pools,
        )

        # Format 10m -> 40m standalone pure-physics curve
        curve = []
        for t in (10, 15, 20, 25, 30, 35, 40):
            key = f"{t}m"
            curve.append({
                "minute": t,
                "even_win_pct": phys["even_win_curve"][key],
                "par_gold": phys["gold_par_curve"][key],
            })

        # Read-only Large-n Pro Reality Check (strictly validation benchmark — NEVER fed into model!)
        raw_atlas = self.atlas_stats_raw.get("slots", {}).get(f"{champion}|{chosen_role}")
        pro_validation = raw_atlas if (raw_atlas and int(raw_atlas.get("n_games", 0)) >= 80) else None

        return {
            "champion": champion,
            "role": chosen_role,
            "played_roles": [r for r, _ in slot_entries] or [chosen_role],
            "engine_mode": "pure_physics",
            "curve_shape": phys["curve_shape"],
            "par_25m": phys["par_25m"],
            "kit_profile": phys["kit_profile"],
            "scaling_curve": curve,
            "best_matchups": phys["best_matchups"],
            "worst_matchups": phys["worst_matchups"],
            "best_synergies": phys["best_synergies"],
            "worst_synergies": phys["worst_synergies"],
            "pro_validation": pro_validation,
        }


@lru_cache(maxsize=1)
def get_store() -> ParlineStore:
    return ParlineStore()
