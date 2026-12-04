# Parline

First-principles analytical studio for League of Legends drafting, scaling gold-par curves, 1v1/5v5 matchup physics, and coupled game simulation.

Parline scores all 173 champions without champion-ID memorization or win-rate lookup tables: champion mechanics and multi-stage combat profiles are derived from game kit data, and a compact set of sign-constrained physical laws is calibrated against skill-deconfounded pro residuals. Everything runs locally in pure NumPy + FastAPI + React.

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

- **Pro games** — Filterable 2026 Tier-1 pro match ledger (2,900 games across LCK, LPL, LEC, LCS, LCP, CBLOL, MSI, Worlds, EWC, FST) with ply-by-ply chess-style draft audits (`!!` to `??`), gold-vs-par sparklines, and lane breakdowns.
- **Champions** — Per-champion dossier across roles: 10m–40m Team & Individual Role Gold-Par curves, combat stages (Lv3 to 4 items), kit mechanics, predicted vs. pro 1v1 matchups, best/worst partners, and top 2026 pro pilots.
- **Draft board** — Interactive pick/ban board with live eval bar, multi-ply minimax engine lines, flex ambiguity pricing, and Fearless Bo5 lockouts.
- **Game simulator** — Coupled 0m–45m Monte Carlo match simulator with a scrubbable gold-vs-par timeline, objective lanes, win-probability bar, and What-If interventions (early kills, swapped lanes, objective flips).
- **Data visualizer** — Query and slice champion-role physics and pro metrics into ranking, grouped, scatter, and over-time charts, plus shareable cards with 2× PNG and CSV export.
- **Model validation** — Built-in modal showing live 2026 out-of-sample metrics, 20-fold Zero-Shot Leave-Champions-Out results, and per-law signal-to-noise ratios.

## Validation Summary

Fitted strictly on 2024–2025 skill-deconfounded pro data and tested out-of-sample on unseen 2026 games and unseen champions (Leave-Champions-Out). See [docs/methodology.md](docs/methodology.md), [docs/validation.md](docs/validation.md), and [lessons.md](lessons.md) for the full equations, benchmarks, and modeling lessons.

| Benchmark | Result |
|---|---|
| Large-n 1v1 lane matchups (607 pairs) | `r = +0.789` Spearman, `92.1%` sign accuracy |
| Strict 2026 OOS log-loss vs. skill+gold (`15m` / `25m` / `30m+` / `34m+`) | `-0.00686` / `-0.00583` / `-0.01224` / `-0.01254` |
| 20-fold Zero-Shot LCO log-loss (`25m` / `34m+`) | `-0.00488` / `-0.01112` |
| 2026 late-game (`34m+`) Q1→Q4 deconfounded win-rate spread | `17.52 pp` (`-7.88 pp` to `+9.64 pp`) |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `PARLINE_HOST` | `127.0.0.1` | Bind host for `parline` |
| `PARLINE_PORT` | `8765` | Bind port for `parline` and `start.sh` |
| `PARLINE_DATA_DIR` | `./data` | Directory containing precomputed JSON artifacts |
| `PARLINE_CALC_SRC` | *(optional)* | Path to external combat-calculator `src/` to enable `/api/items/oracle` |

FastAPI interactive docs are available at `http://127.0.0.1:8765/docs` while running.

## Architecture

- `src/parline/physics/engine.py` — Vectorized `PurePhysicsEngine` (1v1/2v2 role lane physics, 10m–40m 5v5 teamfight scaling, Team & Individual Role Gold-Par solver)
- `src/parline/simulator.py` — Coupled 0m–45m game simulator and What-If intervention engine
- `src/parline/visualizer.py` — Dataset builder, champion cards, and cached Data Dragon image proxy for PNG export
- `src/parline/engine/` — Draft board search (`draft_analysis_board.py`), co-pilot (`draft_copilot.py`), Fearless Bo5 solver (`fearless_bo5.py`), scaling/lane/synergy modules, and optional item-oracle integration (`item_oracle.py`)
- `src/parline/api.py` & `src/parline/store.py` — FastAPI backend, artifact loader, and static SPA server
- `web/` — Vite + React + TypeScript frontend
- `data/` — Precomputed physics weights, champion kit/combat profiles, 2026 Tier-1 game/champion indices, and validation report
- `lessons.md` — Modeling principles and ablation notes from building and validating the physics engine

## Offline Recalibration (`scripts/`)

Running Parline does **not** require `scripts/`. The scripts regenerate `data/` from external sources when updating patches or seasons:

- `scripts/extract_calc_physics.py` — Re-extracts `data/calc_physics_v2.json` from an external combat calculator (`PARLINE_CALC_ROOT`).
- `scripts/build_deconfounded_dataset.py`, `scripts/calibrate_physics_laws.py`, `scripts/validate_physics.py`, `scripts/build_web_indices.py`, `scripts/build_atlas_stats.py`, `scripts/enrich_pro_metadata.py` — Rebuild deconfounded datasets, recalibrate universal weights, and refresh pro match indices from an external pro-match SQLite database (`PARLINE_DB_PATH` / `PARLINE_PRED_ROOT`).

## License

[MIT](LICENSE)
