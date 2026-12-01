import { useEffect, useState } from "react";
import { api } from "../api";
import { TeamBadge, labelRole } from "../ui";

const FEATURED_LEAGUES: Array<{ id: string; label: string }> = [
  { id: "ALL", label: "All Leagues" },
  { id: "WLDs", label: "Worlds" },
  { id: "LCK", label: "LCK" },
  { id: "LPL", label: "LPL" },
  { id: "LEC", label: "LEC" },
  { id: "LCS", label: "LCS" },
];

export function TeamDnaView() {
  const [league, setLeague] = useState("WLDs");
  const [teams, setTeams] = useState<any[]>([]);
  const [role, setRole] = useState("ALL");
  const [players, setPlayers] = useState<any[]>([]);
  const [hovered, setHovered] = useState<any>(null);

  useEffect(() => {
    api.teamsDna(league, 18).then((res) => setTeams(res.teams));
  }, [league]);

  useEffect(() => {
    api.playersPoe(role, 25).then((res) => setPlayers(res.players));
  }, [role]);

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

      {/* 4-Stage Scatter Plot */}
      <div className="card">
        <div className="card-title">
          <span>Early Execution vs Mid-Game Conversion ({teams.length} Teams)</span>
          {hovered && (
            <span className="mono pos" style={{ fontSize: 12 }}>
              {hovered.name} ({hovered.league}) · WR {hovered.win_pct}% · Early {Math.round(hovered.early_exec_g)}g · Mid {Math.round(hovered.mid_conv_g)}g · Clutch {hovered.late_clutch_pp >= 0 ? "+" : ""}{hovered.late_clutch_pp}pp
            </span>
          )}
        </div>
        <div className="card-sub">
          X = Early Execution (GD15 over draft Par) · Y = Mid-Game Conversion (GD25−GD15) · Color = Late Clutch (teal positive, rose negative)
        </div>
        <svg viewBox="0 0 620 300" width="100%" height="300">
          <line x1="45" y1="150" x2="585" y2="150" stroke="var(--border-strong)" strokeDasharray="3,3" />
          <line x1="310" y1="22" x2="310" y2="278" stroke="var(--border-strong)" strokeDasharray="3,3" />
          <text x="580" y="144" fill="var(--text-dim)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="end">STRONG EARLY →</text>
          <text x="316" y="34" fill="var(--text-dim)" fontSize="10" fontFamily="var(--font-mono)">↑ ELITE MID CONVERSION</text>
          <text x="52" y="144" fill="var(--text-dim)" fontSize="10" fontFamily="var(--font-mono)">← SLOW EARLY</text>

          {teams.slice(0, 75).map((t) => {
            const cx = toX(t.early_exec_g);
            const cy = toY(t.mid_conv_g);
            const r = Math.max(4, Math.min(9.5, (t.win_pct - 28) / 5.5));
            const col = t.late_clutch_pp >= 0 ? "var(--teal)" : "var(--rose)";
            const showLabel = t.win_pct >= 62 || league !== "ALL";
            return (
              <g
                key={t.team_id}
                style={{ cursor: "pointer" }}
                onMouseEnter={() => setHovered(t)}
                onMouseLeave={() => setHovered(null)}
              >
                <circle cx={cx} cy={cy} r={r} fill={col} fillOpacity={0.78} stroke="var(--bg)" strokeWidth="1" />
                {showLabel && (
                  <text x={cx} y={cy - r - 3} fill="var(--text)" fontSize="9.5" fontFamily="var(--font-sans)" textAnchor="middle">
                    {t.name.length > 14 ? t.name.slice(0, 13) + "…" : t.name}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Team DNA Table + Player POE Leaderboard */}
      <div className="grid-2">
        <div className="card">
          <div className="card-title">Team DNA Leaderboard ({league === "WLDs" ? "Worlds" : league === "ALL" ? "All Leagues" : league})</div>
          <div className="card-sub">Sorted by overall win rate (minimum 18 effective games)</div>
          <div className="table-wrap" style={{ maxHeight: 420, overflowY: "auto" }}>
            <table>
              <thead>
                <tr>
                  <th>Team</th>
                  <th>WR</th>
                  <th>Draft</th>
                  <th>Early</th>
                  <th>Mid Conv</th>
                  <th>Clutch</th>
                </tr>
              </thead>
              <tbody>
                {teams.slice(0, 40).map((t) => (
                  <tr key={t.team_id}>
                    <td>
                      <TeamBadge name={t.name} league={t.league === "WLDs" ? "Worlds" : t.league} size={22} />
                    </td>
                    <td className="mono" style={{ fontWeight: 700 }}>{t.win_pct}%</td>
                    <td className={`mono ${t.draft_edge_g >= 0 ? "pos" : "neg"}`}>{Math.round(t.draft_edge_g)}g</td>
                    <td className={`mono ${t.early_exec_g >= 0 ? "pos" : "neg"}`}>{Math.round(t.early_exec_g)}g</td>
                    <td className={`mono ${t.mid_conv_g >= 0 ? "pos" : "neg"}`}>{Math.round(t.mid_conv_g)}g</td>
                    <td className={`mono ${t.late_clutch_pp >= 0 ? "pos" : "neg"}`}>
                      {t.late_clutch_pp >= 0 ? "+" : ""}{t.late_clutch_pp}pp
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>Player Performance Over Expected (POE)</span>
            <div className="chip-row">
              {["ALL", "top", "jng", "mid", "bot", "sup"].map((r) => (
                <button
                  key={r}
                  className={`chip ${role === r ? "active" : ""}`}
                  style={{ padding: "3px 9px", fontSize: 11 }}
                  onClick={() => setRole(r)}
                >
                  {r === "ALL" ? "All" : labelRole(r)}
                </button>
              ))}
            </div>
          </div>
          <div className="card-sub">Gold &amp; XP earned above champion-matchup expectation (n ≥ 25 effective games)</div>
          <div className="table-wrap" style={{ maxHeight: 420, overflowY: "auto" }}>
            <table>
              <thead>
                <tr>
                  <th>Player</th>
                  <th>Role</th>
                  <th>POE GD15</th>
                  <th>POE GD25</th>
                  <th>POE XP15</th>
                  <th>Games</th>
                </tr>
              </thead>
              <tbody>
                {players.slice(0, 40).map((p, i) => (
                  <tr key={`${p.name}-${p.role}-${i}`}>
                    <td style={{ fontWeight: 600 }}>{p.name}</td>
                    <td style={{ color: "var(--text-muted)", fontSize: 12 }}>{labelRole(p.role)}</td>
                    <td className={`mono ${p.poe_gd15 >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                      {p.poe_gd15 >= 0 ? "+" : ""}{Math.round(p.poe_gd15)}g
                    </td>
                    <td className={`mono ${p.poe_gd25 >= 0 ? "pos" : "neg"}`}>
                      {p.poe_gd25 >= 0 ? "+" : ""}{Math.round(p.poe_gd25)}g
                    </td>
                    <td className={`mono ${p.poe_xp15 >= 0 ? "pos" : "neg"}`}>
                      {p.poe_xp15 >= 0 ? "+" : ""}{Math.round(p.poe_xp15)}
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
