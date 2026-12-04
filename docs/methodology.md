# Methodology

Parline models League of Legends drafts, lane gold trajectories, and 5v5 scaling from first principles. Every prediction is a function of champion kit mechanics and universal physical laws — there are **zero champion-ID parameters** and **zero empirical matchup lookup tables**.

For the empirical benchmarks verifying this model, see [validation.md](validation.md). For ablation notes and modeling lessons discovered while building it, see [../lessons.md](../lessons.md).

---

## 1. Design Invariants

1. **Zero champion-ID memorization.** Champion representations are built with zero match or win-rate data. Only universal physical weights are calibrated on pro games.
2. **Strict antisymmetry.** Every subsystem is evaluated on `Blue − Red` feature differences with zero intercept, guaranteeing `f(Blue, Red) = -f(Red, Blue)` and `P(Blue beats Red) + P(Red beats Blue) = 1`.
3. **Skill-deconfounded calibration.** Pro win rates and gold diffs confound draft strength with team/player skill and side advantage. Weights are fitted exclusively against champion-blind skill/side/gold offsets so the physics model learns *draft* effects rather than which champions top teams pick.

---

## 2. Layer 1: Zero-Match-Data Champion Representation

All 173 champions are encoded from three static sources in `data/`:

- **Multi-stage deterministic combat sweeps** ([calc_physics_v2.json](../data/calc_physics_v2.json)): exact Riot base stats, per-level growth, attack/spell/effective combat range, item gold costs, and deterministic combat simulations across 6 breakpoints:
  - `Lv 3` (0 items): `3.0s` short trade and `8.0s` all-in.
  - `Lv 6` (0 items): `3.5s` burst all-in and `10.0s` skirmish.
  - `1 / 2 / 3 / 4 items` (`Lv 9 / 13 / 16 / 18`): `10s` sustained output vs. squishy and vs. tank targets using kit-derived archetype builds (physical, magic, and true damage tracked separately before mitigation).
  - Derived mechanical ratios: gold-to-DPS elasticity, 2→4 item slope, tank-shred ratio, burst ratio, Lv6 ult spike, waveclear DPS, and jungle clear DPS/sustain.
- **Riot binary spell tags & parsed ability semantics** ([ability_features.json](../data/ability_features.json)):
  - Projectile physics (`Trait_Ranged_Piercing`, `Trait_Ranged_StopsFirstHit`), area/terrain/zone control (including defensive no-cross zones derived from `effect_radius` + effect semantics), mobility (`Trait_PlayerSelectedDashDirection`, blinks, MS boosts), hard CC / displacement, AA resets, heals/shields, live-combat untargetability (excluding non-revive ally-removal ultimates and immobile post-death passives), non-assassin combat stealth, and persistent combat summons (`Trait_Pet` excluding `Trait_Trap` and `Trait_Ammo`).
- **Kit-budget rubric attributes** ([champion_attributes.json](../data/champion_attributes.json)):
  - `damage_budget ∈ {1, 2, 3}` (pure tank/support → hybrid → primary damage carry).
  - `team_utility ∈ [1.0, 3.0]` (non-CC team utility: ally buffs, heals/shields, saves, global vision/TP, terrain; orthogonal to `team_aoe_cc`).

---

## 3. Layer 2: Vectorized Mechanistic Physics (`PurePhysicsEngine`)

Implemented in [src/parline/physics/engine.py](../src/parline/physics/engine.py) in pure NumPy.

### Spatial-Temporal Lanchester Combat Simulator

`_run_teamfight_sim` runs a vectorized 1D combat simulation over `24 × 0.40s = 9.6s` (used for 1v1/2v2 early trades and 5v5 teamfights):

