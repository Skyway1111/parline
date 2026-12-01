"""Adversarial Sequential Draft Co-Pilot: Minimax Pick/Ban, Phase-2 Bans, Flex Pricing & Fearless Bo5.

Evaluates partial sequential pro drafts (B1 -> R1R2 -> B2B3 -> R3 -> Phase-2 Bans -> R4 -> B4B5 -> R5)
under live-patch meta pools, Fearless Bo3/Bo5 series lockouts, Scaling-Par curves, and optional
closed-loop 10-champion ``TeamItemOracle`` reranking.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from parline.roles import ROLE_ORDER
from parline.engine.closed_loop import evaluate_draft_item_synergy
from parline.engine.item_oracle import TeamItemOracle
from parline.engine.lane_counters import LaneCounterMatrix
from parline.engine.meta_dynamics import META_FEATURE_DIM
from parline.engine.scaling_par import ScalingParEngine, coupled_5v5_scaling_features
from parline.engine.spatial_fight import spatial_fight_features
from parline.engine.synergy_tensor import SynergyTrioEngine

_SLOT_ROLES = np.array([0, 1, 2, 3, 4, 0, 1, 2, 3, 4], dtype=np.int64)
# Calibrated from 828 pro 2025-2026 Fearless Bo5 series (Bot 48 unique champs -> steepest choke leverage; Top 85 -> lowest)
_FEARLESS_ROLE_SCARCITY: dict[str, float] = {
    "bot": 1.35,
    "jng": 1.25,
    "mid": 1.15,
    "sup": 1.05,
    "top": 0.70,
}


def _sigmoid_arr(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


class DraftCoPilot:
    """Fast vectorized adversarial draft advisor with Fearless lockouts & flex pricing."""

    def __init__(
        self,
        scaling_engine: ScalingParEngine,
        *,
        physics_engine: Any | None = None,
        meta_snapshot: dict[str, Any] | None = None,
        lane_counters: LaneCounterMatrix | None = None,
        synergy_engine: SynergyTrioEngine | None = None,
        item_oracle: TeamItemOracle | None = None,
        neural_scorer: Callable[[Sequence[Sequence[str]], Sequence[Sequence[str]]], np.ndarray] | None = None,
        pool_size: int = 16,
    ):
        self.engine = scaling_engine
        self.physics = physics_engine
        self.lane_counters = lane_counters
        self.synergy_engine = synergy_engine
        self.item_oracle = item_oracle
        self.neural_scorer = neural_scorer
        self.pool_size = int(pool_size)

        # Build live-patch role pools:
        #   - role_pools      : primary meta pool for Games 1-2 (n60 >= 8, abandonment <= 1.65)
        #   - deep_role_pools : expanded Fearless G3-G5 deep-bag pool (adds viable pocket counters
        #                       with n_all >= 25 & n60 >= 2.0, e.g. Ivern/Karthus/Kindred/Zac,
        #                       so 30-40 locked champions don't blind the solver!)
        self.meta_slots: dict[str, list[float]] = {}
        self.role_pools: dict[str, list[str]] = {r: [] for r in ROLE_ORDER}
        self.deep_role_pools: dict[str, list[str]] = {r: [] for r in ROLE_ORDER}
        if meta_snapshot and "slots" in meta_snapshot:
            self.meta_slots = {k: v["feats"] for k, v in meta_snapshot["slots"].items()}
            by_role: dict[str, list[tuple[float, str]]] = {r: [] for r in ROLE_ORDER}
            by_role_deep: dict[str, list[tuple[float, str]]] = {r: [] for r in ROLE_ORDER}
            for key, info in meta_snapshot["slots"].items():
                ch, role = key.split("|", 1)
                if role not in by_role or ch not in self.engine.id_of:
                    continue
                feats = info["feats"]
                n60 = float(info.get("n60", 0.0))
                n_all = float(info.get("n_all", 0.0))
                aband = float(feats[2])
                if n60 >= 8.0 and aband <= 1.65:
                    by_role[role].append((float(feats[0]), ch))
                if (n60 >= 8.0 and aband <= 1.65) or (n_all >= 25.0 and n60 >= 2.0 and aband <= 2.35):
                    by_role_deep[role].append((float(feats[0]), ch))
            for r in ROLE_ORDER:
                by_role[r].sort(reverse=True)
                by_role_deep[r].sort(reverse=True)
                self.role_pools[r] = [ch for _, ch in by_role[r][: max(pool_size * 2, 32)]]
                self.deep_role_pools[r] = [ch for _, ch in by_role_deep[r][: max(pool_size * 3, 48)]]
        else:
            # Fallback to default meta slots inside scaling_engine
            self.meta_slots = dict(self.engine.default_meta_slots)
            by_role = {r: [] for r in ROLE_ORDER}
            for key, feats in self.meta_slots.items():
                ch, role = key.split("|", 1)
                if role in by_role and ch in self.engine.id_of:
                    if feats[2] <= 1.65:
                        by_role[role].append((float(feats[0]), ch))
            for r in ROLE_ORDER:
                by_role[r].sort(reverse=True)
                self.role_pools[r] = [ch for _, ch in by_role[r][: max(pool_size * 2, 32)]]
                self.deep_role_pools[r] = list(self.role_pools[r])

    @classmethod
    def from_artifacts(
        cls,
        scaling_path: str | Path,
        meta_path: str | Path | None = None,
        lane_counters_path: str | Path | None = None,
        synergy_path: str | Path | None = None,
        *,
        with_item_oracle: bool = True,
        neural_scorer: Callable[[Sequence[Sequence[str]], Sequence[Sequence[str]]], np.ndarray] | None = None,
    ) -> "DraftCoPilot":
        eng = ScalingParEngine.load(scaling_path)
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8")) if meta_path and Path(meta_path).exists() else None
        lc = LaneCounterMatrix.load(lane_counters_path) if lane_counters_path and Path(lane_counters_path).exists() else None
        syn = SynergyTrioEngine.load(synergy_path) if synergy_path and Path(synergy_path).exists() else None
        oracle = TeamItemOracle(fight_duration=10.0) if with_item_oracle else None
        return cls(eng, meta_snapshot=meta, lane_counters=lc, synergy_engine=syn, item_oracle=oracle, neural_scorer=neural_scorer)

    def legal_pool(
        self,
        role: str,
        unavailable: set[str],
        *,
        limit: int | None = None,
        deep_bag: bool = False,
    ) -> list[str]:
        k = limit or self.pool_size
        src = self.deep_role_pools[role] if deep_bag else self.role_pools[role]
        return [c for c in src if c not in unavailable][:k]

    def _batch_eval_win_and_par(
        self,
        blue_rows: Sequence[Sequence[str]],
        red_rows: Sequence[Sequence[str]],
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Vectorized batch evaluation returning ``(blue_win_pct, par_25m_gold, par_arbitrage_25m_gold)``.

        When ``self.physics`` (PurePhysicsEngine) is attached, evaluates 100% from first-principles
        combat, economy, and spatial mechanics with zero win/outcome lookup tables!
        """
        if self.physics is not None:
            out = self.physics.batch_predict(blue_rows, red_rows, compute_par=True)
            return out["blue_win_pct"], out["par25"], out["arb25"]

        b = len(blue_rows)
        eng = self.engine
        ids = np.empty((b, 10), dtype=np.int64)
        for i in range(b):
            for ri in range(5):
                ids[i, ri] = eng.id_of.get(blue_rows[i][ri], eng.unknown_id)
                ids[i, 5 + ri] = eng.id_of.get(red_rows[i][ri], eng.unknown_id)

        pz = eng._phys_vector(ids).astype(np.float64)  # (B, 70)
        fallback = np.array([-5.3, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
        mz = np.zeros((b, META_FEATURE_DIM), dtype=np.float64)
        if self.meta_slots:
            for i in range(b):
                bm = np.mean([np.asarray(self.meta_slots.get(f"{blue_rows[i][ri]}|{ROLE_ORDER[ri]}", fallback)) for ri in range(5)], axis=0)
                rm = np.mean([np.asarray(self.meta_slots.get(f"{red_rows[i][ri]}|{ROLE_ORDER[ri]}", fallback)) for ri in range(5)], axis=0)
                mz[i] = (bm - rm) / eng.meta_sd

        m25 = eng.par_models[25]
        g25 = eng.gd_models[25]
        # Champion-role sums (vectorized)
        b_idx = ids[:, :5] * 5 + np.arange(5)[None, :]
        r_idx = ids[:, 5:] * 5 + np.arange(5)[None, :]
        s_cr = m25["w_cr"][b_idx].sum(axis=1) - m25["w_cr"][r_idx].sum(axis=1)
        s25 = pz @ m25["w_phys"] + mz @ m25["w_meta"] + s_cr
        par25 = -s25 / m25["beta_gold"] * 1000.0

        eg_cr = g25["w_cr"][b_idx].sum(axis=1) - g25["w_cr"][r_idx].sum(axis=1)
        exp25 = pz @ g25["w_phys"] + mz @ g25["w_meta"] + eg_cr

        # Add exact non-linear 1v1 Lane Counter & Duo/Trio Synergy interactions!
        lc_gd = np.zeros(b, dtype=np.float64)
        lc_win_pp = np.zeros(b, dtype=np.float64)
        if self.lane_counters is not None:
            lc_gd, lc_win_pp = self.lane_counters.batch_draft_counters(blue_rows, red_rows)
            exp25 = exp25 + 1.25 * lc_gd
        syn_win_pp = np.zeros(b, dtype=np.float64)
        if self.synergy_engine is not None:
            for i in range(b):
                ev = self.synergy_engine.evaluate_synergies(blue_rows[i], red_rows[i])
                exp25[i] += 0.45 * ev["total_synergy_gd15"]
                syn_win_pp[i] = ev["total_synergy_win_pp"]

        arb25 = exp25 - par25

        # Pre-game equal-skill win logit: Par Arbitrage + 1v1 counter + duo/trio synergy + optional v12!
        par_logit = 0.36 * (arb25 / 1000.0) * m25["beta_gold"] + ((lc_win_pp + 0.6 * syn_win_pp) / 25.0)
        if self.neural_scorer is not None:
            v12_logit = np.asarray(self.neural_scorer(blue_rows, red_rows), dtype=np.float64)
            win_logit = 0.55 * par_logit + 0.45 * v12_logit
        else:
            win_logit = par_logit
        win_pct = _sigmoid_arr(win_logit) * 100.0
        return win_pct, par25, arb25

    def _fill_baseline(
        self,
        partial: Mapping[str, str],
        unavailable: set[str],
    ) -> list[str]:
        """Fill any unpicked roles with top available neutral meta defaults for lookahead rollout."""
        used = set(unavailable)
        out: list[str] = []
        for r in ROLE_ORDER:
            if r in partial and partial[r]:
                out.append(partial[r])
            else:
                pool = self.legal_pool(r, used, limit=3)
                pick = pool[0] if pool else self.engine.champions[0]
                out.append(pick)
                used.add(pick)
        return out

    def recommend_pick(
        self,
        *,
        side: str,
        target_role: str,
        blue_partial: Mapping[str, str],
        red_partial: Mapping[str, str],
        bans: Sequence[str] = (),
        fearless_locked: Sequence[str] = (),
        fearless_game_no: int = 1,
        choke_role: str | None = None,
        enemy_comfort_pools: Mapping[str, Sequence[str]] | None = None,
        top_k: int = 5,
        use_item_oracle: bool = True,
    ) -> list[dict[str, Any]]:
        """2-ply adversarial minimax pick recommendation with Fearless Bo5 cross-game pool-denial pricing."""
        is_blue = side.lower() == "blue"
        unavail = set(bans) | set(fearless_locked) | set(blue_partial.values()) | set(red_partial.values())
        # Auto-expand into Fearless deep-bag pocket counters in Games 3-5 (>=20 locked champs)!
        use_deep = (fearless_game_no >= 3) or (len(fearless_locked) >= 20)
        pool_lim = max(self.pool_size, 28) if use_deep else self.pool_size
        cands = self.legal_pool(target_role, unavail, limit=pool_lim, deep_bag=use_deep)
        if not cands:
            return []

        opp_partial = red_partial if is_blue else blue_partial
        opp_open = [r for r in ROLE_ORDER if r not in opp_partial]

        # Build batched 2-ply minimax table: for every candidate c, evaluate opponent's top-8 replies
        # in their first open role (or directly evaluate complete 5v5 if opponent is already complete).
        scored: list[dict[str, Any]] = []
        if not opp_open:
            b_rows, r_rows = [], []
            for ch in cands:
                u2 = unavail | {ch}
                if is_blue:
                    bp = dict(blue_partial, **{target_role: ch})
                    b_rows.append(self._fill_baseline(bp, u2))
                    r_rows.append([red_partial[r] for r in ROLE_ORDER])
                else:
                    rp = dict(red_partial, **{target_role: ch})
                    b_rows.append([blue_partial[r] for r in ROLE_ORDER])
                    r_rows.append(self._fill_baseline(rp, u2))
            wp, par25, arb25 = self._batch_eval_win_and_par(b_rows, r_rows)
            for i, ch in enumerate(cands):
                my_wp = float(wp[i]) if is_blue else float(100.0 - wp[i])
                my_arb = float(arb25[i]) if is_blue else float(-arb25[i])
                my_par = float(par25[i]) if is_blue else float(-par25[i])
                scored.append({
                    "champion": ch,
                    "role": target_role,
                    "minimax_win_pct": round(my_wp, 2),
                    "par_25m_gold": round(my_par, 0),
                    "par_arbitrage_25m": round(my_arb, 0),
                    "worst_opp_reply": None,
                    "_b5": b_rows[i],
                    "_r5": r_rows[i],
                })
        else:
            opp_role = opp_open[0]
            opp_replies = self.legal_pool(opp_role, unavail, limit=8)
            b_rows, r_rows, meta_idx = [], [], []
            for ci, ch in enumerate(cands):
                for opp_ch in opp_replies:
                    if opp_ch == ch:
                        continue
                    u2 = unavail | {ch, opp_ch}
                    if is_blue:
                        bp = dict(blue_partial, **{target_role: ch})
                        rp = dict(red_partial, **{opp_role: opp_ch})
                    else:
                        rp = dict(red_partial, **{target_role: ch})
                        bp = dict(blue_partial, **{opp_role: opp_ch})
                    b_rows.append(self._fill_baseline(bp, u2))
                    r_rows.append(self._fill_baseline(rp, u2))
                    meta_idx.append((ci, opp_ch))

            wp, par25, arb25 = self._batch_eval_win_and_par(b_rows, r_rows)
            by_c: dict[int, list[tuple[float, float, float, str, list[str], list[str]]]] = {}
            for k, (ci, opp_ch) in enumerate(meta_idx):
                my_wp = float(wp[k]) if is_blue else float(100.0 - wp[k])
                my_arb = float(arb25[k]) if is_blue else float(-arb25[k])
                my_par = float(par25[k]) if is_blue else float(-par25[k])
                by_c.setdefault(ci, []).append((my_wp, my_par, my_arb, opp_ch, b_rows[k], r_rows[k]))

            for ci, vals in by_c.items():
                # Adversarial worst-case (minimax): opponent picks the reply minimizing our win%!
                worst = min(vals, key=lambda x: x[0])
                scored.append({
                    "champion": cands[ci],
                    "role": target_role,
                    "minimax_win_pct": round(worst[0], 2),
                    "par_25m_gold": round(worst[1], 0),
                    "par_arbitrage_25m": round(worst[2], 0),
                    "worst_opp_reply": f"{worst[3]} ({opp_role})",
                    "_b5": worst[4],
                    "_r5": worst[5],
                })

        # Cross-game Fearless Bo5 pool-denial value: picking a champ in Game k < 5 PERMANENTLY locks it
        # out for Games k+1..5 (denying enemy comfort aces & accelerating narrow-role attrition!).
        has_fearless_ctx = (fearless_game_no < 5) and (
            choke_role is not None or enemy_comfort_pools is not None
        )
        if has_fearless_ctx:
            rem_games_fac = max(0.0, (5.0 - float(fearless_game_no)) / 4.0)
            role_scarcity = _FEARLESS_ROLE_SCARCITY.get(target_role, 1.0)
            rem_legal_n = len(self.legal_pool(target_role, set(fearless_locked), limit=32))
            depletion_mult = min(1.8, 14.0 / max(6.0, float(rem_legal_n)))
            opp_comf = set((enemy_comfort_pools or {}).get(target_role, ()))
            top4_meta = set(cands[:4])
            for item in scored:
                ch = item["champion"]
                denial = 0.0
                if ch in opp_comf:
                    denial += 0.95 * rem_games_fac * role_scarcity * depletion_mult
                if choke_role == target_role and ch in top4_meta:
                    denial += 0.55 * rem_games_fac * role_scarcity * depletion_mult
                item["fearless_denial_pp"] = round(denial, 2)
                item["series_adjusted_win_pct"] = round(item["minimax_win_pct"] + denial, 2)
            scored.sort(key=lambda r: r["series_adjusted_win_pct"], reverse=True)
        else:
            scored.sort(key=lambda r: r["minimax_win_pct"], reverse=True)

        top = scored[:top_k]

        # Optional Stage-2 closed-loop TeamItemOracle rerank on top candidates!
        if use_item_oracle and self.item_oracle is not None:
            for item in top:
                syn = evaluate_draft_item_synergy(item["_b5"], item["_r5"], oracle=self.item_oracle)
                edge = float(syn["net_item_unlock_pp"]) if is_blue else float(-syn["net_item_unlock_pp"])
                side_key = "blue" if is_blue else "red"
                item["item_unlock_pp"] = round(edge, 2)
                item["closed_loop_win_pct"] = round(item["minimax_win_pct"] + edge, 2)
                if has_fearless_ctx:
                    item["series_adjusted_win_pct"] = round(
                        item["closed_loop_win_pct"] + item.get("fearless_denial_pp", 0.0), 2
                    )
                presc = {
                    "sup": syn[side_key]["sup_best"],
                    "bot": syn[side_key]["bot_best"],
                }
                if syn[side_key].get("jng_best"):
                    presc["jng"] = syn[side_key]["jng_best"]
                item["prescribed_items"] = presc
            sort_k = "series_adjusted_win_pct" if has_fearless_ctx else "closed_loop_win_pct"
            top.sort(key=lambda r: r[sort_k], reverse=True)

        for item in top:
            item.pop("_b5", None)
            item.pop("_r5", None)
        return top

    def recommend_phase2_bans(
        self,
        *,
        banning_side: str,
        blue_partial: Mapping[str, str],
        red_partial: Mapping[str, str],
        bans: Sequence[str] = (),
        fearless_locked: Sequence[str] = (),
        choke_role: str | None = None,
        enemy_comfort_pools: Mapping[str, Sequence[str]] | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Rank Phase-2 bans by exact damage inflicted on opponent's best remaining picks + Fearless choke."""
        is_blue_banning = banning_side.lower() == "blue"
        opp_side = "red" if is_blue_banning else "blue"
        opp_partial = red_partial if is_blue_banning else blue_partial
        opp_open = [r for r in ROLE_ORDER if r not in opp_partial]
        if not opp_open:
            return []

        unavail = set(bans) | set(fearless_locked) | set(blue_partial.values()) | set(red_partial.values())
        # Measure opponent's best remaining option in each open role BEFORE any ban
        role_ranked: dict[str, list[dict[str, Any]]] = {}
        for r in opp_open:
            role_ranked[r] = self.recommend_pick(
                side=opp_side,
                target_role=r,
                blue_partial=blue_partial,
                red_partial=red_partial,
                bans=bans,
                fearless_locked=fearless_locked,
                top_k=12,
                use_item_oracle=False,
            )

        # For every candidate ban c appearing in opponent's open roles, compute exact drop in
        # opponent's best remaining minimax win% and Par Arbitrage if c is removed!
        ban_impacts: dict[str, dict[str, Any]] = {}
        for r, lst in role_ranked.items():
            if len(lst) < 2:
                continue
            best_w = lst[0]["minimax_win_pct"]
            best_arb = lst[0]["par_arbitrage_25m"]
            second_w = lst[1]["minimax_win_pct"]
            second_arb = lst[1]["par_arbitrage_25m"]
            # Top-3 threats in this role: banning #1 forces drop to #2; banning a top-3 threat also removes flex/depth
            for rank_i, cand in enumerate(lst[:4]):
                ch = cand["champion"]
                if ch in unavail:
                    continue
                if rank_i == 0:
                    drop_pp = max(0.0, best_w - second_w)
                    drop_arb = max(0.0, best_arb - second_arb)
                else:
                    # Value of denying backup / top-tier flex option (weighted by proximity to #1)
                    gap = max(0.0, best_w - cand["minimax_win_pct"])
                    drop_pp = max(0.0, (cand["minimax_win_pct"] - lst[min(rank_i + 1, len(lst) - 1)]["minimax_win_pct"]) * math.exp(-gap / 2.5))
                    drop_arb = max(0.0, (cand["par_arbitrage_25m"] - lst[min(rank_i + 1, len(lst) - 1)]["par_arbitrage_25m"]) * math.exp(-gap / 2.5))

                entry = ban_impacts.setdefault(
                    ch,
                    {
                        "ban_champion": ch,
                        "threat_roles": [],
                        "opp_win_if_unbanned": 0.0,
                        "ban_value_pp": 0.0,
                        "par_damage_gold": 0.0,
                    },
                )
                entry["threat_roles"].append(f"{r}(#{rank_i+1})")
                entry["opp_win_if_unbanned"] = max(entry["opp_win_if_unbanned"], cand["minimax_win_pct"])
                # Add Fearless pinch bonus when banning opponent comfort picks or choking narrowest open role!
                choke_bonus = 0.0
                if choke_role == r:
                    choke_bonus += 0.45 * _FEARLESS_ROLE_SCARCITY.get(r, 1.0)
                if ch in set((enemy_comfort_pools or {}).get(r, ())):
                    choke_bonus += 0.65
                entry["choke_bonus_pp"] = round(entry.get("choke_bonus_pp", 0.0) + choke_bonus, 2)
                entry["ban_value_pp"] = round(entry["ban_value_pp"] + drop_pp + choke_bonus, 2)
                entry["par_damage_gold"] = round(entry["par_damage_gold"] + drop_arb, 0)

        out = sorted(ban_impacts.values(), key=lambda x: (x["ban_value_pp"], x["opp_win_if_unbanned"]), reverse=True)
        return out[:top_k]

    def price_flex_pick(
        self,
        *,
        side: str,
        champion: str,
        candidate_roles: Sequence[str],
        blue_partial: Mapping[str, str],
        red_partial: Mapping[str, str],
        bans: Sequence[str] = (),
        fearless_locked: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Quantify exact game-theoretic Flex Ambiguity Value (+pp & +gold Par) of hiding a champion's lane.

        Compares:
          - Committed: we lock ``champion`` into role ``r``, opponent counter-picks optimally.
          - Flex-Hidden: opponent commits their counter-pick across open lanes first, then we
            assign ``champion`` to whichever role in ``candidate_roles`` maximizes our win%!
        """
        is_blue = side.lower() == "blue"
        unavail = set(bans) | set(fearless_locked) | set(blue_partial.values()) | set(red_partial.values()) | {champion}
        opp_partial = red_partial if is_blue else blue_partial
        my_partial = blue_partial if is_blue else red_partial
        valid_roles = [r for r in candidate_roles if r not in my_partial]
        opp_open = [r for r in valid_roles if r not in opp_partial] or [r for r in ROLE_ORDER if r not in opp_partial]
        if len(valid_roles) < 2 or not opp_open:
            return {"champion": champion, "flex_ambiguity_pp": 0.0, "flex_par_gain_gold": 0.0, "committed_by_role": {}}

        # Build opponent's candidate counter-picks in each candidate lane (up to 12 per lane)
        opp_by_role: dict[str, list[str]] = {}
        for r_opp in opp_open:
            if r_opp in valid_roles:
                opp_by_role[r_opp] = self.legal_pool(r_opp, unavail, limit=12)
        opp_actions: list[tuple[str, str]] = [
            (r_opp, opp_ch) for r_opp, lst in opp_by_role.items() for opp_ch in lst
        ]
        if not opp_actions:
            return {"champion": champion, "flex_ambiguity_pp": 0.0, "flex_par_gain_gold": 0.0, "committed_minimax_win_by_role": {}}

        # For each exposed enemy pick (opp_r, opp_ch), pick a solid safe response champion
        # in lane opp_r for when `champion` flex-dodges into another lane!
        dodge_teammate: dict[tuple[str, str], str] = {}
        for opp_r, opp_ch in opp_actions:
            cands_tm = [c for c in self.legal_pool(opp_r, unavail | {opp_ch}, limit=10)]
            if self.lane_counters is not None and cands_tm:
                # Choose a reliable meta teammate who doesn't get hard-countered by opp_ch
                dodge_teammate[(opp_r, opp_ch)] = max(
                    cands_tm,
                    key=lambda c: self.lane_counters.matchup_counter(c, opp_ch, opp_r)["delta_gd15"],
                )
            elif cands_tm:
                dodge_teammate[(opp_r, opp_ch)] = cands_tm[0]

        # Matrix M[r_idx, a_idx] = our win% when `champion` is assigned to valid_roles[r_idx]
        # against enemy action (opp_r, opp_ch).
        #   - If my_r == opp_r: `champion` faces opp_ch head-to-head in lane my_r!
        #   - If my_r != opp_r: `champion` dodges to my_r, and dodge_teammate answers opp_ch in opp_r!
        b_rows, r_rows, coords = [], [], []
        for ri, my_r in enumerate(valid_roles):
            for ai, (opp_r, opp_ch) in enumerate(opp_actions):
                u2 = unavail | {opp_ch}
                tm = dodge_teammate.get((opp_r, opp_ch)) if my_r != opp_r else None
                if tm:
                    u2 = u2 | {tm}
                if is_blue:
                    bp = dict(blue_partial, **{my_r: champion})
                    if tm and opp_r not in bp:
                        bp[opp_r] = tm
                    rp = dict(red_partial, **{opp_r: opp_ch})
                else:
                    rp = dict(red_partial, **{my_r: champion})
                    if tm and opp_r not in rp:
                        rp[opp_r] = tm
                    bp = dict(blue_partial, **{opp_r: opp_ch})
                b_rows.append(self._fill_baseline(bp, u2))
                r_rows.append(self._fill_baseline(rp, u2))
                coords.append((ri, ai))

        wp, _, arb25 = self._batch_eval_win_and_par(b_rows, r_rows)
        mat_w = np.zeros((len(valid_roles), len(opp_actions)), dtype=np.float64)
        mat_a = np.zeros((len(valid_roles), len(opp_actions)), dtype=np.float64)
        for k, (ri, ai) in enumerate(coords):
            mat_w[ri, ai] = float(wp[k]) if is_blue else float(100.0 - wp[k])
            mat_a[ri, ai] = float(arb25[k]) if is_blue else float(-arb25[k])

        # Committed minimax: if we lock `champion` into role r FIRST, opponent counter-picks IN LANE r!
        committed_w: dict[str, float] = {}
        committed_a: dict[str, float] = {}
        committed_counter: dict[str, str] = {}
        for ri, my_r in enumerate(valid_roles):
            same_lane_idx = [ai for ai, (opp_r, _) in enumerate(opp_actions) if opp_r == my_r]
            if not same_lane_idx:
                same_lane_idx = list(range(len(opp_actions)))
            worst_a = min(same_lane_idx, key=lambda ai: mat_w[ri, ai])
            opp_r, opp_ch = opp_actions[worst_a]
            committed_w[my_r] = round(float(mat_w[ri, worst_a]), 2)
            committed_a[my_r] = float(mat_a[ri, worst_a])
            c_gd = (
                f" ({self.lane_counters.matchup_counter(champion, opp_ch, my_r)['delta_gd15']:+.0f}g)"
                if self.lane_counters is not None
                else ""
            )
            committed_counter[my_r] = f"{opp_ch} ({opp_r}){c_gd}"

        best_commit_role = max(valid_roles, key=lambda r: committed_w[r])
        best_commit_w = committed_w[best_commit_role]
        best_commit_a = committed_a[best_commit_role]

        # Flex-hidden minimax: opponent picks a blind counter FIRST -> we assign `champion` to best role!
        best_resp_per_opp = mat_w.max(axis=0)
        worst_opp_a = int(np.argmin(best_resp_per_opp))
        flex_w = float(best_resp_per_opp[worst_opp_a])
        flex_ri = int(np.argmax(mat_w[:, worst_opp_a]))
        flex_a = float(mat_a[flex_ri, worst_opp_a])

        return {
            "champion": champion,
            "candidate_roles": list(valid_roles),
            "committed_minimax_win_by_role": committed_w,
            "committed_hard_counter_by_role": committed_counter,
            "best_committed_role": best_commit_role,
            "best_committed_win_pct": round(best_commit_w, 2),
            "flex_hidden_win_pct": round(flex_w, 2),
            "flex_ambiguity_pp": round(max(0.0, flex_w - best_commit_w), 2),
            "flex_par_gain_gold": round(flex_a - best_commit_a, 0),
            "flex_dodge_role": valid_roles[flex_ri],
            "worst_opp_blind_pick": f"{opp_actions[worst_opp_a][1]} ({opp_actions[worst_opp_a][0]})",
        }
