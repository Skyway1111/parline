"""Calibrate Universal First-Principles Physical Law Weights on Skill-Deconfounded Pro Reality.

Fits ZERO champion-ID parameters and ZERO matchup lookup tables. Estimates ONLY the
compact, strictly antisymmetric universal physical weights governing:
  A. 1v1/2v2 Role Lane Physics (GD15 per role, e.g. gold value of +150 range, waveclear, Lv3/Lv6 duel)
  B. 5v5 Team Gold Trajectory Physics (10m -> 15m -> 20m -> 25m)
  C. 5v5 Spatial-Temporal Lanchester Teamfight & Even-Gold Scaling Physics (10m -> 40m)

Strictly fits on 2024-2025 deconfounded data and proves generalization via:
  1. Strict 2026 Temporal Holdout (~9,000 unseen future pro games)
  2. 5-Fold Zero-Shot Leave-Champions-Out CV (unseen champions held out completely during fitting!)

Run with predictor venv (needs scipy + sklearn):
    PYTHONPATH=src ../lol-match-predictor/.venv/bin/python scripts/calibrate_physics_laws.py
"""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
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
    TEAM_GD_FEATURE_NAMES,
    TF5V5_FEATURE_NAMES,
    PurePhysicsEngine,
)
from parline.roles import ROLE_ORDER  # noqa: E402

DECONF_NPZ = ROOT / ".cache" / "deconfounded_pro_2024_2026.npz"
OUT_WEIGHTS = ROOT / "data" / "physics_weights_v2.json"


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    m = (~np.isnan(x)) & (~np.isnan(y))
    x, y = x[m], y[m]
    if len(x) < 3:
        return 0.0
    rx = np.argsort(np.argsort(x)).astype(np.float64)
    ry = np.argsort(np.argsort(y)).astype(np.float64)
    rx -= rx.mean()
    ry -= ry.mean()
    den = float(np.sqrt((rx * rx).sum() * (ry * ry).sum()))
    return float((rx * ry).sum() / den) if den > 1e-12 else 0.0


def pearson(x: np.ndarray, y: np.ndarray) -> float:
    m = (~np.isnan(x)) & (~np.isnan(y))
    x, y = x[m], y[m]
    if len(x) < 3:
        return 0.0
    x = x - x.mean()
    y = y - y.mean()
    den = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return float((x * y).sum() / den) if den > 1e-12 else 0.0


def logloss(y: np.ndarray, eta: np.ndarray) -> float:
    return float(np.mean(np.logaddexp(0.0, eta) - y * eta))


