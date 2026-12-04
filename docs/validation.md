# Model Validation & Numbers

All numbers below are taken directly from the current calibrated artifacts ([physics_weights_v2.json](../data/physics_weights_v2.json) and [physics_validation_report.json](../data/physics_validation_report.json)) and match the live **Model validation** modal in the app.

For how these models and features are constructed, see [methodology.md](methodology.md).

---

## 1. Evaluation Setup

- **Engine:** `PurePhysicsEngine v2` (`0` champion-ID parameters, `282` universal physical weights across all subsystems).
- **Training window:** `2024-04-01 → 2025-12-31` (strictly out-of-fold skill-deconfounded targets).
- **Strict temporal holdout:** `2026-01-01 → 2026-11-28` (`9,100` unseen future pro games).
- **Zero-Shot Leave-Champions-Out (20-fold LCO):** entire champions are held out of training across 20 folds and evaluated on games containing unseen champions, verifying that learned laws generalize to new kits rather than memorizing specific rosters.
- **Full benchmark corpus:** `28,431` pro games (`2024–2026`), `9,480` games within `±1,200g` at 15m, `607` large-n (`n ≥ 50`) 1v1 lane pairs.
- **Runtime speed:** `104.4 ms` per `130` counterfactual full 5v5 drafts (`~0.80 ms/draft`, single-threaded NumPy).

---

## 2. 5v5 Win Probability — Strict 2026 OOS & 20-Fold Zero-Shot LCO

Log-loss compared against a strong **champion-blind baseline** (team skill + player skill + side + actual in-game role/team gold & XP). Negative `Δ Log-Loss` = strictly better out-of-sample probability accuracy.

| Horizon | 2026 OOS Games | Skill + Gold LL | + Pure Physics LL | 2026 OOS Δ LL | 20-Fold Zero-Shot LCO Δ LL |
|---|---:|---:|---:|---:|---:|
| **Pre-game** | 9,100 | 0.60367 | 0.60318 | **−0.00049** | — |
| **15m** | 8,926 | 0.48504 | 0.47818 | **−0.00686** | — |
| **25m** | 7,954 | 0.36263 | 0.35680 | **−0.00583** | **−0.00488** |
| **30m+** | 5,187 | 0.50786 | 0.49562 | **−0.01224** | — |
| **34m+** | 2,604 | 0.63772 | 0.62518 | **−0.01254** | **−0.01112** |

*Why pre-game Δ LL is ~25× smaller than late-game Δ LL:* pro teams actively trade early gold generation against late teamfight scaling (approximate Nash equilibrium at draft). Conditioning on actual in-game gold breaks that early-vs-late tradeoff open and exposes the scaling edge cleanly.

### 2026 Late-Game (`34m+`) Deconfounded Quartiles (`n = 2,604`)

Unseen 2026 games lasting `≥ 34m`, bucketed by predicted even-gold 35m win probability (`even35`):

| Quartile | Mean Predicted `even35` | Games | Actual Deconfounded Win Residual |
|---|---:|---:|---:|
| **Q1** (worst scaling) | 39.2% | 651 | **−7.88 pp** |
| **Q2** | 47.3% | 651 | **−1.94 pp** |
| **Q3** | 53.1% | 651 | **−0.15 pp** |
| **Q4** (best scaling) | 61.4% | 651 | **+9.64 pp** |
| **Q4 − Q1 Spread** | +22.2 pp | 2,604 | **+17.52 pp** |

---

## 3. Calibration Quintiles (All 28,431 Pro Games)

### Games Within `±1,200g` at 15m (`n = 9,480`)

| Quintile | Mean Predicted Win % | Actual Win % | Games |
|---|---:|---:|---:|
| **Q1** | 39.5% | 42.83% | 1,896 |
| **Q2** | 45.9% | 48.00% | 1,896 |
| **Q3** | 50.1% | 52.37% | 1,896 |
| **Q4** | 54.3% | 53.69% | 1,896 |
| **Q5** | 61.0% | 57.86% | 1,896 |

### All Games Pre-Game (`n = 28,431`)

| Quintile | Mean Predicted Win % | Actual Win % | Mean Actual GD@15m | Games |
|---|---:|---:|---:|---:|
| **Q1** | 47.5% | 50.09% | +580g | 5,686 |
| **Q2** | 49.1% | 52.06% | +411g | 5,686 |
| **Q3** | 50.0% | 53.94% | +275g | 5,686 |
| **Q4** | 51.0% | 54.78% | +201g | 5,686 |
| **Q5** | 52.6% | 56.22% | +6g | 5,687 |

*(Raw Blue-side win rate across the corpus is ~53.4%; pre-game predictions are strictly side-symmetric around 50.0%.)*

---

## 4. 1v1 Lane Matchup Accuracy (`GD@15m`)

### Full Corpus Large-n Pairs (`n ≥ 50` pro games per pair)

