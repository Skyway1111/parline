# Model Validation & Numbers

All numbers below come from [physics_weights_v2.json](../data/physics_weights_v2.json), [physics_validation_report.json](../data/physics_validation_report.json), and paired bootstrap evaluation on the 2026 temporal validation split (`4,000` resamples, two-sided normal z-tests).

For model specification and disclosures, see [methodology.md](methodology.md).

---

## 1. Evaluation Setup & Important Caveats

- **Model:** `PurePhysicsEngine v2` (`0` fitted champion-ID parameters; `275` subsystem weights + `7` `beta_gold` slopes = `282` calibrated parameters; plus `346` manual kit-budget rubric ratings in `champion_attributes.json` ablated in Section 3).
- **Training window:** `2024-04-01 → 2025-12-31` (`19,331` pro games, out-of-fold skill-deconfounded targets).
- **Temporal validation window:** `2026-01-01 → 2026-11-28` (`9,100` pro games).
- **Model-selection caveat:** Regression weights and L2 penalties are fitted strictly on 2024–2025, **but** iterative feature engineering across development rounds ([../lessons.md](../lessons.md)) repeatedly checked the 2026 split. Treat 2026 as a **temporal validation set** whose nominal p-values carry selection optimism; a clean blind holdout requires games played after `2026-11-28`.
- **20-Fold Leave-Champions-Out (LCO):** entire champions are held out from 2024–2025 training across 20 folds and evaluated on 2026 games containing those held-out champions. Note that for the full model, human priors in `champion_attributes.json` are still present on held-out champions; Section 3 reports 20-fold LCO **without** `champion_attributes.json`.
- **Runtime speed:** `104.4 ms` per `130` counterfactual full 5v5 drafts (`~0.80 ms/draft`, single-threaded NumPy).

---

## 2. 5v5 Win Probability — 2026 Temporal Validation & 20-Fold LCO

Paired log-loss comparison against a **champion-blind baseline** (team skill + player skill + side + actual in-game role/team gold & XP). Negative `Δ LL` = better probability calibration.

| Horizon | 2026 Games | Skill + Gold LL | + Model LL | Δ LL | 95% Bootstrap CI | `z`-score | `p`-value* | 20-Fold LCO Δ LL |
|---|---:|---:|---:|---:|---|---:|---:|---:|
| **Pre-game** | 9,100 | 0.60367 | 0.60318 | **−0.00049** | `[−0.00118, +0.00021]` | −1.39 | `0.164` (n.s.) | — |
| **15m** | 8,926 | 0.48504 | 0.47818 | **−0.00686** | `[−0.00925, −0.00451]` | −5.74 | `9.3e-9` | — |
| **25m** | 7,954 | 0.36263 | 0.35680 | **−0.00583** | `[−0.00823, −0.00339]` | −4.76 | `1.9e-6` | **−0.00488** |
| **30m+** | 5,187 | 0.50786 | 0.49562 | **−0.01224** | `[−0.01610, −0.00822]` | −6.22 | `4.9e-10` | — |
| **34m+** | 2,604 | 0.63772 | 0.62518 | **−0.01254** | `[−0.01885, −0.00606]` | −3.81 | `1.4e-4` | **−0.01112** |

*\*Nominal two-sided p-values; subject to upward selection bias from iterative feature selection on this split.*

**Takeaway:**
- **Pre-game (`p = 0.164`):** statistically indistinguishable from zero at 95% confidence. Pro teams actively trade early lane tempo against late scaling, leaving very little exploitable pre-game win edge.
- **Conditional on in-game gold (`15m–34m+`):** strongly significant (`z = −3.81` to `−6.22`). Although raw percentage log-loss reduction looks small (`1.4%–2.4%`) because binary game entropy has an irreducible floor near `~0.64` in close late games, `-0.01254` nats at `34m+` corresponds to a **`17.5 pp`** real win-rate spread below.

### 2026 Late-Game (`34m+`) Deconfounded Quartiles (`n = 2,604`)

2026 games lasting `≥ 34m`, bucketed by predicted even-gold 35m win probability (`even35`):

