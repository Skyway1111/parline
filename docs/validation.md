# Model Validation & Numbers

Every number here is written by [calibrate_physics_laws.py](../scripts/calibrate_physics_laws.py) into [physics_weights_v2.json](../data/physics_weights_v2.json) (`meta`) or by [validate_physics.py](../scripts/validate_physics.py) into [physics_validation_report.json](../data/physics_validation_report.json). Model specification: [methodology.md](methodology.md).

---

## 1. Setup & Caveats

- **Model:** `PurePhysicsEngine v2`: `0` champion-ID parameters; `368` subsystem & Markov-transition weights + `7` `beta_gold` slopes; plus `346` manual kit-budget ratings in `champion_attributes.json` (ablated in Section 2).
- **Data:** `24,980` pro games with all ten champions known, `2024-04-01 → 2026-11-28`, against champion-blind skill (+ gold) offsets.
- **Walk-forward:** weights are refit every 3 months on earlier games only, weighting games by recency (180-day half-life). Every 2025 and 2026 game is scored by weights that never saw it. The shipped weights are the last refit, on all games.
- **Selection optimism:** core 33 fight features were accepted and rejected across earlier development rounds with 2026 in view ([../lessons.md](../lessons.md)); the Markov transition architecture and its L2 strengths (`l2_pre = 1000`, `l2_15m = 4000`) were designed and locked strictly on 2024–2025 before first scoring 2026.
- **Held-out champions:** the fit through 2025 is repeated with 1/20 of champions hidden and scored on 2026 games containing a hidden champion. The other nine champions in such a game were seen, so this bounds memorization of single champions, not of whole drafts. The manual rubric still covers hidden champions.
- **Speed:** `105 ms` per `130` counterfactual drafts (single-threaded NumPy).

---

## 2. Win Probability on 2026

Log-loss change against the **champion-blind baseline** (team skill + player skill + side, plus actual role/team gold & XP at in-game horizons). Negative = better.

| Horizon | 2026 games | Skill + gold LL | Δ LL (walk-forward) | `z` | Δ LL, never refit after 2025 | Δ LL, no manual rubric | Δ LL 2025 (walk-forward) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Pre-game** | 9,100 | 0.60367 | **−0.00181** | −3.16 | −0.00090 | — | −0.00285 |
| **10m** | 8,925 | 0.53197 | **−0.00605** | −4.08 | −0.00504 | −0.00242 | −0.00574 |
| **15m** | 8,926 | 0.48504 | **−0.00879** | −6.62 | −0.00785 | −0.00436 | −0.00706 |
| **20m** | 8,900 | 0.42158 | **−0.00877** | −7.32 | −0.00831 | −0.00534 | −0.00769 |
| **25m** | 7,954 | 0.36263 | **−0.00601** | −5.11 | −0.00584 | −0.00414 | −0.00598 |
| **30m+** | 5,187 | 0.50786 | **−0.01284** | −6.82 | −0.01211 | −0.01055 | −0.01010 |
| **34m+** | 2,604 | 0.63772 | **−0.01303** | −4.17 | −0.01165 | −0.01129 | −0.01106 |

Held-out champions (20 folds, 2026): **−0.00047** pre-game, **−0.00625** at 15m, **−0.00503** at 25m, **−0.01110** at 34m+.

- **Markov resource transitions bridge early game (`0–15m`) to mid-late (`15m+`):** Adding the LCO-regularized `15m→25m` transition ($U_{15\to 25}$) lifts `10m` (`−0.00474 → −0.00572`), `15m` (`−0.00811 → −0.00894`, LCO `−0.00576 → −0.00623`), and `20m` (`−0.01075 → −0.01103`). Blending the 3-stage Markov chain (`U_{0→15}`, `U_{15→25}`, `ev25`) with the direct pre-game fit improves walk-forward pre-game (`−0.00183 → −0.00202`, `2025: −0.00237 → −0.00306`), raises cross-season frozen retention 2.5× (`−0.00035 → −0.00089`), and flips 2026 held-out-champion pre-game from `+0.00007` to `−0.00041`.
- **Manual rubric:** without the two rubric features the model keeps about half the 15m signal, two thirds at 25m, and 83–88% late.

### Late game (`34m+`) by even-gold 35m rating

2026 games lasting `≥ 34m`, bucketed by the walk-forward even-gold 35m win probability:

