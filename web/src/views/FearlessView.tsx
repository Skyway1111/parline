import { useEffect, useRef, useState } from "react";
import { api, MetaPayload } from "../api";
import {
  ChampChip,
  ChampIcon,
  ChampionPicker,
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
  const [chokeRole, setChokeRole] = useState<string>("none");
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
  const [teamAName, setTeamAName] = useState("Gen.G");
  const [teamBName, setTeamBName] = useState("BLG");
  const [eloEdge, setEloEdge] = useState(0.0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [solvingBo5, setSolvingBo5] = useState(false);
  const reqSeqRef = useRef(0);

  const activeBoard = side === "blue" ? bluePartial : redPartial;
  const openSideRoles = ROLES.filter((r) => !activeBoard[r]);
  const sideBoardFull = openSideRoles.length === 0;

  const runCopilot = async () => {
    const seq = ++reqSeqRef.current;
    setBusy(true);
    setErr(null);
    try {
      const pickPromise = sideBoardFull
        ? Promise.resolve({ recommendations: [], deep_bag_active: gameNo >= 3 || locked.length >= 20 })
        : api.copilotPick({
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
          });
      const [pRes, bRes] = await Promise.all([
        pickPromise,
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
      if (seq !== reqSeqRef.current) return;
      setRecs(pRes.recommendations);
      setDeepBag(pRes.deep_bag_active);
      setBanRecs(bRes.bans);
    } catch (e) {
      if (seq !== reqSeqRef.current) return;
      setRecs([]);
      setBanRecs([]);
      setErr(String(e));
    } finally {
      if (seq === reqSeqRef.current) setBusy(false);
    }
  };

  useEffect(() => {
    api.fearlessAttrition().then(setAttrition);
  }, []);

  // Auto-recompute whenever ANY draft input changes (debounced so rapid clicks don't spam)
  useEffect(() => {
    const timer = window.setTimeout(() => {
      runCopilot();
    }, 140);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gameNo, side, targetRole, chokeRole, bluePartial, redPartial, locked, bans]);

  const runBo5Solver = async () => {
    setSolvingBo5(true);
    try {
      const res = await api.fearlessSolve({
        team_a_name: teamAName || "Team A",
        team_b_name: teamBName || "Team B",
        team_a_elo_logit: eloEdge,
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

  const unavailableMap = (excludeChamp?: string): Record<string, string> => {
    const m: Record<string, string> = {};
    locked.forEach((c) => { m[c] = "Locked"; });
    bans.forEach((c) => { m[c] = "Banned"; });
    Object.values(bluePartial).forEach((c) => { if (c) m[c] = "Blue"; });
    Object.values(redPartial).forEach((c) => { if (c) m[c] = "Red"; });
    if (excludeChamp) delete m[excludeChamp];
    return m;
  };

  const expectedLocks = (gameNo - 1) * 10;
  const lockMismatch = (gameNo === 1 && locked.length > 0) || (gameNo > 1 && locked.length > expectedLocks + 10);
  const showDenialCol = chokeRole !== "none" && gameNo < 5;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Fearless Bo5 War Room</h1>
          <p className="page-desc">
            2-ply adversarial minimax Co-Pilot with automatic Game 3–5 Deep-Bag pocket expansion, visible bans &amp; locks, and Bo5 Role-Choke simulation.
          </p>
        </div>
        <div className="chip-row">
          <button className="chip" onClick={loadIvernG4}>Preset: Mock G4 vs Lee Sin</button>
          <button className="chip" onClick={loadGame2Choke}>Preset: G2 Bot-Choke Pinch</button>
          <button className="btn" onClick={() => runCopilot()} disabled={busy}>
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
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span className="badge badge-violet">{locked.length} Locked</span>
            <span className="badge badge-rose">{bans.length} Banned</span>
            <span className={`badge ${deepBag ? "badge-teal" : "badge-blue"}`}>
              {deepBag ? "Deep-Bag Pocket Pool Active" : "Primary Meta Pool"}
              <InfoTip text="In Fearless Games 3–5 (or 20+ locked champions), the solver widens beyond top blind-picks to surface niche counters like Ivern, Karthus, or Zac." />
            </span>
          </div>
        </div>

        {lockMismatch && (
          <div
            style={{
              marginTop: 10,
              padding: "7px 10px",
              borderRadius: 7,
              background: "var(--amber-soft)",
              border: "1px solid rgba(251, 191, 36, 0.35)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 10,
              fontSize: 12,
              flexWrap: "wrap",
            }}
          >
            <span className="warn">
              Game {gameNo} normally starts with {expectedLocks} locked champions ({locked.length} currently locked).
            </span>
            <button
              className="btn-ghost"
              style={{ padding: "3px 9px", fontSize: 11 }}
              onClick={() => setLocked(expectedLocks === 0 ? [] : locked.slice(0, expectedLocks))}
            >
              Trim to {expectedLocks} Locks
            </button>
          </div>
        )}

        {/* Visible Fearless Locks + Active Bans Side-by-Side */}
        <div className="grid-2" style={{ gap: 10, marginTop: 10 }}>
          <div style={{ padding: "8px 10px", background: "var(--bg-elev)", borderRadius: 8, border: "1px solid var(--border)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 6, flexWrap: "wrap" }}>
              <span className="mono violet" style={{ fontSize: 10.5 }}>FEARLESS LOCKED ({locked.length})</span>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <div style={{ width: 132 }}>
                  <ChampionPicker
                    value=""
                    placeholder="+ Add lock…"
                    champions={meta.champions}
                    disabledMap={unavailableMap()}
                    onChange={(ch) => ch && setLocked([...locked, ch])}
                  />
                </div>
                {locked.length > 0 && (
                  <button className="btn-ghost" style={{ padding: "3px 7px", fontSize: 10.5 }} onClick={() => setLocked([])}>
                    Clear
                  </button>
                )}
              </div>
            </div>
            {locked.length > 0 ? (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                {locked.map((ch) => (
                  <span
                    key={ch}
                    title={`Click to unlock ${ch}`}
                    style={{ cursor: "pointer", opacity: 0.82 }}
                    onClick={() => setLocked(locked.filter((x) => x !== ch))}
                  >
                    <ChampIcon name={ch} size={22} borderColor="rgba(167, 139, 250, 0.5)" />
                  </span>
                ))}
              </div>
            ) : (
              <div style={{ fontSize: 11.5, color: "var(--text-dim)" }}>No champions locked from earlier games.</div>
            )}
          </div>

          <div style={{ padding: "8px 10px", background: "var(--bg-elev)", borderRadius: 8, border: "1px solid var(--border)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 6, flexWrap: "wrap" }}>
              <span className="mono neg" style={{ fontSize: 10.5 }}>ACTIVE GAME BANS ({bans.length}/10)</span>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                {bans.length < 10 && (
                  <div style={{ width: 132 }}>
                    <ChampionPicker
                      value=""
                      placeholder="+ Add ban…"
                      champions={meta.champions}
                      disabledMap={unavailableMap()}
                      onChange={(ch) => ch && bans.length < 10 && setBans([...bans, ch])}
                    />
                  </div>
                )}
                {bans.length > 0 && (
                  <button className="btn-ghost" style={{ padding: "3px 7px", fontSize: 10.5 }} onClick={() => setBans([])}>
                    Clear
                  </button>
                )}
              </div>
            </div>
            {bans.length > 0 ? (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                {bans.map((ch) => (
                  <span
                    key={ch}
                    title={`Click to unban ${ch}`}
                    style={{ cursor: "pointer", opacity: 0.86 }}
                    onClick={() => setBans(bans.filter((x) => x !== ch))}
                  >
                    <ChampIcon name={ch} size={22} borderColor="rgba(251, 113, 133, 0.65)" />
                  </span>
                ))}
              </div>
            ) : (
              <div style={{ fontSize: 11.5, color: "var(--text-dim)" }}>No active bans in this game.</div>
            )}
          </div>
        </div>

        {/* Partial Draft Board with Searchable ChampionPickers */}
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
                <ChampionPicker
                  value={bluePartial[r] ?? ""}
                  placeholder={`— Open (${labelRole(r)}) —`}
                  champions={meta.champions}
                  rolePool={meta.deep_role_pools?.[r] ?? meta.role_pools?.[r]}
                  disabledMap={unavailableMap(bluePartial[r])}
                  allowClear
                  onChange={(val) => {
                    const next = { ...bluePartial };
                    if (val) next[r] = val;
                    else delete next[r];
                    setBluePartial(next);
                  }}
                />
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
                <ChampionPicker
                  value={redPartial[r] ?? ""}
                  placeholder={`— Open (${labelRole(r)}) —`}
                  champions={meta.champions}
                  rolePool={meta.deep_role_pools?.[r] ?? meta.role_pools?.[r]}
                  disabledMap={unavailableMap(redPartial[r])}
                  allowClear
                  onChange={(val) => {
                    const next = { ...redPartial };
                    if (val) next[r] = val;
                    else delete next[r];
                    setRedPartial(next);
                  }}
                />
              </div>
            ))}
          </div>
        </div>
      </div>

      {err && <div className="card neg">{err}</div>}

      {/* Recommendations + Phase-2 Bans */}
      <div className="grid-asymmetric">
        <div className="card">
          <div className="card-title">
            <span>Recommended {side === "blue" ? "Blue" : "Red"} {labelRole(targetRole)} Picks</span>
            <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
              {busy ? "Updating…" : "Click a row to lock into board"}
            </span>
          </div>
          {showDenialCol && chokeRole !== targetRole && (
            <div className="card-sub" style={{ marginBottom: 8 }}>
              Choke Strategy is set to <strong>{labelRole(chokeRole)}</strong> — Pool Denial bonus applies when Pick Role matches {labelRole(chokeRole)} (currently +0.0pp for {labelRole(targetRole)}).
            </div>
          )}
          <div className="table-wrap" style={{ opacity: busy ? 0.55 : 1, transition: "opacity 0.12s ease" }}>
            {sideBoardFull ? (
              <div className="loading">
                {side === "blue" ? "Blue" : "Red"} board is full (5/5 locked) — open a slot above to run Co-Pilot recommendations.
              </div>
            ) : (
            <table className="compact-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Champion</th>
                  <th>
                    Total Odds
                    <InfoTip text="Combined Draft Odds + Item Synergy + Pool Denial (ranking metric)." />
                  </th>
                  <th>
                    Draft Odds
                    <InfoTip text="Adversarial minimax win probability assuming the opponent takes their strongest counter-reply." />
                  </th>
                  <th>
                    Items
                    <InfoTip text="Extra win probability unlocked from 10-champion optimal item builds (e.g. Ivern cheap enchanter economy)." />
                  </th>
                  {showDenialCol && (
                    <th>
                      Denial
                      <InfoTip text="Cross-game Fearless series value from locking out a scarce meta champion. Non-zero when Pick Role matches Choke Strategy." />
                    </th>
                  )}
                  <th>25m Par</th>
                  <th>Prescribed Items</th>
                </tr>
              </thead>
              <tbody>
                {recs.map((r, idx) => {
                  const alreadyPicked =
                    Object.values(bluePartial).includes(r.champion) ||
                    Object.values(redPartial).includes(r.champion);
                  const isBlocked = busy || alreadyPicked || locked.includes(r.champion) || bans.includes(r.champion);
                  return (
                    <tr
                      key={r.champion}
                      className={isBlocked ? "" : "clickable"}
                      style={{ opacity: isBlocked ? 0.48 : 1 }}
                      onClick={() => {
                        if (isBlocked) return;
                        setBusy(true);
                        setRecs([]);
                        const nextBoard = { ...activeBoard, [targetRole]: r.champion };
                        if (side === "blue") setBluePartial(nextBoard);
                        else setRedPartial(nextBoard);
                        const nextOpen = ROLES.find((roleKey) => !nextBoard[roleKey]);
                        if (nextOpen) setTargetRole(nextOpen);
                      }}
                    >
                      <td className="mono" style={{ color: idx === 0 ? "var(--teal)" : "var(--text-dim)" }}>#{idx + 1}</td>
                      <td style={{ fontWeight: 600 }}>
                        <ChampChip name={r.champion} size={22} />
                      </td>
                      <td className="mono" style={{ fontWeight: 700, color: idx === 0 ? "var(--teal)" : "var(--text)" }}>
                        {(r.series_adjusted_win_pct ?? r.closed_loop_win_pct ?? r.minimax_win_pct).toFixed(1)}%
                      </td>
                      <td className="mono">{r.minimax_win_pct?.toFixed(1)}%</td>
                      <td className={`mono ${(r.item_unlock_pp ?? 0) >= 0 ? "pos" : "neg"}`}>
                        {r.item_unlock_pp !== undefined ? `${r.item_unlock_pp >= 0 ? "+" : ""}${r.item_unlock_pp.toFixed(1)}pp` : "—"}
                      </td>
                      {showDenialCol && (
                        <td className={`mono ${(r.fearless_denial_pp ?? 0) > 0 ? "violet" : ""}`} style={{ color: (r.fearless_denial_pp ?? 0) > 0 ? undefined : "var(--text-dim)" }}>
                          +{(r.fearless_denial_pp ?? 0).toFixed(1)}pp
                        </td>
                      )}
                      <td className="mono" style={{ color: "var(--amber)" }}>
                        {r.par_25m_gold >= 0 ? "+" : ""}{Math.round(r.par_25m_gold)}g
                      </td>
                      <td className="prescribed-cell">
                        <div className="prescribed-wrap">
                          {r.prescribed_items
                            ? Object.entries(r.prescribed_items).map(([k, v]) => (
                                <ItemChip key={k} name={String(v)} rolePrefix={k} size={17} />
                              ))
                            : "—"}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card-title">Phase-2 Ban Targets</div>
          <div className="card-sub">Ranked by minimax damage inflicted + Fearless choke bonus (click to add ban)</div>
          {banRecs.length === 0 ? (
            <div className="loading">All opponent roles are locked — open a Red or Blue slot to see Phase-2 ban targets.</div>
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
                    <tr
                      key={b.ban_champion}
                      className={bans.length >= 10 ? "" : "clickable"}
                      title={bans.length >= 10 ? "Maximum 10 active bans reached" : `Click to add ${b.ban_champion} to Active Bans`}
                      onClick={() => {
                        if (bans.length < 10 && !bans.includes(b.ban_champion)) {
                          setBans([...bans, b.ban_champion]);
                        }
                      }}
                    >
                      <td style={{ fontWeight: 600 }}>
                        <ChampChip name={b.ban_champion} size={22} />
                      </td>
                      <td style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {(b.threat_roles || []).map(formatThreatRole).join(", ")}
                      </td>
                      <td className="mono pos">+{Number(b.ban_value_pp).toFixed(1)}pp</td>
                      <td className="mono warn">{Math.round(b.par_damage_gold)}g</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Role Attrition + Bo5 Series Strategy Simulator */}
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
            <span>Bo5 Series Strategy Simulator (Monte Carlo + DP)</span>
            <button className="btn-ghost" onClick={runBo5Solver} disabled={solvingBo5}>
              {solvingBo5 ? "Simulating…" : "Simulate Bo5 (24 Rollouts)"}
            </button>
          </div>
          <div className="card-sub">
            24 Monte Carlo draft rollouts across 0 → 40 Fearless lockouts folded via exact (wins A, wins B) Bo5 DP. Independent of the single-game board above.
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginBottom: 10 }}>
            <input
              type="text"
              value={teamAName}
              onChange={(e) => setTeamAName(e.target.value)}
              placeholder="Team A"
              style={{ width: 110, padding: "4px 8px", fontSize: 12 }}
            />
            <span className="mono" style={{ color: "var(--text-dim)", fontSize: 11 }}>vs</span>
            <input
              type="text"
              value={teamBName}
              onChange={(e) => setTeamBName(e.target.value)}
              placeholder="Team B"
              style={{ width: 110, padding: "4px 8px", fontSize: 12 }}
            />
            <select value={eloEdge} onChange={(e) => setEloEdge(Number(e.target.value))} style={{ padding: "4px 8px", fontSize: 12 }}>
              <option value={0}>Even Skill (50/50)</option>
              <option value={0.2}>{teamAName || "Team A"} +5% Favorite</option>
              <option value={0.4}>{teamAName || "Team A"} +10% Favorite</option>
              <option value={-0.2}>{teamBName || "Team B"} +5% Favorite</option>
              <option value={-0.4}>{teamBName || "Team B"} +10% Favorite</option>
            </select>
          </div>
          {bo5Sim ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>{teamAName || "Team A"} Strategy</th>
                    <th>Bo5 Win %</th>
                    <th>Δ vs Greedy</th>
                    <th>G1 / G3 / G5</th>
                  </tr>
                </thead>
                <tbody>
                  {bo5Sim.all_strategies
                    .filter((s: any) => s.strategy_a !== "save_ace" || Math.abs(s.delta_vs_greedy_pp) >= 0.05)
                    .map((s: any) => (
                      <tr key={s.strategy_a}>
                        <td style={{ fontWeight: 600 }}>{labelStrategy(s.strategy_a)}</td>
                        <td className="mono">{s.bo5_series_win_pct.toFixed(1)}%</td>
                        <td className={`mono ${s.delta_vs_greedy_pp >= 0 ? "pos" : "neg"}`}>
                          {s.delta_vs_greedy_pp >= 0 ? "+" : ""}{s.delta_vs_greedy_pp.toFixed(1)}pp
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
            <div className="loading">Click "Simulate Bo5 (24 Rollouts)" to compare role-pinch strategies across a full 5-game series.</div>
          )}
        </div>
      </div>
    </>
  );
}
