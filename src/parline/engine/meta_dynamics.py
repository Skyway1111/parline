"""Walk-Forward Time-Aware Meta Presence & Censored-Nerf Tracker.

Competitive League of Legends suffers from severe survivorship / censored-selection bias:
when Riot nerfs a champion or rune (e.g. Hail of Blades Ashe Support in 2024H2), pro teams
do not play 300 losing stage games — they detect the nerf in scrims and stop picking it
altogether, leaving its historical stage win rate frozen high forever.

This module tracks strictly walk-forward (zero-leakage) exponential moving averages of
pick+ban presence, peak historical presence, and recency-weighted win rates per
``(champion, role)`` and ``(adc, sup)`` duo so downstream draft models and synthesizers
can distinguish live-patch meta strength from abandoned/nerfed ghosts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from parline.roles import ROLE_ORDER

META_FEATURE_NAMES: tuple[str, ...] = (
    "log_presence_30d",    # Current-patch pro pick+ban rate (revealed preference)
    "meta_momentum",       # log((presence_30d + eps) / (presence_365d + eps)) — rising vs nerfed
    "abandonment_index",   # max(0, log((peak_presence + eps) / (presence_30d + eps))) — censored nerf!
    "recency_wr_eb",       # 60-day Empirical-Bayes shrunk win rate minus 0.50
    "stale_wr_divergence", # recency_wr_eb - alltime_wr_eb (current patch vs frozen history)
    "freshness_weight",    # 1 - exp(-eff_n_60d / 15) — trust in recent data vs physics prior
)
META_FEATURE_DIM = len(META_FEATURE_NAMES)


@dataclass
class _DecaySlot:
    """Exponentially-decayed pick/ban/win statistics updated lazily at each new day."""

    last_day: int = 0
    # 30-day fast patch window (picks + bans)
    p30: float = 0.0
    b30: float = 0.0
    # 60-day win-rate window
    n60: float = 0.0
    w60: float = 0.0
    # 365-day long baseline window
    p365: float = 0.0
    b365: float = 0.0
    # All-time frozen totals + peak observed 30d presence
    n_all: float = 0.0
    w_all: float = 0.0
    peak_presence: float = 0.0

    def decay_to(self, day_ord: int) -> None:
        if self.last_day == 0 or day_ord <= self.last_day:
            self.last_day = max(self.last_day, day_ord)
            return
        dt = float(day_ord - self.last_day)
        d30 = math.exp(-dt / 30.0)
        d60 = math.exp(-dt / 60.0)
        d365 = math.exp(-dt / 365.0)
        self.p30 *= d30
        self.b30 *= d30
        self.n60 *= d60
        self.w60 *= d60
        self.p365 *= d365
        self.b365 *= d365
        self.last_day = day_ord


class WalkForwardMetaTracker:
    """Strictly chronological, leak-free patch-meta & censored-nerf state tracker."""

    def __init__(self) -> None:
        self._last_day: int = 0
        self._games30: float = 0.0
        self._games365: float = 0.0
        self._slots: dict[tuple[str, str], _DecaySlot] = {}
        self._champ_bans30: dict[str, tuple[int, float]] = {}
        self._champ_bans365: dict[str, tuple[int, float]] = {}
        self._duos: dict[tuple[str, str], _DecaySlot] = {}

    def _decay_global(self, day_ord: int) -> None:
        if self._last_day == 0 or day_ord <= self._last_day:
            self._last_day = max(self._last_day, day_ord)
            return
        dt = float(day_ord - self._last_day)
        self._games30 *= math.exp(-dt / 30.0)
        self._games365 *= math.exp(-dt / 365.0)
        self._last_day = day_ord

    def _ban_rate(self, champ: str, day_ord: int) -> tuple[float, float]:
        b30_d, b30_v = self._champ_bans30.get(champ, (day_ord, 0.0))
        b365_d, b365_v = self._champ_bans365.get(champ, (day_ord, 0.0))
        if day_ord > b30_d:
            b30_v *= math.exp(-(day_ord - b30_d) / 30.0)
        if day_ord > b365_d:
            b365_v *= math.exp(-(day_ord - b365_d) / 365.0)
        return b30_v, b365_v

    def slot_features(self, champ: str, role: str, day_ord: int) -> np.ndarray:
        """Compute 6D strictly walk-forward time-aware meta features BEFORE the game."""
        self._decay_global(day_ord)
        st = self._slots.get((champ, role))
        if st is not None:
            st.decay_to(day_ord)
            p30, p365 = st.p30, st.p365
            n60, w60 = st.n60, st.w60
            n_all, w_all = st.n_all, st.w_all
            peak = st.peak_presence
        else:
            p30 = p365 = n60 = w60 = n_all = w_all = peak = 0.0

        b30, b365 = self._ban_rate(champ, day_ord)
        # Share ban signal softly (0.35x) so role-specific pick rate stays primary
        g30 = max(self._games30, 30.0)
        g365 = max(self._games365, 100.0)
        pres30 = (p30 + 0.35 * b30) / g30
        pres365 = (p365 + 0.35 * b365) / g365

        eps = 0.005
        log_pres30 = math.log(pres30 + eps)
        momentum = math.log((pres30 + eps) / (pres365 + eps))
        abandonment = max(0.0, math.log((peak + 0.01) / (pres30 + 0.01)))

        # Empirical-Bayes shrunk win rates (prior strength k=20 games)
        k_prior = 20.0
        wr_rec = (w60 + 0.5 * k_prior) / (n60 + k_prior) - 0.5
        wr_all = (w_all + 0.5 * k_prior) / (n_all + k_prior) - 0.5
        stale_div = wr_rec - wr_all
        freshness = 1.0 - math.exp(-n60 / 15.0)

        return np.array(
            [log_pres30, momentum, abandonment, wr_rec, stale_div, freshness],
            dtype=np.float32,
        )

    def game_slot_matrix(
        self,
        blue_champs: list[str],
        red_champs: list[str],
        day_ord: int,
    ) -> np.ndarray:
        """Return ``(10, 6)`` time-aware meta features for Blue(0..4) + Red(5..9)."""
        out = np.zeros((10, META_FEATURE_DIM), dtype=np.float32)
        for r_i, role in enumerate(ROLE_ORDER):
            out[r_i] = self.slot_features(blue_champs[r_i], role, day_ord)
            out[5 + r_i] = self.slot_features(red_champs[r_i], role, day_ord)
        return out

    def duo_status(self, adc: str, sup: str, day_ord: int) -> dict[str, float]:
        """Time-aware status of a 2v2 ``(adc, sup)`` duo (detects abandoned pairs like Kalista+Ashe)."""
        self._decay_global(day_ord)
        st = self._duos.get((adc, sup))
        if st is None:
            return {"pres30_pct": 0.0, "peak_pct": 0.0, "abandonment": 0.0, "n60": 0.0, "n_all": 0.0}
        st.decay_to(day_ord)
        g30 = max(self._games30, 30.0)
        pres30 = st.p30 / g30
        aband = max(0.0, math.log((st.peak_presence + 0.003) / (pres30 + 0.003)))
        return {
            "pres30_pct": round(pres30 * 100.0, 3),
            "peak_pct": round(st.peak_presence * 100.0, 3),
            "abandonment": round(aband, 2),
            "n60": round(st.n60, 1),
            "n_all": round(st.n_all, 0),
        }

    def update_after_game(
        self,
        *,
        day_ord: int,
        blue_champs: list[str],
        red_champs: list[str],
        blue_won: bool,
        bans: list[str] | None = None,
    ) -> None:
        """Advance state chronologically AFTER observing game outcome."""
        self._decay_global(day_ord)
        self._games30 += 1.0
        self._games365 += 1.0
        g30 = max(self._games30, 30.0)

        for side_champs, won in ((blue_champs, blue_won), (red_champs, not blue_won)):
            w_val = 1.0 if won else 0.0
            for r_i, role in enumerate(ROLE_ORDER):
                ch = side_champs[r_i]
                key = (ch, role)
                st = self._slots.get(key)
                if st is None:
                    st = _DecaySlot(last_day=day_ord)
                    self._slots[key] = st
                else:
                    st.decay_to(day_ord)
                st.p30 += 1.0
                st.p365 += 1.0
                st.n60 += 1.0
                st.w60 += w_val
                st.n_all += 1.0
                st.w_all += w_val
                b30, _ = self._ban_rate(ch, day_ord)
                cur_pres = (st.p30 + 0.35 * b30) / g30
                if self._games30 >= 80.0 and cur_pres > st.peak_presence:
                    st.peak_presence = cur_pres

            # Track 2v2 Bot+Sup duo presence & abandonment
            duo_key = (side_champs[3], side_champs[4])
            dst = self._duos.get(duo_key)
            if dst is None:
                dst = _DecaySlot(last_day=day_ord)
                self._duos[duo_key] = dst
            else:
                dst.decay_to(day_ord)
            dst.p30 += 1.0
            dst.p365 += 1.0
            dst.n60 += 1.0
            dst.w60 += w_val
            dst.n_all += 1.0
            dst.w_all += w_val
            if self._games30 >= 80.0 and (dst.p30 / g30) > dst.peak_presence:
                dst.peak_presence = dst.p30 / g30

        if bans:
            for ch in bans:
                if not ch:
                    continue
                b30_d, b30_v = self._champ_bans30.get(ch, (day_ord, 0.0))
                b365_d, b365_v = self._champ_bans365.get(ch, (day_ord, 0.0))
                if day_ord > b30_d:
                    b30_v *= math.exp(-(day_ord - b30_d) / 30.0)
                if day_ord > b365_d:
                    b365_v *= math.exp(-(day_ord - b365_d) / 365.0)
                self._champ_bans30[ch] = (day_ord, b30_v + 1.0)
                self._champ_bans365[ch] = (day_ord, b365_v + 1.0)

    def live_role_pool(
        self,
        role: str,
        day_ord: int,
        *,
        min_presence_pct: float = 0.8,
        max_abandonment: float = 1.6,
        top_k: int = 24,
    ) -> list[dict[str, Any]]:
        """Return currently live-patch-viable champions in ``role`` as of ``day_ord``."""
        self._decay_global(day_ord)
        g30 = max(self._games30, 30.0)
        rows = []
        for (ch, r), st in self._slots.items():
            if r != role:
                continue
            feats = self.slot_features(ch, role, day_ord)
            b30, _ = self._ban_rate(ch, day_ord)
            pres30_pct = ((st.p30 + 0.35 * b30) / g30) * 100.0
            if pres30_pct < min_presence_pct or float(feats[2]) > max_abandonment:
                continue
            rows.append({
                "champion": ch,
                "pres30_pct": round(pres30_pct, 2),
                "momentum": round(float(feats[1]), 2),
                "abandonment": round(float(feats[2]), 2),
                "recency_wr": round((0.5 + float(feats[3])) * 100.0, 1),
                "freshness": round(float(feats[5]), 2),
            })
        rows.sort(key=lambda x: x["pres30_pct"], reverse=True)
        return rows[:top_k]

    def snapshot_state(self, day_ord: int) -> dict[str, Any]:
        """Serialize current live-meta state at ``day_ord`` for fast serving."""
        self._decay_global(day_ord)
        slots_out = {}
        for (ch, r), st in self._slots.items():
            st.decay_to(day_ord)
            if st.n_all >= 3:
                slots_out[f"{ch}|{r}"] = {
                    "feats": [round(float(x), 5) for x in self.slot_features(ch, r, day_ord)],
                    "n_all": int(st.n_all),
                    "n60": round(st.n60, 2),
                    "peak_presence": round(st.peak_presence, 5),
                }
        return {
            "as_of_day_ord": day_ord,
            "games30": round(self._games30, 2),
            "games365": round(self._games365, 2),
            "slots": slots_out,
        }