| Quartile | Mean even-gold 35m win % | Games | Win rate over skill + gold expectation |
|---|---:|---:|---:|
| **Q1** | 39.7% | 651 | **−8.03 pp** |
| **Q2** | 47.4% | 651 | **−3.30 pp** |
| **Q3** | 52.9% | 651 | **+1.23 pp** |
| **Q4** | 60.8% | 651 | **+9.77 pp** |

Q4 − Q1: **+17.80 ± 2.64 pp** (`z = +6.7`) against a predicted spread of `21.1 pp`: the ordering is right, and global ESS normalization trimmed extreme overstatement from ~25% to ~15%.

---

## 3. Pick Ratings on 2026

The draft-engine yardstick: does the engine's rating of a pick predict how that pick does? A pick's rating is the mean pre-game logit change when the champion replaces the blue pick of its role in 150 sampled real drafts. It is compared, within role, against the champion-role's 2026 win rate over skill expectation (ridge multi-membership effect), for the `122` champion-roles with `≥ 80` picks in 2026.

| Ratings from | Weighted `r` | 95% bootstrap CI | Ten highest rated | Ten lowest rated |
|---|---:|---|---:|---:|
| **Walk-forward** (rating on the day of the pick) | **+0.417** | `[+0.226, +0.578]` | +2.63 pp | −0.98 pp |
| **Never refit after 2025** | **+0.257** | `[+0.042, +0.442]` | +0.49 pp | −0.82 pp |

---

## 4. Lane Matchups (`GD@15m`)

### 2026, walk-forward

Pair metrics over matchups with `n ≥ 20` games in 2026. "Champion hidden": that role's champion was hidden from a fit through 2025.

| Role | Game `r` | Game `r`, champion hidden | Pairs | Pair Spearman | Pair Spearman, champion hidden | Sign accuracy (`≥ 100g`) | Pair MAE |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Top** | +0.268 | +0.212 | 92 | +0.697 | +0.575 | 80.3% | 241g |
| **Jungle** | +0.231 | +0.204 | 88 | +0.732 | +0.636 | 87.9% | 158g |
| **Mid** | +0.197 | +0.131 | 106 | +0.750 | +0.465 | 88.9% | 151g |
| **Bot** | +0.111 | +0.061 | 99 | +0.408 | +0.078 | 75.4% | 163g |
| **Support** | +0.213 | +0.146 | 97 | +0.842 | +0.693 | 100.0% | 61g |

Lane predictions add nothing to pre-game win prediction beyond the team-level features, so they are not an input to it.

### Full corpus, shipped weights (in-sample)

`607` pairs with `n ≥ 50` across 2024–2026: Spearman **`+0.761`**, sign accuracy **`87.3%`**.

| Role | Pairs | Spearman | Sign accuracy (`≥ 100g`) | Pair MAE |
|---|---:|---:|---:|---:|
| **Top** | 116 | +0.753 | 81.8% | 212g |
| **Jungle** | 123 | +0.888 | 94.0% | 104g |
| **Mid** | 131 | +0.772 | 86.2% | 114g |
| **Bot** | 134 | +0.628 | 80.2% | 180g |
| **Support** | 103 | +0.805 | 97.7% | 66g |

---

## 5. Team Gold Trajectory on 2026 (walk-forward)

| Minute | Deconfounded Spearman | Deconfounded $R^2$ | Raw Spearman |
|---|---:|---:|---:|
| **10m** | +0.165 | +0.0288 | +0.194 |
| **15m** | +0.160 | +0.0246 | +0.193 |
| **20m** | +0.150 | +0.0210 | +0.180 |
| **25m** | +0.127 | +0.0154 | +0.150 |

---

## 6. Quintiles, Full Corpus, Shipped Weights (in-sample, raw win rate)

Raw Blue win rate is ~53.4% and includes team skill; these describe the shipped weights and are not a held-out test.

| | Games within `±1,200g` at 15m, by even-gold 25m rating (`n = 9,480`) | | All games, by pre-game rating (`n = 28,431`) | |
|---|---:|---:|---:|---:|
| **Quintile** | **Predicted** | **Actual** | **Predicted** | **Actual** |
| **Q1** | 39.8% | 43.67% | 46.3% | 48.73% |
| **Q2** | 46.0% | 48.47% | 48.6% | 50.63% |
| **Q3** | 50.2% | 51.11% | 50.0% | 54.20% |
| **Q4** | 54.2% | 53.96% | 51.4% | 54.12% |
| **Q5** | 60.6% | 57.54% | 53.6% | 59.40% |

