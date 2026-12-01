import { useEffect, useState } from "react";
import { api, MetaPayload } from "../api";
import { ChampChip, ChampIcon, InfoTip, labelMechanism, labelRole, labelUnit } from "../ui";

const SPOTLIGHTS = ["Ivern", "Rumble", "Smolder", "Azir", "Jinx", "Lee Sin", "Xin Zhao", "Ambessa", "K'Sante", "Lulu"];

export function ChampionView({
  meta,
  initialChampion,
  onSelectChampion,
}: {
  meta: MetaPayload;
  initialChampion: string;
  onSelectChampion: (c: string) => void;
}) {
  const [champ, setChamp] = useState(initialChampion);
  const [role, setRole] = useState<string | undefined>(undefined);
  const [query, setQuery] = useState("");
  const [dossier, setDossier] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setChamp(initialChampion);
    setRole(undefined);
  }, [initialChampion]);

  useEffect(() => {
    setBusy(true);
    api.championDossier(champ, role)
      .then((res) => {
        setDossier(res);
        onSelectChampion(champ);
      })
      .finally(() => setBusy(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [champ, role]);

  const filtered = query.trim()
    ? meta.champions.filter((c) => c.toLowerCase().includes(query.toLowerCase())).slice(0, 12)
    : [];

  const curve: Array<{ minute: number; par_gold: number; expected_gd: number | null; par_arbitrage: number | null }> =
    dossier?.scaling_curve ?? [];
  const maxG = Math.max(400, ...curve.map((c) => Math.max(Math.abs(c.par_gold), Math.abs(c.expected_gd ?? 0))));
  const yG = (g: number) => 96 - (g / maxG) * 70;
  const xM = (m: number) => 48 + ((m - 10) / 30) * 460;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Champion Atlas</h1>
          <p className="page-desc">
            Inspect any champion's standalone Gold-Par scaling curve, live abandonment/nerf health, 1v1 counter matrix &amp; pro duo synergies.
          </p>
        </div>
        <div style={{ position: "relative" }}>
          <input
            type="text"
            placeholder="Search 173 champions…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ width: 220 }}
          />
          {filtered.length > 0 && (
            <div
              style={{
                position: "absolute",
                top: 36,
                right: 0,
                width: 220,
                background: "var(--bg-card)",
                border: "1px solid var(--border-strong)",
                borderRadius: 8,
                zIndex: 15,
                overflow: "hidden",
              }}
            >
              {filtered.map((c) => (
                <div
                  key={c}
                  style={{ padding: "7px 11px", cursor: "pointer", borderBottom: "1px solid var(--border)" }}
                  onClick={() => {
                    setChamp(c);
                    setRole(undefined);
                    setQuery("");
                  }}
                >
                  <ChampChip name={c} size={20} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Spotlight Chips */}
      <div className="chip-row">
        {SPOTLIGHTS.map((c) => (
          <button
            key={c}
            className={`chip ${champ === c ? "active" : ""}`}
            style={{ display: "inline-flex", alignItems: "center", gap: 6, paddingLeft: 6 }}
            onClick={() => {
              setChamp(c);
              setRole(undefined);
            }}
          >
            <ChampIcon name={c} size={18} />
            {c}
          </button>
        ))}
      </div>

      {busy && !dossier && <div className="loading">Loading dossier…</div>}

      {dossier && (
        <>
          {/* Champion Header Card */}
          <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <ChampIcon name={dossier.champion} size={52} borderColor="rgba(45, 212, 191, 0.55)" />
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <h2 style={{ fontSize: 22, fontWeight: 700 }}>{dossier.champion}</h2>
                  <div className="chip-row">
                    {dossier.played_roles.map((r: string) => (
                      <button
                        key={r}
                        className={`chip ${dossier.role === r ? "active" : ""}`}
                        onClick={() => setRole(r)}
                        style={{ fontSize: 11.5 }}
                      >
                        {labelRole(r)}
                      </button>
                    ))}
                  </div>
                  {dossier.meta && (
                    <span
                      className={`badge ${
                        dossier.meta.status === "ACTIVE META"
                          ? "badge-teal"
                          : dossier.meta.status.includes("POCKET")
                          ? "badge-violet"
                          : "badge-rose"
                      }`}
                    >
                      {dossier.meta.status === "ACTIVE META"
                        ? "Active Meta"
                        : dossier.meta.status.includes("POCKET")
                        ? "Pocket / Fearless"
                        : "Abandoned / Nerfed"}
                    </span>
                  )}
                </div>
                {dossier.meta && (
                  <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 6 }}>
                    Pro Games: {dossier.meta.n_all} · Last 60d: {dossier.meta.n60} · Peak Presence: {dossier.meta.peak_presence_pct}% ·
                    Abandonment: <strong className={dossier.meta.abandonment_index > 1.65 ? "warn" : "pos"}>{dossier.meta.abandonment_index}</strong>
                    <InfoTip text="Abandonment > 1.65 flags picks pros stopped playing after a nerf or meta shift, even if their historical win rate still looks good." />
                  </div>
                )}
              </div>
            </div>
            {/* Instant Plain-English Champion Summary Strip */}
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              {(() => {
                const p15 = curve.find((c) => c.minute === 15)?.par_gold ?? 0;
                const p25 = curve.find((c) => c.minute === 25)?.par_gold ?? 0;
                const p35 = curve.find((c) => c.minute === 35)?.par_gold ?? p25;
                const arch =
                  p35 <= -150 ? "Late Scaler" : p25 <= -150 ? "Mid-Game Spike" : p15 >= 120 ? "Early Tempo" : "Balanced Curve";
                const bestM = dossier.best_matchups?.[0];
                const worstM = dossier.worst_matchups?.[0];
                return (
                  <>
                    <div className="mini-kpi" style={{ minWidth: 140 }}>
                      <div className="mini-kpi-lbl">Power Curve</div>
                      <div className="mini-kpi-val pos" style={{ fontSize: 14 }}>{arch}</div>
                    </div>
                    <div className="mini-kpi" style={{ minWidth: 150 }}>
                      <div className="mini-kpi-lbl">25m Gold-Par</div>
                      <div className={`mini-kpi-val ${p25 <= 0 ? "pos" : "warn"}`} style={{ fontSize: 14 }}>
                        {p25 <= 0 ? `Can trail ${Math.round(p25)}g` : `Needs +${Math.round(p25)}g`}
                      </div>
                    </div>
                    {bestM && (
                      <div className="mini-kpi" style={{ minWidth: 145, cursor: "pointer" }} onClick={() => setChamp(bestM.opponent)}>
                        <div className="mini-kpi-lbl">Best Into</div>
                        <div style={{ marginTop: 3 }}><ChampChip name={bestM.opponent} size={18} /> <span className="mono pos" style={{ fontSize: 11.5 }}>+{bestM.delta_win_pp}pp</span></div>
                      </div>
                    )}
                    {worstM && (
                      <div className="mini-kpi" style={{ minWidth: 145, cursor: "pointer" }} onClick={() => setChamp(worstM.opponent)}>
                        <div className="mini-kpi-lbl">Avoid Into</div>
                        <div style={{ marginTop: 3 }}><ChampChip name={worstM.opponent} size={18} /> <span className="mono neg" style={{ fontSize: 11.5 }}>{worstM.delta_win_pp}pp</span></div>
                      </div>
                    )}
                  </>
                );
              })()}
            </div>
          </div>

          {/* Standalone Scaling-Par Curve + Ouroboros Mechanisms */}
          <div className="grid-asymmetric">
            <div className="card">
              <div className="card-title">Standalone Gold-Par Curve (10m → 40m)</div>
              <div className="card-sub">
                Negative Par = champion scales (team can trail in gold and stay 50/50). Positive Par = early tempo (must build a gold lead).
              </div>
              <svg viewBox="0 0 540 198" width="100%" height="198">
                <line x1="44" y1="96" x2="520" y2="96" stroke="var(--text-dim)" strokeDasharray="4,3" />
                <text x="39" y="30" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">+{Math.round(maxG)}g</text>
                <text x="39" y="100" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">0g</text>
                <text x="39" y="170" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">-{Math.round(maxG)}g</text>
                <polyline
                  fill="none"
                  stroke="var(--amber)"
                  strokeWidth="2.5"
                  points={curve.map((pt) => `${xM(pt.minute)},${yG(pt.par_gold)}`).join(" ")}
                />
                {curve.map((pt) => (
                  <g key={pt.minute}>
                    <circle cx={xM(pt.minute)} cy={yG(pt.par_gold)} r="3.8" fill="var(--amber)" />
                    <text x={xM(pt.minute)} y={yG(pt.par_gold) - 9} fill="var(--amber)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                      {Math.round(pt.par_gold)}
                    </text>
                    <text x={xM(pt.minute)} y="188" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                      {pt.minute}m
                    </text>
                  </g>
                ))}
                {curve.some((pt) => pt.expected_gd !== null) && (
                  <>
                    <polyline
                      fill="none"
                      stroke="var(--teal)"
                      strokeWidth="2.4"
                      points={curve.filter((p) => p.expected_gd !== null).map((pt) => `${xM(pt.minute)},${yG(pt.expected_gd!)}`).join(" ")}
                    />
                    {curve.filter((p) => p.expected_gd !== null).map((pt) => (
                      <circle key={`e-${pt.minute}`} cx={xM(pt.minute)} cy={yG(pt.expected_gd!)} r="3.5" fill="var(--teal)" />
                    ))}
                  </>
                )}
              </svg>
            </div>

            <div className="card">
              <div className="card-title">Ouroboros Causal Mechanism Fingerprint</div>
              <div className="card-sub">How this champion generates map prio, tempo &amp; late teamfight leverage</div>
              {Object.keys(dossier.mechanisms || {}).length === 0 ? (
                <div className="loading">Low pro sample in this role — no Ouroboros mechanism vector cached.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 9 }}>
                  {Object.entries(dossier.mechanisms as Record<string, number>).map(([k, v]) => {
                    const pct = Math.min(100, Math.abs(v) * 65);
                    return (
                      <div key={k} style={{ display: "grid", gridTemplateColumns: "148px 1fr 52px", gap: 10, alignItems: "center" }}>
                        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>{labelMechanism(k)}</span>
                        <div className="bar-track">
                          <div style={{ width: `${pct}%`, background: v >= 0 ? "var(--teal)" : "var(--rose)" }} />
                        </div>
                        <span className={`mono ${v >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11.5, textAlign: "right" }}>
                          {v >= 0 ? "+" : ""}{v.toFixed(2)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* 1v1 Counters & Ally Duos */}
          <div className="grid-2">
            <div className="card">
              <div className="card-title">Best &amp; Worst 1v1 Matchups ({labelRole(dossier.role)})</div>
              <div className="card-sub">Click any opponent to jump straight to their dossier</div>
              <div className="grid-2" style={{ gap: 12 }}>
                <div>
                  <div className="mono pos" style={{ fontSize: 11, marginBottom: 6 }}>FAVORABLE COUNTERS</div>
                  <table>
                    <tbody>
                      {dossier.best_matchups.map((m: any) => (
                        <tr key={m.opponent} className="clickable" onClick={() => setChamp(m.opponent)}>
                          <td style={{ fontWeight: 600 }}><ChampChip name={m.opponent} size={20} /></td>
                          <td className="mono pos">+{m.delta_win_pp}pp</td>
                          <td className="mono" style={{ color: "var(--text-muted)", fontSize: 11 }}>{m.delta_gd15 >= 0 ? "+" : ""}{Math.round(m.delta_gd15)}g</td>
                          <td className="mono" style={{ color: "var(--text-dim)", fontSize: 11 }}>n={m.n_games}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div>
                  <div className="mono neg" style={{ fontSize: 11, marginBottom: 6 }}>HARD COUNTERS</div>
                  <table>
                    <tbody>
                      {dossier.worst_matchups.map((m: any) => (
                        <tr key={m.opponent} className="clickable" onClick={() => setChamp(m.opponent)}>
                          <td style={{ fontWeight: 600 }}><ChampChip name={m.opponent} size={20} /></td>
                          <td className="mono neg">{m.delta_win_pp}pp</td>
                          <td className="mono" style={{ color: "var(--text-muted)", fontSize: 11 }}>{Math.round(m.delta_gd15)}g</td>
                          <td className="mono" style={{ color: "var(--text-dim)", fontSize: 11 }}>n={m.n_games}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            <div className="card">
              <div className="card-title">Empirical Pro Ally Duos</div>
              <div className="card-sub">Historical synergy pairs (n ≥ 8 pro games) — click any partner to explore</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Partner</th>
                      <th>Unit</th>
                      <th>ΔWin</th>
                      <th>ΔGD15</th>
                      <th>n</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dossier.best_duos.map((d: any) => (
                      <tr key={`${d.group}-${d.partner}`} className="clickable" onClick={() => setChamp(d.partner)}>
                        <td style={{ fontWeight: 600 }}><ChampChip name={d.partner} size={20} /></td>
                        <td style={{ color: "var(--text-muted)", fontSize: 12 }}>{labelUnit(d.group)}</td>
                        <td className={`mono ${d.delta_win_pp >= 0 ? "pos" : "neg"}`}>
                          {d.delta_win_pp >= 0 ? "+" : ""}{d.delta_win_pp}pp
                        </td>
                        <td className={`mono ${d.delta_gd15 >= 0 ? "pos" : "neg"}`}>
                          {d.delta_gd15 >= 0 ? "+" : ""}{Math.round(d.delta_gd15)}g
                        </td>
                        <td className="mono" style={{ color: "var(--text-dim)" }}>{d.n_games}</td>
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