| Quartile | Mean Predicted `even35` | Games | Actual Deconfounded Win Residual |
|---|---:|---:|---:|
| **Q1** (worst scaling) | 39.2% | 651 | **−7.88 pp** |
| **Q2** | 47.3% | 651 | **−1.94 pp** |
| **Q3** | 53.1% | 651 | **−0.15 pp** |
| **Q4** (best scaling) | 61.4% | 651 | **+9.64 pp** |
| **Q4 − Q1 Spread** | +22.2 pp | 2,604 | **+17.52 ± 5.13 pp** (`z = +6.69`, `p = 2.2e-11`) |

---

## 3. Automated Kit Features Only Ablation (Zero Manual Rubric)

To separate the contribution of the automated combat sweeps + Riot binary tags from the human-authored ratings in `champion_attributes.json` (`team_utility_budget`, `dmg_overinvest_tax`), we refitted the entire 5v5 model strictly on 2024–2025 using **only the 31 automated features** (same internal 2024→2025 + 5-fold LCO regularization selection):

| Horizon | Automated-Only Δ LL (31 feats) | 95% Bootstrap CI | `z`-score | `p`-value* | Full Model Δ LL (33 feats) | Automated Share of Late Signal |
|---|---:|---|---:|---:|---:|---:|
| **15m** | **−0.00290** | `[−0.00519, −0.00064]` | −2.49 | `1.3e-2` | −0.00686 | 42% |
| **25m** | **−0.00408** | `[−0.00637, −0.00178]` | −3.45 | `5.7e-4` | −0.00583 | 70% |
| **30m+** | **−0.01040** | `[−0.01409, −0.00652]` | −5.53 | `3.3e-8` | −0.01224 | 85% |
| **34m+** | **−0.01025** | `[−0.01640, −0.00423]` | −3.28 | `1.1e-3` | −0.01254 | 82% |
| **20-Fold LCO 25m** | **−0.00378** | — | — | — | −0.00488 | 77% |
| **20-Fold LCO 34m+** | **−0.00938** | — | — | — | −0.01112 | 84% |

Over **80%** of the late-game (`30m+`/`34m+`) and 20-fold LCO signal comes from automated combat sweeps and binary spell tags alone; the manual kit-budget rubric accounts for the remaining ~15–20% late and ~58% of the `15m` gain.

---

## 4. 1v1 Lane Matchup Accuracy (`GD@15m`)

### 2026 Temporal Validation & Zero-Shot LCO (Deconfounded)

Evaluated strictly on 2026 games (weights fitted on 2024–2025); pair metrics over matchups with `n ≥ 20` games in 2026:

| Role | 2026 Game `r` | LCO Game `r` | 2026 Pairs (`n ≥ 20`) | 2026 Pair Spearman | LCO Pair Spearman | 2026 Sign Acc | 2026 Pair MAE |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Top** | +0.256 | +0.206 | 92 | +0.663 | +0.532 | 81.6% | 253g |
| **Jungle** | +0.196 | +0.192 | 88 | +0.587 | +0.577 | 77.6% | 175g |
| **Mid** | +0.194 | +0.128 | 106 | +0.698 | +0.466 | 87.5% | 156g |
| **Bot** | +0.101 | +0.056 | 99 | +0.324 | +0.012 | 69.6% | 177g |
| **Support** | +0.177 | +0.143 | 97 | +0.804 | +0.681 | 100.0% | 71g |

### Full-Corpus Reference (`2024–2026`, Mixed In-Sample + 2026)

Shown for reference only (`~68%` of these games are in the 2024–2025 training window). Across `607` pairs with `n ≥ 50`: overall Spearman **`r = +0.789`**, sign accuracy **`92.1%`** (`|actual GD@15m| ≥ 100g`):

| Role | Pairs (`n ≥ 50`) | Spearman `r` | Sign Acc (`≥100g`) | Sig. Pairs | Pair MAE |
|---|---:|---:|---:|---:|---:|
| **Top** | 116 | +0.773 | 85.2% | 88 | 219g |
| **Jungle** | 123 | +0.906 | 96.4% | 84 | 84g |
| **Mid** | 131 | +0.781 | 88.8% | 80 | 106g |
| **Bot** | 134 | +0.705 | 87.9% | 91 | 144g |
| **Support** | 103 | +0.811 | 100.0% | 43 | 66g |

---

## 5. 5v5 Team Gold Trajectory (2026 Temporal Validation)

