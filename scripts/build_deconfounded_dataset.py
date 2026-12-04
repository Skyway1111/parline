"""Build Strictly Leak-Free, Champion-Blind Skill-Deconfounded Pro Dataset (2024-2026).

Uses our audited & fixed ``lol-match-predictor`` empirical models (Bagged SkillFilter,
fixed Walk-Forward Region Ratings, fixed Walk-Forward Stat Context / Lane-BT, and
rolling True-WF Player Impact) to predict expected lane stats (GD10/GD15/CSD15/XPD15/GD20/GD25),
expected team gold trajectories, and expected win logits purely from:
  - Pre-game Player Skill (role-specific lane skill + overall impact + combat/vision pillars)
  - Pre-game Team Skill (SkillFilter team strength + region tier + team gold-lead EMA)
  - Side (Blue vs Red)
  - Actual in-game gold/XP (ONLY for the even-gold scaling win offsets)

ZERO champion identities ever enter the deconfounders. Every training observation's
deconfounded residual is strictly out-of-fold (temporal block CV within 2024-2025),
and 2026 is a strict future holdout evaluated using only 2024-2025 deconfounders.

Run with lol-match-predictor's venv (has torch/sklearn/scipy):
    PYTHONPATH=../lol-match-predictor/src ../lol-match-predictor/.venv/bin/python \
        scripts/build_deconfounded_dataset.py
"""

from __future__ import annotations

import csv
import math
import os
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from sklearn.linear_model import RidgeCV

ROOT = Path(__file__).resolve().parents[1]
PRED_ROOT = Path(os.environ.get("PARLINE_PRED_ROOT", str(ROOT.parent / "lol-match-predictor")))
if str(PRED_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PRED_ROOT / "src"))

DB_PATH = PRED_ROOT / "data" / "league_predictor.db"
RAW_DIR = PRED_ROOT / "data" / "raw"
OUT_PATH = ROOT / ".cache" / "deconfounded_pro_2024_2026.npz"

ROLE_ORDER = ("top", "jng", "mid", "bot", "sup")
ROLE_IDX = {r: i for i, r in enumerate(ROLE_ORDER)}


def _f(val: str | None) -> float:
    if val is None or val == "":
        return float("nan")
    try:
        return float(val)
    except ValueError:
        return float("nan")


def _logloss(y: np.ndarray, eta: np.ndarray) -> float:
    return float(np.mean(np.logaddexp(0.0, eta) - y * eta))


def _fit_logistic_l2(X: np.ndarray, y: np.ndarray, l2: float = 5.0) -> np.ndarray:
    """Fit L2-regularized logistic regression (intercept in col 0 unpenalized)."""
    n_cols = X.shape[1]
    pen = np.full(n_cols, l2, dtype=np.float64)
    pen[0] = 0.0

    def obj(w: np.ndarray) -> tuple[float, np.ndarray]:
        z = X @ w
        nll = float(np.sum(np.logaddexp(0.0, z) - y * z))
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -35.0, 35.0)))
        grad = X.T @ (p - y) + pen * w
        return nll + 0.5 * float(np.dot(pen * w, w)), grad

    res = minimize(obj, np.zeros(n_cols), jac=True, method="L-BFGS-B", options={"maxiter": 300})
    return res.x