- **Front-to-back targeting:** ranged carries target the nearest living defender; melee divers/assassins receive a dive-offset bonus toward low-HP backline targets.
- **Movement & peel:** out-of-range units advance each tick, slowed by living enemy peel CC; hard CC also applies a DPS uptime lockout (`1 - clip(0.11 * enemy_peel_cc, 0, 0.48)`).
- **Hit reliability:** skillshot realization degrades with target dash/MS evasion and living enemy frontliners blocking `Trait_Ranged_StopsFirstHit` projectiles.
- **Mitigation & shred:** living allies apply armor/MR shred (flat + %) before individual % penetration, then standard League mitigation `100 / (100 + eff_res)`.
- **Carry AoE splash & sustain:** damage-carry AoE splashes across nearby living enemies; self-healing and enchanter ally-triage shielding (`HSP × AH`) replenish HP pools until permanent death cutoff.

### Four Calibrated Subsystems (275 Subsystem Weights + 7 `beta_gold` Slopes = 282 Total)

| Subsystem | Inputs | Output | Parameters |
|---|---|---|---|
| **A. 1v1 / 2v2 Role Lane Physics** | 24 common + 3–5 role-specific kit/Lanchester features per role | Predicted role `GD@15m` | 141 (`27–29` per role) |
| **B. 5v5 Team Gold Trajectory** | 5 predicted lane `GD@15m`, 2v2/3v3 skirmish margins, global reach, waveclear, mobility, early 5v5 HP/poke, 15m item economy | Expected team gold diff at `10m, 15m, 20m, 25m` | 64 (`16 × 4`) |
| **C. 5v5 Scaling & Teamfight Physics** | 33 antisymmetric teamfight, economy, role-slot, and power-budget laws | 5v5 win logit at `(minute, gold_diff)` | 66 (`33 × 2` endpoints; 25 active) |
| **D. Pre-Game Draft Combiner** | `[even25, even35, exp_gd15 / 1000, exp_gd25 / 1000]` | Pre-game draft win logit | 4 |

Plus 7 empirically fitted gold-leverage slopes `beta_gold(t)` at `10m–40m`.

### Time-Varying 5v5 Logit & Gold-Par Equations

Let $\tau(t) = \operatorname{clip}\!\left(\frac{t - 15}{20},\, 0,\, 1\right)$ smoothly interpolate early (`15m`) to late (`35m+`) weights:

$$w(t) = w_{\text{early}} + \tau(t)\,(w_{\text{late}} - w_{\text{early}})$$

At minute $t$ and Blue team gold lead $G$ (in gold), the 5v5 win logit is:

$$\operatorname{logit} P_{5\text{v}5}(\text{Blue}, \text{Red}, t, G) = X_{5\text{v}5}(t, G)^\top w(t) + \beta_{\text{gold}}(t) \cdot \frac{G}{1000}$$

When per-role gold diffs $g = (g_{\text{top}}, g_{\text{jng}}, g_{\text{mid}}, g_{\text{bot}}, g_{\text{sup}})$ are supplied, the gold tempo term weights each pocket by its empirical leverage ratio $r = (0.87, 1.01, 1.00, 1.22, 0.90)$ normalized by typical role gold-diff share $s = (0.22, 0.20, 0.23, 0.26, 0.09)$:

$$\text{eff\_gold\_k}(g) = \frac{g^\top r}{(s^\top r)\cdot 1000}$$

- **Item economy (`item_econ_k_eff`)**: maps each role's gold clock at minute $t$ (plus Ornn Masterwork `+1,000g/ally` ramping Lv13→17) into completed legendary items using role-aware item costs (e.g., flexing a tank support to a solo lane switches from support economy to solo-lane item cost).
- **Team Gold-Par $G^*(t)$**: solved via 10-iteration vectorized bisection over `[-9000g, +9000g]` such that $P_{5\text{v}5}(\text{Blue}, \text{Red}, t, G^*(t)) = 50\%$. Negative par means Blue can trail by that much gold and still hold 50/50 odds.
- **Individual Role Gold-Par $G^*_{\text{role}}(t)$**: holds the other four roles at `0g` diff and solves for the single slot's break-even pocket diff using $\beta_{\text{role}}(t) = \beta_{\text{gold}}(t)\cdot r_{\text{role}}$.

---

## 4. Layer 3: Skill-Deconfounded Calibration

