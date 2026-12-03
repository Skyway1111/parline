import { useEffect, useMemo, useRef, useState } from "react";
import { api, BoardAnalysis, BoardEngineLine, MetaPayload } from "../api";
import type { BoardHandoff } from "./ProGamesView";
import { ChampChip, ChampIcon, InfoTip, labelRole, labelUnit } from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;

interface DraftMove {
  side: "blue" | "red";
  kind: "ban" | "pick";
  champion: string;
  role: string;
  label: string;
}

const FULL_ORDER: Array<{ side: "blue" | "red"; kind: "ban" | "pick"; label: string }> = [
  { side: "blue", kind: "ban", label: "BB1" },
  { side: "red", kind: "ban", label: "RB1" },
  { side: "blue", kind: "ban", label: "BB2" },
  { side: "red", kind: "ban", label: "RB2" },
  { side: "blue", kind: "ban", label: "BB3" },
  { side: "red", kind: "ban", label: "RB3" },
  { side: "blue", kind: "pick", label: "B1" },
  { side: "red", kind: "pick", label: "R1" },
  { side: "red", kind: "pick", label: "R2" },
  { side: "blue", kind: "pick", label: "B2" },
  { side: "blue", kind: "pick", label: "B3" },
  { side: "red", kind: "pick", label: "R3" },
  { side: "red", kind: "ban", label: "RB4" },
  { side: "blue", kind: "ban", label: "BB4" },
  { side: "red", kind: "ban", label: "RB5" },
  { side: "blue", kind: "ban", label: "BB5" },
  { side: "red", kind: "pick", label: "R4" },
  { side: "blue", kind: "pick", label: "B4" },
  { side: "blue", kind: "pick", label: "B5" },
  { side: "red", kind: "pick", label: "R5" },
];

const PICKS_ONLY_ORDER = FULL_ORDER.filter((x) => x.kind === "pick");

function fmtGold(v: number): string {
  const r = Math.round(v);
  return `${r > 0 ? "+" : ""}${r.toLocaleString()}g`;
}

function fmtGoldK(v: number): string {
  if (Math.abs(v) >= 1000) return `${v > 0 ? "+" : ""}${(v / 1000).toFixed(1)}k`;
  return `${v > 0 ? "+" : ""}${Math.round(v)}g`;
}

// Phase-2 Endgame preset so users land on a juicy, immediately playable board
const DEFAULT_ENDGAME_MOVES: DraftMove[] = [
  { side: "blue", kind: "ban", champion: "Nocturne", role: "", label: "BB1" },
  { side: "red", kind: "ban", champion: "Azir", role: "", label: "RB1" },
  { side: "blue", kind: "ban", champion: "Kalista", role: "", label: "BB2" },
  { side: "red", kind: "ban", champion: "Ornn", role: "", label: "RB2" },
  { side: "blue", kind: "ban", champion: "Xayah", role: "", label: "BB3" },
  { side: "red", kind: "ban", champion: "Lulu", role: "", label: "RB3" },
  { side: "blue", kind: "pick", champion: "Vi", role: "jng", label: "B1" },
  { side: "red", kind: "pick", champion: "Corki", role: "bot", label: "R1" },
  { side: "red", kind: "pick", champion: "Rell", role: "sup", label: "R2" },
  { side: "blue", kind: "pick", champion: "Orianna", role: "mid", label: "B2" },
  { side: "blue", kind: "pick", champion: "Jinx", role: "bot", label: "B3" },
  { side: "red", kind: "pick", champion: "Lee Sin", role: "jng", label: "R3" },
  { side: "red", kind: "ban", champion: "Rumble", role: "", label: "RB4" },
  { side: "blue", kind: "ban", champion: "Akali", role: "", label: "BB4" },
  { side: "red", kind: "ban", champion: "Milio", role: "", label: "RB5" },
  { side: "blue", kind: "ban", champion: "Twisted Fate", role: "", label: "BB5" },
  { side: "red", kind: "pick", champion: "Jayce", role: "top", label: "R4" },
];