def _load_games_and_oe(con: sqlite3.Connection) -> dict[str, np.ndarray]:
    """Load all complete 5v5 games from league_predictor.db and join 20m/25m stats from OE CSVs."""
    t0 = time.perf_counter()
    rows_g = con.execute(
        """
        SELECT g.game_id, s.series_id, g.game_no, s.scheduled_ts,
               l.name AS league_name, g.patch, g.duration_s,
               g.blue_team, g.red_team, g.winner
        FROM games g
        JOIN series s ON g.series_id = s.series_id
        JOIN leagues l ON s.league_id = l.league_id
        WHERE g.winner IS NOT NULL AND s.scheduled_ts IS NOT NULL
        ORDER BY s.scheduled_ts, s.series_id, g.game_no
        """
    ).fetchall()

    game_meta: dict[str, tuple] = {}
    ordered_gids: list[str] = []
    for r in rows_g:
        gid = r["game_id"]
        game_meta[gid] = (
            str(r["scheduled_ts"])[:10],
            str(r["league_name"] or ""),
            str(r["patch"] or ""),
            float(r["duration_s"] or 0.0),
            str(r["blue_team"]),
            str(r["red_team"]),
            1 if r["winner"] == r["blue_team"] else 0,
        )
        ordered_gids.append(gid)

    # Load player rows from DB
    gp_map: dict[str, dict[str, dict[int, tuple]]] = defaultdict(lambda: {"b": {}, "r": {}})
    for r in con.execute(
        """
        SELECT game_id, team_id, role, player_id, champion_id,
               golddiffat10, csdiffat10, xpdiffat10,
               golddiffat15, csdiffat15, xpdiffat15
        FROM game_players
        WHERE role IN ('top', 'jng', 'mid', 'bot', 'sup')
        """
    ):
        gid = r["game_id"]
        meta = game_meta.get(gid)
        if meta is None:
            continue
        ri = ROLE_IDX[r["role"]]
        side = "b" if r["team_id"] == meta[4] else ("r" if r["team_id"] == meta[5] else None)
        if side is None:
            continue
        gp_map[gid][side][ri] = (
            str(r["player_id"]),
            str(r["champion_id"]),
            float("nan") if r["golddiffat10"] is None else float(r["golddiffat10"]),
            float("nan") if r["csdiffat10"] is None else float(r["csdiffat10"]),
            float("nan") if r["xpdiffat10"] is None else float(r["xpdiffat10"]),
            float("nan") if r["golddiffat15"] is None else float(r["golddiffat15"]),
            float("nan") if r["csdiffat15"] is None else float(r["csdiffat15"]),
            float("nan") if r["xpdiffat15"] is None else float(r["xpdiffat15"]),
        )

    # Filter complete 5v5 games in chronological order
    valid_gids: list[str] = []
    for gid in ordered_gids:
        entry = gp_map.get(gid)
        if entry and len(entry["b"]) == 5 and len(entry["r"]) == 5:
            valid_gids.append(gid)
    gid_to_idx = {gid: i for i, gid in enumerate(valid_gids)}
    N = len(valid_gids)

    date_iso = np.empty(N, dtype=object)
    date_ord = np.empty(N, dtype=np.int32)
    league = np.empty(N, dtype=object)
    patch = np.empty(N, dtype=object)
    duration_s = np.empty(N, dtype=np.float32)
    blue_team = np.empty(N, dtype=object)
    red_team = np.empty(N, dtype=object)
    blue_won = np.empty(N, dtype=np.float64)

    blue_players = np.empty((N, 5), dtype=object)
    red_players = np.empty((N, 5), dtype=object)
    blue_champs = np.empty((N, 5), dtype=object)
    red_champs = np.empty((N, 5), dtype=object)

    gd10 = np.full((N, 5), np.nan, dtype=np.float32)
    csd10 = np.full((N, 5), np.nan, dtype=np.float32)
    xpd10 = np.full((N, 5), np.nan, dtype=np.float32)
    gd15 = np.full((N, 5), np.nan, dtype=np.float32)
    csd15 = np.full((N, 5), np.nan, dtype=np.float32)
    xpd15 = np.full((N, 5), np.nan, dtype=np.float32)
    gd20 = np.full((N, 5), np.nan, dtype=np.float32)
    csd20 = np.full((N, 5), np.nan, dtype=np.float32)
    xpd20 = np.full((N, 5), np.nan, dtype=np.float32)
    gd25 = np.full((N, 5), np.nan, dtype=np.float32)
    csd25 = np.full((N, 5), np.nan, dtype=np.float32)
    xpd25 = np.full((N, 5), np.nan, dtype=np.float32)
    plates_diff = np.full(N, np.nan, dtype=np.float32)
    grubs_diff = np.full(N, np.nan, dtype=np.float32)
    first_dragon = np.full(N, np.nan, dtype=np.float32)
    first_tower = np.full(N, np.nan, dtype=np.float32)

    for i, gid in enumerate(valid_gids):
        d_s, lg, pt, dur, bt, rt, bw = game_meta[gid]
        date_iso[i] = d_s
        date_ord[i] = date.fromisoformat(d_s).toordinal()
        league[i] = lg
        patch[i] = pt
        duration_s[i] = dur
        blue_team[i] = bt
        red_team[i] = rt
        blue_won[i] = bw
        eb, er = gp_map[gid]["b"], gp_map[gid]["r"]
        for ri in range(5):
            bp, bc, g10, c10, x10, g15, c15, x15 = eb[ri]
            rp, rc, *_ = er[ri]
            blue_players[i, ri] = bp
            red_players[i, ri] = rp
            blue_champs[i, ri] = bc
            red_champs[i, ri] = rc
            gd10[i, ri] = g10
            csd10[i, ri] = c10
            xpd10[i, ri] = x10
            gd15[i, ri] = g15
            csd15[i, ri] = c15
            xpd15[i, ri] = x15

    # Join 20m/25m + plates/grubs/objectives directly from OE CSVs
    for yr in (2024, 2025, 2026):
        csv_path = RAW_DIR / f"oe_{yr}.csv"
        if not csv_path.exists():
            continue
        with csv_path.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("side") != "Blue":
                    continue
                idx = gid_to_idx.get(row["gameid"])
                if idx is None:
                    continue
                pos = row.get("position", "")
                if pos in ROLE_IDX:
                    ri = ROLE_IDX[pos]
                    gd20[idx, ri] = _f(row.get("golddiffat20"))
                    csd20[idx, ri] = _f(row.get("csdiffat20"))
                    xpd20[idx, ri] = _f(row.get("xpdiffat20"))
                    gd25[idx, ri] = _f(row.get("golddiffat25"))
                    csd25[idx, ri] = _f(row.get("csdiffat25"))
                    xpd25[idx, ri] = _f(row.get("xpdiffat25"))
                elif pos == "team":
                    tp, otp = _f(row.get("turretplates")), _f(row.get("opp_turretplates"))
                    if not (math.isnan(tp) or math.isnan(otp)):
                        plates_diff[idx] = tp - otp
                    vg, ovg = _f(row.get("void_grubs")), _f(row.get("opp_void_grubs"))
                    if not (math.isnan(vg) or math.isnan(ovg)):
                        grubs_diff[idx] = vg - ovg
                    fd = _f(row.get("firstdragon"))
                    if not math.isnan(fd):
                        first_dragon[idx] = fd
                    ft = _f(row.get("firsttower"))
                    if not math.isnan(ft):
                        first_tower[idx] = ft

    print(
        f"[1] Loaded {N:,} complete 5v5 games ({date_iso[0]} -> {date_iso[-1]}) in {time.perf_counter()-t0:.1f}s | "
        f"valid gd15={int(np.all(~np.isnan(gd15), axis=1).sum()):,}, "
        f"gd20={int(np.all(~np.isnan(gd20), axis=1).sum()):,}, "
        f"gd25={int(np.all(~np.isnan(gd25), axis=1).sum()):,}"
    )
    return {
        "game_id": np.array(valid_gids, dtype=object),
        "date_iso": date_iso,
        "date_ord": date_ord,
        "league": league,
        "patch": patch,
        "duration_s": duration_s,
        "blue_team": blue_team,
        "red_team": red_team,
        "blue_won": blue_won,
        "blue_players": blue_players,
        "red_players": red_players,
        "blue_champs": blue_champs,
        "red_champs": red_champs,
        "gd10": gd10, "csd10": csd10, "xpd10": xpd10,
        "gd15": gd15, "csd15": csd15, "xpd15": xpd15,
        "gd20": gd20, "csd20": csd20, "xpd20": xpd20,
        "gd25": gd25, "csd25": csd25, "xpd25": xpd25,
        "plates_diff": plates_diff,
        "grubs_diff": grubs_diff,
        "first_dragon": first_dragon,
        "first_tower": first_tower,
    }


