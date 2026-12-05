# Lessons for Modeling League of Legends from First Principles

Core modeling principles distilled from building, calibrating, and stress-testing Parline's first-principles physics engine against 28,431 pro games (2024–2026).

---

## 1. Deconfound the Target Before Calibrating Anything
Raw pro win rates and gold diffs confound **champion strength** with **team/player skill**, side advantage, and draft selection bias. A weak champion picked disproportionately by top teams looks strong; a strong counterpick picked by underdogs looks weak.
- **Rule:** Build champion representations with **zero empirical match data** (combat calculator + Riot game files), then calibrate only a small set of *universal physical weights* against skill-deconfounded residuals (fixed team + player rating offsets).
- **Guard the upstream ratings:** Any bug in the empirical team/player models (in-sample CV leakage, Tier-2 cross-pool inflation, blind-pick SQL joins, un-decayed sample shrinkage, or sign-flipped snapshot features) silently bends the physics curve you fit to.
- **Check universality with Leave-Champions-Out (LCO):** Time-split OOS (train 2024–2025, test 2026) still shares champions. **20-fold LCO** (holding entire champions out of training) catches a law that memorizes 2–3 champions, but each test game still has nine seen champions, so a flag that labels one champion passes it (Lesson 26).

## 2. Constrain Causal Physical Laws by Sign
Unconstrained regularized regression on collinear features will silently **invert the sign** of weaker or rarer mechanisms while aggregate log-loss looks fine.
- **Rule:** Parameterize time-varying 5v5 weights directly at endpoints `(w_early, w_late)` and enforce box bounds (`w ≥ 0`) on every mechanism whose causal direction is known (frontline presence, mixed damage, enchanter×frontline synergy, tank shred, durability, true damage, defensive tools). Leave only genuinely two-sided tradeoffs (e.g. global ultimates trading early tempo for late combat power) free-signed.
- **Example:** Unconstrained Ridge flipped `frontline_arch` and `carry_mono_dmg_tax` negative, causing Ivern's partner card to recommend **6 enchanter supports** (which actually win `22.2%` / `-30.7pp` in pro play) and penalize crit ADCs. Adding sign bounds immediately fixed partners *and* improved strict 2026 OOS validation.

## 3. Gold Is a Proxy for Discrete Item Breakpoints, Not Linear Power
Treating item count as naive continuous `gold / item_cost` misses two real mechanics of League's item economy — and evaluating a raw step function at a fixed clock timestamp introduces a third pitfall:
- **Phase-averaged sawtooth & dead-component drag:** Roughly ~45% of a legendary item's combat impact lives in its completed passive/active (Moonstone chain bounce, Redemption active, IE crit multiplier, Sterak's lifeline), not its raw component stats. However, evaluating a hard step `floor(k) + c * frac(k)` at a deterministic clock timestamp (`15:00`, `25:00`) creates **aliasing noise** (`2.98` vs `3.02` items) because real fight gold fluctuates by `±1,200g`. Averaging a sawtooth over random fight-gold phase yields the clean closed form `k_lin - 0.5 * (1 - c)` (vanishing at full build): zero timestamp aliasing, while preserving exact **dead-component drag** (lower for multiplicative enchanter components like Forbidden Idol `c ≈ 0.70` than flat stat sticks `c ≈ 0.55`, and ~470g lower total uncompleted drag on `2,217g` support items than `3,150g+` carry items).
- **Keep draft item-economy orthogonal to actual gold diff:** During calibration against fixed Skill+Gold offsets, feeding actual team gold diff into `item_econ_k_eff` injects `2.3×` redundant variance already absorbed by the gold offset and drives the learned weight to zero. Evaluating item-cost completion efficiency at even gold restores a `+4.5σ` to `+5.6σ` signal.

