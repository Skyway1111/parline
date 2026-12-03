"""Programmatic Data Visualizer backend — SlicerDicer flat dataset, dynamic champion cards & volatility."""

from __future__ import annotations

import functools
import urllib.request
from typing import Any

import numpy as np

from parline.physics.engine import MILESTONES
from parline.roles import ROLE_ORDER

BENCHMARKS: list[list[str]] = [
    ["Renekton", "Vi", "Orianna", "Kai'Sa", "Nautilus"],
    ["Gnar", "Xin Zhao", "Ahri", "Xayah", "Rell"],
    ["Aatrox", "Wukong", "Syndra", "Varus", "Leona"],
    ["Jax", "Lee Sin", "Taliyah", "Ezreal", "Thresh"],
]
FALLBACKS: list[str] = ["Camille", "Jarvan IV", "Viktor", "Sivir", "Braum"]

DRAFT_SHELLS: dict[str, dict[str, Any]] = {
    "frontline_hypercarry": {
        "label": "Frontline + Hypercarry",
        "short": "Ornn / Vi / Azir / Jinx / Rell",
        "comp": ["Ornn", "Vi", "Azir", "Jinx", "Rell"],
    },
    "standard_balanced": {
        "label": "Standard Balanced",
        "short": "Aatrox / Xin / Ahri / Xayah / Braum",
        "comp": ["Aatrox", "Xin Zhao", "Ahri", "Xayah", "Braum"],
    },
    "dual_enchanter": {
        "label": "Dual-Enchanter / Squishy",
        "short": "Gnar / Lee / Orianna / Ezreal / Lulu",
        "comp": ["Gnar", "Lee Sin", "Orianna", "Ezreal", "Lulu"],
    },
    "full_ad": {
        "label": "Full AD / No AP",
        "short": "Renekton / J4 / Jayce / Lucian / Pyke",
        "comp": ["Renekton", "Jarvan IV", "Jayce", "Lucian", "Pyke"],
    },
    "heavy_ap": {
        "label": "Heavy AP / Magic",
        "short": "Rumble / Nidalee / Syndra / Ziggs / Karma",
        "comp": ["Rumble", "Nidalee", "Syndra", "Ziggs", "Karma"],
    },
    "triple_tank": {
        "label": "Triple Tank / Beef",
        "short": "Ornn / Maokai / Galio / Sivir / Nautilus",
        "comp": ["Ornn", "Maokai", "Galio", "Sivir", "Nautilus"],
    },
    "dive_assassin": {
        "label": "Dive / Assassin",
        "short": "Camille / Nocturne / Akali / Kai'Sa / Leona",
        "comp": ["Camille", "Nocturne", "Akali", "Kai'Sa", "Leona"],
    },
    "poke_siege": {
        "label": "Poke / Siege",
        "short": "Jayce / Nidalee / Hwei / Varus / Karma",
        "comp": ["Jayce", "Nidalee", "Hwei", "Varus", "Karma"],
    },
}

