import { useEffect, useRef, useState } from "react";
import { api, MetaPayload } from "./api";
import { AssetsContext, labelRole, Stat, withTransition } from "./ui";
import { BoardHandoff, ProGamesView } from "./views/ProGamesView";
import { ChampionView } from "./views/ChampionView";
import { DraftBoardView } from "./views/DraftBoardView";
import { GameSimView, SimHandoff } from "./views/GameSimView";
import { VisualizerView } from "./views/VisualizerView";

type TabId = "games" | "champions" | "board" | "simulator" | "visualizer";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "games", label: "Pro games" },
  { id: "champions", label: "Champions" },
  { id: "board", label: "Draft board" },
  { id: "simulator", label: "Game simulator" },
  { id: "visualizer", label: "Data visualizer" },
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
  const [simHandoff, setSimHandoff] = useState<SimHandoff | null>(null);

  const [showVal, setShowVal] = useState(false);
  const navRef = useRef<HTMLElement>(null);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setErr(String(e)));
  }, []);

  useEffect(() => {
    const activeBtn = navRef.current?.querySelector(".nav-tab.active") as HTMLElement | null;
    activeBtn?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }, [tab]);

  const switchTab = (next: TabId) => {
    withTransition(() => {
      setVisited((prev) => (prev.has(next) ? prev : new Set(prev).add(next)));
      setTab(next);
    });
  };

  const toggleTheme = () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    withTransition(() => {
      root.dataset.theme = dark ? "light" : "dark";
    });
    localStorage.setItem("theme", dark ? "light" : "dark");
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

  const openInSimulator = (handoff: SimHandoff) => {
    setSimHandoff(handoff);
    switchTab("simulator");
  };

  return (
    <>
      <header className="topbar">
        <div className="brand display">
          <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
            <line x1="1" y1="15" x2="21" y2="15" stroke="currentColor" strokeWidth="2" />
            <circle cx="14.5" cy="7.5" r="3.5" fill="var(--gold)" />
          </svg>
          <span>Parline</span>
        </div>

        <nav className="nav-tabs" ref={navRef} aria-label="Sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`nav-tab ${tab === t.id ? "active" : ""}`}
              aria-current={tab === t.id ? "page" : undefined}
              onClick={() => switchTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="top-tools">
          <button type="button" className="link-btn" onClick={() => setShowVal(true)}>
            Model validation
          </button>
          <button type="button" className="link-btn" aria-label="Switch between light and dark" title="Switch between light and dark" onClick={toggleTheme}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <circle cx="8" cy="8" r="6.25" fill="none" stroke="currentColor" strokeWidth="1.5" />
              <path d="M8 1.75a6.25 6.25 0 0 1 0 12.5z" fill="currentColor" />
            </svg>
          </button>
        </div>
      </header>

      <AssetsContext.Provider value={meta?.assets ?? { champions: {}, items: {}, teams: {} }}>
        <main className="page">
          {err && (
            <div className="panel error">
              <strong>Can't reach the Parline API.</strong> Start it with <code>uv run parline</code>, then reload. <span className="muted">{err}</span>
            </div>
          )}
          {!meta && !err && <div className="loading">Loading…</div>}

          {meta && visited.has("games") && (
            <div style={{ display: tab === "games" ? "contents" : "none" }}>
              <ProGamesView
                meta={meta}
                initialGameId={focusedGameId}
                onClearInitialGame={() => setFocusedGameId(null)}
                onInspectChampion={openChampion}
                onOpenInBoard={openInBoard}
                onOpenInSimulator={openInSimulator}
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
                active={tab === "board"}
                handoff={boardHandoff}
                onClearHandoff={() => setBoardHandoff(null)}
                onInspectChampion={openChampion}
              />
            </div>
          )}

          {meta && visited.has("simulator") && (
            <div style={{ display: tab === "simulator" ? "contents" : "none" }}>
              <GameSimView
                meta={meta}
                handoff={simHandoff}
                onClearHandoff={() => setSimHandoff(null)}
                onInspectChampion={openChampion}
              />
            </div>
          )}

          {meta && visited.has("visualizer") && (
            <div style={{ display: tab === "visualizer" ? "contents" : "none" }}>
              <VisualizerView meta={meta} onInspectChampion={openChampion} />
            </div>
          )}
        </main>
      </AssetsContext.Provider>

      {showVal && <ValidationModal onClose={() => setShowVal(false)} />}
    </>
  );
}

