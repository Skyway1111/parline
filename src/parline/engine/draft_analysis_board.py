"""Multi-PV Pro Draft Analysis Board powered by PurePhysicsEngine v2.

Vectorized across the entire search beam at each ply so Multi-PV pick search, ban threat analysis,
and 10-pick pro draft audits all execute in ~50-150ms.
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from parline.physics import PurePhysicsEngine
from parline.roles import ROLE_ORDER

ROLE_IDX = {r: i for i, r in enumerate(ROLE_ORDER)}

PRO_DRAFT_ORDER: list[tuple[int, str, str, str]] = [
    (1, "blue", "ban", "BB1"),
    (2, "red", "ban", "RB1"),
    (3, "blue", "ban", "BB2"),
    (4, "red", "ban", "RB2"),
    (5, "blue", "ban", "BB3"),
    (6, "red", "ban", "RB3"),
    (7, "blue", "pick", "B1"),
    (8, "red", "pick", "R1"),
    (9, "red", "pick", "R2"),
    (10, "blue", "pick", "B2"),
    (11, "blue", "pick", "B3"),
    (12, "red", "pick", "R3"),
    (13, "red", "ban", "RB4"),
    (14, "blue", "ban", "BB4"),
    (15, "red", "ban", "RB5"),
    (16, "blue", "ban", "BB5"),
    (17, "red", "pick", "R4"),
    (18, "blue", "pick", "B4"),
    (19, "blue", "pick", "B5"),
    (20, "red", "pick", "R5"),
]

_BENCHMARK_ANCHORS: list[list[str]] = [
    ["Renekton", "Vi", "Orianna", "Kai'Sa", "Nautilus"],
    ["Gnar", "Xin Zhao", "Ahri", "Xayah", "Rell"],
    ["Aatrox", "Wukong", "Syndra", "Varus", "Leona"],
    ["Jax", "Lee Sin", "Taliyah", "Ezreal", "Thresh"],
]
_ANCHOR_FALLBACKS: list[list[str]] = [
    ["Camille", "Sion", "Ambessa", "Rumble", "K'Sante"],
    ["Jarvan IV", "Sejuani", "Maokai", "Skarner", "Poppy"],
    ["Viktor", "Azir", "Ryze", "Corki", "Hwei"],
    ["Sivir", "Caitlyn", "Ashe", "Lucian", "Jinx"],
    ["Braum", "Alistar", "Lulu", "Karma", "Bard"],
]


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


class DraftAnalysisBoard:
    """Fast vectorized chess-style analysis board over PurePhysicsEngine v2."""

    def __init__(
        self,
        physics: PurePhysicsEngine,
        role_pools: dict[str, list[str]],
        deep_role_pools: dict[str, list[str]] | None = None,
    ):
        self.physics = physics
        self.role_pools = {
            r: [c for c in role_pools.get(r, []) if c in physics.id_of]
            for r in ROLE_ORDER
        }
        self.deep_role_pools = {
            r: [c for c in (deep_role_pools or role_pools).get(r, []) if c in physics.id_of]
            for r in ROLE_ORDER
        }

    def legal_candidates(
        self,
        role: str,
        unavailable: set[str],
        *,
        limit: int = 16,
        deep_bag: bool = False,
    ) -> list[str]:
        src = self.deep_role_pools[role] if deep_bag else self.role_pools[role]
        out = [c for c in src if c not in unavailable][:limit]
        if len(out) < min(limit, 6):
            for c in self.deep_role_pools[role]:
                if c not in unavailable and c not in out:
                    out.append(c)
                    if len(out) >= limit:
                        break
        return out

    def _fill_partial(
        self,
        blue: dict[str, str],
        red: dict[str, str],
        unavailable: set[str],
        anchor_idx: int,
    ) -> tuple[list[str], list[str]]:
        used = set(unavailable) | set(blue.values()) | set(red.values())
        anchor_b = _BENCHMARK_ANCHORS[anchor_idx % len(_BENCHMARK_ANCHORS)]
        anchor_r = _BENCHMARK_ANCHORS[(anchor_idx + 1) % len(_BENCHMARK_ANCHORS)]
        b_out: list[str] = []
        r_out: list[str] = []
        for ri, r in enumerate(ROLE_ORDER):
            if r in blue:
                b_out.append(blue[r])
            else:
                pick = anchor_b[ri]
                if pick in used or pick not in self.physics.id_of:
                    pick = next(
                        (c for c in _ANCHOR_FALLBACKS[ri] + self.role_pools[r] if c not in used and c in self.physics.id_of),
                        self.physics.champions[0],
                    )
                used.add(pick)
                b_out.append(pick)
        for ri, r in enumerate(ROLE_ORDER):
            if r in red:
                r_out.append(red[r])
            else:
                pick = anchor_r[ri]
                if pick in used or pick not in self.physics.id_of:
                    pick = next(
                        (c for c in _ANCHOR_FALLBACKS[ri] + self.role_pools[r] if c not in used and c in self.physics.id_of),
                        self.physics.champions[1],
                    )
                used.add(pick)
                r_out.append(pick)
        return b_out, r_out

    def _batch_wp_only(
        self,
        states: Sequence[tuple[dict[str, str], dict[str, str], set[str]]],
        *,
        n_anchors: int = 2,
    ) -> np.ndarray:
        """Ultra-fast vectorized Blue Win% over partial/complete states (no par bisection)."""
        n = len(states)
        if n == 0:
            return np.zeros(0, dtype=np.float64)
        all_complete = all(len(b) == 5 and len(r) == 5 for b, r, _ in states)
        k = 1 if all_complete else max(1, min(4, n_anchors))
        b_rows: list[list[str]] = []
        r_rows: list[list[str]] = []
        for b, r, unavail in states:
            if len(b) == 5 and len(r) == 5:
                rb = [b[role] for role in ROLE_ORDER]
                rr = [r[role] for role in ROLE_ORDER]
                for _ in range(k):
                    b_rows.append(rb)
                    r_rows.append(rr)
            else:
                for a in range(k):
                    rb, rr = self._fill_partial(b, r, unavail, a)
                    b_rows.append(rb)
                    r_rows.append(rr)
        wp = self.physics.batch_predict(b_rows, r_rows, compute_par=False)["blue_win_pct"]
        return wp.reshape(n, k).mean(axis=1)

    def evaluate_states_full(
        self,
        states: Sequence[tuple[dict[str, str], dict[str, str], set[str]]],
        *,
        n_anchors: int = 4,
    ) -> dict[str, np.ndarray]:
        """Full evaluation (Win%, Even25/35, Par25/35, ExpGD15/25) in ONE vectorized call."""
        n = len(states)
        if n == 0:
            z = np.zeros(0, dtype=np.float64)
            return {"blue_win_pct": z, "even25": z, "even35": z, "par25": z, "par35": z, "exp_gd15": z, "exp_gd25": z}
        all_complete = all(len(b) == 5 and len(r) == 5 for b, r, _ in states)
        k = 1 if all_complete else max(1, min(4, n_anchors))
        b_rows: list[list[str]] = []
        r_rows: list[list[str]] = []
        for b, r, unavail in states:
            if len(b) == 5 and len(r) == 5:
                rb = [b[role] for role in ROLE_ORDER]
                rr = [r[role] for role in ROLE_ORDER]
                for _ in range(k):
                    b_rows.append(rb)
                    r_rows.append(rr)
            else:
                for a in range(k):
                    rb, rr = self._fill_partial(b, r, unavail, a)
                    b_rows.append(rb)
                    r_rows.append(rr)

        res = self.physics.batch_predict(b_rows, r_rows, compute_par=True)
        ib, ir = self.physics._encode_batch(b_rows, r_rows)
        z0 = np.zeros(len(b_rows), dtype=np.float64)
        e25 = _sigmoid(self.physics.simulate_5v5_win_logit(ib, ir, 25, z0)[0]) * 100.0
        e35 = _sigmoid(self.physics.simulate_5v5_win_logit(ib, ir, 35, z0)[0]) * 100.0
        p35 = self.physics.solve_gold_par(ib, ir, 35, n_iters=6)

        def _mean_k(arr: np.ndarray) -> np.ndarray:
            return arr.reshape(n, k).mean(axis=1)

        return {
            "blue_win_pct": _mean_k(res["blue_win_pct"]),
            "even25": _mean_k(e25),
            "even35": _mean_k(e35),
            "par25": _mean_k(res["par25"]),
            "par35": _mean_k(p35),
            "exp_gd15": _mean_k(res["exp_gd15"]),
            "exp_gd25": _mean_k(res["exp_gd25"]),
        }

    def _remaining_pick_sequence(self, blue: dict[str, str], red: dict[str, str], side_to_move: str) -> list[str]:
        b_rem = 5 - len(blue)
        r_rem = 5 - len(red)
        if b_rem <= 0 and r_rem <= 0:
            return []
        std_picks = ["blue", "red", "red", "blue", "blue", "red", "red", "blue", "blue", "red"]
        total_picked = len(blue) + len(red)
        if total_picked < 10:
            suffix = std_picks[total_picked:]
            if suffix and suffix[0] == side_to_move and suffix.count("blue") == b_rem and suffix.count("red") == r_rem:
                return suffix
        seq: list[str] = []
        cur = side_to_move
        br, rr = b_rem, r_rem
        while br > 0 or rr > 0:
            if cur == "blue":
                if br > 0:
                    seq.append("blue")
                    br -= 1
                cur = "red"
            else:
                if rr > 0:
                    seq.append("red")
                    rr -= 1
                cur = "blue"
        return seq

    def _fast_pick_pool(
        self,
        side: str,
        blue: dict[str, str],
        red: dict[str, str],
        unavailable: set[str],
        *,
        role_filter: str | None = None,
        per_role: int = 12,
        deep_bag: bool = False,
    ) -> list[tuple[str, str]]:
        own = blue if side == "blue" else red
        open_roles = [r for r in ROLE_ORDER if r not in own]
        if role_filter and role_filter in open_roles:
            open_roles = [role_filter]
        cands: list[tuple[str, str]] = []
        for r in open_roles:
            for ch in self.legal_candidates(r, unavailable, limit=per_role, deep_bag=deep_bag):
                cands.append((ch, r))
        return cands

    def _tactical_tags(
        self,
        side: str,
        champ: str,
        blue: dict[str, str],
        red: dict[str, str],
        delta_pp: float,
        par35: float,
        lane_gd15: float | None,
    ) -> list[str]:
        tags: list[str] = []
        cid = self.physics.id_of[champ]
        side_par35 = par35 if side == "blue" else -par35
        if lane_gd15 is not None:
            side_gd = lane_gd15 if side == "blue" else -lane_gd15
            if side_gd >= 150:
                tags.append(f"Wins Lane +{int(round(side_gd))}g")
            elif side_gd <= -160:
                tags.append(f"Concedes {int(round(side_gd))}g")
        if side_par35 <= -400:
            tags.append(f"Outscales ({int(round(-side_par35))}g Par)")
        elif side_par35 >= 450:
            tags.append("Tempo Clock")
        if self.physics.is_frontliner[cid] > 0.5:
            ally = blue if side == "blue" else red
            if not any(self.physics.is_frontliner[self.physics.id_of[c]] > 0.5 for c in ally.values()):
                tags.append("Fixes Frontline")
        if float(self.physics.attr["tank_shred_ratio"][cid]) >= 0.42:
            opp = red if side == "blue" else blue
            if sum(1 for c in opp.values() if self.physics.is_frontliner[self.physics.id_of[c]] > 0.5) >= 2:
                tags.append("Shreds Frontline")
        if float(self.physics.defensive_tools[cid]) >= 0.8:
            tags.append("Anti-Dive")
        if delta_pp >= 1.0 and len(tags) < 2:
            tags.append("High Impact")
        return tags[:3]

    def analyze_position(
        self,
        *,
        blue: dict[str, str],
        red: dict[str, str],
        bans: Sequence[str] = (),
        fearless_locked: Sequence[str] = (),
        side_to_move: str | None = None,
        action_kind: str = "pick",
        role_filter: str | None = None,
        top_k: int = 5,
        depth: int = 3,
    ) -> dict[str, Any]:
        """Chess-analysis-board evaluation of ANY partial or complete pro draft position."""
        clean_blue = {r: c for r, c in blue.items() if r in ROLE_IDX and c in self.physics.id_of}
        clean_red = {r: c for r, c in red.items() if r in ROLE_IDX and c in self.physics.id_of}
        unavail = set(clean_blue.values()) | set(clean_red.values()) | set(bans) | set(fearless_locked)
        deep_bag = len(fearless_locked) >= 20

        if side_to_move not in ("blue", "red"):
            total_picked = len(clean_blue) + len(clean_red)
            std_picks = ["blue", "red", "red", "blue", "blue", "red", "red", "blue", "blue", "red"]
            side_to_move = std_picks[total_picked] if total_picked < 10 else "blue"

        cur_ev = self.evaluate_states_full([(clean_blue, clean_red, unavail)], n_anchors=3)
        cur_blue_wp = float(cur_ev["blue_win_pct"][0])
        cur_even25 = float(cur_ev["even25"][0])
        cur_even35 = float(cur_ev["even35"][0])
        cur_par25 = float(cur_ev["par25"][0])
        cur_par35 = float(cur_ev["par35"][0])
        cur_exp15 = float(cur_ev["exp_gd15"][0])
        cur_exp25 = float(cur_ev["exp_gd25"][0])

        is_complete = len(clean_blue) == 5 and len(clean_red) == 5
        lines: list[dict[str, Any]] = []

        if not is_complete:
            if action_kind == "ban":
                # Vectorized ban threat analysis across all open opponent roles in ONE batch!
                opp_side = "red" if side_to_move == "blue" else "blue"
                opp_open = [r for r in ROLE_ORDER if r not in (clean_blue if opp_side == "blue" else clean_red)]
                if role_filter and role_filter in opp_open:
                    opp_open = [role_filter]

                ban_cands: list[tuple[str, str]] = []
                ban_states: list[tuple[dict[str, str], dict[str, str], set[str]]] = []
                for r in opp_open:
                    for ch in self.legal_candidates(r, unavail, limit=14, deep_bag=deep_bag):
                        nb, nr = dict(clean_blue), dict(clean_red)
                        if opp_side == "blue":
                            nb[r] = ch
                        else:
                            nr[r] = ch
                        ban_cands.append((ch, r))
                        ban_states.append((nb, nr, unavail | {ch}))

                if ban_states:
                    wps_all = self._batch_wp_only(ban_states, n_anchors=2)
                    by_role: dict[str, list[tuple[int, str, float, float]]] = {}
                    for idx, (ch, r) in enumerate(ban_cands):
                        bwp = float(wps_all[idx])
                        opp_wp = bwp if opp_side == "blue" else (100.0 - bwp)
                        by_role.setdefault(r, []).append((idx, ch, opp_wp, bwp))

                    cur_opp_wp = cur_blue_wp if opp_side == "blue" else (100.0 - cur_blue_wp)
                    threat_rows: list[dict[str, Any]] = []
                    for r, items in by_role.items():
                        items.sort(key=lambda x: -x[2])
                        for rk in range(min(3, len(items) - 1)):
                            idx_i, ch, opp_wp, _ = items[rk]
                            _, alt_ch, alt_opp_wp, alt_bwp = items[rk + 1]
                            choke = max(0.0, opp_wp - alt_opp_wp)
                            gain_over_cur = opp_wp - cur_opp_wp
                            priority = gain_over_cur + 0.9 * choke
                            threat_rows.append({
                                "state_idx": idx_i,
                                "kind": "ban",
                                "side": side_to_move,
                                "champion": ch,
                                "role": r,
                                "blue_win_pct": round(alt_bwp, 1),
                                "delta_pp": round(max(choke, gain_over_cur), 2),
                                "priority": priority,
                                "pv": [
                                    {"side": side_to_move, "kind": "ban", "champion": ch, "role": r},
                                    {"side": opp_side, "kind": "pick", "champion": alt_ch, "role": r},
                                ],
                                "tags": [
                                    f"Denies {opp_side.title()} {r.upper()}",
                                    f"+{choke:.1f}pp over {alt_ch}",
                                ],
                            })
                    seen_b: dict[str, dict[str, Any]] = {}
                    for row in sorted(threat_rows, key=lambda x: -x["priority"]):
                        if row["champion"] not in seen_b:
                            seen_b[row["champion"]] = row
                    top_bans = list(seen_b.values())[:top_k]
                    if top_bans:
                        top_st = [ban_states[x["state_idx"]] for x in top_bans]
                        top_ev = self.evaluate_states_full(top_st, n_anchors=3)
                        for k, ln in enumerate(top_bans):
                            ln["par25"] = round(float(top_ev["par25"][k]), 0)
                            ln["par35"] = round(float(top_ev["par35"][k]), 0)
                            ln["exp_gd15"] = round(float(top_ev["exp_gd15"][k]), 0)
                            ln.pop("state_idx", None)
                            ln.pop("priority", None)
                        lines = top_bans
            else:
                # Vectorized Multi-PV beam search across remaining plies!
                rem_seq = self._remaining_pick_sequence(clean_blue, clean_red, side_to_move)
                search_plies = min(len(rem_seq), max(1, min(4, depth)))

                stage1_cands = self._fast_pick_pool(
                    side_to_move,
                    clean_blue,
                    clean_red,
                    unavail,
                    role_filter=role_filter,
                    per_role=16 if role_filter else 12,
                    deep_bag=deep_bag,
                )
                if stage1_cands:
                    st1 = []
                    for ch, r in stage1_cands:
                        nb, nr = dict(clean_blue), dict(clean_red)
                        if side_to_move == "blue":
                            nb[r] = ch
                        else:
                            nr[r] = ch
                        st1.append((nb, nr, unavail | {ch}))

                    wps1 = self._batch_wp_only(st1, n_anchors=1)
                    ord1 = np.argsort(-wps1 if side_to_move == "blue" else wps1)
                    beam_n = min(max(top_k + 2, 7), len(ord1))

                    # Beam of active root branches: each holds (root_ch, root_r, cur_b, cur_r, cur_u, pv_moves)
                    branches: list[dict[str, Any]] = []
                    for root_i in ord1[:beam_n]:
                        ch0, r0 = stage1_cands[int(root_i)]
                        nb0, nr0, un0 = st1[int(root_i)]
                        branches.append({
                            "root_ch": ch0,
                            "root_r": r0,
                            "b": nb0,
                            "r": nr0,
                            "u": un0,
                            "pv": [{"side": side_to_move, "kind": "pick", "champion": ch0, "role": r0}],
                        })

                    # Advance ALL beam branches simultaneously in ONE vectorized call per ply!
                    for step_k in range(1, search_plies):
                        nxt_side = rem_seq[step_k]
                        step_states: list[tuple[dict[str, str], dict[str, str], set[str]]] = []
                        step_meta: list[tuple[int, str, str]] = []  # (branch_idx, ch, role)
                        for bi, br in enumerate(branches):
                            is_final = (len(br["b"]) + len(br["r"]) == 9)
                            cands_k = self._fast_pick_pool(
                                nxt_side,
                                br["b"],
                                br["r"],
                                br["u"],
                                per_role=14 if is_final else 8,
                                deep_bag=deep_bag,
                            )
                            for ch, role in cands_k:
                                nb, nr = dict(br["b"]), dict(br["r"])
                                if nxt_side == "blue":
                                    nb[role] = ch
                                else:
                                    nr[role] = ch
                                step_states.append((nb, nr, br["u"] | {ch}))
                                step_meta.append((bi, ch, role))

                        if not step_states:
                            break
                        step_wps = self._batch_wp_only(step_states, n_anchors=1)
                        best_for_br: dict[int, tuple[float, int, str, str]] = {}
                        for si, (bi, ch, role) in enumerate(step_meta):
                            wp = float(step_wps[si])
                            prev = best_for_br.get(bi)
                            if prev is None or (wp > prev[0] if nxt_side == "blue" else wp < prev[0]):
                                best_for_br[bi] = (wp, si, ch, role)

                        for bi, br in enumerate(branches):
                            pick_info = best_for_br.get(bi)
                            if pick_info is None:
                                continue
                            _, si, ch, role = pick_info
                            nb, nr, nu = step_states[si]
                            br["b"], br["r"], br["u"] = nb, nr, nu
                            br["pv"].append({"side": nxt_side, "kind": "pick", "champion": ch, "role": role})

                    # Evaluate ALL final beam leaves in ONE full vectorized call!
                    leaf_states = [(br["b"], br["r"], br["u"]) for br in branches]
                    leaf_ev = self.evaluate_states_full(leaf_states, n_anchors=2)

                    # Compute 1v1 lane GD@15 for branches whose enemy role counterpart is already revealed
                    opp_map = clean_red if side_to_move == "blue" else clean_blue
                    lane_gd_by_br: dict[int, float] = {}
                    lane_b_rows, lane_r_rows, lane_br_ids = [], [], []
                    for bi, br in enumerate(branches):
                        if br["root_r"] in opp_map:
                            nb0, nr0 = dict(clean_blue), dict(clean_red)
                            if side_to_move == "blue":
                                nb0[br["root_r"]] = br["root_ch"]
                            else:
                                nr0[br["root_r"]] = br["root_ch"]
                            fb, fr = self._fill_partial(nb0, nr0, unavail | {br["root_ch"]}, 0)
                            lane_b_rows.append(fb)
                            lane_r_rows.append(fr)
                            lane_br_ids.append((bi, ROLE_IDX[br["root_r"]]))
                    if lane_b_rows:
                        ib_l, ir_l = self.physics._encode_batch(lane_b_rows, lane_r_rows)
                        gd_l, _ = self.physics.evaluate_lanes_1v1(ib_l, ir_l)
                        for k, (bi, ri) in enumerate(lane_br_ids):
                            lane_gd_by_br[bi] = round(float(gd_l[k, ri]), 0)

                    evaluated_lines: list[dict[str, Any]] = []
                    for bi, br in enumerate(branches):
                        lwp = float(leaf_ev["blue_win_pct"][bi])
                        lp25 = float(leaf_ev["par25"][bi])
                        lp35 = float(leaf_ev["par35"][bi])
                        le15 = float(leaf_ev["exp_gd15"][bi])
                        lgd = lane_gd_by_br.get(bi)
                        side_delta = (lwp - cur_blue_wp) if side_to_move == "blue" else (cur_blue_wp - lwp)
                        tags = self._tactical_tags(
                            side_to_move, br["root_ch"], clean_blue, clean_red, side_delta, lp35, lgd
                        )
                        evaluated_lines.append({
                            "kind": "pick",
                            "side": side_to_move,
                            "champion": br["root_ch"],
                            "role": br["root_r"],
                            "blue_win_pct": round(lwp, 1),
                            "delta_pp": round(side_delta, 2),
                            "par25": round(lp25, 0),
                            "par35": round(lp35, 0),
                            "exp_gd15": round(le15, 0),
                            "lane_gd15": lgd,
                            "pv": br["pv"],
                            "tags": tags,
                        })

                    evaluated_lines.sort(
                        key=lambda x: (-x["blue_win_pct"] if side_to_move == "blue" else x["blue_win_pct"])
                    )
                    lines = evaluated_lines[:top_k]

        # Full 5v5 physics inspection (projected along best PV if partial)
        proj_b = dict(clean_blue)
        proj_r = dict(clean_red)
        proj_u = set(unavail)
        if not is_complete and lines and lines[0]["kind"] == "pick":
            for mv in lines[0]["pv"]:
                if mv["kind"] == "pick":
                    if mv["side"] == "blue" and mv["role"] not in proj_b:
                        proj_b[mv["role"]] = mv["champion"]
                        proj_u.add(mv["champion"])
                    elif mv["side"] == "red" and mv["role"] not in proj_r:
                        proj_r[mv["role"]] = mv["champion"]
                        proj_u.add(mv["champion"])
        full_b, full_r = self._fill_partial(proj_b, proj_r, proj_u, 0)
        full_eval = self.physics.evaluate_draft(full_b, full_r)

        return {
            "is_complete": is_complete,
            "side_to_move": side_to_move,
            "action_kind": action_kind,
            "eval": {
                "blue_win_pct": round(cur_blue_wp, 1),
                "even25": round(cur_even25, 1),
                "even35": round(cur_even35, 1),
                "par25": round(cur_par25, 0),
                "par35": round(cur_par35, 0),
                "exp_gd15": round(cur_exp15, 0),
                "exp_gd25": round(cur_exp25, 0),
            },
            "lines": lines,
            "projection": {
                "blue": full_b,
                "red": full_r,
                "is_projected": not is_complete,
                "even_gold_win_pct": full_eval.even_gold_win_pct,
                "gold_par": full_eval.gold_par,
                "expected_gold": full_eval.expected_gold,
                "par_arbitrage": full_eval.par_arbitrage,
                "lane_1v1": full_eval.lane_1v1,
                "unit_skirmishes": full_eval.unit_skirmishes,
                "damage_profiles": full_eval.damage_profiles,
                "teamfight_decomp": full_eval.teamfight_decomp,
            },
        }

    def audit_pro_draft(
        self,
        draft_actions: Sequence[Sequence[Any]],
        blue_champs: Sequence[str],
        red_champs: Sequence[str],
    ) -> list[dict[str, Any]]:
        """Walk a completed pro game's pick sequence -> move-by-move eval curve + Blunder/Best labels."""
        picks: list[tuple[int, str, str, str]] = []
        bans_so_far: list[str] = []
        blue_role_of = {blue_champs[i]: ROLE_ORDER[i] for i in range(5)}
        red_role_of = {red_champs[i]: ROLE_ORDER[i] for i in range(5)}

        for act in draft_actions:
            seq, side, kind, ch = int(act[0]), str(act[1]), str(act[2]), str(act[3])
            role = str(act[4]) if len(act) > 4 and act[4] else ""
            if kind == "ban":
                if ch:
                    bans_so_far.append(ch)
            elif kind == "pick" and ch in self.physics.id_of:
                if role not in ROLE_IDX:
                    role = blue_role_of.get(ch, "") if side == "blue" else red_role_of.get(ch, "")
                if role in ROLE_IDX:
                    picks.append((seq, side, ch, role))

        if len(picks) != 10:
            picks = [
                (7, "blue", blue_champs[1], "jng"),
                (8, "red", red_champs[1], "jng"),
                (9, "red", red_champs[3], "bot"),
                (10, "blue", blue_champs[3], "bot"),
                (11, "blue", blue_champs[4], "sup"),
                (12, "red", red_champs[4], "sup"),
                (17, "red", red_champs[2], "mid"),
                (18, "blue", blue_champs[2], "mid"),
                (19, "blue", blue_champs[0], "top"),
                (20, "red", red_champs[0], "top"),
            ]

        b_cur: dict[str, str] = {}
        r_cur: dict[str, str] = {}
        u_cur: set[str] = set(bans_so_far)
        snapshots: list[tuple[dict[str, str], dict[str, str], set[str]]] = [(dict(b_cur), dict(r_cur), set(u_cur))]
        for _, side, ch, role in picks:
            if side == "blue":
                b_cur[role] = ch
            else:
                r_cur[role] = ch
            u_cur.add(ch)
            snapshots.append((dict(b_cur), dict(r_cur), set(u_cur)))

        wps = self._batch_wp_only(snapshots, n_anchors=3)

        alt_states: list[tuple[dict[str, str], dict[str, str], set[str]]] = []
        alt_meta: list[tuple[int, str, str]] = []
        for pi, (_, side, actual_ch, role) in enumerate(picks):
            pre_b, pre_r, pre_u = snapshots[pi]
            for alt in self.legal_candidates(role, pre_u, limit=12, deep_bag=False):
                if alt == actual_ch:
                    continue
                nb, nr = dict(pre_b), dict(pre_r)
                if side == "blue":
                    nb[role] = alt
                else:
                    nr[role] = alt
                alt_states.append((nb, nr, pre_u | {alt}))
                alt_meta.append((pi, side, alt))

        alt_wps = self._batch_wp_only(alt_states, n_anchors=3) if alt_states else np.zeros(0)
        best_alt_by_pi: dict[int, tuple[str, float]] = {}
        for k, (pi, side, alt) in enumerate(alt_meta):
            wp = float(alt_wps[k])
            cur_best = best_alt_by_pi.get(pi)
            if cur_best is None or (wp > cur_best[1] if side == "blue" else wp < cur_best[1]):
                best_alt_by_pi[pi] = (alt, wp)

        b_cnt = 0
        r_cnt = 0
        timeline: list[dict[str, Any]] = []
        for pi, (seq, side, ch, role) in enumerate(picks):
            if side == "blue":
                b_cnt += 1
                lbl = f"B{b_cnt}"
            else:
                r_cnt += 1
                lbl = f"R{r_cnt}"
            pre_wp = float(wps[pi])
            post_wp = float(wps[pi + 1])
            swing = (post_wp - pre_wp) if side == "blue" else (pre_wp - post_wp)
            alt_info = best_alt_by_pi.get(pi)
            if alt_info:
                alt_ch, alt_wp = alt_info
                regret = (alt_wp - post_wp) if side == "blue" else (post_wp - alt_wp)
            else:
                alt_ch, alt_wp, regret = None, post_wp, 0.0

            if regret <= 0.15 and swing >= 1.2:
                symbol, verdict = "++", "Top gain"
            elif regret <= 0.35:
                symbol, verdict = "+", "Top pick"
            elif regret <= 1.1:
                symbol, verdict = "·", "Near top"
            elif regret <= 2.0:
                symbol, verdict = "−", "Small gap"
            elif regret <= 3.2:
                symbol, verdict = "−−", "Notable gap"
            else:
                symbol, verdict = "−−−", "Large gap"

            timeline.append({
                "ply": pi + 1,
                "seq": seq,
                "label": lbl,
                "side": side,
                "champion": ch,
                "role": role,
                "blue_win_pct": round(post_wp, 1),
                "swing_pp": round(swing, 2),
                "regret_pp": round(max(0.0, regret), 2),
                "symbol": symbol,
                "verdict": verdict,
                "best_alt": alt_ch if regret >= 0.5 else None,
                "best_alt_blue_wp": round(alt_wp, 1) if (alt_ch and regret >= 0.5) else None,
            })
        return timeline
