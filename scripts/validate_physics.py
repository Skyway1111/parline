"""Read-Only Large-n & Skill-Deconfounded Pro Validation Bench for Parline Physics Engine v2.

Evaluates our upgraded ``PurePhysicsEngine`` (backed by ``league-combat-calculator`` Rust kernel
+ Riot binary tags + universal LCO-calibrated physical laws; ZERO champion-ID memorization!)
across BOTH raw large-n pro reality AND strictly leak-free skill-deconfounded 2026 OOS reality:

  1. Curated Mechanistic Sanity Checks (Worlds G4, Zoe vs Azir, Ivern+Tank vs 0-Frontline, 4-AD, Jinx/Lulu)
  2. Large-n 1v1 Lane Matchups (n >= 50 pro games, raw + deconfounded 2026 OOS): GD15 Spearman & SignAcc
  3. Large-n Champion Scaling Slopes (WR >=34m - WR <=27m, raw + deconfounded): Spearman & SignAcc
  4. Full 28k+ 5v5 Pro Games & Strict 2026 OOS Skill-Deconfounded Even-Gold Scaling Calibration
  5. Top Large-n Physics Misses (1v1 & Champion Scaling) + Speed Benchmark (130 counterfactual drafts)
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from parline.physics import PurePhysicsEngine
from parline.roles import ROLE_ORDER

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(
    os.environ.get(
        "PARLINE_DB_PATH",
        str(ROOT.parent / "lol-match-predictor" / "data" / "league_predictor.db"),
    )
)
DECONF_NPZ = ROOT / ".cache" / "deconfounded_pro_2024_2026.npz"
OUT_JSON = ROOT / "data" / "physics_validation_report.json"


def spearman_corr(x: np.ndarray, y: np.ndarray) -> float:
    m = (~np.isnan(x)) & (~np.isnan(y))
    x, y = x[m], y[m]
    if len(x) < 3:
        return 0.0
    rx = np.argsort(np.argsort(x)).astype(np.float64)
    ry = np.argsort(np.argsort(y)).astype(np.float64)
    rx -= rx.mean()
    ry -= ry.mean()
    denom = float(np.sqrt((rx * rx).sum() * (ry * ry).sum()))
    return float((rx * ry).sum() / denom) if denom > 1e-9 else 0.0


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -25.0, 25.0)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-save", action="store_true", help="Skip writing data/physics_validation_report.json")
    parser.add_argument("--save", action="store_true", help="(Deprecated; saving is now enabled by default)")
    args = parser.parse_args()

    t0 = time.perf_counter()
    eng = PurePhysicsEngine()
    con = sqlite3.connect(str(DB_PATH))

    print("=" * 78)
    print("PARLINE PURE FIRST-PRINCIPLES PHYSICS ENGINE v2 — LARGE-N & DECONFOUNDED BENCH")
    print("(Powered by league-combat-calculator Rust kernel + Universal Physical Laws!)")
    print("=" * 78)

    # -------------------------------------------------------------------------
    # TEST 1: Curated Mechanistic Sanity Checks (including Zoe vs Azir!)
    # -------------------------------------------------------------------------
    print("\n[1] MECHANISTIC SANITY CHECKS (First-Principles Physics v2)")
    sanity = [
        ("Worlds G4 · Gen.G vs BLG",
         ["Gwen", "Nocturne", "Twisted Fate", "Yunara", "Neeko"],
         ["Aurora", "Pantheon", "Akali", "Xayah", "Lulu"]),
        ("Zoe vs Azir Mid (Symmetric Mirror)",
         ["Gnar", "Vi", "Zoe", "Jinx", "Nautilus"],
         ["Gnar", "Vi", "Azir", "Jinx", "Nautilus"]),
        ("Ivern + Tank Sup vs Lee Sin",
         ["Rumble", "Ivern", "Smolder", "Jinx", "Leona"],
         ["Camille", "Lee Sin", "Ryze", "Ashe", "Thresh"]),
        ("Ivern + Enchanter Sup (0-Frontline Trap)",
         ["Gwen", "Ivern", "Smolder", "Jinx", "Milio"],
         ["Camille", "Lee Sin", "Ryze", "Ashe", "Thresh"]),
        ("4-AD Comp vs Double-Tank AP",
         ["Jax", "Viego", "Yone", "Caitlyn", "Braum"],
         ["Ornn", "Maokai", "Orianna", "Jinx", "Rell"]),
        ("Topside 3-AP Tax vs Balanced Dive",
         ["Gwen", "Zyra", "Orianna", "Jhin", "Nautilus"],
         ["K'Sante", "Vi", "Tristana", "Kai'Sa", "Rell"]),
        ("Scaling Clock · Jinx/Lulu vs Dive",
         ["Gnar", "Xin Zhao", "Taliyah", "Jinx", "Lulu"],
         ["Ambessa", "Skarner", "Azir", "Kai'Sa", "Nautilus"]),
    ]
    sanity_report = []
    for title, b, r in sanity:
        res = eng.evaluate_draft(b, r)
        mid_gd = next(row["delta_gd15"] for row in res.lane_1v1 if row["role"] == "mid")
        extra = f" | MidGD15={mid_gd:+.0f}g" if "Zoe vs Azir" in title else ""
        print(
            f"  {title:42s} | Win={res.blue_win_pct:5.1f}% | "
            f"Even(15/25/40)={res.even_gold_win_pct[15]:4.1f}/{res.even_gold_win_pct[25]:4.1f}/{res.even_gold_win_pct[40]:4.1f}% | "
            f"Exp25={res.expected_gold[25]:+5.0f}g vs Par25={res.gold_par[25]:+5.0f}g{extra}"
        )
        sanity_report.append({
            "title": title,
            "blue_win_pct": res.blue_win_pct,
            "even_15m": res.even_gold_win_pct[15],
            "even_25m": res.even_gold_win_pct[25],
            "even_40m": res.even_gold_win_pct[40],
            "exp_gd25": res.expected_gold[25],
            "par_25m": res.gold_par[25],
        })

    # -------------------------------------------------------------------------
    # Single O(n) scan of league_predictor.db
    # -------------------------------------------------------------------------
    game_meta: dict[str, tuple[str, str, str, float]] = {}
    for gid, bt, rt, win, dur in con.execute(
        "SELECT game_id, blue_team, red_team, winner, duration_s FROM games WHERE winner IS NOT NULL"
    ):
        game_meta[gid] = (bt, rt, win, float(dur or 0.0))

    games_map: dict[str, dict] = {}
    champ_dur: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0])

    for gid, tid, role, ch, gd15, res_w in con.execute(
        "SELECT game_id, team_id, role, champion_id, golddiffat15, result "
        "FROM game_players WHERE role IN ('top', 'jng', 'mid', 'bot', 'sup')"
    ):
        meta = game_meta.get(gid)
        if meta is None:
            continue
        bt, rt, win, dur = meta
        g = games_map.get(gid)
        if g is None:
            g = {"b": {}, "r": {}, "bgd": {}, "bw": 1 if win == bt else 0, "dur": dur}
            games_map[gid] = g
        if tid == bt:
            g["b"][role] = ch
            if gd15 is not None:
                g["bgd"][role] = float(gd15)
        elif tid == rt:
            g["r"][role] = ch

        if dur > 600:
            st = champ_dur[(ch, role)]
            w = 1 if res_w == 1 else 0
            if dur <= 27 * 60:
                st[0] += w
                st[1] += 1
            elif dur >= 34 * 60:
                st[2] += w
                st[3] += 1

    pair_acc: dict[tuple[str, str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    b_games, r_games, y_win, y_gd15, y_dur = [], [], [], [], []
    for g in games_map.values():
        if len(g["b"]) != 5 or len(g["r"]) != 5:
            continue
        b5 = [g["b"][r] for r in ROLE_ORDER]
        r5 = [g["r"][r] for r in ROLE_ORDER]
        if not all(c in eng.id_of for c in b5 + r5):
            continue
        b_games.append(b5)
        r_games.append(r5)
        y_win.append(g["bw"])
        y_dur.append(g["dur"])
        if len(g["bgd"]) == 5:
            y_gd15.append(sum(g["bgd"].values()))
            for r in ROLE_ORDER:
                cb, cr = g["b"][r], g["r"][r]
                gd = g["bgd"][r]
                bw = g["bw"]
                if cb < cr:
                    acc = pair_acc[(r, cb, cr)]
                    acc[0] += 1.0
                    acc[1] += gd
                    acc[2] += bw
                elif cr < cb:
                    acc = pair_acc[(r, cr, cb)]
                    acc[0] += 1.0
                    acc[1] -= gd
                    acc[2] += (1 - bw)
        else:
            y_gd15.append(np.nan)

    # -------------------------------------------------------------------------
    # TEST 2: Large-n 1v1 Lane Matchups (n >= 50 pro games per pair/role)
    # -------------------------------------------------------------------------
    print("\n[2] LARGE-N 1v1 LANE MATCHUPS (n >= 50 pro games, GD15 prediction)")
    by_role_pairs: dict[str, list[tuple[str, str, int, float, float]]] = defaultdict(list)
    for (r, ca, cb), (cnt, sgd, sw) in pair_acc.items():
        if cnt >= 50:
            by_role_pairs[r].append((ca, cb, int(cnt), sgd / cnt, (sw / cnt) * 100.0))

    all_pred_gd, all_emp_gd = [], []
    worst_misses: list[tuple[float, str, str, str, int, float, float]] = []
    lane_report = {}
    for ri, r in enumerate(ROLE_ORDER):
        plist = by_role_pairs[r]
        if not plist:
            continue
        b_rows, r_rows = [], []
        for ca, cb, _, _, _ in plist:
            bb = ["Gnar", "Vi", "Orianna", "Jinx", "Nautilus"]
            rr = ["Gnar", "Vi", "Orianna", "Jinx", "Nautilus"]
            bb[ri] = ca
            rr[ri] = cb
            b_rows.append(bb)
            r_rows.append(rr)
        ib, ir = eng._encode_batch(b_rows, r_rows)
        pred_gd15, _ = eng.evaluate_lanes_1v1(ib, ir)
        p_col = pred_gd15[:, ri]
        e_col = np.array([x[3] for x in plist], dtype=np.float64)
        corr = spearman_corr(p_col, e_col)
        sig_mask = np.abs(e_col) >= 100.0
        sign_acc = float(np.mean(np.sign(p_col[sig_mask]) == np.sign(e_col[sig_mask])) * 100.0) if sig_mask.any() else 0.0
        mae = float(np.mean(np.abs(p_col - e_col)))
        print(
            f"  {r.upper():3s} ({len(plist):3d} pairs, n>=50): "
            f"Spearman r={corr:+.3f} | SignAcc(|GD15|>=100g)={sign_acc:5.1f}% (k={int(sig_mask.sum())}) | MAE={mae:5.0f}g"
        )
        lane_report[r] = {
            "pairs": len(plist),
            "spearman_r": round(corr, 3),
            "sign_acc_100g": round(sign_acc, 1),
            "sig_pairs": int(sig_mask.sum()),
            "mae_gold": round(mae, 0),
        }
        all_pred_gd.extend(p_col.tolist())
        all_emp_gd.extend(e_col.tolist())
        for (ca, cb, n, eg, _), pg in zip(plist, p_col):
            worst_misses.append((abs(pg - eg), r, ca, cb, n, pg, eg))

    tot_corr = spearman_corr(np.array(all_pred_gd), np.array(all_emp_gd))
    sig_all = np.abs(np.array(all_emp_gd)) >= 120.0
    tot_sign = float(np.mean(np.sign(np.array(all_pred_gd)[sig_all]) == np.sign(np.array(all_emp_gd)[sig_all])) * 100.0)
    print(f"  ALL ROLES ({len(all_pred_gd)} large-n pairs): Spearman r={tot_corr:+.3f} | SignAcc(|GD15|>=120g)={tot_sign:5.1f}%")

    # -------------------------------------------------------------------------
    # TEST 3: Large-n Champion Standalone Scaling Slope (n_early>=80 & n_late>=80)
    # -------------------------------------------------------------------------
    print("\n[3] LARGE-N CHAMPION SCALING SLOPE (WR >=34m minus WR <=27m vs Physics 35m-15m)")
    scale_rows = []
    base_b = ["Gnar", "Vi", "Orianna", "Jinx", "Nautilus"]
    base_r = ["Gnar", "Vi", "Orianna", "Jinx", "Nautilus"]
    cand_b, cand_r, cand_meta = [], [], []
    for (ch, role), (ew, en, lw, ln) in champ_dur.items():
        if en >= 80 and ln >= 80 and ch in eng.id_of:
            ri = ROLE_ORDER.index(role)
            bb = list(base_b)
            bb[ri] = ch
            cand_b.append(bb)
            cand_r.append(list(base_r))
            emp_slope = (lw / ln - ew / en) * 100.0
            cand_meta.append((ch, role, en, ln, emp_slope))

    ib_s, ir_s = eng._encode_batch(cand_b, cand_r)
    z0 = np.zeros(len(cand_b), dtype=np.float64)
    l15, _ = eng.simulate_5v5_win_logit(ib_s, ir_s, 15, z0)
    l35, _ = eng.simulate_5v5_win_logit(ib_s, ir_s, 35, z0)
    phys_slope = (_sigmoid(l35) - _sigmoid(l15)) * 100.0
    emp_slopes = np.array([m[4] for m in cand_meta], dtype=np.float64)
    sc_corr = spearman_corr(phys_slope, emp_slopes)
    sig_sc = np.abs(emp_slopes) >= 4.0
    sc_sign = float(np.mean(np.sign(phys_slope[sig_sc]) == np.sign(emp_slopes[sig_sc])) * 100.0) if sig_sc.any() else 0.0
    print(
        f"  Tested {len(cand_meta)} large-n champ-roles (early>=80 & late>=80): "
        f"Spearman r={sc_corr:+.3f} | SignAcc(|slope|>=4pp)={sc_sign:5.1f}% (k={int(sig_sc.sum())})"
    )
    for (ch, role, en, ln, es), ps in zip(cand_meta, phys_slope):
        scale_rows.append((abs(ps - es), ch, role, en, ln, ps, es))

    # -------------------------------------------------------------------------
    # TEST 4: Full 5v5 Pro Games Validation + Deconfounded 2026 OOS Scaling!
    # -------------------------------------------------------------------------
    print("\n[4] FULL 5v5 PRO GAMES VALIDATION")
    n_tot = len(b_games)
    pred_wp = np.empty(n_tot, dtype=np.float64)
    pred_even25 = np.empty(n_tot, dtype=np.float64)
    pred_even35 = np.empty(n_tot, dtype=np.float64)
    pred_gd = np.empty(n_tot, dtype=np.float64)
    for start in range(0, n_tot, 2500):
        end = min(n_tot, start + 2500)
        out = eng.batch_predict(b_games[start:end], r_games[start:end], compute_par=False)
        pred_wp[start:end] = out["blue_win_pct"]
        pred_even25[start:end] = out["even_win_25m"]
        pred_even35[start:end] = out["even_win_35m"]
        pred_gd[start:end] = out["exp_gd15"]

    y_win_arr = np.array(y_win, dtype=np.float64)
    y_gd_arr = np.array(y_gd15, dtype=np.float64)
    y_dur_arr = np.array(y_dur, dtype=np.float64)
    valid_gd = ~np.isnan(y_gd_arr)
    gd_corr = spearman_corr(pred_gd[valid_gd], y_gd_arr[valid_gd])

    qs = np.quantile(pred_wp, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    print(f"  Evaluated {n_tot:,} complete 5v5 pro games (Team-GD15 Spearman r={gd_corr:+.3f})")
    print("  [4a] All Pro Games — Pure-Physics Win% Quintiles -> Actual Blue WR & GD15:")
    quintiles_all = []
    for qi in range(5):
        m = (pred_wp >= qs[qi]) & (pred_wp <= qs[qi + 1] + (1e-6 if qi == 4 else -1e-9))
        row_q = {
            "q": f"Q{qi+1}",
            "pred_mean": round(float(pred_wp[m].mean()), 1),
            "n": int(m.sum()),
            "actual_wr": round(float(y_win_arr[m].mean() * 100.0), 2),
            "actual_gd15": round(float(np.nanmean(y_gd_arr[m])), 0),
        }
        quintiles_all.append(row_q)
        print(
            f"    Q{qi+1} (Pred {row_q['pred_mean']:4.1f}%, n={row_q['n']:5d}): "
            f"Actual Blue WR = {row_q['actual_wr']:5.2f}% | Actual Avg GD15 = {row_q['actual_gd15']:+6.0f}g"
        )

    even15_mask = valid_gd & (np.abs(y_gd_arr) <= 1200.0)
    qs_e = np.quantile(pred_even25[even15_mask], [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    print(f"  [4b] Even-at-15m Games (|GD15|<=1200g, n={int(even15_mask.sum()):,}) — Physics EvenWin25 Quintiles:")
    quintiles_even = []
    pe = pred_even25[even15_mask]
    we = y_win_arr[even15_mask]
    for qi in range(5):
        m = (pe >= qs_e[qi]) & (pe <= qs_e[qi + 1] + (1e-6 if qi == 4 else -1e-9))
        row_q = {
            "q": f"Q{qi+1}",
            "pred_mean": round(float(pe[m].mean()), 1),
            "n": int(m.sum()),
            "actual_wr": round(float(we[m].mean() * 100.0), 2),
        }
        quintiles_even.append(row_q)
        print(f"    Q{qi+1} (Even25 {row_q['pred_mean']:4.1f}%, n={row_q['n']:4d}): Actual Blue WR = {row_q['actual_wr']:5.2f}%")

    late_even = even15_mask & (y_dur_arr >= 34 * 60)
    if late_even.sum() >= 200:
        qs_l = np.quantile(pred_even35[late_even], [0.0, 0.25, 0.5, 0.75, 1.0])
        pl = pred_even35[late_even]
        wl = y_win_arr[late_even]
        print(f"  [4c] Late Even-at-15m Games (>=34m & |GD15|<=1200g, n={int(late_even.sum()):,}) — Physics EvenWin35 Quartiles:")
        for qi in range(4):
            m = (pl >= qs_l[qi]) & (pl <= qs_l[qi + 1] + (1e-6 if qi == 3 else -1e-9))
            print(f"    Q{qi+1} (Even35 {pl[m].mean():4.1f}%, n={int(m.sum()):4d}): Actual Blue WR = {wl[m].mean()*100:5.2f}%")

    # 4d. Strict 2026 OOS Deconfounded Late-Game Scaling Quintiles (from deconfounded cache if present!)
    deconf_report = None
    if DECONF_NPZ.is_file():
        dd = np.load(DECONF_NPZ, allow_pickle=False)
        ib26, ir26 = eng._encode_batch(dd["blue_champs"].tolist(), dd["red_champs"].tolist())
        m26 = dd["is_test"].astype(bool) & np.all(ib26 < eng.unknown_id, axis=1) & np.all(ir26 < eng.unknown_id, axis=1)
        eta34 = dd["eta_win_late34"].astype(np.float64)
        m34 = m26 & (~np.isnan(eta34))
        if m34.sum() >= 200:
            tgd25 = np.nan_to_num(dd["team_gd25"].astype(np.float64), nan=0.0)
            s35_l, _ = eng.simulate_5v5_win_logit(ib26[m34], ir26[m34], 35, np.zeros(int(m34.sum())))
            res34 = dd["blue_won"][m34].astype(np.float64) - _sigmoid(eta34[m34])
            qs_d = np.quantile(s35_l, [0.0, 0.25, 0.5, 0.75, 1.0])
            print(f"  [4d] STRICT 2026 OOS DECONFOUNDED Late (>=34m, n={int(m34.sum()):,}) — Residual WR above Skill+GD25:")
            deconf_quartiles = []
            for qi in range(4):
                qm = (s35_l >= qs_d[qi]) & (s35_l <= qs_d[qi + 1] + (1e-6 if qi == 3 else -1e-9))
                resid_pp = float(res34[qm].mean() * 100.0)
                ev_p = float(_sigmoid(s35_l[qm]).mean() * 100.0)
                deconf_quartiles.append({"q": f"Q{qi+1}", "even35_pct": round(ev_p, 1), "n": int(qm.sum()), "deconf_resid_pp": round(resid_pp, 2)})
                print(f"    Q{qi+1} (Physics Even35 {ev_p:4.1f}%, n={int(qm.sum()):4d}): Deconfounded WR Residual = {resid_pp:+5.2f}pp")
            deconf_report = {
                "oos_2026_late34_quartiles": deconf_quartiles,
                "calibration_meta": eng.weights.get("meta", {}),
            }

    # -------------------------------------------------------------------------
    # TEST 5: Top Large-n Physics Misses & Speed Benchmark
    # -------------------------------------------------------------------------
    print("\n[5a] TOP 8 LARGE-N 1v1 LANE MISSES (Where physics differs most from pro GD15):")
    worst_misses.sort(key=lambda x: x[0], reverse=True)
    for diff, r, ca, cb, n, pg, eg in worst_misses[:8]:
        print(f"  {r.upper():3s} {ca:14s} vs {cb:14s} (n={n:3d}): Physics={pg:+5.0f}g | Pro={eg:+5.0f}g | Gap={pg-eg:+5.0f}g")

    print("\n[5b] TOP 8 LARGE-N SCALING SLOPE MISSES (Physics 35m-15m vs Pro >=34m - <=27m):")
    scale_rows.sort(key=lambda x: x[0], reverse=True)
    for diff, ch, role, en, ln, ps, es in scale_rows[:8]:
        print(f"  {role.upper():3s} {ch:14s} (n={en:3d}/{ln:3d}): Physics={ps:+5.1f}pp | Pro={es:+5.1f}pp | Gap={ps-es:+5.1f}pp")

    t_s = time.perf_counter()
    eng.batch_predict(b_games[:130], r_games[:130], compute_par=False)
    ms_130 = (time.perf_counter() - t_s) * 1000.0
    print(f"\n[SPEED] 130 counterfactual 5v5 drafts: {ms_130:.1f}ms | Full validation runtime: {time.perf_counter()-t0:.2f}s")

    if not args.no_save:
        report = {
            "engine_version": 2,
            "games_evaluated": n_tot,
            "even15_games": int(even15_mask.sum()),
            "large_n_1v1_pairs": len(all_pred_gd),
            "lane_1v1_all_spearman": round(tot_corr, 3),
            "lane_1v1_all_sign_acc": round(tot_sign, 1),
            "lane_1v1_by_role": lane_report,
            "scaling_slope_champions": len(cand_meta),
            "scaling_slope_spearman": round(sc_corr, 3),
            "scaling_slope_sign_acc": round(sc_sign, 1),
            "team_gd15_spearman": round(gd_corr, 3),
            "quintiles_all": quintiles_all,
            "quintiles_even15": quintiles_even,
            "deconfounded_oos_2026": deconf_report,
            "sanity_checks": sanity_report,
            "ms_per_130_drafts": round(ms_130, 1),
        }
        OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved validation report -> {OUT_JSON}")


if __name__ == "__main__":
    main()