## 4. Team Gold-Par and Individual Role Gold-Par Answer Different Questions
A champion's **Team Gold-Par** (`-630g` at 35m) spreads gold across all 5 players. Because 4 teammates still buy standard 3,200g items, team gold-par compresses how much deficit a cheap-economy champion can absorb personally.
- **Rule:** Always distinguish **Team Gold-Par** (5v5 gold lead needed) from **Individual Role Gold-Par** (holding the other 4v4 lanes at `0g` and varying *only* that champion's pocket, weighted by empirical role gold leverage and champion gold elasticity).
- **Consequence:** Low-economy utility/tank slots (`Ivern`, `Ornn`, `Lulu`) have `|Role Par| > |Team Par|` (they can bleed more gold solo than across the team). High-leverage carries (`Jinx`, `Ezreal`) flip: `|Role Par| < |Team Par|` because gold directly in the ADC's pocket swings 5v5 fights harder than team-average gold.

## 5. Physical Stat Exchange Rates Depend on Lane Geometry
The same champion attribute has completely different gold value depending on lane length, wave cadence, and PvE structure.
- **Rule:** Never force one global lane weight across all 5 roles. Calibrate role-specific physical exchange rates.
- **Example:** `+150` attack range is worth **`+142g` Top**, **`+125g` Jng**, **`+89g` Bot**, but only **`+21g` Mid** (where a short lane makes piercing waveclear and *not* being a melee frontliner dominate basic-attack range).

## 6. Separate Economy Archetypes Before Aggregating Team Metrics
Averaging carry-oriented stats across all 5 slots corrupts both carries and utility champions.
- **Rule:** Mask carry metrics (`tank_shred_ratio`, carry damage mix) to actual damage carries, and cap enchanter `gold_elast` to support-item economy.
- **Why:** Otherwise an enchanter jungler like Ivern falsely drags down his ADC's tank-shred score and gets penalized for "carry gold-greed" simply because `2,675 / 1,198` (tiny base damage) looks like a high damage-scaling ratio. Similarly, melee AP skirmishers (`Gwen`) must be simulated on their real omnivamp/HP progression (`Nashor's + Riftmaker + Zhonya's`), not ranged glass-cannon mage builds (`Shadowflame`).

## 7. Don't Bury Major Combat Axes Inside Low-Weight Sub-Simulators
If a distinct combat axis only feeds into a composite sub-simulator whose calibrated weight shrinks toward zero, that entire axis silently disappears from the model.
- **Rule:** Expose major orthogonal survival/scaling axes explicitly and let OOS + LCO validation price them:
  - **Combat durability steroids & in-combat self-healing** (bonus Armor/MR/DR buffs + omnivamp/drain healing — huge late-game OOS driver).
  - **True damage share** (bypasses late Armor/MR scaling cleanly).
  - **Persistent frontline summon bodies ("5.5v5")** scaled by level and AP (Daisy `1,000 → 4,400 HP`, `30 → 90 AR/MR`; Tibbers), bounded tightly when few champions share the trait so it doesn't overfit LCO.
  - **Ability Haste × Heal/Shield Power** multiplication for enchanters (4 support items cut cooldowns ~40% *and* multiply shield size ~1.6×).
  - **Semantic zone/vision control:** Riot's `.bin` trait tags alone miss defensive "no-cross" zones (`Gwen W`, `Xin R`, `Akali W`, `Senna E`, `Yasuo W`). Derive them universally from `effect_radius` + effect semantics (`untargetable`/`invuln`/`projectile_block`/`stealth` + terrain creation + persistent AoE).

## 8. Base Armor vs. Base MR Makes Resistance Stacking Asymmetric
Incoming damage shaved off by +1 Armor vs. +1 MR is governed by:
$$\frac{-\partial D / \partial R}{-\partial D / \partial A} = \frac{M}{P} \cdot \left(\frac{100 + A}{100 + R}\right)^2$$
At standard Lv 16 base stats (`A ≈ 95`, `R ≈ 55`, plus MR costing 18g vs. Armor 20g), MR is **~1.75× more gold-efficient** on a `50/50` raw split — true break-even is ~`61% raw AD / 39% raw AP`.
- **Display vs. simulation:** Keep **pre-mitigation raw damage** inside the 5v5 simulator (so the defender's real Armor/MR aren't double-counted), while noting that public post-game stats (e.g. League of Graphs) report **post-mitigation** splits where Armor shrinks physical share ~10pp relative to magic.

## 9. Sound Theory Still Has to Beat the Baseline Out-of-Sample
A physically true refinement can fail to improve predictions if pro drafts rarely enter the regime where it fires (selection bias), or if it adds variance to a higher-leverage term.
- **Rule:** A/B test every physics change on strict OOS log-loss + LCO. Keep what improves accuracy (sawtooth completions, combat durability/sustain, true damage, defensive no-cross zones); immediately revert what doesn't (defender-aware resistance skew didn't beat the baseline because pro teams almost never draft true mono-damage comps).

## 10. Audit Weird Boundary Champions to Catch What Aggregate Metrics Hide
Aggregate metrics (`r`, `ΔLL`, quintiles) are forgiving of canceling errors. The fastest way to uncover broken modeling assumptions is to inspect **archetype-breaking boundary champions** (`Ivern`, `Gwen`, `Ornn`, `Senna`, `Pyke`, `Azir`, `Kayle`, `K'Sante`, `Karthus`, `Kai'Sa`, `Rakan`, `Yuumi`) and ask whether their scaling curve, gold-par, item progression, and best/worst partners match domain reality. Every single boundary mismatch almost always traces back to a generalizable missing physical law that improves the entire 173-champion roster once fixed.

## 11. Fix Kit Classification & Silent Data Bugs Before Adding Complexity
No downstream physical law can compensate for simulating champions on the wrong items or roles.
- **Rule:** Audit the entire roster's archetype and role-flag assignments whenever OOS plateaus.
- **Real bugs that cost massive OOS accuracy:**
  - Python `ar.get("abilityReliance", 50) or 50` silently converted `0%` ability-reliance pure auto-attackers (`Twitch`, `Vayne`, `Samira`) into `50%` `Trinity + Muramana` casters.
  - Using post-item Armor (`k3_ar >= 110`) to infer `is_frontliner` leaked `Zhonya's` AP carries (`Sylas`, `Diana`, `Gwen`, `Kassadin`) into tanks — which then masked them out of carry damage shares and triggered fake mono-AD penalties.
  - Pure HP-scaling tank-juggernauts with zero AD and zero AP ratios (`Dr. Mundo`) must be classified as `tank` (`Sunfire/Jak'Sho`), not `Trinity Force` bruisers.
  - Misclassifying `Kai'Sa` as an AP mage (`83%` magic), `Gnar` as a Sunfire tank, `Rakan` as a Nashor's skirmisher, `Azir`/`Kayle` without AA-hypercarry credit, and ranged mages (`Karthus`, `Viktor`, `Taliyah`, `Anivia`) into omnivamp `Riftmaker` bruisers.
  - Fixing these universal rules alone — without adding a single parameter — cut 2024→2025 validation log-loss by `-0.00118` and drove +60–70% OOS gains.
- **Rare unique-kit exceptions:** Keep almost all rules universal; reserve individual kit rules strictly for literal game mechanics a stationary combat dummy cannot trigger (`Yuumi` permanently untargetable/attached so her personal HP bar is irrelevant; `Fiora` directional Vital procs for `% max-HP` true damage & healing; `Dr. Mundo` passive CC-immunity canister).

