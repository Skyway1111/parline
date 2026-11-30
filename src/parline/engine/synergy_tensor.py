"""Duo & Trio Synergy Tensor + Cross-Role Counter Engine (strictly antisymmetric).

Models the 5 highest-leverage multi-champion interactions in pro League of Legends:
  1. Top + Jng + Mid Trio  — damage-type balance (3-AP Mercs/MR early tax & 4-AD Armor collapse),
                             3v3 Grubs/Herald burst, layered CC chain, solo-lane wave prio
  2. Top + Jng Duo         — topside dive setup, Grubs tempo, mixed damage
  3. Mid + Jng Duo         — 2v2 river skirmish power, CC-to-burst chain, tempo sync
  4. Bot + Sup 2v2 Duo     — lane kill/poke synergy, Dragon_1 control, enchanter/carry scaling
  5. Jng + Sup Duo         — map-control roam/engage/objective setup
  + Cross-Role Counters    — Sup -> Enemy ADC (e.g. Braum/Poppy) & Jng -> Enemy Mid

Combines first-principles structural physics (zero-shot on novel/rare combinations) with
Elo-deconfounded Empirical-Bayes pair residuals strictly orthogonal to individual baselines.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from parline.roles import ROLE_ORDER
from parline.engine.spatial_fight import build_early_physics_table

ALLY_DUO_KEYS: tuple[str, ...] = ("top_jng", "mid_jng", "bot_sup", "jng_sup")
ALLY_DUO_SLOTS: dict[str, tuple[int, int]] = {
    "top_jng": (0, 1),
    "mid_jng": (2, 1),
    "bot_sup": (3, 4),
    "jng_sup": (1, 4),
}
CROSS_COUNTER_KEYS: tuple[str, ...] = ("sup_vs_bot", "jng_vs_mid")
CROSS_COUNTER_SLOTS: dict[str, tuple[int, int]] = {
    "sup_vs_bot": (4, 3),  # Blue sup(4) vs Red bot(3)
    "jng_vs_mid": (1, 2),  # Blue jng(1) vs Red mid(2)
}

TRIO_DUO_PHYSICS_NAMES: tuple[str, ...] = (
    # Top+Jng+Mid Trio (8)
    "tjm_triple_ap_flag",
    "tjm_full_4ad_flag",
    "tjm_two_ap_balanced",
    "tjm_ap_into_enemy_mr",
    "tjm_ad_into_enemy_arm",
    "tjm_lv6_grubs_power",
    "tjm_cc_chain",
    "tjm_solo_wave_prio",
    # Top+Jng Duo (3)
    "tj_dive_cc_burst",
    "tj_lv6_skirmish",
    "tj_mixed_damage",
    # Mid+Jng Duo (4)
    "mj_cc_burst_chain",
    "mj_lv6_river_power",
    "mj_mixed_damage",
    "mj_tempo_wave_clear",
    # Bot+Sup 2v2 Duo (4)
    "bs_lv3_2v2_burst",
    "bs_range_poke_lock",
    "bs_cc_into_burst",
    "bs_enchanter_carry_scale",
    # Jng+Sup Duo (3)
    "js_engage_roam_sync",
    "js_layered_cc",
    "js_low_econ_skirmish",
)
TRIO_DUO_PHYSICS_DIM = len(TRIO_DUO_PHYSICS_NAMES)


def trio_duo_structural_features(wp: np.ndarray, ea: np.ndarray) -> np.ndarray:
    """Compute strictly antisymmetric 22D Duo & Trio structural physics for ``(B, 10, 31)`` & ``(B, 10, 18)``."""
    b_wp, r_wp = wp[:, :5, :], wp[:, 5:, :]
    b_ea, r_ea = ea[:, :5, :], ea[:, 5:, :]

    def _side(own_wp: np.ndarray, opp_wp: np.ndarray, own_ea: np.ndarray) -> np.ndarray:
        # wp indices: k1(0=phys,1=mag,2=true,3=hp,4=arm,5=mr,6=cc,7=sust)
        #             k3(8=phys,9=mag,10=true,11=hp,12=arm,13=mr,14=pen,15=cc,16=sust)
        #             static(21=eff_range,22=wc,23=engage,25=gold_sens,27=low_econ,28=jg_clear)
        # ea indices: 0=atk_range, 2=lv3_dps, 3=lv3_burst, 6=lv6_dps, 7=lv6_burst
        eps = 1e-4
        p3, m3 = own_wp[:, :, 8], own_wp[:, :, 9]
        is_ap_c = ((m3 > p3 * 1.25) & (m3 > 180.0)).astype(np.float64)
        is_ad_c = ((p3 > m3 * 1.25) & (p3 > 180.0)).astype(np.float64)

        # --- 1. Top + Jng + Mid Trio (slots 0, 1, 2) ---
        n_ap_tjm = is_ap_c[:, :3].sum(axis=1)
        n_ad_4 = is_ad_c[:, :4].sum(axis=1)
        triple_ap = (n_ap_tjm >= 3.0).astype(np.float64)
        full_4ad = (n_ad_4 >= 4.0).astype(np.float64)
        two_ap_bal = ((n_ap_tjm == 2.0) & (is_ad_c[:, 3] > 0.5)).astype(np.float64)

        tjm_p3 = p3[:, :3].sum(axis=1)
        tjm_m3 = m3[:, :3].sum(axis=1)
        tjm_tot = tjm_p3 + tjm_m3 + eps
        ap_skew = np.maximum(0.0, tjm_m3 / tjm_tot - 0.60)
        ad_skew = np.maximum(0.0, tjm_p3 / tjm_tot - 0.68)

        # Enemy frontline average MR & Armor (top-2 highest HP defenders)
        opp_hp3 = opp_wp[:, :, 11]
        f_idx = np.argsort(opp_hp3, axis=1)[:, -2:]
        b_idx = np.arange(own_wp.shape[0])[:, None]
        opp_f_arm = opp_wp[:, :, 12][b_idx, f_idx].mean(axis=1) / 120.0
        opp_f_mr = opp_wp[:, :, 13][b_idx, f_idx].mean(axis=1) / 90.0
        ap_into_mr = ap_skew * opp_f_mr
        ad_into_arm = ad_skew * opp_f_arm

        tjm_lv6 = np.log((own_ea[:, :3, 6] + own_ea[:, :3, 7]).sum(axis=1) + 10.0)
        cc_tjm = own_wp[:, :3, 6]
        cc_sorted = np.sort(cc_tjm, axis=1)
        # Layered CC requires at least 2 of Top/Jng/Mid bringing CC!
        tjm_cc_chain = cc_tjm.sum(axis=1) * np.sqrt(np.maximum(cc_sorted[:, 1], 0.0) + 0.05)
        tjm_wave = own_wp[:, 0, 22] + own_wp[:, 2, 22]

        # --- 2. Top + Jng Duo (slots 0, 1) ---
        tj_dive = own_wp[:, 0, 6] * np.log1p(own_ea[:, 1, 7] / 200.0) + own_wp[:, 1, 6] * np.log1p(own_ea[:, 0, 6] / 200.0)
        tj_lv6 = np.log((own_ea[:, 0, 6] + own_ea[:, 0, 7] + own_ea[:, 1, 6] + own_ea[:, 1, 7]) + 10.0)
        ap_top = m3[:, 0] / (p3[:, 0] + m3[:, 0] + eps)
        ap_jng = m3[:, 1] / (p3[:, 1] + m3[:, 1] + eps)
        tj_mixed = np.abs(ap_top - ap_jng)  # 1.0 = one AP + one AD (hard to itemize early!)

        # --- 3. Mid + Jng Duo (slots 2, 1) ---
        mj_cc_burst = own_wp[:, 2, 6] * np.log1p(own_ea[:, 1, 7] / 200.0) + own_wp[:, 1, 6] * np.log1p(own_ea[:, 2, 7] / 200.0)
        mj_lv6 = np.log((own_ea[:, 2, 6] + own_ea[:, 2, 7] + own_ea[:, 1, 6] + own_ea[:, 1, 7]) + 10.0)
        ap_mid = m3[:, 2] / (p3[:, 2] + m3[:, 2] + eps)
        mj_mixed = np.abs(ap_mid - ap_jng)
        mj_tempo = own_wp[:, 2, 22] * np.maximum(own_wp[:, 1, 28], 0.0)

        # --- 4. Bot + Sup 2v2 Duo (slots 3, 4) ---
        bs_lv3 = np.log((own_ea[:, 3, 2] + own_ea[:, 3, 3] + own_ea[:, 4, 2] + own_ea[:, 4, 3]) + 10.0)
        bs_range = (own_ea[:, 3, 0] + own_ea[:, 4, 0]) / 1000.0
        bs_cc_burst = own_wp[:, 4, 6] * np.log1p(own_ea[:, 3, 3] / 150.0)
        bs_ench_scale = np.log1p(np.maximum(own_wp[:, 4, 16], 0.0) / 100.0) * own_wp[:, 3, 25]

        # --- 5. Jng + Sup Duo (slots 1, 4) ---
        js_eng = np.sqrt(np.maximum(own_wp[:, 1, 23], 0.0) * np.maximum(own_wp[:, 4, 23], 0.0))
        js_cc = own_wp[:, 1, 6] * own_wp[:, 4, 6]
        js_skirm = (own_wp[:, 1, 28] + own_wp[:, 4, 27]) * np.log((own_ea[:, 1, 7] + own_ea[:, 4, 7]) + 10.0)

        return np.stack(
            [
                triple_ap, full_4ad, two_ap_bal, ap_into_mr, ad_into_arm, tjm_lv6, tjm_cc_chain, tjm_wave,
                tj_dive, tj_lv6, tj_mixed,
                mj_cc_burst, mj_lv6, mj_mixed, mj_tempo,
                bs_lv3, bs_range, bs_cc_burst, bs_ench_scale,
                js_eng, js_cc, js_skirm,
            ],
            axis=-1,
        ).astype(np.float64)

    return _side(b_wp, r_wp, b_ea) - _side(r_wp, b_wp, r_ea)


class SynergyTrioEngine:
    """Strictly antisymmetric Duo & Trio Synergy + Cross-Role Counter Engine."""

    def __init__(self, payload: dict[str, Any]):
        self.champions: list[str] = list(payload["champions"])
        self.id_of: dict[str, int] = {c: i for i, c in enumerate(self.champions)}
        self.unknown_id: int = len(self.champions)
        self.wp_table: np.ndarray = np.asarray(payload["wp_table"], dtype=np.float32)
        self.early_table: np.ndarray = build_early_physics_table(self.champions)

        self.phys_sd: np.ndarray = np.asarray(payload["phys_sd"], dtype=np.float64)  # (22,)
        self.w_phys_gd15: np.ndarray = np.asarray(payload["w_phys_gd15"], dtype=np.float64)
        self.w_phys_grubs: np.ndarray = np.asarray(payload["w_phys_grubs"], dtype=np.float64)
        self.w_phys_d1: np.ndarray = np.asarray(payload["w_phys_d1"], dtype=np.float64)
        self.w_phys_win: np.ndarray = np.asarray(payload["w_phys_win"], dtype=np.float64)

        # Ally Duo EB residuals: key -> {"A|B": [gd15, obj_delta, win_pp, n]}
        self.ally_duos: dict[str, dict[str, tuple[float, float, float, int]]] = {
            k: {p: (float(v[0]), float(v[1]), float(v[2]), int(v[3])) for p, v in payload.get("ally_duos", {}).get(k, {}).items()}
            for k in ALLY_DUO_KEYS
        }
        # Cross-role counter EB residuals: key -> {"A|B": [gd15, win_pp, n]}
        self.cross_counters: dict[str, dict[str, tuple[float, float, int]]] = {
            k: {p: (float(v[0]), float(v[1]), int(v[2])) for p, v in payload.get("cross_counters", {}).get(k, {}).items()}
            for k in CROSS_COUNTER_KEYS
        }

    @classmethod
    def load(cls, path: str | Path) -> "SynergyTrioEngine":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: str | Path) -> None:
        out = {
            "champions": self.champions,
            "wp_table": np.round(self.wp_table, 4).tolist(),
            "phys_sd": np.round(self.phys_sd, 5).tolist(),
            "w_phys_gd15": np.round(self.w_phys_gd15, 4).tolist(),
            "w_phys_grubs": np.round(self.w_phys_grubs, 5).tolist(),
            "w_phys_d1": np.round(self.w_phys_d1, 5).tolist(),
            "w_phys_win": np.round(self.w_phys_win, 5).tolist(),
            "ally_duos": {
                k: {p: [round(v[0], 1), round(v[1], 3), round(v[2], 2), int(v[3])] for p, v in tbl.items()}
                for k, tbl in self.ally_duos.items()
            },
            "cross_counters": {
                k: {p: [round(v[0], 1), round(v[1], 2), int(v[2])] for p, v in tbl.items()}
                for k, tbl in self.cross_counters.items()
            },
        }
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out), encoding="utf-8")

    def _side_damage_profile(self, side_5: Sequence[str]) -> dict[str, Any]:
        ids = [self.id_of.get(c, self.unknown_id) for c in side_5]
        p3 = np.array([float(self.wp_table[ids[r], r, 8]) for r in range(5)])
        m3 = np.array([float(self.wp_table[ids[r], r, 9]) for r in range(5)])
        n_ap_tjm = int(np.sum((m3[:3] > p3[:3] * 1.25) & (m3[:3] > 180.0)))
        n_ad_4 = int(np.sum((p3[:4] > m3[:4] * 1.25) & (p3[:4] > 180.0)))
        tjm_mag_pct = float(m3[:3].sum() / max(p3[:3].sum() + m3[:3].sum(), 1.0) * 100.0)
        flag = "BALANCED"
        if n_ad_4 >= 4:
            flag = "4-AD WARNING (Armor/Steelcaps Tax!)"
        elif n_ap_tjm >= 3:
            flag = "3-AP TOPSIDE WARNING (Early Mercs/MR Tax!)"
        elif n_ap_tjm == 2 and p3[3] > m3[3] * 1.25:
            flag = "OPTIMAL 2-AP TOPSIDE + AD BOT"
        return {
            "topside_ap_carries": n_ap_tjm,
            "four_carry_ad_count": n_ad_4,
            "topside_magic_share_pct": round(tjm_mag_pct, 1),
            "damage_profile_tag": flag,
        }

    def evaluate_synergies(self, blue_5: Sequence[str], red_5: Sequence[str]) -> dict[str, Any]:
        """Full Duo & Trio synergy + damage-profile + cross-role counter analysis (strictly antisymmetric)."""
        ids = np.array(
            [[self.id_of.get(c, self.unknown_id) for c in blue_5] + [self.id_of.get(c, self.unknown_id) for c in red_5]],
            dtype=np.int64,
        )
        slot_roles = np.array([0, 1, 2, 3, 4, 0, 1, 2, 3, 4], dtype=np.int64)
        wp = self.wp_table[ids, slot_roles]
        ea = self.early_table[ids]
        pf = trio_duo_structural_features(wp, ea)[0] / self.phys_sd  # (22,)

        # Structural physics contributions broken down by block!
        # Indices: TJM trio [0:8], Top+Jng [8:11], Mid+Jng [11:15], Bot+Sup [15:19], Jng+Sup [19:22]
        blocks = {
            "top_jng_mid_trio": slice(0, 8),
            "top_jng_duo": slice(8, 11),
            "mid_jng_duo": slice(11, 15),
            "bot_sup_duo": slice(15, 19),
            "jng_sup_duo": slice(19, 22),
        }
        struct_gd15 = {k: round(float(pf[sl] @ self.w_phys_gd15[sl]), 1) for k, sl in blocks.items()}
        struct_win = {k: round(float(pf[sl] @ self.w_phys_win[sl]), 2) for k, sl in blocks.items()}
        struct_grubs = round(float(pf @ self.w_phys_grubs), 2)
        struct_d1 = round(float(pf @ self.w_phys_d1), 2)

        # Empirical-Bayes Ally Duo residuals (Blue - Red)
        duo_emp: dict[str, dict[str, Any]] = {}
        emp_gd_tot = 0.0
        emp_win_tot = 0.0
        for key in ALLY_DUO_KEYS:
            i1, i2 = ALLY_DUO_SLOTS[key]
            b_pair = f"{blue_5[i1]}|{blue_5[i2]}"
            r_pair = f"{red_5[i1]}|{red_5[i2]}"
            bv = self.ally_duos[key].get(b_pair, (0.0, 0.0, 0.0, 0))
            rv = self.ally_duos[key].get(r_pair, (0.0, 0.0, 0.0, 0))
            dg = bv[0] - rv[0]
            do = bv[1] - rv[1]
            dw = bv[2] - rv[2]
            emp_gd_tot += dg
            emp_win_tot += dw
            duo_emp[key] = {
                "blue_pair": b_pair.replace("|", "+"),
                "red_pair": r_pair.replace("|", "+"),
                "delta_gd15": round(dg, 1),
                "delta_obj": round(do, 3),
                "delta_win_pp": round(dw, 2),
                "n_blue": bv[3],
                "n_red": rv[3],
            }

        # Empirical-Bayes Cross-Role Counter residuals (Blue_role1 vs Red_role2) - (Red_role1 vs Blue_role2)
        cross_emp: dict[str, dict[str, Any]] = {}
        for key in CROSS_COUNTER_KEYS:
            i1, i2 = CROSS_COUNTER_SLOTS[key]
            bv = self.cross_counters[key].get(f"{blue_5[i1]}|{red_5[i2]}", (0.0, 0.0, 0))
            rv = self.cross_counters[key].get(f"{red_5[i1]}|{blue_5[i2]}", (0.0, 0.0, 0))
            dg = bv[0] - rv[0]
            dw = bv[1] - rv[1]
            emp_gd_tot += dg
            emp_win_tot += dw
            cross_emp[key] = {
                "blue_match": f"{blue_5[i1]}->{red_5[i2]}",
                "red_match": f"{red_5[i1]}->{blue_5[i2]}",
                "delta_gd15": round(dg, 1),
                "delta_win_pp": round(dw, 2),
            }

        tot_gd15 = round(float(pf @ self.w_phys_gd15) + emp_gd_tot, 1)
        tot_win_pp = round(float(pf @ self.w_phys_win) + emp_win_tot, 2)
        return {
            "blue_damage_profile": self._side_damage_profile(blue_5),
            "red_damage_profile": self._side_damage_profile(red_5),
            "structural_gd15_by_group": struct_gd15,
            "structural_win_pp_by_group": struct_win,
            "empirical_ally_duos": duo_emp,
            "empirical_cross_counters": cross_emp,
            "total_synergy_gd15": tot_gd15,
            "total_synergy_grubs": struct_grubs,
            "total_synergy_d1_pp": struct_d1,
            "total_synergy_win_pp": tot_win_pp,
        }