Single-game pro gold diffs are >97% in-game execution variance, so single-game $R^2$ is modest (`1.2%–2.6%`) even when matchup averages correlate strongly:

| Minute | Deconfounded Spearman | Deconfounded $R^2$ | Raw Spearman |
|---|---:|---:|---:|
| **10m** | +0.158 | +0.0263 | +0.184 |
| **15m** | +0.152 | +0.0231 | +0.184 |
| **20m** | +0.132 | +0.0174 | +0.163 |
| **25m** | +0.111 | +0.0119 | +0.135 |

---

## 6. Calibration Quintiles (Full Corpus `2024–2026`, Mixed In-Sample + 2026)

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

*(Raw Blue-side win rate across the corpus is ~53.4%; predictions are strictly side-symmetric around 50.0%.)*

---

## 7. Active 5v5 Features — Weights & Signal-to-Noise Audit

Of the `33` features in `TF5V5_FEATURE_NAMES`, **`25`** receive non-zero weights after sign constraints and L2 regularization (`8` shrink to `0.000`: `sim_hp_margin`, `sim_surv_diff`, `team_aoe_cc`, `ench_fl_synergy`, `carry_mono_dmg_tax`, `team_def_tools`, `ornn_masterwork` — injected directly into `item_econ_k_eff` — and `team_ally_ehp_sust`).

- **25m / 34m+ OOS (mN):** marginal 2026 log-loss improvement in millinats (`+` = helps).
- **OOS / Train:** ratio of 2026 partial slope to 2024–2025 training slope (`~1.0×` = clean retention).
- **Champ agree:** share of high-sample champions whose 25m residual direction agrees with the feature.
- **VIF:** variance inflation factor.

| Feature | `w(15m)` | `w(35m)` | 25m (mN) | 34m+ (mN) | OOS / Train | Champ Agree | VIF |
|---|---:|---:|---:|---:|---:|---:|---:|
| `team_utility_budget` *(manual rubric)* | +0.187 | +0.180 | +1.44 | +2.89 | +1.14× | 71.9% | 1.9 |
| `item_econ_k_eff` | +0.396 | +0.439 | +0.31 | +2.58 | +0.97× | 65.6% | 3.6 |
| `dmg_overinvest_tax` *(manual rubric)* | +0.128 | +0.137 | +0.73 | +1.21 | +1.48× | 75.0% | 2.9 |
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

## 8. Gold Leverage (`beta_gold`) & Pre-Game Weights

Empirically calibrated win-logit per `+1,000g` Blue team gold lead:

| Minute | `10m` | `15m` | `20m` | `25m` | `30m` | `35m` | `40m` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`beta_gold`** | 0.7055 | 0.5244 | 0.4782 | 0.4637 | 0.3676 | 0.2046 | 0.1330 |

Pre-game combiner weights on `[even25, even35, exp_gd15 / 1000, exp_gd25 / 1000]`:
`[0.1344, 0.1069, 0.0281, 0.0290]`.

---

## 9. Curated Scenario Sanity Checks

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

## 10. Known Limitations

- **Selection optimism on 2026:** Because 2026 was used iteratively to accept/reject candidate features, reported 2026 ΔLL and p-values are optimistic relative to a genuinely unseen future season (`> 2026-11-28`).
- **Pre-game draft edge is statistically indistinguishable from zero (`p = 0.164`):** Parline should be used primarily for conditional scaling curves, Gold-Par clocks, and matchup tendencies — not as a high-confidence pre-game pick/ban oracle.
- **Bot lane 2v2 zero-shot LCO (`r = +0.012` on pairs vs. `+0.324` in-roster):** ADC lane gold at 15m is dominated by Support pairing and jungle pathing rather than solo ADC kit stats; solo lanes (`Top +0.532`, `Jng +0.577`, `Mid +0.466`, `Sup +0.681`) transfer much more reliably zero-shot.
- **Raw champion scaling slopes (`WR ≥34m − WR ≤27m`):** un-deconfounded per-champion duration-slope Spearman is `+0.067` (`122` champions) because raw short-vs-long win rates are heavily confounded by team skill and snowballing.
- **Noisy late-game tail features:** low-prevalence mechanisms (`team_stealth`, `team_zone_control`, `dash_budget_tax`) show negative marginal OOS on the `34m+` slice (`n = 2,604`); they remain visible in the audit table above.