Overall across **607 pairs**: Spearman **`r = +0.789`**, sign accuracy **`92.1%`** (on pairs with `|actual GD@15m| ≥ 100g`).

| Role | Pairs (`n ≥ 50`) | Spearman `r` | Sign Acc (`≥100g`) | Sig. Pairs | Pair MAE |
|---|---:|---:|---:|---:|---:|
| **Top** | 116 | +0.773 | 85.2% | 88 | 219g |
| **Jungle** | 123 | +0.906 | 96.4% | 84 | 84g |
| **Mid** | 131 | +0.781 | 88.8% | 80 | 106g |
| **Bot** | 134 | +0.705 | 87.9% | 91 | 144g |
| **Support** | 103 | +0.811 | 100.0% | 43 | 66g |

### Strict 2026 OOS & Zero-Shot LCO (`GD@15m`, Deconfounded)

Evaluated on unseen 2026 pairs with `n ≥ 20` games:

| Role | 2026 Game `r` | LCO Game `r` | 2026 Pairs (`n ≥ 20`) | 2026 Pair Spearman | LCO Pair Spearman | 2026 Sign Acc | 2026 Pair MAE |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Top** | +0.256 | +0.206 | 92 | +0.663 | +0.532 | 81.6% | 253g |
| **Jungle** | +0.196 | +0.192 | 88 | +0.587 | +0.577 | 77.6% | 175g |
| **Mid** | +0.194 | +0.128 | 106 | +0.698 | +0.466 | 87.5% | 156g |
| **Bot** | +0.101 | +0.056 | 99 | +0.324 | +0.012 | 69.6% | 177g |
| **Support** | +0.177 | +0.143 | 97 | +0.804 | +0.681 | 100.0% | 71g |

---

## 5. 5v5 Team Gold Trajectory (Strict 2026 OOS)

| Minute | Deconfounded Spearman | Deconfounded $R^2$ | Raw Spearman |
|---|---:|---:|---:|
| **10m** | +0.158 | +0.0263 | +0.184 |
| **15m** | +0.152 | +0.0231 | +0.184 |
| **20m** | +0.132 | +0.0174 | +0.163 |
| **25m** | +0.111 | +0.0119 | +0.135 |

Full-corpus Team `GD@15m` Spearman: **`r = +0.182`** (`28,431` games).

---

## 6. Active 5v5 Physical Laws — Weights & Signal-to-Noise Audit

Of the `33` physical laws in `TF5V5_FEATURE_NAMES`, **`25`** receive non-zero weights after sign constraints and L2 regularization (`8` are driven to `0.000` by bounds/regularization: `sim_hp_margin`, `sim_surv_diff`, `team_aoe_cc`, `ench_fl_synergy`, `carry_mono_dmg_tax`, `team_def_tools`, `ornn_masterwork` — already injected directly into `item_econ_k_eff` — and `team_ally_ehp_sust`).

- **25m / 34m+ OOS (mN):** marginal 2026 OOS log-loss improvement in millinats (`+` = helps OOS).
- **OOS / Train:** ratio of 2026 OOS partial slope to 2024–2025 training slope (`~1.0×` = clean generalization).
- **Champ agree:** percentage of high-sample champions whose 25m residual direction matches the law.
- **VIF:** variance inflation factor (collinearity diagnostic).

