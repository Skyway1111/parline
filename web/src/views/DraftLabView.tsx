import { useEffect, useState } from "react";
import { api, DraftAnalysis, MetaPayload, PickGrade } from "../api";
import {
  ChampChip,
  ChampIcon,
  ChampPair,
  GradePill,
  InfoTip,
  ItemChip,
  formatDamageTag,
  labelRole,
  labelUnit,
} from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;

function fmtGold(v: number): string {
  const r = Math.round(v);
  return `${r >= 0 ? "+" : ""}${r.toLocaleString()}g`;
}

function fmtPP(v: number): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(2)}pp`;
}

export function DraftLabView({
  meta,
  onInspectChampion,
}: {
  meta: MetaPayload;
  onInspectChampion: (champ: string) => void;
}) {
  const [blue, setBlue] = useState<string[]>(meta.presets[0].blue);
  const [red, setRed] = useState<string[]>(meta.presets[0].red);
  const [activePreset, setActivePreset] = useState<string>(meta.presets[0].id);
  const [data, setData] = useState<DraftAnalysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const runAnalysis = async (b: string[], r: string[]) => {
    setBusy(true);
    setErr(null);
    try {
      const res = await api.analyzeDraft(b, r);
      setData(res);
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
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
    runAnalysis(p.blue, p.red);
  };

  const swapSides = () => {
    const nb = [...red];
    const nr = [...blue];
    setActivePreset("");
    setBlue(nb);
    setRed(nr);
    runAnalysis(nb, nr);
  };

  const updateSlot = (side: "blue" | "red", idx: number, val: string, autoRun = false) => {
    setActivePreset("");
    const nb = side === "blue" ? blue.map((c, i) => (i === idx ? val : c)) : blue;
    const nr = side === "red" ? red.map((c, i) => (i === idx ? val : c)) : red;
    setBlue(nb);
    setRed(nr);
    if (autoRun) runAnalysis(nb, nr);
  };

  const gradeFor = (side: "blue" | "red", role: string): PickGrade | undefined =>
    data?.pick_grades?.find((g) => g.side === side && g.role === role);

  const minutes = [10, 15, 20, 25, 30, 35, 40];
  const parVals = data ? minutes.map((m) => Number(data.scaling_curve.gold_par[String(m)] ?? 0)) : [];
  const expMinutes = [10, 15, 20, 25];
  const expVals = data ? expMinutes.map((m) => Number(data.scaling_curve.expected_gold[String(m)] ?? 0)) : [];
  const maxAbsGold = Math.max(1200, ...parVals.map(Math.abs), ...expVals.map(Math.abs));
  const yForGold = (g: number) => 104 - (g / maxAbsGold) * 76;
  const xForMin = (m: number) => 48 + ((m - 10) / 30) * 490;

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
              <div className="side-head" style={{ color: "var(--blue)" }}>Blue Side</div>
              {ROLES.map((r, i) => {
                const pg = gradeFor("blue", r);
                const tip = pg
                  ? `${pg.verdict} (${pg.delta_vs_avg_pp >= 0 ? "+" : ""}${pg.delta_vs_avg_pp}pp vs avg ${labelRole(r)})${
                      pg.best_alt ? ` · Best swap: ${pg.best_alt} (+${pg.best_alt_gain_pp}pp)` : " · Optimal slot"
                    }`
                  : undefined;
                return (
                  <div className="slot-row-graded" key={`b-${r}`}>
                    <span className="role-label-pill">{labelRole(r)}</span>
                    <ChampIcon name={blue[i]} size={26} borderColor="rgba(56, 189, 248, 0.55)" />
                    <select value={blue[i]} onChange={(e) => updateSlot("blue", i, e.target.value, true)}>
                      {meta.champions.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                    {pg ? <GradePill grade={pg.grade} delta={pg.delta_vs_avg_pp} title={tip} /> : <span />}
                    <button
                      className="btn-ghost"
                      style={{ padding: "3px 5px", fontSize: 11 }}
                      title={`Open ${blue[i]} dossier`}
                      onClick={() => onInspectChampion(blue[i])}
                    >
                      ↗
                    </button>
                  </div>
                );
              })}
            </div>

            {/* Red column */}
            <div className="side-col">
              <div className="side-head" style={{ color: "var(--rose)" }}>Red Side</div>
              {ROLES.map((r, i) => {
                const pg = gradeFor("red", r);
                const tip = pg
                  ? `${pg.verdict} (${pg.delta_vs_avg_pp >= 0 ? "+" : ""}${pg.delta_vs_avg_pp}pp vs avg ${labelRole(r)})${
                      pg.best_alt ? ` · Best swap: ${pg.best_alt} (+${pg.best_alt_gain_pp}pp)` : " · Optimal slot"
                    }`
                  : undefined;
                return (
                  <div className="slot-row-graded" key={`r-${r}`}>
                    <span className="role-label-pill">{labelRole(r)}</span>
                    <ChampIcon name={red[i]} size={26} borderColor="rgba(251, 113, 133, 0.55)" />
                    <select value={red[i]} onChange={(e) => updateSlot("red", i, e.target.value, true)}>
                      {meta.champions.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                    {pg ? <GradePill grade={pg.grade} delta={pg.delta_vs_avg_pp} title={tip} /> : <span />}
                    <button
                      className="btn-ghost"
                      style={{ padding: "3px 5px", fontSize: 11 }}
                      title={`Open ${red[i]} dossier`}
                      onClick={() => onInspectChampion(red[i])}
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
                    onClick={() => onInspectChampion(data.story.best_pick.champion)}
                  />
                  <GradePill grade={data.story.best_pick.grade} delta={data.story.best_pick.delta_vs_avg_pp} />
                </div>
                <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  {data.story.best_pick.side === "blue" ? "Blue" : "Red"} {labelRole(data.story.best_pick.role)} · +{data.story.best_pick.delta_vs_avg_pp}pp over avg pick
                </div>
              </div>

              <div className="callout-box">
                <div className="mono neg" style={{ fontSize: 10, letterSpacing: "0.05em" }}>BIGGEST DRAFT LEAK</div>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                  <ChampChip
                    name={data.story.worst_pick.champion}
                    size={22}
                    side={data.story.worst_pick.side}
                    onClick={() => onInspectChampion(data.story.worst_pick.champion)}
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
                    Try {data.story.worst_pick.best_alt} (+{data.story.worst_pick.best_alt_gain_pp}pp) →
                  </button>
                ) : (
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    {data.story.worst_pick.verdict} ({data.story.worst_pick.delta_vs_avg_pp}pp vs avg)
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* RIGHT (ABOVE THE FOLD!): Plain-English Verdict + Visual Gold-Par Curve */}
        <div className="card">
          {!data && busy ? (
            <div className="loading">Computing scaling curve, pick grades &amp; item physics…</div>
          ) : data ? (
            <>
              <div className="verdict-banner">
                <div>
                  <div style={{ fontSize: 14, fontWeight: 700, color: data.story.favored_side === "Blue" ? "var(--teal)" : "var(--rose)" }}>
                    {data.story.favored_side} Favored · {data.story.favored_win_pct.toFixed(1)}%
                    <InfoTip text="Equal-skill win odds combining 1v1 lane counters, duo/trio synergies, scaling curves, and each team's best situational item builds." />
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                    {data.story.headline}
                  </div>
                </div>
              </div>

              <div className="mini-kpi-row">
                <div className="mini-kpi">
                  <div className="mini-kpi-lbl">
                    Projected @ 25m
                    <InfoTip text="Expected gold lead for equal-skill pro teams at 25 minutes based on lane matchups, jungle tempo, and skirmish physics." />
                  </div>
                  <div className={`mini-kpi-val ${data.summary.expected_gd_25m >= 0 ? "pos" : "neg"}`}>
                    {data.summary.expected_gd_25m >= 0 ? "Blue " : "Red "}
                    +{Math.abs(Math.round(data.summary.expected_gd_25m)).toLocaleString()}g
                  </div>
                </div>

                <div className="mini-kpi">
                  <div className="mini-kpi-lbl">
                    25m Break-Even
                    <InfoTip text="The Gold-Par line at 25 min: how much gold Blue needs to be 50/50 to win. Negative means Blue can trail in gold and still win half the time." />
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
                  Gold Trajectory vs 50/50 Par Line (10m → 40m)
                  <InfoTip text="When the Teal line (projected gold) stays ABOVE the Amber line (gold needed for 50/50), Blue is winning the draft race." />
                </span>
              </div>
              <svg viewBox="0 0 564 214" width="100%" height="214">
                <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                  <line x1="44" y1="26" x2="546" y2="26" />
                  <line x1="44" y1="65" x2="546" y2="65" />
                  <line x1="44" y1="143" x2="546" y2="143" />
                  <line x1="44" y1="182" x2="546" y2="182" />
                </g>
                <line x1="44" y1="104" x2="546" y2="104" stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                  <text x="39" y="30">+{Math.round(maxAbsGold)}</text>
                  <text x="39" y="108">0g</text>
                  <text x="39" y="185">-{Math.round(maxAbsGold)}</text>
                </g>
                {minutes.map((m) => (
                  <text key={m} x={xForMin(m)} y="203" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                    {m}m
                  </text>
                ))}
                {/* Gold-Par curve */}
                <polyline
                  fill="none"
                  stroke="var(--amber)"
                  strokeWidth="2.5"
                  points={minutes.map((m, i) => `${xForMin(m)},${yForGold(parVals[i])}`).join(" ")}
                />
                {minutes.map((m, i) => (
                  <g key={`par-${m}`}>
                    <circle cx={xForMin(m)} cy={yForGold(parVals[i])} r="3.6" fill="var(--amber)" />
                    <text
                      x={xForMin(m)}
                      y={yForGold(parVals[i]) - 8}
                      fill="var(--amber)"
                      fontSize="9"
                      fontFamily="var(--font-mono)"
                      textAnchor="middle"
                    >
                      {Math.round(parVals[i])}
                    </text>
                  </g>
                ))}
                {/* Expected gold curve 10-25m */}
                <polyline
                  fill="none"
                  stroke="var(--teal)"
                  strokeWidth="2.5"
                  points={expMinutes.map((m, i) => `${xForMin(m)},${yForGold(expVals[i])}`).join(" ")}
                />
                {expMinutes.map((m, i) => (
                  <g key={`exp-${m}`}>
                    <circle cx={xForMin(m)} cy={yForGold(expVals[i])} r="3.6" fill="var(--teal)" />
                    <text
                      x={xForMin(m)}
                      y={yForGold(expVals[i]) + 14}
                      fill="var(--teal)"
                      fontSize="9"
                      fontFamily="var(--font-mono)"
                      textAnchor="middle"
                    >
                      {Math.round(expVals[i])}
                    </text>
                  </g>
                ))}
              </svg>
              <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 11, color: "var(--text-muted)" }}>
                <span><span className="pos">●</span> Projected Blue Gold</span>
                <span><span className="warn">●</span> Gold Blue Needs for 50/50</span>
                <span>Draft {data.summary.blue_win_pct.toFixed(1)}% · Items <strong className={(data.item_synergy?.net_item_unlock_pp ?? 0) >= 0 ? "pos mono" : "neg mono"}>{fmtPP(data.item_synergy?.net_item_unlock_pp ?? 0)}</strong></span>
              </div>
            </>
          ) : null}
        </div>
      </div>

      {/* BELOW THE FOLD: Deep-Dive Breakdown (Lane Counters, Synergies, 90s Item Spikes) */}
      {data && (
        <>
          <div className="grid-2">
            {/* 1v1 Lane Counter Matrix */}
            <div className="card">
              <div className="card-title">
                <span>
                  1v1 Lane Matchups
                  <InfoTip text="Combines empirical pro matchup history (with Bayesian shrinkage) and Lv3/Lv6 Lanchester lane physics. Click any champion to open their full Atlas dossier." />
                </span>
              </div>
              <div className="table-wrap" style={{ marginTop: 8 }}>
                <table>
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>Matchup</th>
                      <th>15m Gold</th>
                      <th>Win Shift</th>
                      <th>Games</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.lane_counters.map((lc) => (
                      <tr key={lc.role}>
                        <td style={{ fontWeight: 600, color: "var(--text-muted)" }}>{labelRole(lc.role)}</td>
                        <td>
                          <span className="pair-inline">
                            <ChampChip name={lc.blue} size={20} side="blue" onClick={() => onInspectChampion(lc.blue)} />
                            <span style={{ color: "var(--text-dim)", fontSize: 11, margin: "0 2px" }}>vs</span>
                            <ChampChip name={lc.red} size={20} side="red" onClick={() => onInspectChampion(lc.red)} />
                          </span>
                        </td>
                        <td className={`mono ${lc.delta_gd15 >= 0 ? "pos" : "neg"}`}>{fmtGold(lc.delta_gd15)}</td>
                        <td className={`mono ${lc.delta_win_pp >= 0 ? "pos" : "neg"}`}>{fmtPP(lc.delta_win_pp)}</td>
                        <td className="mono" style={{ color: "var(--text-dim)" }}>{lc.n_games}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Duo & Trio Synergy + Damage Profile */}
            <div className="card">
              <div className="card-title">
                <span>
                  Duo &amp; Trio Synergy + Damage Profile
                  <InfoTip text="Measures how pairs (Top+Jungle, Mid+Jungle, Bot+Support, Jungle+Support) and the Topside Trio perform together, plus flags 3-AP or 4-AD resist-stacking traps." />
                </span>
                <span className={`mono ${data.synergy.total_synergy_win_pp >= 0 ? "pos" : "neg"}`} style={{ fontSize: 12 }}>
                  Net {fmtPP(data.synergy.total_synergy_win_pp)}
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
                <table>
                  <thead>
                    <tr>
                      <th>Unit</th>
                      <th>Blue vs Red Pair</th>
                      <th>15m Gold</th>
                      <th>Win Shift</th>
                      <th>Sample</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(data.synergy.empirical_ally_duos).map(([k, v]) => (
                      <tr key={k}>
                        <td style={{ fontWeight: 600, color: "var(--text-muted)" }}>{labelUnit(k)}</td>
                        <td style={{ fontSize: 12 }}>
                          <span className="pair-inline" style={{ flexWrap: "wrap" }}>
                            <ChampPair pairStr={v.blue_pair} side="blue" onInspect={onInspectChampion} />
                            <span style={{ color: "var(--text-dim)", fontSize: 11, margin: "0 3px" }}>vs</span>
                            <ChampPair pairStr={v.red_pair} side="red" onInspect={onInspectChampion} />
                          </span>
                        </td>
                        <td className={`mono ${v.delta_gd15 >= 0 ? "pos" : "neg"}`}>{fmtGold(v.delta_gd15)}</td>
                        <td className={`mono ${v.delta_win_pp >= 0 ? "pos" : "neg"}`}>{fmtPP(v.delta_win_pp)}</td>
                        <td className="mono" style={{ color: "var(--text-dim)" }}>{v.n_blue} / {v.n_red}</td>
                      </tr>
                    ))}
                    <tr>
                      <td style={{ fontWeight: 600, color: "var(--amber)" }}>Topside Trio</td>
                      <td style={{ fontSize: 12, color: "var(--text-muted)" }}>Grubs Skirmish &amp; Resist Profile</td>
                      <td className={`mono ${(data.synergy.structural_gd15_by_group.top_jng_mid_trio ?? 0) >= 0 ? "pos" : "neg"}`}>
                        {fmtGold(data.synergy.structural_gd15_by_group.top_jng_mid_trio ?? 0)}
                      </td>
                      <td className={`mono ${(data.synergy.structural_win_pp_by_group.top_jng_mid_trio ?? 0) >= 0 ? "pos" : "neg"}`}>
                        {fmtPP(data.synergy.structural_win_pp_by_group.top_jng_mid_trio ?? 0)}
                      </td>
                      <td style={{ color: "var(--text-dim)", fontSize: 11 }}>Physics</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              {data.item_synergy?.blue && (
                <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--border)", display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)" }}>Blue Best Flex Items</span>
                  {data.item_synergy.blue.sup_best && <ItemChip name={data.item_synergy.blue.sup_best} rolePrefix="sup" />}
                  {data.item_synergy.blue.bot_best && <ItemChip name={data.item_synergy.blue.bot_best} rolePrefix="bot" />}
                  {data.item_synergy.blue.jng_best && <ItemChip name={data.item_synergy.blue.jng_best} rolePrefix="jng" />}
                </div>
              )}
            </div>
          </div>

          {/* 90-Second Equal-Level Item-Spike Windows */}
          {data.item_spike_clocks?.even_item_curve && (
            <div className="card">
              <div className="card-title">
                <span>
                  90-Second Item-Spike Power Windows (Equal Champion Levels)
                  <InfoTip text="Shows 5v5 fight win odds when both teams are equal items (0.5 to 3.0) vs when one team finishes an item 90 seconds earlier than the opponent at the exact same level." />
                </span>
              </div>
              <div className="grid-asymmetric" style={{ marginTop: 10, alignItems: "center" }}>
                <svg viewBox="0 0 420 140" width="100%" height="140">
                  <line x1="38" y1="68" x2="404" y2="68" stroke="var(--text-dim)" strokeDasharray="4,3" />
                  <text x="32" y="20" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">75%</text>
                  <text x="32" y="72" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">50%</text>
                  <text x="32" y="120" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">25%</text>
                  {(() => {
                    const stages = ["0.5", "1.0", "1.5", "2.0", "2.5", "3.0"];
                    const pts = stages.map((st, idx) => {
                      const v = data.item_spike_clocks!.even_item_curve![st]?.blue_fight_win_pct ?? 50;
                      return { st, v, x: 56 + idx * 66, y: 120 - ((v - 25) / 50) * 102 };
                    });
                    return (
                      <>
                        <polyline fill="none" stroke="var(--blue)" strokeWidth="2.5" points={pts.map((p) => `${p.x},${p.y}`).join(" ")} />
                        {pts.map((p) => (
                          <g key={p.st}>
                            <circle cx={p.x} cy={p.y} r="3.8" fill="var(--blue)" />
                            <text x={p.x} y={p.y - 8} fill="var(--blue)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                              {p.v.toFixed(0)}%
                            </text>
                            <text x={p.x} y="135" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                              {p.st} items
                            </text>
                          </g>
                        ))}
                      </>
                    );
                  })()}
                </svg>

                <div className="grid-3" style={{ gap: 10 }}>
                  {[
                    ["1st Item Spike", "blue_1item_vs_red_0.5", "red_1item_vs_blue_0.5"],
                    ["2nd Item Spike", "blue_2item_vs_red_1.5", "red_2item_vs_blue_1.5"],
                    ["3rd Item Spike", "blue_3item_vs_red_2.5", "red_3item_vs_blue_2.5"],
                  ].map(([lbl, bk, rk]) => {
                    const bv = data.item_spike_clocks?.asymmetric_spike_windows?.[bk]?.blue_fight_win_pct ?? 50;
                    const rv = data.item_spike_clocks?.asymmetric_spike_windows?.[rk]?.blue_fight_win_pct ?? 50;
                    return (
                      <div key={lbl} style={{ background: "var(--bg-elev)", borderRadius: 8, padding: "10px 12px", border: "1px solid var(--border)" }}>
                        <div style={{ fontSize: 11.5, fontWeight: 600, marginBottom: 6 }}>{lbl}</div>
                        <div className="mono pos" style={{ fontSize: 12 }}>If Blue finishes 1st: {bv.toFixed(1)}%</div>
                        <div className="mono neg" style={{ fontSize: 12, marginTop: 2 }}>If Red finishes 1st: {(100 - rv).toFixed(1)}%</div>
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