_DATASET_CACHE: dict[int, dict[str, Any]] = {}


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def build_visualizer_dataset(store: Any) -> dict[str, Any]:
    """Build and cache the full SlicerDicer table across all played (champion, role) slots."""
    cache_key = id(store)
    if cache_key in _DATASET_CACHE:
        return _DATASET_CACHE[cache_key]

    eng = store.physics
    v2_slots = store.champ_v2_slots
    dir_rows = [
        r for r in store.champ_v2_directory
        if r.get("role") in ROLE_ORDER and r.get("champion") in eng.id_of
    ]

    # Top 15 meta opponents per role (for consistent volatility calculation)
    opps_by_role: dict[str, list[str]] = {r: [] for r in ROLE_ORDER}
    for r in ROLE_ORDER:
        role_rows = [row for row in dir_rows if row["role"] == r]
        role_rows.sort(key=lambda x: -(x.get("n_2026") or 0))
        opps_by_role[r] = [x["champion"] for x in role_rows[:15]]

    # 1) Batch-compute 15m/25m/30m/35m role & team gold par + even-gold win% for all rows
    b_bench, r_bench, row_ri = [], [], []
    for row in dir_rows:
        c = row["champion"]
        ri = ROLE_ORDER.index(row["role"])
        for comp in BENCHMARKS:
            rr = list(comp)
            if rr[ri] == c:
                rr[ri] = FALLBACKS[ri]
            bb = list(rr)
            bb[ri] = c
            b_bench.append(bb)
            r_bench.append(rr)
            row_ri.append(ri)

    n_rows = len(dir_rows)
    n_b = len(BENCHMARKS)
    ib, ir = eng._encode_batch(b_bench, r_bench)
    z0 = np.zeros(len(b_bench), dtype=np.float64)

    even_by_m: dict[int, np.ndarray] = {}
    tpar_by_m: dict[int, np.ndarray] = {}
    rpar_by_m: dict[int, np.ndarray] = {}
    # Solve role gold par per role slice so vectorization stays exact
    ri_arr = np.array(row_ri, dtype=np.int32)
    for m in (15, 25, 30, 35):
        lm, _ = eng.simulate_5v5_win_logit(ib, ir, m, z0)
        even_by_m[m] = (_sigmoid(lm) * 100.0).reshape(n_rows, n_b).mean(axis=1)
        tpar_by_m[m] = eng.solve_gold_par(ib, ir, m, n_iters=8).reshape(n_rows, n_b).mean(axis=1)
        rp_flat = np.zeros(len(b_bench), dtype=np.float64)
        for ri in range(5):
            mask = ri_arr == ri
            if np.any(mask):
                rp_flat[mask] = eng.solve_role_gold_par(ib[mask], ir[mask], ri, m, n_iters=8)
        rpar_by_m[m] = rp_flat.reshape(n_rows, n_b).mean(axis=1)

    # 2) Batch-compute Draft Volatility (8 pro shells x top-15 role opponents, 25m Role Par)
    shell_items = list(DRAFT_SHELLS.items())
    vol_stats: list[dict[str, Any]] = [{} for _ in range(n_rows)]
    for ri, role in enumerate(ROLE_ORDER):
        role_indices = [idx for idx, r in enumerate(dir_rows) if r["role"] == role]
        if not role_indices:
            continue
        opps = opps_by_role[role]
        vb, vr, vmeta = [], [], []
        for idx in role_indices:
            c = dir_rows[idx]["champion"]
            for s_id, s_info in shell_items:
                comp = s_info["comp"]
                for opp in opps:
                    if opp == c:
                        continue
                    bb = list(comp)
                    rr = list(comp)
                    bb[ri] = c
                    rr[ri] = opp
                    vb.append(bb)
                    vr.append(rr)
                    vmeta.append((idx, s_info["label"], opp))
        if not vb:
            continue
        ivb, ivr = eng._encode_batch(vb, vr)
        vpars = eng.solve_role_gold_par(ivb, ivr, ri, 25, n_iters=7)
        # Aggregate per row index
        buckets: dict[int, list[tuple[float, str, str]]] = {}
        for k_i, (idx, s_lbl, opp) in enumerate(vmeta):
            buckets.setdefault(idx, []).append((float(vpars[k_i]), s_lbl, opp))
        for idx, entries in buckets.items():
            best_p, best_s, best_o = min(entries, key=lambda t: t[0])
            worst_p, worst_s, worst_o = max(entries, key=lambda t: t[0])
            by_shell: dict[str, list[float]] = {}
            for p_val, s_lbl, _ in entries:
                by_shell.setdefault(s_lbl, []).append(p_val)
            s_means = sorted((float(np.mean(vs)), sl) for sl, vs in by_shell.items())
            vol_stats[idx] = {
                "ideal_role_par_25m": round(best_p, 0),
                "worst_role_par_25m": round(worst_p, 0),
                "volatility_spread_g": round(worst_p - best_p, 0),
                "comp_swing_g": round(s_means[-1][0] - s_means[0][0], 0) if len(s_means) >= 2 else 0.0,
                "ideal_spot": f"{best_s} vs {best_o}",
                "worst_spot": f"{worst_s} vs {worst_o}",
                "best_shell": s_means[0][1] if s_means else "",
                "worst_shell": s_means[-1][1] if s_means else "",
            }

    # 3) Assemble clean unified table rows
    out_rows: list[dict[str, Any]] = []
    for i, row in enumerate(dir_rows):
        c = row["champion"]
        role = row["role"]
        ri = ROLE_ORDER.index(role)
        cid = eng.id_of[c]
        kp = eng.get_kit_profile(c, role)
        slot_v2 = v2_slots.get(f"{c}|{role}") or {}
        p26 = slot_v2.get("pro_2026") or {}
        pall = slot_v2.get("pro_all") or {}
        e15 = round(float(even_by_m[15][i]), 1)
        e25 = round(float(even_by_m[25][i]), 1)
        e30 = round(float(even_by_m[30][i]), 1)
        e35 = round(float(even_by_m[35][i]), 1)
        slope = round(e35 - e15, 1)
        if slope >= 1.8:
            cshape = "Late-Game Scaler"
        elif slope <= -1.8:
            cshape = "Early-Game Tempo"
        elif e30 > e15 + 1.0 and e30 > e35 + 0.8:
            cshape = "Mid-Game Spike"
        else:
            cshape = "Balanced Curve"

        vs = vol_stats[i]
        out_rows.append({
            "champion": c,
            "role": role,
            "archetype": kp["archetype"],
            "meta_tag": row.get("meta_tag") or "Standard",
            "curve_shape": cshape,
            "is_primary": bool(row.get("is_primary", False)),
            "is_frontliner": bool(kp["is_frontliner"]),
            "is_enchanter": bool(kp["is_enchanter"]),
            # Physics par & win%
            "role_par_15m": round(float(rpar_by_m[15][i]), 0),
            "role_par_25m": round(float(rpar_by_m[25][i]), 0),
            "role_par_30m": round(float(rpar_by_m[30][i]), 0),
            "role_par_35m": round(float(rpar_by_m[35][i]), 0),
            "team_par_25m": round(float(tpar_by_m[25][i]), 0),
            "team_par_35m": round(float(tpar_by_m[35][i]), 0),
            "even_15m": e15,
            "even_25m": e25,
            "even_30m": e30,
            "even_35m": e35,
            "scaling_slope": slope,
            # Volatility
            "ideal_role_par_25m": vs.get("ideal_role_par_25m", round(float(rpar_by_m[25][i]), 0)),
            "worst_role_par_25m": vs.get("worst_role_par_25m", round(float(rpar_by_m[25][i]), 0)),
            "volatility_spread_g": vs.get("volatility_spread_g", 0.0),
            "comp_swing_g": vs.get("comp_swing_g", 0.0),
            "ideal_spot": vs.get("ideal_spot", ""),
            "worst_spot": vs.get("worst_spot", ""),
            # Kit economy & geometry
            "item_cost": kp["item_cost"],
            "attack_range": kp["attack_range"],
            "combat_range": kp["combat_range"],
            "gold_elasticity": kp["gold_elasticity"],
            "aoe_cc_sec": kp["aoe_cc_sec"],
            "mobility_score": kp["mobility_score"],
            "tank_shred_ratio": kp["tank_shred_ratio"],
            "ally_shield_heal_10s": kp["ally_shield_heal_10s"],
            # Pro empirical
            "n_2026": int(row.get("n_2026") or 0),
            "bans_2026": int(row.get("bans_2026_t1") or 0),
            "n_all": int(pall.get("n") or row.get("n_all") or 0),
            "deconf_wr_26": p26.get("deconf_wr_pp"),
            "deconf_wr_all": pall.get("deconf_wr_pp"),
            "late_wr_26": p26.get("late_wr_pp"),
            "late_wr_all": pall.get("late_wr_pp"),
            "gd15_26": p26.get("deconf_gd15"),
            "gd15_all": pall.get("deconf_gd15"),
        })

    payload = {
        "rows": out_rows,
        "shells": [
            {"id": sid, "label": info["label"], "short": info["short"], "comp": info["comp"]}
            for sid, info in DRAFT_SHELLS.items()
        ],
        "archetypes": sorted({r["archetype"] for r in out_rows}),
        "meta_tags": sorted({r["meta_tag"] for r in out_rows}),
        "roles": list(ROLE_ORDER),
    }
    _DATASET_CACHE[cache_key] = payload
    return payload