| Law | `w(15m)` | `w(35m)` | 25m OOS (mN) | 34m+ OOS (mN) | OOS / Train | Champ Agree | VIF |
|---|---:|---:|---:|---:|---:|---:|---:|
| `team_utility_budget` | +0.187 | +0.180 | +1.44 | +2.89 | +1.14× | 71.9% | 1.9 |
| `item_econ_k_eff` | +0.396 | +0.439 | +0.31 | +2.58 | +0.97× | 65.6% | 3.6 |
| `dmg_overinvest_tax` | +0.128 | +0.137 | +0.73 | +1.21 | +1.48× | 75.0% | 2.9 |
| `global_reach` | −0.042 | −0.065 | +0.59 | +0.86 | +1.62× | 59.4% | 1.6 |
| `bot_ap_carry_tax` | +0.136 | +0.239 | +0.37 | +1.02 | +1.18× | 56.2% | 1.2 |
| `team_gold_elast` | −0.839 | −0.960 | −0.18 | +1.50 | +0.25× | 62.5% | 1.8 |
| `ranged_top_tax` | +0.098 | +0.158 | +0.05 | +1.14 | +0.53× | 62.5% | 1.4 |
| `assassin_burst_tax` | +0.060 | +0.043 | +0.43 | +0.23 | +1.08× | 75.0% | 4.9 |
| `high_cd_ult_budget` | +0.066 | +0.118 | −0.03 | +0.62 | +0.33× | 62.5% | 1.8 |
| `team_true_dmg` | +0.347 | +0.171 | +0.17 | +0.31 | +1.50× | 59.4% | 1.5 |
| `team_aoe_ap_dps` | +0.043 | +0.051 | +0.43 | +0.01 | +0.85× | 62.5% | 2.5 |
| `team_summon_body` | +0.029 | +0.051 | +0.15 | +0.16 | +4.64× | 65.6% | 1.4 |
| `late_capstone` | +0.054 | +0.034 | +0.21 | +0.07 | +1.49× | 62.5% | 1.0 |
| `sim_poke_edge` | +1.127 | +1.470 | +0.08 | +0.20 | +0.76× | 62.5% | 13.1 |
| `tank_shred_vs_fl` | +0.019 | +0.037 | −0.01 | +0.25 | +0.27× | 37.5% | 2.5 |
| `frontline_arch` | +0.119 | +0.000 | +0.07 | +0.00 | +0.76× | 56.2% | 1.2 |
| `assassin_vs_def_wall` | +0.000 | +0.006 | +0.01 | +0.05 | +0.38× | 62.5% | 4.2 |
| `sup_is_tank_sup` | +0.066 | +0.069 | +0.14 | −0.14 | +1.26× | 50.0% | 2.1 |
| `combat_dur_sust` | +0.000 | +0.045 | +0.04 | −0.06 | +5.26× | 53.1% | 1.6 |
| `team_untargetable` | +0.090 | +0.121 | +0.23 | −0.29 | +0.46× | 62.5% | 1.7 |
| `zero_crit_hyper_tax` | +0.029 | +0.087 | +0.04 | −0.13 | +0.40× | 65.6% | 2.1 |
| `aa_carry_scaling` | +0.008 | +0.026 | +0.01 | −0.15 | +0.41× | 65.6% | 2.2 |
| `dash_budget_tax` | +0.093 | +0.116 | −0.00 | −0.33 | +0.30× | 53.1% | 1.4 |
| `team_zone_control` | +0.020 | +0.031 | −0.16 | −0.43 | −4.33× | 43.8% | 1.3 |
| `team_stealth` | +0.154 | +0.152 | −0.06 | −0.89 | +0.41× | 59.4% | 1.2 |

---

## 7. Gold Leverage (`beta_gold`) & Pre-Game Weights

Empirically calibrated win-logit per `+1,000g` Blue team gold lead:

| Minute | `10m` | `15m` | `20m` | `25m` | `30m` | `35m` | `40m` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`beta_gold`** | 0.7055 | 0.5244 | 0.4782 | 0.4637 | 0.3676 | 0.2046 | 0.1330 |

Pre-game combiner weights on `[even25, even35, exp_gd15 / 1000, exp_gd25 / 1000]`:
`[0.1344, 0.1069, 0.0281, 0.0290]`.

---

## 8. Curated Mechanistic Sanity Checks

| Scenario | Pre-Game Blue % | Even 15m | Even 25m | Even 40m | Exp. GD@25m | Team Par@25m |
|---|---:|---:|---:|---:|---:|---:|
| Worlds G4 · Gen.G vs BLG | 50.73% | 50.2% | 48.6% | 46.6% | +1,104g | +114g |
| Zoe vs Azir Mid (Symmetric Mirror) | 49.85% | 46.8% | 46.0% | 45.2% | +791g | +343g |
| Ivern + Tank Sup vs Lee Sin | 48.79% | 51.1% | 53.3% | 50.8% | −1,881g | −272g |
| Ivern + Enchanter Sup (0-Frontline) | 49.74% | 48.7% | 54.5% | 56.0% | −1,692g | −378g |
| 4-AD Comp vs Double-Tank AP | 48.66% | 40.9% | 38.8% | 38.6% | +1,489g | +976g |
| Topside 3-AP Tax vs Balanced Dive | 51.90% | 55.1% | 55.2% | 57.1% | +181g | −448g |
| Scaling Clock · Jinx/Lulu vs Dive | 49.35% | 45.3% | 43.8% | 43.3% | +879g | +536g |

---

## 9. Known Limitations

- **Bot lane 2v2 zero-shot LCO (`r = +0.012` on pairs vs. `+0.324` in-roster):** ADC lane gold at 15m is dominated by Support pairing, jungle pathing, and 2v2 wave dynamics rather than solo ADC kit stats alone; solo lanes (`Top +0.532`, `Jng +0.577`, `Mid +0.466`, `Sup +0.681`) generalize much more cleanly zero-shot.
- **Raw champion scaling slopes (`WR ≥34m − WR ≤27m`):** un-deconfounded per-champion duration-slope Spearman is only `+0.067` (`122` champions) because raw short-vs-long game win rates are heavily confounded by team skill and snowballing. Conditioning on skill + actual game gold (Section 2) recovers the `17.52 pp` late-game spread cleanly.
- **Noisy late-game tail features:** a few low-prevalence late mechanisms (`team_stealth`, `team_zone_control`) help in-sample/25m or CV splits but show negative marginal OOS on the smaller `34m+` slice (`n = 2,604`); the audit table above tracks them explicitly.
