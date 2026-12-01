import { useEffect, useState } from "react";
import { api, DraftAnalysis, MetaPayload } from "../api";
import {
  ChampChip,
  ChampIcon,
  ChampPair,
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

  const updateSlot = (side: "blue" | "red", idx: number, val: string) => {
    setActivePreset("");
    const nb = side === "blue" ? blue.map((c, i) => (i === idx ? val : c)) : blue;
    const nr = side === "red" ? red.map((c, i) => (i === idx ? val : c)) : red;
    setBlue(nb);
    setRed(nr);
  };

  const minutes = [10, 15, 20, 25, 30, 35, 40];
  const parVals = data ? minutes.map((m) => Number(data.scaling_curve.gold_par[String(m)] ?? 0)) : [];
  const expMinutes = [10, 15, 20, 25];
  const expVals = data ? expMinutes.map((m) => Number(data.scaling_curve.expected_gold[String(m)] ?? 0)) : [];
  const maxAbsGold = Math.max(1200, ...parVals.map(Math.abs), ...expVals.map(Math.abs));
  const yForGold = (g: number) => 112 - (g / maxAbsGold) * 86;
  const xForMin = (m: number) => 52 + ((m - 10) / 30) * 540;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Draft &amp; Gold-Par Lab</h1>
          <p className="page-desc">
            Deconstruct WHY a 5v5 draft wins across time: Relative Scaling Par, 1v1 Lane Counters, Trio/Duo Synergies &amp; 90-Second Item-Spike Windows.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn-ghost" onClick={swapSides}>Swap Sides</button>
          <button className="btn" onClick={() => runAnalysis(blue, red)} disabled={busy}>
            {busy ? "Computing…" : "Analyze 5v5"}
          </button>
        </div>
      </div>

      {/* Presets */}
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

      {/* Draft Selector Board */}
      <div className="card">
        <div className="draft-board">
          <div className="side-col">
            <div className="side-head" style={{ color: "var(--blue)" }}>Blue Side</div>
            {ROLES.map((r, i) => (
              <div className="slot-row-rich" key={`b-${r}`}>
                <span className="role-label-pill">{labelRole(r)}</span>
                <ChampIcon name={blue[i]} size={28} borderColor="rgba(56, 189, 248, 0.55)" />
                <select
                  value={blue[i]}
                  onChange={(e) => updateSlot("blue", i, e.target.value)}
                >
                  {meta.champions.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
                <button
                  className="btn-ghost"
                  style={{ padding: "4px 6px", fontSize: 11 }}
                  title={`Inspect ${blue[i]} dossier`}
                  onClick={() => onInspectChampion(blue[i])}
                >
                  ↗
                </button>
              </div>
            ))}
          </div>

          <div style={{ display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center", gap: 8, padding: "0 6px" }}>
            <span className="mono" style={{ color: "var(--text-dim)", fontWeight: 700 }}>VS</span>
            {data && (
              <span className={`badge ${data.summary.closed_loop_blue_win_pct >= 50 ? "badge-teal" : "badge-rose"}`}>
                {data.summary.closed_loop_blue_win_pct.toFixed(1)}%
              </span>
            )}
          </div>

          <div className="side-col">
            <div className="side-head" style={{ color: "var(--rose)" }}>Red Side</div>
            {ROLES.map((r, i) => (
              <div className="slot-row-rich" key={`r-${r}`}>
                <span className="role-label-pill">{labelRole(r)}</span>
                <ChampIcon name={red[i]} size={28} borderColor="rgba(251, 113, 133, 0.55)" />
                <select
                  value={red[i]}
                  onChange={(e) => updateSlot("red", i, e.target.value)}
                >
                  {meta.champions.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
                <button
                  className="btn-ghost"
                  style={{ padding: "4px 6px", fontSize: 11 }}
                  title={`Inspect ${red[i]} dossier`}
                  onClick={() => onInspectChampion(red[i])}
                >
                  ↗
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      {err && <div className="card neg">{err}</div>}
      {!data && busy && <div className="loading">Running Lanchester combat physics &amp; 10-champion item oracle…</div>}

      {data && (
        <>
          {/* Hero KPIs */}
          <div className="grid-4">
            <div className="kpi">
              <div className="kpi-label">Closed-Loop Blue Win %</div>
              <div className={`kpi-value ${data.summary.closed_loop_blue_win_pct >= 50 ? "pos" : "neg"}`}>
                {data.summary.closed_loop_blue_win_pct.toFixed(1)}%
              </div>
              <div className="kpi-sub">
                Draft {data.summary.blue_win_pct.toFixed(1)}% · Item unlock{" "}
                <span className={(data.item_synergy?.net_item_unlock_pp ?? 0) >= 0 ? "pos" : "neg"}>
                  {fmtPP(data.item_synergy?.net_item_unlock_pp ?? 0)}
                </span>
              </div>
            </div>

            <div className="kpi">
              <div className="kpi-label">25m Blue Deficit Tolerance</div>
              <div className={`kpi-value ${data.summary.blue_deficit_tolerance_25m >= 0 ? "pos" : "neg"}`}>
                {fmtGold(data.summary.blue_deficit_tolerance_25m)}
              </div>
              <div className="kpi-sub">
                {data.summary.blue_deficit_tolerance_25m >= 0
                  ? `Blue can be DOWN ${Math.round(data.summary.blue_deficit_tolerance_25m)}g @ 25m and stay 50/50`
                  : `Blue MUST lead by +${Math.round(-data.summary.blue_deficit_tolerance_25m)}g @ 25m to break even`}
              </div>
            </div>

            <div className="kpi">
              <div className="kpi-label">Par Clock Tax (10→25m)</div>
              <div className={`kpi-value ${data.summary.par_tax_g_per_min <= 0 ? "pos" : "warn"}`}>
                {data.summary.par_tax_g_per_min >= 0 ? "+" : ""}{data.summary.par_tax_g_per_min.toFixed(0)} g/m
              </div>
              <div className="kpi-sub">
                {data.summary.par_tax_g_per_min > 0
                  ? "Blue is on the clock (Red outscales)"
                  : "Red is on the clock (Blue outscales)"}
              </div>
            </div>

            <div className="kpi">
              <div className="kpi-label">40m Even-Gold Win %</div>
              <div className={`kpi-value ${data.summary.even_gold_win_40m >= 50 ? "pos" : "neg"}`}>
                {data.summary.even_gold_win_40m.toFixed(1)}%
              </div>
              <div className="kpi-sub">
                25m Par Arbitrage: <span className="mono">{fmtGold(data.summary.par_arbitrage_25m)}</span>
              </div>
            </div>
          </div>

          {/* Relative Scaling & Gold-Par Curve */}
          <div className="grid-asymmetric">
            <div className="card">
              <div className="card-title">
                <span>Relative Scaling &amp; Gold-Par Curve (10m → 40m)</span>
                <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  Above 0 = Blue must lead · Below 0 = Blue can trail
                </span>
              </div>
              <div className="card-sub">
                Gold-Par (amber) is the exact gold lead Blue requires for 50/50 at minute t. Expected Gold (teal) is projected equal-skill trajectory.
              </div>
              <svg viewBox="0 0 630 232" width="100%" height="232">
                <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                  <line x1="48" y1="26" x2="604" y2="26" />
                  <line x1="48" y1="69" x2="604" y2="69" />
                  <line x1="48" y1="155" x2="604" y2="155" />
                  <line x1="48" y1="198" x2="604" y2="198" />
                </g>
                <line x1="48" y1="112" x2="604" y2="112" stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                <g fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="end">
                  <text x="43" y="30">+{Math.round(maxAbsGold)}g</text>
                  <text x="43" y="116">0g</text>
                  <text x="43" y="201">-{Math.round(maxAbsGold)}g</text>
                </g>
                {minutes.map((m) => (
                  <text key={m} x={xForMin(m)} y="220" fill="var(--text-muted)" fontSize="10.5" fontFamily="var(--font-mono)" textAnchor="middle">
                    {m}m
                  </text>
                ))}
                {/* Gold-Par curve */}
                <polyline
                  fill="none"
                  stroke="var(--amber)"
                  strokeWidth="2.6"
                  points={minutes.map((m, i) => `${xForMin(m)},${yForGold(parVals[i])}`).join(" ")}
                />
                {minutes.map((m, i) => (
                  <g key={`par-${m}`}>
                    <circle cx={xForMin(m)} cy={yForGold(parVals[i])} r="4" fill="var(--amber)" />
                    <text
                      x={xForMin(m)}
                      y={yForGold(parVals[i]) - 9}
                      fill="var(--amber)"
                      fontSize="9.5"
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
                  strokeWidth="2.6"
                  points={expMinutes.map((m, i) => `${xForMin(m)},${yForGold(expVals[i])}`).join(" ")}
                />
                {expMinutes.map((m, i) => (
                  <g key={`exp-${m}`}>
                    <circle cx={xForMin(m)} cy={yForGold(expVals[i])} r="4" fill="var(--teal)" />
                    <text
                      x={xForMin(m)}
                      y={yForGold(expVals[i]) + 15}
                      fill="var(--teal)"
                      fontSize="9.5"
                      fontFamily="var(--font-mono)"
                      textAnchor="middle"
                    >
                      {Math.round(expVals[i])}
                    </text>
                  </g>
                ))}
              </svg>
              <div style={{ display: "flex", gap: 16, fontSize: 11.5, color: "var(--text-muted)", marginTop: 4 }}>
                <span><span className="warn">●</span> Gold-Par Required (50/50 line)</span>
                <span><span className="pos">●</span> Projected Equal-Skill Gold Diff</span>
                <span>5v5 Physics Interaction @ 25m: <strong className="mono">{fmtGold(data.scaling_curve.interaction_par_25m)}</strong></span>
              </div>
            </div>

            {/* Equal-Level 90-Second Item-Spike Clocks */}
            <div className="card">
              <div className="card-title">Equal-Level 90s Item-Spike Clocks</div>
              <div className="card-sub">
                Exact 5v5 combat win % across 0.5 → 3.0 items &amp; asymmetric completion windows (same level!)
              </div>
              {data.item_spike_clocks?.even_item_curve ? (
                <>
                  <svg viewBox="0 0 360 155" width="100%" height="155">
                    <line x1="36" y1="76" x2="344" y2="76" stroke="var(--text-dim)" strokeDasharray="4,3" />
                    <text x="31" y="24" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">75%</text>
                    <text x="31" y="80" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">50%</text>
                    <text x="31" y="132" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">25%</text>
                    {(() => {
                      const stages = ["0.5", "1.0", "1.5", "2.0", "2.5", "3.0"];
                      const pts = stages.map((st, idx) => {
                        const v = data.item_spike_clocks!.even_item_curve![st]?.blue_fight_win_pct ?? 50;
                        return { st, v, x: 52 + idx * 56, y: 132 - ((v - 25) / 50) * 112 };
                      });
                      return (
                        <>
                          <polyline
                            fill="none"
                            stroke="var(--blue)"
                            strokeWidth="2.5"
                            points={pts.map((p) => `${p.x},${p.y}`).join(" ")}
                          />
                          {pts.map((p) => (
                            <g key={p.st}>
                              <circle cx={p.x} cy={p.y} r="3.8" fill="var(--blue)" />
                              <text x={p.x} y={p.y - 8} fill="var(--blue)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                                {p.v.toFixed(0)}%
                              </text>
                              <text x={p.x} y="148" fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                                {p.st}
                              </text>
                            </g>
                          ))}
                        </>
                      );
                    })()}
                  </svg>
                  <div className="grid-3" style={{ gap: 8, marginTop: 8 }}>
                    {[
                      ["1.0 vs 0.5", "blue_1item_vs_red_0.5", "red_1item_vs_blue_0.5"],
                      ["2.0 vs 1.5", "blue_2item_vs_red_1.5", "red_2item_vs_blue_1.5"],
                      ["3.0 vs 2.5", "blue_3item_vs_red_2.5", "red_3item_vs_blue_2.5"],
                    ].map(([lbl, bk, rk]) => {
                      const bv = data.item_spike_clocks?.asymmetric_spike_windows?.[bk]?.blue_fight_win_pct ?? 50;
                      const rv = data.item_spike_clocks?.asymmetric_spike_windows?.[rk]?.blue_fight_win_pct ?? 50;
                      return (
                        <div key={lbl} style={{ background: "var(--bg-elev)", borderRadius: 7, padding: "8px 10px", border: "1px solid var(--border)" }}>
                          <div className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)" }}>{lbl}</div>
                          <div className="mono pos" style={{ fontSize: 12, marginTop: 3 }}>B+0.5: {bv.toFixed(1)}%</div>
                          <div className="mono neg" style={{ fontSize: 12 }}>R+0.5: {rv.toFixed(1)}%</div>
                        </div>
                      );
                    })}
                  </div>
                </>
              ) : (
                <div className="loading">Combat calculator offline — item-spike clocks unavailable.</div>
              )}
            </div>
          </div>

          {/* 1v1 Counters + Trio/Duo Synergy + Damage Profile */}
          <div className="grid-2">
            <div className="card">
              <div className="card-title">1v1 Lane Counter Matrix</div>
              <div className="card-sub">Empirical-Bayes shrinkage + Lv3/Lv6 Lanchester lane physics (Blue perspective)</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>Matchup</th>
                      <th>ΔGD15</th>
                      <th>ΔWin</th>
                      <th>Phys / Emp</th>
                      <th>n</th>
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
                        <td className="mono" style={{ color: "var(--text-muted)", fontSize: 11.5 }}>
                          {Math.round(lc.phys_gd15)} / {Math.round(lc.emp_gd15)}
                        </td>
                        <td className="mono" style={{ color: "var(--text-dim)" }}>{lc.n_games}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <div className="card-title">Duo &amp; Trio Synergy + Damage Profile</div>
              <div className="card-sub">
                Total Synergy: <strong className={data.synergy.total_synergy_win_pp >= 0 ? "pos mono" : "neg mono"}>{fmtPP(data.synergy.total_synergy_win_pp)}</strong>
                {" · "}GD15 <strong className="mono">{fmtGold(data.synergy.total_synergy_gd15)}</strong>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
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
                      <th>ΔGD15</th>
                      <th>ΔWin</th>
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
                      <td style={{ fontSize: 12, color: "var(--text-muted)" }}>Structural Grubs &amp; Damage Profile</td>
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
                  <span style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)" }}>Blue Prescribed Items</span>
                  {data.item_synergy.blue.sup_best && <ItemChip name={data.item_synergy.blue.sup_best} rolePrefix="sup" />}
                  {data.item_synergy.blue.bot_best && <ItemChip name={data.item_synergy.blue.bot_best} rolePrefix="bot" />}
                  {data.item_synergy.blue.jng_best && <ItemChip name={data.item_synergy.blue.jng_best} rolePrefix="jng" />}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </>
  );
}
