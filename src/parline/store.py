"""Singleton artifact loader & curated presets for Parline."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from parline.engine import (
    DraftCoPilot,
    FearlessBo5Solver,
    LaneCounterMatrix,
    ProItemAuditor,
    ScalingParEngine,
    SynergyTrioEngine,
    TeamItemOracle,
    calculator_available,
)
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
        "subtitle": "Jungle-income enchanter economy + Rumble/Smolder/Leona vs Lee Sin dive",
        "blue_team": "Ivern Comp",
        "red_team": "Lee Sin Dive",
        "blue": ["Rumble", "Ivern", "Smolder", "Jinx", "Leona"],
        "red": ["Camille", "Lee Sin", "Ryze", "Ashe", "Thresh"],
    },
    {
        "id": "four_ad_vs_tanks",
        "label": "Damage Tax · 4-AD vs Double-Tank AP",
        "subtitle": "Armor-stacking decay (-6.5pp from 0.5 to 3 items) vs Ornn/Maokai/Rell",
        "blue_team": "4-AD Comp",
        "red_team": "Double-Tank AP",
        "blue": ["Jax", "Viego", "Yone", "Caitlyn", "Braum"],
        "red": ["Ornn", "Maokai", "Orianna", "Jinx", "Rell"],
    },
    {
        "id": "hypercarry_vs_dive",
        "label": "Scaling Clock · Jinx/Lulu vs Dive",
        "subtitle": "Hypercarry enchanter late scaling vs Ambessa/Skarner/Azir/Kai'Sa/Nautilus",
        "blue_team": "Jinx Scaling",
        "red_team": "Hard Dive",
        "blue": ["Gnar", "Xin Zhao", "Taliyah", "Jinx", "Lulu"],
        "red": ["Ambessa", "Skarner", "Azir", "Kai'Sa", "Nautilus"],
    },
    {
        "id": "triple_ap_tax",
        "label": "Topside 3-AP Tax · Merc Treads Trap",
        "subtitle": "Gwen/Zyra/Orianna 3-AP topside punished by MR stacking (-728g @ 15m)",
        "blue_team": "3-AP Topside",
        "red_team": "Balanced Dive",
        "blue": ["Gwen", "Zyra", "Orianna", "Jhin", "Nautilus"],
        "red": ["K'Sante", "Vi", "Tristana", "Kai'Sa", "Rell"],
    },
]


class ParlineStore:
    """Holds all loaded analytical engines & precomputed pro datasets in memory."""

    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self.data_dir = Path(data_dir)
        self.scaling = ScalingParEngine.load(self.data_dir / "scaling_par_v1.json")
        self.lane_counters = LaneCounterMatrix.load(self.data_dir / "lane_counters_v1.json")
        self.synergy = SynergyTrioEngine.load(self.data_dir / "synergy_tensor_v1.json")
        self.meta_snapshot: dict[str, Any] = json.loads(
            (self.data_dir / "meta_state_latest.json").read_text(encoding="utf-8")
        )
        self.team_dna_raw: dict[str, Any] = json.loads(
            (self.data_dir / "team_dna_2026.json").read_text(encoding="utf-8")
        )
        self.player_poe_raw: dict[str, Any] = json.loads(
            (self.data_dir / "player_poe_latest.json").read_text(encoding="utf-8")
        )
        self.ouroboros_raw: dict[str, Any] = json.loads(
            (self.data_dir / "ouroboros_draft.json").read_text(encoding="utf-8")
        )
        atlas_path = self.data_dir / "champion_atlas_stats.json"
        self.atlas_stats_raw: dict[str, Any] = (
            json.loads(atlas_path.read_text(encoding="utf-8"))
            if atlas_path.exists()
            else {"slots": {}, "role_averages": {}}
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
            meta_snapshot=self.meta_snapshot,
            lane_counters=self.lane_counters,
            synergy_engine=self.synergy,
            item_oracle=self.item_oracle,
        )
        self.fearless = FearlessBo5Solver(self.copilot, meta_snapshot=self.meta_snapshot)

        # Build fast champion catalog sorted alphabetically
        self.champions: list[str] = sorted(self.scaling.champions)
        self.role_champions: dict[str, list[str]] = {
            r: list(self.copilot.deep_role_pools[r]) for r in ROLE_ORDER
        }

    def champion_dossier(self, champion: str, role: str | None = None) -> dict[str, Any]:
        """Full WHY/HOW analytical dossier for a single champion in its primary (or requested) role."""
        if champion not in self.scaling.id_of:
            raise KeyError(f"Unknown champion: {champion}")

        # Discover played roles from meta_snapshot
        slot_entries: list[tuple[str, dict[str, Any]]] = []
        for r in ROLE_ORDER:
            info = self.meta_snapshot.get("slots", {}).get(f"{champion}|{r}")
            if info:
                slot_entries.append((r, info))
        slot_entries.sort(key=lambda kv: float(kv[1].get("n_all", 0.0)), reverse=True)
        chosen_role = role if (role in ROLE_ORDER) else (slot_entries[0][0] if slot_entries else "mid")
        ri = ROLE_ORDER.index(chosen_role)
        ci = self.scaling.id_of[champion]

        # 1. Standalone 10m -> 40m Scaling-Par & Expected Gold curve
        curve = []
        for t in (10, 15, 20, 25, 30, 35, 40):
            if t not in self.scaling.par_models:
                continue
            m = self.scaling.par_models[t]
            par_g = float(-m["w_cr"][ci * 5 + ri] / m["beta_gold"] * 1000.0)
            g = self.scaling.gd_models.get(t)
            exp_g = float(g["w_cr"][ci * 5 + ri]) if g is not None else None
            curve.append({
                "minute": t,
                "par_gold": round(par_g, 0),
                "expected_gd": round(exp_g, 0) if exp_g is not None else None,
                "par_arbitrage": round(exp_g - par_g, 0) if exp_g is not None else None,
            })

        # 2. Live Meta Dynamics (abandonment, momentum, recency WR)
        meta_info = self.meta_snapshot.get("slots", {}).get(f"{champion}|{chosen_role}")
        meta = None
        if meta_info:
            f = meta_info["feats"]
            aband = round(float(f[2]), 2)
            n_all = float(meta_info.get("n_all", 0))
            n60 = float(meta_info.get("n60", 0))
            if n_all < 25:
                status = "RARE / UNTESTED"
            elif n60 >= 8 and aband <= 1.65:
                status = "ACTIVE META"
            elif aband <= 2.35:
                status = "POCKET / FEARLESS"
            else:
                status = "ABANDONED / NERFED"
            meta = {
                "n_all": int(round(meta_info.get("n_all", 0))),
                "n60": round(float(meta_info.get("n60", 0)), 1),
                "peak_presence_pct": round(float(meta_info.get("peak_presence", 0)) * 100.0, 2),
                "abandonment_index": aband,
                "momentum": round(float(f[1]), 2),
                "recency_wr_eb_pp": round(float(f[3]) * 100.0, 2),
                "status": status,
            }

        # 3. Best & Worst 1v1 Lane Counters (prefer real pro samples n >= 5; clearly flag model priors if rare)
        opps = self.copilot.deep_role_pools[chosen_role] or self.champions[:40]
        emp_matchups = []
        model_matchups = []
        for opp in opps:
            if opp == champion:
                continue
            mc = self.lane_counters.matchup_counter(champion, opp, chosen_role)
            row = {
                "opponent": opp,
                "delta_gd15": round(float(mc["delta_gd15"]), 1),
                "delta_win_pp": round(float(mc["delta_win_pp"]), 2),
                "phys_gd15": round(float(mc["phys_gd15"]), 1),
                "emp_gd15": round(float(mc["emp_gd15"]), 1),
                "n_games": int(mc["n_games"]),
                "model_only": int(mc["n_games"]) < 5,
            }
            if row["n_games"] >= 5:
                emp_matchups.append(row)
            elif abs(row["delta_win_pp"]) >= 0.35 or abs(row["delta_gd15"]) >= 35.0:
                model_matchups.append(row)

        pool_m = emp_matchups if len(emp_matchups) >= 4 else (emp_matchups + model_matchups)
        best_matchups = sorted(
            [m for m in pool_m if m["delta_win_pp"] > 0.05],
            key=lambda x: (x["delta_win_pp"], x["delta_gd15"]),
            reverse=True,
        )[:8]
        worst_matchups = sorted(
            [m for m in pool_m if m["delta_win_pp"] < -0.05],
            key=lambda x: (x["delta_win_pp"], x["delta_gd15"]),
        )[:8]

        # 4. Top & Bottom Empirical Ally Duos from SynergyTrioEngine (tuple: gd15, obj, win_pp, n)
        duos = []
        for grp_name, pair_dict in self.synergy.ally_duos.items():
            grp_roles = grp_name.split("_")
            if chosen_role not in grp_roles:
                continue
            role_pos = grp_roles.index(chosen_role)
            for key, (gd15_v, obj_v, win_v, n_v) in pair_dict.items():
                parts = key.split("|")
                if len(parts) != 2 or parts[role_pos] != champion:
                    continue
                partner = parts[1 - role_pos]
                if n_v >= 8:
                    duos.append({
                        "group": grp_name,
                        "partner": partner,
                        "delta_gd15": round(float(gd15_v), 1),
                        "delta_obj": round(float(obj_v), 2),
                        "delta_win_pp": round(float(win_v), 2),
                        "n_games": int(n_v),
                    })
        duos.sort(key=lambda x: (x["delta_win_pp"], x["delta_gd15"]), reverse=True)

        # 5. Map & Objective Leverage Fingerprint (normalized z-scores from ouroboros_draft.json)
        mechanisms: dict[str, float] = {}
        vocab = self.ouroboros_raw.get("champ_role_vocab", [])
        vocab_idx = None
        for idx_v, pair in enumerate(vocab):
            if pair[0] == champion and pair[1] == chosen_role:
                vocab_idx = idx_v
                break
        if vocab_idx is not None:
            for mname, mobj in (self.ouroboros_raw.get("mechanisms") or {}).items():
                if isinstance(mobj, dict):
                    w_arr = mobj.get("champ_role_w")
                    std_scale = float(mobj.get("std_scale") or 1.0) or 1.0
                    if isinstance(w_arr, list) and vocab_idx < len(w_arr):
                        mechanisms[mname] = round(float(w_arr[vocab_idx]) / std_scale, 3)
                elif isinstance(mobj, list) and vocab_idx < len(mobj):
                    mechanisms[mname] = round(float(mobj[vocab_idx]), 3)

        # 6. Empirical Duration Curve, Pro Economy & Comp Fit Splits
        atlas = self.atlas_stats_raw.get("slots", {}).get(f"{champion}|{chosen_role}")

        best_duos = [d for d in duos if d["delta_win_pp"] > 0.05][:8]
        worst_duos = [d for d in reversed(duos) if d["delta_win_pp"] < -0.05][:8]

        return {
            "champion": champion,
            "role": chosen_role,
            "played_roles": [r for r, _ in slot_entries] or [chosen_role],
            "scaling_curve": curve,
            "meta": meta,
            "atlas": atlas,
            "best_matchups": best_matchups,
            "worst_matchups": worst_matchups,
            "best_duos": best_duos,
            "worst_duos": worst_duos,
            "mechanisms": mechanisms,
        }


@lru_cache(maxsize=1)
def get_store() -> ParlineStore:
    return ParlineStore()
