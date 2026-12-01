import { useEffect, useState } from "react";
import { api, MetaPayload } from "../api";
import {
  ChampChip,
  ChampIcon,
  InfoTip,
  ItemChip,
  formatThreatRole,
  labelRole,
  labelStrategy,
} from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;

const G4_LOCKED_PRESET = [
  "Ambessa", "K'Sante", "Gnar", "Renekton", "Jax", "Aatrox",
  "Skarner", "Vi", "Jarvan IV", "Sejuani", "Maokai", "Wukong",
  "Azir", "Orianna", "Taliyah", "Ahri", "Viktor", "Aurora",
  "Yunara", "Kai'Sa", "Varus", "Corki", "Ezreal", "Xayah",
  "Nautilus", "Rell", "Rakan", "Alistar", "Braum", "Lulu",
];

const G4_BANS_PRESET = [
  "Viego", "Nocturne", "Pantheon", "Zyra", "Sylas",
  "Kalista", "Caitlyn", "Renata Glasc", "Poppy", "Qiyana",
];

export function FearlessView({ meta }: { meta: MetaPayload }) {
  const [gameNo, setGameNo] = useState(4);
  const [side, setSide] = useState<"blue" | "red">("blue");
  const [targetRole, setTargetRole] = useState<string>("jng");
  const [chokeRole, setChokeRole] = useState<string>("bot");
  const [bluePartial, setBluePartial] = useState<Record<string, string>>({
    top: "Rumble",
    mid: "Smolder",
    bot: "Jinx",
    sup: "Leona",
  });
  const [redPartial, setRedPartial] = useState<Record<string, string>>({
    top: "Camille",
    jng: "Lee Sin",
    mid: "Ryze",
    bot: "Ashe",
    sup: "Thresh",
  });
  const [locked, setLocked] = useState<string[]>(G4_LOCKED_PRESET);
  const [bans, setBans] = useState<string[]>(G4_BANS_PRESET);
  const [recs, setRecs] = useState<any[]>([]);
  const [deepBag, setDeepBag] = useState(true);
  const [banRecs, setBanRecs] = useState<any[]>([]);
  const [attrition, setAttrition] = useState<any>(null);
  const [bo5Sim, setBo5Sim] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [solvingBo5, setSolvingBo5] = useState(false);

  const runCopilot = async () => {
    setBusy(true);
    try {
      const [pRes, bRes] = await Promise.all([
        api.copilotPick({
          side,
          target_role: targetRole,
          blue_partial: bluePartial,
          red_partial: redPartial,
          bans,
          fearless_locked: locked,
          fearless_game_no: gameNo,
          choke_role: chokeRole === "none" ? null : chokeRole,
          top_k: 6,
          use_item_oracle: true,
        }),
        api.copilotBans({
          banning_side: side,
          blue_partial: bluePartial,
          red_partial: redPartial,
          bans,
          fearless_locked: locked,
          choke_role: chokeRole === "none" ? null : chokeRole,
          top_k: 5,
        }),
      ]);
      setRecs(pRes.recommendations);
      setDeepBag(pRes.deep_bag_active);
      setBanRecs(bRes.bans);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    api.fearlessAttrition().then(setAttrition);
    runCopilot();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runBo5Solver = async () => {
    setSolvingBo5(true);
    try {
      const res = await api.fearlessSolve({
        team_a_name: "Team A",
        team_b_name: "Team B",
        team_a_elo_logit: 0.0,
        n_rollouts: 24,
      });
      setBo5Sim(res);
    } finally {
      setSolvingBo5(false);
    }
  };

  const loadIvernG4 = () => {
    setGameNo(4);
    setSide("blue");
    setTargetRole("jng");
    setChokeRole("none");
    setBluePartial({ top: "Rumble", mid: "Smolder", bot: "Jinx", sup: "Leona" });
    setRedPartial({ top: "Camille", jng: "Lee Sin", mid: "Ryze", bot: "Ashe", sup: "Thresh" });
    setLocked(G4_LOCKED_PRESET);
    setBans(G4_BANS_PRESET);
  };

  const loadGame2Choke = () => {
    setGameNo(2);
    setSide("blue");
    setTargetRole("bot");
    setChokeRole("bot");
    setBluePartial({ top: "K'Sante", mid: "Taliyah" });
    setRedPartial({ jng: "Vi", sup: "Rell" });
    setLocked(G4_LOCKED_PRESET.slice(0, 10));
    setBans(["Varus", "Kalista", "Corki", "Rumble", "Sylas", "Aurora"]);
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Fearless Bo5 War Room</h1>
          <p className="page-desc">
            2-ply adversarial minimax Co-Pilot with automatic Game 3–5 Deep-Bag pocket expansion, cross-game pool denial, and Bo5 Role-Choke DP.
          </p>
        </div>
        <div className="chip-row">
          <button className="chip" onClick={loadIvernG4}>Preset: Mock G4 vs Lee Sin (30 Locked)</button>
          <button className="chip" onClick={loadGame2Choke}>Preset: G2 Bot-Choke Pinch</button>
          <button className="btn" onClick={runCopilot} disabled={busy}>
            {busy ? "Solving…" : "Run Co-Pilot"}
          </button>
        </div>
      </div>

      {/* Controls */}
      <div className="card">
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14, alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <label className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
              Game{" "}
              <select value={gameNo} onChange={(e) => setGameNo(Number(e.target.value))}>
                {[1, 2, 3, 4, 5].map((g) => <option key={g} value={g}>Game {g}</option>)}
              </select>
            </label>
            <label className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
              Side{" "}
              <select value={side} onChange={(e) => setSide(e.target.value as "blue" | "red")}>
                <option value="blue">Blue</option>
                <option value="red">Red</option>
              </select>
            </label>
            <label style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Pick Role{" "}
              <select value={targetRole} onChange={(e) => setTargetRole(e.target.value)}>
                {ROLES.map((r) => <option key={r} value={r}>{labelRole(r)}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Choke Strategy{" "}
              <select value={chokeRole} onChange={(e) => setChokeRole(e.target.value)}>
                <option value="none">None (Greedy)</option>
                {ROLES.map((r) => <option key={r} value={r}>Pinch {labelRole(r)} Pool</option>)}
              </select>
            </label>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className="badge badge-violet">{locked.length} Fearless Locked</span>
            <span className={`badge ${deepBag ? "badge-teal" : "badge-blue"}`}>
              {deepBag ? "Deep-Bag Pocket Pool Active" : "Primary Meta Pool"}
              <InfoTip text="In Fearless Games 3–5 (20+ locked champions), the solver automatically widens beyond top blind-picks to surface niche counters like Ivern, Karthus, or Zac." />
            </span>
          </div>
        </div>

        {/* Locked Fearless Champions Visual Strip */}
        {locked.length > 0 && (
          <div style={{ marginTop: 10, padding: "8px 10px", background: "var(--bg-elev)", borderRadius: 8, border: "1px solid var(--border)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
              <span className="mono violet" style={{ fontSize: 10.5 }}>PERMANENTLY LOCKED OUT FROM EARLIER GAMES ({locked.length})</span>
              <button className="btn-ghost" style={{ padding: "2px 8px", fontSize: 10.5 }} onClick={() => setLocked([])}>Clear Locks</button>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
              {locked.map((ch) => (
                <span
                  key={ch}
                  title={`Click to unlock ${ch}`}
                  style={{ cursor: "pointer", opacity: 0.78 }}
                  onClick={() => setLocked(locked.filter((x) => x !== ch))}
                >
                  <ChampIcon name={ch} size={22} borderColor="rgba(167, 139, 250, 0.45)" />
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Partial Draft Board */}
        <div className="draft-board" style={{ marginTop: 14 }}>
          <div className="side-col">
            <div className="side-head" style={{ color: "var(--blue)" }}>Blue Board</div>
            {ROLES.map((r) => (
              <div className="slot-row-rich" style={{ gridTemplateColumns: "62px 26px 1fr" }} key={`fb-${r}`}>
                <span className="role-label-pill">{labelRole(r)}</span>
                {bluePartial[r] ? (
                  <ChampIcon name={bluePartial[r]} size={26} borderColor="rgba(56, 189, 248, 0.55)" />
                ) : (
                  <span className="icon-fallback" style={{ width: 26, height: 26, borderRadius: 6, fontSize: 10 }}>?</span>
                )}
                <select
                  value={bluePartial[r] ?? ""}
                  onChange={(e) => {
                    const next = { ...bluePartial };
                    if (e.target.value) next[r] = e.target.value;
                    else delete next[r];
                    setBluePartial(next);
                  }}
                >
                  <option value="">— Open ({labelRole(r)}) —</option>
                  {meta.champions.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
            ))}
          </div>
          <div />
          <div className="side-col">
            <div className="side-head" style={{ color: "var(--rose)" }}>Red Board</div>
            {ROLES.map((r) => (
              <div className="slot-row-rich" style={{ gridTemplateColumns: "62px 26px 1fr" }} key={`fr-${r}`}>
                <span className="role-label-pill">{labelRole(r)}</span>
                {redPartial[r] ? (
                  <ChampIcon name={redPartial[r]} size={26} borderColor="rgba(251, 113, 133, 0.55)" />
                ) : (
                  <span className="icon-fallback" style={{ width: 26, height: 26, borderRadius: 6, fontSize: 10 }}>?</span>
                )}
                <select
                  value={redPartial[r] ?? ""}
                  onChange={(e) => {
                    const next = { ...redPartial };
                    if (e.target.value) next[r] = e.target.value;
                    else delete next[r];
                    setRedPartial(next);
                  }}
                >
                  <option value="">— Open ({labelRole(r)}) —</option>
                  {meta.champions.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Recommendations + Phase-2 Bans */}
      <div className="grid-asymmetric">
        <div className="card">
          <div className="card-title">
            <span>Recommended {side === "blue" ? "Blue" : "Red"} {labelRole(targetRole)} Picks</span>
            <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>Click a row to lock into board</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Champion</th>
                  <th>
                    Draft Odds
                    <InfoTip text="Adversarial minimax win probability assuming the opponent takes their strongest counter-reply." />
                  </th>
                  <th>
                    Item Synergy
                    <InfoTip text="Extra win probability unlocked from 10-champion optimal item builds (e.g. Ivern cheap enchanter economy)." />
                  </th>
                  <th>
                    Total Odds
                    <InfoTip text="Combined Draft Odds + Item Synergy + Fearless Series Pool Denial (when a Choke strategy is active)." />
                  </th>
                  <th>25m Par</th>
                  <th>Prescribed Items</th>
                </tr>
              </thead>
              <tbody>
                {recs.map((r, idx) => (
                  <tr
                    key={r.champion}
                    className="clickable"
                    onClick={() => {
                      if (side === "blue") setBluePartial({ ...bluePartial, [targetRole]: r.champion });
                      else setRedPartial({ ...redPartial, [targetRole]: r.champion });
                    }}
                  >
                    <td className="mono" style={{ color: idx === 0 ? "var(--teal)" : "var(--text-dim)" }}>#{idx + 1}</td>
                    <td style={{ fontWeight: 600 }}>
                      <ChampChip name={r.champion} size={22} side={idx === 0 ? undefined : undefined} />
                    </td>
                    <td className="mono">{r.minimax_win_pct?.toFixed(2)}%</td>
                    <td className={`mono ${(r.item_unlock_pp ?? 0) >= 0 ? "pos" : "neg"}`}>
                      {r.item_unlock_pp !== undefined ? `${r.item_unlock_pp >= 0 ? "+" : ""}${r.item_unlock_pp.toFixed(2)}pp` : "—"}
                    </td>
                    <td className="mono" style={{ fontWeight: 700, color: idx === 0 ? "var(--teal)" : "var(--text)" }}>
                      {(r.series_adjusted_win_pct ?? r.closed_loop_win_pct ?? r.minimax_win_pct).toFixed(2)}%
                    </td>
                    <td className="mono" style={{ color: "var(--amber)" }}>
                      {r.par_25m_gold >= 0 ? "+" : ""}{Math.round(r.par_25m_gold)}g
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {r.prescribed_items
                          ? Object.entries(r.prescribed_items).map(([k, v]) => (
                              <ItemChip key={k} name={String(v)} rolePrefix={k} size={18} />
                            ))
                          : "—"}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-title">Phase-2 Ban Targets</div>
          <div className="card-sub">Ranked by minimax damage inflicted + Fearless choke bonus</div>
          {banRecs.length === 0 ? (
            <div className="loading">All opponent roles are locked — open a Red or Blue slot to see Phase-2 ban impact.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Ban</th>
                    <th>Threat Roles</th>
                    <th>Ban Value</th>
                    <th>Par Damage</th>
                  </tr>
                </thead>
                <tbody>
                  {banRecs.map((b) => (
                    <tr key={b.ban_champion}>
                      <td style={{ fontWeight: 600 }}>
                        <ChampChip name={b.ban_champion} size={22} />
                      </td>
                      <td style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {(b.threat_roles || []).map(formatThreatRole).join(", ")}
                      </td>
                      <td className="mono pos">+{b.ban_value_pp}pp</td>
                      <td className="mono warn">{Math.round(b.par_damage_gold)}g</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Role Attrition + Full Bo5 Choke Simulator */}
      <div className="grid-2">
        {attrition && (
          <div className="card">
            <div className="card-title">Fearless G1 → G5 Role-Pool Attrition Cliffs</div>
            <div className="card-sub">
              Most vulnerable order:{" "}
              <span className="warn" style={{ fontWeight: 600 }}>
                {attrition.most_vulnerable_roles_order.map(labelRole).join(" → ")}
              </span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Viable Pool</th>
                    <th>G5 Cliff</th>
                    <th>+3 Ban Tax</th>
                    <th>Tier-S Core</th>
                  </tr>
                </thead>
                <tbody>
                  {ROLES.map((r) => {
                    const row = attrition.roles[r];
                    if (!row) return null;
                    return (
                      <tr key={r}>
                        <td style={{ fontWeight: 600 }}>{labelRole(r)}</td>
                        <td className="mono">{row.viable_pool_n}</td>
                        <td className="mono neg">{row.g5_quality_cliff_g}g</td>
                        <td className="mono warn">{row.choke_leverage_g45_g}g</td>
                        <td>
                          <span className="pair-inline">
                            {row.tier_s_champs.map((ch: string) => (
                              <ChampIcon key={ch} name={ch} size={22} />
                            ))}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        <div className="card">
          <div className="card-title">
            <span>Full Bo5 Strategy DP Simulator</span>
            <button className="btn-ghost" onClick={runBo5Solver} disabled={solvingBo5}>
              {solvingBo5 ? "Simulating…" : "Run 24-Rollout Bo5"}
            </button>
          </div>
          <div className="card-sub">Exact dynamic programming over (wins A, wins B) states with 0 → 40 permanent Fearless lockouts.</div>
          {bo5Sim ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Strategy</th>
                    <th>Bo5 Win %</th>
                    <th>Δ vs Greedy</th>
                    <th>G1 / G3 / G5</th>
                  </tr>
                </thead>
                <tbody>
                  {bo5Sim.all_strategies.map((s: any) => (
                    <tr key={s.strategy_a}>
                      <td style={{ fontWeight: 600 }}>{labelStrategy(s.strategy_a)}</td>
                      <td className="mono">{s.bo5_series_win_pct.toFixed(2)}%</td>
                      <td className={`mono ${s.delta_vs_greedy_pp >= 0 ? "pos" : "neg"}`}>
                        {s.delta_vs_greedy_pp >= 0 ? "+" : ""}{s.delta_vs_greedy_pp.toFixed(2)}pp
                      </td>
                      <td className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                        {s.per_game_win_pct.G1}% / {s.per_game_win_pct.G3}% / {s.per_game_win_pct.G5}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="loading">Click "Run 24-Rollout Bo5" to compare all 7 series strategies in &lt;0.5s.</div>
          )}
        </div>
      </div>
    </>
  );
}