## 12. Separate Single-Target Burst Collapse From Multi-Target AoE AP Carries
Not all high-burst magic/ability carries age the same in 5v5:
- **Assassins & single-target pick kits collapse at equal gold (`-5σ` to `-6σ`):** `LeBlanc`, `Akali`, `Ahri`, `Pyke`, and `Nocturne` are snowball tempo champions that get bricked by organized 5v5 peel, shields, and AoE CC (`assassin_burst_tax`).
- **Sustained multi-target AoE AP carries scale in 5v5 (`team_aoe_ap_dps`):** Non-assassin AP carries with persistent AoE zones, wide-area ultimates, and multi-target splash (`Orianna`, `Rumble`, `Cassiopeia`, `Aurelion Sol`, `Viktor`, `Hwei`, `Brand`) melt front-to-back formations — modeling this continuously (rather than binary) AND exempting AoE-ult/persistent-AoE mages from the single-target burst penalty improved every 2026 OOS horizon (`15m -0.00277`, `25m -0.00324`, `30m+ -0.00816`, `34m+ -0.00872`) and Zero-Shot LCO (`LCO25 -0.00246`, `LCO34 -0.00722`).

## 13. Separate Pure Tanks, Stackers, and Lane-Bully Frontliners in 1v1 Lane Physics
A 5v5 `is_frontliner` tag rightly groups melee juggernauts (`Renekton`, `Darius`, `Olaf`, `Aatrox`) with tanks (`Ornn`, `Shen`, `Malphite`, `Dr. Mundo`, `Maokai`) — **but in 1v1 laning they behave oppositely**:
- Pure tanks (`is_tank`: `r = -0.20` Top, `-0.26` Jng) and infinite stackers (`is_stacker`: `r = -0.18` Bot) systematically concede early farm (`-200g` to `-500g`), while juggernauts and high-tempo jungle assassins (`is_assassin`: `Qiyana`, `Zed`) generate early leads.
- Separating `is_tank`, `is_stacker`, and `is_assassin` in `LANE_COMMON_FEATURES` lifted 2026 OOS Team GD R² by **+15–20%** across 10m–25m and pushed large-n 1v1 matchup accuracy to **`r = +0.793` (`92.1%` sign acc, Jng `r = +0.904`)**.

## 14. Teamfight Auto-Attack Scaling Follows 2D Threat Geometry ($R^2$)
In 5v5 teamfights, an auto-attack hypercarry's safe DPS uptime and reachable threat zone scale with the **area** of their attack range ($\propto R^2$), not linearly with $R$.
- **Rule:** Weight sustained AA hypercarry scaling (including magic-damage AA carries like `Azir` and `Kayle`) by `(combat_rng / 600)^2`, cleanly separating 650+ range carries (`Caitlyn`, `Jinx`, `Tristana`, `Kog'Maw`, `Azir`) from 500-range skirmishers (`Lucian`, `Samira`).

## 15. Pro Pregame Drafts Approximate a Nash Equilibrium; Conditioning on Gold Breaks It Open
Pro teams do not draft randomly: they actively trade early gold generation (`exp_gd15/25`) against late even-gold teamfight scaling (`even25/35`).
- **Rule:** Never feed season-meta biases (like raw team AP share, which swung between 2024–2025 and 2026) or double-counted comp tags into a pregame combiner. Use a lean, heavily LCO-regularized combiner over pure physics (`even25`, `even35`, `exp_gd15`, `exp_gd25`).
- **Consequence:** Pregame draft log-loss gain over team skill is naturally small (`-0.00026`), whereas conditioning on actual game gold at `15m–34m+` breaks the early-vs-late equilibrium open and amplifies the same physics signal by **~40×** (`-0.00548` at 15m → `-0.01031` at 34m+).
- **Tune regularization with LCO:** Selecting L2 regularization via internal **5-fold Leave-Champions-Out** (blended with temporal val) prevents overfitting to small champion subclasses and simultaneously improves both strict 2026 OOS and unseen-champion LCO.

## 16. Role-Slot Structural Geometry Matters Independently of Team Totals
Drafting an archetype in the wrong lane slot creates structural deficits at equal gold that 5-slot averages hide:
- **Ranged Top (`ranged_top_tax`):** Picking a ranged champion Top (`Gnar`, `Jayce`, `Kennen`, `Twisted Fate`, `Aurora`) sacrifices melee sidelane/frontline presence — strong `-3.0σ` to `-3.6σ` deficit at equal gold (`w = +0.094 → +0.159` from 15m → 35m).
- **AP Mage Bot (`bot_ap_carry_tax`):** Picking an AP mage Bot (`Ziggs`, `Seraphine`, `Karthus`, `Hwei`) sacrifices sustained physical Baron/tower DPS (`w = +0.126 → +0.234` late).
- **Dedicated Tank Support (`sup_is_tank_sup`) & Zero-Hypercarry Tax (`zero_crit_hyper_tax`):** A frontline engage/peel tank in the low-income Support slot and having at least one sustained AA/crit hypercarry on the 5-man roster are both concave structural requirements that generalize strongly in Zero-Shot LCO.

