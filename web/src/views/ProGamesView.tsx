import { useEffect, useState } from "react";
import { api, MetaPayload, ProGameCard, ProGameDetail } from "../api";
import { ChampChip, ChampIcon, InfoTip, labelRole, labelUnit } from "../ui";

const LEAGUES = ["ALL", "WLDs", "MSI", "LCK", "LPL", "LEC", "LCS", "LCP", "CBLOL", "EWC", "FST"];

const TAG_FILTERS: Array<{ id: string; label: string }> = [
  { id: "ALL", label: "All Games" },
  { id: "fake_lead", label: "Fake Lead Collapses" },
  { id: "draft_diff", label: "Big Draft Diff (≥4.5pp)" },
  { id: "draft_upset", label: "Draft Upsets" },
  { id: "late_game", label: "Late Games (34m+)" },
];

function fmtDur(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${s < 10 ? "0" : ""}${s}`;
}

function fmtGold(v: number): string {
  const r = Math.round(v);
  return `${r > 0 ? "+" : ""}${r.toLocaleString()}g`;
}

function fmtGoldK(v: number): string {
  if (Math.abs(v) >= 1000) return `${v > 0 ? "+" : ""}${(v / 1000).toFixed(1)}k`;
  return `${v > 0 ? "+" : ""}${Math.round(v)}g`;
}

function symClass(sym: string): string {
  if (sym === "!!") return "sym-brilliant";
  if (sym === "!") return "sym-best";
  if (sym === "✓") return "sym-solid";
  if (sym === "?!") return "sym-inacc";
  if (sym === "?") return "sym-mistake";
  return "sym-blunder";
}

export interface BoardHandoff {
  title: string;
  blueTeam?: string;
  redTeam?: string;
  actions: Array<[number, "blue" | "red", "ban" | "pick", string, string]>;
  blueChamps: string[];
  redChamps: string[];
  jumpToPly?: number;
}

export function ProGamesView({
  meta,
  initialGameId,
  onClearInitialGame,
  onInspectChampion,
  onOpenInBoard,
}: {
  meta: MetaPayload;
  initialGameId?: string | null;
  onClearInitialGame?: () => void;
  onInspectChampion: (champ: string, role?: string) => void;
  onOpenInBoard: (handoff: BoardHandoff) => void;
}) {
  const [league, setLeague] = useState("ALL");
  const [tag, setTag] = useState("ALL");
  const [sort, setSort] = useState("date");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [listData, setListData] = useState<{
    total: number;
    games: ProGameCard[];
    tag_counts: Record<string, number>;
  } | null>(null);
  const [listBusy, setListBusy] = useState(false);

  const [selectedId, setSelectedId] = useState<string | null>(initialGameId ?? null);
  const [detail, setDetail] = useState<ProGameDetail | null>(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (initialGameId) {
      setSelectedId(initialGameId);
    }
  }, [initialGameId]);

  useEffect(() => {
    let alive = true;
    setListBusy(true);
    const t = setTimeout(() => {
      api
        .listGames({ league, tag, sort, q, offset, limit: 35 })
        .then((res) => {
          if (alive) setListData(res);
        })
        .catch((e) => {
          if (alive) setErr(String(e));
        })
        .finally(() => {
          if (alive) setListBusy(false);
        });
    }, 120);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [league, tag, sort, q, offset]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let alive = true;
    setDetailBusy(true);
    setErr(null);
    api
      .gameDetail(selectedId)
      .then((res) => {
        if (alive) setDetail(res);
      })
      .catch((e) => {
        if (alive) setErr(String(e));
      })
      .finally(() => {
        if (alive) setDetailBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedId]);

  const openGameInBoard = (d: ProGameDetail, jumpToPly?: number) => {
    onOpenInBoard({
      title: `${d.game.league} · ${d.game.blue_team} vs ${d.game.red_team} (G${d.game.game_no})`,
      blueTeam: d.game.blue_team,
      redTeam: d.game.red_team,
      actions: d.game.draft_actions,
      blueChamps: d.game.blue_champs,
      redChamps: d.game.red_champs,
      jumpToPly,
    });
  };

  // === GAME DEEP-DIVE VIEW ===
  if (selectedId) {
    const g = detail?.game;
    const phys = detail?.physics;
    const audit = detail?.draft_audit ?? [];
    const lanes = detail?.lanes ?? [];

    return (
      <>
        <div className="page-header">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <button
              className="btn-ghost"
              onClick={() => {
                setSelectedId(null);
                onClearInitialGame?.();
              }}
            >
              ← All 2026 Tier-1 Games
            </button>
            {detail && detail.series_games.length > 1 && (
              <div className="chip-row">
                {detail.series_games.map((sg) => (
                  <button
                    key={sg.game_id}
                    className={`chip ${sg.game_id === selectedId ? "active" : ""}`}
                    onClick={() => setSelectedId(sg.game_id)}
                  >
                    Game {sg.game_no} ({fmtDur(sg.duration_s)})
                  </button>
                ))}
              </div>
            )}
          </div>
          {detail && (
            <button className="btn" onClick={() => openGameInBoard(detail)}>
              Open in Draft Analysis Board ↗
            </button>
          )}
        </div>

        {err && <div className="card neg">{err}</div>}
        {detailBusy && !detail && <div className="loading">Auditing pro draft & physics telemetry…</div>}

        {detail && g && phys && (
          <>
            {/* Match Scoreboard Banner */}
            <div className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 14 }}>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 6 }}>
                    <span className="badge badge-blue">{g.league}</span>
                    <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                      {g.date} · Patch {g.patch || "?"} · Bo{g.best_of} Game {g.game_no} · {fmtDur(g.duration_s)}
                    </span>
                    {g.tags.includes("fake_lead") && <span className="badge badge-rose">Fake Lead Collapse</span>}
                    {g.tags.includes("draft_upset") && <span className="badge badge-amber">Draft Upset</span>}
                    {g.tags.includes("late_game") && <span className="badge badge-violet">Late Game 34m+</span>}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", fontSize: 20, fontWeight: 700 }}>
                    <span style={{ color: "var(--blue)" }}>
                      {g.blue_team}{" "}
                      {g.blue_won && <span className="badge badge-teal" style={{ verticalAlign: "middle", marginLeft: 4 }}>WIN</span>}
                    </span>
                    <span style={{ color: "var(--text-dim)", fontSize: 14 }}>vs</span>
                    <span style={{ color: "var(--rose)" }}>
                      {g.red_team}{" "}
                      {!g.blue_won && <span className="badge badge-rose" style={{ verticalAlign: "middle", marginLeft: 4 }}>WIN</span>}
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 6 }}>
                    Blue: {g.blue_obj?.kills ?? "?"}K · {g.blue_obj?.dragons ?? 0}D · {g.blue_obj?.barons ?? 0}B · {g.blue_obj?.towers ?? 0}T
                    {"   |   "}
                    Red: {g.red_obj?.kills ?? "?"}K · {g.red_obj?.dragons ?? 0}D · {g.red_obj?.barons ?? 0}B · {g.red_obj?.towers ?? 0}T
                  </div>
                </div>

                {/* Top 4 KPIs */}
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <div className="mini-kpi" style={{ minWidth: 132 }}>
                    <div className="mini-kpi-lbl">
                      Physics Draft
                      <InfoTip text="Pure first-principles v2 draft win probability on even skill (zero empirical champ WR tables)." />
                    </div>
                    <div className="mini-kpi-val" style={{ color: g.phys_blue_wp >= 50 ? "var(--blue)" : "var(--rose)" }}>
                      {g.phys_blue_wp >= 50 ? `Blue ${g.phys_blue_wp.toFixed(1)}%` : `Red ${(100 - g.phys_blue_wp).toFixed(1)}%`}
                    </div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                      Skill pregame: {g.pregame_blue_wp.toFixed(1)}% B
                    </div>
                  </div>

                  <div className="mini-kpi" style={{ minWidth: 132 }}>
                    <div className="mini-kpi-lbl">
                      35m Gold-Par
                      <InfoTip text="Gold lead Blue needs at 35m for a 50/50 fight. Negative means Blue can trail and still win." />
                    </div>
                    <div className={`mini-kpi-val ${g.par35 <= 0 ? "pos" : "warn"}`}>
                      {g.par35 <= 0 ? `B ${fmtGoldK(g.par35)}` : `B +${fmtGoldK(g.par35).replace("+", "")}`}
                    </div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                      Even35: {g.even35.toFixed(1)}% Blue
                    </div>
                  </div>

                  <div className="mini-kpi" style={{ minWidth: 132 }}>
                    <div className="mini-kpi-lbl">Actual GD @ 15m</div>
                    <div className="mini-kpi-val" style={{ color: g.team_gd15 >= 0 ? "var(--blue)" : "var(--rose)" }}>
                      {fmtGoldK(g.team_gd15)}
                    </div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                      Phys Exp: {fmtGoldK(g.exp_gd15)}
                    </div>
                  </div>

                  <div className="mini-kpi" style={{ minWidth: 132 }}>
                    <div className="mini-kpi-lbl">Actual GD @ 25m</div>
                    <div className="mini-kpi-val" style={{ color: g.team_gd25 >= 0 ? "var(--blue)" : "var(--rose)" }}>
                      {fmtGoldK(g.team_gd25)}
                    </div>
                    <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                      Par25: {fmtGoldK(g.par25)}
                    </div>
                  </div>
                </div>
              </div>

              {/* Bans Strip */}
              {(detail.blue_bans.length > 0 || detail.red_bans.length > 0) && (
                <div style={{ display: "flex", gap: 20, flexWrap: "wrap", marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--border)" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <span className="mono" style={{ fontSize: 11, color: "var(--blue)", fontWeight: 600 }}>BLUE BANS:</span>
                    {detail.blue_bans.map((b, i) => (
                      <span key={`${b}-${i}`} style={{ opacity: 0.78, cursor: "pointer" }} onClick={() => onInspectChampion(b)}>
                        <ChampIcon name={b} size={22} borderColor="rgba(56, 189, 248, 0.4)" />
                      </span>
                    ))}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <span className="mono" style={{ fontSize: 11, color: "var(--rose)", fontWeight: 600 }}>RED BANS:</span>
                    {detail.red_bans.map((b, i) => (
                      <span key={`${b}-${i}`} style={{ opacity: 0.78, cursor: "pointer" }} onClick={() => onInspectChampion(b)}>
                        <ChampIcon name={b} size={22} borderColor="rgba(251, 113, 133, 0.4)" />
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* ROW 1: Gold-Par vs Actual Gold Chart + Chess Draft Eval Graph */}
            <div className="grid-2">
              {/* Gold-Par vs Actual Game Gold */}
              <div className="card">
                <div className="card-title">
                  <span>
                    Gold-Par vs. Actual Game Gold (10m → 40m)
                    <InfoTip text="Amber dashed = Blue Gold-Par (gold Blue needs to break even). Bright Teal = Actual Blue gold lead at 10/15/20/25m. If Actual sits below Par, Blue is functionally behind despite a positive gold lead!" />
                  </span>
                </div>
                <div className="card-sub">
                  Teal = Actual Game Gold · Amber = Physics Gold-Par Needed · Blue dotted = Physics Expected Gold
                </div>
                <svg viewBox="0 0 540 220" width="100%" height="220">
                  {(() => {
                    const mins = [10, 15, 20, 25, 30, 35, 40];
                    const parVals = mins.map((m) => Number(phys.gold_par[String(m)] ?? 0));
                    const expVals = mins.map((m) => Number(phys.expected_gold[String(m)] ?? 0));
                    const actPts: Array<{ m: number; v: number }> = [
                      { m: 10, v: g.team_gd10 },
                      { m: 15, v: g.team_gd15 },
                      { m: 20, v: g.team_gd20 },
                      ...(g.duration_s >= 1500 ? [{ m: 25, v: g.team_gd25 }] : []),
                    ];
                    const allV = [...parVals, ...expVals, ...actPts.map((p) => p.v), 1500, -1500];
                    const maxAbs = Math.max(2500, Math.ceil(Math.max(...allV.map(Math.abs)) / 1000) * 1000);
                    const xM = (m: number) => 56 + ((m - 10) / 30) * 456;
                    const yG = (v: number) => 110 - (v / maxAbs) * 84;
                    return (
                      <>
                        <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                          <line x1="52" y1={yG(maxAbs)} x2="518" y2={yG(maxAbs)} />
                          <line x1="52" y1={yG(-maxAbs)} x2="518" y2={yG(-maxAbs)} />
                        </g>
                        <line x1="52" y1="110" x2="518" y2="110" stroke="var(--text-dim)" strokeWidth="1.2" />
                        <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                          <text x="46" y={yG(maxAbs) + 3}>+{Math.round(maxAbs / 1000)}k</text>
                          <text x="46" y="113">0g</text>
                          <text x="46" y={yG(-maxAbs) + 3}>-{Math.round(maxAbs / 1000)}k</text>
                        </g>
                        {/* Expected Gold (Blue dotted) */}
                        <polyline
                          fill="none"
                          stroke="var(--blue)"
                          strokeWidth="1.6"
                          strokeDasharray="3,3"
                          opacity="0.7"
                          points={mins.map((m, i) => `${xM(m)},${yG(expVals[i])}`).join(" ")}
                        />
                        {/* Gold-Par (Amber dashed) */}
                        <polyline
                          fill="none"
                          stroke="var(--amber)"
                          strokeWidth="2.2"
                          strokeDasharray="6,3"
                          points={mins.map((m, i) => `${xM(m)},${yG(parVals[i])}`).join(" ")}
                        />
                        {/* Actual Game Gold (Teal solid) */}
                        <polyline
                          fill="none"
                          stroke="var(--teal)"
                          strokeWidth="3"
                          points={actPts.map((p) => `${xM(p.m)},${yG(p.v)}`).join(" ")}
                        />
                        {actPts.map((p) => (
                          <g key={p.m}>
                            <circle cx={xM(p.m)} cy={yG(p.v)} r="4.5" fill="var(--teal)" />
                            <text
                              x={xM(p.m)}
                              y={p.v >= 0 ? Math.max(16, yG(p.v) - 9) : Math.min(194, yG(p.v) + 14)}
                              textAnchor="middle"
                              fill="var(--teal)"
                              fontSize="9.5"
                              fontWeight="700"
                              fontFamily="var(--font-mono)"
                              className="svg-lbl"
                            >
                              {fmtGoldK(p.v)}
                            </text>
                          </g>
                        ))}
                        {mins.map((m) => (
                          <text key={m} x={xM(m)} y="210" textAnchor="middle" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)">
                            {m}m
                          </text>
                        ))}
                      </>
                    );
                  })()}
                </svg>
              </div>

              {/* Chess-Style Draft Eval Graph */}
              <div className="card">
                <div className="card-title">
                  <span>
                    Draft Eval Graph (Pick 1 → Pick 10)
                    <InfoTip text="Blue's v2 Physics win probability after each sequential pick in the pro draft. Click any node to open the Draft Board right before that pick." />
                  </span>
                </div>
                <div className="card-sub">
                  Above 50% favors {g.blue_team} (Blue) · Below 50% favors {g.red_team} (Red)
                </div>
                <svg viewBox="0 0 540 220" width="100%" height="220">
                  {(() => {
                    const pts = [{ label: "Init", wp: 50.0, side: "blue", champ: "", ply: 0, sym: "" }].concat(
                      audit.map((a) => ({
                        label: a.label,
                        wp: a.blue_win_pct,
                        side: a.side,
                        champ: a.champion,
                        ply: a.ply,
                        sym: a.symbol,
                      }))
                    );
                    const minW = Math.min(43, Math.floor(Math.min(...pts.map((p) => p.wp)) - 2));
                    const maxW = Math.max(57, Math.ceil(Math.max(...pts.map((p) => p.wp)) + 2));
                    const span = Math.max(10, maxW - minW);
                    const xP = (i: number) => 48 + (i / 10) * 468;
                    const yW = (w: number) => 176 - ((w - minW) / span) * 148;
                    const y50 = yW(50);
                    return (
                      <>
                        <rect x="48" y="28" width="468" height={Math.max(0, y50 - 28)} fill="rgba(56, 189, 248, 0.06)" />
                        <rect x="48" y={y50} width="468" height={Math.max(0, 176 - y50)} fill="rgba(251, 113, 133, 0.06)" />
                        <line x1="48" y1={y50} x2="516" y2={y50} stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                        <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                          <text x="42" y="32">{maxW}%</text>
                          <text x="42" y={y50 + 3}>50%</text>
                          <text x="42" y="180">{minW}%</text>
                        </g>
                        <polyline
                          fill="none"
                          stroke="var(--text)"
                          strokeWidth="2.3"
                          points={pts.map((p, i) => `${xP(i)},${yW(p.wp)}`).join(" ")}
                        />
                        {pts.map((p, i) => (
                          <g
                            key={`${p.label}-${i}`}
                            style={{ cursor: i > 0 ? "pointer" : "default" }}
                            onClick={() => i > 0 && openGameInBoard(detail, Math.max(0, audit[i - 1].seq - 1))}
                          >
                            <circle
                              cx={xP(i)}
                              cy={yW(p.wp)}
                              r={i === 0 ? 3.5 : 4.8}
                              fill={i === 0 ? "var(--text-dim)" : p.side === "blue" ? "var(--blue)" : "var(--rose)"}
                              stroke="var(--bg-card)"
                              strokeWidth="1.5"
                            />
                            {i > 0 && (
                              <text
                                x={xP(i)}
                                y={p.wp >= 50 ? yW(p.wp) - 9 : yW(p.wp) + 14}
                                textAnchor="middle"
                                fill={p.sym === "??" || p.sym === "?" ? "var(--rose)" : p.sym === "!!" ? "var(--teal)" : "var(--text-muted)"}
                                fontSize="9"
                                fontWeight="700"
                                fontFamily="var(--font-mono)"
                                className="svg-lbl"
                              >
                                {p.sym}
                              </text>
                            )}
                            <text x={xP(i)} y="200" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)">
                              {p.label}
                            </text>
                          </g>
                        ))}
                      </>
                    );
                  })()}
                </svg>
              </div>
            </div>

            {/* ROW 2: Lane-by-Lane Physics vs Actual vs Deconfounded Table */}
            <div className="card">
              <div className="card-title">
                <span>
                  Lane-by-Lane: Physics Expectation vs. Pro Reality (@ 15m)
                  <InfoTip text="Compares Pure Physics expected GD@15 against Actual GD@15 and Skill-Deconfounded GD@15. 'Blue vs Physics' isolates how much the player outperformed their champion matchup." />
                </span>
              </div>
              <div style={{ overflowX: "auto" }}>
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>{g.blue_team} (Blue)</th>
                      <th>{g.red_team} (Red)</th>
                      <th>Physics GD@15</th>
                      <th>Actual GD@15</th>
                      <th>Skill-Deconf GD@15</th>
                      <th>Blue vs. Physics</th>
                      <th>CSD / XPD @15</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lanes.map((ln) => (
                      <tr key={ln.role}>
                        <td style={{ fontWeight: 600 }}>{labelRole(ln.role)}</td>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <ChampChip name={ln.blue_champ} side="blue" size={22} onClick={() => onInspectChampion(ln.blue_champ, ln.role)} />
                            <span style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{ln.blue_player}</span>
                            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                              {ln.blue_kda.join("/")}
                            </span>
                          </div>
                        </td>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <ChampChip name={ln.red_champ} side="red" size={22} onClick={() => onInspectChampion(ln.red_champ, ln.role)} />
                            <span style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{ln.red_player}</span>
                            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                              {ln.red_kda.join("/")}
                            </span>
                          </div>
                        </td>
                        <td className="mono" style={{ color: ln.phys_gd15 >= 0 ? "var(--blue)" : "var(--rose)" }}>
                          {fmtGold(ln.phys_gd15)}
                        </td>
                        <td className="mono" style={{ fontWeight: 600, color: ln.actual_gd15 >= 0 ? "var(--blue)" : "var(--rose)" }}>
                          {fmtGold(ln.actual_gd15)}
                        </td>
                        <td className="mono" style={{ color: "var(--text-muted)" }}>
                          {fmtGold(ln.deconf_gd15)}
                        </td>
                        <td className={`mono ${ln.blue_vs_physics >= 150 ? "pos" : ln.blue_vs_physics <= -150 ? "neg" : ""}`} style={{ fontWeight: 700 }}>
                          {fmtGold(ln.blue_vs_physics)}
                        </td>
                        <td className="mono" style={{ fontSize: 11, color: "var(--text-dim)" }}>
                          {ln.csd15 > 0 ? "+" : ""}{Math.round(ln.csd15)} / {ln.xpd15 > 0 ? "+" : ""}{Math.round(ln.xpd15)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* ROW 3: Move-by-Move Draft Audit + Coupled 2v2/3v3 Skirmishes */}
            <div className="grid-asymmetric">
              <div className="card">
                <div className="card-title">
                  <span>Move-by-Move Draft Audit (Chess Grades)</span>
                </div>
                <div className="card-sub">
                  Each pick graded against the best legal same-role engine move at that exact ply.
                </div>
                <div style={{ overflowX: "auto" }}>
                  <table className="compact-table">
                    <thead>
                      <tr>
                        <th>Pick</th>
                        <th>Champion</th>
                        <th>Role</th>
                        <th>Eval (Blue)</th>
                        <th>Grade</th>
                        <th>Best Engine Alt</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {audit.map((a) => (
                        <tr key={`${a.ply}-${a.champion}`}>
                          <td className="mono" style={{ fontWeight: 700, color: a.side === "blue" ? "var(--blue)" : "var(--rose)" }}>
                            {a.label}
                          </td>
                          <td>
                            <ChampChip name={a.champion} side={a.side} size={20} onClick={() => onInspectChampion(a.champion, a.role)} />
                          </td>
                          <td style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{labelRole(a.role)}</td>
                          <td className="mono">{a.blue_win_pct.toFixed(1)}%</td>
                          <td>
                            <span className={`sym-pill ${symClass(a.symbol)}`} title={a.verdict}>
                              {a.symbol} {a.verdict}
                            </span>
                          </td>
                          <td>
                            {a.best_alt ? (
                              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                                <ChampChip name={a.best_alt} size={18} onClick={() => onInspectChampion(a.best_alt!, a.role)} />
                                <span className="mono" style={{ fontSize: 11, color: "var(--teal)" }}>
                                  ({a.best_alt_blue_wp?.toFixed(1)}%)
                                </span>
                              </span>
                            ) : (
                              <span className="mono" style={{ fontSize: 11, color: "var(--text-dim)" }}>Optimal</span>
                            )}
                          </td>
                          <td>
                            <button
                              className="swap-btn"
                              style={{ marginTop: 0 }}
                              onClick={() => openGameInBoard(detail, Math.max(0, a.seq - 1))}
                            >
                              Branch ↗
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="card">
                <div className="card-title">
                  <span>5v5 Mechanics &amp; Coupled Skirmishes</span>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 12, marginTop: 8 }}>
                  {/* Damage Profile */}
                  <div style={{ background: "var(--bg-elev)", borderRadius: 8, padding: 10, border: "1px solid var(--border)" }}>
                    <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 6, fontWeight: 600 }}>Damage Mix (3-Item Profile)</div>
                    <div className="mono" style={{ fontSize: 11.5, display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                      <span style={{ color: "var(--blue)" }}>Blue: {phys.damage_profiles.blue_phys_pct.toFixed(0)}% AD / {phys.damage_profiles.blue_magic_pct.toFixed(0)}% AP</span>
                    </div>
                    <div className="mono" style={{ fontSize: 11.5, display: "flex", justifyContent: "space-between" }}>
                      <span style={{ color: "var(--rose)" }}>Red: {phys.damage_profiles.red_phys_pct.toFixed(0)}% AD / {phys.damage_profiles.red_magic_pct.toFixed(0)}% AP</span>
                    </div>
                  </div>

                  {/* 2v2 / 3v3 Unit Skirmishes */}
                  <table className="compact-table">
                    <thead>
                      <tr>
                        <th>Skirmish Unit</th>
                        <th>Blue Fight %</th>
                        <th>Exp GD@15</th>
                      </tr>
                    </thead>
                    <tbody>
                      {phys.unit_skirmishes.map((u) => (
                        <tr key={u.unit}>
                          <td style={{ fontWeight: 500 }}>{labelUnit(u.unit)}</td>
                          <td className="mono" style={{ color: u.fight_win_pct >= 50 ? "var(--blue)" : "var(--rose)", fontWeight: 600 }}>
                            {u.fight_win_pct.toFixed(1)}%
                          </td>
                          <td className="mono" style={{ color: u.delta_gd15 >= 0 ? "var(--blue)" : "var(--rose)" }}>
                            {fmtGold(u.delta_gd15)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </>
        )}
      </>
    );
  }

  // === PRO GAMES BROWSER VIEW ===
  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">2026 Tier-1 Pro Games &amp; Drafts</h1>
          <p className="page-desc">
            Dive into all {(meta.counts.tier1_games_2026 ?? 2900).toLocaleString()} Tier-1 2026 games — compare v2 first-principles draft physics, Gold-Par curves, and move-by-move draft audits against actual pro reality.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <input
            type="text"
            placeholder="Search team, player, or champ…"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            style={{ width: 230 }}
          />
          <select
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              setOffset(0);
            }}
          >
            <option value="date">Sort: Most Recent</option>
            <option value="fake_lead">Sort: Wildest Fake Leads</option>
            <option value="draft_diff">Sort: Biggest Draft Diff</option>
            <option value="par35">Sort: Steepest 35m Par</option>
            <option value="duration">Sort: Longest Games</option>
          </select>
        </div>
      </div>

      {/* League & Highlight Tag Filter Chips */}
      <div className="card" style={{ padding: "12px 14px", display: "flex", flexDirection: "column", gap: 10 }}>
        <div className="chip-row">
          {LEAGUES.map((lg) => (
            <button
              key={lg}
              className={`chip ${league === lg ? "active" : ""}`}
              onClick={() => {
                setLeague(lg);
                setOffset(0);
              }}
            >
              {lg}
            </button>
          ))}
        </div>
        <div className="chip-row">
          {TAG_FILTERS.map((tf) => {
            const cnt = tf.id === "ALL" ? listData?.tag_counts?.all : listData?.tag_counts?.[tf.id];
            return (
              <button
                key={tf.id}
                className={`chip ${tag === tf.id ? "active" : ""}`}
                onClick={() => {
                  setTag(tf.id);
                  setOffset(0);
                }}
                style={{ fontSize: 11.5 }}
              >
                {tf.label}
                {cnt != null && <span className="mono" style={{ opacity: 0.7, marginLeft: 5 }}>({cnt})</span>}
              </button>
            );
          })}
        </div>
      </div>

      {err && <div className="card neg">{err}</div>}

      {/* Results Header & Pagination */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12, color: "var(--text-muted)" }}>
        <span>
          {listBusy ? "Loading games…" : `Showing ${listData?.games.length ?? 0} of ${listData?.total?.toLocaleString() ?? 0} games`}
        </span>
        {listData && listData.total > 35 && (
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <button className="btn-ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 35))}>
              ← Prev
            </button>
            <span className="mono" style={{ fontSize: 11.5 }}>
              {offset + 1}–{Math.min(offset + 35, listData.total)}
            </span>
            <button
              className="btn-ghost"
              disabled={offset + 35 >= listData.total}
              onClick={() => setOffset(offset + 35)}
            >
              Next →
            </button>
          </div>
        )}
      </div>

      {/* Game Cards List */}
      <div className="game-list">
        {(listData?.games ?? []).map((g) => (
          <div key={g.game_id} className="game-row" onClick={() => setSelectedId(g.game_id)}>
            <div>
              <span className="badge badge-blue" style={{ fontSize: 10.5 }}>{g.league}</span>
              <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 4 }}>{g.date}</div>
            </div>

            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, fontSize: 13 }}>
                <span style={{ color: g.blue_won ? "var(--blue)" : "var(--text-muted)" }}>
                  {g.blue_team}
                  {g.blue_won ? " ✓" : ""}
                </span>
                <span style={{ color: "var(--text-dim)", fontSize: 11 }}>vs</span>
                <span style={{ color: !g.blue_won ? "var(--rose)" : "var(--text-muted)" }}>
                  {g.red_team}
                  {!g.blue_won ? " ✓" : ""}
                </span>
              </div>
              <div style={{ display: "flex", gap: 5, marginTop: 4, flexWrap: "wrap" }}>
                <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                  G{g.game_no}/Bo{g.best_of} · {fmtDur(g.duration_s)} · p{g.patch}
                </span>
                {g.tags.includes("fake_lead") && <span className="badge badge-rose" style={{ fontSize: 9.5, padding: "1px 5px" }}>Fake Lead</span>}
                {g.tags.includes("draft_upset") && <span className="badge badge-amber" style={{ fontSize: 9.5, padding: "1px 5px" }}>Draft Upset</span>}
              </div>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <div className="draft-icons-mini">
                {g.blue_champs.map((c) => (
                  <ChampIcon key={`b-${c}`} name={c} size={22} borderColor="rgba(56, 189, 248, 0.5)" />
                ))}
              </div>
              <span style={{ color: "var(--text-dim)", fontSize: 10.5 }}>vs</span>
              <div className="draft-icons-mini">
                {g.red_champs.map((c) => (
                  <ChampIcon key={`r-${c}`} name={c} size={22} borderColor="rgba(251, 113, 133, 0.5)" />
                ))}
              </div>
            </div>

            <div className="mono" style={{ fontSize: 11.5 }}>
              <div>
                Phys:{" "}
                <strong style={{ color: g.phys_blue_wp >= 50 ? "var(--blue)" : "var(--rose)" }}>
                  {g.phys_blue_wp >= 50 ? `B ${g.phys_blue_wp.toFixed(1)}%` : `R ${(100 - g.phys_blue_wp).toFixed(1)}%`}
                </strong>
              </div>
              <div style={{ color: "var(--text-muted)", fontSize: 10.5 }}>
                Par35: <span style={{ color: g.par35 <= 0 ? "var(--blue)" : "var(--rose)" }}>{fmtGoldK(g.par35)}</span>
              </div>
            </div>

            <div className="mono" style={{ fontSize: 11, textAlign: "right" }}>
              <div style={{ color: g.team_gd15 >= 0 ? "var(--blue)" : "var(--rose)" }}>15m {fmtGoldK(g.team_gd15)}</div>
              <div style={{ color: g.team_gd25 >= 0 ? "var(--blue)" : "var(--rose)", opacity: 0.85 }}>25m {fmtGoldK(g.team_gd25)}</div>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
