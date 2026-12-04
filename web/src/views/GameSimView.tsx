import { useEffect, useMemo, useRef, useState } from "react";
import { api, GameSimEvent, GameSimResponse, GameSimWhatIf, MetaPayload } from "../api";
import { ChampIcon, fmtGold, fmtGoldK, fmtPP, labelRole, Side, SIDE_NAME, sideOf, Stat, useSplit, useWidth } from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;
const PLAY_SECONDS = 7;

export interface SimHandoff {
  blue: string[];
  red: string[];
  label?: string;
}

interface SimPreset {
  id: string;
  label: string;
  blue: string[];
  red: string[];
}

const BUILTIN_PRESETS: SimPreset[] = [
  { id: "tempo_vs_scaling", label: "Early tempo vs late scaling", blue: ["Jayce", "Nidalee", "LeBlanc", "Lucian", "Nami"], red: ["Ornn", "Ivern", "Azir", "Jinx", "Rell"] },
  { id: "t1_vs_kc", label: "T1 vs KC, 2026", blue: ["Rumble", "Lee Sin", "Syndra", "Ezreal", "Leona"], red: ["Ornn", "Jarvan IV", "Viktor", "Yunara", "Lulu"] },
  { id: "pro_even", label: "Balanced teamfight", blue: ["KSante", "Vi", "Orianna", "KaiSa", "Rakan"], red: ["Renekton", "Sejuani", "Azir", "Xayah", "Nautilus"] },
];

const OBJECTIVES: Array<{ key: string; label: string; minute: number }> = [
  { key: "drake_1", label: "Drake 1", minute: 6 },
  { key: "grubs", label: "Void grubs", minute: 8 },
  { key: "drake_2", label: "Drake 2", minute: 12 },
  { key: "first_tower", label: "First tower", minute: 15 },
  { key: "herald", label: "Rift herald", minute: 16 },
  { key: "drake_3", label: "Drake 3", minute: 18 },
  { key: "drake_4", label: "Drake 4", minute: 23 },
  { key: "baron_1", label: "Baron 1", minute: 25 },
  { key: "drake_5", label: "Drake 5", minute: 29 },
  { key: "baron_2", label: "Baron 2", minute: 32 },
];

const FIGHTS: Array<[kills: number, label: string, phrase: string]> = [
  [1, "Pick, +1k", "a pick"],
  [2, "Skirmish, +1.7k", "a skirmish"],
  [3, "Won 5v5, +2.3k", "a 5v5"],
  [5, "Ace, +3.6k", "a clean ace"],
];

const EVENT_WORD: Record<GameSimEvent["kind"], string> = {
  what_if: "What if",
  drake: "Drake",
  soul: "Soul",
  grubs: "Grubs",
  tower: "Tower",
  herald: "Herald",
  baron: "Baron",
  elder: "Elder",
  turning_point: "Par flip",
  victory: "Nexus",
  objective: "Objective",
};

type Draft = Omit<GameSimWhatIf, "id" | "enabled">;

const QUICK: Draft[] = [
  { kind: "solo_kill", side: "blue", role: "top", minute: 5, kills: 1 },
  { kind: "solo_kill", side: "red", role: "bot", minute: 6, kills: 2 },
  { kind: "gold_lead", side: "red", minute: 15, amount: 3000, mode: "set", roles: ["top", "mid", "bot"] },
  { kind: "objective", side: "red", minute: 6, objective: "drake_1" },
  { kind: "objective", side: "blue", minute: 25, objective: "baron_1" },
];

/** One plain sentence per what-if; it names the chip, the list row and the event on the timeline. */
function describe(w: Draft): string {
  const side = SIDE_NAME[w.side];
  if (w.kind === "solo_kill") return `${side} ${labelRole(w.role ?? "top").toLowerCase()} gets ${w.kills === 1 ? "a solo kill" : `${w.kills} kills`} at ${w.minute}m`;
  if (w.kind === "objective") return `${side} takes ${(OBJECTIVES.find((o) => o.key === w.objective)?.label ?? "the objective").toLowerCase()}`;
  if (w.kind === "teamfight") return `${side} wins ${FIGHTS.find(([k]) => k === w.kills)?.[2] ?? "a fight"} at ${w.minute}m`;
  const lanes = (w.roles ?? []).length === 5 ? "all five" : (w.roles ?? []).map((r) => labelRole(r).toLowerCase()).join(", ");
  return `${side} ${w.mode === "set" ? "leads by" : "gains"} ${fmtGoldK(w.amount ?? 0).replace("+", "")} at ${w.minute}m (${lanes})`;
}

const clock = (m: number) => `${Math.floor(m)}:${String(Math.round((m % 1) * 60)).padStart(2, "0")}`;
const favours = (wp: number) => `${SIDE_NAME[sideOf(wp, 50)]} ${Math.max(wp, 100 - wp).toFixed(1)}%`;

interface Pt {
  gold: number;
  par: number;
  wp: number;
  lo: number;
  hi: number;
  role: Record<string, number>;
}

/** The series at a fractional minute, so the playhead can glide between whole-minute samples. */
function sampleAt(series: Pt[], t: number): Pt {
  const i = Math.max(0, Math.min(series.length - 2, Math.floor(t)));
  const a = series[i];
  const b = series[i + 1] ?? a;
  const f = Math.max(0, Math.min(1, t - i));
  const mix = (x: number, y: number) => x + (y - x) * f;
  return {
    gold: mix(a.gold, b.gold),
    par: mix(a.par, b.par),
    wp: mix(a.wp, b.wp),
    lo: mix(a.lo, b.lo),
    hi: mix(a.hi, b.hi),
    role: Object.fromEntries(ROLES.map((r) => [r, mix(a.role[r] ?? 0, b.role[r] ?? 0)])),
  };
}