def build_champion_card_data(
    store: Any,
    champion: str,
    role: str,
    *,
    shell_id: str = "frontline_hypercarry",
    min_picks: int = 20,
    exclude: list[str] | None = None,
    custom_opponents: list[str] | None = None,
) -> dict[str, Any]:
    """Compute dynamic Champion Infographic Card + 2026 Pro Matchups Parity Table in <40ms."""
    eng = store.physics
    if champion not in eng.id_of:
        raise ValueError(f"Unknown champion: {champion}")
    role = role if role in ROLE_ORDER else store.primary_role(champion)
    ri = ROLE_ORDER.index(role)
    excl = set(exclude or [])
    excl.add(champion)

    dossier = store.champion_dossier(champion, role)
    shell_info = DRAFT_SHELLS.get(shell_id) or DRAFT_SHELLS["frontline_hypercarry"]
    shell_comp = list(shell_info["comp"])

    # Gather role opponent pool from 2026 directory
    role_rows = [
        r for r in store.champ_v2_directory
        if r.get("role") == role and r.get("champion") in eng.id_of and r.get("champion") not in excl
    ]
    role_rows.sort(key=lambda r: -(r.get("n_2026") or 0))
    n26_map = {r["champion"]: int(r.get("n_2026") or 0) for r in role_rows}

    if custom_opponents:
        opps = [o for o in custom_opponents if o in eng.id_of and o != champion]
    else:
        opps = [r["champion"] for r in role_rows if (r.get("n_2026") or 0) >= min_picks][:24]
        if len(opps) < 8:
            opps = [r["champion"] for r in role_rows][:18]

    # 1) Matchup parity table inside selected comp shell (4v4 mirrored)
    matchup_rows: list[dict[str, Any]] = []
    if opps:
        mb, mr = [], []
        for opp in opps:
            bb = list(shell_comp)
            rr = list(shell_comp)
            bb[ri] = champion
            rr[ri] = opp
            mb.append(bb)
            mr.append(rr)
        imb, imr = eng._encode_batch(mb, mr)
        z0 = np.zeros(len(opps), dtype=np.float64)
        wp15 = _sigmoid(eng.simulate_5v5_win_logit(imb, imr, 15, z0)[0]) * 100.0
        wp25 = _sigmoid(eng.simulate_5v5_win_logit(imb, imr, 25, z0)[0]) * 100.0
        wp30 = _sigmoid(eng.simulate_5v5_win_logit(imb, imr, 30, z0)[0]) * 100.0
        rpar25 = eng.solve_role_gold_par(imb, imr, ri, 25, n_iters=8)
        tpar25 = eng.solve_gold_par(imb, imr, 25, n_iters=8)
        gd15_mat, _ = eng.evaluate_lanes_1v1(imb, imr)
        for idx, opp in enumerate(opps):
            matchup_rows.append({
                "opponent": opp,
                "archetype": eng.archetype_of.get(opp, ""),
                "n_2026": n26_map.get(opp, 0),
                "wp_15m": round(float(wp15[idx]), 1),
                "wp_25m": round(float(wp25[idx]), 1),
                "wp_30m": round(float(wp30[idx]), 1),
                "role_par_25m": round(float(rpar25[idx]), 0),
                "team_par_25m": round(float(tpar25[idx]), 0),
                "gd15": round(float(gd15_mat[idx, ri]), 0),
            })
        matchup_rows.sort(key=lambda x: -x["wp_30m"])

    # Assign balanced ideal / avg / tough tiers for companion table
    n_m = len(matchup_rows)
    for idx, row in enumerate(matchup_rows):
        if idx < max(1, n_m // 3):
            row["tier"] = "ideal"
        elif idx >= n_m - max(1, n_m // 3):
            row["tier"] = "tough"
        else:
            row["tier"] = "avg"

    # 2) Find dynamic Ideal Spot & Worst/Trap Spot across all 8 shells x diverse role opponents
    # Include both top-8 most-picked AND lowest/highest par opponents (n_2026 >= 10) so extremes are represented!
    scan_set: list[str] = [r["champion"] for r in role_rows[:8]]
    pool_10 = [r for r in role_rows if (r.get("n_2026") or 0) >= 10]
    if pool_10:
        pool_by_even = sorted(pool_10, key=lambda r: float(r.get("even25") or 50.0))
        for extra in pool_by_even[:3] + pool_by_even[-3:]:
            if extra["champion"] not in scan_set:
                scan_set.append(extra["champion"])
    scan_opps = scan_set[:14] or [FALLBACKS[ri]]
    sb, sr, smeta = [], [], []
    for sid, sinfo in DRAFT_SHELLS.items():
        for opp in scan_opps:
            bb = list(sinfo["comp"])
            rr = list(sinfo["comp"])
            bb[ri] = champion
            rr[ri] = opp
            sb.append(bb)
            sr.append(rr)
            smeta.append((sinfo["label"], sinfo["short"], opp))
    isb, isr = eng._encode_batch(sb, sr)
    sp25 = eng.solve_role_gold_par(isb, isr, ri, 25, n_iters=7)
    best_idx = int(np.argmin(sp25))
    worst_idx = int(np.argmax(sp25))

    # Full 10m..40m curves for Ideal & Trap spots
    pair_b = [sb[best_idx], sb[worst_idx]]
    pair_r = [sr[best_idx], sr[worst_idx]]
    ipb, ipr = eng._encode_batch(pair_b, pair_r)
    zp = np.zeros(2, dtype=np.float64)
    ideal_curve, trap_curve = [], []
    for m in MILESTONES:
        lm, _ = eng.simulate_5v5_win_logit(ipb, ipr, m, zp)
        wps = _sigmoid(lm) * 100.0
        tp = eng.solve_gold_par(ipb, ipr, m, n_iters=9)
        rp = eng.solve_role_gold_par(ipb, ipr, ri, m, n_iters=9)
        ideal_curve.append({
            "minute": m,
            "even_win_pct": round(float(wps[0]), 1),
            "team_par": round(float(tp[0]), 0),
            "role_par": round(float(rp[0]), 0),
        })
        trap_curve.append({
            "minute": m,
            "even_win_pct": round(float(wps[1]), 1),
            "team_par": round(float(tp[1]), 0),
            "role_par": round(float(rp[1]), 0),
        })

    avg_curve = [
        {
            "minute": pt["minute"],
            "even_win_pct": pt["even_win_pct"],
            "team_par": pt["par_gold"],
            "role_par": pt["role_par_gold"],
        }
        for pt in dossier["scaling_curve"]
    ]

    return {
        "champion": champion,
        "role": role,
        "curve_shape": dossier["curve_shape"],
        "kit_profile": dossier["kit_profile"],
        "shell": {"id": shell_id, "label": shell_info["label"], "short": shell_info["short"]},
        "avg_curve": avg_curve,
        "ideal_curve": ideal_curve,
        "trap_curve": trap_curve,
        "ideal_spot_label": f"{smeta[best_idx][0]} vs {smeta[best_idx][2]}",
        "trap_spot_label": f"{smeta[worst_idx][0]} vs {smeta[worst_idx][2]}",
        "best_synergies": dossier["best_synergies"][:6],
        "worst_synergies": dossier["worst_synergies"][:6],
        "matchups": matchup_rows,
    }


@functools.lru_cache(maxsize=512)
def fetch_ddragon_image(url: str) -> tuple[bytes, str]:
    """Strictly allowlisted same-origin proxy for Riot DDragon images so client PNG export never taints Canvas."""
    if not url.startswith("https://ddragon.leagueoflegends.com/"):
        raise ValueError("Only ddragon.leagueoflegends.com URLs are allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "Parline/1.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        ctype = resp.headers.get("Content-Type", "image/png")
        return resp.read(), ctype