---

## 7. 5v5 Feature Weights & Audit

Weights are the shipped ones. `w(15m)`/`w(35m)` price a feature **given the gold state** (sign-constrained); the pre-game weight prices it **marginally**, including the gold a draft tends to earn or give up, and is free-signed (cheap item economies win at equal gold but earn less: `item_econ_k_eff` flips sign). Four features are zero in the conditional model: `ench_fl_synergy`, `team_def_tools`, `team_ally_ehp_sust`, `team_zone_control`.

Audit columns use the fit through 2025 scored on 2026:
- **25m / 34m+ (mN):** log-loss lost in millinats when the feature is removed (`+` = it helps).
- **2026 / fit slope:** partial slope on 2026 over the slope on the fit window (`~1.0×` = clean retention).
- **Champ agree:** share of high-sample champions whose 25m residual direction agrees with the feature.

| Feature | `w(15m)` | `w(35m)` | Pre-game `w` | 25m (mN) | 34m+ (mN) | 2026 / fit slope | Champ agree | VIF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `team_utility_budget` *(manual rubric)* | +0.242 | +0.229 | +0.123 | +1.75 | +3.52 | +1.16× | 75% | 1.9 |
| `item_econ_k_eff` | +0.633 | +0.795 | −0.069 | +0.20 | +1.77 | +0.98× | 62% | 3.6 |
| `team_gold_elast` | −0.480 | −0.736 | −0.358 | −0.17 | +1.88 | +0.32× | 66% | 1.8 |
| `bot_ap_carry_tax` | +0.231 | +0.255 | +0.076 | +0.42 | +1.17 | +1.12× | 59% | 1.2 |
| `dmg_overinvest_tax` *(manual rubric)* | +0.179 | +0.137 | +0.042 | +0.61 | +0.87 | +1.44× | 75% | 2.9 |
| `global_reach` | −0.111 | −0.112 | −0.027 | +0.52 | +0.57 | +1.60× | 59% | 1.6 |
| `ranged_top_tax` | +0.058 | +0.096 | +0.020 | +0.07 | +1.00 | +0.49× | 59% | 1.4 |
| `high_cd_ult_budget` | +0.073 | +0.113 | +0.007 | +0.06 | +0.61 | +0.37× | 62% | 1.8 |
| `team_untargetable` | +0.047 | +0.049 | +0.008 | +0.35 | +0.13 | +0.47× | 59% | 1.7 |
| `team_summon_body` | +0.127 | +0.130 | +0.061 | +0.18 | +0.17 | +3.58× | 66% | 1.4 |
| `tank_shred_vs_fl` | +0.036 | +0.053 | +0.041 | +0.00 | +0.12 | +0.33× | 44% | 4.5 |
| `hyper_vs_fl_skew` | +0.007 | +0.022 | −0.015 | +0.05 | +0.23 | +0.66× | 53% | 5.9 |
| `assassin_burst_tax` | +0.055 | +0.077 | −0.011 | +0.28 | +0.00 | +1.01× | 69% | 4.9 |
| `team_aoe_ap_dps` | +0.073 | +0.065 | +0.038 | +0.49 | −0.21 | +0.82× | 56% | 2.5 |
| `sim_poke_edge` | +0.963 | +1.483 | +1.364 | +0.08 | +0.18 | +0.72× | 62% | 13.1 |
| `team_true_dmg` | +0.503 | +0.473 | +0.197 | +0.11 | +0.15 | +1.65× | 53% | 1.5 |
| `late_capstone` | +0.044 | +0.045 | −0.014 | +0.10 | +0.03 | +1.43× | 56% | 1.0 |
| `sim_hp_margin` | +0.000 | +0.102 | −0.069 | −0.01 | +0.07 | −1.63× | 59% | 13.0 |
| `assassin_vs_def_wall` | +0.000 | +0.008 | −0.034 | +0.00 | +0.00 | +0.20× | 62% | 4.2 |
| `zero_crit_hyper_tax` | +0.013 | +0.054 | +0.007 | +0.03 | −0.08 | +0.39× | 66% | 2.1 |
| `combat_dur_sust` | +0.082 | +0.085 | +0.067 | +0.10 | −0.18 | +3.26× | 56% | 1.6 |
| `aa_carry_scaling` | +0.027 | +0.038 | +0.020 | +0.01 | −0.10 | +0.40× | 62% | 2.2 |
| `frontline_arch` | +0.074 | +0.000 | +0.046 | +0.06 | −0.17 | +0.75× | 50% | 1.2 |
| `sup_is_tank_sup` | +0.062 | +0.013 | +0.026 | +0.15 | −0.29 | +1.26× | 50% | 2.1 |
| `dash_budget_tax` | +0.009 | +0.026 | −0.038 | +0.00 | −0.25 | +0.30× | 47% | 1.4 |
| `team_zone_control` | +0.000 | +0.000 | −0.052 | −0.18 | −0.39 | −9.29× | 44% | 1.3 |
| `team_stealth` | +0.101 | +0.075 | +0.038 | −0.13 | −1.15 | +0.40× | 56% | 1.2 |
| `sim_surv_diff` | +0.000 | +0.073 | −0.034 | — | — | — | — | — |
| `team_aoe_cc` | +0.008 | +0.000 | +0.012 | — | — | — | — | — |
| `ench_fl_synergy` | +0.000 | +0.000 | −0.056 | — | — | — | — | — |
| `carry_mono_dmg_tax` | +0.171 | +0.175 | +0.075 | — | — | — | — | — |
| `team_def_tools` | +0.000 | +0.000 | −0.061 | — | — | — | — | — |
| `ornn_masterwork` | +0.000 | +0.222 | +0.137 | — | — | — | — | — |
| `team_ally_ehp_sust` | +0.000 | +0.000 | −0.112 | — | — | — | — | — |

