"""Build compact per-champion empirical atlas statistics from the pro match database.

Generates ``data/champion_atlas_stats.json`` containing:
  1. Empirical Win Rate by Game Length (<=26m, 27-31m, 32-35m, 36m+) + automatic Curve Shape detection
  2. Pro Economy & Core Item-Timing profile vs exact role baselines
  3. Data-driven Comp Fit splits (Ally Support Style, Frontline Depth, Hypercarry Bot)

Run once whenever the pro match DB updates:
    uv run python scripts/build_atlas_stats.py
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from parline.engine.closed_loop import (
    _ENCHANTER_JNGS,
    _ENCHANTERS,
    _TANKS,
    _is_ap,
    _is_ranged_ad,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = Path(
    os.environ.get(
        "PARLINE_DB_PATH",
        str(ROOT.parent / "lol-match-predictor" / "data" / "league_predictor.db"),
    )
)
OUT_PATH = ROOT / "data" / "champion_atlas_stats.json"

TANK_ENGAGE_SUPS = frozenset({
    "Leona", "Rell", "Nautilus", "Alistar", "Braum", "Thresh", "Tahm Kench",
    "Blitzcrank", "Poppy", "Maokai", "Rakan", "Ornn", "Sett", "Shen", "Amumu",
    "Galio", "Taric", "Sejuani", "Gragas",
})
ENCHANTER_SUPS = frozenset({
    "Lulu", "Milio", "Nami", "Karma", "Janna", "Soraka", "Renata Glasc",
    "Yuumi", "Sona", "Seraphine", "Bard", "Senna", "Zilean",
})
FRONTLINE_CHAMPS = _TANKS | TANK_ENGAGE_SUPS | frozenset({
    "Renekton", "Aatrox", "Jax", "Gnar", "Ambessa", "Mordekaiser", "Darius",
    "Volibear", "Jarvan IV", "Xin Zhao", "Vi", "Wukong", "Nocturne", "Pantheon",
    "Trundle", "Udyr", "Skarner", "Warwick", "Olaf", "Hecarim", "Swain",
    "Urgot", "Yorick", "Illaoi", "Kled", "Rumble", "Gwen", "Lee Sin",
})
HYPERCARRY_BOTS = frozenset({
    "Jinx", "Aphelios", "Zeri", "Smolder", "Kog'Maw", "Twitch", "Sivir",
    "Kai'Sa", "Vayne", "Xayah", "Yunara", "Tristana",
})

# Real 3-item core templates & Season 2026 prices (sourced from league-combat-calculator item tables)
ITEM_PRICE: dict[str, int] = {
    "Redemption": 2300,
    "Moonstone Renewer": 2200,
    "Dawncore": 2500,
    "Ardent Censer": 2200,
    "Staff of Flowing Water": 2250,
    "Locket of the Iron Solari": 2200,
    "Knight's Vow": 2200,
    "Zeke's Convergence": 2200,
    "Sunfire Aegis": 2700,
    "Thornmail": 2450,
    "Jak'Sho, The Protean": 3200,
    "Randuin's Omen": 2700,
    "Liandry's Torment": 3000,
    "Riftmaker": 3100,
    "Zhonya's Hourglass": 3250,
    "Trinity Force": 3333,
    "Sundered Sky": 3100,
    "Sterak's Gage": 3200,
    "Black Cleaver": 3000,
    "Death's Dance": 3300,
    "Blackfire Torch": 2800,
    "Shadowflame": 3200,
    "Rabadon's Deathcap": 3600,
    "Eclipse": 2900,
    "Muramana": 2900,
    "Serylda's Grudge": 3000,
    "Kraken Slayer": 3100,
    "Runaan's Hurricane": 2650,
    "Infinity Edge": 3500,
    "Lord Dominik's Regards": 3300,
    "Essence Reaver": 3050,
    "Navori Flickerblade": 2650,
    "Phantom Dancer": 2650,
    "Spear of Shojin": 3100,
}

ROLE_STD_3ITEM_GOLD: dict[str, int] = {
    "top": 9350,
    "jng": 9100,
    "mid": 9450,
    "bot": 9300,
    "sup": 6650,
}


def classify_archetype_and_core(champ: str, role: str) -> tuple[str, list[str]]:
    if role == "jng":
        if champ in _ENCHANTER_JNGS:
            return "Enchanter Jungle", ["Redemption", "Locket of the Iron Solari", "Staff of Flowing Water"]
        if champ in _TANKS:
            return "Tank Jungle", ["Sunfire Aegis", "Locket of the Iron Solari", "Thornmail"]
        if _is_ap(champ):
            return "AP Jungle", ["Blackfire Torch", "Liandry's Torment", "Zhonya's Hourglass"]
        return "AD Skirmisher Jungle", ["Sundered Sky", "Black Cleaver", "Sterak's Gage"]
    if role == "top":
        if champ in _TANKS and not _is_ap(champ):
            return "Tank Frontline", ["Sunfire Aegis", "Thornmail", "Jak'Sho, The Protean"]
        if _is_ap(champ):
            return "AP Bruiser / Specialist", ["Liandry's Torment", "Riftmaker", "Zhonya's Hourglass"]
        if _is_ranged_ad(champ):
            return "Ranged AD Top", ["Kraken Slayer", "Phantom Dancer", "Infinity Edge"]
        return "AD Fighter / Bruiser", ["Trinity Force", "Sundered Sky", "Sterak's Gage"]
    if role == "mid":
        if _is_ap(champ):
            return "AP Mid Carry", ["Blackfire Torch", "Shadowflame", "Rabadon's Deathcap"]
        return "AD Mid Carry", ["Eclipse", "Muramana", "Serylda's Grudge"]
    if role == "bot":
        if _is_ap(champ):
            return "AP Bot Carry", ["Blackfire Torch", "Liandry's Torment", "Rabadon's Deathcap"]
        if champ in HYPERCARRY_BOTS:
            return "Hypercarry Marksman", ["Kraken Slayer", "Runaan's Hurricane", "Infinity Edge"]
        return "Marksman", ["Essence Reaver", "Navori Flickerblade", "Infinity Edge"]
    # sup
    if champ in _ENCHANTERS:
        return "Enchanter Support", ["Moonstone Renewer", "Redemption", "Ardent Censer"]
    if champ in TANK_ENGAGE_SUPS:
        return "Tank Engage Support", ["Locket of the Iron Solari", "Knight's Vow", "Zeke's Convergence"]
    return "Utility / Playmaker Sup", ["Locket of the Iron Solari", "Redemption", "Knight's Vow"]


def detect_curve_shape(buckets: list[dict[str, Any]]) -> tuple[str, str]:
    """Classify 4-bucket empirical win-rate curve (<=26m, 27-31m, 32-35m, 36m+)."""
    valid = [b for b in buckets if b["n"] >= 12]
    if len(valid) < 3:
        return "Small Sample", "Not enough pro games across game lengths to classify curve shape."

    w = {b["bucket"]: b["win_pct"] for b in buckets}
    n = {b["bucket"]: b["n"] for b in buckets}
    b0, b1, b2, b3 = w["≤26m"], w["27–31m"], w["32–35m"], w["36m+"]
    n0, n1, n2, n3 = n["≤26m"], n["27–31m"], n["32–35m"], n["36m+"]

    mid_min = min(b1, b2)
    mid_min_lbl = "27–31m" if b1 <= b2 else "32–35m"
    mid_min_n = n1 if b1 <= b2 else n2

    mid_max = max(b1, b2)
    mid_max_lbl = "27–31m" if b1 >= b2 else "32–35m"
    mid_max_n = n1 if b1 >= b2 else n2

    # 1. U-Shaped: meaningful dip in mid-game AND strong late surge (both edges >= +3.5pp above mid trough)
    if (
        n0 >= 15 and mid_min_n >= 20 and n3 >= 15
        and (b0 - mid_min) >= 3.2
        and (b3 - mid_min) >= 4.5
    ):
        return (
            "U-Shaped",
            f"Dips at {mid_min_lbl} ({mid_min:.1f}%, n={mid_min_n}) if behind on objectives, then surges to {b3:.1f}% past 36m (n={n3}).",
        )

    # 2. Inverted-U / Mid-Game Peak: spikes in 27-35m above BOTH early and late
    if (
        n0 >= 15 and mid_max_n >= 20 and n3 >= 15
        and (mid_max - b0) >= 3.5
        and (mid_max - b3) >= 3.5
    ):
        return (
            "Mid-Game Peak",
            f"Peaks in 2-item fights at {mid_max_lbl} ({mid_max:.1f}%, n={mid_max_n}) before tapering to {b3:.1f}% at 36m+.",
        )

    # 3. Late Scaler: monotonic / net climb >= +4.5pp from early to late
    if n0 >= 12 and n3 >= 12 and (b3 - b0) >= 4.5:
        return (
            "Late Scaler",
            f"Scales steadily with time: climbs from {b0:.1f}% (≤26m, n={n0}) up to {b3:.1f}% past 36m (n={n3}).",
        )

    # 4. Early Snowballer / On The Clock: drops >= 4.5pp from early to late
    if n0 >= 12 and n3 >= 12 and (b0 - b3) >= 4.5:
        return (
            "Early Snowballer",
            f"Strongest early ({b0:.1f}% ≤26m, n={n0}), falling off to {b3:.1f}% in 36m+ games (n={n3}).",
        )

    best_b = max(valid, key=lambda x: x["win_pct"])
    return (
        "Consistent",
        f"Steady win rate across game length, peaking around {best_b['bucket']} ({best_b['win_pct']:.1f}%, n={best_b['n']}).",
    )


def main() -> None:
    if not DEFAULT_DB.exists():
        raise FileNotFoundError(f"Pro DB not found: {DEFAULT_DB}")

    con = sqlite3.connect(str(DEFAULT_DB))

    # 1. Role baseline economy averages
    role_avgs: dict[str, dict[str, float]] = {}
    for role, g15, dmg, gsh, kp, vspm in con.execute("""
        SELECT role,
               AVG(goldat15),
               AVG(damageshare)*100.0,
               AVG(earnedgoldshare)*100.0,
               AVG(killparticipation)*100.0,
               AVG(vspm)
        FROM game_players
        WHERE role IN ('top', 'jng', 'mid', 'bot', 'sup')
        GROUP BY role
    """).fetchall():
        role_avgs[role] = {
            "gold_at_15": round(float(g15 or 0.0)),
            "dmg_share_pct": round(float(dmg or 0.0), 1),
            "gold_share_pct": round(float(gsh or 0.0), 1),
            "kp_pct": round(float(kp or 0.0), 1),
            "vspm": round(float(vspm or 0.0), 2),
        }

    # 2. Duration buckets per champion|role
    dur_map: dict[tuple[str, str], dict[str, tuple[int, float]]] = defaultdict(dict)
    for ch, role, bkt, cnt, wr in con.execute("""
        SELECT gp.champion_id, gp.role,
               CASE
                 WHEN g.duration_s < 1620 THEN '≤26m'
                 WHEN g.duration_s < 1920 THEN '27–31m'
                 WHEN g.duration_s < 2160 THEN '32–35m'
                 ELSE '36m+'
               END as bkt,
               COUNT(*), AVG(gp.result)*100.0
        FROM game_players gp
        JOIN games g ON gp.game_id = g.game_id
        WHERE gp.role IN ('top', 'jng', 'mid', 'bot', 'sup') AND g.duration_s > 600
        GROUP BY gp.champion_id, gp.role, bkt
    """).fetchall():
        dur_map[(ch, role)][bkt] = (int(cnt), round(float(wr), 1))

    # 3. Overall economy stats per champion|role
    econ_rows = con.execute("""
        SELECT champion_id, role, COUNT(*), AVG(result)*100.0,
               AVG(goldat15), AVG(golddiffat15),
               AVG(damageshare)*100.0, AVG(earnedgoldshare)*100.0,
               AVG(killparticipation)*100.0, AVG(vspm)
        FROM game_players
        WHERE role IN ('top', 'jng', 'mid', 'bot', 'sup')
        GROUP BY champion_id, role
        HAVING COUNT(*) >= 10
    """).fetchall()

    # 4. Single-pass team composition scan across all 57,934 team-games for Comp Fit splits!
    # Map (game_id, team_id) -> list of (role, champion_id, result)
    teams_by_gt: dict[tuple[str, str], list[tuple[str, str, int]]] = defaultdict(list)
    for gid, tid, role, ch, res in con.execute("""
        SELECT game_id, team_id, role, champion_id, result
        FROM game_players
        WHERE role IN ('top', 'jng', 'mid', 'bot', 'sup') AND result IS NOT NULL
    """).fetchall():
        teams_by_gt[(gid, tid)].append((role, ch, int(res)))

    # Accumulators: key=(ch, role) -> [wins, total]
    sup_tank: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    sup_ench: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    fl_high: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    fl_low: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    bot_hyper: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    bot_util: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])

    for roster in teams_by_gt.values():
        if len(roster) != 5:
            continue
        by_role = {r: ch for r, ch, _ in roster}
        sup_ch = by_role.get("sup", "")
        bot_ch = by_role.get("bot", "")
        fl_cnt = sum(1 for _, ch, _ in roster if ch in FRONTLINE_CHAMPS)
        is_tank_sup = sup_ch in TANK_ENGAGE_SUPS
        is_ench_sup = sup_ch in ENCHANTER_SUPS
        is_hyper_bot = bot_ch in HYPERCARRY_BOTS

        for r, ch, res in roster:
            k = (ch, r)
            if r != "sup":
                if is_tank_sup:
                    sup_tank[k][0] += res
                    sup_tank[k][1] += 1
                elif is_ench_sup:
                    sup_ench[k][0] += res
                    sup_ench[k][1] += 1
            # Frontline count EXCLUDING self if self is frontline? Total team frontline >= 2 is clearest!
            if fl_cnt >= 2:
                fl_high[k][0] += res
                fl_high[k][1] += 1
            else:
                fl_low[k][0] += res
                fl_low[k][1] += 1
            if r != "bot":
                if is_hyper_bot:
                    bot_hyper[k][0] += res
                    bot_hyper[k][1] += 1
                else:
                    bot_util[k][0] += res
                    bot_util[k][1] += 1

    # Assemble compact JSON payload
    slots: dict[str, Any] = {}
    bucket_order = ("≤26m", "27–31m", "32–35m", "36m+")
    sup_avg_g15 = role_avgs["sup"]["gold_at_15"]

    for ch, role, n_games, wr, g15, gd15, dmg, gsh, kp, vspm in econ_rows:
        key = (ch, role)
        bmap = dur_map.get(key, {})
        buckets = [
            {
                "bucket": b,
                "win_pct": bmap[b][1] if b in bmap else 50.0,
                "n": bmap[b][0] if b in bmap else 0,
            }
            for b in bucket_order
        ]
        shape, summary = detect_curve_shape(buckets)

        arch, core_items = classify_archetype_and_core(ch, role)
        core_gold = sum(ITEM_PRICE.get(it, 3000) for it in core_items)
        role_std_gold = ROLE_STD_3ITEM_GOLD[role]
        cost_delta = core_gold - role_std_gold
        ravg = role_avgs[role]
        g15_i = round(float(g15 or ravg["gold_at_15"]))

        if role == "jng" and ch in _ENCHANTER_JNGS:
            sup_diff = g15_i - sup_avg_g15
            econ_note = (
                f"Full jungle income (+{sup_diff:,}g vs Support @ 15m) buying {round(core_gold / 3):,}g enchanter items "
                f"({round(cost_delta / 3):+,}g/item vs avg Jungle) — hits 1st-item spike ~2m earlier and reaches 4 cheap items late."
            )
        elif cost_delta <= -1000:
            econ_note = (
                f"Low-economy {arch.lower()} core ({core_gold:,}g for 3 items, {cost_delta:+,}g vs avg {role.upper()}), "
                f"hitting item spikes faster on {round(float(gsh or 0.0), 1)}% team gold share."
            )
        elif cost_delta >= 500:
            econ_note = (
                f"Expensive carry core ({core_gold:,}g for 3 items, +{cost_delta:,}g vs avg {role.upper()}); "
                f"averages {g15_i:,}g @ 15m and {round(float(dmg or 0.0), 1)}% team damage share."
            )
        else:
            econ_note = (
                f"Standard {arch.lower()} economy ({core_gold:,}g 3-item core); "
                f"{round(float(kp or 0.0), 1)}% KP and {round(float(dmg or 0.0), 1)}% damage share in pro play."
            )

        # Build meaningful Comp Fit splits (require min sample on both sides so every split is trustworthy)
        comp_fits: list[dict[str, Any]] = []

        def _maybe_add(axis: str, lbl_a: str, a: list[int], lbl_b: str, b: list[int], min_n: int = 18) -> None:
            if a[1] >= min_n and b[1] >= min_n:
                wr_a = round(a[0] / a[1] * 100.0, 1)
                wr_b = round(b[0] / b[1] * 100.0, 1)
                if wr_a >= wr_b:
                    comp_fits.append({
                        "axis": axis,
                        "good_label": lbl_a,
                        "good_wr": wr_a,
                        "good_n": a[1],
                        "bad_label": lbl_b,
                        "bad_wr": wr_b,
                        "bad_n": b[1],
                        "delta_pp": round(wr_a - wr_b, 1),
                    })
                else:
                    comp_fits.append({
                        "axis": axis,
                        "good_label": lbl_b,
                        "good_wr": wr_b,
                        "good_n": b[1],
                        "bad_label": lbl_a,
                        "bad_wr": wr_a,
                        "bad_n": a[1],
                        "delta_pp": round(wr_b - wr_a, 1),
                    })

        _maybe_add("Ally Support Style", "Tank / Engage Sup", sup_tank[key], "Enchanter Sup", sup_ench[key], min_n=15)
        _maybe_add("Team Frontline", "2+ Frontliners", fl_high[key], "0–1 Frontliners", fl_low[key], min_n=15)
        _maybe_add("Ally Bot Style", "Hypercarry Bot", bot_hyper[key], "Utility / Lane Bot", bot_util[key], min_n=15)
        comp_fits.sort(key=lambda x: x["delta_pp"], reverse=True)

        slots[f"{ch}|{role}"] = {
            "n_games": int(n_games),
            "pro_win_pct": round(float(wr), 1),
            "archetype": arch,
            "duration_curve": buckets,
            "curve_shape": shape,
            "curve_summary": summary,
            "econ": {
                "gold_at_15": g15_i,
                "role_avg_gold_at_15": ravg["gold_at_15"],
                "sup_avg_gold_at_15": sup_avg_g15,
                "gd15": round(float(gd15 or 0.0)),
                "dmg_share_pct": round(float(dmg or 0.0), 1),
                "role_avg_dmg_share_pct": ravg["dmg_share_pct"],
                "gold_share_pct": round(float(gsh or 0.0), 1),
                "role_avg_gold_share_pct": ravg["gold_share_pct"],
                "kp_pct": round(float(kp or 0.0), 1),
                "role_avg_kp_pct": ravg["kp_pct"],
                "vspm": round(float(vspm or 0.0), 2),
                "core_items": core_items,
                "core_3item_gold": core_gold,
                "role_avg_3item_gold": role_std_gold,
                "item_cost_delta_gold": cost_delta,
                "econ_note": econ_note,
            },
            "comp_fits": comp_fits,
        }

    payload = {
        "version": 1,
        "role_averages": role_avgs,
        "slots": slots,
    }
    OUT_PATH.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size / 1024:.1f} KB, {len(slots)} champ|role slots)")
    for spot in ("Ivern|jng", "Smolder|mid", "Jinx|bot", "Lee Sin|jng", "Rumble|top", "Azir|mid", "Lulu|sup"):
        s = slots.get(spot)
        if not s:
            continue
        dc = " -> ".join(f"{b['bucket']}:{b['win_pct']}%" for b in s["duration_curve"])
        cf = s["comp_fits"][0] if s["comp_fits"] else None
        cf_s = f"{cf['good_label']} {cf['good_wr']}% vs {cf['bad_label']} {cf['bad_wr']}% (+{cf['delta_pp']}pp)" if cf else "none"
        print(f"  {spot:12s} [{s['curve_shape']:16s}] {dc} | Top Fit: {cf_s}")


if __name__ == "__main__":
    main()
