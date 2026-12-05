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
- **Model validation** — Built-in modal showing 2026 walk-forward metrics, held-out-champion results, and per-feature signal-to-noise diagnostics.

## Validation Summary

Weights are refit every quarter on earlier skill-deconfounded pro games only (180-day half-life), so every 2026 game (`n = 9,100`) is scored by weights that never saw it. Features were selected with 2026 in view, so absolute numbers carry selection optimism.

| 2026 walk-forward benchmark | Result |
|---|---|
| Pre-game draft Δ log-loss vs. skill baseline | `−0.00181` (`z = −3.2`); `−0.00090` if never refit after 2025 (`LCO −0.00047`) |
| Conditional 10m / 15m / 20m Δ log-loss vs. skill+gold | `−0.00605` (`z = −4.1`) / `−0.00879` (`z = −6.6`) / `−0.00877` (`z = −7.3`) |
| Conditional 25m / 30m+ / 34m+ Δ log-loss vs. skill+gold | `−0.00601` (`z = −5.1`) / `−0.01284` (`z = −6.8`) / `−0.01303` (`z = −4.2`) |
| Same, no manual rubric, `30m+` / `34m+` | `−0.01055` / `−0.01129` |
| Pick rating vs. 2026 win rate over skill expectation (122 champion-roles) | `r = +0.42` (95% CI `+0.23` to `+0.58`) |
| Late-game (`34m+`) Q4−Q1 win rate over skill+gold expectation (`n = 2,604`) | `+17.8 ± 2.6 pp` |
| Survival duration hazard (`22m→45m`, `n = 8,825`) | `r = +0.57`, MAE `3.31m` (`pred 31.52m` vs. `obs 31.65m`) |
| Lane `GD@15m` pair Spearman (`n ≥ 20` per pair) | Top `+0.70`, Jng `+0.73`, Mid `+0.75`, Bot `+0.41`, Sup `+0.84` |

Where the signal lives: **conditional scaling & Gold-Par (`15m–34m+`)** and **solo-lane matchup averages** are strong and stable across seasons; **pre-game draft value** is real but small and drifts with the meta, so it depends on recent recalibration.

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