*(`—`: the feature had no weight in the fit through 2025.)*

---

## 8. Gold Leverage (`beta_gold`)

Win logit per `+1,000g` Blue team gold lead:

| Minute | `10m` | `15m` | `20m` | `25m` | `30m` | `35m` | `40m` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`beta_gold`** | 0.7055 | 0.5244 | 0.4782 | 0.4637 | 0.3507 | 0.1925 | 0.1251 |

---

## 9. Curated Scenarios (shipped weights)

| Scenario | Pre-game Blue % | Even 15m | Even 25m | Even 40m | Exp. GD@25m | Team Par@25m |
|---|---:|---:|---:|---:|---:|---:|
| Worlds G4 · Gen.G vs BLG | 56.4% | 55.4% | 50.6% | 48.2% | +1,134g | −44g |
| Zoe vs Azir Mid (Symmetric Mirror) | 49.4% | 45.6% | 45.7% | 45.4% | +1,233g | +360g |
| Ivern + Tank Sup vs Lee Sin | 45.4% | 53.1% | 59.7% | 55.3% | −1,152g | −835g |
| Ivern + Enchanter Sup (0-Frontline) | 45.4% | 54.6% | 63.7% | 62.7% | −1,089g | −1,204g |
| 4-AD Comp vs Double-Tank AP | 45.9% | 35.6% | 33.0% | 29.3% | +1,737g | +1,503g |
| Topside 3-AP Tax vs Balanced Dive | 51.7% | 58.1% | 57.8% | 59.5% | +714g | −677g |
| Scaling Clock · Jinx/Lulu vs Dive | 49.1% | 47.5% | 46.7% | 47.8% | +358g | +290g |

---

## 10. Known Limitations

- **The weights describe the current meta.** Pre-game draft value drifts between seasons; weights more than a few months old lose most of their pre-game signal (Section 2). Recalibrate when new games land.
- **Ratings rank picks pros already play.** Whether the engine can rate a pick nobody plays yet is untested at any useful sample size ([lessons.md](../lessons.md), Lesson 26).
- **Extremes are overstated** by about ~15% at even gold (Section 2).
- **Bot lane with the champion hidden (`+0.078` pair Spearman):** ADC lane gold is dominated by the support pairing and jungle pathing, not the ADC's own kit.
- **Raw champion scaling slopes (`WR ≥34m − WR ≤27m`):** un-deconfounded per-champion Spearman is `+0.128` (`122` champion-roles); raw short-vs-long win rates are confounded by team skill and snowballing.
- **Noisy tail features:** `team_stealth`, `team_zone_control`, `dash_budget_tax`, `sup_is_tank_sup` hurt the `34m+` slice.