## 17. Pro Objective Cadence Unlocks Riot's High-CD Ultimate & Power-Budget Laws
Riot balances champion kits around a fixed total power budget across mobility, pure damage, utility, and cooldowns — and organized pro play exploits specific axes of that budget:
- **High-CD Ultimate Arbitrage (`high_cd_ult_budget`):** Pro Dragon/Baron fights occur every ~2–3 minutes, so `120s–160s` teamfight ultimates (`Ornn`, `Maokai`, `Galio`, `Shen`, `Kindred`, `Orianna`, `Rumble`, `Sivir`, `Milio`) are up for every decisive objective fight, delivering Riot's full long-CD power budget without paying the skirmish downtime tax (`LCO34` jumped `+18%` from `R_cooldown` alone).
- **Target-Acquisition Resets & Pet Bodies:** Untargetability/invulnerability (`af_untargetable`), invisibility (`bin_stealth`), movement-speed kiting (`af_ms_boost`), and Riot `Trait_Pet` summons/clones/turrets (`bin_pet`) disrupt enemy focus-fire and skillshot targeting in 5v5.
- **Dash & Pure-Damage Over-Investment Taxes:** Kits spending heavy power budget on dashes (`bin_dash`) or teams stacking pure damage ratings (`attr_dmg`) at the expense of utility (`attr_util`) and lockdown (`max_lockdown_cc`) consistently underperform at equal gold in organized 5v5s.

## 18. Stop Hillclimbing When the Majority of Principled Hypotheses Turn Null/Negative
Systematic multi-round residual auditing (Rounds 1–5) drove strict 2026 OOS log-loss from `-0.00137 / -0.00172 / -0.00590 / -0.00728` to **`-0.00548 / -0.00454 / -0.01007 / -0.01031`** (and 20-fold Zero-Shot LCO to **`-0.00354 / -0.00953`**). By Round 6, `0/8` remaining hypotheses passed both validation and LCO (`6/8` literally null or negative) — a clear signal that the universal kit-physics frontier has been reached and further feature additions risk overfitting rather than uncovering new League fundamentals.

## 19. Flex-Champion Item Economy Follows the Role Played, and Traps Are Not Summon Bodies
Inspecting extreme-par outliers exposed two universal classification leaks that hurt both interpretability and OOS accuracy:
- **Symmetric role-aware `item_cost`:** Lowering solo tanks to `2,300g` when they flex *into* Support without raising `tank_sup` / `enchanter` flexes when they move *out* of Support gave `Maokai Top`, `Tahm Kench Top`, `Seraphine Bot`, `Karma Top/Mid`, and `Senna Bot` fake `2,217–2,233g` support-item economy in farming lanes. Mapping `tank_sup → 2,817g` solo / `2,600g` jungle and farming-lane enchanters to `2,800g` AP (`3,050g` for physical marksman-enchanters like `Senna Bot`, keeping `2,217g` only in Support and Jungle `Ivern`) doubled the learned sharpness of `item_econ_k_eff` (`+0.332 → +0.610` at 25m).
- **Separate `Trait_Trap` and `Trait_Ammo` from `Trait_Pet`:** In Riot's `.bin.json`, `MaokaiE` carries both `Trait_Trap` and `Trait_Pet` (the only trap in League with `Trait_Pet`), `MalzaharW`/`MalzaharWCancel` double-counted `bin_pet = 2.0`, and `AzirW`/`HeimerdingerQ` are ammo-based extensions rather than persistent combat bodies. Filtering `Trait_Pet` to exclude `Trait_Trap`/`Trait_Ammo`, clamping to boolean `0/1`, and restoring `Yorick` Maiden eliminated fake summon inflation on `Maokai` and `Malzahar` while pushing **every** strict 2026 OOS and Zero-Shot LCO metric to new records: `15m -0.00561`, `25m -0.00462`, `30m+ -0.01025`, `34m+ -0.01052`, `PREGAME -0.00040` (+54%), and `20-fold LCO 25m -0.00360 / 34m -0.00973`.

## 20. Derive Late-Game Gold Dilution Empirically, and Inject Free-Stat Passives Directly Into Economy Physics
Hand-extrapolating late-game `beta_gold` (`35m=0.280`, `40m=0.215`) severely compressed 35–40m gold par lines because gold's marginal win-rate leverage decays sharply as teams approach item cap (`2024–25` empirical: `30m=0.368`, `35m=0.205`, `40m=0.133` floored against 15m measurement attenuation). Likewise, fitting a rare 1-champion passive like Ornn Masterwork as a separate L2-regularized dummy (`~6%` game prevalence) crushed its weight (`+0.156` logit) and even inverted its time slope via 25m standardization.
- **Rule:** Inject literal free-stat passives (`Ornn` Masterwork `+1,000g/ally` ramping Lv13→17 and breaking the standard item-slot cap) directly into `item_econ_k_eff` and combat-stage gold, standardize features by `max_t std(X_t)`, balance multi-horizon sample weights for `25m`'s lower Fisher info, and derive late `beta_gold` empirically from training data.
- **Result:** `ornn_masterwork`'s redundant residual weight dropped to `~0`, Ornn Top's `35m` Team Par moved from `−1,040g` to **`−1,986g`** (matching his real `n=543` pro `34m+` empirical par of `−2,392g`), `T1 (Ornn/J4/Viktor/Yunara/Lulu) vs KC` moved to **`−2,635g` @ 35m / `−3,975g` @ 40m**, all 2026 calibration slopes sit near `1.00`, and **every strict 2026 OOS & LCO metric hit new all-time records**: `15m -0.00573`, `25m -0.00467`, `30m+ -0.01058`, `34m+ -0.01089`, `PREGAME -0.00045`, and **20-fold Zero-Shot LCO broke `-0.010` (`25m -0.00372`, `34m -0.01002`)**.

## 21. Ruthlessly Ablate Hand-Set "Vibe" Constants — Deleting Fake Adjustments Beats Adding Clever Ones
Auditing remaining hand-set constants on strict 2026 OOS + 20-fold LCO showed that three hand-crafted "clever" adjustments were actively hurting or adding dead complexity:
- **Kept (deleted vibes, improved OOS + LCO):**
  1. Removed hand-set `ge_mult` (`[0.72, 1.25]`) in `solve_role_gold_par` (testing `role_GD25 × gold_elast` directly on 2026 OOS *worsened* log-loss by `+0.000211`) and updated `_ROLE_BETA_RATIO` to 2024–25 empirical `(0.87, 1.01, 1.00, 1.22, 0.90)`.
  2. Removed the hand-set `0.28` enchanter `gold_elast` cap AND the `0.70/0.55` component-drag hack from `item_econ_k_eff` — pushing strict 2026 OOS to **`25m -0.00476`**, **`30m+ -0.01068`**, **`34m+ -0.01100`** (breaking `-0.0110`!) and lifting 20-fold LCO.
