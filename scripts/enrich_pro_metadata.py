"""Enrich team_dna_2026.json and player_poe_latest.json with multi-league membership,
Tier-1 classification, and latest player teams from league_predictor.db."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT.parent / "lol-match-predictor" / "data" / "league_predictor.db"
TEAM_DNA_PATH = ROOT / "data" / "team_dna_2026.json"
PLAYER_POE_PATH = ROOT / "data" / "player_poe_latest.json"

TIER1_DOMESTIC = ("LCK", "LPL", "LEC", "LCS", "LTA", "LTA N", "LTA S", "LCP", "PCS", "CBLOL", "VCS")
TIER1_INTL = ("WLDs", "MSI", "EWC", "FST")
TIER1_ALL = set(TIER1_DOMESTIC) | set(TIER1_INTL)
DOMESTIC_PRIORITY = {lg: i for i, lg in enumerate(TIER1_DOMESTIC)}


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

    td = json.loads(TEAM_DNA_PATH.read_text(encoding="utf-8"))
    tier1_teams = 0
    for t in td.get("teams", []):
        tid = t.get("team_id", "")
        counts = team_lg_cnt.get(tid, {})
        lgs = [lg for lg, c in sorted(counts.items(), key=lambda kv: kv[1], reverse=True) if c >= 3]
        orig_lg = t.get("league")
        if orig_lg and orig_lg not in lgs:
            lgs.append(orig_lg)
        # Pick primary domestic Tier-1 league if played; else highest-count league
        dom = [lg for lg in lgs if lg in DOMESTIC_PRIORITY]
        if dom:
            dom.sort(key=lambda lg: (-counts.get(lg, 0), DOMESTIC_PRIORITY[lg]))
            primary = dom[0]
        else:
            primary = lgs[0] if lgs else (orig_lg or "Other")
        is_t1 = any(lg in TIER1_ALL for lg in lgs)
        if is_t1:
            tier1_teams += 1
        t["leagues"] = lgs
        t["primary_league"] = primary
        t["tier1"] = is_t1
        # Opponent-tier adjusted power score for sane default "All" ordering
        t["power_score"] = round(
            float(t.get("win_pct", 50.0))
            + (18.0 if is_t1 else 0.0)
            + (4.0 if "WLDs" in lgs else 0.0)
            + (2.0 if "MSI" in lgs else 0.0),
            2,
        )

    TEAM_DNA_PATH.write_text(json.dumps(td, separators=(",", ":")), encoding="utf-8")

    # 2. Player -> most recent team & league set
    team_name_by_id = dict(con.execute("SELECT team_id, team_name FROM oe_team_names").fetchall())
    for t in td.get("teams", []):
        if t.get("team_id") and t.get("name"):
            team_name_by_id[t["team_id"]] = t["name"]
    player_lg_cnt: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    player_last_team: dict[str, tuple[str, str]] = {}
    for pid, tid, lg, ts in con.execute("""
        SELECT gp.player_id, gp.team_id, l.name, COALESCE(s.scheduled_ts, '')
        FROM game_players gp
        JOIN games g ON gp.game_id = g.game_id
        JOIN series s ON g.series_id = s.series_id
        JOIN leagues l ON s.league_id = l.league_id
    """).fetchall():
        player_lg_cnt[pid][lg] += 1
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
        counts = player_lg_cnt.get(pid, {})
        lgs = [lg for lg, c in sorted(counts.items(), key=lambda kv: kv[1], reverse=True) if c >= 3]
        dom = [lg for lg in lgs if lg in DOMESTIC_PRIORITY]
        primary = sorted(dom, key=lambda lg: (-counts.get(lg, 0), DOMESTIC_PRIORITY[lg]))[0] if dom else (lgs[0] if lgs else "")
        last_tid = player_last_team.get(pid, (0, ""))[1]
        tname = team_name_by_id.get(last_tid, "")
        info["team"] = tname
        info["leagues"] = lgs
        info["primary_league"] = primary
        info["tier1"] = any(lg in TIER1_ALL for lg in lgs)
        if tname:
            enriched_p += 1

    PLAYER_POE_PATH.write_text(json.dumps(poe, separators=(",", ":")), encoding="utf-8")

    # Sanity check LCK teams!
    lck_teams = [t for t in td["teams"] if "LCK" in t.get("leagues", []) and float(t.get("eff_n", 0)) >= 18]
    lck_teams.sort(key=lambda t: t["win_pct"], reverse=True)
    print(f"Enriched {len(td['teams'])} teams ({tier1_teams} Tier-1) & {enriched_p} players with teams/leagues.")
    print("Top LCK teams:", [(t["name"], t["win_pct"], t["leagues"][:3]) for t in lck_teams[:6]])


if __name__ == "__main__":
    main()
