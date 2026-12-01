import { useEffect, useRef, useState } from "react";
import { api, DraftAnalysis, MetaPayload, PickGrade } from "../api";
import type { DraftOracleHandoff } from "../App";
import {
  ChampChip,
  ChampIcon,
  ChampPair,
  ChampionPicker,
  GradePill,
  InfoTip,
  formatDamageTag,
  labelRole,
  labelUnit,
} from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;

function fmtGold(v: number): string {
  const r = Math.round(v);
  return `${r >= 0 ? "+" : ""}${r.toLocaleString()}g`;
}

function fmtGoldCompact(v: number): string {
  const r = Math.round(v);
  return `${r > 0 ? "+" : ""}${r.toLocaleString()}`;
}

function fmtPP(v: number, digits = 1): string {
  const clean = Math.abs(v) < 0.05 && digits === 1 ? 0 : v;
  return `${clean >= 0 ? "+" : ""}${clean.toFixed(digits)}pp`;
}

function readDraftFromHash(validChamps: Set<string>): { blue: string[]; red: string[] } | null {
  try {
    const raw = window.location.hash.replace(/^#/, "");
    if (!raw) return null;
    const params = new URLSearchParams(raw);
    const b = (params.get("blue") || "").split(",").filter(Boolean);
    const r = (params.get("red") || "").split(",").filter(Boolean);
    if (b.length === 5 && r.length === 5 && new Set([...b, ...r]).size === 10 && [...b, ...r].every((c) => validChamps.has(c))) {
      return { blue: b, red: r };
    }
    // Invalid hash (e.g. duplicate or unknown champ): clear it cleanly
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  } catch {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  return null;
}

export function DraftLabView({
  meta,
  onInspectChampion,
  onOpenItemOracle,
}: {
  meta: MetaPayload;
  onInspectChampion: (champ: string, role?: string) => void;
  onOpenItemOracle: (loadouts: DraftOracleHandoff) => void;
}) {
  const [initState] = useState(() => {
    const validSet = new Set(meta.champions);
    const h = readDraftFromHash(validSet);
    return {
      blue: h ? h.blue : meta.presets[0].blue,
      red: h ? h.red : meta.presets[0].red,
      blueTeam: h ? "" : (meta.presets[0].blue_team ?? ""),
      redTeam: h ? "" : (meta.presets[0].red_team ?? ""),
      activePreset: h ? "" : meta.presets[0].id,
    };
  });
  const [blue, setBlue] = useState<string[]>(initState.blue);
  const [red, setRed] = useState<string[]>(initState.red);
  const [blueTeam, setBlueTeam] = useState<string>(initState.blueTeam);
  const [redTeam, setRedTeam] = useState<string>(initState.redTeam);
  const [activePreset, setActivePreset] = useState<string>(initState.activePreset);
  const [data, setData] = useState<DraftAnalysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const reqSeqRef = useRef(0);

  const syncHash = (b: string[], r: string[]) => {
    const params = new URLSearchParams({ blue: b.join(","), red: r.join(",") });
    window.history.replaceState(null, "", `#${params.toString()}`);
  };

  const runAnalysis = async (b: string[], r: string[]) => {
    const seq = ++reqSeqRef.current;
    setBusy(true);
    setErr(null);
    try {
      const res = await api.analyzeDraft(b, r);
      if (seq !== reqSeqRef.current) return;
      setData(res);
    } catch (e) {
      if (seq !== reqSeqRef.current) return;
      setErr(String(e));
    } finally {
      if (seq === reqSeqRef.current) setBusy(false);
    }
  };

  useEffect(() => {
    runAnalysis(blue, red);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyPreset = (id: string) => {
    const p = meta.presets.find((x) => x.id === id);
    if (!p) return;
    setActivePreset(id);
    setBlue([...p.blue]);
    setRed([...p.red]);
    setBlueTeam(p.blue_team ?? "");
    setRedTeam(p.red_team ?? "");
    syncHash(p.blue, p.red);
    runAnalysis(p.blue, p.red);
  };

  const swapSides = () => {
    const nb = [...red];
    const nr = [...blue];
    const nbt = redTeam;
    const nrt = blueTeam;
    setActivePreset("");
    setBlue(nb);
    setRed(nr);
    setBlueTeam(nbt);
    setRedTeam(nrt);
    syncHash(nb, nr);
    runAnalysis(nb, nr);
  };

  const updateSlot = (side: "blue" | "red", idx: number, val: string, autoRun = false) => {
    setActivePreset("");
    setBlueTeam("");
    setRedTeam("");
    const nb = side === "blue" ? blue.map((c, i) => (i === idx ? val : c)) : blue;
    const nr = side === "red" ? red.map((c, i) => (i === idx ? val : c)) : red;
    setBlue(nb);
    setRed(nr);
    syncHash(nb, nr);
    if (autoRun) runAnalysis(nb, nr);
  };

  const disabledForSlot = (side: "blue" | "red", idx: number): Record<string, string> => {
    const out: Record<string, string> = {};
    blue.forEach((c, i) => {
      if (!(side === "blue" && i === idx)) out[c] = "Blue";
    });
    red.forEach((c, i) => {
      if (!(side === "red" && i === idx)) out[c] = "Red";
    });
    return out;
  };

  const gradeFor = (side: "blue" | "red", role: string): PickGrade | undefined =>
    data?.pick_grades?.find((g) => g.side === side && g.role === role);

  const minutes = [10, 15, 20, 25, 30, 35, 40];
  const parVals = data ? minutes.map((m) => Number(data.scaling_curve.gold_par[String(m)] ?? 0)) : [];
  const expMinutes = [10, 15, 20, 25];
  const expVals = data ? expMinutes.map((m) => Number(data.scaling_curve.expected_gold[String(m)] ?? 0)) : [];
  const rawMaxGold = Math.max(1000, ...parVals.map(Math.abs), ...expVals.map(Math.abs));
  const maxAbsGold = Math.ceil((rawMaxGold * 1.24) / 100) * 100;
  const yForGold = (g: number) => 108 - (g / maxAbsGold) * 76;
  const xForMin = (m: number) => 52 + ((m - 10) / 30) * 486;

  return (
    <>
      {/* Compact Header + Presets */}
      <div className="page-header">
        <div>
          <h1 className="page-title">Draft &amp; Gold-Par Lab</h1>
          <p className="page-desc">
            See every pick graded live against meta alternatives, how the game curve shifts from 10m to 40m, and which lanes &amp; items decide the match.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn-ghost" onClick={swapSides}>Swap Sides</button>
          <button className="btn" onClick={() => runAnalysis(blue, red)} disabled={busy}>
            {busy ? "Computing…" : "Re-Analyze"}
          </button>
        </div>
      </div>

      <div className="chip-row">
        {meta.presets.map((p) => (
          <button
            key={p.id}
            className={`chip ${activePreset === p.id ? "active" : ""}`}
            onClick={() => applyPreset(p.id)}
            title={p.subtitle}
          >
            {p.label}
          </button>
        ))}
      </div>

      {err && <div className="card neg">{err}</div>}

      {/* ABOVE THE FOLD: Graded 5v5 Board (Left) + Verdict & Visual Gold-Par Curve (Right) */}
      <div className="hero-split">
        {/* LEFT: Graded 5v5 Board */}
        <div className="card">
          <div className="card-title">
            <span>
              5v5 Draft &amp; Per-Pick Grades
              <InfoTip text="Each pick is graded (S to D) by how much win probability it adds or loses compared to an average meta champion in that exact 9-champion draft. Hover a grade to see the strongest alternative." />
            </span>
            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
              Pick any champ to auto-update
            </span>
          </div>

          <div className="grid-2" style={{ gap: 12, marginTop: 10 }}>
            {/* Blue column */}
            <div className="side-col">
              <div className="side-head" style={{ color: "var(--blue)" }}>
                Blue Side{blueTeam ? ` · ${blueTeam}` : ""}
              </div>
              {ROLES.map((r, i) => {
                const pg = gradeFor("blue", r);
                const tip = pg
                  ? `${pg.verdict} (${fmtPP(pg.delta_vs_avg_pp)} vs avg ${labelRole(r)})${
                      pg.best_alt ? ` · Best swap: ${pg.best_alt} (+${pg.best_alt_gain_pp.toFixed(1)}pp)` : " · Optimal slot"
                    }`
                  : undefined;
                return (
                  <div className="slot-row-graded" key={`b-${r}`}>
                    <span className="role-label-pill">{labelRole(r)}</span>
                    <ChampIcon name={blue[i]} size={24} borderColor="rgba(56, 189, 248, 0.55)" />
                    <ChampionPicker
                      value={blue[i]}
                      champions={meta.champions}
                      rolePool={meta.deep_role_pools?.[r] ?? meta.role_pools?.[r]}
                      disabledMap={disabledForSlot("blue", i)}
                      onChange={(val) => updateSlot("blue", i, val, true)}
                    />
                    {pg ? <GradePill grade={pg.grade} delta={pg.delta_vs_avg_pp} title={tip} /> : <span />}
                    <button
                      className="btn-ghost"
                      style={{ padding: "3px 5px", fontSize: 11 }}
                      title={`Open ${blue[i]} (${labelRole(r)}) dossier`}
                      onClick={() => onInspectChampion(blue[i], r)}
                    >
                      ↗
                    </button>
                  </div>
                );
              })}
            </div>

            {/* Red column */}
            <div className="side-col">
              <div className="side-head" style={{ color: "var(--rose)" }}>
                Red Side{redTeam ? ` · ${redTeam}` : ""}
              </div>
              {ROLES.map((r, i) => {
                const pg = gradeFor("red", r);
                const tip = pg
                  ? `${pg.verdict} (${fmtPP(pg.delta_vs_avg_pp)} vs avg ${labelRole(r)})${
                      pg.best_alt ? ` · Best swap: ${pg.best_alt} (+${pg.best_alt_gain_pp.toFixed(1)}pp)` : " · Optimal slot"
                    }`
                  : undefined;
                return (
                  <div className="slot-row-graded" key={`r-${r}`}>
                    <span className="role-label-pill">{labelRole(r)}</span>
                    <ChampIcon name={red[i]} size={24} borderColor="rgba(251, 113, 133, 0.55)" />
                    <ChampionPicker
                      value={red[i]}
                      champions={meta.champions}
                      rolePool={meta.deep_role_pools?.[r] ?? meta.role_pools?.[r]}
                      disabledMap={disabledForSlot("red", i)}
                      onChange={(val) => updateSlot("red", i, val, true)}
                    />
                    {pg ? <GradePill grade={pg.grade} delta={pg.delta_vs_avg_pp} title={tip} /> : <span />}
                    <button
                      className="btn-ghost"
                      style={{ padding: "3px 5px", fontSize: 11 }}
                      title={`Open ${red[i]} (${labelRole(r)}) dossier`}
                      onClick={() => onInspectChampion(red[i], r)}
                    >
                      ↗
                    </button>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Best Pick & Biggest Draft Leak Strip with 1-Click Swap! */}
          {data?.story && (
            <div className="callout-strip">
              <div className="callout-box">
                <div className="mono pos" style={{ fontSize: 10, letterSpacing: "0.05em" }}>BEST PICK IN DRAFT</div>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                  <ChampChip
                    name={data.story.best_pick.champion}
                    size={22}
                    side={data.story.best_pick.side}
                    onClick={() => onInspectChampion(data.story.best_pick.champion, data.story.best_pick.role)}
                  />
                  <GradePill grade={data.story.best_pick.grade} delta={data.story.best_pick.delta_vs_avg_pp} />
                </div>
                <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  {data.story.best_pick.side === "blue" ? "Blue" : "Red"} {labelRole(data.story.best_pick.role)} · {fmtPP(data.story.best_pick.delta_vs_avg_pp)} over avg pick
                </div>
              </div>

              <div className="callout-box">
                <div className="mono neg" style={{ fontSize: 10, letterSpacing: "0.05em" }}>BIGGEST DRAFT LEAK</div>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                  <ChampChip
                    name={data.story.worst_pick.champion}
                    size={22}
                    side={data.story.worst_pick.side}
                    onClick={() => onInspectChampion(data.story.worst_pick.champion, data.story.worst_pick.role)}
                  />
                  <GradePill grade={data.story.worst_pick.grade} delta={data.story.worst_pick.delta_vs_avg_pp} />
                </div>
                {data.story.worst_pick.best_alt ? (
                  <button
                    className="swap-btn"
                    onClick={() => {
                      const ri = ROLES.indexOf(data.story.worst_pick.role as (typeof ROLES)[number]);
                      if (ri >= 0 && data.story.worst_pick.best_alt) {
                        updateSlot(data.story.worst_pick.side, ri, data.story.worst_pick.best_alt, true);
                      }
                    }}
                  >
                    Try {data.story.worst_pick.best_alt} (+{data.story.worst_pick.best_alt_gain_pp.toFixed(1)}pp) →
                  </button>
                ) : (
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    {data.story.worst_pick.verdict} ({fmtPP(data.story.worst_pick.delta_vs_avg_pp)} vs avg)
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* RIGHT (ABOVE THE FOLD!): Plain-English Verdict + Visual Gold-Par Curve */}
        <div className="card hero-verdict">
          {!data && busy ? (
            <div className="loading">Computing scaling curve, pick grades &amp; item physics…</div>
          ) : data ? (
            <>
              <div className="verdict-banner" style={{ flexDirection: "column", alignItems: "stretch", gap: 0 }}>
                <div>
                  <div style={{ fontSize: 14.5, fontWeight: 700, color: data.story.favored_side === "Blue" ? "var(--teal)" : "var(--rose)" }}>
                    {data.story.favored_side} Favored · {data.story.favored_win_pct.toFixed(1)}%
                    <InfoTip text="Equal-skill win odds combining 25m Gold vs Break-Even Par, 1v1 lane matchups, duo/trio synergies, and optimal 10-champion item builds. 'pp' = percentage points of win probability." />
                  </div>
                  {data.story.plain_summary && (
                    <div style={{ fontSize: 12, color: "var(--text)", marginTop: 3, lineHeight: 1.4 }}>
                      {data.story.plain_summary}
                    </div>
                  )}
                  <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 3, lineHeight: 1.45 }}>
                    {data.story.headline}
                  </div>
                </div>
                {data.story.odds_drivers && (
                  <div className="driver-row">
                    <span style={{ fontSize: 10.5, fontWeight: 600, color: "var(--text-dim)", textTransform: "uppercase", letterSpacing: "0.04em" }}>
                      Blue Odds Bridge
                    </span>
                    <span className="driver-chip">
                      <span style={{ color: "var(--text-muted)" }}>Gold vs Par</span>
                      <strong className={data.story.odds_drivers.gold_vs_par_pp >= 0 ? "pos" : "neg"}>
                        {fmtPP(data.story.odds_drivers.gold_vs_par_pp, 1)}
                      </strong>
                    </span>
                    <span className="driver-chip">
                      <span style={{ color: "var(--text-muted)" }}>1v1</span>
                      <strong className={data.story.odds_drivers.lane_matchups_pp >= 0 ? "pos" : "neg"}>
                        {fmtPP(data.story.odds_drivers.lane_matchups_pp, 1)}
                      </strong>
                    </span>
                    <span className="driver-chip">
                      <span style={{ color: "var(--text-muted)" }}>Synergy</span>
                      <strong className={data.story.odds_drivers.synergy_pp >= 0 ? "pos" : "neg"}>
                        {fmtPP(data.story.odds_drivers.synergy_pp, 1)}
                      </strong>
                    </span>
                    <span className="driver-chip">
                      <span style={{ color: "var(--text-muted)" }}>Items</span>
                      {data.item_synergy?.error ? (
                        <strong className="warn" title={data.item_synergy.error}>N/A</strong>
                      ) : (
                        <strong className={data.story.odds_drivers.items_pp >= 0 ? "pos" : "neg"}>
                          {fmtPP(data.story.odds_drivers.items_pp, 1)}
                        </strong>
                      )}
                    </span>
                  </div>
                )}
              </div>

              <div className="mini-kpi-row">
                <div className="mini-kpi">
                  <div className="mini-kpi-lbl">
                    Projected @ 25m
                    <InfoTip text="Expected gold lead for equal-skill pro teams at 25 minutes including 1v1 lane counters, duo/trio tempo, and skirmish physics." />
                  </div>
                  <div className={`mini-kpi-val ${data.summary.expected_gd_25m >= 0 ? "pos" : "neg"}`}>
                    {data.summary.expected_gd_25m >= 0 ? "Blue " : "Red "}
                    +{Math.abs(Math.round(data.summary.expected_gd_25m)).toLocaleString()}g
                  </div>
                </div>

                <div className="mini-kpi">
                  <div className="mini-kpi-lbl">
                    25m Break-Even
                    <InfoTip text="The Gold-Par line at 25 min: how much gold Blue needs to be 50/50 on the scaling curve alone. Negative means Blue can trail in gold and still break even." />
                  </div>
                  <div className="mini-kpi-val warn">{data.story.par_short}</div>
                </div>

                <div className="mini-kpi">
                  <div className="mini-kpi-lbl">
                    40m Even Gold
                    <InfoTip text="Pure late-game scaling: if both teams have identical gold at 40 minutes, which 5v5 composition wins more often?" />
                  </div>
                  <div className={`mini-kpi-val ${data.summary.even_gold_win_40m >= 50 ? "pos" : "neg"}`}>
                    {data.story.scaler_label}
                  </div>
                </div>
              </div>

              {/* THE VISUAL HOOK: Gold-Par Curve RIGHT ABOVE THE FOLD */}
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
                <span style={{ fontSize: 12, fontWeight: 600 }}>
                  Projected Gold (10m→25m) vs 50/50 Par Line (10m→40m)
                  <InfoTip text="When the Teal line (projected gold through 25m) stays ABOVE the Amber line (gold needed to break even), Blue wins the gold-vs-par race. Non-gold 1v1 & synergy edges shown above also shift final win odds." />
                </span>
              </div>
              <svg viewBox="0 0 564 222" width="100%" height="222">
                <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                  <line x1="48" y1="32" x2="546" y2="32" />
                  <line x1="48" y1="70" x2="546" y2="70" />
                  <line x1="48" y1="146" x2="546" y2="146" />
                  <line x1="48" y1="184" x2="546" y2="184" />
                </g>
                <line x1="48" y1="108" x2="546" y2="108" stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                  <text x="43" y="36">+{Math.round(maxAbsGold).toLocaleString()}</text>
                  <text x="43" y="112">0g</text>
                  <text x="43" y="188">-{Math.round(maxAbsGold).toLocaleString()}</text>
                </g>
                {minutes.map((m) => (
                  <text key={m} x={xForMin(m)} y="211" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                    {m}m
                  </text>
                ))}
                {/* Subtle shaded gap ribbon between Projected Gold & Par (10m..25m) */}
                {expVals.length === 4 && (
                  <polygon
                    fill={data.summary.par_arbitrage_25m >= 0 ? "rgba(45, 212, 191, 0.09)" : "rgba(251, 113, 133, 0.09)"}
                    points={[
                      ...expMinutes.map((m, i) => `${xForMin(m)},${yForGold(expVals[i])}`),
                      ...[...expMinutes].reverse().map((m) => {
                        const pi = minutes.indexOf(m);
                        return `${xForMin(m)},${yForGold(parVals[pi])}`;
                      }),
                    ].join(" ")}
                  />
                )}
                {/* Gold-Par curve */}
                <polyline
                  fill="none"
                  stroke="var(--amber)"
                  strokeWidth="2.5"
                  points={minutes.map((m, i) => `${xForMin(m)},${yForGold(parVals[i])}`).join(" ")}
                />
                {/* Expected gold curve 10-25m */}
                <polyline
                  fill="none"
                  stroke="var(--teal)"
                  strokeWidth="2.5"
                  points={expMinutes.map((m, i) => `${xForMin(m)},${yForGold(expVals[i])}`).join(" ")}
                />
                {/* Smart collision-free dots & labels for EVERY minute */}
                {minutes.map((m, i) => {
                  const x = xForMin(m);
                  const parV = parVals[i];
                  const yPar = yForGold(parV);
                  const ei = expMinutes.indexOf(m);
                  if (ei < 0) {
                    const lblY = yPar < 28 ? yPar + 15 : yPar - 10;
                    return (
                      <g key={`m-${m}`}>
                        <circle cx={x} cy={yPar} r="3.6" fill="var(--amber)" />
                        <text x={x} y={lblY} fill="var(--amber)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                          {fmtGoldCompact(parV)}
                        </text>
                      </g>
                    );
                  }
                  const expV = expVals[ei];
                  const yExp = yForGold(expV);
                  // Higher value (smaller SVG y) ALWAYS goes above its dot; lower value ALWAYS goes below!
                  const expIsHigher = yExp <= yPar;
                  const topY = Math.min(yExp, yPar);
                  const botY = Math.max(yExp, yPar);
                  const expLblY = expIsHigher ? topY - 10 : botY + 15;
                  const parLblY = expIsHigher ? botY + 15 : topY - 10;
                  return (
                    <g key={`m-${m}`}>
                      <circle cx={x} cy={yPar} r="3.6" fill="var(--amber)" />
                      <circle cx={x} cy={yExp} r="3.6" fill="var(--teal)" />
                      <text x={x} y={expLblY} fill="var(--teal)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                        {fmtGoldCompact(expV)}
                      </text>
                      <text x={x} y={parLblY} fill="var(--amber)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                        {fmtGoldCompact(parV)}
                      </text>
                    </g>
                  );
                })}
              </svg>
              <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 11, color: "var(--text-muted)", alignItems: "center" }}>
                <span><span className="pos">●</span> Projected Blue Gold</span>
                <span><span className="warn">●</span> Gold Blue Needs for 50/50</span>
                <span style={{ marginLeft: "auto" }}>
                  25m vs Par: <strong className={`mono ${data.summary.par_arbitrage_25m >= 0 ? "pos" : "neg"}`}>{fmtGold(data.summary.par_arbitrage_25m)}</strong>
                </span>
              </div>
            </>
          ) : null}
        </div>
      </div>

      {/* BELOW THE FOLD: Deep-Dive Breakdown (Lane Counters, Synergies, 90s Item Spikes) */}
      {data && (
        <>
          <div className="grid-lanes-syn">
            {/* 1v1 Lane Counter Matrix — reconciled 1:1 with the 1v1 Odds Bridge chip! */}
            <div className="card">
              <div className="card-title">
                <span>
                  1v1 Lane Matchups
                  <InfoTip text="Role-weighted contribution to Blue's win odds (sums directly to the 1v1 chip above). Hover any Impact cell to see raw unweighted lane shift and role weight." />
                </span>
                <span
                  className={`mono ${(data.story.odds_drivers?.lane_matchups_pp ?? 0) >= 0 ? "pos" : "neg"}`}
                  style={{ fontSize: 12 }}
                >
                  Net {fmtPP(data.story.odds_drivers?.lane_matchups_pp ?? 0, 1)}
                </span>
              </div>
              <div className="table-wrap" style={{ marginTop: 8 }}>
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>Matchup</th>
                      <th>15m Gold</th>
                      <th>Odds Impact</th>
                      <th>Games</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.lane_counters.map((lc) => {
                      const impact = lc.weighted_win_pp ?? lc.delta_win_pp;
                      const lowN = lc.n_games > 0 && lc.n_games < 30;
                      return (
                        <tr key={lc.role}>
                          <td style={{ fontWeight: 600, color: "var(--text-muted)" }}>{labelRole(lc.role)}</td>
                          <td>
                            <span className="pair-inline">
                              <ChampChip name={lc.blue} size={20} side="blue" onClick={() => onInspectChampion(lc.blue, lc.role)} />
                              <span style={{ color: "var(--text-dim)", fontSize: 11, margin: "0 2px" }}>vs</span>
                              <ChampChip name={lc.red} size={20} side="red" onClick={() => onInspectChampion(lc.red, lc.role)} />
                            </span>
                          </td>
                          <td className={`mono ${lc.delta_gd15 >= 0 ? "pos" : "neg"}`}>{fmtGold(lc.delta_gd15)}</td>
                          <td
                            className={`mono ${impact >= 0 ? "pos" : "neg"}`}
                            title={`Raw lane shift: ${fmtPP(lc.delta_win_pp, 1)} × role weight ${lc.role_weight ?? 1}`}
                          >
                            {fmtPP(impact, 1)}
                          </td>
                          <td
                            className={`mono ${lowN ? "warn" : ""}`}
                            style={{ color: lowN ? undefined : "var(--text-dim)", fontSize: 11 }}
                            title={lowN ? "Smaller pro sample (n < 30) — blended with lane combat physics" : undefined}
                          >
                            {lc.n_games < 5 ? <span className="model-tag">Model</span> : lc.n_games}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Duo & Trio Synergy + Damage Profile — reconciled 1:1 with the Synergy Odds Bridge chip! */}
            <div className="card">
              <div className="card-title">
                <span>
                  Duo &amp; Trio Synergy + Damage Profile
                  <InfoTip text="Combined historical + combat-physics synergy across all 4 pairs, the Topside Trio, and cross-role matchups. Odds Impact sums directly to the Synergy chip above." />
                </span>
                <span
                  className={`mono ${(data.story.odds_drivers?.synergy_pp ?? 0) >= 0 ? "pos" : "neg"}`}
                  style={{ fontSize: 12 }}
                >
                  Net {fmtPP(data.story.odds_drivers?.synergy_pp ?? 0, 1)}
                </span>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "8px 0 10px" }}>
                <span className={`badge ${data.synergy.blue_damage_profile.damage_profile_tag.includes("TAX") ? "badge-rose" : "badge-teal"}`}>
                  Blue · {formatDamageTag(data.synergy.blue_damage_profile.damage_profile_tag)} ({data.synergy.blue_damage_profile.topside_magic_share_pct}% AP)
                </span>
                <span className={`badge ${data.synergy.red_damage_profile.damage_profile_tag.includes("TAX") ? "badge-amber" : "badge-blue"}`}>
                  Red · {formatDamageTag(data.synergy.red_damage_profile.damage_profile_tag)} ({data.synergy.red_damage_profile.topside_magic_share_pct}% AP)
                </span>
              </div>
              <div className="table-wrap">
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Unit</th>
                      <th>Blue over Red</th>
                      <th>15m Gold</th>
                      <th>Odds Impact</th>
                      <th>Sample</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(data.synergy_rows ?? []).map((row) => (
                      <tr key={row.unit}>
                        <td style={{ fontWeight: 600, color: row.kind === "trio" ? "var(--amber)" : "var(--text-muted)" }}>
                          {labelUnit(row.unit)}
                          {row.kind === "trio" && <span className="unit-sub">Grubs &amp; Resist</span>}
                          {row.kind === "cross" && <span className="unit-sub">Sup/Bot &amp; Jng/Mid</span>}
                        </td>
                        <td style={{ fontSize: row.kind === "trio" ? 11.5 : 12 }}>
                          {row.kind === "duo" ? (
                            <div className="pair-stack">
                              <ChampPair pairStr={row.blue_champs.join("+")} side="blue" size={18} onInspect={onInspectChampion} />
                              <ChampPair pairStr={row.red_champs.join("+")} side="red" size={18} onInspect={onInspectChampion} />
                            </div>
                          ) : row.kind === "trio" ? (
                            <div className="pair-stack">
                              <span className="pair-row-line">
                                {row.blue_champs.map((ch, idx) => (
                                  <span key={`bt-${ch}-${idx}`} className="pair-inline">
                                    {idx > 0 && <span className="pair-plus">+</span>}
                                    <ChampChip name={ch} size={17} side="blue" onClick={() => onInspectChampion(ch)} />
                                  </span>
                                ))}
                              </span>
                              <span className="pair-row-line">
                                {row.red_champs.map((ch, idx) => (
                                  <span key={`rt-${ch}-${idx}`} className="pair-inline">
                                    {idx > 0 && <span className="pair-plus">+</span>}
                                    <ChampChip name={ch} size={17} side="red" onClick={() => onInspectChampion(ch)} />
                                  </span>
                                ))}
                              </span>
                            </div>
                          ) : (
                            <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                              {row.detail ?? "Cross-lane matchup residuals"}
                            </span>
                          )}
                        </td>
                        <td className={`mono ${row.delta_gd15 >= 0 ? "pos" : "neg"}`}>{fmtGold(row.delta_gd15)}</td>
                        <td
                          className={`mono ${row.weighted_win_pp >= 0 ? "pos" : "neg"}`}
                          title={`Unweighted synergy residual: ${fmtPP(row.raw_win_pp, 1)}`}
                        >
                          {fmtPP(row.weighted_win_pp, 1)}
                        </td>
                        <td className="mono" style={{ color: "var(--text-dim)" }}>
                          {row.n_blue !== null && row.n_red !== null ? (
                            `${row.n_blue} / ${row.n_red}`
                          ) : (
                            <span
                              className="model-tag"
                              title="Modeled from combat simulation / cross-lane Bayesian residuals."
                            >
                              Model
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* 90-Second Equal-Level Item-Spike Windows */}
          {data.item_spike_clocks?.even_item_curve && (
            <div className="card">
              <div className="card-title">
                <span>
                  90-Second Item-Spike Power Windows (Blue Fight Win %, Equal Levels)
                  <InfoTip text="Blue's 5v5 fight win % at equal items (blue line) vs the asymmetric 90-second spike window when Blue finishes an item first (teal upper dots) or Red finishes first (rose lower dots)." />
                </span>
                {data.default_loadouts && (
                  <button
                    className="btn-ghost"
                    style={{ padding: "4px 10px", fontSize: 11.5 }}
                    onClick={() => onOpenItemOracle(data.default_loadouts!)}
                  >
                    Open in Item Oracle →
                  </button>
                )}
              </div>
              <div className="grid-asymmetric" style={{ marginTop: 10, alignItems: "center" }}>
                <div>
                  <svg viewBox="0 0 460 176" width="100%" height="176">
                    <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                      <line x1="42" y1="20" x2="442" y2="20" />
                      <line x1="42" y1="146" x2="442" y2="146" />
                    </g>
                    <line x1="42" y1="83" x2="442" y2="83" stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                    <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                      <text x="36" y="24">85%</text>
                      <text x="36" y="87">50%</text>
                      <text x="36" y="150">15%</text>
                    </g>
                    {(() => {
                      const stages = ["0.5", "1.0", "1.5", "2.0", "2.5", "3.0"];
                      const yForPct = (pct: number) => 146 - ((Math.max(15, Math.min(85, pct)) - 15) / 70) * 126;
                      const xForIdx = (idx: number) => 66 + idx * 72;
                      const evenPts = stages.map((st, idx) => {
                        const v = data.item_spike_clocks!.even_item_curve![st]?.blue_fight_win_pct ?? 50;
                        return { st, idx, v, x: xForIdx(idx), y: yForPct(v) };
                      });
                      const spikeSpecs: Array<{ idx: number; st: string; bk: string; rk: string }> = [
                        { idx: 1, st: "1.0", bk: "blue_1item_vs_red_0.5", rk: "red_1item_vs_blue_0.5" },
                        { idx: 3, st: "2.0", bk: "blue_2item_vs_red_1.5", rk: "red_2item_vs_blue_1.5" },
                        { idx: 5, st: "3.0", bk: "blue_3item_vs_red_2.5", rk: "red_3item_vs_blue_2.5" },
                      ];
                      const spikes = spikeSpecs.map((s) => {
                        const blueFirst = data.item_spike_clocks?.asymmetric_spike_windows?.[s.bk]?.blue_fight_win_pct ?? 50;
                        const redFirstBluePct = data.item_spike_clocks?.asymmetric_spike_windows?.[s.rk]?.blue_fight_win_pct ?? 50;
                        return {
                          ...s,
                          x: xForIdx(s.idx),
                          blueFirst,
                          yBlueFirst: yForPct(blueFirst),
                          redFirstBluePct,
                          yRedFirst: yForPct(redFirstBluePct),
                        };
                      });
                      const spikeIdxSet = new Set([1, 3, 5]);
                      return (
                        <>
                          {/* Shaded asymmetric spike envelope across 1.0 -> 3.0 items */}
                          <polygon
                            fill="rgba(56, 189, 248, 0.08)"
                            points={[
                              ...spikes.map((s) => `${s.x},${s.yBlueFirst}`),
                              ...[...spikes].reverse().map((s) => `${s.x},${s.yRedFirst}`),
                            ].join(" ")}
                          />
                          {/* Dashed upper (Blue finishes 1st) & lower (Red finishes 1st) spike curves */}
                          <polyline
                            fill="none"
                            stroke="var(--teal)"
                            strokeWidth="1.5"
                            strokeDasharray="4,3"
                            points={spikes.map((s) => `${s.x},${s.yBlueFirst}`).join(" ")}
                          />
                          <polyline
                            fill="none"
                            stroke="var(--rose)"
                            strokeWidth="1.5"
                            strokeDasharray="4,3"
                            points={spikes.map((s) => `${s.x},${s.yRedFirst}`).join(" ")}
                          />
                          {/* Vertical spike range whiskers at 1.0, 2.0, 3.0 */}
                          {spikes.map((s) => (
                            <line
                              key={`w-${s.st}`}
                              x1={s.x}
                              y1={s.yBlueFirst}
                              x2={s.x}
                              y2={s.yRedFirst}
                              stroke="var(--border-strong)"
                              strokeWidth="2"
                            />
                          ))}
                          {/* Even-item baseline line */}
                          <polyline
                            fill="none"
                            stroke="var(--blue)"
                            strokeWidth="2.5"
                            points={evenPts.map((p) => `${p.x},${p.y}`).join(" ")}
                          />
                          {/* Even-item dots & haloed non-overlapping labels */}
                          {evenPts.map((p) => (
                            <g key={p.st}>
                              <circle cx={p.x} cy={p.y} r="3.6" fill="var(--blue)" />
                              {spikeIdxSet.has(p.idx) ? (
                                <text
                                  x={p.x + 8}
                                  y={p.y + 3}
                                  className="svg-lbl"
                                  fill="var(--blue)"
                                  fontSize="9"
                                  fontFamily="var(--font-mono)"
                                  textAnchor="start"
                                >
                                  {p.v.toFixed(0)}%
                                </text>
                              ) : (
                                <text
                                  x={p.x}
                                  y={p.y - 8}
                                  className="svg-lbl"
                                  fill="var(--blue)"
                                  fontSize="9"
                                  fontFamily="var(--font-mono)"
                                  textAnchor="middle"
                                >
                                  {p.v.toFixed(0)}%
                                </text>
                              )}
                              <text x={p.x} y="167" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                                {p.st} it
                              </text>
                            </g>
                          ))}
                          {/* Asymmetric upper (Teal) and lower (Rose) spike markers & haloed labels */}
                          {spikes.map((s) => (
                            <g key={`sp-${s.st}`}>
                              <circle cx={s.x} cy={s.yBlueFirst} r="3.8" fill="var(--teal)" />
                              <text
                                x={s.x}
                                y={Math.max(12, s.yBlueFirst - 7)}
                                className="svg-lbl"
                                fill="var(--teal)"
                                fontSize="9.5"
                                fontWeight="600"
                                fontFamily="var(--font-mono)"
                                textAnchor="middle"
                              >
                                {s.blueFirst.toFixed(0)}%
                              </text>
                              <circle cx={s.x} cy={s.yRedFirst} r="3.8" fill="var(--rose)" />
                              <text
                                x={s.x}
                                y={Math.min(156, s.yRedFirst + 13)}
                                className="svg-lbl"
                                fill="var(--rose)"
                                fontSize="9.5"
                                fontWeight="600"
                                fontFamily="var(--font-mono)"
                                textAnchor="middle"
                              >
                                {s.redFirstBluePct.toFixed(0)}%
                              </text>
                            </g>
                          ))}
                        </>
                      );
                    })()}
                  </svg>
                  <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                    <span><span className="pos">●</span> Blue finishes 1st (+0.5)</span>
                    <span><span style={{ color: "var(--blue)" }}>●</span> Even items</span>
                    <span><span className="neg">●</span> Red finishes 1st (Blue win %)</span>
                  </div>
                </div>

                <div className="grid-3" style={{ gap: 10 }}>
                  {[
                    ["1st Item Spike", "1.0", "blue_1item_vs_red_0.5", "red_1item_vs_blue_0.5"],
                    ["2nd Item Spike", "2.0", "blue_2item_vs_red_1.5", "red_2item_vs_blue_1.5"],
                    ["3rd Item Spike", "3.0", "blue_3item_vs_red_2.5", "red_3item_vs_blue_2.5"],
                  ].map(([lbl, st, bk, rk]) => {
                    const ev = data.item_spike_clocks?.even_item_curve?.[st]?.blue_fight_win_pct ?? 50;
                    const bv = data.item_spike_clocks?.asymmetric_spike_windows?.[bk]?.blue_fight_win_pct ?? 50;
                    const rv = data.item_spike_clocks?.asymmetric_spike_windows?.[rk]?.blue_fight_win_pct ?? 50;
                    return (
                      <div key={lbl} style={{ background: "var(--bg-elev)", borderRadius: 8, padding: "10px 12px", border: "1px solid var(--border)" }}>
                        <div style={{ fontSize: 11.5, fontWeight: 600, marginBottom: 6 }}>{lbl}</div>
                        <div className="mono" style={{ fontSize: 11.5, color: "var(--blue)" }}>
                          Even ({st}v{st}): Blue {ev.toFixed(1)}%
                        </div>
                        <div className="mono pos" style={{ fontSize: 11.5, marginTop: 3 }}>
                          Blue 1st: Blue {bv.toFixed(1)}%
                        </div>
                        <div className="mono neg" style={{ fontSize: 11.5, marginTop: 3 }}>
                          Red 1st: Blue {rv.toFixed(1)}%
                          <span style={{ display: "block", fontSize: 10.5, color: "var(--text-muted)" }}>
                            (Red {(100 - rv).toFixed(1)}%)
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}