- **Discarded (failed OOS/LCO):** Splitting `frontline_arch` into 3 sparse dummies (hurt `LCO34` by `0.00088`), unbundling `ench_fl_synergy`/`carry_mono_dmg_tax` (hurt `30m`/`34m`), and replacing `_ROLE_GOLD_CLOCK` with raw mixed win+loss DB `totalgold` (hurt `34m` by `0.00069`).

## Lesson 22: Assassin Defense Wall, Global Ult Cooling & Multiplicative AoE Stackers
- **Diagnosis from per-champion 25m residuals (`N=23,696`):** `Qiyana Jng` (`−6.09pp`, double-counted `bin_stealth = 2.0`), `Aurelion Sol Mid` (`+7.33pp`), `Smolder` (`+3.5–5.3pp`), `Twisted Fate Mid` (`−6.61pp`), and `Senna Bot` (`+1.21 mN` LL hurt) exposed 4 mechanistic gaps.
- **Kept (strict new records across ALL 2026 OOS slices + 20-fold LCO 25m):**
  1. Clamped `bin_stealth` to boolean `0/1` (fixed Qiyana's Grass Q double-count: flipped Qiyana Jng from `+0.12 mN` LL hurt to `−4.76 mN` LL gain!).
  2. Added `assassin_vs_def_wall` (`w_early=0`, ramping `0.000 → +0.012` late): AD/burst assassins weighted by `(0.40 + 0.90*phys_share)` against excess enemy carry armor growth above 60 AR, enemy support healing/shielding EHP, and late defensive capstones (Zhonya's/GA).
  3. Removed `global_reach` from the `lam1` early→late smoothness penalty so global ultimates cool freely from `−0.059 (15m) → −0.077 (35m)`.
  4. Replaced dead (`0.000`) `late_capstone` with multiplicative AoE carry stackers (`is_stacker * (1 - is_frontliner) * (1 - is_enchanter) * clip(aoe_splash/0.08, 0, 1.5)`), separating ASol/Smolder/Kayle/Veigar from flat-stat tank/support stackers (Sion, Nasus, Cho'Gath, Thresh, Senna).
- **Verified Records:** Strict 2026 OOS `15m −0.00579`, `25m −0.00491`, `30m+ −0.01106`, `34m+ −0.01112`; 20-Fold Zero-Shot LCO `25m −0.00395`; overall 25m LL across all 23,696 games improved `−0.00850 → −0.00879`.

## Lesson 23: Combat-Active Untargetability vs. Ally-Removal Ultimates
- **Insight:** Non-revive ultimates that pull an ally *out of combat* (`s == "R"`, `R_affects_allies > 0`, `R_has_untargetable > 0`, `R_has_revive == 0` — `Kalista R`, `Tahm Kench R`, `Galio R`, `Ryze R`) are stasis/devour/transport saves, NOT combat-active target-acquisition resets like `Gwen W`, `Xayah R`, `Maokai W`, `Zaahen P`, or `Naafiri W/R`.
- **Impact:** Excluding only those non-revive ally-removal `R`s (without clamping `Zaahen`/`Naafiri` down from `2.0`) de-noised `team_untargetable` (`w(25m): +0.055 → +0.086`), broke new all-time records on **20-Fold Zero-Shot LCO 25m (`−0.00410`)**, **strict 2026 OOS 25m (`−0.00493`)**, and **all 23,696 games 25m LL (`−0.00879 → −0.00904`)**, cut `Kalista Bot` error nearly in half (`−2.64pp → −1.42pp`, `−12.06 mN`), cut `Tahm Kench Sup` LL harm by 64% (`+2.40 → +0.87 mN`), and reduced total LL hurters (`n ≥ 150`) to just `5 / 157` (`96.8%` positive!).
- **Discarded:** Cooldown-weighting `R` ally shields (`team_ally_ehp_sust` already masks to enchanters only, so it didn't move Tahm Kench and slightly weakened `assassin_vs_def_wall`) and switching Kalista to `ad_marksman_onhit` (BotRK+Terminus inflated `tank_shred_vs_fl` and lowering `is_crit_hyper < 0.5` distorted `zero_crit_hyper_tax`).

## Lesson 24: Feature Signal-to-Noise Audit — Pruning Negative-SNR Variables & Death Passives
- **Method:** Audited all 36 universal 5v5 features on marginal OOS log-loss contribution, Train→OOS partial-slope retention, VIF, and champion-level directional purity (`Agree%`), validating every change on **2024→2025 internal temporal CV (`V25`)** as well as strict 2026 OOS and 20-fold Zero-Shot LCO.
- **Fixes Applied (36 → 33 cleaner universal laws):**
  1. Stripped immobile post-death passives (`Karthus P`, `Kog'Maw P`, `Zac P`: `P_unt=1 & P_inv=0 & P_dash=0`) from `af_untargetable` while keeping live-combat `Viego P` and `Kled P` (`team_untargetable` 25m OOS jumped `6.5×` from `+0.033 → +0.215 mN`).
  2. Scoped `team_stealth` to non-assassin combat stealth (`min(bin_stealth, 1) * (1 - is_assassin)`), jumping champion purity `41% → 59.4%` and internal `V25` by `−0.00033`.
  3. Pruned 3 negative-SNR / sign-inverted features (`max_lockdown_cc`, `pierce_vs_block`, `team_ms_kite`) and replaced hardcoded `X[:, k]` indices in `simulate_5v5_win_logit` with `_TF_IDX`.
  4. Persisted automatic `feature_snr` diagnostics inside `physics_weights_v2.json["meta"]` and exposed them live in the **Model validation** modal.
- **New All-Time Records:** Strict 2026 OOS **`25m −0.00506`**, **`30m+ −0.01133`**, **`34m+ −0.01224`** (`17.02pp` Q1→Q4 deconfounded late spread); **20-Fold Zero-Shot LCO `25m −0.00444`, `34m −0.01121`**.

## Lesson 25: Own Champion Kit-Budget Attributes Instead of Riot's Stale Client Vibes
- **Problem:** Riot's legacy `attributeRatings` (`attr_dmg`, `attr_util`) carried >25% of Parline's OOS accuracy (dropping them cost `+0.00212` on 2026 OOS), yet contained ~20% blatant 2012 vibes errors (`Evelynn`/`Irelia` rated `2/2` identical to `Sona`/`Renata`; `Seraphine` rated `dmg=3`; `Zeri`/`Pyke`/`Sylas` rated `dmg=2`; `Aatrox`/`Fiora`/`Mordekaiser`/`Graves`/`K'Sante`/`Nocturne`/`Nidalee`/`Lillia` rated `util=2`). Meanwhile, pure automated proxies (calculator `DPS/EHP`, wiki `ally_buff_slots`, 13 subclasses) recovered less than half of the power-budget signal, and both **enchanter AoE auras** and **Ally MS (`22` spotless champs)** failed strict 2026 OOS (`Ally MS`: `V25 −0.00789` internal win, but `2026 34m+` regressed `+0.00151` from `−0.01246 → −0.01095`).
- **Fix:** Authored Parline's own rubric-driven `data/champion_attributes.json` for all 173 champions (`damage_budget` ∈ `{1, 2, 3}` and non-CC `team_utility` ∈ `{1.0..3.0}`, strictly orthogonal to `team_aoe_cc`, derived purely from 2026 kit mechanics with zero winrate peeking) and loaded it in `PurePhysicsEngine` with automatic fallback for future releases.
- **New All-Time Records:** Strict 2026 OOS **`15m −0.00686` (+24%)**, **`25m −0.00583` (+15%)**, **`30m+ −0.01224` (+8%)**, **`34m+ −0.01254`** (`17.52pp` Q1→Q4 late spread), **`PREGAME −0.00049` (nearly 2×)**; **20-Fold Zero-Shot LCO `25m −0.00488`, `34m −0.01112`**; `team_utility_budget` jumped to the #1 highest-SNR law (`+2.89 mN` at 34m+, `1.14` OOS/Train retention, `71.9%` champion purity).

## Lesson 26: The Weights Describe a Meta — Refit Them, and Price Pre-Game Value Separately
- **Question:** can the engine's own champion-level errors point to missing mechanisms, without letting empirical champion strength (a "book" of what pros already play, confounded by who pilots it) into the draft engine?
- **Error map (2024–2025, per champion-role, after skill and current physics):** errors persist year to year (`r = 0.58` for gold converted 15m→25m, `0.41` win at 15m, `0.40` win at 25m, `0.31` pre-game; lane residuals `≈ 0`). One axis dominates: champions whose teams bank early gold (Draven, Lucian mid, Renekton, Kalista) are over-rated mid-game; slow starters (Jinx, Aurelion Sol, Jax, Camille) are under-rated.
- **Discarded:**
  1. ~600 kit attributes cannot predict those errors on held-out champions (`R² ≈ 0`); single flags flip sign between 2024 and 2025.
  2. Forward-selected kit flags improved 2026 and passed 20-fold LCO but were champion labels (`R.mr_gain_pct` is Jax alone) — the book through the back door. LCO hides one champion per test game, not ten.
  3. "Behind-par" (physics-expected early gold as a negative predictor given actual gold) and a gold-conversion subsystem both passed held-out champions inside 2024–2025 and reversed or faded on 2026. The failure mode was season drift, not champions.
  4. Sign-constraining the pre-game weights (2026 `−0.00031` vs `−0.00183`), adding lane predictions to pre-game (`z` within `±1.6`), and refitting monthly instead of quarterly (no consistent gain).
- **Kept:**
  1. **Walk-forward, recency-weighted calibration** (180-day half-life, refit quarterly, shipped weights fitted on every game). The same features with weights never refit after 2025 keep 88–97% of the in-game signal but 19% of the pre-game signal: fight physics at a given gold state is stable, draft value before the game is not.
  2. **Pre-game as its own model** on the 33 even-gold features with free-signed marginal weights, replacing the 4-input combiner over conditional logits and expected gold (2026 walk-forward `−0.00094` → `−0.00183`).
  3. **Pick-rating check** in calibration: the engine's rating of a pick vs. how the pick does against skill expectation (`r = +0.42` on 2026, `+0.15` before).
- **Still open:** among 27 champion-roles that went from `≤ 3` picks in 270 days to `≥ 25` in the next 120, the engine's prior rating averaged the 49th percentile of then-rare picks in the role (95% CI 38–59): no evidence it foresees what pros adopt. Higher-rated adoptions did somewhat better afterwards (`r = +0.28`, `n = 27`). Patch-versioned kit data (only one patch is extracted) is the untested route to weights that move with balance changes instead of trailing them.

## Lesson 27: Model League as a Three-Stage Markov Resource Chain (`0→15m`, `15→25m`, `25m+`)
- **Empirical Markov property (2024→2025):** Predicting `G_25` from `(Skill, G_15, XP_15)` gives `R² = 0.5803`; adding `G_10` and `XP_10` moves `R²` by only `0.0006` (`0.5809`), and the `15m→25m` transition residual correlates `r = +0.51` with `Win − p_15`. League genuinely behaves like a Markov chain over `(gold, XP)` resource states.
- **Why logit-space resource transitions beat raw gold and direct binary wins:** Defining state value $V_t = \eta_{\text{win\_role\_}t}$ (automatically weighting all 5 roles' gold and XP by empirical win leverage, with games ending before 25m assigned `±4.0` logit so early stomps create zero survivorship bias) gives dense continuous transition targets $U_{0\to 15} = V_{15} - \mathbb{E}[V_{15}\mid\text{Skill}]$ and $U_{15\to 25} = V_{25} - \mathbb{E}[V_{25}\mid\text{Skill}, G_{15}, XP_{15}]$. Because early-tempo kits (globals, waveclear, assassins) generate `15→25m` resources while losing static even-gold 5v5s, separating $U_{15\to 25}$ from sign-constrained even-gold combat (Subsystem C) lets each stage capture opposite causal signs cleanly.
- **Critical regularization pitfall (LCO-OOF 2nd-stage stacking):** Tuning ridge `alpha` or generating 2nd-stage stacking inputs via *temporal* CV lets high-SNR continuous resource regressions memorize seen champions and blow up on unseen champions (`slope = 0.27`). Selecting transition L2 strength via **15-fold LCO CV** and feeding **true LCO-OOF** stage predictions into non-negative 2nd-stage combiners (`w >= 0`) restored `slope ≈ 0.95–1.01` on both walk-forward and 20-fold LCO.
- **Design locked strictly on 2024–2025, then verified untouched on 2026:**
  - Kept Subsystem C at its 33 universal features (adding calculator item-curve slopes directly into C improved 2025 but slightly regressed `25m/34m+` 2026 LCO).
  - Added 3 universal kit-curve/tempo features (`log(k1/lv6)` 1-item spike, `log(k2/k1)` 1→2-item curve, `team_waveclear`) strictly to the Markov resource transitions `U_{0→15}` and `U_{15→25}`.
  - Decayed `markov_c15 * U_{15→25}` smoothly as `clip((25 − t) / 10, 0, 1.5)` for `t < 25m` (`0` at `25m+`), and blended the 3-stage Markov pre-game chain 50/50 with the direct marginal fit.
- **Verified untouched 2026 results (every horizon improved, zero regressions):**
  - **Pre-game:** `2026 WF −0.00183 → −0.00202` (`z = −2.88`), `2026 Frozen −0.00035 → −0.00089` (**2.5×**), `2026 20-fold LCO +0.00007 → −0.00041`, `2025 WF −0.00237 → −0.00306` (`+29%`), `2026 Pick Ratings WF +0.421 → +0.428` / `Frozen +0.229 → +0.274`.
  - **Early/mid in-game:** `10m −0.00474 → −0.00572` (`+21%`), `15m −0.00811 → −0.00894` (`z = −6.18`, `LCO −0.00576 → −0.00623`), `20m −0.01075 → −0.01103`, while preserving all `25m / 30m+ / 34m+` records and cutting 130-draft eval latency from `116ms → 104ms`.
- **Discarded:** Cross-lane 0→15m features (flat on 2025 lanes), passing role-exact `slot_gold_diffs` into `_run_teamfight_sim` (0.00000 change), duration-modulated `beta_gold` / state×draft snowball interactions (`≤0.00008` noise on 2025), and unshrunk Markov `team_gd25` overwrite (helped 2025 `+14%` but regressed 2026 `R²`).

## Lesson 28: GLMM Random Effects Fail on Pro Win-Logit Models; Targeted Antisymmetric Counters Beat Low-Rank Tensors
- **#1 Tested (GLMM Random Effects `X w + Z u`, drop `u` at inference):** Swept champion (`173`) and champion-role (`~350`) random effects on GPU (exact active-set Newton-IRLS + Schur complement matching SciPy L-BFGS-B to `4.3e-6`), including proper small-$\lambda_w$ scaling to match reduced Schur Fisher information.
  - **Negative result across all win/transition models:** Degraded 2025 WF and 20-fold LCO monotonically on Pre-game, Subsystem C, and `U_{15→25}`. On Lane `GD@15m`, LCO-CV chose `λ_u = ∞` on Top/Mid/Sup, regressed Jng, and traded seen-champ Bot `r` (`+0.100 → +0.089`) for hidden-champ LCO (`+0.039 → +0.071`).
  - **Why:** In low-SNR pro win data, pick frequency is informative — downweighting 1,000-game pro staples and upweighting 20-game niche counterpicks adds estimation variance and matchup-selection bias to `w`.
- **#3 Tested (Antisymmetric Counter & Symmetric Synergy Bilinear Tensors):**
  - **Discarded:** Blind 45d–100d 5v5 bilinear tensors and unconstrained rank-1/2 GPU bilinear factorizations ($z_B^\top(UV^\top - VU^\top)z_R$, $(z_B^\top P)^2 - (z_R^\top P)^2$) all regressed 20-fold LCO (with `N_eff ≈ 173` champions, unconstrained cross-products memorize high-frequency meta pairs). Also discarded `fl_vs_assassin_skew` (zeroed at 15m, `−0.031 mN` at 34m+, collinear with `assassin_burst_tax`) and 5 SUP 2v2 synergy features (won 2025 `+0.125 → +0.131` but faded on untouched 2026 `+0.213 → +0.211`).
  - **Kept (2 minimal first-principles features, locked on 2024–2025 and verified on untouched 2026):**
    1. **`hyper_vs_fl_skew`** (`(b_hyper * r_real_fl − r_hyper * b_real_fl) / 2.5`, sign-constrained `≥ 0` in Subsystem C): crit hypercarries shredding enemy real frontliners (`+0.055 mN` at 25m, `+0.227 mN` at 34m+, `0.67×` OOS/train retention). Lifted untouched 2026 `34m+` to **`−0.01302`** (`z = −3.81`, LCO **`−0.01085`**), `30m+` **`−0.01311`**, `25m` **`−0.00604`**, `20m` **`−0.01105`**, `15m` **`−0.00896`** (LCO **`−0.00626`**), `34m+` Q4−Q1 spread **`+18.11 ± 2.63 pp`** (`+0.77 pp`), and 2026 Pick Ratings WF **`+0.431`** / Frozen **`+0.275`**.
    2. **`is_crit_hyper`** in `LANE_EXTRA_FEATURES["bot"]`: separates farming marksman hypercarries (`28` champs) from low-CS/utility/mage bot picks. Lifted untouched 2026 BOT `GD@15m` game `r` **`+0.107 → +0.111`**, pair Spearman **`+0.369 → +0.408`**, hidden-champion pair Spearman **`+0.040 → +0.078` (2×)**, and pair MAE **`167g → 163g`**.

## Lesson 29: Fix Multi-Slice ESS & LCO Fold Collapse, Calibrate Survival Hazard, and Know When Combat Sim Is Dominated
- **#5A Tested (Differentiable `_run_teamfight_sim` on GPU):** Ported all 24 Lanchester ticks to differentiable PyTorch CUDA (verified hard-argmin parity to `1e-16` on `surv`/`poke`) and optimized all 14 spatial physics constants on 2024 with wide softplus bounds. Constants moved in physically sensible directions (`dmg_scale 0.52 → 0.34`, `cc_up_k 0.11 → 0.16`, sustain `→ 0.85`), nudging standalone 3-feature OOS from `+0.00000 → −0.00010`, **but incremental gain on top of the other 31 Subsystem C features was literally `0.00000`** (`w3 = [0, 0, 0]`). Stationary 10s dummy DPS cannot out-predict explicit 5v5 comp-architecture laws; the simulator's true value remains 1v1/2v2 early trades and skirmishes.
- **#5B Tested (Multi-Slice De-duplication, LCO Selector Bug & Skill-Tier Temperature):**
  - **Discarded:** Skill-tier temperature `(1 + γ * avg_skill)` — Tier-1 and Tier-2 calibration slopes are nearly identical (`15m: 0.86 vs 0.89`, `25m: 0.93 vs 0.95`), and 2024-fitted `γ` regressed every 2025 horizon. Also discarded **per-game** slice normalization (`wgt / slice_active_sum[i]`): conditioning a game's `15m` weight on its future duration creates collider bias (upweighting `<25m` blowouts `7.4×`, causing `sim_poke_edge` to overfit stomps and regress `15m`/`25m` on 2026).
  - **Fixed three genuine statistical bugs in `calibrate_physics_laws.py`:**
    1. **Future-gold leakage at `20m`:** `"20m"` previously evaluated `X_tf25` (using `tgd25`) instead of `X_tf20` (`tgd20`), inflating `20m` by `~0.0019` (`−0.01105 → −0.00877` leak-free, `z = −7.32`).
    2. **Global ESS normalization:** Dividing stacked slice weights by the constant `mean(slice_active_sum)` keeps total loss weight at `1.0 × ESS_games` with zero collider bias.
    3. **15-fold ESS-scaled LCO selector:** Hiding `1/5` of champions in 5v5 dropped 98% of games (`129`/`150` rows!) in 2 of 5 folds while applying full-data `lam0`, forcing the selector to under-regularize. Switching to 15-fold LCO with fold-ESS-scaled L2 raised **every single 2026 z-score** (`pregame −2.87 → −3.16`, `10m −3.58 → −4.08`, `15m −6.20 → −6.62`, `25m −4.69 → −5.11`, `30m+ −6.37 → −6.82`, `34m+ −3.81 → −4.17`), set **all-time 20-fold LCO records** (`pregame −0.00047`, `25m −0.00503`, `34m+ −0.01110`), lifted `10m` to `−0.00605` and `34m+` to `−0.01303` (frozen `−0.01165`), and tightened `34m+` predicted-vs-actual spread (`21.1 pp` vs `+17.8 pp`).
- **#4 Tested (Objectives in Markov $S_{15}$ + Competing-Risks Survival Hazard `22m→45m`):**
  - **Discarded:** Objective-enriched `V15_rich` (`first_dragon`, `grubs_diff`, `plates_diff`) added `−0.00586` (`z = −5.44`) when realized at 15m and lifted `U_{0→15}` correlation `+0.119 → +0.127`, but was flat to 5 decimal places inside the full pre-game Markov pipeline; `25m stall*(d35−d25)` was `+0.00002` noise.
  - **Kept (`sim_hazard` in `simulator.py`):** Fitted the 7-parameter discrete-time `22m→45m` closing hazard (`const`, `t−22`, `(t−22)^2/100`, `|G_k|`, `dom`, symmetric `waveclear_z`, symmetric `range_z`). Untouched 2026 validation (`n = 8,825`): **`haz_NLL = 0.27582`, `dur r = +0.5676`, `MAE = 3.31m`, `mean pred 31.52m vs obs 31.65m`**, confirming symmetric waveclear (`−0.040`) and range (`−0.026`) stall closing while replacing hand-tuned constants in `simulator.py` with exact Blue↔Red antisymmetry.
