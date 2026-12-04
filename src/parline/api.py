"""FastAPI backend for Parline — exposes every analytical engine + serves the compiled SPA."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from parline.engine import RosterMember, evaluate_draft_item_synergy
from parline.engine.closed_loop import _default_member
from parline.roles import ROLE_ORDER
from parline.simulator import simulate_game
from parline.store import PRESET_MATCHUPS, get_store
from parline.visualizer import build_champion_card_data, build_visualizer_dataset, fetch_ddragon_image

_COMPUTE_LOCK = threading.Lock()


def _round_to_target(values: list[float], target: float, digits: int = 1) -> list[float]:
    """Largest-remainder rounding so displayed 1-decimal rows ALWAYS sum identically to ``target``."""
    if not values:
        return []
    scale = 10 ** digits
    target_int = round(target * scale)
    scaled = [v * scale for v in values]
    ints = [round(x) for x in scaled]
    diff = target_int - sum(ints)
    if diff != 0:
        # Nudge entries with the largest fractional residual in the direction of diff
        order = sorted(
            range(len(values)),
            key=lambda i: (scaled[i] - ints[i]) * (1 if diff > 0 else -1),
            reverse=True,
        )
        step = 1 if diff > 0 else -1
        for k in range(abs(diff)):
            ints[order[k % len(order)]] += step
    return [round(i / scale, digits) for i in ints]

app = FastAPI(
    title="Parline",
    version="0.1.0",
    description="First-principles analytical explorer for pro drafting, scaling gold-par curves, duo/trio synergies, item physics & Fearless Bo5.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class DraftEvalRequest(BaseModel):
    blue: list[str] = Field(..., min_length=5, max_length=5)
    red: list[str] = Field(..., min_length=5, max_length=5)
    include_item_clocks: bool = True
    include_item_synergy: bool = True


class CoPilotPickRequest(BaseModel):
    side: str = "blue"
    target_role: str = "jng"
    blue_partial: dict[str, str] = Field(default_factory=dict)
    red_partial: dict[str, str] = Field(default_factory=dict)
    bans: list[str] = Field(default_factory=list)
    fearless_locked: list[str] = Field(default_factory=list)
    fearless_game_no: int = 1
    choke_role: str | None = None
    enemy_comfort_pools: dict[str, list[str]] | None = None
    top_k: int = 6
    use_item_oracle: bool = True


class CoPilotBanRequest(BaseModel):
    banning_side: str = "blue"
    blue_partial: dict[str, str] = Field(default_factory=dict)
    red_partial: dict[str, str] = Field(default_factory=dict)
    bans: list[str] = Field(default_factory=list)
    fearless_locked: list[str] = Field(default_factory=list)
    choke_role: str | None = None
    enemy_comfort_pools: dict[str, list[str]] | None = None
    top_k: int = 5


class FlexPriceRequest(BaseModel):
    side: str = "blue"
    champion: str
    candidate_roles: list[str]
    blue_partial: dict[str, str] = Field(default_factory=dict)
    red_partial: dict[str, str] = Field(default_factory=dict)
    bans: list[str] = Field(default_factory=list)
    fearless_locked: list[str] = Field(default_factory=list)


class Bo5SolveRequest(BaseModel):
    team_a_name: str = "Gen.G"
    team_b_name: str = "BLG"
    team_a_elo_logit: float = 0.0
    n_rollouts: int = 24


class ItemMemberIn(BaseModel):
    champion: str
    level: int = 12
    role: str
    items: list[str] = Field(default_factory=list)
    boots: str | None = None


class ItemOracleRequest(BaseModel):
    allies: list[ItemMemberIn] = Field(..., min_length=5, max_length=5)
    enemies: list[ItemMemberIn] = Field(..., min_length=5, max_length=5)
    subject_index: int = Field(..., ge=0, le=4)
    candidates: list[str] = Field(..., min_length=2)


class BoardAnalyzeRequest(BaseModel):
    blue: dict[str, str] = Field(default_factory=dict)
    red: dict[str, str] = Field(default_factory=dict)
    bans: list[str] = Field(default_factory=list)
    fearless_locked: list[str] = Field(default_factory=list)
    side_to_move: str | None = None
    action_kind: str = "pick"
    role_filter: str | None = None
    top_k: int = 5
    depth: int = 3


@app.get("/api/meta")
async def api_meta() -> dict[str, Any]:
    st = get_store()
    return {
        "champions": st.champions,
        "roles": list(ROLE_ORDER),
        "role_pools": st.copilot.role_pools,
        "deep_role_pools": st.role_champions,
        "presets": PRESET_MATCHUPS,
        "assets": st.assets_manifest,
        "calculator_available": st.calc_ready,
        "engine_mode": "pure_physics_v2",
        "tier1_leagues": st.tier1_leagues,
        "tier1_patches": st.tier1_patches,
        "counts": {
            "champions": len(st.champions),
            "teams": len(st.team_dna_raw.get("teams", [])),
            "players": len(st.player_poe_raw.get("players", {})),
            "tier1_games_2026": len(st.tier1_games),
        },
    }


@app.get("/api/games")
async def api_games_list(
    league: str | None = Query(default=None),
    patch: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort: str = Query(default="date"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=40, ge=1, le=200),
) -> dict[str, Any]:
    """Filterable 2026 Tier-1 Pro Games & Drafts explorer."""
    st = get_store()
    ql = (q or "").strip().lower()
    rows = st.tier1_games
    out = []
    for g in rows:
        if league and league != "ALL" and g["league"] != league:
            continue
        if patch and patch != "ALL" and g["patch"] != patch:
            continue
        if tag and tag != "ALL" and tag not in g.get("tags", []):
            continue
        if ql:
            hay = " ".join(
                [g["blue_team"], g["red_team"], g["league"]]
                + g["blue_champs"]
                + g["red_champs"]
                + g["blue_players"]
                + g["red_players"]
            ).lower()
            if ql not in hay:
                continue
        out.append(g)

    if sort == "draft_diff":
        out.sort(key=lambda x: abs(x["phys_blue_wp"] - 50.0), reverse=True)
    elif sort == "fake_lead":
        out.sort(
            key=lambda x: (
                "fake_lead" in x.get("tags", []),
                abs(x["team_gd25"]) if ((x["team_gd25"] > 0 and not x["blue_won"]) or (x["team_gd25"] < 0 and x["blue_won"])) else 0.0,
            ),
            reverse=True,
        )
    elif sort == "duration":
        out.sort(key=lambda x: x["duration_s"], reverse=True)
    elif sort == "par35":
        out.sort(key=lambda x: abs(x["par35"]), reverse=True)
    # default sort="date" preserves chronological descending order

    # Return slim cards for fast list rendering
    page = [
        {
            "game_id": g["game_id"],
            "series_id": g["series_id"],
            "game_no": g["game_no"],
            "best_of": g["best_of"],
            "date": g["date"],
            "league": g["league"],
            "patch": g["patch"],
            "duration_s": g["duration_s"],
            "blue_team": g["blue_team"],
            "red_team": g["red_team"],
            "blue_won": g["blue_won"],
            "blue_champs": g["blue_champs"],
            "red_champs": g["red_champs"],
            "team_gd15": g["team_gd15"],
            "team_gd25": g["team_gd25"],
            "pregame_blue_wp": g["pregame_blue_wp"],
            "phys_blue_wp": g["phys_blue_wp"],
            "even35": g["even35"],
            "par25": g["par25"],
            "par35": g["par35"],
            "tags": g["tags"],
        }
        for g in out[offset : offset + limit]
    ]
    return {
        "total": len(out),
        "offset": offset,
        "limit": limit,
        "games": page,
        "tag_counts": {
            "all": len(st.tier1_games),
            "fake_lead": sum(1 for g in st.tier1_games if "fake_lead" in g.get("tags", [])),
            "draft_diff": sum(1 for g in st.tier1_games if "draft_diff" in g.get("tags", [])),
            "draft_upset": sum(1 for g in st.tier1_games if "draft_upset" in g.get("tags", [])),
            "late_game": sum(1 for g in st.tier1_games if "late_game" in g.get("tags", [])),
        },
    }


@app.get("/api/games/{game_id}")
async def api_game_detail(game_id: str) -> dict[str, Any]:
    """Full v2 deep-dive for any 2026 Tier-1 pro game: draft eval graph, lanes vs physics, Par vs actual gold."""
    st = get_store()
    g = st.tier1_games_by_id.get(game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=f"Game not found: {game_id}")

    with _COMPUTE_LOCK:
        phys = st.physics.evaluate_draft(g["blue_champs"], g["red_champs"])
        draft_audit = st.board.audit_pro_draft(g["draft_actions"], g["blue_champs"], g["red_champs"])

    # Sibling games in the same series (Bo3/Bo5)
    series_games = sorted(
        [
            {
                "game_id": sg["game_id"],
                "game_no": sg["game_no"],
                "blue_team": sg["blue_team"],
                "red_team": sg["red_team"],
                "blue_won": sg["blue_won"],
                "duration_s": sg["duration_s"],
                "phys_blue_wp": sg["phys_blue_wp"],
            }
            for sg in st.tier1_games
            if sg["series_id"] == g["series_id"]
        ],
        key=lambda x: x["game_no"],
    )

    # Lane-by-lane Physics vs Actual vs Deconfounded + Player Overperformance
    lanes = []
    for ri, r in enumerate(ROLE_ORDER):
        phys_gd15 = float(g["lane_phys_gd15"][ri])
        act_gd15 = float(g["lane_gd15"][ri])
        deconf_gd15 = float(g["deconf_lane_gd15"][ri])
        lanes.append({
            "role": r,
            "blue_champ": g["blue_champs"][ri],
            "red_champ": g["red_champs"][ri],
            "blue_player": g["blue_players"][ri],
            "red_player": g["red_players"][ri],
            "blue_kda": g["blue_kda"][ri],
            "red_kda": g["red_kda"][ri],
            "blue_dpm": g["blue_dpm"][ri],
            "red_dpm": g["red_dpm"][ri],
            "phys_gd15": round(phys_gd15, 0),
            "actual_gd15": round(act_gd15, 0),
            "deconf_gd15": round(deconf_gd15, 0),
            "blue_vs_physics": round(act_gd15 - phys_gd15, 0),
            "csd15": g["lane_csd15"][ri],
            "xpd15": g["lane_xpd15"][ri],
            "lane_win_pct": phys.lane_1v1[ri]["lane_win_pct"],
        })

    # Bans separated by side
    blue_bans = [a[3] for a in g["draft_actions"] if a[2] == "ban" and a[1] == "blue" and a[3]]
    red_bans = [a[3] for a in g["draft_actions"] if a[2] == "ban" and a[1] == "red" and a[3]]

    return {
        "game": g,
        "series_games": series_games,
        "blue_bans": blue_bans,
        "red_bans": red_bans,
        "draft_audit": draft_audit,
        "lanes": lanes,
        "physics": {
            "blue_win_pct": round(float(phys.blue_win_pct), 1),
            "even_gold_win_pct": phys.even_gold_win_pct,
            "gold_par": phys.gold_par,
            "expected_gold": phys.expected_gold,
            "par_arbitrage": phys.par_arbitrage,
            "unit_skirmishes": phys.unit_skirmishes,
            "damage_profiles": phys.damage_profiles,
            "teamfight_decomp": phys.teamfight_decomp,
        },
    }


@app.get("/api/champions")
async def api_champions_directory(
    role: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort: str = Query(default="n_2026"),
) -> dict[str, Any]:
    """Full v2 champion directory with physics scaling, 2026 pro picks, late residuals & trap/sleeper tags."""
    st = get_store()
    ql = (q or "").strip().lower()
    rows = []
    for row in st.champ_v2_directory:
        if role and role != "ALL" and row["role"] != role:
            continue
        if not role or role == "ALL":
            # In ALL mode, show primary role unless searching/filtering by tag
            if not ql and not tag and not row.get("is_primary", True):
                continue
        if tag and tag != "ALL" and row.get("meta_tag") != tag:
            continue
        if ql and ql not in row["champion"].lower() and ql not in row["archetype"].lower():
            continue
        rows.append(row)

    if sort == "even35":
        rows.sort(key=lambda x: x["even35"], reverse=True)
    elif sort == "par35":
        rows.sort(key=lambda x: x["par35"])
    elif sort == "late_wr":
        rows.sort(key=lambda x: (x["late_wr_pp_26"] is not None and x["late_n_26"] >= 10, x["late_wr_pp_26"] or -999.0), reverse=True)
    elif sort == "gd15":
        rows.sort(key=lambda x: (x["deconf_gd15_26"] is not None, x["deconf_gd15_26"] or -9999.0), reverse=True)
    elif sort == "name":
        rows.sort(key=lambda x: x["champion"])
    else:
        rows.sort(key=lambda x: (-x["n_2026"], -x["even35"]))

    return {"total": len(rows), "champions": rows}


@app.post("/api/board/analyze")
async def api_board_analyze(req: BoardAnalyzeRequest) -> dict[str, Any]:
    """Chess-style Multi-PV Draft Analysis Board for any partial or complete 20-ply pro draft."""
    st = get_store()
    with _COMPUTE_LOCK:
        return st.board.analyze_position(
            blue=req.blue,
            red=req.red,
            bans=req.bans,
            fearless_locked=req.fearless_locked,
            side_to_move=req.side_to_move,
            action_kind=req.action_kind,
            role_filter=req.role_filter,
            top_k=max(1, min(8, req.top_k)),
            depth=max(1, min(4, req.depth)),
        )


@app.get("/api/validation/summary")
async def api_validation_summary() -> dict[str, Any]:
    """Read-only Large-n Pro Validation Bench summary + live calibration OOS/LCO metrics."""
    st = get_store()
    return {
        **st.validation_report,
        "calibration": st.physics.weights.get("meta", {}),
    }


@app.post("/api/draft/analyze")
async def api_draft_analyze(req: DraftEvalRequest) -> dict[str, Any]:
    """100% Pure First-Principles Physics 5v5 analysis: Gold-Par curve, 1v1 lanes, 2v2/3v3 skirmishes & Item Physics."""
    st = get_store()
    all_10 = req.blue + req.red
    for ch in all_10:
        if ch not in st.physics.id_of:
            raise HTTPException(status_code=400, detail=f"Unknown champion: {ch}")
    if len(set(all_10)) != 10:
        seen: set[str] = set()
        dups = [c for c in all_10 if (c in seen or seen.add(c))]  # type: ignore[func-returns-value]
        raise HTTPException(
            status_code=400,
            detail=f"Duplicate champion(s) in draft ({', '.join(dict.fromkeys(dups))}): all 10 slots must be unique.",
        )

    # 1. Pure First-Principles 5v5 Physics Evaluation (ZERO win/outcome lookup tables!)
    with _COMPUTE_LOCK:
        phys = st.physics.evaluate_draft(req.blue, req.red)
        # Decompose Even-Gold (G=0) 25m logit into Lanchester Teamfight vs Comp/Macro Architecture
        ib0, ir0 = st.physics._encode_batch([req.blue], [req.red])
        _, even_decomp = st.physics.simulate_5v5_win_logit(ib0, ir0, 25, np.array([0.0]))

    base_blue_wp = float(phys.blue_win_pct)
    even15 = float(phys.even_gold_win_pct[15])
    even25 = float(phys.even_gold_win_pct[25])
    even40 = float(phys.even_gold_win_pct[40])
    exp15 = float(phys.expected_gold[15])
    exp25 = float(phys.expected_gold[25])
    par25_val = float(phys.gold_par[25])
    arb25_val = float(phys.par_arbitrage[25])
    par_tax_g_per_min = (float(phys.gold_par[35]) - float(phys.gold_par[15])) / 20.0

    # 2. Live 10-Champ Item Synergy & Equal-Level 90s Item-Spike Clocks
    def _member_dict(ch: str, r: str) -> dict[str, Any]:
        m = _default_member(ch, r)
        return {"champion": m.champion, "level": m.level, "role": m.role, "items": list(m.items), "boots": m.boots or "Plated Steelcaps"}

    default_loadouts = {
        "blue": [_member_dict(req.blue[i], ROLE_ORDER[i]) for i in range(5)],
        "red": [_member_dict(req.red[i], ROLE_ORDER[i]) for i in range(5)],
    }

    item_synergy = None
    spike_clocks = None
    if st.calc_ready:
        with _COMPUTE_LOCK:
            if req.include_item_synergy and st.item_oracle is not None:
                try:
                    item_synergy = evaluate_draft_item_synergy(req.blue, req.red, oracle=st.item_oracle)
                except Exception as exc:
                    item_synergy = {"error": str(exc)}
            if req.include_item_clocks and st.item_auditor is not None:
                try:
                    spike_clocks = st.item_auditor.compute_item_spike_clocks(req.blue, req.red)
                except Exception as exc:
                    spike_clocks = {"error": str(exc)}

    items_unlock = (
        float(item_synergy.get("net_item_unlock_pp", 0.0))
        if isinstance(item_synergy, dict) and "net_item_unlock_pp" in item_synergy
        else 0.0
    )
    closed_wp = round(base_blue_wp + items_unlock, 2)

    # 3. Exact Additive Pure-Physics Odds Bridge (50% + Teamfight + Comp/Macro + Gold Trajectory + Items == closed_wp!)
    ev_combat_l = float(even_decomp["combat_logit"][0])
    ev_macro_l = float(even_decomp["macro_logit"][0])
    ev_tot_l = ev_combat_l + ev_macro_l
    ev_delta_pp = even25 - 50.0
    if abs(ev_tot_l) > 1e-6:
        ev_scale = ev_delta_pp / ev_tot_l
        teamfight_pp_raw = ev_combat_l * ev_scale
        comp_macro_pp_raw = ev_macro_l * ev_scale
    else:
        teamfight_pp_raw = 0.0
        comp_macro_pp_raw = 0.0
    gold_tempo_pp_raw = base_blue_wp - even25
    items_pp_raw = closed_wp - base_blue_wp
    # Largest-remainder 1-decimal rounding so 50.0 + sum(4 chips) == closed_wp (to 0.1pp)!
    tf_1d, macro_1d, gold_1d, items_1d = _round_to_target(
        [teamfight_pp_raw, comp_macro_pp_raw, gold_tempo_pp_raw, items_pp_raw],
        round(closed_wp - 50.0, 1),
        1,
    )

    # 4. Format 1v1 Lanes & Coupled 2v2/3v3 Skirmish Rows (100% Pure Physics!)
    lane_1v1 = [
        {
            "role": row["role"],
            "blue": row["blue"],
            "red": row["red"],
            "delta_gd15": row["delta_gd15"],
            "lane_win_pct": row["lane_win_pct"],
            "delta_win_pp": round(float(row["lane_win_pct"]) - 50.0, 1),
        }
        for row in phys.lane_1v1
    ]

    unit_pairs = {
        "top_jng": ([req.blue[0], req.blue[1]], [req.red[0], req.red[1]], "duo"),
        "mid_jng": ([req.blue[2], req.blue[1]], [req.red[2], req.red[1]], "duo"),
        "bot_sup": ([req.blue[3], req.blue[4]], [req.red[3], req.red[4]], "duo"),
        "jng_sup": ([req.blue[1], req.blue[4]], [req.red[1], req.red[4]], "duo"),
        "top_jng_mid_trio": (req.blue[:3], req.red[:3], "trio"),
    }
    synergy_rows: list[dict[str, Any]] = []
    for u in phys.unit_skirmishes:
        b_chs, r_chs, kind = unit_pairs[u["unit"]]
        synergy_rows.append({
            "unit": u["unit"],
            "kind": kind,
            "blue_champs": b_chs,
            "red_champs": r_chs,
            "fight_win_pct": u["fight_win_pct"],
            "delta_gd15": u["delta_gd15"],
            "delta_win_pp": round(float(u["fight_win_pct"]) - 50.0, 1),
        })

    # 5. Per-Pick Marginal Value & Best Replacement for ALL 10 slots (ONE vectorized Pure-Physics batch!)
    used_all = set(req.blue) | set(req.red)
    cf_blue: list[list[str]] = []
    cf_red: list[list[str]] = []
    cf_meta: list[tuple[str, int, str]] = []
    for side_lbl in ("blue", "red"):
        for ri, r in enumerate(ROLE_ORDER):
            actual_ch = req.blue[ri] if side_lbl == "blue" else req.red[ri]
            pool = [c for c in st.copilot.role_pools[r] if c not in used_all or c == actual_ch][:14]
            if actual_ch not in pool:
                pool.append(actual_ch)
            for alt in pool:
                if alt == actual_ch:
                    continue
                if side_lbl == "blue":
                    nb = list(req.blue)
                    nb[ri] = alt
                    cf_blue.append(nb)
                    cf_red.append(list(req.red))
                else:
                    nr = list(req.red)
                    nr[ri] = alt
                    cf_blue.append(list(req.blue))
                    cf_red.append(nr)
                cf_meta.append((side_lbl, ri, alt))

    with _COMPUTE_LOCK:
        cf_wp_arr = st.physics.batch_predict(cf_blue, cf_red, compute_par=False)["blue_win_pct"] if cf_blue else []
    by_slot: dict[tuple[str, int], list[tuple[str, float]]] = {}
    for k, (side_lbl, ri, alt) in enumerate(cf_meta):
        side_wp = float(cf_wp_arr[k]) if side_lbl == "blue" else float(100.0 - cf_wp_arr[k])
        by_slot.setdefault((side_lbl, ri), []).append((alt, side_wp))

    def _grade_from_delta(d_pp: float) -> tuple[str, str]:
        if d_pp >= 2.2:
            return "S", "Draft Anchor"
        if d_pp >= 0.8:
            return "A", "Strong Pick"
        if d_pp >= -0.8:
            return "B", "Solid Fit"
        if d_pp >= -2.0:
            return "C", "Suboptimal"
        return "D", "Draft Leak"

    pick_grades: list[dict[str, Any]] = []
    for side_lbl in ("blue", "red"):
        actual_side_wp = base_blue_wp if side_lbl == "blue" else (100.0 - base_blue_wp)
        for ri, r in enumerate(ROLE_ORDER):
            ch = req.blue[ri] if side_lbl == "blue" else req.red[ri]
            alts = by_slot.get((side_lbl, ri), [])
            if alts:
                alt_wps = sorted(w for _, w in alts)
                median_wp = alt_wps[len(alt_wps) // 2]
                best_alt, best_alt_wp = max(alts, key=lambda x: x[1])
                delta_vs_avg = actual_side_wp - median_wp
                best_gain = max(0.0, best_alt_wp - actual_side_wp)
            else:
                delta_vs_avg = 0.0
                best_alt, best_gain = None, 0.0
            grade, verdict = _grade_from_delta(delta_vs_avg)
            pick_grades.append({
                "side": side_lbl,
                "role": r,
                "champion": ch,
                "grade": grade,
                "verdict": verdict,
                "delta_vs_avg_pp": round(delta_vs_avg, 2),
                "best_alt": best_alt if best_gain >= 0.4 else None,
                "best_alt_gain_pp": round(best_gain, 2),
            })

    best_pick = max(pick_grades, key=lambda x: x["delta_vs_avg_pp"])
    worst_pick = min(pick_grades, key=lambda x: x["delta_vs_avg_pp"])

    role_plain = {"top": "Top", "jng": "Jungle", "mid": "Mid", "bot": "Bot", "sup": "Support"}
    best_side_lbl = "Blue" if best_pick["side"] == "blue" else "Red"
    worst_side_lbl = "Blue" if worst_pick["side"] == "blue" else "Red"
    plain_summary = (
        f"{best_side_lbl}'s {best_pick['champion']} ({role_plain[best_pick['role']]}) is the standout pick; "
        f"{worst_side_lbl}'s {worst_pick['champion']} ({role_plain[worst_pick['role']]}) is the biggest draft leak."
    )

    if abs(even40 - 50.0) < 1.5:
        scaler_label = "Even at 40m"
        scaler_detail = "Both comps scale evenly at full items on flat gold."
    elif even40 > 50.0:
        scaler_label = f"Blue {even40:.1f}%"
        scaler_detail = f"At even gold at 40 min, Blue wins {even40:.1f}% of 5v5 fights."
    else:
        scaler_label = f"Red {(100.0 - even40):.1f}%"
        scaler_detail = f"At even gold at 40 min, Red wins {(100.0 - even40):.1f}% of 5v5 fights."

    if abs(par25_val) < 150:
        par_short = "Even (±150g)"
        par_plain = "At 25 min, even gold is a 50/50 teamfight."
    elif par25_val > 0:
        par_short = f"Blue +{round(par25_val):,}g"
        par_plain = f"Blue needs +{round(par25_val):,}g at 25 min to break even against Red's 5v5."
    else:
        par_short = f"Blue -{round(-par25_val):,}g"
        par_plain = f"Blue can trail by {round(-par25_val):,}g at 25 min and still break even."

    fav_side = "Blue" if closed_wp >= 50.0 else "Red"
    fav_pct = closed_wp if closed_wp >= 50.0 else (100.0 - closed_wp)
    exp25_side = "Blue" if exp25 >= 0 else "Red"
    arb_side = "Blue" if arb25_val >= 0 else "Red"

    if (arb25_val > 150 and fav_side == "Red") or (arb25_val < -150 and fav_side == "Blue"):
        headline = (
            f"{arb_side} projects +{round(abs(arb25_val)):,}g ahead of its 25m break-even "
            f"({exp25_side} +{round(abs(exp25)):,}g vs {par_short}), but {fav_side}'s live item builds ({items_1d:+.1f}pp) tip the final odds."
        )
    else:
        headline = (
            f"{exp25_side} projects +{round(abs(exp25)):,}g by 25 min "
            f"({arb_side} +{round(abs(arb25_val)):,}g ahead of 50/50 par). {par_plain}"
        )

    curve_dict = {
        "even_gold_win_pct": phys.even_gold_win_pct,
        "gold_par": phys.gold_par,
        "expected_gold": phys.expected_gold,
        "par_arbitrage": phys.par_arbitrage,
    }
    synergy_summary = {
        "blue_damage_profile": {
            "phys_pct": phys.damage_profiles["blue_phys_pct"],
            "magic_pct": phys.damage_profiles["blue_magic_pct"],
        },
        "red_damage_profile": {
            "phys_pct": phys.damage_profiles["red_phys_pct"],
            "magic_pct": phys.damage_profiles["red_magic_pct"],
        },
        "teamfight_decomp": phys.teamfight_decomp,
    }

    return {
        "engine_mode": "pure_physics",
        "blue": req.blue,
        "red": req.red,
        "summary": {
            "blue_win_pct": round(base_blue_wp, 2),
            "closed_loop_blue_win_pct": round(closed_wp, 2),
            "par_25m_gold": round(par25_val, 0),
            "par_arbitrage_25m": round(arb25_val, 0),
            "par_tax_g_per_min": round(par_tax_g_per_min, 1),
            "blue_deficit_tolerance_25m": round(-par25_val, 0),
            "even_gold_win_15m": round(even15, 1),
            "even_gold_win_25m": round(even25, 1),
            "even_gold_win_40m": round(even40, 1),
            "expected_gd_15m": round(exp15, 0),
            "expected_gd_25m": round(exp25, 0),
        },
        "story": {
            "headline": headline,
            "plain_summary": plain_summary,
            "favored_side": fav_side,
            "favored_win_pct": round(fav_pct, 1),
            "par_short": par_short,
            "par_plain": par_plain,
            "scaler_label": scaler_label,
            "scaler_detail": scaler_detail,
            "best_pick": best_pick,
            "worst_pick": worst_pick,
            "odds_drivers": {
                "teamfight_pp": tf_1d,
                "comp_macro_pp": macro_1d,
                "gold_tempo_pp": gold_1d,
                "items_pp": items_1d,
            },
        },
        "pick_grades": pick_grades,
        "scaling_curve": curve_dict,
        "lane_counters": lane_1v1,
        "synergy": synergy_summary,
        "synergy_rows": synergy_rows,
        "default_loadouts": default_loadouts,
        "item_synergy": item_synergy,
        "item_spike_clocks": spike_clocks,
    }


@app.post("/api/copilot/pick")
async def api_copilot_pick(req: CoPilotPickRequest) -> dict[str, Any]:
    st = get_store()
    with _COMPUTE_LOCK:
        recs = st.copilot.recommend_pick(
            side=req.side,
            target_role=req.target_role,
            blue_partial=req.blue_partial,
            red_partial=req.red_partial,
            bans=req.bans,
            fearless_locked=req.fearless_locked,
            fearless_game_no=req.fearless_game_no,
            choke_role=req.choke_role,
            enemy_comfort_pools=req.enemy_comfort_pools,
            top_k=req.top_k,
            use_item_oracle=bool(req.use_item_oracle and st.calc_ready),
        )
    return {"recommendations": recs, "deep_bag_active": (req.fearless_game_no >= 3 or len(req.fearless_locked) >= 20)}


@app.post("/api/copilot/bans")
async def api_copilot_bans(req: CoPilotBanRequest) -> dict[str, Any]:
    st = get_store()
    bans = st.copilot.recommend_phase2_bans(
        banning_side=req.banning_side,
        blue_partial=req.blue_partial,
        red_partial=req.red_partial,
        bans=req.bans,
        fearless_locked=req.fearless_locked,
        choke_role=req.choke_role,
        enemy_comfort_pools=req.enemy_comfort_pools,
        top_k=req.top_k,
    )
    return {"bans": bans}


@app.post("/api/copilot/flex")
async def api_copilot_flex(req: FlexPriceRequest) -> dict[str, Any]:
    st = get_store()
    return st.copilot.price_flex_pick(
        side=req.side,
        champion=req.champion,
        candidate_roles=req.candidate_roles,
        blue_partial=req.blue_partial,
        red_partial=req.red_partial,
        bans=req.bans,
        fearless_locked=req.fearless_locked,
    )


@app.get("/api/fearless/attrition")
async def api_fearless_attrition() -> dict[str, Any]:
    return get_store().fearless.role_attrition_report()


@app.post("/api/fearless/solve")
async def api_fearless_solve(req: Bo5SolveRequest) -> dict[str, Any]:
    st = get_store()
    res = st.fearless.solve_optimal_bo5_strategy(
        team_a_name=req.team_a_name,
        team_b_name=req.team_b_name,
        team_a_base_elo_logit=req.team_a_elo_logit,
        n_rollouts=max(8, min(60, req.n_rollouts)),
    )
    return res


@app.get("/api/champions/{champion}")
async def api_champion_dossier(champion: str, role: str | None = Query(default=None)) -> dict[str, Any]:
    st = get_store()
    try:
        with _COMPUTE_LOCK:
            return st.champion_dossier(champion, role=role)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/items/oracle")
async def api_item_oracle(req: ItemOracleRequest) -> dict[str, Any]:
    st = get_store()
    if not st.calc_ready or st.item_oracle is None:
        raise HTTPException(status_code=503, detail="league-combat-calculator is not currently available")
    allies = [RosterMember(m.champion, m.level, m.role, tuple(m.items), m.boots) for m in req.allies]
    enemies = [RosterMember(m.champion, m.level, m.role, tuple(m.items), m.boots) for m in req.enemies]
    owned = set(req.allies[req.subject_index].items)
    candidates = list(dict.fromkeys(c for c in req.candidates if c not in owned))
    if not candidates:
        raise HTTPException(status_code=400, detail="All candidate items are already equipped by the selected champion.")
    try:
        with _COMPUTE_LOCK:
            scores = st.item_oracle.evaluate_candidates(
                allies, enemies, subject_index=req.subject_index, candidates=candidates
            )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "subject": req.allies[req.subject_index].model_dump(),
        "ranked_items": [s.to_dict() for s in scores],
    }


@app.get("/api/teams/dna")
async def api_teams_dna(
    league: str | None = Query(default="TIER1"),
    min_games: float = Query(default=15.0),
    limit: int = Query(default=120),
) -> dict[str, Any]:
    st = get_store()
    teams = st.team_dna_raw.get("teams", [])
    all_lgs: set[str] = set()
    for t in teams:
        for lg in (t.get("leagues") or ([t["league"]] if t.get("league") else [])):
            all_lgs.add(str(lg))

    def _matches(t: dict[str, Any]) -> bool:
        if float(t.get("eff_n", 0.0)) < min_games:
            return False
        if not league or league == "ALL":
            return True
        if league == "TIER1":
            return bool(t.get("tier1", False))
        lgs = t.get("leagues") or ([t["league"]] if t.get("league") else [])
        return league in lgs

    filtered = [t for t in teams if _matches(t)]
    if league in (None, "ALL", "TIER1"):
        filtered.sort(key=lambda t: float(t.get("power_score", t.get("win_pct", 0.0))), reverse=True)
    else:
        filtered.sort(key=lambda t: float(t.get("win_pct", 0.0)), reverse=True)
    return {"leagues": sorted(all_lgs), "teams": filtered[:limit], "total": len(filtered)}


@app.get("/api/players/poe")
async def api_players_poe(
    role: str | None = Query(default=None),
    league: str | None = Query(default="TIER1"),
    sort_by: str = Query(default="poe_gd15"),
    order: str = Query(default="desc"),
    min_games: float = Query(default=18.0),
    limit: int = Query(default=80),
) -> dict[str, Any]:
    st = get_store()
    out = []
    for key, info in st.player_poe_raw.get("players", {}).items():
        if "|" not in key:
            continue
        _, r = key.rsplit("|", 1)
        if role and role != "ALL" and r != role:
            continue
        if float(info.get("eff_n", 0.0)) < min_games:
            continue
        lgs = info.get("leagues") or []
        if league and league != "ALL":
            if league == "TIER1":
                if not info.get("tier1", False):
                    continue
            elif league not in lgs:
                continue
        out.append({
            "name": info.get("name", "?"),
            "role": r,
            "team": info.get("team", ""),
            "primary_league": info.get("primary_league", ""),
            "tier1": bool(info.get("tier1", False)),
            "eff_n": round(float(info.get("eff_n", 0.0)), 1),
            "poe_gd15": round(float(info.get("poe_gd15", 0.0)), 1),
            "poe_gd25": round(float(info.get("poe_gd25", 0.0)), 1),
            "poe_xp15": round(float(info.get("poe_xp15", 0.0)), 1),
        })
    valid_sort = sort_by if sort_by in ("poe_gd15", "poe_gd25", "poe_xp15", "eff_n") else "poe_gd15"
    out.sort(key=lambda x: x[valid_sort], reverse=(order.lower() != "asc"))
    return {"players": out[:limit], "total": len(out)}


class VisualizerCardRequest(BaseModel):
    champion: str
    role: str | None = None
    shell_id: str = "frontline_hypercarry"
    min_picks: int = 20
    exclude: list[str] = Field(default_factory=list)
    custom_opponents: list[str] | None = None


@app.get("/api/visualizer/dataset")
async def api_visualizer_dataset() -> dict[str, Any]:
    """Unified SlicerDicer flat dataset of all played (champion, role) slots with par, volatility & pro stats."""
    st = get_store()
    with _COMPUTE_LOCK:
        return build_visualizer_dataset(st)


@app.post("/api/visualizer/champion-card")
async def api_visualizer_champion_card(req: VisualizerCardRequest) -> dict[str, Any]:
    """Dynamic Champion Social Card + 2026 Pro Matchups Parity Table for any champion, role & comp shell."""
    st = get_store()
    role = req.role or st.primary_role(req.champion)
    try:
        with _COMPUTE_LOCK:
            return build_champion_card_data(
                st,
                req.champion,
                role,
                shell_id=req.shell_id,
                min_picks=req.min_picks,
                exclude=req.exclude,
                custom_opponents=req.custom_opponents,
            )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


class GameSimWhatIf(BaseModel):
    id: str | None = None
    kind: str  # "solo_kill" | "gold_lead" | "objective" | "teamfight"
    side: str = "blue"
    minute: int = 10
    role: str | None = None
    kills: int = 1
    amount: float = 1500.0
    mode: str = "delta"  # "delta" | "set"
    roles: list[str] = Field(default_factory=list)
    role_weights: dict[str, float] | None = None
    objective: str | None = None
    label: str | None = None
    enabled: bool = True


class GameSimRequest(BaseModel):
    blue: list[str] = Field(..., min_length=5, max_length=5)
    red: list[str] = Field(..., min_length=5, max_length=5)
    what_ifs: list[GameSimWhatIf] = Field(default_factory=list)
    n_rollouts: int = 300
    seed: int = 42
    sample_game: bool = False


@app.post("/api/simulator/run")
def api_simulator_run(req: GameSimRequest) -> dict[str, Any]:
    """Run coupled 0m->45m Parline Game Simulation with optional What-If scenario interventions."""
    st = get_store()
    eng = st.physics
    known = set(eng.champions)
    unknown = [c for c in (*req.blue, *req.red) if c not in known]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown champion(s): {', '.join(unknown)}")
    with _COMPUTE_LOCK:
        return simulate_game(
            eng,
            req.blue,
            req.red,
            [w.model_dump() for w in req.what_ifs],
            n_rollouts=req.n_rollouts,
            seed=req.seed,
            sample_game=req.sample_game,
        )


@app.get("/api/visualizer/proxy-image")
def api_visualizer_proxy_image(url: str = Query(...)) -> Response:
    """CORS-safe cached proxy for DDragon champion icons/splash so browser 2x PNG export works cleanly."""
    try:
        data, ctype = fetch_ddragon_image(url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Asset fetch failed: {e}")
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})


# Serve compiled frontend from web/dist if built
_WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if (_WEB_DIST / "assets").is_dir() and (_WEB_DIST / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=_WEB_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str) -> FileResponse:
        target = _WEB_DIST / full_path
        if full_path and target.is_file():
            return FileResponse(target)
        return FileResponse(_WEB_DIST / "index.html")
else:
    @app.get("/")
    async def serve_missing_ui() -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><meta charset=utf-8><title>Parline</title>"
            "<body style='font-family:system-ui,sans-serif;max-width:44rem;margin:3rem auto;padding:0 1rem;line-height:1.5'>"
            "<h1>Parline API is running</h1>"
            "<p>The web UI has not been built yet. Build it once, then reload this page:</p>"
            "<pre>cd web &amp;&amp; npm install &amp;&amp; npm run build</pre>"
            "<p>Or run <code>./start.sh</code> (Linux/macOS), or start the Vite dev server with "
            "<code>cd web &amp;&amp; npm run dev</code>.</p>"
            "<p>API docs: <a href='/docs'>/docs</a></p></body>"
        )


def main() -> None:
    host = os.environ.get("PARLINE_HOST", "127.0.0.1")
    port = int(os.environ.get("PARLINE_PORT", "8765"))
    uvicorn.run("parline.api:app", host=host, port=port, reload=False, loop="asyncio", http="h11")


if __name__ == "__main__":
    main()
