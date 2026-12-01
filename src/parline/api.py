"""FastAPI backend for Parline — exposes every analytical engine + serves the compiled SPA."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from parline.engine import RosterMember, evaluate_draft_item_synergy
from parline.roles import ROLE_ORDER
from parline.store import PRESET_MATCHUPS, get_store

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


@app.get("/api/meta")
def api_meta() -> dict[str, Any]:
    st = get_store()
    return {
        "champions": st.champions,
        "roles": list(ROLE_ORDER),
        "role_pools": st.copilot.role_pools,
        "deep_role_pools": st.role_champions,
        "presets": PRESET_MATCHUPS,
        "assets": st.assets_manifest,
        "calculator_available": st.calc_ready,
        "counts": {
            "champions": len(st.champions),
            "teams": len(st.team_dna_raw.get("teams", [])),
            "players": len(st.player_poe_raw.get("players", {})),
        },
    }


@app.post("/api/draft/analyze")
def api_draft_analyze(req: DraftEvalRequest) -> dict[str, Any]:
    """Complete WHY/HOW breakdown of any 5v5 draft: Scaling-Par curve, 1v1 counters, Trio/Duo synergies, Item Synergy & 90s Spike Clocks."""
    st = get_store()
    for ch in req.blue + req.red:
        if ch not in st.scaling.id_of:
            raise HTTPException(status_code=400, detail=f"Unknown champion: {ch}")

    # 1. Exact Relative Scaling & Gold-Par Curve (10m -> 40m)
    curve_obj = st.scaling.evaluate_matchup(req.blue, req.red)
    wp_arr, par25_arr, arb25_arr = st.copilot._batch_eval_win_and_par([req.blue], [req.red])

    # 2. All 5 1v1 Lane Counters
    lane_1v1 = []
    for ri, r in enumerate(ROLE_ORDER):
        mc = st.lane_counters.matchup_counter(req.blue[ri], req.red[ri], r)
        lane_1v1.append({
            "role": r,
            "blue": req.blue[ri],
            "red": req.red[ri],
            "delta_gd15": round(float(mc["delta_gd15"]), 1),
            "delta_win_pp": round(float(mc["delta_win_pp"]), 2),
            "phys_gd15": round(float(mc["phys_gd15"]), 1),
            "emp_gd15": round(float(mc["emp_gd15"]), 1),
            "n_games": int(mc["n_games"]),
        })

    # 3. Duo / Trio Synergy Tensor & Damage Profile
    synergy = st.synergy.evaluate_synergies(req.blue, req.red)

    # 4. Optional Live 10-Champ Item Synergy & Equal-Level 90s Item-Spike Clocks
    item_synergy = None
    spike_clocks = None
    if st.calc_ready:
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

    closed_wp = float(wp_arr[0]) + (
        float(item_synergy.get("net_item_unlock_pp", 0.0))
        if isinstance(item_synergy, dict) and "net_item_unlock_pp" in item_synergy
        else 0.0
    )

    return {
        "blue": req.blue,
        "red": req.red,
        "summary": {
            "blue_win_pct": round(float(wp_arr[0]), 2),
            "closed_loop_blue_win_pct": round(closed_wp, 2),
            "par_25m_gold": round(float(par25_arr[0]), 0),
            "par_arbitrage_25m": round(float(arb25_arr[0]), 0),
            "par_tax_g_per_min": round(float(curve_obj.par_tax_g_per_min), 1),
            "blue_deficit_tolerance_25m": round(float(curve_obj.gold_deficit_for_even(25, "blue")), 0),
            "even_gold_win_40m": round(float(curve_obj.even_gold_win_pct.get(40, curve_obj.even_gold_win_pct.get(35, 50.0))), 1),
        },
        "scaling_curve": curve_obj.to_dict(),
        "lane_counters": lane_1v1,
        "synergy": synergy,
        "item_synergy": item_synergy,
        "item_spike_clocks": spike_clocks,
    }


@app.post("/api/copilot/pick")
def api_copilot_pick(req: CoPilotPickRequest) -> dict[str, Any]:
    st = get_store()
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
def api_copilot_bans(req: CoPilotBanRequest) -> dict[str, Any]:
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
def api_copilot_flex(req: FlexPriceRequest) -> dict[str, Any]:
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
def api_fearless_attrition() -> dict[str, Any]:
    return get_store().fearless.role_attrition_report()


@app.post("/api/fearless/solve")
def api_fearless_solve(req: Bo5SolveRequest) -> dict[str, Any]:
    st = get_store()
    res = st.fearless.solve_optimal_bo5_strategy(
        team_a_name=req.team_a_name,
        team_b_name=req.team_b_name,
        team_a_base_elo_logit=req.team_a_elo_logit,
        n_rollouts=max(8, min(60, req.n_rollouts)),
    )
    return res


@app.get("/api/champions/{champion}")
def api_champion_dossier(champion: str, role: str | None = Query(default=None)) -> dict[str, Any]:
    st = get_store()
    try:
        return st.champion_dossier(champion, role=role)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/items/oracle")
def api_item_oracle(req: ItemOracleRequest) -> dict[str, Any]:
    st = get_store()
    if not st.calc_ready or st.item_oracle is None:
        raise HTTPException(status_code=503, detail="league-combat-calculator is not currently available")
    allies = [RosterMember(m.champion, m.level, m.role, tuple(m.items), m.boots) for m in req.allies]
    enemies = [RosterMember(m.champion, m.level, m.role, tuple(m.items), m.boots) for m in req.enemies]
    try:
        scores = st.item_oracle.evaluate_candidates(
            allies, enemies, subject_index=req.subject_index, candidates=req.candidates
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "subject": req.allies[req.subject_index].model_dump(),
        "ranked_items": [s.to_dict() for s in scores],
    }


@app.get("/api/teams/dna")
def api_teams_dna(
    league: str | None = Query(default=None),
    min_games: float = Query(default=15.0),
    limit: int = Query(default=120),
) -> dict[str, Any]:
    st = get_store()
    teams = st.team_dna_raw.get("teams", [])
    leagues = sorted({str(t.get("league", "")) for t in teams if t.get("league")})
    filtered = [
        t for t in teams
        if float(t.get("eff_n", 0.0)) >= min_games
        and (not league or league == "ALL" or t.get("league") == league)
    ]
    filtered.sort(key=lambda t: float(t.get("win_pct", 0.0)), reverse=True)
    return {"leagues": leagues, "teams": filtered[:limit], "total": len(filtered)}


@app.get("/api/players/poe")
def api_players_poe(
    role: str | None = Query(default=None),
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
        out.append({
            "name": info.get("name", "?"),
            "role": r,
            "eff_n": round(float(info.get("eff_n", 0.0)), 1),
            "poe_gd15": round(float(info.get("poe_gd15", 0.0)), 1),
            "poe_gd25": round(float(info.get("poe_gd25", 0.0)), 1),
            "poe_xp15": round(float(info.get("poe_xp15", 0.0)), 1),
        })
    out.sort(key=lambda x: x["poe_gd15"], reverse=True)
    return {"players": out[:limit], "total": len(out)}


# Serve compiled frontend from web/dist if built
_WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
if _WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=_WEB_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        target = _WEB_DIST / full_path
        if full_path and target.is_file():
            return FileResponse(target)
        return FileResponse(_WEB_DIST / "index.html")


def main() -> None:
    uvicorn.run("parline.api:app", host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
