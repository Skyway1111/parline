"""Calibrate the universal physics & Markov resource-transition weights (zero champion-ID parameters).

  A. lane GD15 per role            ridge on skill-deconfounded role gold (LCO-tuned)
  B. team gold & Markov transitions
       - team gold at 10/15/20/25m ridge on skill-deconfounded team gold
       - U_{0->15}  early resource logit  V_15 - E[V_15 | Skill]          (LCO-tuned ridge)
       - U_{15->25} mid resource transit  V_25 - E[V_25 | Skill,G15,XP15] (LCO-tuned ridge)
  C. 5v5 win given the gold state  joint sign-constrained logit w(t) + Markov transition decay (t < 25m)
  D. pre-game win                  50/50 blend of direct ridge logit + 3-stage Markov chain (U_0_15, U_15_25, ev25)

Every fit weights games by recency (HALF_LIFE_D). Validation is walk-forward: each quarter from 2025 on is
scored with weights fitted only on earlier games. The shipped weights are fitted on every game.

    ../lol-match-predictor/.venv/bin/python scripts/calibrate_physics_laws.py
"""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize
from sklearn.linear_model import RidgeCV

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from parline.physics.engine import (  # noqa: E402
    LANE_COMMON_FEATURES,
    LANE_EXTRA_FEATURES,
    LANE_GD15_CAPS,
    MARKOV_EXTRA_FEATURES,
    TEAM_GD_FEATURE_NAMES,
    TF5V5_FEATURE_NAMES,
    PurePhysicsEngine,
)
from parline.roles import ROLE_ORDER  # noqa: E402

DECONF_NPZ = ROOT / ".cache" / "deconfounded_pro_2024_2026.npz"
OUT_WEIGHTS = ROOT / "data" / "physics_weights_v2.json"

HALF_LIFE_D = 180.0
REFIT_MONTHS = 3
MINUTES = (10, 15, 20, 25)
# (horizon, tau, loss weight) of the joint 5v5 fit; the offset is the champion-blind skill + gold baseline
SLICES = (("15m", 0.0, 0.45), ("25m", 0.5, 0.90), ("30m+", 0.8, 0.85), ("34m+", 1.0, 1.15))
REPORT_HORIZONS = ("pregame", "10m", "15m", "20m", "25m", "30m+", "34m+")
MANUAL_RUBRIC = ("team_utility_budget", "dmg_overinvest_tax")  # fed by champion_attributes.json
FREE_SIGN = {"global_reach", "team_gold_elast"}
ZERO_EARLY = {"ornn_masterwork", "assassin_vs_def_wall"}
NO_SMOOTH = {"global_reach", "assassin_vs_def_wall"}
L2_MARKOV_PRE = 1000.0
L2_MARKOV_15M = 4000.0


def _rank_corr(x: np.ndarray, y: np.ndarray, *, rank: bool) -> float:
    m = np.isfinite(x) & np.isfinite(y)
    x, y = x[m], y[m]
    if len(x) < 3:
        return 0.0
    if rank:
        x, y = np.argsort(np.argsort(x)).astype(np.float64), np.argsort(np.argsort(y)).astype(np.float64)
    x, y = x - x.mean(), y - y.mean()
    den = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return float((x * y).sum() / den) if den > 1e-12 else 0.0


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    return _rank_corr(x, y, rank=True)


def pearson(x: np.ndarray, y: np.ndarray) -> float:
    return _rank_corr(x, y, rank=False)


def nll(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    return np.logaddexp(0.0, z) - y * z


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35.0, 35.0)))


def fit_logit(
    X: np.ndarray,
    y: np.ndarray,
    off: np.ndarray,
    sw: np.ndarray,
    l2: float,
    bounds: list[tuple[float | None, float | None]] | None = None,
) -> np.ndarray:
    def obj(w: np.ndarray) -> tuple[float, np.ndarray]:
        z = off + X @ w
        return float(np.sum(sw * nll(y, z)) + 0.5 * l2 * (w @ w)), X.T @ (sw * (sigmoid(z) - y)) + l2 * w

    return minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B", bounds=bounds).x


