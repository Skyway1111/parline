# Parline

Interactive first-principles analytical explorer for pro drafting, scaling gold-par curves, duo/trio synergies, 10-champion item physics, and Fearless Bo5 strategy.

## Quickstart

Double-click `start.sh` (or run it): it rebuilds the UI if needed, starts the server, and opens the browser.

```bash
# Backend + API (serves built UI from web/dist on http://127.0.0.1:8765)
uv sync
uv run parline

# Frontend dev server (with live reload + /api proxy)
cd web && npm install && npm run dev
```

## Architecture

- `src/parline/engine/` — pure-NumPy analytical engines (zero PyTorch required at runtime):
  - `scaling_par.py` — 10m–40m Relative Scaling & Gold-Par deficit tolerance
  - `lane_counters.py` — Empirical-Bayes + Lv3/Lv6 physics 1v1 counter matrix
  - `synergy_tensor.py` — Duo/trio synergy tensor, damage profile tax (3-AP / 4-AD), cross-role counters
  - `draft_copilot.py` — 2-ply adversarial minimax, flex ambiguity pricing, Fearless G3–G5 deep-bag expansion
  - `fearless_bo5.py` — Multi-game Fearless Bo5 role-attrition & pool-choke solver
  - `item_oracle.py`, `closed_loop.py`, `item_audit.py` — 10-champion item physics & equal-level 90s item-spike clocks (optional sibling `league-combat-calculator` integration via `PARLINE_CALC_SRC`)
- `src/parline/api.py` — FastAPI server + static SPA host
- `data/` — Compact precomputed analytical artifacts (~4.2 MB total)
- `web/` — Vite + React + TypeScript exploration studio
