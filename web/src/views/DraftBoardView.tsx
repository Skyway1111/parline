import { CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { api, BoardAnalysis, BoardEngineLine, MetaPayload } from "../api";
import type { BoardHandoff } from "./ProGamesView";
import { ChampChip, ChampIcon, fmtGold, fmtGoldK, fmtPP, InfoTip, labelRole, labelUnit, ScalingCurve, Side, SIDE_NAME, sideOf, Stat } from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;

interface DraftMove {
  side: Side;
  kind: "ban" | "pick";
  champion: string;
  role: string;
  label: string;
}

const FULL_ORDER: Array<{ side: Side; kind: "ban" | "pick"; label: string }> = [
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

const ENDGAME_TITLE = "Endgame preset: Blue's last two picks, then Red's";
const STEP_ICONS: Array<[string, string]> = [
  ["First move", "M10 3L5 7l5 4M3.5 3v8"],
  ["Previous move", "M9 3L4 7l5 4"],
  ["Next move", "M5 3l5 4-5 4"],
  ["Latest move", "M4 3l5 4-5 4M10.5 3v8"],
];
const edge = (blueWp: number) => `${SIDE_NAME[sideOf(blueWp, 50)]} ${Math.max(blueWp, 100 - blueWp).toFixed(1)}%`;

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
  active,
  handoff,
  onClearHandoff,
  onInspectChampion,
}: {
  meta: MetaPayload;
  active: boolean;
  handoff?: BoardHandoff | null;
  onClearHandoff?: () => void;
  onInspectChampion: (champ: string, role?: string) => void;
}) {
  const [title, setTitle] = useState(ENDGAME_TITLE);
  const [blueTeam, setBlueTeam] = useState("Blue side");
  const [redTeam, setRedTeam] = useState("Red side");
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
  const ribbonRef = useRef<HTMLDivElement>(null);

  // Left and right arrows step through the draft, as on a chess analysis board
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, select")) return;
      if (e.key === "ArrowLeft") setCursor((c) => Math.max(0, c - 1));
      else if (e.key === "ArrowRight") setCursor((c) => Math.min(history.length, c + 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, history.length]);

  useEffect(() => {
    const ribbon = ribbonRef.current;
    const cur = ribbon?.querySelector<HTMLElement>(".current");
    if (ribbon && cur) ribbon.scrollLeft = cur.offsetLeft - (ribbon.clientWidth - cur.clientWidth) / 2;
  }, [cursor, history]);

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
      setBlueTeam(handoff.blueTeam || "Blue side");
      setRedTeam(handoff.redTeam || "Red side");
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
    setTitle(onlyPicks ? "New draft, picks only" : "New draft");
    setBlueTeam("Blue side");
    setRedTeam("Red side");
    setRoleFilter(null);
  };

  const loadEndgamePreset = () => {
    setPicksOnly(false);
    setHistory(DEFAULT_ENDGAME_MOVES);
    setCursor(DEFAULT_ENDGAME_MOVES.length);
    setTitle(ENDGAME_TITLE);
    setBlueTeam("Blue side");
    setRedTeam("Red side");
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
  // Stretch 35%..65% over the bar so the small edges of a pro draft are readable
  const evalBarPct = Math.max(8, Math.min(92, 50 + (evalBlue - 50) * 3.0));
  const nt = boardState.nextTurn;
  const openRolesForSide = nt ? (nt.side === "blue" ? boardState.openBlue : boardState.openRed) : [];
  const filterRoles = nt?.kind === "ban" ? (nt.side === "blue" ? boardState.openRed : boardState.openBlue) : openRolesForSide;
  const proj = analysis?.projection ?? null;
  const steps = [0, cursor - 1, cursor + 1, history.length];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Draft board</h1>
          <p className="page-desc">{title}. Step to any move, play a different one, and the engine reads the new position.</p>
        </div>
        <div className="row">
          <button className="btn-ghost" onClick={() => resetBoard(false)}>New draft</button>
          <button className="btn-ghost" onClick={() => resetBoard(true)}>New draft, picks only</button>
          <button className="btn-ghost" onClick={loadEndgamePreset}>Endgame preset</button>
          <button className={`chip ${showFearless || fearless.length > 0 ? "active" : ""}`} aria-expanded={showFearless} onClick={() => setShowFearless((v) => !v)}>
            Fearless locks
            <span className="count num">{fearless.length}</span>
          </button>
        </div>
      </div>

      {showFearless && (
        <div className="panel stack drawer">
          <div>
            <div className="panel-title">
              <span>Fearless locks</span>
              {fearless.length > 0 && (
                <button className="btn-ghost btn-sm" onClick={() => setFearless([])}>
                  Clear all
                </button>
              )}
            </div>
            <div className="panel-sub" style={{ marginBottom: 0 }}>Champions already played this series. They leave both pools.</div>
          </div>
          <div className="row">
            <input
              type="text"
              aria-label="Add a locked champion"
              placeholder="Add a champion"
              value={fearlessQ}
              onChange={(e) => setFearlessQ(e.target.value)}
              style={{ width: 220 }}
            />
            {fearlessQ.trim() &&
              meta.champions
                .filter((c) => !fearless.includes(c) && c.toLowerCase().includes(fearlessQ.toLowerCase()))
                .slice(0, 6)
                .map((c) => (
                  <button
                    key={c}
                    className="chip has-icon"
                    onClick={() => {
                      setFearless((prev) => [...prev, c]);
                      setFearlessQ("");
                    }}
                  >
                    <ChampIcon name={c} size={18} />
                    {c}
                  </button>
                ))}
          </div>
          {fearless.length > 0 && (
            <div className="chip-row">
              {fearless.map((c) => (
                <button key={c} className="chip has-icon" aria-label={`Unlock ${c}`} onClick={() => setFearless((prev) => prev.filter((x) => x !== c))}>
                  <ChampIcon name={c} size={18} />
                  {c}
                  <span className="count">×</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="ply-bar">
        <div className="row" style={{ gap: 4, flexWrap: "nowrap" }}>
          {STEP_ICONS.map(([label, d], i) => (
            <button
              key={label}
              className="btn-ghost btn-icon"
              aria-label={label}
              title={label}
              disabled={i < 2 ? cursor === 0 : cursor >= history.length}
              onClick={() => setCursor(steps[i])}
            >
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d={d} />
              </svg>
            </button>
          ))}
        </div>
        <div className="ply-ribbon" ref={ribbonRef}>
          <button className={`ply-pill ${cursor === 0 ? "current" : ""}`} onClick={() => setCursor(0)}>
            Start
          </button>
          {history.map((m, idx) => (
            <button
              key={`${m.label}-${idx}-${m.champion}`}
              className={`ply-pill ${m.kind} ${idx > 0 && history[idx - 1].kind !== m.kind ? "phase" : ""} ${cursor === idx + 1 ? "current" : ""} ${idx + 1 > cursor ? "future" : ""}`}
              title={`${SIDE_NAME[m.side]} ${m.kind}: ${m.champion}`}
              onClick={() => setCursor(idx + 1)}
            >
              <b className={m.side}>{m.label}</b>
              <span>{m.champion}</span>
            </button>
          ))}
        </div>
      </div>

      {err && <div className="panel error">{err}</div>}

      <div className="chess-shell">
        <div className="eval-bar display" role="img" aria-label={`Blue ${evalBlue.toFixed(1)}%, Red ${(100 - evalBlue).toFixed(1)}%`}>
          <span style={{ "--n": 100 - Math.round(evalBlue) } as CSSProperties} />
          <div className="eval-bar-blue" style={{ height: `${evalBarPct}%` }} />
          <div className="eval-bar-par" />
          <span style={{ "--n": Math.round(evalBlue) } as CSSProperties} />
        </div>

        <div className="panel board">
          <div className="turn">
            <div className="row" style={{ alignItems: "baseline", gap: 12 }}>
              <span className={`turn-now display ${nt?.side ?? ""}`}>{nt ? `${SIDE_NAME[nt.side]} to ${nt.kind}` : "Draft complete"}</span>
              <span className="sm muted">
                {nt ? `${nt.label}, move ${cursor + 1} of ${boardState.order.length}` : `${boardState.order.length} moves`}
              </span>
            </div>
            <div className="row sm" style={{ gap: 12 }}>
              <strong className={`num ${sideOf(evalBlue, 50)}`}>{edge(evalBlue)}</strong>
              {analysis && <span className="muted">Par at 35m {fmtGoldK(analysis.eval.par35)}</span>}
            </div>
          </div>

          <div className="board-sides">
            {(["blue", "red"] as const).map((side) => {
              const picks = boardState[side];
              const bans = side === "blue" ? boardState.blueBans : boardState.redBans;
              const isTurn = nt?.side === side;
              return (
                <div key={side} className="board-side" data-side={side}>
                  <div className="side-head">
                    <span className="side-name display">{side === "blue" ? blueTeam : redTeam}</span>
                    {!picksOnly && (
                      <div className="row" style={{ gap: 4, flexWrap: "nowrap" }}>
                        {[0, 1, 2, 3, 4].map((bi) => (
                          <div
                            key={bi}
                            className={`ban-box ${bans[bi] ? "filled" : ""} ${isTurn && nt?.kind === "ban" && bi === bans.length ? "active-ban" : ""}`}
                            title={bans[bi] ? `Banned: ${bans[bi]}` : "Open ban"}
                          >
                            {bans[bi] && <ChampIcon name={bans[bi]} size={28} />}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {ROLES.map((r) => {
                    const ch = picks[r];
                    const canPick = isTurn && nt?.kind === "pick" && !ch;
                    const isActive = canPick && pickRole === r;
                    return (
                      <button
                        key={r}
                        className={`slot ${isActive ? "active" : ""}`}
                        title={ch ? `Open ${ch}` : canPick ? `Pick ${labelRole(r)} next` : undefined}
                        onClick={() => (ch ? onInspectChampion(ch, r) : canPick && setPickRole(r))}
                      >
                        <span className="role">{labelRole(r)}</span>
                        {ch ? (
                          <>
                            <ChampIcon name={ch} size={32} side={side} />
                            <span>{ch}</span>
                          </>
                        ) : (
                          <span className="open">{isActive ? "Picking now" : "Open"}</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </div>

          {nt && (
            <div className="picker">
              <div className="row between">
                <div className="row">
                  <span className="sm strong">{nt.kind === "ban" ? `${SIDE_NAME[nt.side]} ban` : `${SIDE_NAME[nt.side]} pick for`}</span>
                  {nt.kind === "pick" &&
                    openRolesForSide.map((r) => (
                      <button key={r} className={`chip ${pickRole === r ? "active" : ""}`} onClick={() => setPickRole(r)}>
                        {labelRole(r)}
                      </button>
                    ))}
                </div>
                <input
                  type="text"
                  aria-label="Search champions"
                  placeholder={`Search ${meta.counts.champions} champions`}
                  value={pickerQ}
                  onChange={(e) => setPickerQ(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && pickerPool.length > 0) {
                      e.preventDefault();
                      playMove(pickerPool[0]);
                    }
                  }}
                  style={{ width: 200 }}
                />
              </div>
              <div className="chip-row">
                {pickerPool.map((c) => (
                  <button key={c} className="chip has-icon" onClick={() => playMove(c)}>
                    <ChampIcon name={c} size={20} />
                    {c}
                  </button>
                ))}
                {pickerPool.length === 0 && <span className="empty">No available champion matches that search.</span>}
              </div>
            </div>
          )}
        </div>

        <div className={`panel engine ${busy ? "busy" : ""}`}>
          <div className="panel-title">
            <span>
              Model lines
              <InfoTip text="Top five model-scored moves for the side to move with heuristic reply lines. Strongest on 15m–35m+ scaling and gold par; pre-game win edges are small." />
            </span>
            <span className="row sm muted" style={{ fontWeight: 400 }}>
              {busy && "Thinking…"}
              <select aria-label="Search depth" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
                {[2, 3, 4].map((d) => (
                  <option key={d} value={d}>{d} moves deep</option>
                ))}
              </select>
            </span>
          </div>

          {analysis && (
            <div className="stats compact">
              <Stat label="Even gold at 35m" tone={sideOf(analysis.eval.even35, 50)} value={edge(analysis.eval.even35)} />
              <Stat label="Par at 35m" tone={sideOf(-analysis.eval.par35)} value={fmtGoldK(analysis.eval.par35)} />
              <Stat label="Gold at 15m" tone={sideOf(analysis.eval.exp_gd15)} value={fmtGold(analysis.eval.exp_gd15)} />
            </div>
          )}

          {boardState.isComplete ? (
            <div className="empty">All ten champions are locked. Step back to any move and play something else to branch.</div>
          ) : (
            <div>
              <div className="chip-row" style={{ marginBottom: 12 }}>
                <button className={`chip ${roleFilter === null ? "active" : ""}`} onClick={() => setRoleFilter(null)}>
                  Any open role
                </button>
                {filterRoles.map((r) => (
                  <button key={r} className={`chip ${roleFilter === r ? "active" : ""}`} onClick={() => setRoleFilter(r)}>
                    {labelRole(r)}
                  </button>
                ))}
              </div>
              {(analysis?.lines ?? []).map((ln, idx) => (
                <div key={`${ln.champion}-${ln.role}-${idx}`} className={`pv-line ${idx === 0 ? "rank-1" : ""}`}>
                  <span className="rank display">{idx + 1}</span>
                  <div className="row between">
                    <span className="row champ">
                      <ChampChip
                        name={ln.champion}
                        side={ln.kind === "pick" ? ln.side : undefined}
                        size={26}
                        onClick={() => onInspectChampion(ln.champion, ln.role)}
                      />
                      <span className="sm muted">{ln.kind === "ban" ? `ban, takes away ${labelRole(ln.role)}` : labelRole(ln.role)}</span>
                    </span>
                    <span className="num">
                      <strong className={sideOf(ln.blue_win_pct, 50)}>{edge(ln.blue_win_pct)}</strong>{" "}
                      <span className={`sm ${ln.delta_pp >= 0 ? "pos" : "neg"}`}>{fmtPP(ln.delta_pp)}</span>
                    </span>
                  </div>
                  <div className="pv-moves">
                    {ln.pv.map((mv, mi) => (
                      <span key={`${mv.champion}-${mi}`} className={`pv-mv ${mv.kind}`}>
                        <i className={`side-dot ${mv.side}`} />
                        {mv.champion}
                        <em>{labelRole(mv.role)}</em>
                      </span>
                    ))}
                  </div>
                  <div className="row between">
                    <span className="xs muted">{ln.tags.join(", ")}</span>
                    <span className="row">
                      <button className={`${idx === 0 ? "btn" : "btn-ghost"} btn-sm`} onClick={() => playMove(ln.champion, ln.role)}>
                        Play
                      </button>
                      {ln.kind === "pick" && ln.pv.length > 1 && (
                        <button className="btn-ghost btn-sm" onClick={() => playLine(ln)}>
                          Play line
                        </button>
                      )}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {proj && (
        <div className="grid-2">
          <div className="panel">
            <div className="panel-title">
              <span>Scaling at even gold</span>
              {proj.is_projected && <span className="badge">Projected along line 1</span>}
            </div>
            <div className="panel-sub">Blue's 5v5 win rate with gold level. Par below zero means Blue can trail by that much and still be even.</div>
            <ScalingCurve
              tone="side"
              points={[10, 15, 20, 25, 30, 35, 40].map((m) => ({
                minute: m,
                win: Number(proj.even_gold_win_pct[String(m)] ?? 50),
                par: Number(proj.gold_par[String(m)] ?? 0),
              }))}
            />
          </div>

          <div className="panel">
            <div className="panel-title">
              <span>Lanes and skirmishes</span>
              <span className="sm muted num" style={{ fontWeight: 400 }}>
                Physical damage: Blue {proj.damage_profiles.blue_phys_pct.toFixed(0)}%, Red {proj.damage_profiles.red_phys_pct.toFixed(0)}%
              </span>
            </div>
            <div className="grid-lanes">
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Lane</th>
                      <th>Matchup</th>
                      <th>Gold at 15m</th>
                    </tr>
                  </thead>
                  <tbody>
                    {proj.lane_1v1.map((ln) => (
                      <tr key={ln.role}>
                        <td className="sm muted">{labelRole(ln.role)}</td>
                        <td>
                          <span className="row sm" style={{ flexWrap: "nowrap", gap: 6 }}>
                            <ChampChip name={ln.blue} side="blue" size={18} />
                            <span className="dim">vs</span>
                            <ChampChip name={ln.red} side="red" size={18} />
                          </span>
                        </td>
                        <td className={`num strong ${sideOf(ln.delta_gd15)}`}>{fmtGold(ln.delta_gd15)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Skirmish</th>
                      <th>Blue wins</th>
                    </tr>
                  </thead>
                  <tbody>
                    {proj.unit_skirmishes.map((u) => (
                      <tr key={u.unit}>
                        <td className="sm">{labelUnit(u.unit)}</td>
                        <td className={`num strong ${sideOf(u.fight_win_pct, 50)}`}>{u.fight_win_pct.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
