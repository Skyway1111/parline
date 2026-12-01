import { useEffect, useState } from "react";
import { api, MetaPayload } from "../api";
import { ChampChip, ChampIcon, InfoTip, ItemIcon, labelMechanism, labelRole, labelUnit } from "../ui";

const SPOTLIGHTS = ["Ivern", "Rumble", "Smolder", "Azir", "Jinx", "Lee Sin", "Xin Zhao", "Ambessa", "K'Sante", "Lulu"];

function fmtSigned(v: number, suffix = ""): string {
  const r = Math.round(v);
  return `${r > 0 ? "+" : ""}${r.toLocaleString()}${suffix}`;
}

function fmtPP(v: number): string {
  const clean = Math.abs(v) < 0.05 ? 0 : v;
  return `${clean > 0 ? "+" : ""}${clean.toFixed(1)}pp`;
}

function fmtZ(v: number): string {
  const clean = Math.abs(v) < 0.005 ? 0 : v;
  return `${clean > 0 ? "+" : ""}${clean.toFixed(2)}`;
}

export function ChampionView({
  meta,
  initialChampion,
  initialRole,
  onSelectChampion,
}: {
  meta: MetaPayload;
  initialChampion: string;
  initialRole?: string;
  onSelectChampion: (c: string, role?: string) => void;
}) {
  const [champ, setChamp] = useState(initialChampion);
  const [role, setRole] = useState<string | undefined>(initialRole);
  const [query, setQuery] = useState("");
  const [dossier, setDossier] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setChamp(initialChampion);
    setRole(initialRole);
  }, [initialChampion, initialRole]);

  useEffect(() => {
    setBusy(true);
    api.championDossier(champ, role)
      .then((res) => {
        setDossier(res);
        onSelectChampion(champ, role);
      })
      .finally(() => setBusy(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [champ, role]);

  const filtered = query.trim()
    ? meta.champions.filter((c) => c.toLowerCase().includes(query.toLowerCase())).slice(0, 12)
    : [];

  const curve: Array<{ minute: number; par_gold: number; expected_gd: number | null; par_arbitrage: number | null }> =
    dossier?.scaling_curve ?? [];
  const rawMaxG = Math.max(350, ...curve.map((c) => Math.max(Math.abs(c.par_gold), Math.abs(c.expected_gd ?? 0))));
  const maxG = Math.ceil((rawMaxG * 1.28) / 50) * 50;
  const yG = (g: number) => 104 - (g / maxG) * 70;
  const xM = (m: number) => 52 + ((m - 10) / 30) * 452;

  const atlas = dossier?.atlas ?? null;
  const durCurve: Array<{ bucket: string; win_pct: number; n: number }> = atlas?.duration_curve ?? [];
  const mechEntries = Object.entries((dossier?.mechanisms ?? {}) as Record<string, number>);
  const maxMech = Math.max(0.25, ...mechEntries.map(([, v]) => Math.abs(v)));

  const shapeColor = (shape: string) => {
    if (shape === "U-Shaped") return "violet";
    if (shape === "Late Scaler") return "pos";
    if (shape === "Early Snowballer") return "warn";
    if (shape === "Mid-Game Peak") return "";
    return "";
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Champion Atlas</h1>
          <p className="page-desc">
            Deconstruct every champion's game-length win curve, Gold-Par scaling, item economy timing, comp-fit splits, 1v1 counters &amp; ally synergies.
          </p>
        </div>
        <div style={{ position: "relative" }}>
          <input
            type="text"
            placeholder="Search 173 champions…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && filtered.length > 0) {
                e.preventDefault();
                setChamp(filtered[0]);
                setRole(undefined);
                setQuery("");
              } else if (e.key === "Escape") {
                setQuery("");
              }
            }}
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
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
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
                  {atlas?.archetype && <span className="badge badge-blue">{atlas.archetype}</span>}
                  {dossier.meta && (
                    <span
                      className={`badge ${
                        dossier.meta.status === "ACTIVE META"
                          ? "badge-teal"
                          : dossier.meta.status.includes("POCKET")
                          ? "badge-violet"
                          : dossier.meta.status.includes("RARE")
                          ? "badge-blue"
                          : "badge-rose"
                      }`}
                    >
                      {dossier.meta.status === "ACTIVE META"
                        ? "Active Meta"
                        : dossier.meta.status.includes("POCKET")
                        ? "Pocket / Fearless"
                        : dossier.meta.status.includes("RARE")
                        ? "Rare / Untested"
                        : "Abandoned / Nerfed"}
                    </span>
                  )}
                </div>
                <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 6 }}>
                  {atlas ? (
                    <>
                      Pro WR: <strong className={atlas.pro_win_pct >= 50 ? "pos" : "neg"}>{atlas.pro_win_pct}%</strong> ({atlas.n_games.toLocaleString()} games)
                      {" · "}
                    </>
                  ) : null}
                  {dossier.meta && (
                    <>
                      Last 60d: {Math.round(dossier.meta.n60)} games · Peak Presence: {dossier.meta.peak_presence_pct}% · Abandonment:{" "}
                      <strong className={dossier.meta.abandonment_index > 1.65 ? "warn" : "pos"}>{dossier.meta.abandonment_index}</strong>
                      <InfoTip text="Abandonment > 1.65 flags picks pros stopped playing after a nerf or meta shift, even if their historical win rate still looks good." />
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Instant Plain-English Champion Summary Strip */}
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              {(() => {
                const p25 = curve.find((c) => c.minute === 25)?.par_gold ?? 0;
                const curveLabel =
                  atlas?.curve_shape && atlas.curve_shape !== "Small Sample" ? atlas.curve_shape : "Low Sample";
                const bestM = dossier.best_matchups?.[0];
                const worstM = dossier.worst_matchups?.[0];
                return (
                  <>
                    <div className="mini-kpi" style={{ minWidth: 138 }}>
                      <div className="mini-kpi-lbl">
                        Win Curve
                        <InfoTip text="Shape of this champion's real pro win rate from ≤26m to 36m+ (e.g., U-Shaped means an early spike, a mid-game dip, then a late-game surge)." />
                      </div>
                      <div className={`mini-kpi-val ${curveLabel === "Low Sample" ? "" : shapeColor(curveLabel) || "pos"}`} style={{ fontSize: 14, color: curveLabel === "Low Sample" ? "var(--text-muted)" : undefined }}>
                        {curveLabel}
                      </div>
                    </div>
                    <div className="mini-kpi" style={{ minWidth: 148 }}>
                      <div className="mini-kpi-lbl">25m Gold-Par</div>
                      <div className={`mini-kpi-val ${p25 <= 0 ? "pos" : "warn"}`} style={{ fontSize: 14 }}>
                        {p25 <= 0 ? `Can trail ${Math.round(p25)}g` : `Needs +${Math.round(p25)}g`}
                      </div>
                    </div>
                    {bestM && (
                      <div className="mini-kpi" style={{ minWidth: 142, cursor: "pointer" }} onClick={() => setChamp(bestM.opponent)}>
                        <div className="mini-kpi-lbl">Best Into</div>
                        <div style={{ marginTop: 3 }}>
                          <ChampChip name={bestM.opponent} size={18} />{" "}
                          <span className="mono pos" style={{ fontSize: 11.5 }}>{fmtPP(bestM.delta_win_pp)}</span>
                        </div>
                      </div>
                    )}
                    {worstM && (
                      <div className="mini-kpi" style={{ minWidth: 142, cursor: "pointer" }} onClick={() => setChamp(worstM.opponent)}>
                        <div className="mini-kpi-lbl">Avoid Into</div>
                        <div style={{ marginTop: 3 }}>
                          <ChampChip name={worstM.opponent} size={18} />{" "}
                          <span className="mono neg" style={{ fontSize: 11.5 }}>{fmtPP(worstM.delta_win_pp)}</span>
                        </div>
                      </div>
                    )}
                  </>
                );
              })()}
            </div>
          </div>

          {/* ROW 1: Empirical Win-Rate-by-Duration Curve + Fixed Standalone Gold-Par Curve */}
          <div className="grid-2">
            {/* Empirical Pro Win Rate by Game Length */}
            <div className="card">
              <div className="card-title">
                <span>
                  Pro Win Rate by Game Length (≤26m → 36m+)
                  <InfoTip text="Real historical pro win rate across four game-duration windows. Exposes non-linear curves like U-shaped late-game enchanter surges or mid-game objective dips." />
                </span>
                {atlas?.curve_shape && (
                  <span className={`badge ${atlas.curve_shape === "U-Shaped" ? "badge-violet" : atlas.curve_shape === "Early Snowballer" ? "badge-amber" : "badge-teal"}`}>
                    {atlas.curve_shape}
                  </span>
                )}
              </div>
              {durCurve.length > 0 ? (
                <>
                  <div className="card-sub" style={{ marginBottom: 6 }}>{atlas.curve_summary}</div>
                  <svg viewBox="0 0 540 208" width="100%" height="208">
                    {(() => {
                      const vals = durCurve.map((d) => d.win_pct);
                      const minW = Math.min(38, Math.floor((Math.min(...vals) - 4) / 5) * 5);
                      const maxW = Math.max(62, Math.ceil((Math.max(...vals) + 4) / 5) * 5);
                      const span = Math.max(20, maxW - minW);
                      const yW = (w: number) => 160 - ((w - minW) / span) * 132;
                      const xW = (i: number) => 86 + i * 136;
                      const y50 = yW(50);
                      const pts = durCurve.map((d, i) => ({ ...d, x: xW(i), y: yW(d.win_pct) }));
                      return (
                        <>
                          <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                            <line x1="48" y1="28" x2="516" y2="28" />
                            <line x1="48" y1="160" x2="516" y2="160" />
                          </g>
                          <line x1="48" y1={y50} x2="516" y2={y50} stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                          <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                            <text x="42" y="32">{maxW}%</text>
                            <text x="42" y={y50 + 3}>50%</text>
                            <text x="42" y="164">{minW}%</text>
                          </g>
                          {/* Subtle filled polygon relative to 50% baseline */}
                          <polygon
                            fill="rgba(167, 139, 250, 0.11)"
                            points={`${pts[0].x},${y50} ${pts.map((p) => `${p.x},${p.y}`).join(" ")} ${pts[pts.length - 1].x},${y50}`}
                          />
                          <polyline
                            fill="none"
                            stroke="var(--violet)"
                            strokeWidth="2.8"
                            points={pts.map((p) => `${p.x},${p.y}`).join(" ")}
                          />
                          {pts.map((p) => {
                            const above = p.win_pct >= 50;
                            const lblY = p.y < 36 ? p.y + 16 : p.y - 10;
                            return (
                              <g key={p.bucket}>
                                <circle
                                  cx={p.x}
                                  cy={p.y}
                                  r="5"
                                  fill={above ? "var(--teal)" : "var(--rose)"}
                                  stroke="var(--bg-card)"
                                  strokeWidth="1.5"
                                />
                                <text
                                  x={p.x}
                                  y={lblY}
                                  className="svg-lbl"
                                  fill={above ? "var(--teal)" : "var(--rose)"}
                                  fontSize="11"
                                  fontWeight="700"
                                  fontFamily="var(--font-mono)"
                                  textAnchor="middle"
                                >
                                  {p.win_pct.toFixed(1)}%
                                </text>
                                <text x={p.x} y="182" fill="var(--text)" fontSize="10.5" fontFamily="var(--font-mono)" textAnchor="middle">
                                  {p.bucket}
                                </text>
                                <text x={p.x} y="197" fill="var(--text-dim)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                                  n={p.n}
                                </text>
                              </g>
                            );
                          })}
                        </>
                      );
                    })()}
                  </svg>
                </>
              ) : (
                <div className="loading">Insufficient pro match volume (&lt;10 games) for duration curve in this role.</div>
              )}
            </div>

            {/* Fixed Standalone Gold-Par Curve (zero overlapping labels!) */}
            <div className="card">
              <div className="card-title">
                <span>
                  Standalone Gold-Par Curve (10m → {curve[curve.length - 1]?.minute ?? 35}m)
                  <InfoTip text="Amber = gold lead needed to stay 50/50 (negative means this champion can trail in gold and still win half of games). Teal = expected gold diff through 25m vs an average opponent." />
                </span>
              </div>
              <div className="card-sub" style={{ marginBottom: 6 }}>
                Negative Par = scales without needing gold leads. Positive Par = on the clock to snowball early.
              </div>
              <svg viewBox="0 0 540 198" width="100%" height="198">
                <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                  <line x1="48" y1="34" x2="516" y2="34" />
                  <line x1="48" y1="174" x2="516" y2="174" />
                </g>
                <line x1="48" y1="104" x2="516" y2="104" stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                  <text x="43" y="38">+{Math.round(maxG)}g</text>
                  <text x="43" y="108">0g</text>
                  <text x="43" y="178">-{Math.round(maxG)}g</text>
                </g>
                {/* Gap ribbon between Expected GD and Gold-Par for 10m..25m */}
                {(() => {
                  const expPts = curve.filter((pt) => pt.expected_gd !== null);
                  if (expPts.length < 2) return null;
                  const last = expPts[expPts.length - 1];
                  const ahead = (last.expected_gd ?? 0) >= last.par_gold;
                  return (
                    <polygon
                      fill={ahead ? "rgba(45, 212, 191, 0.09)" : "rgba(251, 113, 133, 0.09)"}
                      points={[
                        ...expPts.map((pt) => `${xM(pt.minute)},${yG(pt.expected_gd!)}`),
                        ...[...expPts].reverse().map((pt) => `${xM(pt.minute)},${yG(pt.par_gold)}`),
                      ].join(" ")}
                    />
                  );
                })()}
                <polyline
                  fill="none"
                  stroke="var(--amber)"
                  strokeWidth="2.5"
                  points={curve.map((pt) => `${xM(pt.minute)},${yG(pt.par_gold)}`).join(" ")}
                />
                {curve.some((pt) => pt.expected_gd !== null) && (
                  <polyline
                    fill="none"
                    stroke="var(--teal)"
                    strokeWidth="2.4"
                    points={curve.filter((p) => p.expected_gd !== null).map((pt) => `${xM(pt.minute)},${yG(pt.expected_gd!)}`).join(" ")}
                  />
                )}
                {/* Zero-overlap dynamic label placement for EVERY minute */}
                {curve.map((pt) => {
                  const x = xM(pt.minute);
                  const yPar = yG(pt.par_gold);
                  const hasExp = pt.expected_gd !== null;
                  if (!hasExp) {
                    const lblY = yPar < 32 ? yPar + 15 : yPar - 10;
                    return (
                      <g key={pt.minute}>
                        <circle cx={x} cy={yPar} r="3.8" fill="var(--amber)" />
                        <text x={x} y={lblY} className="svg-lbl" fill="var(--amber)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                          {fmtSigned(pt.par_gold)}
                        </text>
                        <text x={x} y="191" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                          {pt.minute}m
                        </text>
                      </g>
                    );
                  }
                  const yExp = yG(pt.expected_gd!);
                  const expIsHigher = yExp <= yPar;
                  const topY = Math.min(yExp, yPar);
                  const botY = Math.max(yExp, yPar);
                  const expLblY = expIsHigher ? topY - 10 : botY + 15;
                  const parLblY = expIsHigher ? botY + 15 : topY - 10;
                  return (
                    <g key={pt.minute}>
                      <circle cx={x} cy={yPar} r="3.8" fill="var(--amber)" />
                      <circle cx={x} cy={yExp} r="3.6" fill="var(--teal)" />
                      <text x={x} y={expLblY} className="svg-lbl" fill="var(--teal)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                        {fmtSigned(pt.expected_gd!)}
                      </text>
                      <text x={x} y={parLblY} className="svg-lbl" fill="var(--amber)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                        {fmtSigned(pt.par_gold)}
                      </text>
                      <text x={x} y="191" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                        {pt.minute}m
                      </text>
                    </g>
                  );
                })}
              </svg>
              <div style={{ display: "flex", gap: 14, fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                <span><span className="pos">●</span> Expected Gold Diff</span>
                <span><span className="warn">●</span> Gold-Par Needed for 50/50</span>
              </div>
            </div>
          </div>

          {/* ROW 2: Economy, Item Timing & Comp Fit + Map & Objective Leverage */}
          <div className="grid-asymmetric">
            {/* Economy, Core Build Speed & Comp Fit Splits */}
            <div className="card">
              <div className="card-title">
                <span>
                  Item Economy &amp; Team-Comp Fit
                  <InfoTip text="Compares this champion's 3-item core cost and 15m income against the role average, plus empirical pro win-rate splits across team compositions." />
                </span>
                {atlas?.econ && (
                  <span className={`badge ${atlas.econ.item_cost_delta_gold <= -600 ? "badge-teal" : atlas.econ.item_cost_delta_gold >= 400 ? "badge-amber" : "badge-blue"}`}>
                    3-Item Core {atlas.econ.core_3item_gold.toLocaleString()}g ({fmtSigned(atlas.econ.item_cost_delta_gold, "g")} vs {labelRole(dossier.role)})
                  </span>
                )}
              </div>

              {atlas?.econ ? (
                <>
                  {/* Core items row + plain-English economy insight */}
                  <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", marginTop: 8 }}>
                    <div className="pair-inline" style={{ background: "var(--bg-elev)", padding: "6px 10px", borderRadius: 8, border: "1px solid var(--border)" }}>
                      {atlas.econ.core_items.map((it: string, idx: number) => (
                        <span key={it} className="pair-inline">
                          {idx > 0 && <span className="pair-plus">+</span>}
                          <ItemIcon name={it} size={22} />
                          <span style={{ fontSize: 11.5 }}>{it}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 8, lineHeight: 1.45 }}>
                    {atlas.econ.econ_note}
                  </div>

                  {/* 4 compact Pro DNA stat tiles vs role baseline */}
                  <div className="grid-4" style={{ gap: 8, marginTop: 10 }}>
                    <div className="mini-kpi">
                      <div className="mini-kpi-lbl">Gold @ 15m</div>
                      <div className="mini-kpi-val" style={{ fontSize: 14 }}>
                        {atlas.econ.gold_at_15.toLocaleString()}g
                      </div>
                      <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                        Role avg {atlas.econ.role_avg_gold_at_15.toLocaleString()}g
                      </div>
                    </div>
                    <div className="mini-kpi">
                      <div className="mini-kpi-lbl">Kill Part.</div>
                      <div className={`mini-kpi-val ${atlas.econ.kp_pct >= atlas.econ.role_avg_kp_pct ? "pos" : ""}`} style={{ fontSize: 14 }}>
                        {atlas.econ.kp_pct}%
                      </div>
                      <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                        Avg {atlas.econ.role_avg_kp_pct}%
                      </div>
                    </div>
                    <div className="mini-kpi">
                      <div className="mini-kpi-lbl">Dmg Share</div>
                      <div className="mini-kpi-val" style={{ fontSize: 14 }}>
                        {atlas.econ.dmg_share_pct}%
                      </div>
                      <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                        Avg {atlas.econ.role_avg_dmg_share_pct}%
                      </div>
                    </div>
                    <div className="mini-kpi">
                      <div className="mini-kpi-lbl">Gold Share</div>
                      <div className="mini-kpi-val" style={{ fontSize: 14 }}>
                        {atlas.econ.gold_share_pct}%
                      </div>
                      <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                        Avg {atlas.econ.role_avg_gold_share_pct}%
                      </div>
                    </div>
                  </div>

                  {/* Empirical Comp-Fit Splits */}
                  {atlas.comp_fits?.length > 0 && (
                    <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--border)" }}>
                      <div className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)", letterSpacing: "0.05em", marginBottom: 7 }}>
                        PRO TEAM-COMP FIT SPLITS (EMPIRICAL WIN RATE)
                      </div>
                      <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
                        {atlas.comp_fits.map((cf: any) => (
                          <div
                            key={cf.axis}
                            style={{
                              display: "grid",
                              gridTemplateColumns: "130px 1fr auto",
                              gap: 10,
                              alignItems: "center",
                              background: "var(--bg-elev)",
                              border: "1px solid var(--border)",
                              borderRadius: 7,
                              padding: "6px 10px",
                              fontSize: 12,
                            }}
                          >
                            <span style={{ color: "var(--text-muted)", fontWeight: 600, fontSize: 11.5 }}>{cf.axis}</span>
                            <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center" }}>
                              <span>
                                <strong className="pos">{cf.good_label}:</strong>{" "}
                                <span className="mono pos">{cf.good_wr.toFixed(1)}%</span>{" "}
                                <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>(n={cf.good_n})</span>
                              </span>
                              <span style={{ color: "var(--text-dim)" }}>vs</span>
                              <span>
                                <strong className="neg">{cf.bad_label}:</strong>{" "}
                                <span className="mono neg">{cf.bad_wr.toFixed(1)}%</span>{" "}
                                <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>(n={cf.bad_n})</span>
                              </span>
                            </div>
                            <span className={`badge ${cf.delta_pp >= 6 ? "badge-teal" : "badge-blue"}`}>
                              +{cf.delta_pp.toFixed(1)}pp
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              ) : (
                <div className="loading">Low pro sample in this role — no economy &amp; comp-fit breakdown available.</div>
              )}
            </div>

            {/* Fixed Map & Objective Leverage Card */}
            <div className="card">
              <div className="card-title">
                <span>
                  Map &amp; Objective Leverage
                  <InfoTip text="Standardized z-score impact on lane priority, jungle tempo, early objectives (Drakes/Grubs), and late-game scaling from our causal draft model." />
                </span>
              </div>
              <div className="card-sub">How this pick shifts map priority, neutral objectives &amp; scaling (z-score vs role avg)</div>
              {mechEntries.length === 0 ? (
                <div className="loading">Low pro sample in this role — no map leverage profile cached.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 11, marginTop: 10 }}>
                  {mechEntries.map(([k, v]) => {
                    const halfPct = Math.min(50, (Math.abs(v) / maxMech) * 48);
                    return (
                      <div key={k} style={{ display: "grid", gridTemplateColumns: "132px 1fr 52px", gap: 10, alignItems: "center" }}>
                        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>{labelMechanism(k)}</span>
                        <div style={{ position: "relative", height: 8, background: "var(--bg-elev)", borderRadius: 4, overflow: "hidden" }}>
                          <div style={{ position: "absolute", left: "50%", top: 0, bottom: 0, width: 1, background: "var(--border-strong)" }} />
                          <div
                            style={{
                              position: "absolute",
                              top: 0,
                              bottom: 0,
                              left: v >= 0 ? "50%" : `${50 - halfPct}%`,
                              width: `${halfPct}%`,
                              background: v >= 0 ? "var(--teal)" : "var(--rose)",
                              borderRadius: 2,
                            }}
                          />
                        </div>
                        <span className={`mono ${Math.abs(v) < 0.005 ? "" : v > 0 ? "pos" : "neg"}`} style={{ fontSize: 11.5, textAlign: "right", color: Math.abs(v) < 0.005 ? "var(--text-muted)" : undefined }}>
                          {fmtZ(v)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* ROW 3: Best & Worst 1v1 Counters + Best & Worst Pro Ally Synergies */}
          <div className="grid-2">
            <div className="card">
              <div className="card-title">Best &amp; Worst 1v1 Matchups ({labelRole(dossier.role)})</div>
              <div className="card-sub">Click any opponent to jump straight to their dossier</div>
              <div className="grid-2" style={{ gap: 12 }}>
                <div>
                  <div className="mono pos" style={{ fontSize: 11, marginBottom: 6 }}>FAVORABLE COUNTERS</div>
                  {dossier.best_matchups?.length > 0 ? (
                    <table className="compact-table">
                      <tbody>
                        {dossier.best_matchups.map((m: any) => (
                          <tr key={m.opponent} className="clickable" onClick={() => setChamp(m.opponent)} style={{ opacity: m.model_only ? 0.72 : 1 }}>
                            <td style={{ fontWeight: 600 }}><ChampChip name={m.opponent} size={19} /></td>
                            <td className="mono pos">{fmtPP(m.delta_win_pp)}</td>
                            <td className="mono" style={{ color: "var(--text-muted)", fontSize: 11 }}>{fmtSigned(m.delta_gd15, "g")}</td>
                            <td className="mono" style={{ color: m.n_games > 0 && m.n_games < 30 ? "var(--amber)" : "var(--text-dim)", fontSize: 10.5 }}>
                              {m.model_only ? <span className="model-tag" title="Model physics prior (<5 pro games)">Model</span> : `n=${m.n_games}`}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <div className="loading" style={{ padding: "8px 0" }}>No favorable matchups cached.</div>
                  )}
                </div>
                <div>
                  <div className="mono neg" style={{ fontSize: 11, marginBottom: 6 }}>HARD COUNTERS</div>
                  {dossier.worst_matchups?.length > 0 ? (
                    <table className="compact-table">
                      <tbody>
                        {dossier.worst_matchups.map((m: any) => (
                          <tr key={m.opponent} className="clickable" onClick={() => setChamp(m.opponent)} style={{ opacity: m.model_only ? 0.72 : 1 }}>
                            <td style={{ fontWeight: 600 }}><ChampChip name={m.opponent} size={19} /></td>
                            <td className="mono neg">{fmtPP(m.delta_win_pp)}</td>
                            <td className="mono" style={{ color: "var(--text-muted)", fontSize: 11 }}>{fmtSigned(m.delta_gd15, "g")}</td>
                            <td className="mono" style={{ color: m.n_games > 0 && m.n_games < 30 ? "var(--amber)" : "var(--text-dim)", fontSize: 10.5 }}>
                              {m.model_only ? <span className="model-tag" title="Model physics prior (<5 pro games)">Model</span> : `n=${m.n_games}`}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <div className="loading" style={{ padding: "8px 0" }}>No hard counters cached.</div>
                  )}
                </div>
              </div>
            </div>

            <div className="card">
              <div className="card-title">Best &amp; Worst Pro Ally Synergies</div>
              <div className="card-sub">Historical pro duo win-rate lift &amp; anti-synergies (n ≥ 8) — click any partner to explore</div>
              <div className="grid-2" style={{ gap: 12 }}>
                <div>
                  <div className="mono pos" style={{ fontSize: 11, marginBottom: 6 }}>BEST ALLY SYNERGIES</div>
                  {dossier.best_duos?.length > 0 ? (
                    <table className="compact-table">
                      <tbody>
                        {dossier.best_duos.map((d: any) => (
                          <tr key={`b-${d.group}-${d.partner}`} className="clickable" onClick={() => setChamp(d.partner)}>
                            <td style={{ fontWeight: 600 }}>
                              <ChampChip name={d.partner} size={19} />
                              <span className="unit-sub">{labelUnit(d.group)}</span>
                            </td>
                            <td className="mono pos">{fmtPP(d.delta_win_pp)}</td>
                            <td className="mono" style={{ color: "var(--text-dim)", fontSize: 10.5 }}>n={d.n_games}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <div className="loading" style={{ padding: "8px 0" }}>No positive pro duo outliers (n ≥ 8).</div>
                  )}
                </div>
                <div>
                  <div className="mono neg" style={{ fontSize: 11, marginBottom: 6 }}>AVOID PAIRING WITH</div>
                  {dossier.worst_duos?.length > 0 ? (
                    <table className="compact-table">
                      <tbody>
                        {dossier.worst_duos.map((d: any) => (
                          <tr key={`w-${d.group}-${d.partner}`} className="clickable" onClick={() => setChamp(d.partner)}>
                            <td style={{ fontWeight: 600 }}>
                              <ChampChip name={d.partner} size={19} />
                              <span className="unit-sub">{labelUnit(d.group)}</span>
                            </td>
                            <td className="mono neg">{fmtPP(d.delta_win_pp)}</td>
                            <td className="mono" style={{ color: "var(--text-dim)", fontSize: 10.5 }}>n={d.n_games}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <div className="loading" style={{ padding: "8px 0" }}>No negative pro duo outliers (n ≥ 8).</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