export function GameSimView({
  meta,
  handoff,
  onClearHandoff,
  onInspectChampion,
}: {
  meta: MetaPayload;
  handoff?: SimHandoff | null;
  onClearHandoff?: () => void;
  onInspectChampion: (champ: string, role?: string) => void;
}) {
  const presets = useMemo<SimPreset[]>(() => [...BUILTIN_PRESETS, ...(meta.presets ?? []).slice(0, 6)], [meta.presets]);

  const [draft, setDraft] = useState<Record<Side, string[]>>({ blue: BUILTIN_PRESETS[0].blue, red: BUILTIN_PRESETS[0].red });
  const [draftName, setDraftName] = useState(BUILTIN_PRESETS[0].label);
  const [whatIfs, setWhatIfs] = useState<GameSimWhatIf[]>([]);
  const [oneGame, setOneGame] = useState(false);
  const [seed, setSeed] = useState(42);

  const [editing, setEditing] = useState<{ side: Side; idx: number } | null>(null);
  const [champQ, setChampQ] = useState("");
  const pickerRef = useRef<HTMLDivElement>(null);

  const [form, setForm] = useState<Draft>({ kind: "solo_kill", side: "blue", role: "top", minute: 5, kills: 1, amount: 2500, mode: "set", roles: ["top", "jng", "mid"], objective: "drake_1" });

  const [sim, setSim] = useState<GameSimResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [scrub, setScrub] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const scriptRef = useRef<HTMLDivElement>(null);

  const loadDraft = (blue: string[], red: string[], name: string) => {
    setDraft({ blue: [...blue], red: [...red] });
    setDraftName(name);
    setWhatIfs([]);
    setScrub(null);
    setPlaying(false);
  };

  useEffect(() => {
    if (!handoff) return;
    if (handoff.blue.length === 5 && handoff.red.length === 5) loadDraft(handoff.blue, handoff.red, handoff.label || "Loaded draft");
    onClearHandoff?.();
  }, [handoff, onClearHandoff]);

  useEffect(() => {
    if (!editing) return;
    const onDown = (e: MouseEvent) => {
      const el = e.target as HTMLElement;
      if (!pickerRef.current?.contains(el) && !el.closest(".sim-slot")) setEditing(null);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [editing]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr(null);
    const timer = window.setTimeout(() => {
      api
        .runGameSim({ blue: draft.blue, red: draft.red, what_ifs: whatIfs, n_rollouts: 300, seed, sample_game: oneGame })
        .then((res) => alive && setSim(res))
        .catch((e) => alive && setErr(String(e)))
        .finally(() => alive && setLoading(false));
    }, 55);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [draft, whatIfs, seed, oneGame]);

  const run = sim?.scenario ?? null;
  const sampled = oneGame ? sim?.sampled_game ?? null : null;
  const hasWhatIfs = Boolean(sim?.delta.has_what_ifs);

  // One series for whichever mode is showing, cut where the game ends
  const { series, base, events } = useMemo(() => {
    if (!run) return { series: [] as Pt[], base: null as Pt[] | null, events: [] as GameSimEvent[] };
    const series: Pt[] = sampled
      ? sampled.timeline.map((p) => ({ gold: p.gold, par: p.gold_par, wp: p.win_prob, lo: p.gold, hi: p.gold, role: p.role_gold }))
      : run.timeline.slice(0, Math.max(21, run.summary.script_end_minute + 1)).map((p) => ({ gold: p.gold_mean, par: p.gold_par, wp: p.win_prob, lo: p.gold_p25, hi: p.gold_p75, role: p.role_gold }));
    const base = hasWhatIfs
      ? sim!.baseline.timeline.slice(0, series.length).map((p) => ({ gold: p.gold_mean, par: p.gold_par, wp: p.win_prob, lo: p.gold_mean, hi: p.gold_mean, role: p.role_gold }))
      : null;
    return { series, base, events: sampled ? sampled.events : run.events };
  }, [sim, run, sampled, hasWhatIfs]);

  const endM = Math.max(1, series.length - 1);
  const t = Math.min(endM, Math.max(0, scrub ?? Math.min(25, endM)));

  // Play: the playhead runs the whole game in a few seconds
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const t0 = performance.now();
    const tick = (now: number) => {
      const m = ((now - t0) / 1000 / PLAY_SECONDS) * endM;
      setScrub(Math.min(endM, m));
      if (m >= endM) setPlaying(false);
      else raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, endM]);

  const currentEvent = events.reduce((acc, e, i) => (e.minute <= t + 0.01 ? i : acc), -1);
  useEffect(() => {
    if (!playing) return;
    const row = scriptRef.current?.children[currentEvent] as HTMLElement | undefined;
    if (row && scriptRef.current) scriptRef.current.scrollTop = row.offsetTop - scriptRef.current.clientHeight / 2 + row.clientHeight / 2;
  }, [playing, currentEvent]);

  const pickChampion = (champ: string) => {
    if (!editing) return;
    setDraft((d) => ({ ...d, [editing.side]: d[editing.side].map((c, i) => (i === editing.idx ? champ : c)) }));
    setDraftName("Custom draft");
    setEditing(null);
    setChampQ("");
  };

  const pool = useMemo(() => {
    if (!editing) return [];
    const role = ROLES[editing.idx];
    const taken = new Set([...draft.blue, ...draft.red]);
    const q = champQ.trim().toLowerCase();
    const from = q ? meta.champions.filter((c) => c.toLowerCase().includes(q)) : meta.deep_role_pools?.[role] ?? meta.role_pools?.[role] ?? meta.champions;
    return from.filter((c) => !taken.has(c)).slice(0, 28);
  }, [editing, meta, draft, champQ]);

  const addWhatIf = (w: Draft) => {
    const minute = w.kind === "objective" ? OBJECTIVES.find((o) => o.key === w.objective)?.minute ?? w.minute : w.minute;
    const own: Draft =
      w.kind === "solo_kill"
        ? { kind: w.kind, side: w.side, minute, role: w.role, kills: w.kills }
        : w.kind === "gold_lead"
        ? { kind: w.kind, side: w.side, minute, amount: w.amount, mode: w.mode, roles: w.roles }
        : w.kind === "objective"
        ? { kind: w.kind, side: w.side, minute, objective: w.objective }
        : { kind: w.kind, side: w.side, minute, kills: w.kills };
    setWhatIfs((prev) => [...prev, { ...own, label: describe(own), id: `wi_${Date.now().toString(36)}_${prev.length}`, enabled: true }]);
    setPlaying(false);
    setScrub(Math.min(minute, endM));
  };

  const patch = (p: Partial<Draft>) => setForm((f) => ({ ...f, ...p }));
  const sum = run?.summary;
  const delta = sim?.delta;
  const here = series.length > 1 ? sampleAt(series, t) : null;
  const baseHere = base && base.length > 1 ? sampleAt(base, t) : null;
  const goldAt = (m: number) => series[Math.min(m, endM)]?.gold ?? 0;
  const drakes: Side[] = sampled ? events.filter((e) => e.kind === "drake" || e.kind === "soul").map((e) => e.side) : sum?.drake_sequence ?? [];
  const roleMax = Math.max(600, ...series.flatMap((p) => ROLES.map((r) => Math.abs(p.role[r] ?? 0))));
  const parGap = sim ? goldAt(25) - sim.draft_physics.gold_par_25 : 0;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Game simulator</h1>
          <p className="page-desc">
            {draftName}. The draft is played out 300 times from the physics alone. Add a what-if and see how one kill, lead or objective bends the
            game.
          </p>
        </div>
        <div className="row">
          <select aria-label="Load a draft" value="" style={{ maxWidth: 190 }} onChange={(e) => {
            const p = presets.find((x) => x.id === e.target.value);
            if (p) loadDraft(p.blue, p.red, p.label);
          }}>
            <option value="">Load a draft</option>
            {presets.map((p) => (
              <option key={p.id} value={p.id}>{p.label}</option>
            ))}
          </select>
          <button
            className="btn-ghost"
            onClick={() => {
              setDraft((d) => ({ blue: d.red, red: d.blue }));
              setWhatIfs((prev) => prev.map((w) => ({ ...w, side: w.side === "blue" ? "red" : "blue", label: describe({ ...w, side: w.side === "blue" ? "red" : "blue" }) })));
            }}
          >
            Swap sides
          </button>
          <div className="seg" role="group" aria-label="What to show">
            <button className={oneGame ? "" : "on"} aria-pressed={!oneGame} onClick={() => { setOneGame(false); setPlaying(false); setScrub(null); }}>
              Average of 300
            </button>
            <button className={oneGame ? "on" : ""} aria-pressed={oneGame} onClick={() => { setOneGame(true); setPlaying(false); setScrub(null); }}>
              One game
            </button>
          </div>
          {oneGame && (
            <button className="btn" onClick={() => { setSeed((s) => s + 1); setScrub(null); setPlaying(false); }}>
              Roll another game
            </button>
          )}
        </div>
      </div>

      {err && <div className="panel error">The simulation didn't run. {err}</div>}
      {!sim && !err && <div className="loading">Playing 300 games…</div>}

      {sim && sum && (
        <section className={`panel sim-match ${loading ? "busy" : ""}`}>
          <OddsBar blue={sum.blue_win_pct} ghost={hasWhatIfs ? sim.baseline.summary.blue_win_pct : sim.draft_physics.pregame_blue_win_pct} ghostLabel={hasWhatIfs ? "Before the what-ifs" : "Draft alone"} />

          <div className="sim-lanes">
            {ROLES.map((role, idx) => {
              const lane = sim.draft_physics.lane_gd15[role] ?? 0;
              return (
                <div key={role} className="sim-lane">
                  <div className="row between xs">
                    <span className="muted">{labelRole(role)}</span>
                    <span className={`num ${sideOf(lane)}`} title="Predicted lane gold at 15 minutes">{fmtGold(lane)} at 15m</span>
                  </div>
                  {(["blue", "red"] as const).map((side) => {
                    const on = editing?.side === side && editing.idx === idx;
                    return (
                      <button
                        key={side}
                        className={`sim-slot ${on ? "active" : ""}`}
                        data-side={side}
                        aria-expanded={on}
                        aria-label={`Change ${SIDE_NAME[side]} ${labelRole(role)}, now ${draft[side][idx]}`}
                        onClick={() => {
                          setEditing(on ? null : { side, idx });
                          setChampQ("");
                        }}
                      >
                        <ChampIcon key={draft[side][idx]} name={draft[side][idx]} size={28} side={side} />
                        <span>{draft[side][idx]}</span>
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </div>

          {editing && (
            <div className="picker drawer" ref={pickerRef}>
              <div className="row between">
                <span className="sm strong">
                  <span className={editing.side}>{SIDE_NAME[editing.side]}</span> pick for {labelRole(ROLES[editing.idx]).toLowerCase()}
                </span>
                <div className="row">
                  <button className="link-btn" onClick={() => onInspectChampion(draft[editing.side][editing.idx], ROLES[editing.idx])}>
                    Open {draft[editing.side][editing.idx]}'s dossier
                  </button>
                  <input
                    type="text"
                    autoFocus
                    aria-label="Search champions"
                    placeholder={`Search ${meta.champions.length} champions`}
                    value={champQ}
                    onChange={(e) => setChampQ(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && pool[0]) pickChampion(pool[0]);
                      else if (e.key === "Escape") setEditing(null);
                    }}
                    style={{ width: 220 }}
                  />
                </div>
              </div>
              <div className="chip-row">
                {pool.map((c) => (
                  <button key={c} className="chip has-icon" onClick={() => pickChampion(c)}>
                    <ChampIcon name={c} size={20} />
                    {c}
                  </button>
                ))}
                {pool.length === 0 && <span className="empty">No free champion matches "{champQ}".</span>}
              </div>
            </div>
          )}

          <div className="stats">
            {sampled ? (
              <Stat label="This game" tone={sampled.winner} value={`${SIDE_NAME[sampled.winner]} wins`} sub={`One roll of the ${sim.n_rollouts}`} />
            ) : hasWhatIfs && delta ? (
              <Stat
                label="From the what-ifs"
                tone={Math.abs(delta.blue_win_pp) < 0.05 ? undefined : sideOf(delta.blue_win_pp)}
                value={fmtPP(delta.blue_win_pp)}
                sub={`Blue won ${sim.baseline.summary.blue_win_pct.toFixed(1)}% before`}
              />
            ) : (
              <Stat label="Draft alone" tone={sideOf(sim.draft_physics.pregame_blue_win_pct, 50)} value={favours(sim.draft_physics.pregame_blue_win_pct)} sub="Before a single game is played out" />
            )}
            <Stat
              label="Game length"
              value={sampled ? sampled.end_clock : sum.expected_duration_clock}
              sub={
                hasWhatIfs && delta && !sampled && Math.abs(delta.duration_m) >= 0.1
                  ? `${delta.duration_m > 0 ? "+" : "−"}${Math.abs(delta.duration_m).toFixed(1)} minutes from the what-ifs`
                  : sum.turning_point_minute
                  ? `Lead crosses par at ${sum.turning_point_minute}:00`
                  : "Lead never crosses par"
              }
            />
            <Stat
              label={`Gold lead at ${Math.min(25, endM)}m`}
              tone={sideOf(goldAt(25))}
              value={fmtGoldK(goldAt(25))}
              sub={
                <>
                  Par <span className="gold">{fmtGoldK(sim.draft_physics.gold_par_25)}</span>, Blue is {fmtGoldK(Math.abs(parGap)).replace("+", "")} {parGap >= 0 ? "clear" : "short"}
                </>
              }
            />
            <Stat
              label="Drakes"
              value={
                drakes.length === 0 ? "—" : (
                  <span className="sim-pips">
                    {drakes.map((side, i) => (
                      <i key={i} className={side} title={`Drake ${i + 1}: ${SIDE_NAME[side]}`} />
                    ))}
                  </span>
                )
              }
              sub={`Soul: Blue ${sum.blue_soul_pct.toFixed(0)}%, Red ${sum.red_soul_pct.toFixed(0)}%`}
            />
            <Stat
              label="First baron"
              tone={sideOf(sum.first_baron_blue_pct, 50)}
              value={`${SIDE_NAME[sideOf(sum.first_baron_blue_pct, 50)]} ${Math.max(sum.first_baron_blue_pct, 100 - sum.first_baron_blue_pct).toFixed(0)}%`}
              sub={`First tower ${SIDE_NAME[sideOf(sum.first_tower_blue_pct, 50)]} ${Math.max(sum.first_tower_blue_pct, 100 - sum.first_tower_blue_pct).toFixed(0)}%`}
            />
          </div>
        </section>
      )}

      {sim && here && (
        <section className={`panel sim-stage ${loading ? "busy" : ""}`}>
          <div className="panel-title">
            <span>{sampled ? `Game ${seed - 41}, gold lead against par` : "Gold lead against par"}</span>
            <button
              className="btn-ghost btn-sm"
              onClick={() => {
                if (!playing) setScrub(0);
                setPlaying((p) => !p);
              }}
            >
              <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                {playing ? <path d="M1 0h3v10H1zM6 0h3v10H6z" fill="currentColor" /> : <path d="M1 0l9 5-9 5z" fill="currentColor" />}
              </svg>
              {playing ? "Pause" : "Play the game"}
            </button>
          </div>
          <div className="legend">
            <span><i />Blue's gold lead</span>
            <span><i className="par" />Par, the lead Blue needs to be even</span>
            {base && <span><i className="exp" />Before the what-ifs</span>}
            {!sampled && <span><i className="sw band" />Middle half of the {sim.n_rollouts} games</span>}
          </div>

          <div className="sim-stage-grid">
            <Timeline
              key={`${oneGame}${seed}`}
              series={series}
              base={base}
              events={events}
              t={t}
              playing={playing}
              showBand={!sampled}
              onScrub={(m) => {
                setPlaying(false);
                setScrub(m);
              }}
            />

            <aside className="sim-readout" aria-live="off">
              <div>
                <div className="stat-lbl">At {clock(t)}</div>
                <div className={`sim-readout-big display ${sideOf(here.gold)}`}>{fmtGold(here.gold)}</div>
                <div className="stat-sub">{here.gold >= 0 ? "Blue" : "Red"} leads on gold</div>
              </div>
              <dl className="sim-kv num">
                <dt>Par</dt>
                <dd className="gold">{fmtGold(here.par)}</dd>
                <dt>Against par</dt>
                <dd className={sideOf(here.gold - here.par)}>{fmtGold(here.gold - here.par)}</dd>
                <dt>Win chance</dt>
                <dd className={sideOf(here.wp, 50)}>{favours(here.wp)}</dd>
                {baseHere && (
                  <>
                    <dt>From the what-ifs</dt>
                    <dd className={Math.abs(here.wp - baseHere.wp) < 0.05 ? "dim" : sideOf(here.wp - baseHere.wp)}>{fmtPP(here.wp - baseHere.wp)}</dd>
                  </>
                )}
                {!sampled && (
                  <>
                    <dt>Middle half</dt>
                    <dd className="muted">{fmtGoldK(here.lo)} to {fmtGoldK(here.hi)}</dd>
                  </>
                )}
              </dl>
              <div className="sim-roles">
                <div className="sub-title">Lane gold</div>
                {ROLES.map((role) => {
                  const v = here.role[role] ?? 0;
                  const w = Math.min(50, (Math.abs(v) / roleMax) * 50);
                  return (
                    <div key={role} className="sim-role">
                      <span className="muted">{labelRole(role)}</span>
                      <span className="sim-div">
                        <i className={sideOf(v)} style={{ width: `${w}%`, left: v >= 0 ? "50%" : `${50 - w}%` }} />
                      </span>
                      <span className={`num ${sideOf(v)}`}>{fmtGold(v)}</span>
                    </div>
                  );
                })}
              </div>
            </aside>
          </div>
        </section>
      )}

      {sim && run && (
        <div className="grid-2 sim-lower">
          <div className="stack" style={{ gap: 18 }}>
            <section className="panel stack">
              <div>
                <div className="panel-title">
                  <span>What if</span>
                  {whatIfs.length > 0 && (
                    <button className="btn-ghost btn-sm" onClick={() => setWhatIfs([])}>
                      Clear all
                    </button>
                  )}
                </div>
                <div className="panel-sub" style={{ marginBottom: 0 }}>
                  Change one thing and all 300 games are replayed. The dotted line keeps the game as it was.
                </div>
              </div>

              {whatIfs.length > 0 && (
                <div className="sim-applied">
                  {whatIfs.map((w) => (
                    <label key={w.id} className={w.enabled ? "" : "off"}>
                      <input type="checkbox" checked={w.enabled} onChange={() => setWhatIfs((prev) => prev.map((x) => (x.id === w.id ? { ...x, enabled: !x.enabled } : x)))} />
                      <span className={`side-dot ${w.side}`} />
                      <span>{w.label}</span>
                      <button className="link-btn" aria-label={`Remove: ${w.label}`} onClick={() => setWhatIfs((prev) => prev.filter((x) => x.id !== w.id))}>
                        Remove
                      </button>
                    </label>
                  ))}
                </div>
              )}

              <div className="chip-row">
                {QUICK.map((q) => (
                  <button key={describe(q)} className="chip" onClick={() => addWhatIf(q)}>
                    <span className={`side-dot ${q.side}`} />
                    {describe(q)}
                  </button>
                ))}
              </div>

              <div className="well sim-form">
                <div className="field">
                  <span>Event</span>
                  <div className="seg">
                    {([["solo_kill", "Solo kill", 5], ["gold_lead", "Gold lead", 15], ["objective", "Objective", 6], ["teamfight", "Teamfight", 22]] as const).map(([k, lbl, m]) => (
                      <button key={k} className={form.kind === k ? "on" : ""} onClick={() => patch({ kind: k, minute: m, kills: k === "teamfight" ? 3 : 1 })}>
                        {lbl}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="field">
                  <span>For</span>
                  <div className="seg">
                    {(["blue", "red"] as const).map((s) => (
                      <button key={s} className={form.side === s ? "on" : ""} onClick={() => patch({ side: s })}>
                        <span className={`side-dot ${s}`} />
                        {SIDE_NAME[s]}
                      </button>
                    ))}
                  </div>
                </div>

                {form.kind === "solo_kill" && (
                  <>
                    <div className="field">
                      <span>Lane</span>
                      <div className="chip-row">
                        {ROLES.map((r) => (
                          <button key={r} className={`chip ${form.role === r ? "active" : ""}`} onClick={() => patch({ role: r })}>
                            {labelRole(r)}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="field">
                      <span>Kills</span>
                      <div className="seg">
                        {[1, 2, 3].map((k) => (
                          <button key={k} className={form.kills === k ? "on" : ""} onClick={() => patch({ kills: k })}>
                            {k}
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                )}

                {form.kind === "gold_lead" && (
                  <>
                    <label className="field">
                      <span>Lead</span>
                      <span className="sim-slider">
                        <input type="range" min={500} max={8000} step={250} value={form.amount} onChange={(e) => patch({ amount: Number(e.target.value) })} />
                        <strong className="num">{(form.amount ?? 0).toLocaleString()}g</strong>
                      </span>
                    </label>
                    <div className="field">
                      <span>Applied as</span>
                      <div className="seg">
                        <button className={form.mode === "set" ? "on" : ""} title="The lead is exactly this at that minute" onClick={() => patch({ mode: "set" })}>
                          The whole lead
                        </button>
                        <button className={form.mode === "delta" ? "on" : ""} title="Added to whatever the draft already earned" onClick={() => patch({ mode: "delta" })}>
                          Extra gold
                        </button>
                      </div>
                    </div>
                    <div className="field">
                      <span>Held by</span>
                      <div className="chip-row">
                        {ROLES.map((r) => {
                          const on = (form.roles ?? []).includes(r);
                          return (
                            <button
                              key={r}
                              className={`chip ${on ? "active" : ""}`}
                              aria-pressed={on}
                              onClick={() => patch({ roles: on ? ((form.roles ?? []).length > 1 ? (form.roles ?? []).filter((x) => x !== r) : form.roles) : [...(form.roles ?? []), r] })}
                            >
                              {labelRole(r)}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </>
                )}

                {form.kind === "objective" && (
                  <label className="field">
                    <span>Objective</span>
                    <select value={form.objective} onChange={(e) => patch({ objective: e.target.value })}>
                      {OBJECTIVES.map((o) => (
                        <option key={o.key} value={o.key}>
                          {o.label}, {o.minute}m
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                {form.kind === "teamfight" && (
                  <div className="field">
                    <span>Outcome</span>
                    <div className="chip-row">
                      {FIGHTS.map(([k, lbl]) => (
                        <button key={k} className={`chip ${form.kills === k ? "active" : ""}`} onClick={() => patch({ kills: k })}>
                          {lbl}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {form.kind !== "objective" && (
                  <label className="field">
                    <span>At</span>
                    <span className="sim-slider">
                      <input type="range" min={form.kind === "solo_kill" ? 2 : 5} max={38} value={form.minute} onChange={(e) => patch({ minute: Number(e.target.value) })} />
                      <strong className="num">{form.minute}:00</strong>
                    </span>
                  </label>
                )}

                <button className="btn" onClick={() => addWhatIf(form)}>
                  Add to the game
                </button>
              </div>
            </section>

            <section className={`panel ${loading ? "busy" : ""}`}>
              <div className="panel-title">
                <span>Who takes each objective</span>
              </div>
              <div className="panel-sub">Share of the {sim.n_rollouts} games, in clock order.</div>
              <div className="sim-objs">
                {run.objectives.map((o) => {
                  const shift = o.blue_pct - (sim.baseline.objectives.find((x) => x.key === o.key)?.blue_pct ?? o.blue_pct);
                  return (
                    <div key={o.key} className="sim-obj">
                      <span>
                        {OBJECTIVES.find((x) => x.key === o.key)?.label ?? o.label} <span className="dim num">{o.minute}m</span>
                      </span>
                      <span className={`num ${o.blue_pct >= 50 ? "blue strong" : "muted"}`}>{o.blue_pct.toFixed(0)}%</span>
                      <span className={`sim-tug ${sideOf(o.blue_pct, 50)}`}>
                        <i style={{ width: `${o.blue_pct}%` }} />
                      </span>
                      <span className={`num ${o.blue_pct < 50 ? "red strong" : "muted"}`}>{(100 - o.blue_pct).toFixed(0)}%</span>
                      {hasWhatIfs && <span className={`num xs ${Math.abs(shift) < 0.5 ? "dim" : sideOf(shift)}`}>{Math.abs(shift) < 0.5 ? "—" : fmtPP(shift)}</span>}
                    </div>
                  );
                })}
              </div>
            </section>
          </div>

          <section className={`panel flush ${loading ? "busy" : ""}`}>
            <div className="ledger-head sim-script-head">
              <span>Clock</span>
              <span>{sampled ? `Game ${seed - 41}, play by play` : "The most likely game"}</span>
              <span>Win chance after</span>
            </div>
            <div className="sim-script" ref={scriptRef}>
              {events.map((ev, i) => {
                const flag = ev.kind === "what_if" || ev.forced ? "ink" : ev.kind === "turning_point" ? "gold" : "";
                return (
                  <button key={`${ev.minute}-${ev.kind}-${i}`} className={`sim-ev ${i === currentEvent ? "current" : ""} ${i > currentEvent ? "ahead" : ""}`} onClick={() => { setPlaying(false); setScrub(Math.min(ev.minute, endM)); }}>
                    <span className="num dim">{ev.clock}</span>
                    <span>
                      <span className="row" style={{ gap: 7 }}>
                        <span className={`side-dot ${ev.side}`} />
                        <strong>{ev.title}</strong>
                        {flag && <span className={`badge badge-${flag}`}>{EVENT_WORD[ev.kind === "what_if" || ev.forced ? "what_if" : ev.kind]}</span>}
                      </span>
                      <span className="sm muted">{ev.detail}</span>
                    </span>
                    <span className={`num strong ${sideOf(ev.win_prob_after, 50)}`}>{favours(ev.win_prob_after).replace(/\.\d/, "")}</span>
                  </button>
                );
              })}
            </div>
          </section>
        </div>
      )}
    </>
  );
}

/** The verdict as a tug of war: Blue's share grows from the left, and a tick remembers where it stood before. */
function OddsBar({ blue, ghost, ghostLabel }: { blue: number; ghost: number; ghostLabel: string }) {
  return (
    <div className="sim-odds">
      <div className="sim-odds-side" data-side="blue">
        <span className="display">{blue.toFixed(1)}%</span>
        <span>Blue wins</span>
      </div>
      <div className="sim-odds-bar" role="img" aria-label={`Blue wins ${blue.toFixed(1)}%, Red wins ${(100 - blue).toFixed(1)}%. ${ghostLabel}: Blue ${ghost.toFixed(1)}%`}>
        <i style={{ width: `${blue}%` }} />
        <b style={{ left: `${ghost}%` }} title={`${ghostLabel}: Blue ${ghost.toFixed(1)}%`} />
        <u />
      </div>
      <div className="sim-odds-side" data-side="red">
        <span className="display">{(100 - blue).toFixed(1)}%</span>
        <span>Red wins</span>
      </div>
    </div>
  );
}

const TAG_H = 17;

/** Gold lead, objectives and win chance on one clock, with a playhead through all three. */
function Timeline({
  series,
  base,
  events,
  t,
  playing,
  showBand,
  onScrub,
}: {
  series: Pt[];
  base: Pt[] | null;
  events: GameSimEvent[];
  t: number;
  playing: boolean;
  showBand: boolean;
  onScrub: (minute: number) => void;
}) {
  const [ref, W] = useWidth(880);
  const endM = series.length - 1;
  const PL = 50;
  const PR = 16;
  const PW = Math.max(120, W - PL - PR);
  const x = (m: number) => PL + (Math.min(endM, Math.max(0, m)) / endM) * PW;
  const compact = W < 640;

  // Gold: zero is always in view, and the scale follows the lines rather than the long tails of the band
  const lines = [...series, ...(base ?? [])].flatMap((p) => [p.gold, p.par]);
  const gLo = Math.min(0, ...lines);
  const gHi = Math.max(0, ...lines);
  const span = Math.max(3000, gHi - gLo) * 1.12;
  const step = [500, 1000, 2000, 2500, 5000, 10000, 20000].find((s) => span / s <= 5) ?? 25000;
  const gMin = Math.min(-step, Math.floor((gLo - span * 0.05) / step) * step);
  const gMax = Math.max(step, Math.ceil((gHi + span * 0.05) / step) * step);
  const G_TOP = 14;
  const G_H = compact ? 190 : 250;
  const yG = (g: number) => G_TOP + ((gMax - g) / (gMax - gMin)) * G_H;
  const gTicks: number[] = [];
  for (let v = gMin; v <= gMax; v += step) gTicks.push(v);

  // Objective lanes: Blue above the rule, Red below, another row only where two tags would collide
  const word = (e: GameSimEvent) => (compact ? EVENT_WORD[e.kind][0] : EVENT_WORD[e.kind]);
  const lanes = (["blue", "red"] as const).map((side) => {
    const ends: number[] = [];
    const tags = events
      .filter((e) => e.side === side)
      .map((e) => {
        const w = word(e).length * 5.7 + 12;
        const cx = Math.min(PL + PW - w / 2, Math.max(PL + w / 2, x(e.minute)));
        let row = ends.findIndex((end) => cx - w / 2 >= end + 3);
        if (row < 0) row = ends.length;
        ends[row] = cx + w / 2;
        return { e, w, cx, row };
      });
    return { side, tags, rows: Math.max(1, ends.length) };
  });
  const L_TOP = G_TOP + G_H + 30;
  const blueH = lanes[0].rows * (TAG_H + 3);
  const redH = lanes[1].rows * (TAG_H + 3);
  const L_MID = L_TOP + blueH + 3;
  const tagY = (side: Side, row: number) => (side === "blue" ? L_MID - 4 - TAG_H - row * (TAG_H + 3) : L_MID + 4 + row * (TAG_H + 3));

  // Win chance: mirrored around 50, zoomed to what the game actually spans
  const dev = Math.max(...[...series, ...(base ?? [])].map((p) => Math.abs(p.wp - 50)));
  const wSpan = [5, 10, 15, 20, 30, 40, 50].find((s) => dev * 1.1 <= s) ?? 50;
  const W_TOP = L_MID + redH + 26;
  const W_H = compact ? 84 : 104;
  const yW = (wp: number) => W_TOP + ((50 + wSpan - wp) / (2 * wSpan)) * W_H;
  const H = W_TOP + W_H + 26;

  const splitG = useSplit(yG(0), W, H);
  const splitW = useSplit(yW(50), W, H);
  const path = (arr: Pt[], y: (p: Pt) => number) => `M${arr.map((p, m) => `${x(m).toFixed(1)},${y(p).toFixed(1)}`).join("L")}`;
  const closed = (line: string, y0: number) => `${line}L${x(endM)},${y0}L${x(0)},${y0}Z`;
  const goldLine = path(series, (p) => yG(p.gold));
  const wpLine = path(series, (p) => yW(p.wp));
  const clampG = (g: number) => Math.max(gMin, Math.min(gMax, g));
  const band = `${path(series, (p) => yG(clampG(p.hi)))}L${series.map((p, m) => `${x(m).toFixed(1)},${yG(clampG(p.lo)).toFixed(1)}`).reverse().join("L")}Z`;

  const here = sampleAt(series, t);
  const px = x(t);
  const flip = px > PL + PW - 90;
  const last = series[endM];
  const xTicks: number[] = [];
  for (let m = 0; m <= endM; m += 5) xTicks.push(m);

  const scrubTo = (e: React.PointerEvent<SVGSVGElement>) => {
    const left = e.currentTarget.getBoundingClientRect().left;
    onScrub(Math.round(Math.min(1, Math.max(0, (e.clientX - left - PL) / PW)) * endM));
  };

  return (
    <div ref={ref} className="sim-timeline">
      <svg
        className="chart"
        width={W}
        height={H}
        viewBox={`0 0 ${W} ${H}`}
        role="slider"
        tabIndex={0}
        aria-label="Game clock"
        aria-valuemin={0}
        aria-valuemax={endM}
        aria-valuenow={Math.round(t)}
        aria-valuetext={`${clock(t)}, Blue gold lead ${fmtGold(here.gold)}, ${favours(here.wp)}`}
        onPointerMove={(e) => (e.pointerType === "mouse" || e.buttons > 0) && !playing && scrubTo(e)}
        onPointerDown={scrubTo}
        onKeyDown={(e) => {
          const d = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
          if (d) {
            e.preventDefault();
            onScrub(Math.min(endM, Math.max(0, Math.round(t) + d)));
          }
        }}
      >
        {splitG.defs}
        {splitW.defs}

        {gTicks.map((v) => (
          <g key={v}>
            <line className={v === 0 ? "base" : "grid"} x1={PL} x2={PL + PW} y1={yG(v)} y2={yG(v)} />
            <text x={PL - 8} y={yG(v) + 4} textAnchor="end">{v === 0 ? "Even" : `${v > 0 ? "+" : "−"}${Math.abs(v) / 1000}k`}</text>
          </g>
        ))}
        <text x={PL} y={G_TOP - 2} className="fill-blue">Blue ahead</text>
        <text x={PL} y={G_TOP + G_H + 13} className="fill-red">Red ahead</text>

        <g className="plot">
          {showBand && <path className="band" d={band} />}
          <path className="fill-blue wash" clipPath={splitG.above} d={closed(goldLine, yG(0))} />
          <path className="fill-red wash" clipPath={splitG.below} d={closed(goldLine, yG(0))} />
          {base && <path className="exp-line" d={path(base, (p) => yG(p.gold))} />}
          <path className="par-line" d={path(series, (p) => yG(p.par))} />
          <path className="line" d={goldLine} />
          <text className="fill-gold" x={x(endM)} y={yG(last.par) - 8} textAnchor="end">Par {fmtGoldK(last.par)}</text>
        </g>

        <line className="grid" x1={PL} x2={PL + PW} y1={L_MID} y2={L_MID} />
        <text x={PL - 8} y={L_MID - 5} textAnchor="end" className="fill-blue">Blue</text>
        <text x={PL - 8} y={L_MID + 14} textAnchor="end" className="fill-red">Red</text>
        {lanes.flatMap(({ side, tags }) =>
          tags.map(({ e, w, cx, row }, i) => {
            const forced = e.kind === "what_if" || e.forced;
            const tone = e.kind === "turning_point" ? "par" : e.kind === "victory" ? "end" : side;
            return (
              <g key={`${side}${i}`} className={`ev-tag ${tone} ${forced ? "forced" : ""}`} transform={`translate(${cx - w / 2},${tagY(side, row)})`}>
                <title>{`${e.clock} ${e.title}. ${e.detail}`}</title>
                <rect width={w} height={TAG_H} rx={4} />
                <text x={w / 2} y={12} textAnchor="middle">{word(e)}</text>
              </g>
            );
          })
        )}

        <line className="base" x1={PL} x2={PL + PW} y1={yW(50)} y2={yW(50)} />
        <line className="grid" x1={PL} x2={PL + PW} y1={W_TOP} y2={W_TOP} />
        <line className="grid" x1={PL} x2={PL + PW} y1={W_TOP + W_H} y2={W_TOP + W_H} />
        <g textAnchor="end">
          <text x={PL - 8} y={W_TOP + 4} className="fill-blue">{50 + wSpan}%</text>
          <text x={PL - 8} y={yW(50) + 4}>50%</text>
          <text x={PL - 8} y={W_TOP + W_H + 4} className="fill-red">{50 + wSpan}%</text>
        </g>
        <text x={PL} y={W_TOP - 8}>Win chance</text>
        <g className="plot">
          <path className="fill-blue wash" clipPath={splitW.above} d={closed(wpLine, yW(50))} />
          <path className="fill-red wash" clipPath={splitW.below} d={closed(wpLine, yW(50))} />
          {base && <path className="exp-line" d={path(base, (p) => yW(p.wp))} />}
          <path className="line" d={wpLine} />
        </g>

        <g textAnchor="middle">
          {xTicks.map((m) => (
            <text key={m} x={x(m)} y={H - 6}>{m}m</text>
          ))}
        </g>

        {playing && <rect className="veil" x={px} y={0} width={Math.max(0, W - px)} height={H - 22} />}

        <g className="playhead">
          <line x1={px} x2={px} y1={G_TOP - 6} y2={G_TOP + G_H} />
          <line x1={px} x2={px} y1={W_TOP} y2={W_TOP + W_H} />
          <circle className={`dot fill-${sideOf(here.gold)}`} cx={px} cy={yG(here.gold)} r="5" />
          <circle className={`dot fill-${sideOf(here.wp, 50)}`} cx={px} cy={yW(here.wp)} r="4.5" />
          <text className="val" x={px + (flip ? -9 : 9)} y={yG(here.gold) - 9} textAnchor={flip ? "end" : "start"}>{fmtGoldK(here.gold)}</text>
          <text className="val" x={px + (flip ? -9 : 9)} y={yW(here.wp) - 9} textAnchor={flip ? "end" : "start"}>{favours(here.wp)}</text>
        </g>
      </svg>
    </div>
  );
}