Implemented in [scripts/build_deconfounded_dataset.py](../scripts/build_deconfounded_dataset.py) and [scripts/calibrate_physics_laws.py](../scripts/calibrate_physics_laws.py).

1. **Temporal split:**
   - **Train:** `2024-04-01 → 2025-12-31` (deconfounders trained strictly out-of-fold via temporal block CV).
   - **Holdout:** `2026-01-01 → 2026-11-28` (untouched during feature/regularization selection and fitting).
2. **Champion-blind offsets ($\eta$):** pre-game team/player skill, side, and (for in-game horizons) actual role/team gold & XP produce fixed logistic offsets $\eta_{\text{15m}}, \eta_{\text{25m}}, \eta_{\text{30m+}}, \eta_{\text{34m+}}, \eta_{\text{pregame}}$. Champion identities never enter $\eta$.
3. **Joint multi-horizon sign-constrained L-BFGS-B:**
   - Minimizes weighted logistic loss across four slices (`15m` $\tau=0$, `25m` $\tau=0.5$, `30m+` $\tau=0.8$, `34m+` $\tau=1.0$) with fixed offset $\eta$:
     $$\mathcal{L}(w_e, w_l) = \sum_{i} \omega_i \log\!\left(1 + e^{-y_i(\eta_i + x_i^\top w(\tau_i))}\right) + \frac{\lambda_0}{2}\left(\|w_e\|_2^2 + \|w_l\|_2^2\right) + \frac{\lambda_1}{2}\|(w_l - w_e) \odot m\|_2^2$$
   - Columns are standardized by $\max_{t \in \{15,25,35\}} \operatorname{std}(X_t)$ so late-ramping features are not over-penalized.
   - **Physical sign bounds:** `w >= 0` on all known positive-causal mechanisms (preventing collinear sign flips); free sign only on genuinely two-sided tradeoffs (`global_reach`, `team_gold_elast`); `w_early = 0` on late-only mechanisms (`ornn_masterwork`, `assassin_vs_def_wall`).
   - **Regularization tuning:** $(\lambda_0, \lambda_1)$ is chosen solely inside 2024–2025 by minimizing a 50/50 blend of `2024 → 2025` temporal validation log-loss and internal **5-fold Leave-Champions-Out (LCO)** log-loss.
4. **Empirical late gold dilution:** `beta_gold` at `30m`, `35m`, and `40m` is fitted directly on 2024–2025 training games reaching those durations (capturing diminishing marginal gold value as inventories approach 6 items).

---

## 5. Layer 4: Game Simulator & Draft Search

- **Coupled 0m–45m Game Simulator** ([src/parline/simulator.py](../src/parline/simulator.py)):
  - Combines `PurePhysicsEngine` baseline per-role gold drift (`0m→25m`) and 5v5 fight logits with empirically fitted 1-minute `5×5` per-role snowball transition matrices (`M_early`, `M_mid`, `M_late`) and correlated Cholesky noise (`L_early`, `L_mid`, `L_late`).
  - Steps through the Season 2026 objective schedule (`Drake #1–#7`, `Void Grubs`, `First Tower`, `Rift Herald`, `Baron #1–#3`, Dragon Soul, Elder) with fight-contest probabilities, gold/buff payoffs, and a late-game Nexus closing hazard.
  - **Causal What-Ifs:** baseline and intervened runs share **Common Random Numbers (CRN)** and **antithetic variates** so user interventions (solo kills, lane gold shifts, forced objectives, teamfight swings) produce low-variance, strictly antisymmetric causal deltas.
- **Draft Analysis Board & Fearless Bo5** ([src/parline/engine/draft_analysis_board.py](../src/parline/engine/draft_analysis_board.py), [draft_copilot.py](../src/parline/engine/draft_copilot.py), [fearless_bo5.py](../src/parline/engine/fearless_bo5.py)):
  - Scores full or partial drafts in milliseconds using batched `PurePhysicsEngine` evaluations (130 counterfactual drafts in ~104 ms), runs multi-ply minimax search for candidate picks/bans, prices flex-pick ambiguity, and models Fearless Bo5 pool attrition across Games 1–5.
