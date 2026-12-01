import { useEffect, useState } from "react";
import { api } from "../api";
import { InfoTip, TeamBadge, labelRole } from "../ui";

const FEATURED_LEAGUES: Array<{ id: string; label: string }> = [
  { id: "TIER1", label: "Tier-1 Pro" },
  { id: "WLDs", label: "Worlds" },
  { id: "LCK", label: "LCK" },
  { id: "LPL", label: "LPL" },
  { id: "LEC", label: "LEC" },
  { id: "LCS", label: "LCS" },
  { id: "ALL", label: "All Leagues" },
];

type TeamSortKey = "win_pct" | "draft_edge_g" | "early_exec_g" | "mid_conv_g" | "late_clutch_pp";
type PoeSortKey = "poe_gd15" | "poe_gd25" | "poe_xp15" | "eff_n";

function classifyTeam(t: any): string {
  if (t.mid_conv_g >= 1500 && t.late_clutch_pp >= 2.0) return "Macro & Clutch Juggernaut";
  if (t.early_exec_g >= 900 && t.mid_conv_g >= 1500) return "Early-to-Mid Snowballer";
  if (t.late_clutch_pp >= 2.5) return "Late-Game Clutch Specialist";
  if (t.draft_edge_g >= 120) return "Draft-Edge Team";
  if (t.early_exec_g >= 600) return "Strong Early Laners";
  return "Balanced Profile";
}

function displayLeague(lg: string): string {
  if (lg === "WLDs") return "Worlds";
  if (lg === "TIER1") return "Tier-1 Pro";
  if (lg === "ALL") return "All Leagues";
  return lg;
}

