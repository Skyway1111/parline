"""Enrich team_dna_2026.json and player_poe_latest.json with accurate Tier-1 classification,
multi-league membership, and current-team player leagues from league_predictor.db."""

from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(
    os.environ.get(
        "PARLINE_DB_PATH",
        str(ROOT.parent / "lol-match-predictor" / "data" / "league_predictor.db"),
    )
)
TEAM_DNA_PATH = ROOT / "data" / "team_dna_2026.json"
PLAYER_POE_PATH = ROOT / "data" / "player_poe_latest.json"

TIER1_DOMESTIC = ("LCK", "LPL", "LEC", "LCS", "LTA", "LTA N", "LTA S", "LCP", "CBLOL")
TIER1_INTL = ("WLDs", "MSI", "EWC", "FST")
TIER1_ALL = set(TIER1_DOMESTIC) | set(TIER1_INTL)
DOMESTIC_PRIORITY = {lg: i for i, lg in enumerate(TIER1_DOMESTIC)}
NON_TIER1_NAME_TOKENS = ("academy", "challengers", "scholars", "university", "young", "esports.a")


def main() -> None:
    con = sqlite3.connect(str(DB_PATH))

    # 1. Team -> league game counts
    team_lg_cnt: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for tid, lg, cnt in con.execute("""
        SELECT tid, l.name, COUNT(*) FROM (
            SELECT blue_team AS tid, series_id FROM games
            UNION ALL
            SELECT red_team AS tid, series_id FROM games
        ) x
        JOIN series s ON x.series_id = s.series_id
        JOIN leagues l ON s.league_id = l.league_id
        GROUP BY tid, l.name
    """).fetchall():
        team_lg_cnt[tid][lg] += int(cnt)

    team_name_by_id = dict(con.execute("SELECT team_id, team_name FROM oe_team_names").fetchall())

    # Compute genuine leagues & Tier-1 status per team_id (must play >=50% of games in Tier-1 & not be an Academy team!)
    team_meta: dict[str, dict[str, object]] = {}
    for tid, counts in team_lg_cnt.items():
        tot = sum(counts.values())
        t1_games = sum(c for lg, c in counts.items() if lg in TIER1_ALL)
        tname_l = str(team_name_by_id.get(tid, "") or "").lower()
        is_feeder_name = any(tok in tname_l for tok in NON_TIER1_NAME_TOKENS)
        is_t1 = (not is_feeder_name) and (tot > 0) and (t1_games / tot >= 0.50)

        # Keep leagues where team played >=10% of games or >=5 games (or Worlds/MSI >=3 games)
        lgs = [
            lg for lg, c in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
            if (lg in TIER1_INTL and c >= 3)
            or (lg in TIER1_DOMESTIC and c >= 10 and (c / max(1, tot) >= 0.15))
            or (lg not in TIER1_ALL and c >= 5)
        ]
        if not lgs and counts:
            lgs = [max(counts.items(), key=lambda kv: kv[1])[0]]

        dom_t1 = [lg for lg in lgs if lg in DOMESTIC_PRIORITY]
        if is_t1 and dom_t1:
            dom_t1.sort(key=lambda lg: (-counts.get(lg, 0), DOMESTIC_PRIORITY[lg]))
            primary = dom_t1[0]
        else:
            primary = max(counts.items(), key=lambda kv: kv[1])[0]

        team_meta[tid] = {
            "leagues": lgs,
            "primary_league": primary,
            "tier1": is_t1,
        }

    td = json.loads(TEAM_DNA_PATH.read_text(encoding="utf-8"))
    tier1_teams = 0
    for t in td.get("teams", []):
        tid = t.get("team_id", "")
        tm = team_meta.get(tid)
        if tm:
            lgs = list(tm["leagues"])  # type: ignore[arg-type]
            primary = str(tm["primary_league"])
            is_t1 = bool(tm["tier1"])
        else:
            orig_lg = t.get("league", "Other")
            lgs = [orig_lg]
            primary = orig_lg
            is_t1 = orig_lg in TIER1_ALL
        if is_t1:
            tier1_teams += 1
        t["leagues"] = lgs
        t["primary_league"] = primary
        t["tier1"] = is_t1
        t["power_score"] = round(
            float(t.get("win_pct", 50.0))
            + (20.0 if is_t1 else 0.0)
            + (4.0 if "WLDs" in lgs else 0.0)
            + (2.0 if "MSI" in lgs else 0.0),
            2,
        )

    TEAM_DNA_PATH.write_text(json.dumps(td, separators=(",", ":")), encoding="utf-8")

    # 2. Player -> CURRENT (most recent) team & THAT current team's leagues/tier1!
    team_name_by_id = dict(con.execute("SELECT team_id, team_name FROM oe_team_names").fetchall())
    for t in td.get("teams", []):
        if t.get("team_id") and t.get("name"):
            team_name_by_id[t["team_id"]] = t["name"]

    player_last_team: dict[str, tuple[str, str]] = {}
    for pid, tid, ts in con.execute("""
        SELECT gp.player_id, gp.team_id, COALESCE(s.scheduled_ts, '')
        FROM game_players gp
        JOIN games g ON gp.game_id = g.game_id
        JOIN series s ON g.series_id = s.series_id
    """).fetchall():
        prev = player_last_team.get(pid)
        ts_s = str(ts or "")
        if prev is None or ts_s >= prev[0]:
            player_last_team[pid] = (ts_s, tid)

    poe = json.loads(PLAYER_POE_PATH.read_text(encoding="utf-8"))
    enriched_p = 0
    for key, info in poe.get("players", {}).items():
        if "|" not in key:
            continue
        pid = key.rsplit("|", 1)[0]
        last_tid = player_last_team.get(pid, ("", ""))[1]
        tname = team_name_by_id.get(last_tid, "")
        tm = team_meta.get(last_tid)
        if tm:
            info["leagues"] = list(tm["leagues"])  # type: ignore[arg-type]
            info["primary_league"] = str(tm["primary_league"])
            info["tier1"] = bool(tm["tier1"])
        else:
            info["leagues"] = []
            info["primary_league"] = ""
            info["tier1"] = False
        info["team"] = tname
        if tname:
            enriched_p += 1

    PLAYER_POE_PATH.write_text(json.dumps(poe, separators=(",", ":")), encoding="utf-8")

    # Sanity checks
    t1_top = sorted([t for t in td["teams"] if t["tier1"] and float(t["eff_n"]) >= 18], key=lambda t: t["win_pct"], reverse=True)
    lck_t = sorted([t for t in td["teams"] if "LCK" in t["leagues"] and float(t["eff_n"]) >= 18], key=lambda t: t["win_pct"], reverse=True)
    lck_p = sorted(
        [v for v in poe["players"].values() if "LCK" in v.get("leagues", []) and float(v.get("eff_n", 0)) >= 25],
        key=lambda p: p["poe_gd15"],
        reverse=True,
    )
    print(f"Enriched {len(td['teams'])} teams ({tier1_teams} genuine Tier-1) & {enriched_p} players.")
    print("Top Tier-1 teams:", [(t["name"], t["primary_league"], t["win_pct"]) for t in t1_top[:6]])
    print("LCK teams:", [(t["name"], t["win_pct"]) for t in lck_t[:6]])
    print("LCK current players:", [(p["name"], p["team"], p["poe_gd15"]) for p in lck_p[:6]])


if __name__ == "__main__":
    main()