export function DraftBoardView({
  meta,
  handoff,
  onClearHandoff,
  onInspectChampion,
}: {
  meta: MetaPayload;
  handoff?: BoardHandoff | null;
  onClearHandoff?: () => void;
  onInspectChampion: (champ: string, role?: string) => void;
}) {
  const [title, setTitle] = useState("Phase-2 Endgame Sandbox (B4/B5 → R5)");
  const [blueTeam, setBlueTeam] = useState("Blue Side");
  const [redTeam, setRedTeam] = useState("Red Side");
  const [picksOnly, setPicksOnly] = useState(false);
  const [history, setHistory] = useState<DraftMove[]>(DEFAULT_ENDGAME_MOVES);
  const [cursor, setCursor] = useState<number>(DEFAULT_ENDGAME_MOVES.length);
  const [fearless, setFearless] = useState<string[]>([]);
  const [showFearless, setShowFearless] = useState(false);
  const [fearlessQ, setFearlessQ] = useState("");

  // Engine controls
  const [roleFilter, setRoleFilter] = useState<string | null>(null);
  const [depth, setDepth] = useState<number>(3);
  const [pickRole, setPickRole] = useState<string>("top");
  const [pickerQ, setPickerQ] = useState("");

  const [analysis, setAnalysis] = useState<BoardAnalysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const seqRef = useRef(0);

  // Load pro game handoff if triggered from ProGamesView
  useEffect(() => {
    if (!handoff) return;
    const blueRoleOf: Record<string, string> = {};
    const redRoleOf: Record<string, string> = {};
    ROLES.forEach((r, idx) => {
      if (handoff.blueChamps[idx]) blueRoleOf[handoff.blueChamps[idx]] = r;
      if (handoff.redChamps[idx]) redRoleOf[handoff.redChamps[idx]] = r;
    });

    let bb = 0, rb = 0, bp = 0, rp = 0;
    const parsed: DraftMove[] = [];
    for (const act of handoff.actions) {
      const [, side, kind, ch, rawRole] = act;
      if (!ch) continue;
      let lbl = "";
      if (kind === "ban") {
        lbl = side === "blue" ? `BB${++bb}` : `RB${++rb}`;
      } else {
        lbl = side === "blue" ? `B${++bp}` : `R${++rp}`;
      }
      const role =
        kind === "pick"
          ? (ROLES as readonly string[]).includes(rawRole)
            ? rawRole
            : side === "blue"
            ? blueRoleOf[ch] ?? ""
            : redRoleOf[ch] ?? ""
          : "";
      parsed.push({ side, kind, champion: ch, role, label: lbl });
    }

    if (parsed.length > 0) {
      setPicksOnly(false);
      setTitle(handoff.title);
      setBlueTeam(handoff.blueTeam || "Blue Side");
      setRedTeam(handoff.redTeam || "Red Side");
      setHistory(parsed);
      const targetCursor =
        handoff.jumpToPly != null ? Math.max(0, Math.min(parsed.length, handoff.jumpToPly)) : parsed.length;
      setCursor(targetCursor);
      setRoleFilter(null);
    }
    onClearHandoff?.();
  }, [handoff, onClearHandoff]);

  // Derive current board state from history[0..cursor]
  const boardState = useMemo(() => {
    const active = history.slice(0, cursor);
    const blue: Record<string, string> = {};
    const red: Record<string, string> = {};
    const blueBans: string[] = [];
    const redBans: string[] = [];
    for (const m of active) {
      if (m.kind === "ban") {
        if (m.side === "blue") blueBans.push(m.champion);
        else redBans.push(m.champion);
      } else if (m.role) {
        if (m.side === "blue") blue[m.role] = m.champion;
        else red[m.role] = m.champion;
      }
    }
    const order = picksOnly ? PICKS_ONLY_ORDER : FULL_ORDER;
    const nextTurn = cursor < order.length ? order[cursor] : null;
    const isComplete = Object.keys(blue).length === 5 && Object.keys(red).length === 5;
    const openBlue = ROLES.filter((r) => !blue[r]);
    const openRed = ROLES.filter((r) => !red[r]);
    const unavailable = new Set([
      ...Object.values(blue),
      ...Object.values(red),
      ...blueBans,
      ...redBans,
      ...fearless,
    ]);
    return { blue, red, blueBans, redBans, nextTurn, isComplete, openBlue, openRed, unavailable, order };
  }, [history, cursor, picksOnly, fearless]);

  // Keep pickRole aligned with an open role for the side to move
  useEffect(() => {
    const nt = boardState.nextTurn;
    if (!nt || nt.kind !== "pick") return;
    const open = nt.side === "blue" ? boardState.openBlue : boardState.openRed;
    if (open.length > 0 && !open.includes(pickRole as any)) {
      setPickRole(open[0]);
    }
  }, [boardState.nextTurn, boardState.openBlue, boardState.openRed, pickRole]);

  // Trigger live Multi-PV engine analysis whenever board state / filters / depth change
  useEffect(() => {
    const seq = ++seqRef.current;
    setBusy(true);
    setErr(null);
    const nt = boardState.nextTurn;
    const reqSide = nt ? nt.side : "blue";
    const reqKind = nt ? nt.kind : "pick";

    api
      .analyzeBoard({
        blue: boardState.blue,
        red: boardState.red,
        bans: [...boardState.blueBans, ...boardState.redBans],
        fearless_locked: fearless,
        side_to_move: reqSide,
        action_kind: reqKind,
        role_filter: roleFilter,
        top_k: 5,
        depth,
      })
      .then((res) => {
        if (seq === seqRef.current) setAnalysis(res);
      })
      .catch((e) => {
        if (seq === seqRef.current) setErr(String(e));
      })
      .finally(() => {
        if (seq === seqRef.current) setBusy(false);
      });
  }, [boardState, fearless, roleFilter, depth]);

  const playMove = (champion: string, explicitRole?: string) => {
    if (boardState.unavailable.has(champion)) return;
    const nt = boardState.nextTurn;
    if (!nt) return;
    let role = "";
    if (nt.kind === "pick") {
      const open = nt.side === "blue" ? boardState.openBlue : boardState.openRed;
      role = explicitRole && open.includes(explicitRole as any) ? explicitRole : open.includes(pickRole as any) ? pickRole : open[0] || "";
      if (!role) return;
    }
    const move: DraftMove = {
      side: nt.side,
      kind: nt.kind,
      champion,
      role,
      label: nt.label,
    };
    const nextHist = [...history.slice(0, cursor), move];
    setHistory(nextHist);
    setCursor(nextHist.length);
    setPickerQ("");
  };

  const playLine = (line: BoardEngineLine) => {
    const nextHist = [...history.slice(0, cursor)];
    const order = boardState.order;
    let curIdx = cursor;
    for (const mv of line.pv) {
      // Advance past ban plies only if playing a pick PV, or stop when next turn doesn't match
      while (curIdx < order.length && order[curIdx].kind !== mv.kind) {
        break;
      }
      if (curIdx >= order.length) break;
      const slot = order[curIdx];
      if (slot.side !== mv.side || slot.kind !== mv.kind) break;
      nextHist.push({
        side: mv.side,
        kind: mv.kind,
        champion: mv.champion,
        role: mv.kind === "pick" ? mv.role : "",
        label: slot.label,
      });
      curIdx += 1;
    }
    setHistory(nextHist);
    setCursor(nextHist.length);
  };

  const resetBoard = (onlyPicks: boolean) => {
    setPicksOnly(onlyPicks);
    setHistory([]);
    setCursor(0);
    setTitle(onlyPicks ? "Fresh 10-Pick Sandbox" : "Fresh 20-Ply Pro Draft");
    setBlueTeam("Blue Side");
    setRedTeam("Red Side");
    setRoleFilter(null);
  };

  const loadEndgamePreset = () => {
    setPicksOnly(false);
    setHistory(DEFAULT_ENDGAME_MOVES);
    setCursor(DEFAULT_ENDGAME_MOVES.length);
    setTitle("Phase-2 Endgame Sandbox (B4/B5 → R5)");
    setBlueTeam("Blue Side");
    setRedTeam("Red Side");
    setRoleFilter(null);
  };

  // Candidate champions shown in the quick picker
  const pickerPool = useMemo(() => {
    const ql = pickerQ.trim().toLowerCase();
    if (ql) {
      return meta.champions
        .filter((c) => !boardState.unavailable.has(c) && c.toLowerCase().includes(ql))
        .slice(0, 24);
    }
    const nt = boardState.nextTurn;
    if (nt && nt.kind === "pick") {
      const pool = meta.deep_role_pools[pickRole] ?? meta.role_pools[pickRole] ?? meta.champions;
      return pool.filter((c) => !boardState.unavailable.has(c)).slice(0, 24);
    }
    // For bans, show top meta picks across all open enemy roles
    const opp = nt?.side === "blue" ? "red" : "blue";
    const oppOpen = opp === "blue" ? boardState.openBlue : boardState.openRed;
    const merged: string[] = [];
    for (const r of oppOpen) {
      for (const c of (meta.role_pools[r] ?? []).slice(0, 8)) {
        if (!boardState.unavailable.has(c) && !merged.includes(c)) merged.push(c);
      }
    }
    return merged.slice(0, 24);
  }, [pickerQ, meta, boardState, pickRole]);

  const evalBlue = analysis?.eval.blue_win_pct ?? 50.0;
  // Map 35%..65% smoothly onto 10%..90% eval bar height so subtle pro draft edges read vividly
  const evalBarPct = Math.max(8, Math.min(92, 50 + (evalBlue - 50) * 3.0));
  const nt = boardState.nextTurn;
  const openRolesForSide = nt ? (nt.side === "blue" ? boardState.openBlue : boardState.openRed) : [];
  const proj = analysis?.projection ?? null;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Draft Analysis Board</h1>
          <p className="page-desc">
            {title} — Step through any ply, branch alternate lines, and inspect Multi-PV v2 Physics continuations.
          </p>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <button className="btn-ghost" onClick={() => resetBoard(false)}>New 20-Ply</button>
          <button className="btn-ghost" onClick={() => resetBoard(true)}>New 10-Pick</button>
          <button className="btn-ghost" onClick={loadEndgamePreset}>Phase-2 Endgame</button>
          <button
            className={`chip ${showFearless || fearless.length > 0 ? "active" : ""}`}
            onClick={() => setShowFearless((v) => !v)}
          >
            Fearless Locks ({fearless.length})
          </button>
        </div>
      </div>

      {/* Optional Fearless Lockout Drawer */}
      {showFearless && (
        <div className="card" style={{ padding: "12px 14px" }}>
          <div className="card-title">
            <span>Fearless Bo5 Lockouts ({fearless.length} champions removed from pool)</span>
            {fearless.length > 0 && (
              <button className="btn-ghost" style={{ fontSize: 11, padding: "3px 8px" }} onClick={() => setFearless([])}>
                Clear All
              </button>
            )}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginTop: 6 }}>
            <input
              type="text"
              placeholder="Add Fearless locked champion…"
              value={fearlessQ}
              onChange={(e) => setFearlessQ(e.target.value)}
              style={{ width: 220 }}
            />
            {fearlessQ.trim() && (
              <div className="chip-row">
                {meta.champions
                  .filter((c) => !fearless.includes(c) && c.toLowerCase().includes(fearlessQ.toLowerCase()))
                  .slice(0, 6)
                  .map((c) => (
                    <button
                      key={c}
                      className="chip"
                      onClick={() => {
                        setFearless((prev) => [...prev, c]);
                        setFearlessQ("");
                      }}
                    >
                      + {c}
                    </button>
                  ))}
              </div>
            )}
          </div>
          {fearless.length > 0 && (
            <div className="chip-row" style={{ marginTop: 8 }}>
              {fearless.map((c) => (
                <button
                  key={c}
                  className="chip"
                  style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 11 }}
                  onClick={() => setFearless((prev) => prev.filter((x) => x !== c))}
                >
                  <ChampIcon name={c} size={15} />
                  {c} ✕
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Move History Navigation Ribbon */}
      <div className="card" style={{ padding: "8px 12px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ display: "flex", gap: 4, flexShrink: 0 }}>
            <button className="btn-ghost icon-step-btn" disabled={cursor === 0} onClick={() => setCursor(0)} title="Start">
              |&lt;
            </button>
            <button className="btn-ghost icon-step-btn" disabled={cursor === 0} onClick={() => setCursor(cursor - 1)} title="Previous ply">
              &lt;
            </button>
            <button className="btn-ghost icon-step-btn" disabled={cursor >= history.length} onClick={() => setCursor(cursor + 1)} title="Next ply">
              &gt;
            </button>
            <button className="btn-ghost icon-step-btn" disabled={cursor >= history.length} onClick={() => setCursor(history.length)} title="Latest">
              &gt;|
            </button>
          </div>
          <div className="ply-ribbon" style={{ flex: 1 }}>
            <button className={`ply-pill ${cursor === 0 ? "current" : ""}`} onClick={() => setCursor(0)}>
              Start
            </button>
            {history.map((m, idx) => (
              <button
                key={`${m.label}-${idx}-${m.champion}`}
                className={`ply-pill ${cursor === idx + 1 ? "current" : ""} ${idx + 1 > cursor ? "future" : ""}`}
                onClick={() => setCursor(idx + 1)}
              >
                <span style={{ color: m.side === "blue" ? "var(--blue)" : "var(--rose)", fontWeight: 700 }}>{m.label}</span>
                <span>{m.kind === "ban" ? `✕${m.champion}` : m.champion}</span>
              </button>
            ))}
          </div>
        </div>
      </div>

      {err && <div className="card neg">{err}</div>}

      {/* MAIN 3-COLUMN CHESS ANALYSIS SHELL */}
      <div className="chess-shell">
        {/* 1. VERTICAL EVAL BAR */}
        <div className="eval-bar-wrap" title={`v2 Physics Eval: Blue ${evalBlue.toFixed(1)}% / Red ${(100 - evalBlue).toFixed(1)}%`}>
          <div className="eval-bar-lbl" style={{ top: 8, color: "var(--rose)" }}>
            {(100 - evalBlue).toFixed(0)}
          </div>
          <div className="eval-bar-blue" style={{ height: `${evalBarPct}%` }} />
          <div className="eval-bar-mid" />
          <div className="eval-bar-lbl" style={{ bottom: 8, color: "#fff" }}>
            {evalBlue.toFixed(0)}
          </div>
        </div>

        {/* 2. CENTER INTERACTIVE DRAFT BOARD */}
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {/* Turn Banner */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 10,
              flexWrap: "wrap",
              padding: "8px 11px",
              borderRadius: 8,
              background: "var(--bg-elev)",
              border: `1px solid ${
                !nt ? "var(--teal)" : nt.side === "blue" ? "rgba(56, 189, 248, 0.45)" : "rgba(251, 113, 133, 0.45)"
              }`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span
                className={`badge ${!nt ? "badge-teal" : nt.side === "blue" ? "badge-blue" : "badge-rose"}`}
                style={{ fontWeight: 700 }}
              >
                {!nt ? "DRAFT COMPLETE" : `${nt.label} · ${nt.side.toUpperCase()} ${nt.kind.toUpperCase()}`}
              </span>
              <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                Ply {cursor} / {boardState.order.length}
              </span>
            </div>
            <div className="mono" style={{ fontSize: 12, fontWeight: 700 }}>
              <span style={{ color: evalBlue >= 50 ? "var(--blue)" : "var(--rose)" }}>
                {evalBlue >= 50 ? `Blue ${evalBlue.toFixed(1)}%` : `Red ${(100 - evalBlue).toFixed(1)}%`}
              </span>
              {analysis && (
                <span style={{ color: "var(--text-muted)", fontWeight: 500, marginLeft: 8 }}>
                  Par35: {fmtGoldK(analysis.eval.par35)}
                </span>
              )}
            </div>
          </div>

          {/* Blue vs Red Draft Columns */}
          <div className="board-sides">
            {(["blue", "red"] as const).map((side) => {
              const picks = side === "blue" ? boardState.blue : boardState.red;
              const bans = side === "blue" ? boardState.blueBans : boardState.redBans;
              const isTurn = nt?.side === side;
              const teamName = side === "blue" ? blueTeam : redTeam;
              return (
                <div key={side} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong style={{ color: side === "blue" ? "var(--blue)" : "var(--rose)", fontSize: 13 }}>
                      {teamName}
                    </strong>
                    {!picksOnly && (
                      <div className="ban-strip">
                        {[0, 1, 2, 3, 4].map((bi) => {
                          const ch = bans[bi];
                          const isActiveBan = isTurn && nt?.kind === "ban" && bi === bans.length;
                          return (
                            <div
                              key={bi}
                              className={`ban-box ${ch ? "filled" : ""} ${isActiveBan ? "active-ban" : ""}`}
                              title={ch ? `Banned: ${ch}` : "Open ban slot"}
                            >
                              {ch ? <ChampIcon name={ch} size={26} /> : <span className="mono" style={{ fontSize: 9, color: "var(--text-dim)" }}>B</span>}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {ROLES.map((r) => {
                    const ch = picks[r];
                    const isActiveSlot = isTurn && nt?.kind === "pick" && !ch && pickRole === r;
                    return (
                      <div
                        key={r}
                        className={`slot-card ${isActiveSlot ? (side === "blue" ? "active-blue" : "active-red") : ""}`}
                        onClick={() => {
                          if (ch) {
                            onInspectChampion(ch, r);
                          } else if (isTurn && nt?.kind === "pick") {
                            setPickRole(r);
                          }
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                          <span className="mono" style={{ fontSize: 10, color: "var(--text-dim)", width: 28, textTransform: "uppercase" }}>
                            {r}
                          </span>
                          {ch ? (
                            <ChampChip name={ch} side={side} size={24} />
                          ) : (
                            <span style={{ fontSize: 12, color: isActiveSlot ? "var(--text)" : "var(--text-dim)" }}>
                              {isActiveSlot ? `Picking ${labelRole(r)}…` : "Open"}
                            </span>
                          )}
                        </div>
                        {!ch && isTurn && nt?.kind === "pick" && (
                          <span className="mono" style={{ fontSize: 10, color: isActiveSlot ? "var(--teal)" : "var(--text-dim)" }}>
                            {isActiveSlot ? "ACTIVE" : "Select"}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              );
            })}
          </div>

          {/* Interactive Move Picker for Current Ply */}
          {nt && (
            <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                  <span style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)" }}>
                    {nt.kind === "ban" ? `Choose ${nt.side.toUpperCase()} Ban:` : `Play ${nt.side.toUpperCase()} Pick as:`}
                  </span>
                  {nt.kind === "pick" &&
                    openRolesForSide.map((r) => (
                      <button
                        key={r}
                        className={`chip ${pickRole === r ? "active" : ""}`}
                        style={{ fontSize: 11, padding: "2px 8px" }}
                        onClick={() => setPickRole(r)}
                      >
                        {labelRole(r)}
                      </button>
                    ))}
                </div>
                <input
                  type="text"
                  placeholder="Search 173 champions…"
                  value={pickerQ}
                  onChange={(e) => setPickerQ(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && pickerPool.length > 0) {
                      e.preventDefault();
                      playMove(pickerPool[0]);
                    }
                  }}
                  style={{ width: 175 }}
                />
              </div>

              <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                {pickerPool.map((c) => (
                  <button
                    key={c}
                    className="chip"
                    style={{ display: "inline-flex", alignItems: "center", gap: 5, padding: "3px 8px 3px 4px", fontSize: 11.5 }}
                    onClick={() => playMove(c)}
                  >
                    <ChampIcon name={c} size={18} />
                    {c}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* 3. RIGHT MULTI-PV ENGINE LINES PANEL */}
        <div className="card chess-engine-col" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="card-title">
            <span>
              Engine Lines (Multi-PV)
              <InfoTip text="Vectorized adversarial lookahead over PurePhysicsEngine v2. Shows Top-5 moves and optimal remaining continuations for the side to move." />
            </span>
            <span className="mono" style={{ fontSize: 10.5, color: busy ? "var(--amber)" : "var(--teal)" }}>
              {busy ? "Computing…" : `Depth ${depth}-ply`}
            </span>
          </div>

          {/* Engine KPI Strip */}
          {analysis && (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: 6 }}>
              <div className="mini-kpi" style={{ padding: "6px 8px" }}>
                <div className="mini-kpi-lbl">Even 35m</div>
                <div className="mini-kpi-val" style={{ fontSize: 13.5, color: analysis.eval.even35 >= 50 ? "var(--blue)" : "var(--rose)" }}>
                  {analysis.eval.even35.toFixed(1)}% B
                </div>
              </div>
              <div className="mini-kpi" style={{ padding: "6px 8px" }}>
                <div className="mini-kpi-lbl">35m Par</div>
                <div className="mini-kpi-val" style={{ fontSize: 13.5, color: analysis.eval.par35 <= 0 ? "var(--blue)" : "var(--rose)" }}>
                  {fmtGoldK(analysis.eval.par35)}
                </div>
              </div>
              <div className="mini-kpi" style={{ padding: "6px 8px" }}>
                <div className="mini-kpi-lbl">Exp GD@15</div>
                <div className="mini-kpi-val" style={{ fontSize: 13.5, color: analysis.eval.exp_gd15 >= 0 ? "var(--blue)" : "var(--rose)" }}>
                  {fmtGold(analysis.eval.exp_gd15)}
                </div>
              </div>
            </div>
          )}

          {/* Role Filter + Depth Controls */}
          {!boardState.isComplete && (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <div className="chip-row">
                <button
                  className={`chip ${roleFilter === null ? "active" : ""}`}
                  style={{ fontSize: 10.5, padding: "2px 7px" }}
                  onClick={() => setRoleFilter(null)}
                >
                  All Open
                </button>
                {(nt?.kind === "ban" ? (nt.side === "blue" ? boardState.openRed : boardState.openBlue) : openRolesForSide).map((r) => (
                  <button
                    key={r}
                    className={`chip ${roleFilter === r ? "active" : ""}`}
                    style={{ fontSize: 10.5, padding: "2px 7px" }}
                    onClick={() => setRoleFilter(r)}
                  >
                    {labelRole(r)}
                  </button>
                ))}
              </div>
              <select value={depth} onChange={(e) => setDepth(Number(e.target.value))} style={{ fontSize: 11, padding: "3px 6px" }}>
                <option value={2}>2-ply</option>
                <option value={3}>3-ply</option>
                <option value={4}>4-ply</option>
              </select>
            </div>
          )}

          {/* Multi-PV Cards */}
          {boardState.isComplete ? (
            <div style={{ padding: 14, borderRadius: 8, background: "var(--bg-elev)", border: "1px solid var(--border)", fontSize: 12.5, color: "var(--text-muted)" }}>
              All 10 champions are locked. Click any earlier ply in the move ribbon above to branch and test alternate picks!
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {(analysis?.lines ?? []).map((ln, idx) => (
                <div key={`${ln.champion}-${ln.role}-${idx}`} className={`pv-line-card ${idx === 0 ? "rank-1" : ""}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                      <span className="mono" style={{ fontSize: 11, color: idx === 0 ? "var(--teal)" : "var(--text-dim)", fontWeight: 700 }}>
                        #{idx + 1}
                      </span>
                      <ChampChip
                        name={ln.champion}
                        side={ln.kind === "pick" ? ln.side : undefined}
                        size={22}
                        onClick={() => onInspectChampion(ln.champion, ln.role)}
                      />
                      <span className="badge badge-blue" style={{ fontSize: 10 }}>
                        {ln.kind === "ban" ? `BAN (${ln.role.toUpperCase()})` : labelRole(ln.role)}
                      </span>
                    </div>

                    <div className="mono" style={{ textAlign: "right", fontSize: 11.5 }}>
                      <strong style={{ color: ln.blue_win_pct >= 50 ? "var(--blue)" : "var(--rose)" }}>
                        {ln.blue_win_pct.toFixed(1)}% B
                      </strong>
                      <span className={ln.delta_pp >= 0 ? "pos" : "neg"} style={{ fontSize: 10.5, marginLeft: 5 }}>
                        ({ln.delta_pp >= 0 ? "+" : ""}{ln.delta_pp.toFixed(1)})
                      </span>
                    </div>
                  </div>

                  {/* Principal Variation Continuation */}
                  <div className="pv-moves-row">
                    {ln.pv.map((mv, mi) => (
                      <span key={`${mv.champion}-${mi}`} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        {mi > 0 && <span style={{ color: "var(--text-dim)" }}>→</span>}
                        <span className={`pv-mv ${mv.side}`}>
                          {mv.kind === "ban" ? "✕" : ""}
                          {mv.champion}
                          <span style={{ opacity: 0.65 }}>{mv.role.toUpperCase()}</span>
                        </span>
                      </span>
                    ))}
                  </div>

                  {/* Tags + Action Buttons */}
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                      {ln.tags.map((t) => (
                        <span key={t} className="driver-chip" style={{ fontSize: 10 }}>{t}</span>
                      ))}
                    </div>
                    <div style={{ display: "flex", gap: 5 }}>
                      <button
                        className="swap-btn"
                        style={{ marginTop: 0 }}
                        onClick={() => playMove(ln.champion, ln.role)}
                      >
                        Play
                      </button>
                      {ln.kind === "pick" && ln.pv.length > 1 && (
                        <button
                          className="btn-ghost"
                          style={{ padding: "2px 7px", fontSize: 10.5 }}
                          onClick={() => playLine(ln)}
                        >
                          Play Line
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* BOTTOM LIVE 5v5 POSITION INSPECTOR */}
      {proj && (
        <div className="grid-2">
          {/* 10m -> 40m Gold-Par & Even-Gold Curve */}
          <div className="card">
            <div className="card-title">
              <span>
                5v5 Scaling Curve &amp; Gold-Par (10m → 40m)
                {proj.is_projected && (
                  <span className="badge badge-violet" style={{ marginLeft: 8, fontSize: 10 }}>
                    Projected along Best Line #1
                  </span>
                )}
              </span>
            </div>
            <div className="card-sub">
              Teal = Blue Even-Gold 5v5 Win% · Amber = Blue Gold-Par (negative = Blue can trail and still win)
            </div>
            <svg viewBox="0 0 540 205" width="100%" height="205">
              {(() => {
                const mins = [10, 15, 20, 25, 30, 35, 40];
                const evs = mins.map((m) => Number(proj.even_gold_win_pct[String(m)] ?? 50));
                const pars = mins.map((m) => Number(proj.gold_par[String(m)] ?? 0));
                const minW = Math.min(40, Math.floor((Math.min(...evs) - 2) / 2) * 2);
                const maxW = Math.max(60, Math.ceil((Math.max(...evs) + 2) / 2) * 2);
                const span = Math.max(12, maxW - minW);
                const xM = (m: number) => 54 + ((m - 10) / 30) * 452;
                const yW = (w: number) => 144 - ((w - minW) / span) * 116;
                const y50 = yW(50);
                return (
                  <>
                    <line x1="48" y1={y50} x2="516" y2={y50} stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                    <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                      <text x="42" y="32">{maxW}%</text>
                      <text x="42" y={y50 + 3}>50%</text>
                      <text x="42" y="148">{minW}%</text>
                    </g>
                    <polyline
                      fill="none"
                      stroke="var(--teal)"
                      strokeWidth="2.5"
                      points={mins.map((m, i) => `${xM(m)},${yW(evs[i])}`).join(" ")}
                    />
                    {mins.map((m, i) => (
                      <g key={m}>
                        <circle cx={xM(m)} cy={yW(evs[i])} r="4" fill="var(--teal)" />
                        <text x={xM(m)} y={Math.max(16, yW(evs[i]) - 9)} textAnchor="middle" fill="var(--teal)" fontSize="9.5" fontWeight="600" fontFamily="var(--font-mono)">
                          {evs[i].toFixed(1)}%
                        </text>
                        <text x={xM(m)} y="164" textAnchor="middle" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)">
                          {m}m
                        </text>
                        <text x={xM(m)} y="182" textAnchor="middle" fill={pars[i] <= 0 ? "var(--blue)" : "var(--rose)"} fontSize="9.5" fontFamily="var(--font-mono)">
                          {fmtGoldK(pars[i])}
                        </text>
                      </g>
                    ))}
                  </>
                );
              })()}
            </svg>
          </div>

          {/* 1v1 Lanes + 2v2/3v3 Skirmishes */}
          <div className="card">
            <div className="card-title">
              <span>Lane Matchups &amp; Skirmish Edges</span>
              <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                Blue {proj.damage_profiles.blue_phys_pct.toFixed(0)}/{proj.damage_profiles.blue_magic_pct.toFixed(0)} · Red {proj.damage_profiles.red_phys_pct.toFixed(0)}/{proj.damage_profiles.red_magic_pct.toFixed(0)} AD/AP
              </span>
            </div>
            <div className="grid-2" style={{ gap: 10, marginTop: 8 }}>
              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Lane</th>
                    <th>Matchup</th>
                    <th>GD@15</th>
                  </tr>
                </thead>
                <tbody>
                  {proj.lane_1v1.map((ln) => (
                    <tr key={ln.role}>
                      <td className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>{ln.role.toUpperCase()}</td>
                      <td style={{ fontSize: 11.5 }}>
                        <span style={{ color: "var(--blue)" }}>{ln.blue}</span>{" "}
                        <span style={{ color: "var(--text-dim)" }}>vs</span>{" "}
                        <span style={{ color: "var(--rose)" }}>{ln.red}</span>
                      </td>
                      <td className="mono" style={{ color: ln.delta_gd15 >= 0 ? "var(--blue)" : "var(--rose)", fontWeight: 600 }}>
                        {fmtGold(ln.delta_gd15)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Unit</th>
                    <th>Blue %</th>
                  </tr>
                </thead>
                <tbody>
                  {proj.unit_skirmishes.map((u) => (
                    <tr key={u.unit}>
                      <td style={{ fontSize: 11.5 }}>{labelUnit(u.unit)}</td>
                      <td className="mono" style={{ color: u.fight_win_pct >= 50 ? "var(--blue)" : "var(--rose)", fontWeight: 600 }}>
                        {u.fight_win_pct.toFixed(1)}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