def main() -> None:
    t0 = time.perf_counter()
    eng = PurePhysicsEngine(ROOT / "data", weights_path=ROOT / "data" / "__nonexistent__.json")
    data = np.load(DECONF_NPZ, allow_pickle=False)

    blue_champs = data["blue_champs"]
    red_champs = data["red_champs"]
    N = len(blue_champs)
    ib, ir = eng._encode_batch(blue_champs.tolist(), red_champs.tolist())
    # Filter rows where all 10 champions are known in calc_physics_v2
    known_10 = np.all(ib < eng.unknown_id, axis=1) & np.all(ir < eng.unknown_id, axis=1)
    is_train = data["is_train"].astype(bool) & known_10
    is_test = data["is_test"].astype(bool) & known_10

    print("=" * 80)
    print("PARLINE UNIVERSAL FIRST-PRINCIPLES PHYSICS CALIBRATION (ZERO CHAMPION-ID MEMORY)")
    print(f"Total games: {N:,} | Known-10 Train (2024-25): {int(is_train.sum()):,} | Test (2026): {int(is_test.sum()):,}")
    print("=" * 80)

    # Deterministic champion fold partitions for Zero-Shot Leave-Champions-Out proofs!
    rng = np.random.default_rng(42)
    champ_folds_5 = rng.integers(0, 5, size=len(eng.champions) + 1)
    champ_folds_20 = rng.integers(0, 20, size=len(eng.champions) + 1)

    # ------------------------------------------------------------------
    # SUBSYSTEM A: 1v1 / 2v2 Role Lane Physics (Deconfounded GD15!)
    # ------------------------------------------------------------------
    print("\n[A] 1v1 / 2v2 LANE PHYSICS CALIBRATION (LCO-Selected Ridge on Deconfounded GD15)")
    deconf_gd15 = data["deconf_gd15"].astype(np.float64)
    gp_diff = eng.gold_passive_15m[ib] - eng.gold_passive_15m[ir]

    lane_w: dict[str, np.ndarray] = {}
    lane_pred_gd15 = np.zeros((N, 5), dtype=np.float64)
    lane_lco_pred = np.full((N, 5), np.nan, dtype=np.float64)
    lane_summary: dict[str, Any] = {}
    alphas_lane = np.logspace(2.0, 5.2, 20)

    def _fit_ridge_lco(X: np.ndarray, y: np.ndarray, mask: np.ndarray, f_b: np.ndarray, f_r: np.ndarray) -> tuple[np.ndarray, float]:
        """Select Ridge alpha by 5-fold Leave-Champions-Out CV on training split -> forces universal laws!"""
        X_m, y_m, fb_m, fr_m = X[mask], y[mask], f_b[mask], f_r[mask]
        sd = np.maximum(X_m.std(axis=0), 1e-4)
        Xs = X_m / sd[None, :]
        best_a, best_mse = float(alphas_lane[len(alphas_lane) // 2]), float("inf")
        # Precompute fold Gram matrices for instant O(D^3) sweep
        fold_data = []
        for fk in range(5):
            tr_f = (fb_m != fk) & (fr_m != fk)
            va_f = (fb_m == fk) | (fr_m == fk)
            if tr_f.sum() < 400 or va_f.sum() < 100:
                continue
            Xtr, ytr = Xs[tr_f], y_m[tr_f]
            fold_data.append((Xtr.T @ Xtr, Xtr.T @ ytr, Xs[va_f], y_m[va_f]))
        I_d = np.eye(Xs.shape[1])
        for a in alphas_lane:
            se_sum, n_sum = 0.0, 0
            for G, g, Xva, yva in fold_data:
                w = np.linalg.solve(G + a * I_d, g)
                err = yva - Xva @ w
                se_sum += float(np.dot(err, err))
                n_sum += len(yva)
            mse = se_sum / max(1, n_sum)
            if mse < best_mse:
                best_mse, best_a = mse, float(a)
        w_full = np.linalg.solve(Xs.T @ Xs + best_a * I_d, Xs.T @ y_m) / sd
        return w_full, best_a

    for ri, rname in enumerate(ROLE_ORDER):
        fnames = LANE_COMMON_FEATURES + LANE_EXTRA_FEATURES[rname]
        X_r = eng.lane_physics_features(ib, ir, ri)
        y_dec = deconf_gd15[:, ri] - gp_diff[:, ri]
        valid = ~np.isnan(y_dec)

        tr = is_train & valid
        te = is_test & valid
        cb_f = champ_folds_5[ib[:, ri]]
        cr_f = champ_folds_5[ir[:, ri]]

        w_r, best_a = _fit_ridge_lco(X_r, y_dec, tr, cb_f, cr_f)
        lane_w[rname] = w_r

        pred_all = X_r @ w_r + gp_diff[:, ri]
        lane_pred_gd15[:, ri] = pred_all

        # 5-fold Zero-Shot Leave-Champions-Out (LCO) proof on 2026 test games!
        lco_preds = np.full(N, np.nan, dtype=np.float64)
        for fk in range(5):
            tr_fk = tr & (cb_f != fk) & (cr_f != fk)
            te_fk = te & ((cb_f == fk) | (cr_f == fk))
            if tr_fk.sum() < 500 or te_fk.sum() < 50:
                continue
            sd_k = np.maximum(X_r[tr_fk].std(axis=0), 1e-4)
            Xs_k = X_r[tr_fk] / sd_k[None, :]
            w_fk = np.linalg.solve(Xs_k.T @ Xs_k + best_a * np.eye(X_r.shape[1]), Xs_k.T @ y_dec[tr_fk]) / sd_k
            p_fk = X_r[te_fk] @ w_fk + gp_diff[te_fk, ri]
            unset = np.isnan(lco_preds[te_fk])
            idx_te = np.flatnonzero(te_fk)
            lco_preds[idx_te[unset]] = p_fk[unset]
        lane_lco_pred[:, ri] = lco_preds

        # Per-game correlation on unseen 2026 (deconfounded)
        r_game_26 = pearson(pred_all[te], deconf_gd15[te, ri])
        r_lco_26 = pearson(lco_preds[te], deconf_gd15[te, ri])

        # Large-n 1v1 matchup pairs (n>=25 in 2026 unseen, and n>=50 across all 2024-26)
        def _pair_metrics(mask: np.ndarray, min_n: int, preds_vec: np.ndarray) -> tuple[int, float, float, float]:
            acc: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
            for idx in np.flatnonzero(mask):
                ca, cb = str(blue_champs[idx, ri]), str(red_champs[idx, ri])
                val = float(deconf_gd15[idx, ri])
                pv = float(preds_vec[idx])
                if np.isnan(pv):
                    continue
                if ca < cb:
                    a = acc[(ca, cb)]
                    a[0] += 1.0
                    a[1] += val
                    a[2] += pv
                elif cb < ca:
                    a = acc[(cb, ca)]
                    a[0] += 1.0
                    a[1] -= val
                    a[2] -= pv
            emp_l, prd_l = [], []
            for cnt, se, sp in acc.values():
                if cnt >= min_n:
                    emp_l.append(se / cnt)
                    prd_l.append(sp / cnt)
            if len(emp_l) < 5:
                return 0, 0.0, 0.0, 0.0
            ea, pa = np.array(emp_l), np.array(prd_l)
            sig = np.abs(ea) >= 100.0
            sacc = float(np.mean(np.sign(pa[sig]) == np.sign(ea[sig])) * 100.0) if sig.any() else 0.0
            return len(emp_l), spearman(pa, ea), sacc, float(np.mean(np.abs(pa - ea)))

        n26, sp26, sa26, mae26 = _pair_metrics(te, 20, pred_all)
        n26_lco, sp26_lco, sa26_lco, _ = _pair_metrics(te, 20, lco_preds)
        print(
            f"  {rname.upper():3s} | 2026 game r={r_game_26:+.3f} (LCO unseen-champ r={r_lco_26:+.3f}) | "
            f"2026 pairs(n>=20, k={n26:3d}): Sp={sp26:+.3f} Sign={sa26:4.1f}% MAE={mae26:3.0f}g "
            f"[LCO Sp={sp26_lco:+.3f}] | alpha_lco={best_a:.0f}"
        )
        # Print top 6 learned physical drivers for this role
        top_idx = np.argsort(np.abs(w_r))[::-1][:6]
        drv = ", ".join(f"{fnames[j]}={w_r[j]:+.0f}g" for j in top_idx)
        print(f"        Drivers: {drv}")
        lane_summary[rname] = {
            "game_r_2026": round(r_game_26, 3),
            "game_r_lco_2026": round(r_lco_26, 3),
            "pairs_2026": n26,
            "pair_spearman_2026": round(sp26, 3),
            "pair_spearman_lco_2026": round(sp26_lco, 3),
            "pair_sign_acc_2026": round(sa26, 1),
            "pair_mae_2026": round(mae26, 0),
            "top_drivers": {fnames[j]: round(float(w_r[j]), 1) for j in top_idx},
        }

    # Inject calibrated lane_w into engine for Subsystem B
    eng.weights["lane_w"] = lane_w

    # ------------------------------------------------------------------
    # SUBSYSTEM B: Coupled 5v5 Team Gold Trajectory (10m -> 25m)
    # ------------------------------------------------------------------
    print("\n[B] 5v5 TEAM GOLD TRAJECTORY CALIBRATION (Deconfounded Team GD10/15/20/25)")
    units = eng.evaluate_units_skirmish(ib, ir)
    X_tg = eng.team_gold_physics_features(ib, ir, lane_pred_gd15, units)
    team_gd_w: dict[int, np.ndarray] = {}
    exp_gd_pred: dict[int, np.ndarray] = {}
    alphas_tg = np.logspace(2.0, 5.5, 16)
    tgd_summary: dict[str, Any] = {}

    for m in (10, 15, 20, 25):
        y_tgd = data[f"deconf_team_gd{m}"].astype(np.float64)
        valid = ~np.isnan(y_tgd)
        tr = is_train & valid
        te = is_test & valid
        reg = RidgeCV(alphas=alphas_tg, fit_intercept=False)
        reg.fit(X_tg[tr], y_tgd[tr])
        team_gd_w[m] = reg.coef_.astype(np.float64)
        pred = X_tg @ team_gd_w[m]
        exp_gd_pred[m] = pred
        sp_dec = spearman(pred[te], y_tgd[te])
        sp_raw = spearman(pred[te], data[f"team_gd{m}"][te].astype(np.float64))
        r2_dec = float(1.0 - np.sum((y_tgd[te] - pred[te]) ** 2) / np.sum((y_tgd[te] - y_tgd[te].mean()) ** 2))
        print(
            f"  Team GD@{m:2d}m (2026 OOS) | Deconf Spearman={sp_dec:+.3f} (R²={r2_dec:+.4f}) | "
            f"Raw Spearman={sp_raw:+.3f} | std(pred)={pred[te].std():.0f}g"
        )
        tgd_summary[str(m)] = {
            "deconf_spearman_2026": round(sp_dec, 3),
            "raw_spearman_2026": round(sp_raw, 3),
            "deconf_r2_2026": round(r2_dec, 4),
        }

    eng.weights["team_gd_w"] = team_gd_w

    # ------------------------------------------------------------------
    # SUBSYSTEM C: 5v5 Spatial-Temporal Lanchester Teamfight & Scaling Physics
    # ------------------------------------------------------------------
    print("\n[C] 5v5 EVEN-GOLD SCALING & TEAMFIGHT PHYSICS CALIBRATION (Fixed Skill+Gold Offsets!)")
    y_win = data["blue_won"].astype(np.float64)
    dur_s = data["duration_s"].astype(np.float64)
    z0 = np.zeros(N, dtype=np.float64)

    # Compute 20D pure-physics 5v5 features at 15m, 25m, and 35m (at actual gold for 15/25m, even/gd25 for late!)
    t_f0 = time.perf_counter()
    tgd15_act = np.nan_to_num(data["team_gd15"].astype(np.float64), nan=0.0)
    tgd25_act = np.nan_to_num(data["team_gd25"].astype(np.float64), nan=0.0)
    X_tf15, _ = eng.teamfight_5v5_physics_features(ib, ir, 15, tgd15_act)
    X_tf25, _ = eng.teamfight_5v5_physics_features(ib, ir, 25, tgd25_act)
    X_tf35, _ = eng.teamfight_5v5_physics_features(ib, ir, 35, tgd25_act)
    # Also even-gold features for pure scaling evaluation
    X_ev15, _ = eng.teamfight_5v5_physics_features(ib, ir, 15, z0)
    X_ev25, _ = eng.teamfight_5v5_physics_features(ib, ir, 25, z0)
    X_ev35, _ = eng.teamfight_5v5_physics_features(ib, ir, 35, z0)
    print(f"  Computed 5v5 spatial-temporal Lanchester features for {N:,} games in {time.perf_counter()-t_f0:.1f}s")

    # Joint multi-horizon fit of (w0, w1) where w(t) = w0 + tau(t) * w1:
    #   - 15m games (tau=0.0): offset = eta_win_role_15m (Skill + Side + RoleGD15 + RoleXP15)
    #   - 25m games (tau=0.5): offset = eta_win_role_25m (Skill + Side + RoleGD25 + RoleXP25)
    #   - Late >=30m (tau=0.8): offset = eta_win_late30 (Skill + Side + GD25)
    #   - Late >=34m (tau=1.0): offset = eta_win_late34 (Skill + Side + GD25)
    D = len(TF5V5_FEATURE_NAMES)
    eta15 = data["eta_win_role_15m"].astype(np.float64)
    eta25 = data["eta_win_role_25m"].astype(np.float64)
    eta30 = data["eta_win_late30"].astype(np.float64)
    eta34 = data["eta_win_late34"].astype(np.float64)
    eta_pre = data["eta_pregame"].astype(np.float64)

    slices_def = [
        ("15m", 0.0, X_tf15, eta15, 0.45),
        ("25m", 0.5, X_tf25, eta25, 0.90),
        ("30m+", 0.80, X_tf35, eta30, 0.85),
        ("34m+", 1.0, X_tf35, eta34, 1.15),
    ]

    def _build_joint(mask_base: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        Xs, ys, offs, sws = [], [], [], []
        for _nm, tau, Xm, etam, wgt in slices_def:
            m = mask_base & (~np.isnan(etam))
            Xm_s = Xm[m]
            # Parameterize directly in [w_early (tau=0), w_late (tau=1)]:
            #   w(tau) = (1 - tau) * w_early + tau * w_late
            # so physical non-negativity bounds apply cleanly at BOTH early and late horizons!
            Xs.append(np.hstack([(1.0 - tau) * Xm_s, tau * Xm_s]))
            ys.append(y_win[m])
            offs.append(etam[m])
            sws.append(np.full(int(m.sum()), wgt, dtype=np.float64))
        return np.vstack(Xs), np.concatenate(ys), np.concatenate(offs), np.concatenate(sws)

    X_jtr, y_jtr, off_jtr, sw_jtr = _build_joint(is_train)
    X_jte, y_jte, off_jte, sw_jte = _build_joint(is_test)

    # Standardize columns using max std across 15m/25m/35m so late-ramping features (e.g. ornn_masterwork)
    # are never over-penalized by 2.8x relative to 25m std!
    col_sd = np.maximum(
        np.maximum(X_tf15[is_train].std(axis=0), X_tf25[is_train].std(axis=0)),
        np.maximum(X_tf35[is_train].std(axis=0), 1e-4),
    )
    scale_2d = np.concatenate([col_sd, col_sd])
    X_jtr_s = X_jtr / scale_2d[None, :]
    X_jte_s = X_jte / scale_2d[None, :]

    # Strict physical sign constraints: every positive-causal mechanism must have w >= 0
    # (prevents collinear ridge sign inversions like rewarding mono-damage or dual-enchanter!).
    # Only genuinely two-sided tradeoffs (global_reach, team_gold_elast) are unconstrained.
    _FREE_SIGN = {"global_reach", "team_gold_elast"}
    _ZERO_EARLY = {"ornn_masterwork", "assassin_vs_def_wall"}
    _NO_SMOOTH = {"global_reach", "assassin_vs_def_wall"}
    smooth_mask = np.array([0.0 if nm in _NO_SMOOTH else 1.0 for nm in TF5V5_FEATURE_NAMES], dtype=np.float64)
    bounds_early, bounds_late = [], []
    for j, nm in enumerate(TF5V5_FEATURE_NAMES):
        if nm in _FREE_SIGN:
            bounds_early.append((None, None))
            bounds_late.append((None, None))
        elif nm == "team_summon_body":
            # Riot Trait_Pet combat summon signal: keep modest cap to preserve LCO stability
            bounds_early.append((0.0, 0.14 * float(col_sd[j])))
            bounds_late.append((0.0, 0.14 * float(col_sd[j])))
        elif nm in _ZERO_EARLY:
            # Late-activating mechanisms (Ornn Masterwork Lv13+, Carry Armor/Support/Zhonya wall >15m)
            bounds_early.append((0.0, 0.0))
            bounds_late.append((0.0, None))
        else:
            bounds_early.append((0.0, None))
            bounds_late.append((0.0, None))
    bounds_2d = bounds_early + bounds_late

    def _fit_joint_w(X_tr_s: np.ndarray, y_tr: np.ndarray, off_tr: np.ndarray, sw_tr: np.ndarray, lam0: float, lam1: float) -> np.ndarray:
        # Penalize both overall magnitude (lam0) and early->late slope smoothness (lam1 * ||w_late - w_early||^2)
        def obj(theta: np.ndarray) -> tuple[float, np.ndarray]:
            z = off_tr + X_tr_s @ theta
            nll = float(np.sum(sw_tr * (np.logaddexp(0.0, z) - y_tr * z)))
            p = 1.0 / (1.0 + np.exp(-np.clip(z, -35.0, 35.0)))
            grad = X_tr_s.T @ (sw_tr * (p - y_tr))
            we, wl = theta[:D], theta[D:]
            diff = (wl - we) * smooth_mask
            reg_val = 0.5 * lam0 * float(np.dot(we, we) + np.dot(wl, wl)) + 0.5 * lam1 * float(np.dot(diff, diff))
            grad[:D] += lam0 * we - lam1 * diff * smooth_mask
            grad[D:] += lam0 * wl + lam1 * diff * smooth_mask
            return nll + reg_val, grad

        res = minimize(obj, np.zeros(2 * D), jac=True, method="L-BFGS-B", bounds=bounds_2d, options={"maxiter": 400})
        return res.x / scale_2d

    # Select regularization strictly via 2024->2025 temporal split + 5-fold LCO inside 2024-2025 (NEVER peeks at 2026!)
    date_ord = data["date_ord"]
    is_tr_24 = is_train & (date_ord < 739252)   # < 2025-01-01
    is_va_25 = is_train & (date_ord >= 739252)  # 2025
    X_24, y_24, off_24, sw_24 = _build_joint(is_tr_24)
    X_25, y_25, off_25, sw_25 = _build_joint(is_va_25)
    X_24_s = X_24 / scale_2d[None, :]

    # Prebuild 5 internal LCO folds on 2024->2025 so regularization directly rewards zero-shot champion generalization!
    lco_val_folds = []
    for fk in range(5):
        has_fk = np.any(champ_folds_5[ib] == fk, axis=1) | np.any(champ_folds_5[ir] == fk, axis=1)
        tr_fk = is_tr_24 & (~has_fk)
        va_fk = is_va_25 & has_fk
        if tr_fk.sum() < 1500 or va_fk.sum() < 200:
            continue
        Xfk_tr, yfk_tr, ofk_tr, swfk_tr = _build_joint(tr_fk)
        Xfk_va, yfk_va, ofk_va, swfk_va = _build_joint(va_fk)
        lco_val_folds.append((Xfk_tr / scale_2d[None, :], yfk_tr, ofk_tr, swfk_tr, Xfk_va, yfk_va, ofk_va, swfk_va))

    best_lams = (600.0, 600.0)
    best_va_ll = float("inf")
    for l0 in (150.0, 300.0, 600.0, 1200.0, 2500.0):
        for l1 in (250.0, 600.0, 1500.0, 4000.0):
            w_cand = _fit_joint_w(X_24_s, y_24, off_24, sw_24, l0, l1)
            z_va = off_25 + X_25 @ w_cand
            ll_temp = float(np.average(np.logaddexp(0.0, z_va) - y_25 * z_va, weights=sw_25))
            # Blend 50% temporal 2024->2025 val + 50% internal LCO val
            lco_sum, lco_wsum = 0.0, 0.0
            for Xftr, yftr, oftr, swftr, Xfva, yfva, ofva, swfva in lco_val_folds:
                wf_c = _fit_joint_w(Xftr, yftr, oftr, swftr, l0, l1)
                zf_v = ofva + Xfva @ wf_c
                lco_sum += float(np.sum(swfva * (np.logaddexp(0.0, zf_v) - yfva * zf_v)))
                lco_wsum += float(np.sum(swfva))
            ll_lco = lco_sum / max(1.0, lco_wsum)
            ll_va = 0.5 * ll_temp + 0.5 * ll_lco
            if ll_va < best_va_ll:
                best_va_ll = ll_va
                best_lams = (l0, l1)

    w_joint = _fit_joint_w(X_jtr_s, y_jtr, off_jtr, sw_jtr, best_lams[0], best_lams[1])
    w_early = w_joint[:D]
    w_late = w_joint[D:]
    # Convert (w_early, w_late) back into engine's w(tau) = tf_w0 + tau * tf_w1 format
    tf_w0 = w_early
    tf_w1 = w_late - w_early
    print(f"  Selected L2=(lam0={best_lams[0]:.0f}, lam1={best_lams[1]:.0f}) on 2024->2025 split")

    # Derive late-game beta_gold (30m/35m/40m) empirically from 2024-2025 training games (zero magic constants, zero 2026 leakage!)
    sf_logit = data["sf_logit"].astype(np.float64)
    def _fit_train_beta_gold(min_dur_s: float) -> float:
        m = is_train & np.isfinite(data["team_gd25"]) & (dur_s >= min_dur_s)
        gm = data["team_gd25"][m].astype(np.float64) / 1000.0
        ym = y_win[m]
        sfm = sf_logit[m]
        def _nll(p: np.ndarray) -> float:
            z = p[0] + p[1] * gm + p[2] * sfm
            return float(np.mean(np.logaddexp(0.0, z) - ym * z))
        r = minimize(_nll, np.array([0.0, 0.3, 1.0]), method="BFGS")
        return float(max(0.05, r.x[1]))

    b30_emp = _fit_train_beta_gold(1800.0)
    b35_emp = _fit_train_beta_gold(2040.0)
    b40_raw = _fit_train_beta_gold(2280.0)
    # Floor 40m against 15-minute measurement attenuation between GD25 and 40m (keeps 40m par realistic near item cap)
    b40_emp = max(b40_raw, 0.65 * b35_emp)

    beta_g_arr = data["beta_gold_10_15_20_25"]
    beta_gold = {
        10: round(float(beta_g_arr[0]), 4),
        15: round(float(beta_g_arr[1]), 4),
        20: round(float(beta_g_arr[2]), 4),
        25: round(float(beta_g_arr[3]), 4),
        30: round(b30_emp, 4),
        35: round(b35_emp, 4),
        40: round(b40_emp, 4),
    }
    print(f"  Empirically derived late beta_gold (2024-25 train): 30m={beta_gold[30]:.4f}, 35m={beta_gold[35]:.4f}, 40m={beta_gold[40]:.4f} (raw38m={b40_raw:.4f})")
    eng.weights["tf_w0"] = tf_w0
    eng.weights["tf_w1"] = tf_w1
    eng.weights["beta_gold"] = beta_gold
    eng.weights["calibrated"] = True

    print("\n  STRICT 2026 OOS LOG-LOSS IMPROVEMENT OVER CHAMPION-BLIND SKILL+GOLD OFFSETS:")
    tf_oos_summary: dict[str, Any] = {}
    for nm, tau, Xm, etam, _ in slices_def:
        m26 = is_test & (~np.isnan(etam))
        w_t = tf_w0 + tau * tf_w1
        s_phys = Xm[m26] @ w_t
        ll_base = logloss(y_win[m26], etam[m26])
        ll_plus = logloss(y_win[m26], etam[m26] + s_phys)
        print(f"    {nm:5s} (n={int(m26.sum()):5,}): Skill+Gold={ll_base:.5f} -> +PurePhysics={ll_plus:.5f} (Δ={ll_plus-ll_base:+.5f})")
        tf_oos_summary[nm] = {"n": int(m26.sum()), "base_ll": round(ll_base, 5), "plus_phys_ll": round(ll_plus, 5), "delta_ll": round(ll_plus - ll_base, 5)}

    # Pre-game calibrated 6D physics combiner (select L2 strictly on 2024->2025 split, FIXED eta_pregame offset!)
    ev25_all, _ = eng.simulate_5v5_win_logit(ib, ir, 25, z0)
    ev35_all, _ = eng.simulate_5v5_win_logit(ib, ir, 35, z0)
    X_pre_all = eng.pregame_features(ib, ir, ev25_all, ev35_all, exp_gd_pred[15], exp_gd_pred[25])
    pre_sd = np.maximum(X_pre_all[is_train].std(axis=0), 1e-4)

    pre_bounds = [(0.0, None)] * X_pre_all.shape[1]
    def _fit_pre(mask_tr: np.ndarray, lam_pre: float) -> np.ndarray:
        Xs = X_pre_all[mask_tr] / pre_sd[None, :]
        yy, oo = y_win[mask_tr], eta_pre[mask_tr]
        def _obj(w_s: np.ndarray) -> tuple[float, np.ndarray]:
            z = oo + Xs @ w_s
            nll = float(np.sum(np.logaddexp(0.0, z) - yy * z))
            p = 1.0 / (1.0 + np.exp(-np.clip(z, -35.0, 35.0)))
            grad = Xs.T @ (p - yy) + lam_pre * w_s
            return nll + 0.5 * lam_pre * float(np.dot(w_s, w_s)), grad
        return minimize(_obj, np.zeros(Xs.shape[1]), jac=True, method="L-BFGS-B", bounds=pre_bounds).x / pre_sd

    best_lam_pre, best_pre_va = 8000.0, float("inf")
    for lp in (6000.0, 10000.0, 16000.0, 24000.0, 40000.0):
        # Select via 5-fold internal LCO on 2024->2025 so pregame weights respect pro-draft Nash equilibrium
        lco_ll, lco_n = 0.0, 0
        for fk in range(5):
            has_fk = np.any(champ_folds_5[ib] == fk, axis=1) | np.any(champ_folds_5[ir] == fk, axis=1)
            tr_fk = is_tr_24 & (~has_fk)
            va_fk = is_va_25 & has_fk
            if tr_fk.sum() < 1500 or va_fk.sum() < 200:
                continue
            wc = _fit_pre(tr_fk, lp)
            z_v = eta_pre[va_fk] + X_pre_all[va_fk] @ wc
            lco_ll += float(np.sum(np.logaddexp(0.0, z_v) - y_win[va_fk] * z_v))
            lco_n += int(va_fk.sum())
        ll_v = lco_ll / max(1, lco_n)
        if ll_v < best_pre_va:
            best_pre_va, best_lam_pre = ll_v, lp

    pregame_w = _fit_pre(is_train, best_lam_pre)
    eng.weights["pregame_w"] = pregame_w
    phys_pre_26 = X_pre_all[is_test] @ pregame_w
    ll_pre_base = logloss(y_win[is_test], eta_pre[is_test])
    ll_pre_plus = logloss(y_win[is_test], eta_pre[is_test] + phys_pre_26)
    print(
        f"    PREGAME (n={int(is_test.sum()):5,}, lam={best_lam_pre:.0f}): Skill+Side={ll_pre_base:.5f} -> +PurePhysics={ll_pre_plus:.5f} "
        f"(Δ={ll_pre_plus-ll_pre_base:+.5f}) | w_pre={np.round(pregame_w, 3).tolist()}"
    )
    tf_oos_summary["pregame"] = {
        "n": int(is_test.sum()),
        "base_ll": round(ll_pre_base, 5),
        "plus_phys_ll": round(ll_pre_plus, 5),
        "delta_ll": round(ll_pre_plus - ll_pre_base, 5),
    }

    # Print learned universal 5v5 physical law weights (at 15m vs 35m!)
    print("\n  LEARNED UNIVERSAL 5v5 PHYSICAL LAW WEIGHTS (Zero Champion IDs!):")
    print(f"    {'Mechanism':22s} | {'w(15m)':>8s} | {'w(25m)':>8s} | {'w(35m)':>8s} | {'Δ(35-15)':>9s}")
    for j, nm in enumerate(TF5V5_FEATURE_NAMES):
        w15 = float(tf_w0[j])
        w25 = float(tf_w0[j] + 0.5 * tf_w1[j])
        w35 = float(tf_w0[j] + tf_w1[j])
        if max(abs(w15), abs(w25), abs(w35)) >= 0.010:
            print(f"    {nm:22s} | {w15:+8.3f} | {w25:+8.3f} | {w35:+8.3f} | {w35-w15:+9.3f}")

    # 20-Fold Zero-Shot Leave-Champions-Out proof on 5v5 scaling (~9 unseen champs/fold -> ~10k clean train games!)
    lco_s25 = np.full(N, np.nan, dtype=np.float64)
    lco_s34 = np.full(N, np.nan, dtype=np.float64)
    for fk in range(20):
        has_fk = np.any(champ_folds_20[ib] == fk, axis=1) | np.any(champ_folds_20[ir] == fk, axis=1)
        tr_fk = is_train & (~has_fk)
        te_fk = is_test & has_fk
        if tr_fk.sum() < 3000 or te_fk.sum() < 100:
            continue
        Xf, yf, of, swf = _build_joint(tr_fk)
        wf = _fit_joint_w(Xf / scale_2d[None, :], yf, of, swf, best_lams[0], best_lams[1])
        s25_f = X_tf25[te_fk] @ (0.5 * wf[:D] + 0.5 * wf[D:])
        s34_f = X_tf35[te_fk] @ wf[D:]
        idx_te = np.flatnonzero(te_fk)
        u25 = np.isnan(lco_s25[idx_te])
        lco_s25[idx_te[u25]] = s25_f[u25]
        lco_s34[idx_te[u25]] = s34_f[u25]

    m25_lco = is_test & (~np.isnan(eta25)) & (~np.isnan(lco_s25))
    m34_lco = is_test & (~np.isnan(eta34)) & (~np.isnan(lco_s34))
    ll25_lco_b, ll25_lco_p = logloss(y_win[m25_lco], eta25[m25_lco]), logloss(y_win[m25_lco], eta25[m25_lco] + lco_s25[m25_lco])
    ll34_lco_b, ll34_lco_p = logloss(y_win[m34_lco], eta34[m34_lco]), logloss(y_win[m34_lco], eta34[m34_lco] + lco_s34[m34_lco])
    print("\n  ZERO-SHOT 20-FOLD LEAVE-CHAMPIONS-OUT 5v5 PROOF (Drafts with UNSEEN champions!):")
    print(f"    25m LCO (n={int(m25_lco.sum()):5,}): base={ll25_lco_b:.5f} -> +ZeroShotPhys={ll25_lco_p:.5f} (Δ={ll25_lco_p-ll25_lco_b:+.5f})")
    print(f"    34m LCO (n={int(m34_lco.sum()):5,}): base={ll34_lco_b:.5f} -> +ZeroShotPhys={ll34_lco_p:.5f} (Δ={ll34_lco_p-ll34_lco_b:+.5f})")

    # Compute per-feature Signal-to-Noise & Contamination Diagnostics (OOS mN, OOS/Train retention, VIF, Champion Purity)
    w25_f = tf_w0 + 0.5 * tf_w1
    w35_f = tf_w0 + tf_w1
    X25_tr = X_tf25[is_train]
    sd25 = np.maximum(X25_tr.std(axis=0), 1e-6)
    Z25 = (X25_tr - X25_tr.mean(axis=0)) / sd25
    vifs = np.diag(np.linalg.pinv(np.corrcoef(Z25.T) + 1e-6 * np.eye(D)))
    m25_tr = is_train & (~np.isnan(eta25))
    m25_te = is_test & (~np.isnan(eta25))
    m34_te = is_test & (~np.isnan(eta34))
    z25_all = np.nan_to_num(eta25) + X_tf25 @ w25_f
    z34_all = np.nan_to_num(eta34) + X_tf35 @ w35_f
    ll25_te_f = logloss(y_win[m25_te], z25_all[m25_te])
    ll34_te_f = logloss(y_win[m34_te], z34_all[m34_te])

    p0_25 = 1.0 / (1.0 + np.exp(-np.clip(np.nan_to_num(eta25), -35.0, 35.0)))
    v25_any = ~np.isnan(eta25)
    ch_n = np.zeros(len(eng.champions), dtype=np.float64)
    ch_res = np.zeros(len(eng.champions), dtype=np.float64)
    ch_f = np.zeros((len(eng.champions), D), dtype=np.float64)
    for i_g in np.flatnonzero(v25_any):
        r0 = float(y_win[i_g] - p0_25[i_g])
        xi = X_tf25[i_g]
        for sl in range(5):
            cb, cr = int(ib[i_g, sl]), int(ir[i_g, sl])
            ch_n[cb] += 1.0; ch_res[cb] += r0; ch_f[cb] += xi
            ch_n[cr] += 1.0; ch_res[cr] -= r0; ch_f[cr] -= xi
    ch_v = ch_n >= 150
    ch_mr = ch_res[ch_v] / ch_n[ch_v]
    ch_mf = ch_f[ch_v] / ch_n[ch_v, None]

    feature_snr: list[dict[str, Any]] = []
    for j, nm in enumerate(TF5V5_FEATURE_NAMES):
        eff_sd = float(w25_f[j] * sd25[j])
        h25 = (logloss(y_win[m25_te], z25_all[m25_te] - X_tf25[m25_te, j] * w25_f[j]) - ll25_te_f) * 1000.0
        h34 = (logloss(y_win[m34_te], z34_all[m34_te] - X_tf35[m34_te, j] * w35_f[j]) - ll34_te_f) * 1000.0
        if abs(eff_sd) < 1e-4 and abs(h25) < 1e-4 and abs(h34) < 1e-4:
            continue
        r_tr = y_win[m25_tr] - 1.0 / (1.0 + np.exp(-np.clip(z25_all[m25_tr] - X_tf25[m25_tr, j] * w25_f[j], -35.0, 35.0)))
        r_te = y_win[m25_te] - 1.0 / (1.0 + np.exp(-np.clip(z25_all[m25_te] - X_tf25[m25_te, j] * w25_f[j], -35.0, 35.0)))
        x_tr = X_tf25[m25_tr, j] / sd25[j]
        x_te = X_tf25[m25_te, j] / sd25[j]
        s_tr = float(np.dot(x_tr, r_tr) / max(float(np.dot(x_tr, x_tr)), 1e-6))
        s_te = float(np.dot(x_te, r_te) / max(float(np.dot(x_te, x_te)), 1e-6))
        rat = (s_te / s_tr) if abs(s_tr) > 1e-4 else 0.0
        sgn_w = float(np.sign(w25_f[j]) if abs(w25_f[j]) > 1e-6 else np.sign(w35_f[j]))
        fj = ch_mf[:, j]
        hi = np.abs(fj) >= np.percentile(np.abs(fj), 75)
        agree = float(np.mean(np.sign(fj[hi] * sgn_w) == np.sign(ch_mr[hi])) * 100.0) if (abs(sgn_w) > 0 and hi.any()) else 0.0
        feature_snr.append({
            "feature": nm,
            "w25_sd": round(eff_sd, 3),
            "oos25_mn": round(h25, 3),
            "oos34_mn": round(h34, 3),
            "oos_train_ratio": round(rat, 2),
            "champ_agree_pct": round(agree, 1),
            "vif": round(float(vifs[j]), 1),
        })
    feature_snr.sort(key=lambda r: -(r["oos25_mn"] + r["oos34_mn"]))

    # Save compact universal physical weights JSON (ZERO champion IDs!)
    out_payload = {
        "version": 2,
        "zero_champion_id_params": True,
        "train_window": "2024-04-01 -> 2025-12-31 (strictly skill-deconfounded OOF)",
        "holdout_window": "2026-01-01 -> 2026-11-28",
        "lane_feature_names": {r: list(LANE_COMMON_FEATURES + LANE_EXTRA_FEATURES[r]) for r in ROLE_ORDER},
        "lane_w": {r: np.round(lane_w[r], 4).tolist() for r in ROLE_ORDER},
        "team_gd_feature_names": list(TEAM_GD_FEATURE_NAMES),
        "team_gd_w": {str(m): np.round(team_gd_w[m], 5).tolist() for m in (10, 15, 20, 25)},
        "tf_feature_names": list(TF5V5_FEATURE_NAMES),
        "tf_w0": np.round(tf_w0, 5).tolist(),
        "tf_w1": np.round(tf_w1, 5).tolist(),
        "pregame_w": np.round(pregame_w, 5).tolist(),
        "beta_gold": {str(k): v for k, v in beta_gold.items()},
        "meta": {
            "lane_2026_oos": lane_summary,
            "team_gd_2026_oos": tgd_summary,
            "tf_2026_oos": tf_oos_summary,
            "lco_25m_delta_ll": round(ll25_lco_p - ll25_lco_b, 5),
            "lco_34m_delta_ll": round(ll34_lco_p - ll34_lco_b, 5),
            "feature_snr": feature_snr,
        },
    }
    OUT_WEIGHTS.write_text(json.dumps(out_payload, indent=2), encoding="utf-8")
    print(f"\nSaved universal physics weights -> {OUT_WEIGHTS} ({OUT_WEIGHTS.stat().st_size/1024:.1f} KB) in {time.perf_counter()-t0:.1f}s")


if __name__ == "__main__":
    main()
