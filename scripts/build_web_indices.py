"""Build compact pre-scored 2026 Tier-1 pro game index & v2 champion pro-reality index for Parline web."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from parline.physics import PurePhysicsEngine
from parline.roles import ROLE_ORDER

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
NPZ_PATH = ROOT / ".cache" / "deconfounded_pro_2024_2026.npz"
DB_PATH = Path(
    os.environ.get(
        "PARLINE_DB_PATH",
        str(ROOT.parent / "lol-match-predictor" / "data" / "league_predictor.db"),
    )
)

TIER1_LEAGUES = {"LCK", "LPL", "LEC", "LCS", "LCP", "CBLOL", "EWC", "WLDs", "MSI", "FST"}
ROLE_IDX = {r: i for i, r in enumerate(ROLE_ORDER)}


def _sigmoid(x: float | np.ndarray) -> Any:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def _safe_float(v: Any, default: float = 0.0) -> float:
    if v is None:
        return default
    try:
        f = float(v)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return default


def _safe_int(v: Any, default: int = 0) -> int:
    return int(round(_safe_float(v, float(default))))


def build_indices() -> None:
    t0 = time.perf_counter()
    eng = PurePhysicsEngine(DATA_DIR)
    print(f"Loaded PurePhysicsEngine v2 ({len(eng.champions)} champs) in {time.perf_counter() - t0:.2f}s")

    # 1. Load NPZ arrays into RAM once
    raw = np.load(NPZ_PATH, allow_pickle=True)
    npz_gid = raw["game_id"].tolist()
    npz_idx = {str(g): i for i, g in enumerate(npz_gid)}
    npz_date = raw["date_iso"].tolist()
    npz_league = raw["league"].tolist()
    npz_dur = raw["duration_s"]
    npz_bwon = raw["blue_won"]
    npz_bchamps = raw["blue_champs"]
    npz_rchamps = raw["red_champs"]
    npz_gd15 = raw["gd15"]
    npz_deconf_gd15 = raw["deconf_gd15"]
    npz_team_gd10 = raw["team_gd10"]
    npz_team_gd15 = raw["team_gd15"]
    npz_team_gd20 = raw["team_gd20"]
    npz_team_gd25 = raw["team_gd25"]
    npz_deconf_tgd15 = raw["deconf_team_gd15"]
    npz_deconf_tgd25 = raw["deconf_team_gd25"]
    npz_eta_pre = raw["eta_pregame"]
    npz_sf_logit = raw["sf_logit"]

    # 2. Vectorized physics prediction for ALL 28,431 NPZ games (for accurate 2024-2026 & 2026 champion stats!)
    t1 = time.perf_counter()
    n_all = len(npz_gid)
    blue_all = [[str(npz_bchamps[i, r]) for r in range(5)] for i in range(n_all)]
    red_all = [[str(npz_rchamps[i, r]) for r in range(5)] for i in range(n_all)]
    ib_all, ir_all = eng._encode_batch(blue_all, red_all)
    phys_all = eng.batch_predict(blue_all, red_all, compute_par=True)
    gd_lane_all, _ = eng.evaluate_lanes_1v1(ib_all, ir_all)
    z0_all = np.zeros(n_all, dtype=np.float64)
    even15_all = _sigmoid(eng.simulate_5v5_win_logit(ib_all, ir_all, 15, z0_all)[0]) * 100.0
    even25_all = _sigmoid(eng.simulate_5v5_win_logit(ib_all, ir_all, 25, z0_all)[0]) * 100.0
    even35_all = _sigmoid(eng.simulate_5v5_win_logit(ib_all, ir_all, 35, z0_all)[0]) * 100.0
    even40_all = _sigmoid(eng.simulate_5v5_win_logit(ib_all, ir_all, 40, z0_all)[0]) * 100.0
    par15_all = eng.solve_gold_par(ib_all, ir_all, 15, n_iters=8)
    par25_all = phys_all["par25"]
    par35_all = eng.solve_gold_par(ib_all, ir_all, 35, n_iters=8)
    par40_all = eng.solve_gold_par(ib_all, ir_all, 40, n_iters=8)
    exp15_all = phys_all["exp_gd15"]
    exp25_all = phys_all["exp_gd25"]
    wp_all = phys_all["blue_win_pct"]
    print(f"Vectorized physics scored {n_all:,} games in {time.perf_counter() - t1:.2f}s")

    # 3. Connect to league_predictor.db for 2026 Tier-1 full game + draft_actions + player names
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # Team name map (oe_team_names + teams fallback)
    team_names: dict[str, str] = {}
    for tid, name in cur.execute("SELECT team_id, name FROM teams WHERE name IS NOT NULL"):
        team_names[str(tid)] = str(name)
    for tid, name in cur.execute("SELECT team_id, team_name FROM oe_team_names WHERE team_name IS NOT NULL"):
        team_names[str(tid)] = str(name)

    # Player display names (player_aliases + player_id_map + player_poe_latest.json)
    player_names: dict[str, str] = {}
    alias_to_canon: dict[str, str] = {}
    for aid, cid in cur.execute("SELECT alias_id, canonical_id FROM player_id_map"):
        alias_to_canon[str(aid)] = str(cid)
    for pid, src_name in cur.execute("SELECT player_id, source_name FROM player_aliases WHERE source_name IS NOT NULL"):
        p = str(pid)
        player_names.setdefault(p, str(src_name))
        if p in alias_to_canon:
            player_names.setdefault(alias_to_canon[p], str(src_name))
    poe_path = DATA_DIR / "player_poe_latest.json"
    if poe_path.exists():
        poe_raw = json.loads(poe_path.read_text(encoding="utf-8"))
        for k, info in poe_raw.get("players", {}).items():
            pid = k.rsplit("|", 1)[0]
            if info.get("name"):
                player_names[pid] = str(info["name"])

    def _p_name(pid: str) -> str:
        c = alias_to_canon.get(pid, pid)
        return player_names.get(pid) or player_names.get(c) or pid[-8:]

    # Fetch all 2026 Tier-1 games
    t1_list = sorted(TIER1_LEAGUES)
    placeholders = ",".join("?" for _ in t1_list)
    cur.execute(
        f"""
        SELECT g.game_id, g.series_id, g.game_no, s.best_of, s.scheduled_ts,
               l.name, g.patch, g.duration_s, g.blue_team, g.red_team, g.winner
        FROM games g
        JOIN series s ON g.series_id = s.series_id
        JOIN leagues l ON s.league_id = l.league_id
        WHERE s.scheduled_ts >= '2026-01-01' AND l.name IN ({placeholders})
        ORDER BY s.scheduled_ts DESC, g.series_id, g.game_no
        """,
        t1_list,
    )
    game_rows = cur.fetchall()
    t1_gids = [str(r[0]) for r in game_rows]
    t1_gid_set = set(t1_gids)
    print(f"Fetched {len(game_rows)} Tier-1 2026 games from DB")

    # Fetch game_players for these games
    gp_by_game: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
    chunk = 500
    for start in range(0, len(t1_gids), chunk):
        sub = t1_gids[start : start + chunk]
        ph = ",".join("?" for _ in sub)
        for row in cur.execute(
            f"""
            SELECT game_id, team_id, role, champion_id, player_id,
                   kills, deaths, assists, golddiffat15, csdiffat15, xpdiffat15, dpm
            FROM game_players WHERE game_id IN ({ph})
            """,
            sub,
        ):
            gp_by_game[str(row[0])].append(row)

    # Fetch game_team_stats for these games
    gts_by_game: dict[str, dict[str, dict[str, int]]] = defaultdict(dict)
    for start in range(0, len(t1_gids), chunk):
        sub = t1_gids[start : start + chunk]
        ph = ",".join("?" for _ in sub)
        for row in cur.execute(
            f"""
            SELECT game_id, team_id, dragons, barons, towers, void_grubs, teamkills
            FROM game_team_stats WHERE game_id IN ({ph})
            """,
            sub,
        ):
            gts_by_game[str(row[0])][str(row[1])] = {
                "dragons": _safe_int(row[2]),
                "barons": _safe_int(row[3]),
                "towers": _safe_int(row[4]),
                "grubs": _safe_int(row[5]),
                "kills": _safe_int(row[6]),
            }

    # Fetch draft_actions for these games + count 2026 Tier-1 bans per champion
    da_by_game: dict[str, list[list[Any]]] = defaultdict(list)
    ban_counts_2026: dict[str, int] = defaultdict(int)
    for start in range(0, len(t1_gids), chunk):
        sub = t1_gids[start : start + chunk]
        ph = ",".join("?" for _ in sub)
        for row in cur.execute(
            f"""
            SELECT game_id, seq, side, kind, champion_id, role
            FROM draft_actions WHERE game_id IN ({ph})
            ORDER BY game_id, seq
            """,
            sub,
        ):
            gid = str(row[0])
            ch = str(row[4]) if row[4] else ""
            kind = str(row[3])
            role = str(row[5]) if row[5] else ""
            da_by_game[gid].append([int(row[1]), str(row[2]), kind, ch, role])
            if kind == "ban" and ch:
                ban_counts_2026[ch] += 1

    conn.close()

    # Track 2026 Tier-1 pilot stats & recent games per (champ, role)
    pilot_acc: dict[tuple[str, str, str, str], dict[str, float]] = defaultdict(
        lambda: {"n": 0.0, "wins": 0.0, "gd15": 0.0, "poe_gd15": 0.0}
    )
    recent_games_by_slot: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # Build Tier-1 2026 game list; score any game missing from NPZ via fallback batch
    games_out: list[dict[str, Any]] = []
    missing_blue: list[list[str]] = []
    missing_red: list[list[str]] = []
    missing_pos: list[int] = []

    for row in game_rows:
        gid, sid, gno, best_of, sched_ts, league, patch, dur_s, b_tid, r_tid, winner_tid = row
        gid = str(gid)
        b_tid = str(b_tid)
        r_tid = str(r_tid)
        rows_gp = gp_by_game.get(gid, [])
        if len(rows_gp) < 10:
            continue

        b_slots: dict[str, tuple[Any, ...]] = {}
        r_slots: dict[str, tuple[Any, ...]] = {}
        for pr in rows_gp:
            tid = str(pr[1])
            rl = str(pr[2]).lower()
            if rl not in ROLE_IDX:
                continue
            if tid == b_tid:
                b_slots[rl] = pr
            elif tid == r_tid:
                r_slots[rl] = pr
        if len(b_slots) != 5 or len(r_slots) != 5:
            continue

        b_champs = [str(b_slots[r][3]) for r in ROLE_ORDER]
        r_champs = [str(r_slots[r][3]) for r in ROLE_ORDER]
        if any(c not in eng.id_of for c in b_champs + r_champs):
            continue

        b_players = [_p_name(str(b_slots[r][4])) for r in ROLE_ORDER]
        r_players = [_p_name(str(r_slots[r][4])) for r in ROLE_ORDER]
        b_kda = [[_safe_int(b_slots[r][5]), _safe_int(b_slots[r][6]), _safe_int(b_slots[r][7])] for r in ROLE_ORDER]
        r_kda = [[_safe_int(r_slots[r][5]), _safe_int(r_slots[r][6]), _safe_int(r_slots[r][7])] for r in ROLE_ORDER]
        lane_gd15 = [round(_safe_float(b_slots[r][8]), 0) for r in ROLE_ORDER]
        lane_csd15 = [round(_safe_float(b_slots[r][9]), 0) for r in ROLE_ORDER]
        lane_xpd15 = [round(_safe_float(b_slots[r][10]), 0) for r in ROLE_ORDER]
        b_dpm = [round(_safe_float(b_slots[r][11]), 0) for r in ROLE_ORDER]
        r_dpm = [round(_safe_float(r_slots[r][11]), 0) for r in ROLE_ORDER]

        blue_team = team_names.get(b_tid, b_tid[-8:])
        red_team = team_names.get(r_tid, r_tid[-8:])
        blue_won = bool(str(winner_tid) == b_tid)
        date_str = str(sched_ts)[:10] if sched_ts else ""
        dur_int = _safe_int(dur_s)

        b_obj = gts_by_game.get(gid, {}).get(b_tid, {})
        r_obj = gts_by_game.get(gid, {}).get(r_tid, {})

        rec: dict[str, Any] = {
            "game_id": gid,
            "series_id": str(sid),
            "game_no": int(gno or 1),
            "best_of": int(best_of or 1),
            "date": date_str,
            "league": str(league),
            "patch": str(patch or ""),
            "duration_s": dur_int,
            "blue_team": blue_team,
            "red_team": red_team,
            "blue_won": blue_won,
            "blue_champs": b_champs,
            "red_champs": r_champs,
            "blue_players": b_players,
            "red_players": r_players,
            "blue_kda": b_kda,
            "red_kda": r_kda,
            "blue_dpm": b_dpm,
            "red_dpm": r_dpm,
            "lane_gd15": lane_gd15,
            "lane_csd15": lane_csd15,
            "lane_xpd15": lane_xpd15,
            "blue_obj": b_obj,
            "red_obj": r_obj,
            "draft_actions": da_by_game.get(gid, []),
        }

        ni = npz_idx.get(gid)
        if ni is not None:
            rec["team_gd10"] = round(_safe_float(npz_team_gd10[ni]), 0)
            rec["team_gd15"] = round(_safe_float(npz_team_gd15[ni]), 0)
            rec["team_gd20"] = round(_safe_float(npz_team_gd20[ni]), 0)
            rec["team_gd25"] = round(_safe_float(npz_team_gd25[ni]), 0)
            rec["deconf_team_gd15"] = round(_safe_float(npz_deconf_tgd15[ni]), 0)
            rec["deconf_team_gd25"] = round(_safe_float(npz_deconf_tgd25[ni]), 0)
            rec["deconf_lane_gd15"] = [round(_safe_float(npz_deconf_gd15[ni, ri]), 0) for ri in range(5)]
            rec["pregame_blue_wp"] = round(float(_sigmoid(float(npz_eta_pre[ni])) * 100.0), 1)
            rec["sf_blue_wp"] = round(float(_sigmoid(float(npz_sf_logit[ni])) * 100.0), 1)

            rec["phys_blue_wp"] = round(float(wp_all[ni]), 1)
            rec["even15"] = round(float(even15_all[ni]), 1)
            rec["even25"] = round(float(even25_all[ni]), 1)
            rec["even35"] = round(float(even35_all[ni]), 1)
            rec["even40"] = round(float(even40_all[ni]), 1)
            rec["par15"] = round(float(par15_all[ni]), 0)
            rec["par25"] = round(float(par25_all[ni]), 0)
            rec["par35"] = round(float(par35_all[ni]), 0)
            rec["par40"] = round(float(par40_all[ni]), 0)
            rec["exp_gd15"] = round(float(exp15_all[ni]), 0)
            rec["exp_gd25"] = round(float(exp25_all[ni]), 0)
            rec["lane_phys_gd15"] = [round(float(gd_lane_all[ni, ri]), 0) for ri in range(5)]
        else:
            rec["team_gd10"] = 0.0
            rec["team_gd15"] = round(sum(lane_gd15), 0)
            rec["team_gd20"] = 0.0
            rec["team_gd25"] = 0.0
            rec["deconf_team_gd15"] = rec["team_gd15"]
            rec["deconf_team_gd25"] = 0.0
            rec["deconf_lane_gd15"] = list(lane_gd15)
            rec["pregame_blue_wp"] = 50.0
            rec["sf_blue_wp"] = 50.0
            missing_pos.append(len(games_out))
            missing_blue.append(b_champs)
            missing_red.append(r_champs)

        games_out.append(rec)

    if missing_pos:
        ib_m, ir_m = eng._encode_batch(missing_blue, missing_red)
        pm = eng.batch_predict(missing_blue, missing_red, compute_par=True)
        gdm, _ = eng.evaluate_lanes_1v1(ib_m, ir_m)
        z0m = np.zeros(len(missing_pos), dtype=np.float64)
        e15m = _sigmoid(eng.simulate_5v5_win_logit(ib_m, ir_m, 15, z0m)[0]) * 100.0
        e25m = _sigmoid(eng.simulate_5v5_win_logit(ib_m, ir_m, 25, z0m)[0]) * 100.0
        e35m = _sigmoid(eng.simulate_5v5_win_logit(ib_m, ir_m, 35, z0m)[0]) * 100.0
        e40m = _sigmoid(eng.simulate_5v5_win_logit(ib_m, ir_m, 40, z0m)[0]) * 100.0
        p15m = eng.solve_gold_par(ib_m, ir_m, 15, n_iters=8)
        p35m = eng.solve_gold_par(ib_m, ir_m, 35, n_iters=8)
        p40m = eng.solve_gold_par(ib_m, ir_m, 40, n_iters=8)
        for k, pos in enumerate(missing_pos):
            rec = games_out[pos]
            rec["phys_blue_wp"] = round(float(pm["blue_win_pct"][k]), 1)
            rec["even15"] = round(float(e15m[k]), 1)
            rec["even25"] = round(float(e25m[k]), 1)
            rec["even35"] = round(float(e35m[k]), 1)
            rec["even40"] = round(float(e40m[k]), 1)
            rec["par15"] = round(float(p15m[k]), 0)
            rec["par25"] = round(float(pm["par25"][k]), 0)
            rec["par35"] = round(float(p35m[k]), 0)
            rec["par40"] = round(float(p40m[k]), 0)
            rec["exp_gd15"] = round(float(pm["exp_gd15"][k]), 0)
            rec["exp_gd25"] = round(float(pm["exp_gd25"][k]), 0)
            rec["lane_phys_gd15"] = [round(float(gdm[k, ri]), 0) for ri in range(5)]

    # Annotate tags (fake_lead, draft_upset, late_game, big_draft_diff) + accumulate pilot stats & recent games
    for rec in games_out:
        tags: list[str] = []
        gd25 = rec["team_gd25"]
        par35 = rec["par35"]
        bw = rec["blue_won"]
        if rec["duration_s"] >= 2040:
            tags.append("late_game")
        # Fake lead: team up >=2500g @ 25m, outscaled by physics (par35 > +400g against them), and lost!
        if (gd25 >= 2500 and par35 >= 400 and not bw) or (gd25 <= -2500 and par35 <= -400 and bw):
            tags.append("fake_lead")
        if abs(rec["phys_blue_wp"] - 50.0) >= 4.5:
            tags.append("draft_diff")
        if (rec["phys_blue_wp"] >= 54.0 and not bw) or (rec["phys_blue_wp"] <= 46.0 and bw):
            tags.append("draft_upset")
        if (rec["pregame_blue_wp"] >= 65.0 and not bw) or (rec["pregame_blue_wp"] <= 35.0 and bw):
            tags.append("skill_upset")
        rec["tags"] = tags

        # Accumulate 2026 Tier-1 pilot stats & recent games
        for ri, r in enumerate(ROLE_ORDER):
            # Blue side
            bc = rec["blue_champs"][ri]
            bp = rec["blue_players"][ri]
            acc = pilot_acc[(bc, r, bp, rec["blue_team"])]
            acc["n"] += 1.0
            acc["wins"] += 1.0 if bw else 0.0
            acc["gd15"] += rec["lane_gd15"][ri]
            acc["poe_gd15"] += rec["lane_gd15"][ri] - rec["lane_phys_gd15"][ri]

            slot_b = f"{bc}|{r}"
            if len(recent_games_by_slot[slot_b]) < 15:
                recent_games_by_slot[slot_b].append({
                    "game_id": rec["game_id"],
                    "date": rec["date"],
                    "league": rec["league"],
                    "side": "blue",
                    "team": rec["blue_team"],
                    "opponent_team": rec["red_team"],
                    "opponent_champ": rec["red_champs"][ri],
                    "player": bp,
                    "won": bw,
                    "gd15": rec["lane_gd15"][ri],
                    "phys_gd15": rec["lane_phys_gd15"][ri],
                    "duration_s": rec["duration_s"],
                })

            # Red side
            rc = rec["red_champs"][ri]
            rp = rec["red_players"][ri]
            acc_r = pilot_acc[(rc, r, rp, rec["red_team"])]
            acc_r["n"] += 1.0
            acc_r["wins"] += 0.0 if bw else 1.0
            acc_r["gd15"] -= rec["lane_gd15"][ri]
            acc_r["poe_gd15"] += (-rec["lane_gd15"][ri]) - (-rec["lane_phys_gd15"][ri])

            slot_r = f"{rc}|{r}"
            if len(recent_games_by_slot[slot_r]) < 15:
                recent_games_by_slot[slot_r].append({
                    "game_id": rec["game_id"],
                    "date": rec["date"],
                    "league": rec["league"],
                    "side": "red",
                    "team": rec["red_team"],
                    "opponent_team": rec["blue_team"],
                    "opponent_champ": rec["blue_champs"][ri],
                    "player": rp,
                    "won": not bw,
                    "gd15": -rec["lane_gd15"][ri],
                    "phys_gd15": -rec["lane_phys_gd15"][ri],
                    "duration_s": rec["duration_s"],
                })

    # Write tier1_games_2026.json
    games_payload = {
        "version": "v2",
        "count": len(games_out),
        "leagues": sorted({g["league"] for g in games_out}),
        "patches": sorted({g["patch"] for g in games_out if g["patch"]}, reverse=True),
        "games": games_out,
    }
    games_path = DATA_DIR / "tier1_games_2026.json"
    games_path.write_text(json.dumps(games_payload, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {games_path} ({games_path.stat().st_size / 1e6:.2f} MB, {len(games_out)} games)")

    # 4. Build champion_v2_stats.json from ALL 28,431 NPZ games (2024-2026 + 2026 OOS)
    def _empty_slot() -> dict[str, float]:
        return {
            "n_all": 0.0, "w_all": 0.0, "res_all": 0.0,
            "n_26": 0.0, "w_26": 0.0, "res_26": 0.0,
            "n_early_26": 0.0, "res_early_26": 0.0,
            "n_mid_26": 0.0, "res_mid_26": 0.0,
            "n_late_26": 0.0, "res_late_26": 0.0,
            "n_early_all": 0.0, "res_early_all": 0.0,
            "n_mid_all": 0.0, "res_mid_all": 0.0,
            "n_late_all": 0.0, "res_late_all": 0.0,
            "gd15_26": 0.0, "dgd15_26": 0.0, "pgd15_26": 0.0,
            "gd15_all": 0.0, "dgd15_all": 0.0, "pgd15_all": 0.0,
            "even35_26": 0.0, "par35_26": 0.0, "even35_all": 0.0, "par35_all": 0.0,
        }

    slot_acc: dict[str, dict[str, float]] = defaultdict(_empty_slot)
    pair_acc: dict[tuple[str, str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])  # n, dgd15, pgd15, res_w

    pre_wp_all = _sigmoid(npz_eta_pre)
    for i in range(n_all):
        is_26 = str(npz_date[i]).startswith("2026")
        bw = float(npz_bwon[i])
        pre_b = float(pre_wp_all[i])
        res_b = bw - pre_b
        dur = float(npz_dur[i])
        bucket = "early" if dur < 1680 else ("mid" if dur < 2040 else "late")
        e35_b = float(even35_all[i])
        p35_b = float(par35_all[i])

        for ri, r in enumerate(ROLE_ORDER):
            bc = str(npz_bchamps[i, ri])
            rc = str(npz_rchamps[i, ri])
            g15 = float(npz_gd15[i, ri])
            dg15 = float(npz_deconf_gd15[i, ri])
            pg15 = float(gd_lane_all[i, ri])
            if math.isnan(g15):
                g15 = 0.0
            if math.isnan(dg15):
                dg15 = 0.0

            # Blue slot
            sb = slot_acc[f"{bc}|{r}"]
            sb["n_all"] += 1.0
            sb["w_all"] += bw
            sb["res_all"] += res_b
            sb[f"n_{bucket}_all"] += 1.0
            sb[f"res_{bucket}_all"] += res_b
            sb["gd15_all"] += g15
            sb["dgd15_all"] += dg15
            sb["pgd15_all"] += pg15
            sb["even35_all"] += e35_b
            sb["par35_all"] += p35_b
            if is_26:
                sb["n_26"] += 1.0
                sb["w_26"] += bw
                sb["res_26"] += res_b
                sb[f"n_{bucket}_26"] += 1.0
                sb[f"res_{bucket}_26"] += res_b
                sb["gd15_26"] += g15
                sb["dgd15_26"] += dg15
                sb["pgd15_26"] += pg15
                sb["even35_26"] += e35_b
                sb["par35_26"] += p35_b

            # Red slot
            sr = slot_acc[f"{rc}|{r}"]
            sr["n_all"] += 1.0
            sr["w_all"] += 1.0 - bw
            sr["res_all"] -= res_b
            sr[f"n_{bucket}_all"] += 1.0
            sr[f"res_{bucket}_all"] -= res_b
            sr["gd15_all"] -= g15
            sr["dgd15_all"] -= dg15
            sr["pgd15_all"] -= pg15
            sr["even35_all"] += 100.0 - e35_b
            sr["par35_all"] -= p35_b
            if is_26:
                sr["n_26"] += 1.0
                sr["w_26"] += 1.0 - bw
                sr["res_26"] -= res_b
                sr[f"n_{bucket}_26"] += 1.0
                sr[f"res_{bucket}_26"] -= res_b
                sr["gd15_26"] -= g15
                sr["dgd15_26"] -= dg15
                sr["pgd15_26"] -= pg15
                sr["even35_26"] += 100.0 - e35_b
                sr["par35_26"] -= p35_b

            # 1v1 matchup pairs (both directions)
            pb = pair_acc[(bc, r, rc)]
            pb[0] += 1.0
            pb[1] += dg15
            pb[2] += pg15
            pb[3] += res_b
            pr = pair_acc[(rc, r, bc)]
            pr[0] += 1.0
            pr[1] -= dg15
            pr[2] -= pg15
            pr[3] -= res_b

    # Group pilots by (champ, role)
    pilots_by_slot: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (ch, r, pname, tname), acc in pilot_acc.items():
        if acc["n"] < 2:
            continue
        pilots_by_slot[f"{ch}|{r}"].append({
            "player": pname,
            "team": tname,
            "n": int(acc["n"]),
            "win_pct": round(acc["wins"] / acc["n"] * 100.0, 1),
            "gd15": round(acc["gd15"] / acc["n"], 0),
            "poe_gd15": round(acc["poe_gd15"] / acc["n"], 0),
        })
    for k in pilots_by_slot:
        pilots_by_slot[k].sort(key=lambda x: (x["n"] >= 4, x["poe_gd15"]), reverse=True)
        pilots_by_slot[k] = pilots_by_slot[k][:10]

    # Group empirical 1v1 pairs (n >= 10)
    pairs_by_slot: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for (ch, r, opp), (cnt, sdg, spg, sres) in pair_acc.items():
        if cnt < 10:
            continue
        pairs_by_slot[f"{ch}|{r}"][opp] = {
            "n": int(cnt),
            "deconf_gd15": round(sdg / cnt, 0),
            "phys_gd15": round(spg / cnt, 0),
            "deconf_wr_pp": round(sres / cnt * 100.0, 1),
        }

    # Pre-compute standalone physics summary (Even35, Par35, Even15) for every champion in its primary role
    # so the Champions Directory loads instantaneously for all 173 champions!
    benchmarks = [
        ["Renekton", "Vi", "Orianna", "Kai'Sa", "Nautilus"],
        ["Gnar", "Xin Zhao", "Ahri", "Xayah", "Rell"],
        ["Aatrox", "Wukong", "Syndra", "Varus", "Leona"],
        ["Jax", "Lee Sin", "Taliyah", "Ezreal", "Thresh"],
    ]
    fallbacks = ["Camille", "Jarvan IV", "Viktor", "Sivir", "Braum"]

    # Determine primary role per champion
    champ_roles: dict[str, list[str]] = {}
    for ch in eng.champions:
        rs = [(r, slot_acc[f"{ch}|{r}"]["n_all"]) for r in ROLE_ORDER if slot_acc[f"{ch}|{r}"]["n_all"] >= 5]
        rs.sort(key=lambda x: -x[1])
        if rs:
            champ_roles[ch] = [r for r, _ in rs]
        else:
            # Pure first-principles fallback role from archetype
            arch = eng.archetype_of.get(ch, "")
            if "adc" in arch or "marksman" in arch:
                champ_roles[ch] = ["bot"]
            elif "enchanter" in arch or "warden" in arch:
                champ_roles[ch] = ["sup"]
            elif "mage" in arch or "assassin" in arch:
                champ_roles[ch] = ["mid"]
            elif "tank" in arch or "bruiser" in arch:
                champ_roles[ch] = ["top"]
            else:
                champ_roles[ch] = ["mid"]

    # Batch evaluate standalone 15m/25m/35m physics for all (ch, primary_role) + played slots
    eval_slots: list[tuple[str, str]] = []
    for ch in eng.champions:
        for r in champ_roles[ch]:
            eval_slots.append((ch, r))
    b_eval, r_eval = [], []
    for ch, r in eval_slots:
        ri = ROLE_IDX[r]
        for comp in benchmarks:
            ref = list(comp)
            if ref[ri] == ch:
                ref[ri] = fallbacks[ri]
            me = list(ref)
            me[ri] = ch
            b_eval.append(me)
            r_eval.append(ref)
    ib_e, ir_e = eng._encode_batch(b_eval, r_eval)
    z0_e = np.zeros(len(b_eval), dtype=np.float64)
    e15_e = _sigmoid(eng.simulate_5v5_win_logit(ib_e, ir_e, 15, z0_e)[0]) * 100.0
    e25_e = _sigmoid(eng.simulate_5v5_win_logit(ib_e, ir_e, 25, z0_e)[0]) * 100.0
    e35_e = _sigmoid(eng.simulate_5v5_win_logit(ib_e, ir_e, 35, z0_e)[0]) * 100.0
    p25_e = eng.solve_gold_par(ib_e, ir_e, 25, n_iters=8)
    p35_e = eng.solve_gold_par(ib_e, ir_e, 35, n_iters=8)

    standalone_phys: dict[str, dict[str, float]] = {}
    for idx, (ch, r) in enumerate(eval_slots):
        sl = slice(idx * 4, idx * 4 + 4)
        standalone_phys[f"{ch}|{r}"] = {
            "even15": round(float(e15_e[sl].mean()), 1),
            "even25": round(float(e25_e[sl].mean()), 1),
            "even35": round(float(e35_e[sl].mean()), 1),
            "par25": round(float(p25_e[sl].mean()), 0),
            "par35": round(float(p35_e[sl].mean()), 0),
        }

    # Assemble slots_out & directory rows
    slots_out: dict[str, Any] = {}
    directory_rows: list[dict[str, Any]] = []
    for ch in eng.champions:
        for role_idx_in_champ, r in enumerate(champ_roles[ch]):
            key = f"{ch}|{r}"
            s = slot_acc[key]
            n26 = int(s["n_26"])
            nall = int(s["n_all"])
            sp = standalone_phys[key]

            def _avg(num: float, den: float, mult: float = 1.0, digits: int = 1) -> float | None:
                if den <= 0:
                    return None
                return round(num / den * mult, digits)

            late26 = _avg(s["res_late_26"], s["n_late_26"], 100.0, 1)
            late_all = _avg(s["res_late_all"], s["n_late_all"], 100.0, 1)

            # Classify meta tag (Trap / Sleeper / Late King / Lane Bully)
            meta_tag = None
            if n26 >= 200 and sp["even35"] <= 49.0 and late26 is not None and late26 <= -1.4:
                meta_tag = "Meta Trap"
            elif sp["even35"] >= 53.0 and (late26 is None or late26 >= 3.0):
                meta_tag = "Late King"
            elif 15 <= n26 <= 160 and sp["even35"] >= 51.2 and late26 is not None and late26 >= 3.0:
                meta_tag = "Sleeper"
            elif sp["even15"] - sp["even35"] >= 2.2:
                meta_tag = "Early Tempo"
            elif sp["even35"] - sp["even15"] >= 2.2:
                meta_tag = "Late Scaler"

            slot_payload = {
                "champion": ch,
                "role": r,
                "standalone_phys": sp,
                "meta_tag": meta_tag,
                "bans_2026_t1": int(ban_counts_2026.get(ch, 0)),
                "pro_2026": {
                    "n": n26,
                    "raw_wr": _avg(s["w_26"], n26, 100.0, 1),
                    "deconf_wr_pp": _avg(s["res_26"], n26, 100.0, 1),
                    "gd15": _avg(s["gd15_26"], n26, 1.0, 0),
                    "deconf_gd15": _avg(s["dgd15_26"], n26, 1.0, 0),
                    "phys_gd15": _avg(s["pgd15_26"], n26, 1.0, 0),
                    "even35": _avg(s["even35_26"], n26, 1.0, 1),
                    "par35": _avg(s["par35_26"], n26, 1.0, 0),
                    "early_wr_pp": _avg(s["res_early_26"], s["n_early_26"], 100.0, 1),
                    "early_n": int(s["n_early_26"]),
                    "mid_wr_pp": _avg(s["res_mid_26"], s["n_mid_26"], 100.0, 1),
                    "mid_n": int(s["n_mid_26"]),
                    "late_wr_pp": late26,
                    "late_n": int(s["n_late_26"]),
                },
                "pro_all": {
                    "n": nall,
                    "raw_wr": _avg(s["w_all"], nall, 100.0, 1),
                    "deconf_wr_pp": _avg(s["res_all"], nall, 100.0, 1),
                    "gd15": _avg(s["gd15_all"], nall, 1.0, 0),
                    "deconf_gd15": _avg(s["dgd15_all"], nall, 1.0, 0),
                    "phys_gd15": _avg(s["pgd15_all"], nall, 1.0, 0),
                    "early_wr_pp": _avg(s["res_early_all"], s["n_early_all"], 100.0, 1),
                    "early_n": int(s["n_early_all"]),
                    "mid_wr_pp": _avg(s["res_mid_all"], s["n_mid_all"], 100.0, 1),
                    "mid_n": int(s["n_mid_all"]),
                    "late_wr_pp": late_all,
                    "late_n": int(s["n_late_all"]),
                },
                "pro_matchups": pairs_by_slot.get(key, {}),
                "top_pilots_2026": pilots_by_slot.get(key, []),
                "recent_games_2026": recent_games_by_slot.get(key, []),
            }
            slots_out[key] = slot_payload

            # Include primary role + any flex role with >= 40 pro games in directory
            if role_idx_in_champ == 0 or n26 >= 30 or nall >= 120:
                cid = eng.id_of[ch]
                directory_rows.append({
                    "champion": ch,
                    "role": r,
                    "is_primary": role_idx_in_champ == 0,
                    "archetype": eng.archetype_of.get(ch, ""),
                    "attack_range": int(round(float(eng.true_atk_rng[cid]))),
                    "combat_range": int(round(float(eng.combat_rng[cid]))),
                    "even15": sp["even15"],
                    "even25": sp["even25"],
                    "even35": sp["even35"],
                    "par35": sp["par35"],
                    "meta_tag": meta_tag,
                    "n_2026": n26,
                    "bans_2026_t1": int(ban_counts_2026.get(ch, 0)),
                    "deconf_gd15_26": slot_payload["pro_2026"]["deconf_gd15"],
                    "late_wr_pp_26": late26,
                    "late_n_26": int(s["n_late_26"]),
                    "n_all": nall,
                })

    directory_rows.sort(key=lambda x: (-x["n_2026"], -x["even35"]))

    champ_stats_payload = {
        "version": "v2",
        "directory": directory_rows,
        "slots": slots_out,
    }
    champ_path = DATA_DIR / "champion_v2_stats.json"
    champ_path.write_text(json.dumps(champ_stats_payload, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {champ_path} ({champ_path.stat().st_size / 1e6:.2f} MB, {len(directory_rows)} dir rows, {len(slots_out)} slots)")
    print(f"Done in {time.perf_counter() - t0:.2f}s")


if __name__ == "__main__":
    build_indices()
