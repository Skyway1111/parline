# Parline

Interactive analytical studio for League of Legends drafting, scaling gold-par curves, 1v1/5v5 matchup modeling, and coupled match simulation.

Parline pairs a mechanistic multi-stage combat simulator (built from Riot stats, binary spell tags, and deterministic combat sweeps) with a regularized, sign-constrained statistical model calibrated against skill-deconfounded pro data. No empirical champion-pair lookup tables are used, and everything runs locally in pure NumPy + FastAPI + React.

## Quickstart

**Prerequisites:** Python 3.11+ ([`uv`](https://docs.astral.sh/uv/) recommended) and Node.js 18+ (`npm`).

All precomputed artifacts (`data/`, ~13 MB) are included in the repository — no external databases, Riot API keys, or PyTorch/GPU are required. Champion icons and team logos load from Riot Data Dragon and GRID CDN.

### One-command launch (Linux / macOS)

```bash
./start.sh
```

Installs frontend dependencies if needed, builds `web/dist`, starts the server on `http://127.0.0.1:8765`, and opens your browser.

### Manual build & run (Linux / macOS / Windows)

```bash
# 1. Build the frontend once
cd web && npm install && npm run build && cd ..

# 2. Install Python dependencies and start the server
uv sync
uv run parline
```

Open `http://127.0.0.1:8765`. (Without `uv`: `pip install -e . && parline`.)

### Development mode (live reload)

```bash
# Terminal 1 — API server on :8765
uv run parline

# Terminal 2 — Vite dev server on :5173 (proxies /api to :8765)
cd web && npm install && npm run dev
```

## Views

- **Pro games** — Filterable 2026 Tier-1 pro match ledger (2,900 games across LCK, LPL, LEC, LCS, LCP, CBLOL, MSI, Worlds, EWC, FST) with pick-by-pick model shift tracking, gold-vs-par sparklines, and lane breakdowns.
- **Champions** — Per-champion dossier across roles: 10m–40m Team & Individual Role Gold-Par curves, combat stages (Lv3 to 4 items), kit mechanics, predicted vs. pro 1v1 matchups, best/worst partners, and top 2026 pro pilots.
- **Draft board** — Interactive pick/ban board with live eval bar, multi-ply search lines, flex ambiguity pricing, and Fearless Bo5 lockouts.
- **Game simulator** — Coupled 0m–45m Monte Carlo match simulator with a scrubbable gold-vs-par timeline, objective lanes, win-probability bar, and model-implied What-If scenarios (early kills, lane gold shifts, forced objectives).
- **Data visualizer** — Query and slice champion-role model and pro metrics into ranking, grouped, scatter, and over-time charts, plus shareable cards with 2× PNG and CSV export.
- **Model validation** — Built-in modal showing 2026 temporal validation metrics, 20-fold Leave-Champions-Out results, and per-feature signal-to-noise diagnostics.

## Validation Summary

Model weights and regularization are fitted strictly on 2024–2025 skill-deconfounded pro data and evaluated on 2026 games (`n = 9,100`) and 20-fold Leave-Champions-Out splits. Because iterative feature engineering used the 2026 split as a temporal validation set, these numbers carry model-selection optimism; true blind testing requires post-freeze games (`> 2026-11-28`).

See [docs/methodology.md](docs/methodology.md), [docs/validation.md](docs/validation.md), and [lessons.md](lessons.md) for equations, paired bootstrap confidence intervals, automated-only ablations, and limitations.

| 2026 Temporal Validation Benchmark | Result (95% CI) |
|---|---|
| Pre-game draft Δ log-loss vs. skill baseline (`n = 9,100`) | `−0.00049` (`[−0.00118, +0.00021]`, `p = 0.16`, not significant) |
| Conditional 15m / 25m Δ log-loss vs. skill+gold | `−0.00686` (`p = 9e-9`) / `−0.00583` (`p = 2e-6`) |
| Conditional 30m+ / 34m+ Δ log-loss vs. skill+gold | `−0.01224` (`p = 5e-10`) / `−0.01254` (`p = 1e-4`) |
| Automated kit features only (no manual rubric), `30m+` / `34m+` | `−0.01040` (`p = 3e-8`) / `−0.01025` (`p = 1e-3`) |
| 2026 late-game (`34m+`) Q4−Q1 deconfounded WR spread (`n = 2,604`) | `+17.52 ± 5.13 pp` (`z = +6.69`) |
| 2026 1v1 lane `GD@15m` pair Spearman (`n ≥ 20` per pair) | Top `+0.663`, Jng `+0.587`, Mid `+0.698`, Bot `+0.324`, Sup `+0.804` |

Where the signal actually lives: **pre-game draft edges are small** (pro teams trade early tempo against late scaling near equilibrium), whereas **conditional scaling & Gold-Par (`15m–34m+`)** and **solo-lane matchup averages** carry strong, statistically significant signal.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `PARLINE_HOST` | `127.0.0.1` | Bind host for `parline` |
| `PARLINE_PORT` | `8765` | Bind port for `parline` and `start.sh` |
| `PARLINE_DATA_DIR` | `./data` | Directory containing precomputed JSON artifacts |
| `PARLINE_CALC_SRC` | *(optional)* | Path to external combat-calculator `src/` to enable `/api/items/oracle` |

FastAPI interactive docs are available at `http://127.0.0.1:8765/docs` while running.

## Architecture

- `src/parline/physics/engine.py` — Vectorized mechanistic combat simulator and statistical engine (1v1/2v2 role lane models, 10m–40m 5v5 scaling, Team & Individual Role Gold-Par solver)
- `src/parline/simulator.py` — Coupled 0m–45m Monte Carlo game simulator and What-If sensitivity engine
- `src/parline/visualizer.py` — Dataset builder, champion cards, and cached Data Dragon image proxy for PNG export
- `src/parline/engine/` — Draft board search (`draft_analysis_board.py`), co-pilot (`draft_copilot.py`), Fearless Bo5 solver (`fearless_bo5.py`), scaling/lane/synergy modules, and optional item-oracle integration (`item_oracle.py`)
- `src/parline/api.py` & `src/parline/store.py` — FastAPI backend, artifact loader, and static SPA server
- `web/` — Vite + React + TypeScript frontend
- `data/` — Precomputed weights, champion kit/combat profiles, 2026 Tier-1 game/champion indices, and validation report
- `docs/methodology.md` & `docs/validation.md` — Model specification, equations, bootstrap CIs, ablations, and limitations
- `lessons.md` — Iterative engineering log and ablations

## Offline Recalibration (`scripts/`)

Running Parline does **not** require `scripts/`. The scripts regenerate `data/` from external sources when updating patches or seasons:

- `scripts/extract_calc_physics.py` — Re-extracts `data/calc_physics_v2.json` from an external combat calculator (`PARLINE_CALC_ROOT`).
- `scripts/build_deconfounded_dataset.py`, `scripts/calibrate_physics_laws.py`, `scripts/validate_physics.py`, `scripts/build_web_indices.py`, `scripts/build_atlas_stats.py`, `scripts/enrich_pro_metadata.py` — Rebuild deconfounded datasets, recalibrate weights, and refresh pro match indices from an external pro-match SQLite database (`PARLINE_DB_PATH` / `PARLINE_PRED_ROOT`).

## License

[MIT](LICENSE)
