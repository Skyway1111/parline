# Methodology

Parline is a **mechanistic combat simulator paired with a domain-informed, regularized statistical model** for League of Legends drafting, lane gold trajectories, and 5v5 scaling.

For empirical validation, the manual-rubric ablation, and limitations, see [validation.md](validation.md). For iterative engineering notes, see [../lessons.md](../lessons.md).

---

## 1. Core Design Choices & Scope

1. **Kit-feature representation (no empirical win-rate lookup tables).** Regression models have zero fitted champion-ID dummy parameters (`β_champ = 0`) and zero historical matchup lookup tables. **Important disclosure:** two high-leverage inputs do incorporate human domain knowledge:
   - [champion_attributes.json](../data/champion_attributes.json): 346 human-authored ratings (`damage_budget` and `team_utility` for all 173 champions) scored from 2026 kit mechanics. An ablation removing these manual ratings is reported in [validation.md](validation.md#2-win-probability-on-2026).
   - Five explicit champion-rule handlers for mechanics a stationary combat dummy cannot capture (`Ornn` Masterwork ally upgrades, `Yuumi` untargetable attachment, `Fiora` directional vitals, `Dr. Mundo` CC-immunity canister, and `Senna` fasting bot-lane economy).
2. **Strict antisymmetry.** Every subsystem is evaluated on `Blue − Red` feature differences with zero intercept, guaranteeing `f(Blue, Red) = -f(Red, Blue)` and `P(Blue beats Red) + P(Red beats Blue) = 1`.
3. **Skill-deconfounded calibration.** Raw pro win rates and gold diffs confound draft strength with team/player skill and side advantage. Weights are fitted against fixed champion-blind skill/side/gold offsets so the model estimates conditional draft effects rather than which champions top teams pick.

---

## 2. Layer 1: Champion Representation

All 173 champions are encoded from three static artifacts in `data/`:

- **Multi-stage deterministic combat sweeps** ([calc_physics_v2.json](../data/calc_physics_v2.json)): Riot base stats, per-level growth, attack/spell/effective combat range, Season 2026 item gold costs, and deterministic combat simulations across 6 breakpoints:
  - `Lv 3` (0 items): `3.0s` short trade and `8.0s` all-in.
  - `Lv 6` (0 items): `3.5s` burst all-in and `10.0s` skirmish.
  - `1 / 2 / 3 / 4 items` (`Lv 9 / 13 / 16 / 18`): `10s` sustained output vs. squishy and vs. tank targets using kit-derived archetype builds (physical, magic, and true damage tracked separately pre-mitigation), plus per-ability simulated AoE raw damage (`k3_strict_aoe_raw`, `k3_strict_aoe_rm`, `k3_strict_aoe_dot_rm`, `k3_aoe_raw`) directly from the Rust kernel breakdown.
  - Derived ratios: gold-to-DPS elasticity, 2→4 item slope, tank-shred ratio, burst ratio, Lv6 ult spike, continuous simulated AoE splash (`aoe_splash`), cooldown-weighted slow control (`slow_score`), waveclear DPS, and jungle clear DPS/sustain.
- **Riot binary spell tags & parsed ability semantics** ([ability_features.json](../data/ability_features.json)):
  - Projectile behavior (`Trait_Ranged_Piercing`, `Trait_Ranged_StopsFirstHit`), area/terrain/zone control (including defensive no-cross zones derived from `effect_radius` + effect semantics), mobility (`Trait_PlayerSelectedDashDirection`, blinks, MS boosts), hard CC / displacement, AA resets, heals/shields, live-combat untargetability (excluding non-revive ally-removal ultimates and immobile post-death passives), non-assassin combat stealth, and persistent combat summons (`Trait_Pet` excluding `Trait_Trap` and `Trait_Ammo`).
- **Manual kit-budget rubric** ([champion_attributes.json](../data/champion_attributes.json)):
  - `damage_budget ∈ {1, 2, 3}` (pure tank/support → hybrid → primary damage carry).
  - `team_utility ∈ [1.0, 3.0]` (non-CC ally-enabling/utility tools; orthogonal to `team_aoe_cc`).

---

## 3. Layer 2: Mechanistic Simulator & Statistical Subsystems

Implemented in [src/parline/physics/engine.py](../src/parline/physics/engine.py) in pure NumPy.

### 1D Spatial-Temporal Combat Simulator

`_run_teamfight_sim` runs a vectorized 1D Lanchester-style combat approximation over `24 × 0.40s = 9.6s` (used to generate features for 1v1/2v2 early trades and 5v5 teamfights):

- **Targeting:** ranged carries target the nearest living defender; melee divers/assassins get a dive-offset bonus toward low-HP backline targets.
- **Movement & peel:** out-of-range units advance each tick, slowed by living enemy peel CC; hard CC also applies a DPS uptime reduction (`1 - clip(0.11 * enemy_peel_cc, 0, 0.48)`).
- **Hit reliability:** skillshot realization degrades with target dash/MS evasion and living enemy frontliners blocking `Trait_Ranged_StopsFirstHit` projectiles.
- **Mitigation & shred:** living allies apply armor/MR shred (flat + %) before individual % penetration, then standard League mitigation `100 / (100 + eff_res)`.
- **AoE splash & sustain:** carry AoE splashes across nearby living enemies; self-healing and enchanter ally-triage shielding replenish HP until death cutoff.

*Note on constants:* spatial parameters in `_run_teamfight_sim` (e.g., `0.11` peel uptime factor, `0.48` CC cap, `195.0` range falloff, `0.055` bodyblock penalty) are hand-set engineering approximations rather than fitted constants; downstream regression weights absorb their aggregate scale (and `sim_hp_margin` / `sim_surv_diff` are shrunk to `0.000` by L2/bounds in 5v5 while `sim_poke_edge` and Lv3/Lv6 1v1 margins carry positive weight).

### Four Calibrated Subsystems + Markov Resource Transitions (368 Weights + 7 `beta_gold` Slopes)

| Subsystem | Inputs | Output | Parameters |
|---|---|---|---|
| **A. 1v1 / 2v2 Role Lane Models** | 24 common + 3–6 role-specific kit/trade features per role | Predicted role `GD@15m` | 142 (`27–30` per role) |
| **B. Team Gold & Markov Transitions** | 16 team-gold features (+ 3 kit-curve/waveclear features for transitions); 34 fight features + 3 curve/waveclear features for `15m→25m` | Expected team gold (`10/15/20/25m`), early resource value `U_{0→15}`, mid-game transition `U_{15→25}` | 120 (`64` gold + `19` early + `37` mid transition) |
| **C. 5v5 Scaling & Teamfight Model** | 34 antisymmetric teamfight, counter, economy, role-slot, and kit-budget features + decayed `U_{15→25}` for `t < 25m` | 5v5 win logit at `(minute, gold_diff)` | 69 (`34 × 2` endpoints + `1` `markov_c15`) |
| **D. Pre-Game Model** | 50/50 blend of direct ridge logit on 34 even-gold 25m features and non-negative 3-stage Markov chain (`U_{0→15}`, `U_{15→25}`, `ev25`) | Pre-game draft win logit | 37 (`34` direct + `3` Markov stage weights) |

Plus 7 empirically fitted gold-leverage slopes `beta_gold(t)` at `10m–40m`.

The Markov transition layer treats a game as three sequential resource stages: **early resource generation** (`0→15m`, $U_{0\to 15} = V_{15} - \mathbb{E}[V_{15}\mid\text{Skill}]$), **mid-game resource conversion** (`15m→25m`, $U_{15\to 25} = V_{25} - \mathbb{E}[V_{25}\mid\text{Skill}, G_{15}, XP_{15}]$, assigning $\pm 4.0$ logit to games ending before 25m to eliminate survivorship bias), and **late even-gold combat** (`25m+`, Subsystem C). Because $V_t = \eta_{\text{win\_role\_}t}$ weights all five roles' gold and XP by empirical win leverage, fitting $U_{0\to 15}$ and $U_{15\to 25}$ captures dense continuous resource signal instead of noisy binary wins.

### Time-Varying 5v5 Logit & Gold-Par Equations

Let $\tau(t) = \operatorname{clip}\!\left(\frac{t - 15}{20},\, 0,\, 1\right)$ interpolate early (`15m`) to late (`35m+`) weights and $\delta(t) = \operatorname{clip}\!\left(\frac{25 - t}{10},\, 0,\, 1.5\right)$ decay the unrealized `15m→25m` transition:

$$w(t) = w_{\text{early}} + \tau(t)\,(w_{\text{late}} - w_{\text{early}})$$

At minute $t$ and Blue team gold lead $G$ (in gold), the 5v5 win logit is:

$$\operatorname{logit} P_{5\text{v}5}(\text{Blue}, \text{Red}, t, G) = X_{5\text{v}5}(t, G)^\top w(t) + c_{15}\,\delta(t)\,\hat{U}_{15\to 25} + \beta_{\text{gold}}(t) \cdot \frac{G}{1000}$$

When per-role gold diffs $g = (g_{\text{top}}, g_{\text{jng}}, g_{\text{mid}}, g_{\text{bot}}, g_{\text{sup}})$ are supplied, the gold tempo term weights each pocket by its 2024–2025 empirical leverage ratio $r = (0.87, 1.01, 1.00, 1.22, 0.90)$ normalized by typical role gold-diff share $s = (0.22, 0.20, 0.23, 0.26, 0.09)$:

$$\text{eff\_gold\_k}(g) = \frac{g^\top r}{(s^\top r)\cdot 1000}$$

- **Item economy (`item_econ_k_eff`)**: maps each role's gold clock at minute $t$ (plus Ornn Masterwork `+1,000g/ally` ramping Lv13→17) into completed legendary items using role-aware item costs.
- **Team Gold-Par $G^*(t)$**: solved via 10-iteration vectorized bisection over `[-9000g, +9000g]` such that $P_{5\text{v}5}(\text{Blue}, \text{Red}, t, G^*(t)) = 50\%$. Negative par means Blue can trail by that much gold and still hold estimated 50/50 odds.
- **Individual Role Gold-Par $G^*_{\text{role}}(t)$**: holds the other four roles at `0g` diff and solves for the single slot's break-even pocket diff using $\beta_{\text{role}}(t) = \beta_{\text{gold}}(t)\cdot r_{\text{role}}$.

---

## 4. Layer 3: Calibration & Validation

Implemented in [scripts/build_deconfounded_dataset.py](../scripts/build_deconfounded_dataset.py) and [scripts/calibrate_physics_laws.py](../scripts/calibrate_physics_laws.py).

1. **Champion-blind offsets ($\eta$):** pre-game team/player skill, side, and (for in-game horizons) actual role/team gold & XP produce fixed logistic offsets $\eta_{\text{15m}}, \eta_{\text{25m}}, \eta_{\text{30m+}}, \eta_{\text{34m+}}, \eta_{\text{pregame}}$. Champion identities never enter $\eta$. The skill models behind them are fitted on 2024–2025 (out-of-fold there) and applied to 2026.
2. **Recency-weighted fits:** every subsystem weights game $i$ by $2^{-(t_{\text{cut}} - t_i)/180\text{d}}$, scaled to sum to the effective sample size $(\sum \omega)^2 / \sum \omega^2$ so a fixed L2 penalty keeps its strength per independent game.
3. **Walk-forward validation:** weights are refit every 3 months from 2025-01-01 on the games before the cutoff, and each quarter is scored by the refit that precedes it. The shipped weights are the same fit on every game. Features were selected across development rounds with 2026 in view ([../lessons.md](../lessons.md)), so absolute 2026 numbers carry selection optimism.
4. **A/B (gold & Markov transitions):** ridge regressions on skill-deconfounded role/team gold and logit-space resource transitions ($U_{0\to 15}$, $U_{15\to 25}$). Lane and Markov transition L2 strengths are chosen by Leave-Champions-Out CV inside the fit window; `U_{0→15}` and `U_{15→25}` also output true LCO-OOF predictions so the 2nd-stage combiners never overfit seen champions.
5. **C (joint multi-horizon sign-constrained L-BFGS-B + Markov `15m` transition):**
   - Minimizes weighted logistic loss across four slices (`15m` $\tau=0$, `25m` $\tau=0.5$, `30m+` $\tau=0.8$, `34m+` $\tau=1.0$) with fixed offset $\eta$, normalizing stacked slice weights globally by the mean active slice weight (`~2.1`) so total loss weight matches `1.0 × ESS_games` without conditioning any game's early weight on its future duration:
     $$\mathcal{L}(w_e, w_l) = \sum_{i} \omega_i \log\!\left(1 + e^{-y_i(\eta_i + x_i^\top w(\tau_i))}\right) + \frac{\lambda_0}{2}\left(\|w_e\|_2^2 + \|w_l\|_2^2\right) + \frac{\lambda_1}{2}\|(w_l - w_e) \odot m\|_2^2$$
   - Columns are standardized by $\max_{t \in \{15,25,35\}} \operatorname{std}(X_t)$ on 2024–2025.
   - **Sign bounds:** `w >= 0` on features whose direction is known (preventing collinear sign inversions); free sign on two-sided tradeoffs (`global_reach`, `team_gold_elast`); `w_early = 0` on late-only mechanisms (`ornn_masterwork`, `assassin_vs_def_wall`).
   - $(\lambda_0, \lambda_1)$ is selected once, fitting 2024 and scoring 2025: half plain temporal log-loss, half 15-fold Leave-Champions-Out with L2 scaled to each fold's effective sample size.
   - Non-negative $c_{15} \ge 0$ (`l2 = 4000`, chosen on 2024–2025 LCO) is fitted on LCO-OOF $\hat{U}_{15\to 25}$ with offset $\eta_{15\text{m}} + \hat{c}_{15,\text{oof}}$ and applied with smooth decay $\delta(t)$ for $t < 25\text{m}$.
6. **D (pre-game):** 50/50 blend of (i) ridge logistic regression on the even-gold 25m features with offset $\eta_{\text{pregame}}$ (L2 strength selected like C's) and (ii) a non-negative 3-stage Markov combiner (`l2 = 1000`, chosen on 2024–2025 LCO) over LCO-OOF $(\hat{U}_{0\to 15}, \hat{U}_{15\to 25}, \hat{W}_{25}^{\text{even}})$.
7. **Late gold dilution:** `beta_gold` at `30m`, `35m`, and `40m` is a logistic fit of win on 25m gold among games reaching those durations.

---

## 5. Layer 4: Game Simulator & Draft Search

- **Coupled 0m–45m Game Simulator** ([src/parline/simulator.py](../src/parline/simulator.py)):
  - Combines baseline per-role gold drift (`0m→25m`) and 5v5 fight logits with empirically fitted 1-minute `5×5` per-role snowball transition matrices (`M_early`, `M_mid`, `M_late`) and correlated Cholesky noise (`L_early`, `L_mid`, `L_late`).
  - Steps through the Season 2026 objective schedule (`Drake #1–#7`, `Void Grubs`, `First Tower`, `Rift Herald`, `Baron #1–#3`, Dragon Soul, Elder) with fight-contest probabilities, gold/buff payoffs, and an empirically calibrated discrete-time `22m→45m` Nexus closing hazard (`sim_hazard`) incorporating quadratic game-time curvature, gold dominance, and symmetric team waveclear/range stalling physics.
  - **What-If scenarios:** baseline and intervened runs share **Common Random Numbers (CRN)** and **antithetic variates** to minimize Monte Carlo variance and preserve Blue↔Red antisymmetry. These deltas represent **model-implied counterfactual sensitivity** inside the simulator — not empirically identified real-world causal effects.
- **Draft Analysis Board & Fearless Bo5** ([src/parline/engine/draft_analysis_board.py](../src/parline/engine/draft_analysis_board.py), [draft_copilot.py](../src/parline/engine/draft_copilot.py), [fearless_bo5.py](../src/parline/engine/fearless_bo5.py)):
  - Scores full or partial drafts in milliseconds (~0.9 ms per counterfactual draft), runs multi-ply minimax search over candidate picks/bans, prices flex-pick ambiguity, and models Fearless Bo5 pool attrition across Games 1–5. Pick-by-pick shifts compare each pick against the model's highest-scored legal alternative in the same role; pre-game draft signal is real but small (see [validation.md](validation.md#3-pick-ratings-on-2026)), so read these as estimates, not verdicts.