def _compute_skill_signals(con: sqlite3.Connection, ds: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Extract strictly pre-game, strictly champion-blind empirical team & player skill signals."""
    from league_predictor.predraft.pipeline.chosen_skill_filter import chosen_skill_filter_backend
    from league_predictor.predraft.ratings.impact_corpus import build_impact_corpus, prepare_impact_window
    from league_predictor.predraft.ratings.player_impact.design import (
        _ALPHA_KEY,
        _BETA_KEY,
        _GAMMA_KEY,
        _assign_columns,
        _build_design,
        _extend_full_history_columns,
        _fit_masked_ridge,
    )
    from league_predictor.predraft.ratings.player_impact.fit import _resolve_player_levels_by_league
    from league_predictor.predraft.ratings.player_impact.recipe import IMPACT_RECIPE, PRIOR_BLOCKS, STAT_CONTEXT_KWARGS
    from league_predictor.predraft.ratings.region_rating import fit_region_ratings
    from league_predictor.predraft.ratings.stat_context import (
        aggregate_prior,
        build_game_context_z,
        load_team_sum_weights,
        team_sum_prior,
        walk_forward_pillar_aggregates,
    )
    from league_predictor.predraft.ratings.stat_context.vocab import _PILLAR_INDEX

    N = len(ds["game_id"])
    dates = [date.fromisoformat(s) for s in ds["date_iso"]]
    date_ord = ds["date_ord"]
    blue_team = ds["blue_team"]
    red_team = ds["red_team"]
    blue_players = ds["blue_players"]
    red_players = ds["red_players"]

    # 2A. Bagged SkillFilter (strictly pre-day replay)
    t0 = time.perf_counter()
    backend = chosen_skill_filter_backend()
    sf_idx = backend.build_index(con, through=date(2026, 11, 29), query_dates=[])
    queries = list(zip(blue_team.tolist(), red_team.tolist(), dates, strict=True))
    sf_derived = sf_idx.derived_features_batch(queries)
    sf_logit = np.array([r["rating_logit_diff"] for r in sf_derived], dtype=np.float64)
    sf_str_b = np.array([r["rating_strength_a"] for r in sf_derived], dtype=np.float64)
    sf_str_r = np.array([r["rating_strength_b"] for r in sf_derived], dtype=np.float64)
    sf_rd = np.array([r["rating_rd"] for r in sf_derived], dtype=np.float64)
    sf_trend_diff = np.array([r["rating_trend_diff"] for r in sf_derived], dtype=np.float64)
    print(
        f"[2A] Bagged SkillFilter pre-game replay ({time.perf_counter()-t0:.1f}s) | "
        f"All LL={_logloss(ds['blue_won'], sf_logit):.4f} | "
        f"2026 LL={_logloss(ds['blue_won'][date_ord >= date(2026,1,1).toordinal()], sf_logit[date_ord >= date(2026,1,1).toordinal()]):.4f}"
    )

    # 2B. Fixed Walk-Forward Stat Context (with fixed role-blind lookup + decayed n_eff shrinkage!)
    t0 = time.perf_counter()
    as_of_max = date(2026, 11, 29)
    sc = build_game_context_z(con, as_of_max, **STAT_CONTEXT_KWARGS)
    weights = load_team_sum_weights(IMPACT_RECIPE.version, expected_build=dict(STAT_CONTEXT_KWARGS))
    wf_60 = walk_forward_pillar_aggregates(sc, half_life_days=60.0, k=20.0)
    # Build per-(player, ordinal_day) strictly pre-game lookup for lane_bt, combat, vision, and combined prior!
    app_prior = np.zeros(len(sc.appearance_players), dtype=np.float64)
    for block, hl in PRIOR_BLOCKS.items():
        agg_b = wf_60 if abs(hl - 60.0) < 1e-6 else walk_forward_pillar_aggregates(sc, half_life_days=hl, k=20.0)
        W = np.zeros((5, len(_PILLAR_INDEX)), dtype=np.float64)
        for ri, rname in enumerate(ROLE_ORDER):
            for pname, pval in weights[block].get(rname, {}).items():
                W[ri, _PILLAR_INDEX[pname]] = pval
        app_prior += np.nansum(np.where(np.isnan(agg_b), 0.0, agg_b) * W[sc.appearance_roles], axis=1)

    laning_col = _PILLAR_INDEX["laning"]
    lane_sup_col = _PILLAR_INDEX["lane"]
    combat_col = _PILLAR_INDEX["combat"]
    vision_col = _PILLAR_INDEX["vision"]

    p_day_lanebt: dict[tuple[str, int], float] = {}
    p_day_combat: dict[tuple[str, int], float] = {}
    p_day_vision: dict[tuple[str, int], float] = {}
    p_day_prior: dict[tuple[str, int], float] = {}
    for i in range(len(sc.appearance_players)):
        pid = sc.player_ids[int(sc.appearance_players[i])]
        d = int(sc.appearance_dates[i])
        ri = int(sc.appearance_roles[i])
        lb_val = wf_60[i, lane_sup_col if ri == 4 else laning_col]
        cb_val = wf_60[i, combat_col]
        vi_val = wf_60[i, vision_col]
        p_day_lanebt[(pid, d)] = 0.0 if math.isnan(lb_val) else float(lb_val)
        p_day_combat[(pid, d)] = 0.0 if math.isnan(cb_val) else float(cb_val)
        p_day_vision[(pid, d)] = 0.0 if math.isnan(vi_val) else float(vi_val)
        p_day_prior[(pid, d)] = float(app_prior[i])

    p_lanebt_b = np.zeros((N, 5), dtype=np.float64)
    p_lanebt_r = np.zeros((N, 5), dtype=np.float64)
    p_combat_b = np.zeros((N, 5), dtype=np.float64)
    p_combat_r = np.zeros((N, 5), dtype=np.float64)
    p_vision_b = np.zeros((N, 5), dtype=np.float64)
    p_vision_r = np.zeros((N, 5), dtype=np.float64)
    p_prior_b = np.zeros((N, 5), dtype=np.float64)
    p_prior_r = np.zeros((N, 5), dtype=np.float64)
    for i in range(N):
        d = int(date_ord[i])
        for ri in range(5):
            bp, rp = blue_players[i, ri], red_players[i, ri]
            p_lanebt_b[i, ri] = p_day_lanebt.get((bp, d), 0.0)
            p_lanebt_r[i, ri] = p_day_lanebt.get((rp, d), 0.0)
            p_combat_b[i, ri] = p_day_combat.get((bp, d), 0.0)
            p_combat_r[i, ri] = p_day_combat.get((rp, d), 0.0)
            p_vision_b[i, ri] = p_day_vision.get((bp, d), 0.0)
            p_vision_r[i, ri] = p_day_vision.get((rp, d), 0.0)
            p_prior_b[i, ri] = p_day_prior.get((bp, d), 0.0)
            p_prior_r[i, ri] = p_day_prior.get((rp, d), 0.0)
    print(f"[2B] Walk-forward Stat Context + Lane-BT extracted ({time.perf_counter()-t0:.1f}s)")

    # 2C. Walk-Forward Fixed Region Ratings + Rolling True-WF Player Impact (every 90 days!)
    t0 = time.perf_counter()
    corpus = build_impact_corpus(con)
    reg_b = np.zeros(N, dtype=np.float64)
    reg_r = np.zeros(N, dtype=np.float64)
    p_imp_b = np.zeros((N, 5), dtype=np.float64)
    p_imp_r = np.zeros((N, 5), dtype=np.float64)
    imp_eta = np.zeros(N, dtype=np.float64)

    # 90-day rolling cutoffs from 2024-04-01 through 2026-10-01
    cutoffs: list[date] = []
    cur = date(2024, 4, 1)
    while cur < date(2026, 11, 29):
        cutoffs.append(cur)
        cur = cur + timedelta(days=90)
    cutoffs.append(date(2026, 12, 31))

    for ci in range(len(cutoffs) - 1):
        c_start, c_end = cutoffs[ci], cutoffs[ci + 1]
        mask = (date_ord >= c_start.toordinal()) & (date_ord < c_end.toordinal())
        if not mask.any():
            continue
        rr = fit_region_ratings(con, through=c_start)
        region, _, _ = _resolve_player_levels_by_league(con, c_start, rr)

        # Fit strictly leak-free Player Impact on < c_start using true per-game pre-game priors!
        games_w, hist_roles = prepare_impact_window(corpus, as_of_date=c_start, window_months=IMPACT_RECIPE.influence_window_months)
        if len(games_w) < 200:
            continue
        q_games, p_role = prepare_impact_window(corpus, as_of_date=c_start, window_months=IMPACT_RECIPE.qualification_window_months)
        col_idx, colkey_of, _, _ = _assign_columns(q_games, p_role, IMPACT_RECIPE.min_games)
        col_scale = dict.fromkeys(colkey_of, 1.0)
        col_idx, colkey_of, col_scale = _extend_full_history_columns(
            games_w, hist_roles,
            recent_col_index=col_idx, recent_colkey_of=colkey_of,
            history_buckets_per_role=IMPACT_RECIPE.history_buckets_per_role,
        )
        for key in (_GAMMA_KEY, _ALPHA_KEY, _BETA_KEY):
            col_idx[key] = len(col_idx)
        X, y_w, sw = _build_design(
            games_w, col_idx, colkey_of, {}, IMPACT_RECIPE.half_life_days,
            column_scale_of=col_scale, region=region,
        )
        # Inject strictly per-game pre-game walk-forward prior gap into gamma col!
        X_lil = X.tolil()
        gcol = col_idx[_GAMMA_KEY]
        c_ord = c_start.toordinal()
        for gi, g in enumerate(games_w):
            d_ord = c_ord - int(round(g.days_before_asof))
            pg = sum(p_day_prior.get((p, d_ord), 0.0) for p in g.team1_players) - sum(
                p_day_prior.get((p, d_ord), 0.0) for p in g.team2_players
            )
            X_lil[gi, gcol] = pg
        X = X_lil.tocsr()
        pen_mask = np.ones(len(col_idx))
        for key in (_GAMMA_KEY, _ALPHA_KEY, _BETA_KEY):
            pen_mask[col_idx[key]] = 0.0
        theta = _fit_masked_ridge(X, y_w, sw, lam=20.0, penalty_mask=pen_mask)
        gamma_k = float(theta[gcol])
        alpha_k = float(theta[col_idx[_ALPHA_KEY]])

        # Score every game in [c_start, c_end) strictly out-of-sample using pre-block delta + live pre-game prior!
        idxs = np.flatnonzero(mask)
        for idx in idxs:
            yr = dates[idx].year
            rb = rr.rating(rr.league_of(str(blue_team[idx]), yr))
            rr_v = rr.rating(rr.league_of(str(red_team[idx]), yr))
            reg_b[idx] = rb
            reg_r[idx] = rr_v
            for ri in range(5):
                bp, rp = blue_players[idx, ri], red_players[idx, ri]
                bk = colkey_of.get(bp)
                rk = colkey_of.get(rp)
                b_delta = col_scale.get(bp, 1.0) * float(theta[col_idx[bk]]) if bk is not None else 0.0
                r_delta = col_scale.get(rp, 1.0) * float(theta[col_idx[rk]]) if rk is not None else 0.0
                b_val = gamma_k * p_prior_b[idx, ri] + b_delta + alpha_k * region.share(bp)
                r_val = gamma_k * p_prior_r[idx, ri] + r_delta + alpha_k * region.share(rp)
                p_imp_b[idx, ri] = b_val
                p_imp_r[idx, ri] = r_val
            imp_eta[idx] = float(p_imp_b[idx].sum() - p_imp_r[idx].sum())

    m26 = date_ord >= date(2026, 1, 1).toordinal()
    print(
        f"[2C] Walk-Forward Region + Rolling Player Impact ({time.perf_counter()-t0:.1f}s) | "
        f"2026 Impact-only LL={_logloss(ds['blue_won'][m26], imp_eta[m26]):.4f}"
    )

    # 2D. Online Pre-Game Opponent-Adjusted Lane Stat Ratings (day-batched, 60d HL, decayed n_eff!)
    t0 = time.perf_counter()
    hl = 60.0
    k_p = 15.0
    k_t = 12.0
    t0_ord = int(date_ord[0])

    # Player-role online trackers for gd10, gd15, csd15, xpd15
    p_stats = {
        name: (defaultdict(float), defaultdict(float))  # (num, den) keyed by (pid, ri)
        for name in ("gd10", "gd15", "csd15", "xpd15")
    }
    t_stats = {
        name: (defaultdict(float), defaultdict(float))  # keyed by team_id
        for name in ("tgd10", "tgd15", "tgd20", "tgd25")
    }

    p_ema_b = {name: np.zeros((N, 5), dtype=np.float64) for name in p_stats}
    p_ema_r = {name: np.zeros((N, 5), dtype=np.float64) for name in p_stats}
    t_ema_b = {name: np.zeros(N, dtype=np.float64) for name in t_stats}
    t_ema_r = {name: np.zeros(N, dtype=np.float64) for name in t_stats}

    raw_p = {"gd10": ds["gd10"], "gd15": ds["gd15"], "csd15": ds["csd15"], "xpd15": ds["xpd15"]}
    raw_t = {
        "tgd10": np.sum(ds["gd10"], axis=1),
        "tgd15": np.sum(ds["gd15"], axis=1),
        "tgd20": np.sum(ds["gd20"], axis=1),
        "tgd25": np.sum(ds["gd25"], axis=1),
    }

    boundaries = np.flatnonzero(np.diff(date_ord)) + 1
    for group in np.split(np.arange(N), boundaries):
        d = int(date_ord[group[0]])
        scale = 2.0 ** ((d - t0_ord) / hl)

        # 1. Read strictly pre-day ratings
        for idx in group:
            bt, rt = str(blue_team[idx]), str(red_team[idx])
            for name, (num, den) in t_stats.items():
                db, dr = den[bt], den[rt]
                ne_b, ne_r = db / scale, dr / scale
                t_ema_b[name][idx] = (num[bt] / db) * (ne_b / (ne_b + k_t)) if db > 0 else 0.0
                t_ema_r[name][idx] = (num[rt] / dr) * (ne_r / (ne_r + k_t)) if dr > 0 else 0.0
            for ri in range(5):
                kb = (str(blue_players[idx, ri]), ri)
                kr = (str(red_players[idx, ri]), ri)
                for name, (num, den) in p_stats.items():
                    db, dr = den[kb], den[kr]
                    ne_b, ne_r = db / scale, dr / scale
                    p_ema_b[name][idx, ri] = (num[kb] / db) * (ne_b / (ne_b + k_p)) if db > 0 else 0.0
                    p_ema_r[name][idx, ri] = (num[kr] / dr) * (ne_r / (ne_r + k_p)) if dr > 0 else 0.0

        # 2. End-of-day opponent-adjusted update
        for idx in group:
            bt, rt = str(blue_team[idx]), str(red_team[idx])
            for name, (num, den) in t_stats.items():
                v = float(raw_t[name][idx])
                if not math.isnan(v):
                    # Opponent-adjusted performance: margin + opponent's pre-game rating!
                    adj_b = v + t_ema_r[name][idx]
                    adj_r = -v + t_ema_b[name][idx]
                    num[bt] += adj_b * scale
                    den[bt] += scale
                    num[rt] += adj_r * scale
                    den[rt] += scale
            for ri in range(5):
                kb = (str(blue_players[idx, ri]), ri)
                kr = (str(red_players[idx, ri]), ri)
                for name, (num, den) in p_stats.items():
                    v = float(raw_p[name][idx, ri])
                    if not math.isnan(v):
                        adj_b = v + p_ema_r[name][idx, ri]
                        adj_r = -v + p_ema_b[name][idx, ri]
                        num[kb] += adj_b * scale
                        den[kb] += scale
                        num[kr] += adj_r * scale
                        den[kr] += scale

    print(f"[2D] Online Opponent-Adjusted Lane & Team Stat Ratings computed ({time.perf_counter()-t0:.1f}s)")
    return {
        "sf_logit": sf_logit,
        "sf_str_b": sf_str_b,
        "sf_str_r": sf_str_r,
        "sf_rd": sf_rd,
        "sf_trend_diff": sf_trend_diff,
        "reg_b": reg_b,
        "reg_r": reg_r,
        "p_lanebt_b": p_lanebt_b, "p_lanebt_r": p_lanebt_r,
        "p_combat_b": p_combat_b, "p_combat_r": p_combat_r,
        "p_vision_b": p_vision_b, "p_vision_r": p_vision_r,
        "p_imp_b": p_imp_b, "p_imp_r": p_imp_r,
        "imp_eta": imp_eta,
        "p_gd10_b": p_ema_b["gd10"], "p_gd10_r": p_ema_r["gd10"],
        "p_gd15_b": p_ema_b["gd15"], "p_gd15_r": p_ema_r["gd15"],
        "p_csd15_b": p_ema_b["csd15"], "p_csd15_r": p_ema_r["csd15"],
        "p_xpd15_b": p_ema_b["xpd15"], "p_xpd15_r": p_ema_r["xpd15"],
        "t_gd10_b": t_ema_b["tgd10"], "t_gd10_r": t_ema_r["tgd10"],
        "t_gd15_b": t_ema_b["tgd15"], "t_gd15_r": t_ema_r["tgd15"],
        "t_gd20_b": t_ema_b["tgd20"], "t_gd20_r": t_ema_r["tgd20"],
        "t_gd25_b": t_ema_b["tgd25"], "t_gd25_r": t_ema_r["tgd25"],
    }


def _fit_oof_deconfounders(ds: dict[str, np.ndarray], sk: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Fit strictly OOF (5-block temporal CV on 2024-2025; test on 2026) champion-blind deconfounders."""
    N = len(ds["game_id"])
    date_ord = ds["date_ord"]
    # Require >= 90 days warmup in early 2024 before trusting skill priors for calibration;
    # still produce predictions for all rows, and mark is_train / is_test cleanly!
    is_train = (date_ord >= date(2024, 4, 1).toordinal()) & (date_ord < date(2026, 1, 1).toordinal())
    is_test = date_ord >= date(2026, 1, 1).toordinal()

    # 5 temporal folds inside is_train so every training game's expected stat is strictly OOF!
    train_idxs = np.flatnonzero(is_train)
    train_folds = np.array_split(train_idxs, 5)
    test_idxs = np.flatnonzero(is_test)
    warm_idxs = np.flatnonzero(date_ord < date(2024, 4, 1).toordinal())

    sf_logit = sk["sf_logit"]
    sf_str_diff = sk["sf_str_b"] - sk["sf_str_r"]
    sf_str_sum = sk["sf_str_b"] + sk["sf_str_r"]
    reg_diff = sk["reg_b"] - sk["reg_r"]
    imp_diff = sk["p_imp_b"] - sk["p_imp_r"]  # (N, 5)
    imp_team = sk["imp_eta"]
    lanebt_diff = sk["p_lanebt_b"] - sk["p_lanebt_r"]
    combat_diff = sk["p_combat_b"] - sk["p_combat_r"]
    vision_diff = sk["p_vision_b"] - sk["p_vision_r"]
    pgd10_diff = sk["p_gd10_b"] - sk["p_gd10_r"]
    pgd15_diff = sk["p_gd15_b"] - sk["p_gd15_r"]
    pcsd15_diff = sk["p_csd15_b"] - sk["p_csd15_r"]
    pxpd15_diff = sk["p_xpd15_b"] - sk["p_xpd15_r"]
    tgd10_diff = sk["t_gd10_b"] - sk["t_gd10_r"]
    tgd15_diff = sk["t_gd15_b"] - sk["t_gd15_r"]
    tgd20_diff = sk["t_gd20_b"] - sk["t_gd20_r"]
    tgd25_diff = sk["t_gd25_b"] - sk["t_gd25_r"]

    def _oof_ridge(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float, float]:
        pred = np.full(N, np.nan, dtype=np.float64)
        valid = ~np.isnan(y)
        alphas = np.logspace(0, 5, 16)
        # 5-fold temporal OOF on train
        for fi in range(5):
            va = train_folds[fi]
            tr = np.concatenate([train_folds[j] for j in range(5) if j != fi])
            tr = tr[valid[tr]]
            m = RidgeCV(alphas=alphas, fit_intercept=True)
            m.fit(X[tr], y[tr])
            pred[va] = m.predict(X[va])
        # Fit on all train -> predict test (and warmup)
        tr_all = train_idxs[valid[train_idxs]]
        m_full = RidgeCV(alphas=alphas, fit_intercept=True)
        m_full.fit(X[tr_all], y[tr_all])
        pred[test_idxs] = m_full.predict(X[test_idxs])
        if warm_idxs.size:
            pred[warm_idxs] = m_full.predict(X[warm_idxs])

        # Compute OOS R2 on train-OOF and 2026 test
        def _r2(idxs: np.ndarray) -> float:
            m_v = valid[idxs] & ~np.isnan(pred[idxs])
            yy, pp = y[idxs[m_v]], pred[idxs[m_v]]
            return float(1.0 - np.sum((yy - pp) ** 2) / max(1e-9, np.sum((yy - yy.mean()) ** 2)))

        return pred, _r2(train_idxs), _r2(test_idxs)

    # 1. Per-role Lane Deconfounders (gd10, gd15, csd15, xpd15)
    out: dict[str, np.ndarray] = {"is_train": is_train, "is_test": is_test}
    print("\n[3A] CHAMPION-BLIND LANE DECONFOUNDERS (OOF 2024-25 -> Strict Holdout 2026)")
    for target_name in ("gd10", "gd15", "csd15", "xpd15"):
        exp_arr = np.full((N, 5), np.nan, dtype=np.float32)
        res_arr = np.full((N, 5), np.nan, dtype=np.float32)
        r2_strs = []
        for ri, rname in enumerate(ROLE_ORDER):
            # Antisymmetric skill features for role ri + team/jungle/partner context!
            partner_ri = 4 if ri == 3 else (3 if ri == 4 else 1)  # bot<->sup, solo<->jng
            X_r = np.column_stack([
                sf_logit,
                sf_str_diff,
                sf_logit * np.abs(sf_logit),
                sf_str_diff * sf_str_sum,
                reg_diff,
                imp_team,
                imp_diff[:, ri],
                imp_diff[:, partner_ri],
                lanebt_diff[:, ri],
                lanebt_diff[:, partner_ri],
                combat_diff[:, ri],
                vision_diff[:, ri],
                pgd10_diff[:, ri] / 500.0,
                pgd15_diff[:, ri] / 500.0,
                pcsd15_diff[:, ri] / 15.0,
                pxpd15_diff[:, ri] / 500.0,
                tgd15_diff / 1500.0,
                sk["sf_trend_diff"],
            ])
            y_r = ds[target_name][:, ri].astype(np.float64)
            p_r, r2_tr, r2_te = _oof_ridge(X_r, y_r)
            exp_arr[:, ri] = p_r.astype(np.float32)
            res_arr[:, ri] = (y_r - p_r).astype(np.float32)
            r2_strs.append(f"{rname}:{r2_tr:.3f}/{r2_te:.3f}")
        out[f"exp_{target_name}"] = exp_arr
        out[f"deconf_{target_name}"] = res_arr
        print(f"  {target_name:6s} R² (trainOOF/2026): {' | '.join(r2_strs)}")

    # 2. Team Gold Trajectory Deconfounders (10m, 15m, 20m, 25m)
    print("\n[3B] CHAMPION-BLIND TEAM GOLD DECONFOUNDERS (10m -> 25m)")
    X_team = np.column_stack([
        sf_logit,
        sf_str_diff,
        sf_logit * np.abs(sf_logit),
        reg_diff,
        imp_team,
        imp_diff,
        lanebt_diff,
        combat_diff.mean(axis=1),
        tgd10_diff / 1000.0,
        tgd15_diff / 1500.0,
        tgd20_diff / 2500.0,
        tgd25_diff / 3500.0,
        pgd15_diff / 500.0,
        sk["sf_trend_diff"],
    ])
    for m, arr in ((10, ds["gd10"]), (15, ds["gd15"]), (20, ds["gd20"]), (25, ds["gd25"])):
        tgd = np.sum(arr.astype(np.float64), axis=1)  # NaN if any role missing
        p_t, r2_tr, r2_te = _oof_ridge(X_team, tgd)
        out[f"team_gd{m}"] = tgd.astype(np.float32)
        out[f"exp_team_gd{m}"] = p_t.astype(np.float32)
        out[f"deconf_team_gd{m}"] = (tgd - p_t).astype(np.float32)
        print(f"  team_gd{m:2d} R² (trainOOF/2026): {r2_tr:.3f} / {r2_te:.3f} | 2026 MAE={np.nanmean(np.abs(tgd[test_idxs]-p_t[test_idxs])):.0f}g")

    # 3. Win / Even-Gold Scaling Offset Deconfounders (Pre-game, 10m, 15m, 20m, 25m, Late 30m+/34m+)
    print("\n[3C] CHAMPION-BLIND WIN & EVEN-GOLD SCALING OFFSETS (OOF 2024-25 -> 2026)")
    y_win = ds["blue_won"]
    X_pre = np.column_stack([
        np.ones(N),  # Blue-side intercept!
        sf_logit,
        sf_str_diff,
        reg_diff,
        imp_team,
        lanebt_diff.mean(axis=1),
        tgd15_diff / 2000.0,
        sk["sf_trend_diff"],
    ])

    def _oof_logistic(X: np.ndarray, valid_mask: np.ndarray, l2: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
        eta = np.full(N, np.nan, dtype=np.float64)
        for fi in range(5):
            va = train_folds[fi]
            tr = np.concatenate([train_folds[j] for j in range(5) if j != fi])
            tr = tr[valid_mask[tr]]
            w = _fit_logistic_l2(X[tr], y_win[tr], l2=l2)
            eta[va] = X[va] @ w
        tr_all = train_idxs[valid_mask[train_idxs]]
        w_full = _fit_logistic_l2(X[tr_all], y_win[tr_all], l2=l2)
        eta[test_idxs] = X[test_idxs] @ w_full
        if warm_idxs.size:
            eta[warm_idxs] = X[warm_idxs] @ w_full
        return eta, w_full

    eta_pre, w_pre = _oof_logistic(X_pre, np.ones(N, dtype=bool), l2=10.0)
    out["eta_pregame"] = eta_pre.astype(np.float32)
    print(
        f"  Pre-game Skill+Side  | trainOOF LL={_logloss(y_win[train_idxs], eta_pre[train_idxs]):.4f} "
        f"| 2026 OOS LL={_logloss(y_win[test_idxs], eta_pre[test_idxs]):.4f} "
        f"(Acc={( (eta_pre[test_idxs]>0)==y_win[test_idxs] ).mean()*100:.2f}%, BlueBias={w_pre[0]:+.3f})"
    )

    beta_gold_by_t: dict[int, float] = {}
    for m, gd_arr, xp_arr in (
        (10, ds["gd10"], ds["xpd10"]),
        (15, ds["gd15"], ds["xpd15"]),
        (20, ds["gd20"], ds["xpd20"]),
        (25, ds["gd25"], ds["xpd25"]),
    ):
        tgd = np.sum(gd_arr.astype(np.float64), axis=1) / 1000.0
        txp = np.sum(xp_arr.astype(np.float64), axis=1) / 1000.0
        valid_m = (~np.isnan(tgd)) & (~np.isnan(txp)) & (ds["duration_s"] >= m * 60)
        # Team-gold offset (cleanest Gold-Par denominator beta_t!)
        X_m = np.column_stack([
            np.ones(N),
            sf_logit,
            imp_team,
            reg_diff,
            np.nan_to_num(tgd),
        ])
        eta_m, w_m = _oof_logistic(X_m, valid_m, l2=10.0)
        out[f"eta_win_{m}m"] = np.where(valid_m, eta_m, np.nan).astype(np.float32)
        beta_gold_by_t[m] = float(w_m[4])
        # Also Role-Gold + Role-XP offset (sharpest scaling residual isolation!)
        X_mr = np.column_stack([
            np.ones(N),
            sf_logit,
            imp_team,
            reg_diff,
            np.nan_to_num(gd_arr.astype(np.float64)) / 1000.0,
            np.nan_to_num(xp_arr.astype(np.float64)) / 1000.0,
        ])
        eta_mr, _ = _oof_logistic(X_mr, valid_m, l2=10.0)
        out[f"eta_win_role_{m}m"] = np.where(valid_m, eta_mr, np.nan).astype(np.float32)

        te_v = test_idxs[valid_m[test_idxs]]
        print(
            f"  @{m:2d}m Skill+GD({m}m)   | 2026 LL={_logloss(y_win[te_v], eta_m[te_v]):.4f} "
            f"(role+XP LL={_logloss(y_win[te_v], eta_mr[te_v]):.4f}) | beta_gold={w_m[4]:.3f}/1k | n_2026={len(te_v):,}"
        )

    # Late-game (>=30m and >=34m) conditioned on Skill + Side + GD(25m)
    tgd25 = np.sum(ds["gd25"].astype(np.float64), axis=1) / 1000.0
    for min_m in (30, 34):
        valid_l = (~np.isnan(tgd25)) & (ds["duration_s"] >= min_m * 60)
        X_l = np.column_stack([np.ones(N), sf_logit, imp_team, reg_diff, np.nan_to_num(tgd25)])
        eta_l, w_l = _oof_logistic(X_l, valid_l, l2=10.0)
        out[f"eta_win_late{min_m}"] = np.where(valid_l, eta_l, np.nan).astype(np.float32)
        te_v = test_idxs[valid_l[test_idxs]]
        print(
            f"  Late>={min_m}m (+GD25)  | 2026 LL={_logloss(y_win[te_v], eta_l[te_v]):.4f} "
            f"| beta_gd25={w_l[4]:.3f}/1k | n_2026={len(te_v):,}"
        )

    out["beta_gold_10_15_20_25"] = np.array(
        [beta_gold_by_t[10], beta_gold_by_t[15], beta_gold_by_t[20], beta_gold_by_t[25]],
        dtype=np.float64,
    )
    return out


def main() -> None:
    t_all = time.perf_counter()
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row

    ds = _load_games_and_oe(con)
    sk = _compute_skill_signals(con, ds)
    dc = _fit_oof_deconfounders(ds, sk)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {}
    # Save compactly (convert object string arrays to unicode arrays so allow_pickle=False works!)
    for d in (ds, sk, dc):
        for k, v in d.items():
            if v.dtype == object:
                payload[k] = v.astype(str)
            else:
                payload[k] = v
    np.savez_compressed(OUT_PATH, **payload)
    print(f"\nSaved leak-free deconfounded dataset -> {OUT_PATH} ({OUT_PATH.stat().st_size/1024/1024:.2f} MB) in {time.perf_counter()-t_all:.1f}s")


if __name__ == "__main__":
    main()
