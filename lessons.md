# Lessons for Modeling League of Legends from First Principles

Core modeling principles distilled from building, calibrating, and stress-testing Parline's first-principles physics engine against 28,431 pro games (2024–2026).

---

## 1. Deconfound the Target Before Calibrating Anything
Raw pro win rates and gold diffs confound **champion strength** with **team/player skill**, side advantage, and draft selection bias. A weak champion picked disproportionately by top teams looks strong; a strong counterpick picked by underdogs looks weak.
- **Rule:** Build champion representations with **zero empirical match data** (combat calculator + Riot game files), then calibrate only a small set of *universal physical weights* against skill-deconfounded residuals (fixed team + player rating offsets).
- **Guard the upstream ratings:** Any bug in the empirical team/player models (in-sample CV leakage, Tier-2 cross-pool inflation, blind-pick SQL joins, un-decayed sample shrinkage, or sign-flipped snapshot features) silently bends the physics curve you fit to.
- **Prove universality with Leave-Champions-Out (LCO):** Time-split OOS (train 2024–2025, test 2026) still shares champions. Only **20-fold LCO** (holding entire champions out of training) proves a learned law generalizes to unseen kits instead of memorizing 2–3 champions.

## 2. Constrain Causal Physical Laws by Sign
Unconstrained regularized regression on collinear features will silently **invert the sign** of weaker or rarer mechanisms while aggregate log-loss looks fine.
- **Rule:** Parameterize time-varying 5v5 weights directly at endpoints `(w_early, w_late)` and enforce box bounds (`w ≥ 0`) on every mechanism whose causal direction is known (frontline presence, mixed damage, enchanter×frontline synergy, tank shred, durability, true damage, defensive tools). Leave only genuinely two-sided tradeoffs (e.g. global ultimates trading early tempo for late combat power) free-signed.
- **Example:** Unconstrained Ridge flipped `frontline_arch` and `carry_mono_dmg_tax` negative, causing Ivern's partner card to recommend **6 enchanter supports** (which actually win `22.2%` / `-30.7pp` in pro play) and penalize crit ADCs. Adding sign bounds immediately fixed partners *and* improved strict 2026 OOS validation.

## 3. Gold Is a Proxy for Discrete Item Breakpoints, Not Linear Power
Treating item count as continuous (`gold / item_cost`) misses two real mechanics of League's item economy:
- **Sawtooth completions:** Roughly ~45% of a legendary item's combat impact lives in its completed passive/active (Moonstone chain bounce, Redemption active, IE crit multiplier, Sterak's lifeline), not its raw component stats. Modeling `floor(k) + c * frac(k)` — with higher partial efficiency `c` for multiplicative components like Forbidden Idol (`+8%` HSP) than flat stat sticks like Long Sword — strictly beat linear item scaling across 15m, 30m+, 34m+, and 20-fold LCO.
- **Dead component drag:** Before full build, any champion at a random fight timestamp holds on average $\frac{1}{2} \cdot \text{item\_cost}$ in uncompleted components. Cheap-item buyers (`2,217g` enchanter items) carry ~470g less uncompleted component drag than `3,150g+` bruisers/ADCs, and hit 1-item / 3-item / 4-item breakpoints much earlier.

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
Aggregate metrics (`r`, `ΔLL`, quintiles) are forgiving of canceling errors. The fastest way to uncover broken modeling assumptions is to inspect **archetype-breaking boundary champions** (`Ivern`, `Gwen`, `Ornn`, `Senna`, `Pyke`, `Azir`, `Kayle`, `K'Sante`, `Karthus`) and ask whether their scaling curve, gold-par, item progression, and best/worst partners match domain reality. Every single boundary mismatch almost always traces back to a generalizable missing physical law that improves the entire 173-champion roster once fixed.
