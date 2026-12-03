import { useEffect, useRef, useState } from "react";
import { api, MetaPayload } from "./api";
import { AssetsContext, labelRole } from "./ui";
import { BoardHandoff, ProGamesView } from "./views/ProGamesView";
import { ChampionView } from "./views/ChampionView";
import { DraftBoardView } from "./views/DraftBoardView";

type TabId = "games" | "champions" | "board";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "games", label: "Pro Games & Drafts" },
  { id: "champions", label: "Champions" },
  { id: "board", label: "Draft Board" },
];

export function App() {
  const [tab, setTab] = useState<TabId>("games");
  const [visited, setVisited] = useState<Set<TabId>>(() => new Set(["games"]));
  const [meta, setMeta] = useState<MetaPayload | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // Cross-tab deep-link state
  const [focusedGameId, setFocusedGameId] = useState<string | null>(null);
  const [focusedChamp, setFocusedChamp] = useState<{ champion: string | null; role?: string }>({ champion: null });
  const [boardHandoff, setBoardHandoff] = useState<BoardHandoff | null>(null);

  const [showVal, setShowVal] = useState(false);
  const [valReport, setValReport] = useState<any>(null);
  const navRef = useRef<HTMLElement>(null);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setErr(String(e)));
  }, []);

  useEffect(() => {
    if (showVal && !valReport) {
      api.validationSummary().then(setValReport).catch(() => {});
    }
  }, [showVal, valReport]);

  useEffect(() => {
    const activeBtn = navRef.current?.querySelector(".nav-tab.active") as HTMLElement | null;
    activeBtn?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }, [tab]);

  const switchTab = (next: TabId) => {
    setVisited((prev) => {
      if (prev.has(next)) return prev;
      const n = new Set(prev);
      n.add(next);
      return n;
    });
    setTab(next);
  };

  const openChampion = (champ: string, role?: string) => {
    setFocusedChamp({ champion: champ, role });
    switchTab("champions");
  };

  const openGame = (gameId: string) => {
    setFocusedGameId(gameId);
    switchTab("games");
  };

  const openInBoard = (handoff: BoardHandoff) => {
    setBoardHandoff(handoff);
    switchTab("board");
  };

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">PL</span>
          <span>Parline v2</span>
        </div>

        <nav className="nav-tabs" ref={navRef} aria-label="Primary sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`nav-tab ${tab === t.id ? "active" : ""}`}
              onClick={() => switchTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <button
          type="button"
          className="status-pill"
          style={{ cursor: "pointer" }}
          title="Click to inspect the read-only Large-n Pro Validation Bench (zero champ win-rate tables ingested)"
          onClick={() => setShowVal(true)}
        >
          <span className={`status-dot ${meta?.calculator_available ? "" : "warn"}`} />
          {meta
            ? `Physics v2 · ${(meta.counts.tier1_games_2026 ?? 2900).toLocaleString()} T1 games · Validation ↗`
            : "Loading…"}
        </button>
      </header>

      <AssetsContext.Provider value={meta?.assets ?? { champions: {}, items: {}, teams: {} }}>
        <main className="page">
          {err && (
            <div className="card" style={{ borderColor: "var(--rose)" }}>
              <strong className="neg">Backend unreachable:</strong> {err}
            </div>
          )}
          {!meta && !err && <div className="loading">Booting PurePhysicsEngine v2…</div>}

          {meta && visited.has("games") && (
            <div style={{ display: tab === "games" ? "contents" : "none" }}>
              <ProGamesView
                meta={meta}
                initialGameId={focusedGameId}
                onClearInitialGame={() => setFocusedGameId(null)}
                onInspectChampion={openChampion}
                onOpenInBoard={openInBoard}
              />
            </div>
          )}

          {meta && visited.has("champions") && (
            <div style={{ display: tab === "champions" ? "contents" : "none" }}>
              <ChampionView
                meta={meta}
                initialChampion={focusedChamp.champion}
                initialRole={focusedChamp.role}
                onSelectChampion={(c, r) => setFocusedChamp({ champion: c, role: r })}
                onOpenGame={openGame}
              />
            </div>
          )}

          {meta && visited.has("board") && (
            <div style={{ display: tab === "board" ? "contents" : "none" }}>
              <DraftBoardView
                meta={meta}
                handoff={boardHandoff}
                onClearHandoff={() => setBoardHandoff(null)}
                onInspectChampion={openChampion}
              />
            </div>
          )}
        </main>
      </AssetsContext.Provider>

      {/* Read-Only Pure-Physics Large-n Pro Validation Bench Modal */}
      {showVal && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(5, 8, 16, 0.78)",
            backdropFilter: "blur(4px)",
            zIndex: 100,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 16,
          }}
          onClick={() => setShowVal(false)}
        >
          <div
            className="card"
            style={{
              maxWidth: 820,
              width: "100%",
              maxHeight: "88vh",
              overflowY: "auto",
              borderColor: "rgba(45, 212, 191, 0.4)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="card-title">
              <span>Pure First-Principles Physics v2 — Large-n Pro Validation Bench</span>
              <button className="btn-ghost" style={{ padding: "4px 10px", fontSize: 12 }} onClick={() => setShowVal(false)}>
                Close ✕
              </button>
            </div>
            <div className="card-sub" style={{ marginBottom: 14 }}>
              <strong>Zero champion IDs or empirical win-rate tables are ingested into the physics model.</strong> Universal physical attribute weights are calibrated on 2024–2025 skill-deconfounded pro data and validated strictly out-of-sample.
            </div>

            {!valReport ? (
              <div className="loading">Loading validation report…</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 10 }}>
                  <div className="mini-kpi">
                    <div className="mini-kpi-lbl">1v1 Pairs (n≥50)</div>
                    <div className="mini-kpi-val pos">r = +{valReport.lane_1v1_all_spearman}</div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                      {valReport.lane_1v1_all_sign_acc}% SignAcc ({valReport.large_n_1v1_pairs} pairs)
                    </div>
                  </div>
                  <div className="mini-kpi">
                    <div className="mini-kpi-lbl">Even-at-15m Games</div>
                    <div className="mini-kpi-val pos">
                      {valReport.quintiles_even15?.[0]?.actual_wr?.toFixed(1)}% → {valReport.quintiles_even15?.[4]?.actual_wr?.toFixed(1)}%
                    </div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                      n = {valReport.even15_games?.toLocaleString()} games (|GD15|≤1.2k)
                    </div>
                  </div>
                  <div className="mini-kpi">
                    <div className="mini-kpi-lbl">5v5 Team GD15</div>
                    <div className="mini-kpi-val pos">r = +{valReport.team_gd15_spearman}</div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                      {valReport.games_evaluated?.toLocaleString()} pro games
                    </div>
                  </div>
                  <div className="mini-kpi">
                    <div className="mini-kpi-lbl">Vectorized Speed</div>
                    <div className="mini-kpi-val" style={{ color: "var(--blue)" }}>{valReport.ms_per_130_drafts}ms</div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                      130 counterfactual drafts
                    </div>
                  </div>
                </div>

                <div className="grid-2" style={{ gap: 12 }}>
                  <div style={{ background: "var(--bg-elev)", borderRadius: 8, padding: 12, border: "1px solid var(--border)" }}>
                    <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8 }}>Large-n 1v1 Lane Physics (n ≥ 50)</div>
                    <table className="compact-table">
                      <thead>
                        <tr>
                          <th>Role</th>
                          <th>Pairs</th>
                          <th>Spearman r</th>
                          <th>SignAcc (≥100g)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(valReport.lane_1v1_by_role ?? {}).map(([r, st]: [string, any]) => (
                          <tr key={r}>
                            <td style={{ fontWeight: 600 }}>{labelRole(r)}</td>
                            <td className="mono">{st.pairs}</td>
                            <td className={`mono ${st.spearman_r >= 0.35 ? "pos" : ""}`}>+{st.spearman_r.toFixed(3)}</td>
                            <td className="mono pos">{st.sign_acc_100g.toFixed(1)}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div style={{ background: "var(--bg-elev)", borderRadius: 8, padding: 12, border: "1px solid var(--border)" }}>
                    <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 8 }}>Even-at-15m Pro Games (n={valReport.even15_games?.toLocaleString()})</div>
                    <table className="compact-table">
                      <thead>
                        <tr>
                          <th>Quintile</th>
                          <th>Physics Even25</th>
                          <th>Actual Pro WR</th>
                          <th>n</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(valReport.quintiles_even15 ?? []).map((q: any) => (
                          <tr key={q.q}>
                            <td className="mono" style={{ fontWeight: 600 }}>{q.q}</td>
                            <td className="mono">{q.pred_mean.toFixed(1)}%</td>
                            <td className={`mono ${q.actual_wr >= 51 ? "pos" : q.actual_wr < 50 ? "neg" : ""}`}>
                              {q.actual_wr.toFixed(2)}%
                            </td>
                            <td className="mono" style={{ color: "var(--text-dim)" }}>{q.n}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