def lco_ridge_lco_oof(
    X: np.ndarray,
    y: np.ndarray,
    sw: np.ndarray,
    ib_m: np.ndarray,
    ir_m: np.ndarray,
    cf_inner: np.ndarray,
    alphas: np.ndarray,
    n_inner: int = 15,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Select L2 strength by 15-fold Leave-Champions-Out CV and return LCO-OOF predictions + full coef."""
    n, d = X.shape
    sd = np.maximum(X.std(axis=0), 1e-4)
    Xs = X / sd
    eye = np.eye(d)
    folds = []
    for fk in range(n_inner):
        has = np.any(cf_inner[ib_m] == fk, axis=1) | np.any(cf_inner[ir_m] == fk, axis=1)
        tr, va = ~has, has
        if tr.sum() >= 250 and va.sum() >= 50:
            Xt, yt, wt = Xs[tr], y[tr], sw[tr]
            folds.append((Xt.T @ (Xt * wt[:, None]), Xt.T @ (wt * yt), va))
    best_a, best_mse = float(alphas[-1]), float("inf")
    for a in alphas:
        mse = sum(float(sw[va] @ (y[va] - Xs[va] @ np.linalg.solve(G + a * eye, g)) ** 2) for G, g, va in folds)
        if mse < best_mse:
            best_mse, best_a = mse, float(a)
    oof_s, oof_c = np.zeros(n, dtype=np.float64), np.zeros(n, dtype=np.float64)
    for G, g, va in folds:
        w = np.linalg.solve(G + best_a * eye, g)
        oof_s[va] += Xs[va] @ w
        oof_c[va] += 1.0
    w_full = np.linalg.solve(Xs.T @ (Xs * sw[:, None]) + best_a * eye, Xs.T @ (sw * y)) / sd
    oof = np.where(oof_c > 0, oof_s / np.maximum(oof_c, 1.0), X @ w_full)
    return oof, w_full, best_a


def main() -> None:
    t0 = time.perf_counter()
    eng = PurePhysicsEngine(ROOT / "data", weights_path=ROOT / "data" / "__nonexistent__.json")
    data = np.load(DECONF_NPZ, allow_pickle=False)
    blue_champs, red_champs = data["blue_champs"], data["red_champs"]
    N, NC, D = len(blue_champs), len(eng.champions), len(TF5V5_FEATURE_NAMES)
    ib, ir = eng._encode_batch(blue_champs.tolist(), red_champs.tolist())
    date_ord = data["date_ord"].astype(np.int64)
    use = (data["is_train"] | data["is_test"]).astype(bool) & np.all(ib < eng.unknown_id, axis=1) & np.all(ir < eng.unknown_id, axis=1)
    Y25, Y26 = date(2025, 1, 1).toordinal(), date(2026, 1, 1).toordinal()
    end = int(date_ord[use].max()) + 1
    pre25, in25, in26 = use & (date_ord < Y25), use & (date_ord >= Y25) & (date_ord < Y26), use & (date_ord >= Y26)
    pre26 = pre25 | in25
    y_win = data["blue_won"].astype(np.float64)
    dur = data["duration_s"].astype(np.float64)
    ones, z0 = np.ones(N), np.zeros(N)

    print(
        f"PARLINE PHYSICS + MARKOV CALIBRATION | {int(use.sum()):,} games "
        f"{date.fromordinal(int(date_ord[use].min()))} -> {date.fromordinal(end - 1)} "
        f"| half-life {HALF_LIFE_D:.0f}d, refit every {REFIT_MONTHS} months"
    )

    rng = np.random.default_rng(42)
    champ_folds_5 = rng.integers(0, 5, size=NC + 1)
    champ_folds_20 = rng.integers(0, 20, size=NC + 1)
    champ_folds_15 = np.random.default_rng(123).integers(0, 15, size=NC + 1)
    has5 = [np.any(champ_folds_5[ib] == k, axis=1) | np.any(champ_folds_5[ir] == k, axis=1) for k in range(5)]

    # ---------------- weight-independent features and targets ----------------
    gp_diff = eng.gold_passive_15m[ib] - eng.gold_passive_15m[ir]
    deconf_gd15 = data["deconf_gd15"].astype(np.float64)
    X_lane = [eng.lane_physics_features(ib, ir, ri) for ri in range(5)]
    y_lane = deconf_gd15 - gp_diff
    units = eng.evaluate_units_skirmish(ib, ir)
    X_tg_static = eng.team_gold_static_features(ib, ir, units)
    X_mk_ex = eng.markov_transition_extras(ib, ir)
    y_tgd = {m: data[f"deconf_team_gd{m}"].astype(np.float64) for m in MINUTES}

    tgd15 = np.nan_to_num(data["team_gd15"].astype(np.float64))
    tgd20 = np.nan_to_num(data["team_gd20"].astype(np.float64))
    tgd25 = np.nan_to_num(data["team_gd25"].astype(np.float64))
    X_tf15 = eng.teamfight_5v5_physics_features(ib, ir, 15, tgd15)[0]
    X_tf20 = eng.teamfight_5v5_physics_features(ib, ir, 20, tgd20)[0]
    X_tf25 = eng.teamfight_5v5_physics_features(ib, ir, 25, tgd25)[0]
    X_tf35 = eng.teamfight_5v5_physics_features(ib, ir, 35, tgd25)[0]
    X_ev15 = eng.teamfight_5v5_physics_features(ib, ir, 15, z0)[0]
    X_ev25 = eng.teamfight_5v5_physics_features(ib, ir, 25, z0)[0]
    X_ev35 = eng.teamfight_5v5_physics_features(ib, ir, 35, z0)[0]
    X_at = {"15m": X_tf15, "25m": X_tf25, "30m+": X_tf35, "34m+": X_tf35}
    eta = {
        "10m": data["eta_win_role_10m"], "15m": data["eta_win_role_15m"], "20m": data["eta_win_role_20m"],
        "25m": data["eta_win_role_25m"], "30m+": data["eta_win_late30"], "34m+": data["eta_win_late34"],
        "pregame": data["eta_pregame"],
    }
    eta = {k: v.astype(np.float64) for k, v in eta.items()}

    # Champion-blind resource-value states for Markov transitions (zero survivorship bias for games ending <25m!)
    V15 = eta["15m"].copy()
    V25 = eta["25m"].copy()
    ended_pre25 = (~np.isfinite(V25)) & (dur < 1500.0) & (dur > 0)
    V25[ended_pre25] = np.where(y_win[ended_pre25] > 0.5, 4.0, -4.0)

    X_skill = np.column_stack([
        np.ones(N),
        data["sf_logit"].astype(np.float64),
        (data["sf_str_b"] - data["sf_str_r"]).astype(np.float64),
        (data["reg_b"] - data["reg_r"]).astype(np.float64),
        data["imp_eta"].astype(np.float64),
        (data["p_lanebt_b"] - data["p_lanebt_r"]).mean(axis=1).astype(np.float64),
        (data["t_gd15_b"] - data["t_gd15_r"]).astype(np.float64) / 2000.0,
        (data["t_gd25_b"] - data["t_gd25_r"]).astype(np.float64) / 3500.0,
    ])
    src15_raw = np.column_stack([X_skill, data["gd15"].astype(np.float64), data["xpd15"].astype(np.float64)])
    ok_v15 = np.all(np.isfinite(X_skill), axis=1) & np.isfinite(V15)
    ok_v25_15 = np.all(np.isfinite(src15_raw), axis=1) & np.isfinite(V25)

    # Column scales are fixed on 2024-25 so the L2 strengths mean the same thing in every refit
    col_sd = np.maximum(np.maximum(X_tf15[pre26].std(axis=0), X_tf25[pre26].std(axis=0)), np.maximum(X_tf35[pre26].std(axis=0), 1e-4))
    pre_sd = np.maximum(X_ev25[pre26].std(axis=0), 1e-4)
    scale_2d = np.concatenate([col_sd, col_sd])
    smooth = np.array([0.0 if nm in NO_SMOOTH else 1.0 for nm in TF5V5_FEATURE_NAMES])

    def recency(mask: np.ndarray, cut: int) -> np.ndarray:
        """Recency weights summing to the effective sample size, so a fixed L2 keeps its strength per independent game."""
        sw = 2.0 ** ((date_ord - cut) / HALF_LIFE_D)
        return sw * (sw[mask].sum() / (sw[mask] ** 2).sum())

    # ---------------- A: lanes ----------------
    alphas_lane = np.logspace(2.0, 5.2, 20)
    alphas_markov = np.logspace(2.5, 6.5, 16)

    def fit_lane(ri: int, mask: np.ndarray, sw: np.ndarray, alpha: float | None = None) -> tuple[np.ndarray, float]:
        """Weighted ridge; alpha chosen by 5-fold leave-champions-out inside the fit window."""
        m = mask & np.isfinite(y_lane[:, ri])
        X, yv, w = X_lane[ri][m], y_lane[m, ri], sw[m]
        sd = np.maximum(X.std(axis=0), 1e-4)
        Xs, eye = X / sd, np.eye(X.shape[1])
        if alpha is None:
            fb, fr = champ_folds_5[ib[m, ri]], champ_folds_5[ir[m, ri]]
            folds = []
            for fk in range(5):
                tr, va = (fb != fk) & (fr != fk), (fb == fk) | (fr == fk)
                if tr.sum() >= 400 and va.sum() >= 100:
                    folds.append((Xs[tr].T @ (Xs[tr] * w[tr, None]), Xs[tr].T @ (w[tr] * yv[tr]), Xs[va], yv[va], w[va]))
            mse = [sum(float(wv @ (yva - Xva @ np.linalg.solve(G + a * eye, g)) ** 2) for G, g, Xva, yva, wv in folds) for a in alphas_lane]
            alpha = float(alphas_lane[int(np.argmin(mse))])
        return np.linalg.solve(Xs.T @ (Xs * w[:, None]) + alpha * eye, Xs.T @ (w * yv)) / sd, alpha

    # ---------------- C: joint 5v5 fit (global ESS-normalized slice weights) ----------------
    # Dividing stacked slice weights by mean active slice weight (~2.1) keeps total loss weight
    # equal to 1.0 x ESS_games (fixing multi-slice overconfidence) WITHOUT conditioning any
    # individual game's 15m weight on its future duration (zero survivorship/collider bias).
    slice_active_sum = np.zeros(N, dtype=np.float64)
    for nm, _, wgt in SLICES:
        slice_active_sum += np.where(np.isfinite(eta[nm]), wgt, 0.0)

    def joint_rows(mask: np.ndarray, sw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Stack the horizons, parameterized as [w_early (tau=0), w_late (tau=1)] so sign bounds hold at both ends."""
        mean_slice_w = max(float(slice_active_sum[mask].mean()), 1e-6)
        Xs, ys, offs, ws = [], [], [], []
        for nm, tau, wgt in SLICES:
            m = mask & np.isfinite(eta[nm])
            Xs.append(np.hstack([(1.0 - tau) * X_at[nm][m], tau * X_at[nm][m]]) / scale_2d)
            ys.append(y_win[m])
            offs.append(eta[nm][m])
            ws.append(sw[m] * (wgt / mean_slice_w))
        return np.vstack(Xs), np.concatenate(ys), np.concatenate(offs), np.concatenate(ws)

    def joint_bounds(zero: tuple[str, ...] = ()) -> list[tuple[float | None, float | None]]:
        early, late = [], []
        for j, nm in enumerate(TF5V5_FEATURE_NAMES):
            if nm in zero:
                lo_hi = ((0.0, 0.0), (0.0, 0.0))
            elif nm in FREE_SIGN:
                lo_hi = ((None, None), (None, None))
            elif nm == "team_summon_body":  # few champions share the trait: cap it
                lo_hi = ((0.0, 0.14 * float(col_sd[j])),) * 2
            elif nm in ZERO_EARLY:
                lo_hi = ((0.0, 0.0), (0.0, None))
            else:
                lo_hi = ((0.0, None), (0.0, None))
            early.append(lo_hi[0])
            late.append(lo_hi[1])
        return early + late

    bounds_full = joint_bounds()
    auto_keep = np.array([nm not in MANUAL_RUBRIC for nm in TF5V5_FEATURE_NAMES], dtype=bool)

    def fit_joint(rows, lam0: float, lam1: float, bounds=bounds_full) -> np.ndarray:
        """Scaled theta = [w_early, w_late]; lam0 shrinks magnitude, lam1 shrinks the early->late slope."""
        X, yy, off, sw = rows

        def obj(theta: np.ndarray) -> tuple[float, np.ndarray]:
            z = off + X @ theta
            grad = X.T @ (sw * (sigmoid(z) - yy))
            we, wl = theta[:D], theta[D:]
            diff = (wl - we) * smooth
            grad[:D] += lam0 * we - lam1 * diff
            grad[D:] += lam0 * wl + lam1 * diff
            return float(np.sum(sw * nll(yy, z)) + 0.5 * lam0 * (we @ we + wl @ wl) + 0.5 * lam1 * (diff @ diff)), grad

        return minimize(obj, np.zeros(2 * D), jac=True, method="L-BFGS-B", bounds=bounds, options={"maxiter": 400}).x

    def joint_val(theta: np.ndarray, rows) -> tuple[float, float]:
        X, yy, off, sw = rows
        return float(np.sum(sw * nll(yy, off + X @ theta))), float(sw.sum())

    # L2 strengths: 2024 -> 2025, half plain temporal and half 15-fold Leave-Champions-Out
    # (15-fold avoids 5-fold's 129-game collapse when hiding top meta champs; L2 scales with fold ESS)
    t_sel = time.perf_counter()
    tr24, va25 = joint_rows(pre25, ones), joint_rows(in25, ones)
    has15 = [np.any(champ_folds_15[ib] == k, axis=1) | np.any(champ_folds_15[ir] == k, axis=1) for k in range(15)]
    lco_rows = []
    w_ref = float(tr24[3].sum())
    for h in has15:
        if (pre25 & ~h).sum() >= 600 and (in25 & h).sum() >= 100:
            tr_h, va_h = joint_rows(pre25 & ~h, ones), joint_rows(in25 & h, ones)
            lco_rows.append((tr_h, va_h, float(tr_h[3].sum()) / w_ref))
    best = (float("inf"), 300.0, 600.0)
    for l0 in (150.0, 300.0, 600.0, 1200.0):
        for l1 in (300.0, 600.0, 1500.0):
            s, n = joint_val(fit_joint(tr24, l0, l1), va25)
            parts = [joint_val(fit_joint(tr, l0 * sc, l1 * sc), va) for tr, va, sc in lco_rows]
            best = min(best, (0.5 * s / n + 0.5 * sum(p[0] for p in parts) / sum(p[1] for p in parts), l0, l1))
    lam0, lam1 = best[1], best[2]

    def lco_pre(lam: float) -> float:
        tot, n = 0.0, 0
        n_ref = float(pre25.sum())
        for h in has15:
            tr, va = pre25 & ~h, in25 & h
            if tr.sum() < 600 or va.sum() < 100:
                continue
            w = fit_logit(X_ev25[tr] / pre_sd, y_win[tr], eta["pregame"][tr], ones[tr], lam * (float(tr.sum()) / n_ref)) / pre_sd
            tot += float(nll(y_win[va], eta["pregame"][va] + X_ev25[va] @ w).sum())
            n += int(va.sum())
        return tot / n

    lam_pre = min((300.0, 1000.0, 3000.0, 10000.0), key=lco_pre)
    print(f"L2 selected on 2024->2025: joint lam0={lam0:.0f} lam1={lam1:.0f}, pre-game lam={lam_pre:.0f} ({time.perf_counter() - t_sel:.1f}s)")

    # ---------------- one full fit (A-D + Markov transitions) ----------------
    def fit(mask: np.ndarray, cut: int, *, include_auto: bool = True) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
        """Fit A-D + Markov resource transitions on ``mask`` anchored at ``cut``."""
        sw = recency(mask, cut)
        tr_idx = np.flatnonzero(mask)
        lane_fits = [fit_lane(ri, mask, sw) for ri in range(5)]
        lane = np.clip(np.column_stack([X_lane[ri] @ lane_fits[ri][0] for ri in range(5)]) + gp_diff, -LANE_GD15_CAPS, LANE_GD15_CAPS)
        X_tg = eng.team_gold_physics_features(ib, ir, lane, units, X_tg_static)
        team_gd_w = {}
        for m in MINUTES:
            mm = mask & np.isfinite(y_tgd[m])
            team_gd_w[m] = RidgeCV(alphas=np.logspace(2.0, 5.5, 16), fit_intercept=False).fit(X_tg[mm], y_tgd[m][mm], sample_weight=sw[mm]).coef_

        # C: sign-constrained multi-horizon 5v5 fight physics
        theta = fit_joint(joint_rows(mask, sw), lam0, lam1) / scale_2d
        w0, w1 = theta[:D], theta[D:] - theta[:D]
        ev25_all = X_ev25 @ (w0 + 0.5 * w1)
        c15_all = X_tf15 @ w0

        # LCO-OOF predictions for C (5 inner folds) so 2nd-stage Markov stacker sees true unseen-champ SNR
        ev25_s, ev25_n = np.zeros(len(tr_idx)), np.zeros(len(tr_idx))
        c15_s, c15_n = np.zeros(len(tr_idx)), np.zeros(len(tr_idx))
        for fk in range(5):
            has_k = np.any(champ_folds_15[ib[tr_idx]] == fk, axis=1) | np.any(champ_folds_15[ir[tr_idx]] == fk, axis=1)
            if (~has_k).sum() < 400:
                continue
            mf = np.zeros(N, dtype=bool)
            mf[tr_idx[~has_k]] = True
            thi = fit_joint(joint_rows(mf, sw), lam0, lam1) / scale_2d
            w0i, w1i = thi[:D], thi[D:] - thi[:D]
            gi = tr_idx[has_k]
            ev25_s[has_k] += X_ev25[gi] @ (w0i + 0.5 * w1i)
            ev25_n[has_k] += 1.0
            c15_s[has_k] += X_tf15[gi] @ w0i
            c15_n[has_k] += 1.0
        ev25_oof = np.where(ev25_n > 0, ev25_s / np.maximum(ev25_n, 1.0), ev25_all[tr_idx])
        c15_oof = np.where(c15_n > 0, c15_s / np.maximum(c15_n, 1.0), c15_all[tr_idx])

        # B2: Markov resource-value transitions U_{0->15} and U_{15->25} (LCO-tuned ridge + LCO-OOF)
        reg_v15 = RidgeCV(alphas=np.logspace(0, 5, 16)).fit(X_skill[mask & ok_v15], V15[mask & ok_v15], sample_weight=sw[mask & ok_v15])
        u015_tgt = np.full(N, np.nan)
        u015_tgt[ok_v15] = V15[ok_v15] - reg_v15.predict(X_skill[ok_v15])

        reg_v25 = RidgeCV(alphas=np.logspace(0, 5, 16)).fit(src15_raw[mask & ok_v25_15], V25[mask & ok_v25_15], sample_weight=sw[mask & ok_v25_15])
        u1525_tgt = np.full(N, np.nan)
        u1525_tgt[ok_v25_15] = V25[ok_v25_15] - reg_v25.predict(src15_raw[ok_v25_15])

        X_m015 = np.hstack([X_tg, X_mk_ex])
        X_m1525 = np.hstack([X_ev25, X_mk_ex])
        m0 = mask & np.isfinite(u015_tgt)
        o0, w_u015, _ = lco_ridge_lco_oof(X_m015[m0], u015_tgt[m0], sw[m0], ib[m0], ir[m0], champ_folds_15, alphas_markov)
        u015_oof = X_m015[tr_idx] @ w_u015
        u015_oof[np.isfinite(u015_tgt[tr_idx])] = o0
        u015_all = X_m015 @ w_u015

        m1 = mask & np.isfinite(u1525_tgt)
        o1, w_u1525, _ = lco_ridge_lco_oof(X_m1525[m1], u1525_tgt[m1], sw[m1], ib[m1], ir[m1], champ_folds_15, alphas_markov)
        u1525_oof = X_m1525[tr_idx] @ w_u1525
        u1525_oof[np.isfinite(u1525_tgt[tr_idx])] = o1
        u1525_all = X_m1525 @ w_u1525

        # Non-negative 15m transition weight (decayed smoothly by clip((25-t)/10, 0, 1.5) for t < 25m)
        ok15 = np.isfinite(eta["15m"][tr_idx])
        gi15 = tr_idx[ok15]
        sd15 = max(float(u1525_oof[ok15].std()), 1e-4)
        c15_s_val = fit_logit((u1525_oof[ok15] / sd15)[:, None], y_win[gi15], eta["15m"][gi15] + c15_oof[ok15], sw[gi15], L2_MARKOV_15M, bounds=[(0.0, None)])[0]
        markov_c15 = float(c15_s_val / sd15)

        # D: Pre-game = 50% direct marginal ridge logit + 50% 3-stage non-negative Markov chain
        pregame_w = fit_logit(X_ev25[mask] / pre_sd, y_win[mask], eta["pregame"][mask], sw[mask], lam_pre) / pre_sd
        M_tr = np.column_stack([u015_oof, u1525_oof, ev25_oof])
        M_all = np.column_stack([u015_all, u1525_all, ev25_all])
        sd_m = np.maximum(M_tr.std(axis=0), 1e-4)
        markov_pre_w = fit_logit(M_tr / sd_m, y_win[tr_idx], eta["pregame"][tr_idx], sw[tr_idx], L2_MARKOV_PRE, bounds=[(0.0, None)] * 3) / sd_m
        pregame_pred = 0.5 * (X_ev25 @ pregame_w) + 0.5 * (M_all @ markov_pre_w)

        W = {
            "lane_w": {rn: lane_fits[ri][0] for ri, rn in enumerate(ROLE_ORDER)},
            "lane_alpha": [a for _, a in lane_fits],
            "team_gd_w": team_gd_w,
            "tf_w0": w0,
            "tf_w1": w1,
            "pregame_w": pregame_w,
            "markov_u015_w": w_u015,
            "markov_u1525_w": w_u1525,
            "markov_pre_w": markov_pre_w,
            "markov_c15": markov_c15,
        }
        P: dict[str, np.ndarray] = {
            "lane": lane,
            "ev35": X_ev35 @ (w0 + w1),
            "pregame": pregame_pred,
            "10m": X_ev15 @ w0 + (1.5 * markov_c15) * u1525_all,
            "15m": c15_all + markov_c15 * u1525_all,
            "20m": X_tf20 @ (w0 + 0.25 * w1) + (0.5 * markov_c15) * u1525_all,
            "25m": X_tf25 @ (w0 + 0.5 * w1),
            "30m+": X_tf35 @ (w0 + 0.8 * w1),
            "34m+": X_tf35 @ (w0 + w1),
        }
        for m in MINUTES:
            P[f"gd{m}"] = X_tg @ team_gd_w[m]

        if include_auto:
            theta_auto = fit_joint(joint_rows(mask, sw), lam0, lam1, joint_bounds(MANUAL_RUBRIC)) / scale_2d
            w0_a, w1_a = theta_auto[:D], theta_auto[D:] - theta_auto[:D]
            # Auto ablation also strips manual rubric columns from U_{15->25}!
            X_m1525_a = np.hstack([X_ev25[:, auto_keep], X_mk_ex])
            o1_a, w_u1525_a, _ = lco_ridge_lco_oof(X_m1525_a[m1], u1525_tgt[m1], sw[m1], ib[m1], ir[m1], champ_folds_15, alphas_markov)
            u1525_a_oof = X_m1525_a[tr_idx] @ w_u1525_a
            u1525_a_oof[np.isfinite(u1525_tgt[tr_idx])] = o1_a
            u1525_a_all = X_m1525_a @ w_u1525_a
            sd15_a = max(float(u1525_a_oof[ok15].std()), 1e-4)
            c15_a_oof = X_tf15[tr_idx] @ w0_a  # fast approx for ablation
            c15_mk_a = float(fit_logit((u1525_a_oof[ok15] / sd15_a)[:, None], y_win[gi15], eta["15m"][gi15] + c15_a_oof[ok15], sw[gi15], L2_MARKOV_15M, bounds=[(0.0, None)])[0] / sd15_a)
            P["auto 10m"] = X_ev15 @ w0_a + (1.5 * c15_mk_a) * u1525_a_all
            P["auto 15m"] = X_tf15 @ w0_a + c15_mk_a * u1525_a_all
            P["auto 20m"] = X_tf20 @ (w0_a + 0.25 * w1_a) + (0.5 * c15_mk_a) * u1525_a_all
            P["auto 25m"] = X_tf25 @ (w0_a + 0.5 * w1_a)
            P["auto 30m+"] = X_tf35 @ (w0_a + 0.8 * w1_a)
            P["auto 34m+"] = X_tf35 @ (w0_a + w1_a)
        return W, P

    # ---------------- walk-forward ----------------
    starts, yy, mm = [], 2025, 1
    while date(yy, mm, 1).toordinal() < end:
        starts.append(date(yy, mm, 1).toordinal())
        mm += REFIT_MONTHS
        yy, mm = yy + (mm > 12), (mm - 1) % 12 + 1
    WF: dict[str, np.ndarray] = {}
    w_by_q: dict[int, dict[str, Any]] = {}
    for q0, q1 in zip(starts, starts[1:] + [end]):
        W, P = fit(use & (date_ord < q0), q0, include_auto=True)
        te = use & (date_ord >= q0) & (date_ord < q1)
        for k, v in P.items():
            WF.setdefault(k, np.full(v.shape, np.nan))[te] = v[te]
        w_by_q[q0] = W
        if q0 == Y26:
            W26, P26 = W, P  # the fit a team would have carried into 2026 with no further refits

    def gain(key: str, phys: np.ndarray, mask: np.ndarray) -> dict[str, Any]:
        off = eta[key.removeprefix("auto ")]
        m = mask & np.isfinite(off) & np.isfinite(phys)
        dv = nll(y_win[m], off[m] + phys[m]) - nll(y_win[m], off[m])
        base = float(nll(y_win[m], off[m]).mean())
        return {
            "n": int(m.sum()), "base_ll": round(base, 5), "plus_phys_ll": round(base + float(dv.mean()), 5),
            "delta_ll": round(float(dv.mean()), 5), "z": round(float(dv.mean() / (dv.std(ddof=1) / np.sqrt(len(dv)))), 2),
        }

    print("\nWIN PROBABILITY: log-loss change vs the champion-blind skill(+gold) baseline (negative = better)")
    print(f"  {'horizon':8s} {'n 2026':>7s} | {'2026 walk-fwd':>13s} {'z':>6s} | {'2026 frozen':>11s} | {'2026 no rubric':>14s} | {'2025 walk-fwd':>13s}")
    tf_oos: dict[str, Any] = {}
    for nm in REPORT_HORIZONS:
        row = gain(nm, WF[nm], in26)
        row["frozen_delta_ll"] = gain(nm, P26[nm], in26)["delta_ll"]
        row["delta_ll_2025"] = gain(nm, WF[nm], in25)["delta_ll"]
        if nm != "pregame":
            row["auto_delta_ll"] = gain(f"auto {nm}", WF[f"auto {nm}"], in26)["delta_ll"]
        tf_oos[nm] = row
        auto = f"{row['auto_delta_ll']:+.5f}" if "auto_delta_ll" in row else "-"
        print(f"  {nm:8s} {row['n']:7,} | {row['delta_ll']:+13.5f} {row['z']:+6.2f} | {row['frozen_delta_ll']:+11.5f} | {auto:>14s} | {row['delta_ll_2025']:+13.5f}")

    # ---------------- held-out champions (20 folds; fit through 2025, score 2026 games with >=1 hidden champ) ----------------
    lco_keys = ("pregame", "15m", "25m", "34m+")
    lco_pred = {k: np.full(N, np.nan) for k in lco_keys}
    for fk in range(20):
        has = np.any(champ_folds_20[ib] == fk, axis=1) | np.any(champ_folds_20[ir] == fk, axis=1)
        te = in26 & has & np.isnan(lco_pred["25m"])
        if not te.any():
            continue
        _, P_fk = fit(pre26 & ~has, Y26, include_auto=False)
        for k in lco_keys:
            lco_pred[k][te] = P_fk[k][te]
    lco_res = {k: gain(k, lco_pred[k], in26) for k in lco_keys}
    print(
        "\nHELD-OUT CHAMPIONS (20 folds; 2026 games with >=1 champion hidden from the fit): "
        + " | ".join(f"{k} {lco_res[k]['delta_ll']:+.5f}" for k in lco_keys)
    )

    # ---------------- late-game quartiles (walk-forward even-gold 35m rating vs skill+gold residual) ----------------
    m34 = in26 & np.isfinite(eta["34m+"])
    res34 = (y_win - sigmoid(eta["34m+"]))[m34] * 100.0
    q_idx = np.minimum(np.searchsorted(np.quantile(WF["ev35"][m34], [0.25, 0.5, 0.75]), WF["ev35"][m34]), 3)
    late_q = [{"q": f"Q{q + 1}", "even35_pct": round(float(sigmoid(WF["ev35"][m34][q_idx == q]).mean() * 100.0), 1),
               "n": int((q_idx == q).sum()), "deconf_resid_pp": round(float(res34[q_idx == q].mean()), 2)} for q in range(4)]
    spread = float(res34[q_idx == 3].mean() - res34[q_idx == 0].mean())
    spread_se = float(np.sqrt(res34[q_idx == 3].var() / (q_idx == 3).sum() + res34[q_idx == 0].var() / (q_idx == 0).sum()))
    print("LATE GAME 2026 (>=34m), by even-gold 35m rating: " + " | ".join(f"{r['q']} {r['even35_pct']:.1f}% -> {r['deconf_resid_pp']:+.2f}pp" for r in late_q)
          + f" | Q4-Q1 {spread:+.2f} +- {spread_se:.2f}pp")

    # ---------------- pick ratings: does the engine's pre-game rating of a pick predict how it does? ----------------
    S = 150
    idx = np.random.default_rng(0).choice(np.flatnonzero(use), S, replace=False)
    b0, r0 = ib[idx], ir[idx]
    base_x25 = eng.teamfight_5v5_physics_features(b0, r0, 25, np.zeros(S))[0]
    base_ex = eng.markov_transition_extras(b0, r0)
    u_b0 = eng.evaluate_units_skirmish(b0, r0)
    st_b0 = eng.team_gold_static_features(b0, r0, u_b0)
    xl_b0 = [eng.lane_physics_features(b0, r0, rj) for rj in range(5)]
    gp_b0 = eng.gold_passive_15m[b0] - eng.gold_passive_15m[r0]

    F25 = np.zeros((NC, 5, D))
    cf_batches = {}
    for ri in range(5):
        B = np.repeat(b0[None], NC, axis=0)
        B[:, :, ri] = np.arange(NC)[:, None]
        Bf, Rf = B.reshape(-1, 5), np.tile(r0, (NC, 1))
        others = np.concatenate([np.delete(b0, ri, axis=1), r0], axis=1)
        valid = ~(np.arange(NC)[:, None, None] == others[None]).any(axis=2)
        xs25 = eng.teamfight_5v5_physics_features(Bf, Rf, 25, np.zeros(NC * S))[0]
        F25[:, ri] = ((xs25.reshape(NC, S, D) - base_x25[None]) * valid[:, :, None]).sum(axis=1) / np.maximum(valid.sum(axis=1), 1)[:, None]
        xex = eng.markov_transition_extras(Bf, Rf)
        uc = eng.evaluate_units_skirmish(Bf, Rf)
        stc = eng.team_gold_static_features(Bf, Rf, uc)
        xlc = [eng.lane_physics_features(Bf, Rf, rj) for rj in range(5)]
        gpc = eng.gold_passive_15m[Bf] - eng.gold_passive_15m[Rf]
        cf_batches[ri] = (Bf, Rf, valid, xs25, xex, uc, stc, xlc, gpc)

    def pregame_rating_table(Wq: dict[str, Any]) -> np.ndarray:
        T_direct = F25 @ Wq["pregame_w"]
        T_mk = np.zeros((NC, 5))
        lb0 = np.clip(np.column_stack([xl_b0[rj] @ Wq["lane_w"][ROLE_ORDER[rj]] for rj in range(5)]) + gp_b0, -LANE_GD15_CAPS, LANE_GD15_CAPS)
        xtg0 = eng.team_gold_physics_features(b0, r0, lb0, u_b0, st_b0)
        w25q = Wq["tf_w0"] + 0.5 * Wq["tf_w1"]
        mkw = Wq["markov_pre_w"]
        b_mk = (
            mkw[0] * (np.hstack([xtg0, base_ex]) @ Wq["markov_u015_w"])
            + mkw[1] * (np.hstack([base_x25, base_ex]) @ Wq["markov_u1525_w"])
            + mkw[2] * (base_x25 @ w25q)
        )
        for ri in range(5):
            Bf, Rf, valid, xs25, xex, uc, stc, xlc, gpc = cf_batches[ri]
            lcf = np.clip(np.column_stack([xlc[rj] @ Wq["lane_w"][ROLE_ORDER[rj]] for rj in range(5)]) + gpc, -LANE_GD15_CAPS, LANE_GD15_CAPS)
            xtgc = eng.team_gold_physics_features(Bf, Rf, lcf, uc, stc)
            mk_cf = (
                mkw[0] * (np.hstack([xtgc, xex]) @ Wq["markov_u015_w"])
                + mkw[1] * (np.hstack([xs25, xex]) @ Wq["markov_u1525_w"])
                + mkw[2] * (xs25 @ w25q)
            ).reshape(NC, S)
            T_mk[:, ri] = ((mk_cf - b_mk[None]) * valid).sum(axis=1) / np.maximum(valid.sum(axis=1), 1)
        return 0.5 * T_direct + 0.5 * T_mk

    rows26 = np.flatnonzero(in26)
    cr_b, cr_r = ib[rows26] * 5 + np.arange(5), ir[rows26] * 5 + np.arange(5)
    A = np.zeros((len(rows26), (NC + 1) * 5))
    np.add.at(A, (np.arange(len(rows26))[:, None], cr_b), 1.0)
    np.add.at(A, (np.arange(len(rows26))[:, None], cr_r), -1.0)
    p_base = sigmoid(eta["pregame"][rows26])
    var = p_base * (1.0 - p_base)
    effect = np.linalg.solve(A.T @ (A * var[:, None]) + 15.0 * np.eye(A.shape[1]), A.T @ (y_win[rows26] - p_base))
    picks = np.abs(A).sum(axis=0)
    keep = np.flatnonzero((picks >= 80) & (np.arange(A.shape[1]) < NC * 5))
    k_ch, k_role, k_n = keep // 5, keep % 5, picks[keep]
    q_of_game = np.searchsorted(np.array(starts), date_ord[rows26], side="right") - 1
    rate_wf = np.zeros(len(keep))
    for qi in np.unique(q_of_game):
        T = pregame_rating_table(w_by_q[starts[qi]])
        g = q_of_game == qi
        rate_wf += T[k_ch, k_role] * (np.abs(A[g][:, keep]).sum(axis=0) / k_n)
    rate_frozen = pregame_rating_table(W26)[k_ch, k_role]

    def centered(v: np.ndarray) -> np.ndarray:
        out = v.copy()
        for ri in range(5):
            out[k_role == ri] -= np.average(v[k_role == ri], weights=k_n[k_role == ri])
        return out

    def wcorr(a_: np.ndarray, b_: np.ndarray, w_: np.ndarray) -> float:
        a_, b_ = a_ - np.average(a_, weights=w_), b_ - np.average(b_, weights=w_)
        return float((w_ * a_ * b_).sum() / np.sqrt((w_ * a_ * a_).sum() * (w_ * b_ * b_).sum()))

    eff_c = centered(effect[keep])
    boot = np.random.default_rng(1).integers(0, len(keep), (2000, len(keep)))
    pick_rating: dict[str, Any] = {"champion_roles": len(keep)}
    for tag, rate in (("walk_forward", centered(rate_wf)), ("frozen", centered(rate_frozen))):
        bs = [wcorr(rate[j], eff_c[j], k_n[j]) for j in boot]
        order = np.argsort(-rate)
        pick_rating[tag] = {
            "r": round(wcorr(rate, eff_c, k_n), 3), "ci95": [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)],
            "top10_pp": round(float(np.average(eff_c[order[:10]], weights=k_n[order[:10]]) * 25.0), 2),
            "bottom10_pp": round(float(np.average(eff_c[order[-10:]], weights=k_n[order[-10:]]) * 25.0), 2),
        }
    print(f"PICK RATINGS 2026 ({len(keep)} champion-roles with >=80 picks; rating vs win rate over skill expectation, within role):")
    for tag in ("walk_forward", "frozen"):
        r = pick_rating[tag]
        print(f"  {tag:12s} r={r['r']:+.3f} (95% CI {r['ci95'][0]:+.3f} to {r['ci95'][1]:+.3f}) | top-10 rated {r['top10_pp']:+.2f}pp, bottom-10 {r['bottom10_pp']:+.2f}pp")

    # ---------------- lanes and team gold on 2026 ----------------
    def pair_metrics(ri: int, pred: np.ndarray, min_n: int = 20) -> tuple[int, float, float, float]:
        acc: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
        for i in np.flatnonzero(in26 & np.isfinite(pred) & np.isfinite(deconf_gd15[:, ri])):
            ca, cb = str(blue_champs[i, ri]), str(red_champs[i, ri])
            if ca == cb:
                continue
            sgn = 1.0 if ca < cb else -1.0
            a = acc[(min(ca, cb), max(ca, cb))]
            a[0] += 1.0
            a[1] += sgn * deconf_gd15[i, ri]
            a[2] += sgn * pred[i]
        emp = np.array([se / n for n, se, _ in acc.values() if n >= min_n])
        prd = np.array([sp / n for n, _, sp in acc.values() if n >= min_n])
        if len(emp) < 5:
            return 0, 0.0, 0.0, 0.0
        big = np.abs(emp) >= 100.0
        return len(emp), spearman(prd, emp), float(np.mean(np.sign(prd[big]) == np.sign(emp[big])) * 100.0), float(np.mean(np.abs(prd - emp)))

    sw26 = recency(pre26, Y26)
    print("\nLANE GD15 on 2026 (walk-forward; 'hidden' = that role's champion hidden from a fit through 2025)")
    lane_summary: dict[str, Any] = {}
    for ri, rn in enumerate(ROLE_ORDER):
        hidden = np.full(N, np.nan)
        fb, fr = champ_folds_5[ib[:, ri]], champ_folds_5[ir[:, ri]]
        for fk in range(5):
            w_fk, _ = fit_lane(ri, pre26 & (fb != fk) & (fr != fk), sw26, W26["lane_alpha"][ri])
            te = in26 & ((fb == fk) | (fr == fk)) & np.isnan(hidden)
            hidden[te] = X_lane[ri][te] @ w_fk + gp_diff[te, ri]
        m = in26 & np.isfinite(deconf_gd15[:, ri])
        n_p, sp, sign, mae = pair_metrics(ri, WF["lane"][:, ri])
        lane_summary[rn] = {
            "game_r_2026": round(pearson(WF["lane"][m, ri], deconf_gd15[m, ri]), 3),
            "game_r_lco_2026": round(pearson(hidden[m], deconf_gd15[m, ri]), 3),
            "pairs_2026": n_p, "pair_spearman_2026": round(sp, 3), "pair_spearman_lco_2026": round(pair_metrics(ri, hidden)[1], 3),
            "pair_sign_acc_2026": round(sign, 1), "pair_mae_2026": round(mae, 0),
        }
        s = lane_summary[rn]
        print(f"  {rn.upper():3s} game r={s['game_r_2026']:+.3f} (hidden {s['game_r_lco_2026']:+.3f}) | {n_p} pairs n>=20: "
              f"Spearman {sp:+.3f} (hidden {s['pair_spearman_lco_2026']:+.3f}), sign {sign:.1f}%, MAE {mae:.0f}g")

    tgd_summary: dict[str, Any] = {}
    for m in MINUTES:
        te = in26 & np.isfinite(y_tgd[m])
        pred, yv = WF[f"gd{m}"][te], y_tgd[m][te]
        tgd_summary[str(m)] = {
            "deconf_spearman_2026": round(spearman(pred, yv), 3),
            "raw_spearman_2026": round(spearman(pred, data[f"team_gd{m}"][te].astype(np.float64)), 3),
            "deconf_r2_2026": round(float(1.0 - np.sum((yv - pred) ** 2) / np.sum((yv - yv.mean()) ** 2)), 4),
        }
    print("TEAM GOLD on 2026 (walk-forward, deconfounded Spearman): " + " | ".join(f"{m}m {tgd_summary[str(m)]['deconf_spearman_2026']:+.3f}" for m in MINUTES))

    # ---------------- per-feature audit of the fit through 2025 on 2026 ----------------
    w25, w35 = W26["tf_w0"] + 0.5 * W26["tf_w1"], W26["tf_w0"] + W26["tf_w1"]
    sd25 = np.maximum(X_tf25[pre26].std(axis=0), 1e-6)
    vifs = np.diag(np.linalg.pinv(np.corrcoef(((X_tf25[pre26] - X_tf25[pre26].mean(axis=0)) / sd25).T) + 1e-6 * np.eye(D)))
    ok25 = np.isfinite(eta["25m"])
    m25_tr, m25_te, m34_te = pre26 & ok25, in26 & ok25, in26 & np.isfinite(eta["34m+"])
    z25, z34 = np.nan_to_num(eta["25m"]) + X_tf25 @ w25, np.nan_to_num(eta["34m+"]) + X_tf35 @ w35
    g = np.flatnonzero(use & ok25)
    r0_25 = y_win[g] - sigmoid(eta["25m"][g])
    ch_n, ch_res, ch_f = np.zeros(NC), np.zeros(NC), np.zeros((NC, D))
    for ids, sgn in ((ib[g], 1.0), (ir[g], -1.0)):
        for sl in range(5):
            np.add.at(ch_n, ids[:, sl], 1.0)
            np.add.at(ch_res, ids[:, sl], sgn * r0_25)
            np.add.at(ch_f, ids[:, sl], sgn * X_tf25[g])
    big = ch_n >= 150
    ch_mr, ch_mf = ch_res[big] / ch_n[big], ch_f[big] / ch_n[big, None]

    feature_snr: list[dict[str, Any]] = []
    for j, nm in enumerate(TF5V5_FEATURE_NAMES):
        eff_sd = float(w25[j] * sd25[j])
        h25 = float(nll(y_win[m25_te], z25[m25_te] - X_tf25[m25_te, j] * w25[j]).mean() - nll(y_win[m25_te], z25[m25_te]).mean()) * 1000.0
        h34 = float(nll(y_win[m34_te], z34[m34_te] - X_tf35[m34_te, j] * w35[j]).mean() - nll(y_win[m34_te], z34[m34_te]).mean()) * 1000.0
        if abs(eff_sd) < 1e-4 and abs(h25) < 1e-4 and abs(h34) < 1e-4:
            continue
        slope = []
        for m in (m25_tr, m25_te):
            x = X_tf25[m, j] / sd25[j]
            slope.append(float(x @ (y_win[m] - sigmoid(z25[m] - X_tf25[m, j] * w25[j])) / max(float(x @ x), 1e-6)))
        sgn_w = float(np.sign(w25[j]) if abs(w25[j]) > 1e-6 else np.sign(w35[j]))
        hi = np.abs(ch_mf[:, j]) >= np.percentile(np.abs(ch_mf[:, j]), 75)
        feature_snr.append({
            "feature": nm, "w25_sd": round(eff_sd, 3), "oos25_mn": round(h25, 3), "oos34_mn": round(h34, 3),
            "oos_train_ratio": round(slope[1] / slope[0] if abs(slope[0]) > 1e-4 else 0.0, 2),
            "champ_agree_pct": round(float(np.mean(np.sign(ch_mf[hi, j] * sgn_w) == np.sign(ch_mr[hi])) * 100.0) if sgn_w and hi.any() else 0.0, 1),
            "vif": round(float(vifs[j]), 1),
        })
    feature_snr.sort(key=lambda r: -(r["oos25_mn"] + r["oos34_mn"]))

    # ---------------- shipped weights: every game ----------------
    W, _ = fit(use, end, include_auto=False)
    sw_all = recency(use, end)
    sf_logit = data["sf_logit"].astype(np.float64)

    def late_beta_gold(min_dur_s: float) -> float:
        """Win logit per +1000g of 25m gold among games lasting at least ``min_dur_s``."""
        m = use & np.isfinite(data["team_gd25"]) & (data["duration_s"] >= min_dur_s)
        X = np.column_stack([np.ones(int(m.sum())), data["team_gd25"][m].astype(np.float64) / 1000.0, sf_logit[m]])
        return float(max(0.05, fit_logit(X, y_win[m], np.zeros(int(m.sum())), sw_all[m], 0.0)[1]))

    b35 = late_beta_gold(2040.0)
    beta_gold = dict(zip(MINUTES, data["beta_gold_10_15_20_25"].tolist())) | {30: late_beta_gold(1800.0), 35: b35, 40: max(late_beta_gold(2280.0), 0.65 * b35)}

    # ---------------- discrete-time competing-risks closing hazard (22m -> 45m) for simulator.py ----------------
    sym_wc = eng.attr["waveclear"][ib].sum(axis=1) + eng.attr["waveclear"][ir].sum(axis=1)
    sym_rng = (eng.attr["combat_rng"][ib].sum(axis=1) + eng.attr["combat_rng"][ir].sum(axis=1)) / 1000.0
    m22_pre26 = pre26 & np.isfinite(eta["20m"]) & (dur >= 1320.0)
    m22_in26 = in26 & np.isfinite(eta["20m"]) & (dur >= 1320.0)
    m22_all = use & np.isfinite(eta["20m"]) & (dur >= 1320.0)
    wc_mu, wc_sd = float(sym_wc[m22_pre26].mean()), max(float(sym_wc[m22_pre26].std()), 1e-4)
    rng_mu, rng_sd = float(sym_rng[m22_pre26].mean()), max(float(sym_rng[m22_pre26].std()), 1e-4)
    wc_z, rng_z = (sym_wc - wc_mu) / wc_sd, (sym_rng - rng_mu) / rng_sd
    end_min22 = np.clip(np.floor(dur / 60.0).astype(np.int64), 22, 45)

    def build_hazard_rows(mask_g: np.ndarray, sw_g: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        idxs = np.flatnonzero(mask_g)
        gl, tl, yl = [], [], []
        for gi in idxs:
            em = int(end_min22[gi])
            ts = np.arange(22, min(em, 44) + 1)
            ys = np.zeros(len(ts), dtype=np.float64)
            if em <= 44:
                ys[-1] = 1.0
            gl.append(np.full(len(ts), gi, dtype=np.int64))
            tl.append(ts)
            yl.append(ys)
        ga, ta, ya = np.concatenate(gl), np.concatenate(tl), np.concatenate(yl)
        use25 = (ta >= 25) & np.isfinite(eta["25m"][ga])
        gd_u = np.where(use25, np.abs(tgd25[ga]), np.abs(tgd20[ga])) / 1000.0
        p_u = sigmoid(np.where(use25, eta["25m"][ga], eta["20m"][ga]))
        dom_u = np.abs(p_u - 0.5) * 2.0
        dt22 = ta - 22.0
        X = np.column_stack([np.ones(len(ga)), dt22, (dt22 ** 2) / 100.0, gd_u, dom_u, wc_z[ga], rng_z[ga]])
        return X, ya, sw_g[ga]

    def fit_hazard(mask_g: np.ndarray, sw_g: np.ndarray) -> np.ndarray:
        Xh, yh, wh = build_hazard_rows(mask_g, sw_g)
        reg_diag = np.array([0.0, 0.01, 0.01, 0.01, 0.01, 1.0, 1.0])
        def _obj(w: np.ndarray) -> tuple[float, np.ndarray]:
            z = Xh @ w
            return float(np.sum(wh * nll(yh, z)) + 0.5 * (w @ (reg_diag * w))), Xh.T @ (wh * (sigmoid(z) - yh)) + reg_diag * w
        return minimize(_obj, np.array([-5.0, 0.30, -0.80, 0.25, 0.0, -0.04, -0.03]), jac=True, method="L-BFGS-B").x

    w_hz_26 = fit_hazard(m22_pre26, recency(m22_pre26, Y26))
    Xh_26, yh_26, _ = build_hazard_rows(m22_in26, ones)
    va22_idx = np.flatnonzero(m22_in26)
    surv, exp_t = np.ones(len(va22_idx)), np.zeros(len(va22_idx))
    for tt in range(22, 45):
        use25 = (tt >= 25) & np.isfinite(eta["25m"][va22_idx])
        gd_u = np.where(use25, np.abs(tgd25[va22_idx]), np.abs(tgd20[va22_idx])) / 1000.0
        p_u = sigmoid(np.where(use25, eta["25m"][va22_idx], eta["20m"][va22_idx]))
        dom_u = np.abs(p_u - 0.5) * 2.0
        dt22 = float(tt - 22)
        Xt = np.column_stack([np.ones(len(va22_idx)), np.full(len(va22_idx), dt22), np.full(len(va22_idx), dt22**2 / 100.0), gd_u, dom_u, wc_z[va22_idx], rng_z[va22_idx]])
        hz = sigmoid(Xt @ w_hz_26)
        exp_t += surv * hz * (tt + 0.5)
        surv *= (1.0 - hz)
    exp_t += surv * 46.0
    obs_26m = dur[va22_idx] / 60.0
    duration_2026_oos = {
        "n": int(len(va22_idx)),
        "hazard_nll": round(float(nll(yh_26, Xh_26 @ w_hz_26).mean()), 5),
        "dur_r": round(pearson(exp_t, obs_26m), 4),
        "dur_mae_m": round(float(np.abs(exp_t - obs_26m).mean()), 2),
        "pred_mean_m": round(float(exp_t.mean()), 2),
        "obs_mean_m": round(float(obs_26m.mean()), 2),
    }
    w_hz_ship = fit_hazard(m22_all, sw_all)
    sim_hazard = {
        "feature_names": ["const", "t_minus_22", "t_minus_22_sq_100", "abs_gd_k", "dom", "sym_wc_z", "sym_rng_z"],
        "weights": np.round(w_hz_ship, 5).tolist(),
        "wc_mu": round(wc_mu, 4), "wc_sd": round(wc_sd, 4),
        "rng_mu": round(rng_mu, 4), "rng_sd": round(rng_sd, 4),
    }
    print(
        f"\nSURVIVAL HAZARD 2026 (22m->45m, n={duration_2026_oos['n']:,}): "
        f"haz_NLL={duration_2026_oos['hazard_nll']:.5f} | dur r={duration_2026_oos['dur_r']:+.4f} | "
        f"MAE={duration_2026_oos['dur_mae_m']:.2f}m | mean pred={duration_2026_oos['pred_mean_m']:.2f}m vs obs={duration_2026_oos['obs_mean_m']:.2f}m"
    )
    print(f"  shipped hazard w [const, t22, t22^2/100, |G_k|, dom, wc_z, rng_z]: {sim_hazard['weights']}")

    print(f"\nSHIPPED 5v5 WEIGHTS (fit through {date.fromordinal(end - 1)})")
    print(f"  Markov pre-game combiner (U_0_15, U_15_25, ev25): {[round(float(x), 4) for x in W['markov_pre_w']]} | 15m transition c15={W['markov_c15']:.4f}")
    print(f"  {'mechanism':22s} | {'w(15m)':>8s} | {'w(35m)':>8s} | {'pre-game':>8s}")
    for j, nm in enumerate(TF5V5_FEATURE_NAMES):
        w15, w35j, wp = float(W["tf_w0"][j]), float(W["tf_w0"][j] + W["tf_w1"][j]), float(W["pregame_w"][j])
        if max(abs(w15), abs(w35j), abs(wp)) >= 0.010:
            print(f"  {nm:22s} | {w15:+8.3f} | {w35j:+8.3f} | {wp:+8.3f}")

    payload = {
        "version": 2,
        "zero_champion_id_params": True,
        "fit_window": f"{date.fromordinal(int(date_ord[use].min()))} -> {date.fromordinal(end - 1)}",
        "half_life_days": HALF_LIFE_D,
        "lane_feature_names": {r: list(LANE_COMMON_FEATURES + LANE_EXTRA_FEATURES[r]) for r in ROLE_ORDER},
        "lane_w": {r: np.round(W["lane_w"][r], 4).tolist() for r in ROLE_ORDER},
        "team_gd_feature_names": list(TEAM_GD_FEATURE_NAMES),
        "team_gd_w": {str(m): np.round(W["team_gd_w"][m], 5).tolist() for m in MINUTES},
        "tf_feature_names": list(TF5V5_FEATURE_NAMES),
        "tf_w0": np.round(W["tf_w0"], 5).tolist(),
        "tf_w1": np.round(W["tf_w1"], 5).tolist(),
        "pregame_w": np.round(W["pregame_w"], 5).tolist(),
        "markov_extra_names": list(MARKOV_EXTRA_FEATURES),
        "markov_u015_w": np.round(W["markov_u015_w"], 5).tolist(),
        "markov_u1525_w": np.round(W["markov_u1525_w"], 5).tolist(),
        "markov_pre_w": np.round(W["markov_pre_w"], 5).tolist(),
        "markov_c15": round(float(W["markov_c15"]), 5),
        "beta_gold": {str(k): round(float(v), 4) for k, v in beta_gold.items()},
        "sim_hazard": sim_hazard,
        "meta": {
            "lane_2026_oos": lane_summary,
            "team_gd_2026_oos": tgd_summary,
            "tf_2026_oos": tf_oos,
            "duration_2026_oos": duration_2026_oos,
            "lco_pregame_delta_ll": lco_res["pregame"]["delta_ll"],
            "lco_15m_delta_ll": lco_res["15m"]["delta_ll"],
            "lco_25m_delta_ll": lco_res["25m"]["delta_ll"],
            "lco_34m_delta_ll": lco_res["34m+"]["delta_ll"],
            "late34_quartiles_2026": {"quartiles": late_q, "q4_minus_q1_pp": round(spread, 2), "se_pp": round(spread_se, 2)},
            "pick_rating_2026": pick_rating,
            "feature_snr": feature_snr,
        },
    }
    OUT_WEIGHTS.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT_WEIGHTS} ({OUT_WEIGHTS.stat().st_size / 1024:.1f} KB) in {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