function ValidationModal({ onClose }: { onClose: () => void }) {
  const [rep, setRep] = useState<any>(null);

  useEffect(() => {
    api.validationSummary().then(setRep).catch(() => {});
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const q = rep?.quintiles_even15 ?? [];

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="panel modal" role="dialog" aria-modal="true" aria-label="Model validation" onClick={(e) => e.stopPropagation()}>
        <div className="row between">
          <h2 className="modal-title display">How the model is checked</h2>
          <button className="btn-ghost" onClick={onClose}>Close</button>
        </div>
        <p className="muted" style={{ maxWidth: "70ch" }}>
          Weights are fitted on pro games with team and player skill removed, weighting recent games more. Each 2026 game below is scored by
          weights refit only on earlier games. Features were chosen with 2026 in view, so the numbers are somewhat optimistic. The strongest
          signal is conditional 15m–34m+ scaling; pre-game draft value is real but small and drifts with the meta.
        </p>

        {!rep ? (
          <div className="loading">Loading the validation report…</div>
        ) : (
          <>
            <div className="stats">
              <Stat
                label="Lane matchups (all-corpus)"
                value={`r = +${rep.lane_1v1_all_spearman}`}
                sub={`${rep.lane_1v1_all_sign_acc}% right side, ${rep.large_n_1v1_pairs} pairs (2024–26)`}
              />
              <Stat
                label="Games even at 15m"
                value={`${q[0]?.actual_wr?.toFixed(1)}% to ${q[4]?.actual_wr?.toFixed(1)}%`}
                sub="win rate, worst to best fifth"
              />
              <Stat label="Team gold at 15m" value={`r = +${rep.team_gd15_spearman}`} sub={`${rep.games_evaluated?.toLocaleString()} pro games`} />
              <Stat label="Speed" value={`${rep.ms_per_130_drafts} ms`} sub="per 130 what-if drafts" />
            </div>

            <div className="grid-2">
              <div style={{ minWidth: 0 }}>
                <div className="sub-title">Lane matchups with 50+ games</div>
                <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>Pairs</th>
                      <th>Spearman r</th>
                      <th>Right side (100+ games)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(rep.lane_1v1_by_role ?? {}).map(([r, st]: [string, any]) => (
                      <tr key={r}>
                        <td className="strong">{labelRole(r)}</td>
                        <td className="num">{st.pairs}</td>
                        <td className="num">+{st.spearman_r.toFixed(3)}</td>
                        <td className="num">{st.sign_acc_100g.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </div>

              <div style={{ minWidth: 0 }}>
                <div className="sub-title">Games within 1.2k gold at 15m, by predicted fifth</div>
                <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Fifth</th>
                      <th>Predicted</th>
                      <th>Actual win rate</th>
                      <th>Games</th>
                    </tr>
                  </thead>
                  <tbody>
                    {q.map((row: any) => (
                      <tr key={row.q}>
                        <td className="strong">{row.q}</td>
                        <td className="num">{row.pred_mean.toFixed(1)}%</td>
                        <td className={`num strong ${row.actual_wr >= 51 ? "pos" : row.actual_wr < 50 ? "neg" : ""}`}>{row.actual_wr.toFixed(2)}%</td>
                        <td className="num muted">{row.n}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </div>
            </div>

            {rep.calibration?.tf_2026_oos && (
              <div>
                <div className="sub-title">
                  2026 log-loss vs. champion-blind skill + gold, weights refit each quarter on earlier games only
                </div>
                <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Horizon</th>
                      <th>2026 games</th>
                      <th>Skill + gold LL</th>
                      <th>Log-loss Δ</th>
                      <th>z</th>
                      <th>Δ never refit after 2025</th>
                      <th>Δ with a hidden champion</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(["pregame", "10m", "15m", "20m", "25m", "30m+", "34m+"] as const).map((k) => {
                      const row = rep.calibration.tf_2026_oos[k];
                      if (!row) return null;
                      const lco =
                        k === "pregame"
                          ? rep.calibration.lco_pregame_delta_ll
                          : k === "15m"
                          ? rep.calibration.lco_15m_delta_ll
                          : k === "25m"
                          ? rep.calibration.lco_25m_delta_ll
                          : k === "34m+"
                          ? rep.calibration.lco_34m_delta_ll
                          : null;
                      return (
                        <tr key={k}>
                          <td className="strong">{k === "pregame" ? "Pre-game" : k}</td>
                          <td className="num muted">{row.n?.toLocaleString()}</td>
                          <td className="num">{row.base_ll?.toFixed(5)}</td>
                          <td className={`num strong ${row.delta_ll < 0 ? "pos" : "neg"}`}>
                            {row.delta_ll >= 0 ? "+" : ""}
                            {row.delta_ll?.toFixed(5)}
                          </td>
                          <td className="num muted">{row.z?.toFixed(1)}</td>
                          <td className="num muted">
                            {row.frozen_delta_ll >= 0 ? "+" : ""}
                            {row.frozen_delta_ll?.toFixed(5)}
                          </td>
                          <td className={`num ${lco != null && lco < 0 ? "pos strong" : "dim"}`}>
                            {lco != null ? `${lco >= 0 ? "+" : ""}${lco.toFixed(5)}` : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                </div>
                {rep.calibration.pick_rating_2026?.walk_forward && (
                  <div className="muted xs" style={{ marginTop: 8 }}>
                    Pick ratings vs. how each pick did in 2026 against skill expectation, within role (
                    {rep.calibration.pick_rating_2026.champion_roles} champion-roles): r = +
                    {rep.calibration.pick_rating_2026.walk_forward.r.toFixed(2)} (95% CI{" "}
                    {rep.calibration.pick_rating_2026.walk_forward.ci95.map((v: number) => v.toFixed(2)).join(" to ")}); ten highest rated{" "}
                    {rep.calibration.pick_rating_2026.walk_forward.top10_pp.toFixed(1)} pp, ten lowest{" "}
                    {rep.calibration.pick_rating_2026.walk_forward.bottom10_pp.toFixed(1)} pp.
                  </div>
                )}
              </div>
            )}

            {Array.isArray(rep.calibration?.feature_snr) && rep.calibration.feature_snr.length > 0 && (
              <details>
                <summary className="sub-title" style={{ cursor: "pointer", userSelect: "none" }}>
                  Variable signal-to-noise audit ({rep.calibration.feature_snr.length} active physics laws — click to expand)
                </summary>
                <div className="table-wrap" style={{ marginTop: 8, maxHeight: 320, overflowY: "auto" }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Variable</th>
                        <th>25m OOS (mN)</th>
                        <th>34m+ OOS (mN)</th>
                        <th>OOS / Train</th>
                        <th>Champ agree</th>
                        <th>VIF</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rep.calibration.feature_snr.map((row: any) => (
                        <tr key={row.feature}>
                          <td className="strong xs" style={{ fontFamily: "ui-monospace, monospace" }}>{row.feature}</td>
                          <td className={`num ${row.oos25_mn >= 0 ? "pos" : "neg"}`}>
                            {row.oos25_mn >= 0 ? "+" : ""}
                            {row.oos25_mn.toFixed(2)}
                          </td>
                          <td className={`num ${row.oos34_mn >= 0 ? "pos" : "neg"}`}>
                            {row.oos34_mn >= 0 ? "+" : ""}
                            {row.oos34_mn.toFixed(2)}
                          </td>
                          <td className={`num ${row.oos_train_ratio >= 0.5 ? "pos" : row.oos_train_ratio < 0.2 ? "neg" : "muted"}`}>
                            {row.oos_train_ratio >= 0 ? "+" : ""}
                            {row.oos_train_ratio.toFixed(2)}×
                          </td>
                          <td className="num muted">{row.champ_agree_pct.toFixed(0)}%</td>
                          <td className="num dim">{row.vif.toFixed(1)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </>
        )}
      </div>
    </div>
  );
}
