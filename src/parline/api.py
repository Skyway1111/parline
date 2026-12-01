"""FastAPI backend for Parline — exposes every analytical engine + serves the compiled SPA."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from parline.engine import RosterMember, evaluate_draft_item_synergy
from parline.engine.closed_loop import _default_member
from parline.roles import ROLE_ORDER
from parline.store import PRESET_MATCHUPS, get_store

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
    all_10 = req.blue + req.red
    for ch in all_10:
        if ch not in st.scaling.id_of:
            raise HTTPException(status_code=400, detail=f"Unknown champion: {ch}")
    if len(set(all_10)) != 10:
        seen: set[str] = set()
        dups = [c for c in all_10 if (c in seen or seen.add(c))]  # type: ignore[func-returns-value]
        raise HTTPException(
            status_code=400,
            detail=f"Duplicate champion(s) in draft ({', '.join(dict.fromkeys(dups))}): all 10 slots must be unique.",
        )

    # 1. Exact Relative Scaling & Gold-Par Curve (10m -> 40m), reconciled with live meta_slots
    curve_obj = st.scaling.evaluate_matchup(req.blue, req.red, meta_slots=st.copilot.meta_slots)
    wp_arr, par25_arr, arb25_arr = st.copilot._batch_eval_win_and_par([req.blue], [req.red])

    # 2. All 5 1v1 Lane Counters (use exact batch_draft_counters totals so curve & win% reconcile 1:1!)
    lc_gd_arr, lc_win_arr = st.lane_counters.batch_draft_counters([req.blue], [req.red])
    lc_gd_total = float(lc_gd_arr[0])
    lc_win_total = float(lc_win_arr[0])

    # 3. Duo / Trio Synergy Tensor & Damage Profile
    synergy = st.synergy.evaluate_synergies(req.blue, req.red)

    # Reconcile plotted expected_gold curve (10m -> 25m) with the exact counter+synergy gold used by win%
    extra_gd25 = 1.25 * lc_gd_total + 0.45 * float(synergy.get("total_synergy_gd15", 0.0))
    curve_dict = curve_obj.to_dict()
    ramp_by_min = {10: 0.55, 15: 0.85, 20: 0.95, 25: 1.0}
    for m_int, frac in ramp_by_min.items():
        if m_int in curve_dict["expected_gold"]:
            adj_exp = round(float(curve_dict["expected_gold"][m_int]) + frac * extra_gd25, 0)
            curve_dict["expected_gold"][m_int] = adj_exp
            if m_int in curve_dict["gold_par"]:
                curve_dict["par_arbitrage"][m_int] = round(adj_exp - float(curve_dict["gold_par"][m_int]), 0)

    # Exact additive win-probability driver bridge (computed early so table rows match chips 1:1!)
    arb25_val = float(arb25_arr[0])
    m25_beta = float(st.scaling.par_models[25]["beta_gold"])
    gold_logit = 0.36 * (arb25_val / 1000.0) * m25_beta
    lane_logit = lc_win_total / 25.0
    syn_logit = (0.6 * float(synergy.get("total_synergy_win_pp", 0.0))) / 25.0
    total_draft_logit = gold_logit + lane_logit + syn_logit
    draft_delta_pp = float(wp_arr[0]) - 50.0
    logit_scale = (draft_delta_pp / total_draft_logit) if abs(total_draft_logit) > 1e-6 else 25.0
    scale_25 = logit_scale / 25.0

    lane_1v1 = []
    lane_raw_w: list[float] = []
    for ri, r in enumerate(ROLE_ORDER):
        mc = st.lane_counters.matchup_counter(req.blue[ri], req.red[ri], r)
        rw = float(st.lane_counters.role_win_weight[r])
        raw_w = float(mc["delta_win_pp"])
        lane_raw_w.append(rw * raw_w * scale_25)
        lane_1v1.append({
            "role": r,
            "blue": req.blue[ri],
            "red": req.red[ri],
            "delta_gd15": round(float(mc["delta_gd15"]), 1),
            "delta_win_pp": round(raw_w, 2),
            "weighted_win_pp": 0.0,
            "role_weight": round(rw, 2),
            "phys_gd15": round(float(mc["phys_gd15"]), 1),
            "emp_gd15": round(float(mc["emp_gd15"]), 1),
            "n_games": int(mc["n_games"]),
        })
    lane_target_1d = round(lane_logit * logit_scale, 1)
    for row_l, w1d in zip(lane_1v1, _round_to_target(lane_raw_w, lane_target_1d, 1)):
        row_l["weighted_win_pp"] = w1d

    # Reconciled synergy table rows (1-decimal rows sum IDENTICALLY to the Synergy chip!)
    syn_scale = 0.6 * scale_25
    struct_gd = synergy.get("structural_gd15_by_group", {})
    struct_wp = synergy.get("structural_win_pp_by_group", {})
    synergy_rows: list[dict[str, Any]] = []
    syn_raw_w: list[float] = []
    for k, v in synergy.get("empirical_ally_duos", {}).items():
        comb_gd = float(v["delta_gd15"]) + float(struct_gd.get(f"{k}_duo", 0.0))
        comb_wp = float(v["delta_win_pp"]) + float(struct_wp.get(f"{k}_duo", 0.0))
        syn_raw_w.append(comb_wp * syn_scale)
        synergy_rows.append({
            "unit": k,
            "kind": "duo",
            "blue_champs": v["blue_pair"].split("+"),
            "red_champs": v["red_pair"].split("+"),
            "delta_gd15": round(comb_gd, 1),
            "raw_win_pp": round(comb_wp, 2),
            "weighted_win_pp": 0.0,
            "n_blue": int(v["n_blue"]),
            "n_red": int(v["n_red"]),
        })
    trio_gd = float(struct_gd.get("top_jng_mid_trio", 0.0))
    trio_wp = float(struct_wp.get("top_jng_mid_trio", 0.0))
    syn_raw_w.append(trio_wp * syn_scale)
    synergy_rows.append({
        "unit": "top_jng_mid_trio",
        "kind": "trio",
        "blue_champs": req.blue[:3],
        "red_champs": req.red[:3],
        "delta_gd15": round(trio_gd, 1),
        "raw_win_pp": round(trio_wp, 2),
        "weighted_win_pp": 0.0,
        "n_blue": None,
        "n_red": None,
    })
    cross_items = synergy.get("empirical_cross_counters", {})
    cross_gd = sum(float(v["delta_gd15"]) for v in cross_items.values())
    cross_wp = sum(float(v["delta_win_pp"]) for v in cross_items.values())
    if abs(cross_wp) >= 0.05 or abs(cross_gd) >= 10.0:
        syn_raw_w.append(cross_wp * syn_scale)
        synergy_rows.append({
            "unit": "cross_role",
            "kind": "cross",
            "blue_champs": [req.blue[4], req.blue[1]],
            "red_champs": [req.red[3], req.red[2]],
            "detail": "Support vs Bot & Jungle vs Mid",
            "delta_gd15": round(cross_gd, 1),
            "raw_win_pp": round(cross_wp, 2),
            "weighted_win_pp": 0.0,
            "n_blue": None,
            "n_red": None,
        })
    syn_target_1d = round(syn_logit * logit_scale, 1)
    for row_s, w1d in zip(synergy_rows, _round_to_target(syn_raw_w, syn_target_1d, 1)):
        row_s["weighted_win_pp"] = w1d

    def _member_dict(ch: str, r: str) -> dict[str, Any]:
        m = _default_member(ch, r)
        return {"champion": m.champion, "level": m.level, "role": m.role, "items": list(m.items), "boots": m.boots or "Plated Steelcaps"}

    default_loadouts = {
        "blue": [_member_dict(req.blue[i], ROLE_ORDER[i]) for i in range(5)],
        "red": [_member_dict(req.red[i], ROLE_ORDER[i]) for i in range(5)],
    }

    # 4. Optional Live 10-Champ Item Synergy & Equal-Level 90s Item-Spike Clocks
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

    closed_wp = float(wp_arr[0]) + (
        float(item_synergy.get("net_item_unlock_pp", 0.0))
        if isinstance(item_synergy, dict) and "net_item_unlock_pp" in item_synergy
        else 0.0
    )

    # 5. Per-Pick Marginal Value & Best Replacement for ALL 10 slots (ONE vectorized batch call, ~15ms!)
    base_blue_wp = float(wp_arr[0])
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

    cf_wp_arr = st.copilot._batch_eval_win_and_par(cf_blue, cf_red)[0] if cf_blue else []
    by_slot: dict[tuple[str, int], list[tuple[str, float]]] = {}
    for k, (side_lbl, ri, alt) in enumerate(cf_meta):
        side_wp = float(cf_wp_arr[k]) if side_lbl == "blue" else float(100.0 - cf_wp_arr[k])
        by_slot.setdefault((side_lbl, ri), []).append((alt, side_wp))

    def _grade_from_delta(d_pp: float) -> tuple[str, str]:
        if d_pp >= 2.0:
            return "S", "Draft Anchor"
        if d_pp >= 0.7:
            return "A", "Strong Pick"
        if d_pp >= -0.7:
            return "B", "Solid Fit"
        if d_pp >= -1.8:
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
                "best_alt": best_alt if best_gain >= 0.35 else None,
                "best_alt_gain_pp": round(best_gain, 2),
            })

    best_pick = max(pick_grades, key=lambda x: x["delta_vs_avg_pp"])
    worst_pick = min(pick_grades, key=lambda x: x["delta_vs_avg_pp"])
    exp15 = float(curve_dict["expected_gold"].get(15, 0.0))
    exp25 = float(curve_dict["expected_gold"].get(25, 0.0))
    par25_val = float(curve_dict["gold_par"].get(25, 0.0))
    even40 = float(curve_obj.even_gold_win_pct.get(40, curve_obj.even_gold_win_pct.get(35, 50.0)))
    even15 = float(curve_obj.even_gold_win_pct.get(15, 50.0))

    gold_vs_par_pp = round(gold_logit * logit_scale, 2)
    lane_matchups_pp = round(lane_logit * logit_scale, 2)
    synergy_pp = round(syn_logit * logit_scale, 2)
    items_pp = round(closed_wp - float(wp_arr[0]), 2)

    role_plain = {"top": "Top", "jng": "Jungle", "mid": "Mid", "bot": "Bot", "sup": "Support"}
    best_side_lbl = "Blue" if best_pick["side"] == "blue" else "Red"
    worst_side_lbl = "Blue" if worst_pick["side"] == "blue" else "Red"
    plain_summary = (
        f"{best_side_lbl}'s {best_pick['champion']} ({role_plain[best_pick['role']]}) is the standout pick; "
        f"{worst_side_lbl}'s {worst_pick['champion']} ({role_plain[worst_pick['role']]}) is the biggest draft leak."
    )

    if abs(even40 - 50.0) < 1.5:
        scaler_label = "Even at 40m"
        scaler_detail = "Both comps scale evenly if gold stays flat."
    elif even40 > 50.0:
        scaler_label = f"Blue {even40:.1f}%"
        scaler_detail = f"If gold is even at 40 min, Blue wins {even40:.1f}% of fights."
    else:
        scaler_label = f"Red {(100.0 - even40):.1f}%"
        scaler_detail = f"If gold is even at 40 min, Red wins {(100.0 - even40):.1f}% of fights."

    if abs(par25_val) < 150:
        par_short = "Even (±150g)"
        par_plain = "At 25 min, even gold is a 50/50 game."
    elif par25_val > 0:
        par_short = f"Blue +{round(par25_val):,}g"
        par_plain = f"Blue must lead by +{round(par25_val):,}g at 25 min just to break even."
    else:
        par_short = f"Blue -{round(-par25_val):,}g"
        par_plain = f"Blue can be down {round(-par25_val):,}g at 25 min and still be 50/50."

    fav_side = "Blue" if closed_wp >= 50.0 else "Red"
    fav_pct = closed_wp if closed_wp >= 50.0 else (100.0 - closed_wp)
    exp25_side = "Blue" if exp25 >= 0 else "Red"
    arb_side = "Blue" if arb25_val >= 0 else "Red"
    non_gold_pp = lane_matchups_pp + synergy_pp + items_pp

    # Never leave a contradiction unexplained: if Gold-vs-Par favors one side while
    # 1v1 matchups / synergy / items tip the overall win odds to the other side, say WHY explicitly!
    if (arb25_val > 150 and fav_side == "Red") or (arb25_val < -150 and fav_side == "Blue"):
        reasons: list[str] = []
        sign = 1.0 if fav_side == "Blue" else -1.0
        if sign * lane_matchups_pp >= 0.4:
            reasons.append(f"1v1 matchups ({lane_matchups_pp:+.1f}pp)")
        if sign * synergy_pp >= 0.4:
            reasons.append(f"duo/trio synergy ({synergy_pp:+.1f}pp)")
        if sign * items_pp >= 0.25:
            reasons.append(f"item builds ({items_pp:+.1f}pp)")
        reason_str = " & ".join(reasons) if reasons else f"non-gold matchup edges ({non_gold_pp:+.1f}pp)"
        headline = (
            f"{arb_side} projects +{round(abs(arb25_val)):,}g ahead of its 25m break-even "
            f"({exp25_side} +{round(abs(exp25)):,}g vs {par_short}), but {fav_side}'s {reason_str} tip the win odds."
        )
    else:
        headline = (
            f"{exp25_side} projects +{round(abs(exp25)):,}g by 25 min "
            f"({arb_side} +{round(abs(arb25_val)):,}g ahead of 50/50 par). {par_plain}"
        )

    return {
        "blue": req.blue,
        "red": req.red,
        "summary": {
            "blue_win_pct": round(float(wp_arr[0]), 2),
            "closed_loop_blue_win_pct": round(closed_wp, 2),
            "par_25m_gold": round(float(par25_arr[0]), 0),
            "par_arbitrage_25m": round(arb25_val, 0),
            "par_tax_g_per_min": round(float(curve_obj.par_tax_g_per_min), 1),
            "blue_deficit_tolerance_25m": round(float(curve_obj.gold_deficit_for_even(25, "blue")), 0),
            "even_gold_win_15m": round(even15, 1),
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
                "gold_vs_par_pp": gold_vs_par_pp,
                "lane_matchups_pp": lane_matchups_pp,
                "synergy_pp": synergy_pp,
                "items_pp": items_pp,
            },
        },
        "pick_grades": pick_grades,
        "scaling_curve": curve_dict,
        "lane_counters": lane_1v1,
        "synergy": synergy,
        "synergy_rows": synergy_rows,
        "default_loadouts": default_loadouts,
        "item_synergy": item_synergy,
        "item_spike_clocks": spike_clocks,
    }


@app.post("/api/copilot/pick")
def api_copilot_pick(req: CoPilotPickRequest) -> dict[str, Any]:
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
def api_teams_dna(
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
def api_players_poe(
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