export function TeamDnaView() {
  const [league, setLeague] = useState("TIER1");
  const [teams, setTeams] = useState<any[]>([]);
  const [teamSort, setTeamSort] = useState<{ key: TeamSortKey; asc: boolean }>({ key: "win_pct", asc: false });
  const [role, setRole] = useState("ALL");
  const [poeSort, setPoeSort] = useState<{ key: PoeSortKey; order: "desc" | "asc" }>({ key: "poe_gd15", order: "desc" });
  const [players, setPlayers] = useState<any[]>([]);
  const [hovered, setHovered] = useState<any>(null);
  const [cmpA, setCmpA] = useState<string>("Gen.G");
  const [cmpB, setCmpB] = useState<string>("Bilibili Gaming");

  useEffect(() => {
    api.teamsDna(league, 18).then((res) => {
      setTeams(res.teams);
      if (res.teams.length >= 2) {
        if (!res.teams.some((t) => t.name === cmpA)) setCmpA(res.teams[0].name);
        if (!res.teams.some((t) => t.name === cmpB)) setCmpB(res.teams[1].name);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [league]);

  useEffect(() => {
    api.playersPoe(role, league, poeSort.key, poeSort.order, 25).then((res) => setPlayers(res.players));
  }, [role, league, poeSort]);

  const sortedTeams = [...teams].sort((a, b) => {
    const diff = Number(a[teamSort.key] ?? 0) - Number(b[teamSort.key] ?? 0);
    return teamSort.asc ? diff : -diff;
  });

  const toggleTeamSort = (key: TeamSortKey) => {
    setTeamSort((prev) => (prev.key === key ? { key, asc: !prev.asc } : { key, asc: false }));
  };

  const togglePoeSort = (key: PoeSortKey) => {
    setPoeSort((prev) => (prev.key === key ? { key, order: prev.order === "desc" ? "asc" : "desc" } : { key, order: "desc" }));
  };

  const sortArrow = (active: boolean, asc: boolean) => (active ? (asc ? " ▲" : " ▼") : "");

  const teamA = teams.find((t) => t.name === cmpA) ?? teams[0];
  const teamB = teams.find((t) => t.name === cmpB) ?? teams[1];

  // Scatter bounds: Early Execution (GD15) vs Mid Conversion (GD25 - GD15)
  const xs = teams.map((t) => Number(t.early_exec_g ?? 0));
  const ys = teams.map((t) => Number(t.mid_conv_g ?? 0));
  const maxX = Math.max(1500, ...xs.map(Math.abs));
  const maxY = Math.max(2500, ...ys.map(Math.abs));
  const toX = (v: number) => 310 + (v / maxX) * 255;
  const toY = (v: number) => 150 - (v / maxY) * 120;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Pro Team DNA &amp; Player POE</h1>
          <p className="page-desc">
            4-Stage decomposition (Draft Edge → Early Execution → Mid-Game Conversion → Late-Game Clutch) across 364 pro teams &amp; 2,319 players.
          </p>
        </div>
        <div className="chip-row">
          {FEATURED_LEAGUES.map((lg) => (
            <button
              key={lg.id}
              className={`chip ${league === lg.id ? "active" : ""}`}
              onClick={() => setLeague(lg.id)}
            >
              {lg.label}
            </button>
          ))}
        </div>
      </div>

      {/* Head-to-Head 4-Stage Team DNA Compare */}
      {teamA && teamB && (
        <div className="card">
          <div className="card-title" style={{ flexWrap: "wrap" }}>
            <span>
              Head-to-Head Team DNA Comparison
              <InfoTip text="Decomposes how each team wins into 4 stages: Draft Edge (25m Par), Early Laning (15m gold over draft), Mid Macro (15m to 25m gold growth), and Late Clutch (wins above 25m gold expectation)." />
            </span>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", maxWidth: "100%" }}>
              <select value={teamA.name} onChange={(e) => setCmpA(e.target.value)} style={{ maxWidth: 185 }}>
                {teams.slice(0, 60).map((t) => <option key={t.team_id} value={t.name}>{t.name}</option>)}
              </select>
              <span className="mono" style={{ color: "var(--text-dim)" }}>vs</span>
              <select value={teamB.name} onChange={(e) => setCmpB(e.target.value)} style={{ maxWidth: 185 }}>
                {teams.slice(0, 60).map((t) => <option key={t.team_id} value={t.name}>{t.name}</option>)}
              </select>
            </div>
          </div>

          <div className="grid-2" style={{ gap: 12, marginTop: 10, marginBottom: 12 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap", background: "var(--bg-elev)", padding: "9px 12px", borderRadius: 8, border: "1px solid rgba(56,189,248,0.3)" }}>
              <TeamBadge name={teamA.name} league={displayLeague(teamA.primary_league ?? teamA.league)} size={26} />
              <span className="badge badge-blue">{classifyTeam(teamA)} · {Number(teamA.win_pct).toFixed(1)}% WR</span>
            </div>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap", background: "var(--bg-elev)", padding: "9px 12px", borderRadius: 8, border: "1px solid rgba(251,113,133,0.3)" }}>
              <TeamBadge name={teamB.name} league={displayLeague(teamB.primary_league ?? teamB.league)} size={26} />
              <span className="badge badge-rose">{classifyTeam(teamB)} · {Number(teamB.win_pct).toFixed(1)}% WR</span>
            </div>
          </div>

          <div className="grid-4" style={{ gap: 10 }}>
            {[
              { lbl: "1. Draft Edge", a: teamA.draft_edge_g, b: teamB.draft_edge_g, unit: "g" },
              { lbl: "2. 15m Laning", a: teamA.early_exec_g, b: teamB.early_exec_g, unit: "g" },
              { lbl: "3. 15→25m Macro", a: teamA.mid_conv_g, b: teamB.mid_conv_g, unit: "g" },
              { lbl: "4. Late Clutch", a: teamA.late_clutch_pp, b: teamB.late_clutch_pp, unit: "pp" },
            ].map((st) => {
              const aWins = st.a >= st.b;
              const fmt = (v: number) => `${v >= 0 ? "+" : ""}${st.unit === "g" ? Math.round(v) : v.toFixed(1)}${st.unit}`;
              return (
                <div key={st.lbl} className="mini-kpi">
                  <div className="mini-kpi-lbl">{st.lbl}</div>
                  <div style={{ display: "flex", justifyContent: "space-between", marginTop: 6, fontSize: 12.5 }} className="mono">
                    <span style={{ color: aWins ? "var(--teal)" : "var(--text-muted)", fontWeight: aWins ? 700 : 400 }}>{fmt(st.a)}</span>
                    <span style={{ color: !aWins ? "var(--rose)" : "var(--text-muted)", fontWeight: !aWins ? 700 : 400 }}>{fmt(st.b)}</span>
                  </div>
                  <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 3 }}>
                    Edge: <strong style={{ color: aWins ? "var(--blue)" : "var(--rose)" }}>{aWins ? teamA.name : teamB.name}</strong>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* 4-Stage Scatter Plot */}
      <div className="card">
        <div className="card-title" style={{ flexWrap: "wrap" }}>
          <span>Early Execution vs Mid-Game Conversion ({teams.length} Teams)</span>
          {hovered && (
            <span className="mono pos" style={{ fontSize: 11.5 }}>
              {hovered.name} ({displayLeague(hovered.primary_league ?? hovered.league)}) · WR {Number(hovered.win_pct).toFixed(1)}% · Early {Math.round(hovered.early_exec_g)}g · Mid {Math.round(hovered.mid_conv_g)}g · Clutch {hovered.late_clutch_pp >= 0 ? "+" : ""}{Number(hovered.late_clutch_pp).toFixed(1)}pp
            </span>
          )}
        </div>
        <div className="card-sub">
          X = Early Execution (15m gold over draft) · Y = Mid-Game Conversion (15→25m gold growth) · Color = Late Clutch (teal positive, rose negative)
        </div>
        <div className="table-wrap">
          <svg viewBox="0 0 620 300" style={{ width: "100%", minWidth: 460, height: 290, display: "block" }}>
            <line x1="45" y1="150" x2="585" y2="150" stroke="var(--border-strong)" strokeDasharray="3,3" />
            <line x1="310" y1="22" x2="310" y2="278" stroke="var(--border-strong)" strokeDasharray="3,3" />
            <text x="580" y="144" fill="var(--text-dim)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="end">STRONG EARLY →</text>
            <text x="316" y="34" fill="var(--text-dim)" fontSize="10" fontFamily="var(--font-mono)">↑ ELITE MID CONVERSION</text>
            <text x="52" y="144" fill="var(--text-dim)" fontSize="10" fontFamily="var(--font-mono)">← SLOW EARLY</text>

            {(() => {
              const pts = teams.slice(0, 65).map((t) => {
                const cx = toX(t.early_exec_g);
                const cy = toY(t.mid_conv_g);
                const r = Math.max(4, Math.min(9.5, (t.win_pct - 28) / 5.5));
                const col = t.late_clutch_pp >= 0 ? "var(--teal)" : "var(--rose)";
                const distFromOrigin = Math.hypot((cx - 310) / 255, (cy - 150) / 120);
                return { t, cx, cy, r, col, distFromOrigin };
              });
              // Prioritize labeling: compare teams, extreme quadrant outliers, then top win-rate teams without overlapping!
              const labelOrder = [...pts].sort((a, b) => {
                const aSel = a.t.name === cmpA || a.t.name === cmpB ? 1 : 0;
                const bSel = b.t.name === cmpA || b.t.name === cmpB ? 1 : 0;
                if (aSel !== bSel) return bSel - aSel;
                const aOut = a.distFromOrigin >= 0.88 ? 1 : 0;
                const bOut = b.distFromOrigin >= 0.88 ? 1 : 0;
                if (aOut !== bOut) return bOut - aOut;
                return Number(b.t.win_pct) - Number(a.t.win_pct);
              });
              const placed: Array<{ x: number; y: number }> = [];
              const labelPos = new Map<string, number>();
              for (const p of labelOrder) {
                const isSel = p.t.name === cmpA || p.t.name === cmpB;
                const lyAbove = p.cy - p.r - 3;
                const lyBelow = p.cy + p.r + 11;
                const collidesAbove = placed.some((q) => Math.abs(q.x - p.cx) < 62 && Math.abs(q.y - lyAbove) < 13);
                if (isSel) {
                  // Compare teams are ALWAYS labeled — place below dot if above collides!
                  const ly = collidesAbove ? lyBelow : lyAbove;
                  placed.push({ x: p.cx, y: ly });
                  labelPos.set(p.t.team_id, ly);
                } else if (!collidesAbove && labelPos.size < 16) {
                  placed.push({ x: p.cx, y: lyAbove });
                  labelPos.set(p.t.team_id, lyAbove);
                }
              }
              return pts.map(({ t, cx, cy, r, col }) => {
                const isSelA = t.name === cmpA;
                const isSelB = t.name === cmpB;
                const ly = labelPos.get(t.team_id);
                return (
                  <g
                    key={t.team_id}
                    style={{ cursor: "pointer" }}
                    onMouseEnter={() => setHovered(t)}
                    onMouseLeave={() => setHovered(null)}
                    onClick={() => setCmpB(t.name)}
                  >
                    {(isSelA || isSelB) && (
                      <circle
                        cx={cx}
                        cy={cy}
                        r={r + 3.5}
                        fill="none"
                        stroke={isSelA ? "var(--blue)" : "var(--rose)"}
                        strokeWidth="1.8"
                      />
                    )}
                    <circle cx={cx} cy={cy} r={r} fill={col} fillOpacity={0.82} stroke="var(--bg)" strokeWidth="1" />
                    {ly !== undefined && (
                      <text
                        x={cx}
                        y={ly}
                        className="svg-lbl"
                        fill={isSelA ? "var(--blue)" : isSelB ? "var(--rose)" : "var(--text)"}
                        fontWeight={isSelA || isSelB ? 700 : 400}
                        fontSize="10"
                        fontFamily="var(--font-sans)"
                        textAnchor="middle"
                      >
                        {t.name.length > 14 ? t.name.slice(0, 13) + "…" : t.name}
                      </text>
                    )}
                  </g>
                );
              });
            })()}
          </svg>
        </div>
      </div>

      {/* Team DNA Table + Player POE Leaderboard */}
      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Team DNA Leaderboard ({displayLeague(league)})</span>
            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>Click headers to sort</span>
          </div>
          <div className="card-sub">Minimum 18 effective games · Multi-league teams appear in every league they played</div>
          <div className="table-wrap" style={{ maxHeight: 420, overflowY: "auto" }}>
            <table className="compact-table">
              <thead>
                <tr>
                  <th>Team</th>
                  <th className="th-sort" onClick={() => toggleTeamSort("win_pct")}>WR{sortArrow(teamSort.key === "win_pct", teamSort.asc)}</th>
                  <th className="th-sort" onClick={() => toggleTeamSort("draft_edge_g")}>Draft{sortArrow(teamSort.key === "draft_edge_g", teamSort.asc)}</th>
                  <th className="th-sort" onClick={() => toggleTeamSort("early_exec_g")}>Early{sortArrow(teamSort.key === "early_exec_g", teamSort.asc)}</th>
                  <th className="th-sort" onClick={() => toggleTeamSort("mid_conv_g")}>Mid{sortArrow(teamSort.key === "mid_conv_g", teamSort.asc)}</th>
                  <th className="th-sort" onClick={() => toggleTeamSort("late_clutch_pp")}>Clutch{sortArrow(teamSort.key === "late_clutch_pp", teamSort.asc)}</th>
                </tr>
              </thead>
              <tbody>
                {sortedTeams.slice(0, 50).map((t) => (
                  <tr key={t.team_id} className="clickable" onClick={() => setCmpA(t.name)}>
                    <td>
                      <TeamBadge name={t.name} league={displayLeague(t.primary_league ?? t.league)} size={21} />
                    </td>
                    <td className="mono" style={{ fontWeight: 700 }}>{Number(t.win_pct).toFixed(1)}%</td>
                    <td className={`mono ${t.draft_edge_g >= 0 ? "pos" : "neg"}`}>{Math.round(t.draft_edge_g)}g</td>
                    <td className={`mono ${t.early_exec_g >= 0 ? "pos" : "neg"}`}>{Math.round(t.early_exec_g)}g</td>
                    <td className={`mono ${t.mid_conv_g >= 0 ? "pos" : "neg"}`}>{Math.round(t.mid_conv_g)}g</td>
                    <td className={`mono ${t.late_clutch_pp >= 0 ? "pos" : "neg"}`}>
                      {t.late_clutch_pp >= 0 ? "+" : ""}{Number(t.late_clutch_pp).toFixed(1)}pp
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-title" style={{ flexWrap: "wrap" }}>
            <span>
              Player Performance Over Expected ({displayLeague(league)})
              <InfoTip text="POE = gold & XP earned above what an average pro gets in the exact same champion matchup. Toggle Top/Bottom to spot standout carries or biggest lane liabilities." />
            </span>
            <div className="chip-row">
              <button
                className={`chip ${poeSort.order === "desc" ? "active" : ""}`}
                style={{ padding: "2px 8px", fontSize: 11 }}
                onClick={() => setPoeSort((p) => ({ ...p, order: "desc" }))}
              >
                Top
              </button>
              <button
                className={`chip ${poeSort.order === "asc" ? "active" : ""}`}
                style={{ padding: "2px 8px", fontSize: 11 }}
                onClick={() => setPoeSort((p) => ({ ...p, order: "asc" }))}
              >
                Bottom
              </button>
            </div>
          </div>
          <div className="chip-row" style={{ margin: "6px 0 8px" }}>
            {["ALL", "top", "jng", "mid", "bot", "sup"].map((r) => (
              <button
                key={r}
                className={`chip ${role === r ? "active" : ""}`}
                style={{ padding: "2px 8px", fontSize: 11 }}
                onClick={() => setRole(r)}
              >
                {r === "ALL" ? "All Roles" : labelRole(r)}
              </button>
            ))}
          </div>
          <div className="table-wrap" style={{ maxHeight: 400, overflowY: "auto" }}>
            <table className="compact-table">
              <thead>
                <tr>
                  <th>Player</th>
                  <th>Team</th>
                  <th>Role</th>
                  <th className="th-sort" onClick={() => togglePoeSort("poe_gd15")}>15m Gold{sortArrow(poeSort.key === "poe_gd15", poeSort.order === "asc")}</th>
                  <th className="th-sort" onClick={() => togglePoeSort("poe_gd25")}>25m Gold{sortArrow(poeSort.key === "poe_gd25", poeSort.order === "asc")}</th>
                  <th className="th-sort" onClick={() => togglePoeSort("eff_n")}>Games{sortArrow(poeSort.key === "eff_n", poeSort.order === "asc")}</th>
                </tr>
              </thead>
              <tbody>
                {players.slice(0, 50).map((p, i) => (
                  <tr key={`${p.name}-${p.role}-${i}`}>
                    <td style={{ fontWeight: 600 }}>{p.name}</td>
                    <td style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{p.team || "—"}</td>
                    <td style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{labelRole(p.role)}</td>
                    <td className={`mono ${p.poe_gd15 >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                      {p.poe_gd15 >= 0 ? "+" : ""}{Math.round(p.poe_gd15)}g
                    </td>
                    <td className={`mono ${p.poe_gd25 >= 0 ? "pos" : "neg"}`}>
                      {p.poe_gd25 >= 0 ? "+" : ""}{Math.round(p.poe_gd25)}g
                    </td>
                    <td className="mono" style={{ color: "var(--text-dim)" }}>{Math.round(p.eff_n)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}
