"""Calibrate the universal physics weights (zero champion-ID parameters, zero matchup tables).

  A. lane GD15 per role            ridge on skill-deconfounded role gold
  B. team gold at 10/15/20/25m     ridge on skill-deconfounded team gold
  C. 5v5 win given the gold state  joint sign-constrained logit, w(t) = w0 + tau(t) * w1
  D. pre-game win                  ridge logit on the even-gold 25m fight features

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
    LANE_GD15_CAPS,
    LANE_EXTRA_FEATURES,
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
MANUAL_RUBRIC = ("team_utility_budget", "dmg_overinvest_tax")  # fed by champion_attributes.json
FREE_SIGN = {"global_reach", "team_gold_elast"}
ZERO_EARLY = {"ornn_masterwork", "assassin_vs_def_wall"}
NO_SMOOTH = {"global_reach", "assassin_vs_def_wall"}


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


def fit_logit(X: np.ndarray, y: np.ndarray, off: np.ndarray, sw: np.ndarray, l2: float) -> np.ndarray:
    def obj(w: np.ndarray) -> tuple[float, np.ndarray]:
        z = off + X @ w
        return float(np.sum(sw * nll(y, z)) + 0.5 * l2 * (w @ w)), X.T @ (sw * (sigmoid(z) - y)) + l2 * w

    return minimize(obj, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x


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
    ones, z0 = np.ones(N), np.zeros(N)

    print(f"PARLINE PHYSICS CALIBRATION | {int(use.sum()):,} games {date.fromordinal(int(date_ord[use].min()))} -> {date.fromordinal(end - 1)} "
          f"| half-life {HALF_LIFE_D:.0f}d, refit every {REFIT_MONTHS} months")

    rng = np.random.default_rng(42)
    champ_folds_5 = rng.integers(0, 5, size=NC + 1)
    champ_folds_20 = rng.integers(0, 20, size=NC + 1)
    has5 = [np.any(champ_folds_5[ib] == k, axis=1) | np.any(champ_folds_5[ir] == k, axis=1) for k in range(5)]

    # ---------------- weight-independent features and targets ----------------
    gp_diff = eng.gold_passive_15m[ib] - eng.gold_passive_15m[ir]
    deconf_gd15 = data["deconf_gd15"].astype(np.float64)
    X_lane = [eng.lane_physics_features(ib, ir, ri) for ri in range(5)]
    y_lane = deconf_gd15 - gp_diff
    units = eng.evaluate_units_skirmish(ib, ir)
    X_tg_static = eng.team_gold_static_features(ib, ir, units)
    y_tgd = {m: data[f"deconf_team_gd{m}"].astype(np.float64) for m in MINUTES}

    tgd15 = np.nan_to_num(data["team_gd15"].astype(np.float64))
    tgd25 = np.nan_to_num(data["team_gd25"].astype(np.float64))
    X_tf15 = eng.teamfight_5v5_physics_features(ib, ir, 15, tgd15)[0]
    X_tf25 = eng.teamfight_5v5_physics_features(ib, ir, 25, tgd25)[0]
    X_tf35 = eng.teamfight_5v5_physics_features(ib, ir, 35, tgd25)[0]
    X_ev25 = eng.teamfight_5v5_physics_features(ib, ir, 25, z0)[0]
    X_ev35 = eng.teamfight_5v5_physics_features(ib, ir, 35, z0)[0]
    X_at = {"15m": X_tf15, "25m": X_tf25, "30m+": X_tf35, "34m+": X_tf35}
    eta = {
        "15m": data["eta_win_role_15m"], "25m": data["eta_win_role_25m"],
        "30m+": data["eta_win_late30"], "34m+": data["eta_win_late34"], "pregame": data["eta_pregame"],
    }
    eta = {k: v.astype(np.float64) for k, v in eta.items()}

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

    # ---------------- C: joint 5v5 fit ----------------
    def joint_rows(mask: np.ndarray, sw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Stack the horizons, parameterized as [w_early (tau=0), w_late (tau=1)] so sign bounds hold at both ends."""
        Xs, ys, offs, ws = [], [], [], []
        for nm, tau, wgt in SLICES:
            m = mask & np.isfinite(eta[nm])
            Xs.append(np.hstack([(1.0 - tau) * X_at[nm][m], tau * X_at[nm][m]]) / scale_2d)
            ys.append(y_win[m])
            offs.append(eta[nm][m])
            ws.append(wgt * sw[m])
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

    # L2 strengths: 2024 -> 2025, half plain temporal and half on 2025 games containing champions hidden from the 2024 fit
    t_sel = time.perf_counter()
    tr24, va25 = joint_rows(pre25, ones), joint_rows(in25, ones)
    lco_rows = [(joint_rows(pre25 & ~h, ones), joint_rows(in25 & h, ones)) for h in has5]
    best = (float("inf"), 600.0, 250.0)
    for l0 in (150.0, 300.0, 600.0, 1200.0, 2500.0):
        for l1 in (250.0, 600.0, 1500.0, 4000.0):
            s, n = joint_val(fit_joint(tr24, l0, l1), va25)
            parts = [joint_val(fit_joint(tr, l0, l1), va) for tr, va in lco_rows]
            best = min(best, (0.5 * s / n + 0.5 * sum(p[0] for p in parts) / sum(p[1] for p in parts), l0, l1))
    lam0, lam1 = best[1], best[2]

    def lco_pre(lam: float) -> float:
        tot, n = 0.0, 0
        for h in has5:
            tr, va = pre25 & ~h, in25 & h
            w = fit_logit(X_ev25[tr] / pre_sd, y_win[tr], eta["pregame"][tr], ones[tr], lam) / pre_sd
            tot += float(nll(y_win[va], eta["pregame"][va] + X_ev25[va] @ w).sum())
            n += int(va.sum())
        return tot / n

    lam_pre = min((300.0, 1000.0, 3000.0, 10000.0), key=lco_pre)
    print(f"L2 selected on 2024->2025: joint lam0={lam0:.0f} lam1={lam1:.0f}, pre-game lam={lam_pre:.0f} ({time.perf_counter() - t_sel:.1f}s)")

    # ---------------- one full fit ----------------
    def fit(mask: np.ndarray, cut: int) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
        """Fit A-D on ``mask`` with recency weights anchored at ``cut``; returns weights and all-game predictions."""
        sw = recency(mask, cut)
        lane_fits = [fit_lane(ri, mask, sw) for ri in range(5)]
        lane = np.clip(np.column_stack([X_lane[ri] @ lane_fits[ri][0] for ri in range(5)]) + gp_diff, -LANE_GD15_CAPS, LANE_GD15_CAPS)
        X_tg = eng.team_gold_physics_features(ib, ir, lane, units, X_tg_static)
        team_gd_w = {}
        for m in MINUTES:
            mm = mask & np.isfinite(y_tgd[m])
            team_gd_w[m] = RidgeCV(alphas=np.logspace(2.0, 5.5, 16), fit_intercept=False).fit(X_tg[mm], y_tgd[m][mm], sample_weight=sw[mm]).coef_
        theta = fit_joint(joint_rows(mask, sw), lam0, lam1) / scale_2d
        theta_auto = fit_joint(joint_rows(mask, sw), lam0, lam1, joint_bounds(MANUAL_RUBRIC)) / scale_2d
        w0, w1 = theta[:D], theta[D:] - theta[:D]
        pregame_w = fit_logit(X_ev25[mask] / pre_sd, y_win[mask], eta["pregame"][mask], sw[mask], lam_pre) / pre_sd
        W = {
            "lane_w": {rn: lane_fits[ri][0] for ri, rn in enumerate(ROLE_ORDER)}, "lane_alpha": [a for _, a in lane_fits], "team_gd_w": team_gd_w,
            "tf_w0": w0, "tf_w1": w1, "pregame_w": pregame_w,
        }
        P = {"lane": lane, "ev35": X_ev35 @ (w0 + w1), "pregame": X_ev25 @ pregame_w}
        for m in MINUTES:
            P[f"gd{m}"] = X_tg @ team_gd_w[m]
        for nm, tau, _ in SLICES:
            P[nm] = X_at[nm] @ (w0 + tau * w1)
            P[f"auto {nm}"] = X_at[nm] @ ((1.0 - tau) * theta_auto[:D] + tau * theta_auto[D:])
        return W, P

    # ---------------- walk-forward ----------------
    starts, yy, mm = [], 2025, 1
    while date(yy, mm, 1).toordinal() < end:
        starts.append(date(yy, mm, 1).toordinal())
        mm += REFIT_MONTHS
        yy, mm = yy + (mm > 12), (mm - 1) % 12 + 1
    WF: dict[str, np.ndarray] = {}
    pre_w_by_q: dict[int, np.ndarray] = {}
    for q0, q1 in zip(starts, starts[1:] + [end]):
        W, P = fit(use & (date_ord < q0), q0)
        te = use & (date_ord >= q0) & (date_ord < q1)
        for k, v in P.items():
            WF.setdefault(k, np.full(v.shape, np.nan))[te] = v[te]
        pre_w_by_q[q0] = W["pregame_w"]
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
    for nm in ("pregame", *(s[0] for s in SLICES)):
        row = gain(nm, WF[nm], in26)
        row["frozen_delta_ll"] = gain(nm, P26[nm], in26)["delta_ll"]
        row["delta_ll_2025"] = gain(nm, WF[nm], in25)["delta_ll"]
        if nm != "pregame":
            row["auto_delta_ll"] = gain(f"auto {nm}", WF[f"auto {nm}"], in26)["delta_ll"]
        tf_oos[nm] = row
        auto = f"{row['auto_delta_ll']:+.5f}" if "auto_delta_ll" in row else "-"
        print(f"  {nm:8s} {row['n']:7,} | {row['delta_ll']:+13.5f} {row['z']:+6.2f} | {row['frozen_delta_ll']:+11.5f} | {auto:>14s} | {row['delta_ll_2025']:+13.5f}")

    # ---------------- held-out champions (fit through 2025, score 2026 games containing a hidden champion) ----------------
    sw26 = recency(pre26, Y26)
    lco25, lco34 = np.full(N, np.nan), np.full(N, np.nan)
    for fk in range(20):
        has = np.any(champ_folds_20[ib] == fk, axis=1) | np.any(champ_folds_20[ir] == fk, axis=1)
        th = fit_joint(joint_rows(pre26 & ~has, sw26), lam0, lam1) / scale_2d
        te = in26 & has & np.isnan(lco25)
        lco25[te] = X_tf25[te] @ (0.5 * th[:D] + 0.5 * th[D:])
        lco34[te] = X_tf35[te] @ th[D:]
    lco_25, lco_34 = gain("25m", lco25, in26), gain("34m+", lco34, in26)
    print(f"\nHELD-OUT CHAMPIONS (20 folds; 2026 games with >=1 champion hidden from the fit): "
          f"25m {lco_25['delta_ll']:+.5f} (n={lco_25['n']:,}) | 34m+ {lco_34['delta_ll']:+.5f} (n={lco_34['n']:,})")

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

    # ---------------- pick ratings: does the engine's rating of a pick predict how that pick does? ----------------
    # Rating = mean pre-game logit change when the champion replaces the blue pick of that role in sampled real drafts.
    S = 150
    idx = np.random.default_rng(0).choice(np.flatnonzero(use), S, replace=False)
    b0, r0 = ib[idx], ir[idx]
    F = np.zeros((NC, 5, D))
    base_x = eng.teamfight_5v5_physics_features(b0, r0, 25, np.zeros(S))[0]
    for ri in range(5):
        B = np.repeat(b0[None], NC, axis=0)
        B[:, :, ri] = np.arange(NC)[:, None]
        Xs = eng.teamfight_5v5_physics_features(B.reshape(-1, 5), np.tile(r0, (NC, 1)), 25, np.zeros(NC * S))[0].reshape(NC, S, D)
        others = np.concatenate([np.delete(b0, ri, axis=1), r0], axis=1)
        valid = ~(np.arange(NC)[:, None, None] == others[None]).any(axis=2)  # skip drafts already containing the champion
        F[:, ri] = ((Xs - base_x[None]) * valid[:, :, None]).sum(axis=1) / np.maximum(valid.sum(axis=1), 1)[:, None]

    rows26 = np.flatnonzero(in26)
    cr_b, cr_r = ib[rows26] * 5 + np.arange(5), ir[rows26] * 5 + np.arange(5)
    A = np.zeros((len(rows26), (NC + 1) * 5))
    np.add.at(A, (np.arange(len(rows26))[:, None], cr_b), 1.0)
    np.add.at(A, (np.arange(len(rows26))[:, None], cr_r), -1.0)
    p_base = sigmoid(eta["pregame"][rows26])
    var = p_base * (1.0 - p_base)
    effect = np.linalg.solve(A.T @ (A * var[:, None]) + 15.0 * np.eye(A.shape[1]), A.T @ (y_win[rows26] - p_base))  # logit vs skill expectation
    picks = np.abs(A).sum(axis=0)
    keep = np.flatnonzero((picks >= 80) & (np.arange(A.shape[1]) < NC * 5))
    k_ch, k_role, k_n = keep // 5, keep % 5, picks[keep]
    q_of_game = np.searchsorted(np.array(starts), date_ord[rows26], side="right") - 1
    rate_wf = np.zeros(len(keep))  # the rating each pick carried on the day it was played
    for qi in np.unique(q_of_game):
        T = F @ pre_w_by_q[starts[qi]]
        g = q_of_game == qi
        rate_wf += T[k_ch, k_role] * (np.abs(A[g][:, keep]).sum(axis=0) / k_n)
    rate_frozen = (F @ W26["pregame_w"])[k_ch, k_role]

    def centered(v: np.ndarray) -> np.ndarray:  # compare within role
        out = v.copy()
        for ri in range(5):
            out[k_role == ri] -= np.average(v[k_role == ri], weights=k_n[k_role == ri])
        return out

    def wcorr(a: np.ndarray, b: np.ndarray, w: np.ndarray) -> float:
        a, b = a - np.average(a, weights=w), b - np.average(b, weights=w)
        return float((w * a * b).sum() / np.sqrt((w * a * a).sum() * (w * b * b).sum()))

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
    # champion-level mean residual and mean feature exposure at 25m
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
    W, _ = fit(use, end)
    sw_all = recency(use, end)
    sf_logit = data["sf_logit"].astype(np.float64)

    def late_beta_gold(min_dur_s: float) -> float:
        """Win logit per +1000g of 25m gold among games lasting at least ``min_dur_s``."""
        m = use & np.isfinite(data["team_gd25"]) & (data["duration_s"] >= min_dur_s)
        X = np.column_stack([np.ones(int(m.sum())), data["team_gd25"][m].astype(np.float64) / 1000.0, sf_logit[m]])
        return float(max(0.05, fit_logit(X, y_win[m], np.zeros(int(m.sum())), sw_all[m], 0.0)[1]))

    b35 = late_beta_gold(2040.0)
    beta_gold = dict(zip(MINUTES, data["beta_gold_10_15_20_25"].tolist())) | {30: late_beta_gold(1800.0), 35: b35, 40: max(late_beta_gold(2280.0), 0.65 * b35)}

    print(f"\nSHIPPED 5v5 WEIGHTS (fit through {date.fromordinal(end - 1)})")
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
        "beta_gold": {str(k): round(float(v), 4) for k, v in beta_gold.items()},
        "meta": {
            "lane_2026_oos": lane_summary,
            "team_gd_2026_oos": tgd_summary,
            "tf_2026_oos": tf_oos,
            "lco_25m_delta_ll": lco_25["delta_ll"],
            "lco_34m_delta_ll": lco_34["delta_ll"],
            "late34_quartiles_2026": {"quartiles": late_q, "q4_minus_q1_pp": round(spread, 2), "se_pp": round(spread_se, 2)},
            "pick_rating_2026": pick_rating,
            "feature_snr": feature_snr,
        },
    }
    OUT_WEIGHTS.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT_WEIGHTS} ({OUT_WEIGHTS.stat().st_size / 1024:.1f} KB) in {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
