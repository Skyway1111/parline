import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  GameSimEvent,
  GameSimResponse,
  GameSimWhatIf,
  MetaPayload,
} from "../api";
import { ChampIcon, fmtGold, fmtGoldK, fmtPP, labelRole, Side } from "../ui";

const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;

export interface SimHandoff {
  blue: string[];
  red: string[];
  label?: string;
}

interface SimPreset {
  id: string;
  label: string;
  subtitle: string;
  blue: string[];
  red: string[];
}

const BUILTIN_PRESETS: SimPreset[] = [
  {
    id: "tempo_vs_scaling",
    label: "Early tempo vs late scaling",
    subtitle: "Blue grabs early gold & drakes 1–2 before Red crosses Par",
    blue: ["Jayce", "Nidalee", "LeBlanc", "Lucian", "Nami"],
    red: ["Ornn", "Ivern", "Azir", "Jinx", "Rell"],
  },
  {
    id: "t1_vs_kc",
    label: "T1 vs KC (2026 pro clash)",
    subtitle: "Rumble/Lee/Syndra early prio into Ornn/Viktor/Lulu scaling",
    blue: ["Rumble", "Lee Sin", "Syndra", "Ezreal", "Leona"],
    red: ["Ornn", "Jarvan IV", "Viktor", "Yunara", "Lulu"],
  },
  {
    id: "pro_even",
    label: "Balanced pro teamfight",
    subtitle: "Razor-thin 50/50 meta clash — ideal for What-If experiments",
    blue: ["KSante", "Vi", "Orianna", "KaiSa", "Rakan"],
    red: ["Renekton", "Sejuani", "Azir", "Xayah", "Nautilus"],
  },
];

const OBJECTIVE_OPTIONS: Array<{ key: string; label: string; minute: number }> = [
  { key: "drake_1", label: "Drake #1 (6m)", minute: 6 },
  { key: "grubs", label: "Void Grubs (8m)", minute: 8 },
  { key: "drake_2", label: "Drake #2 (12m)", minute: 12 },
  { key: "first_tower", label: "First Tower (15m)", minute: 15 },
  { key: "herald", label: "Rift Herald (16m)", minute: 16 },
  { key: "drake_3", label: "Drake #3 (18m)", minute: 18 },
  { key: "drake_4", label: "Drake #4 (23m)", minute: 23 },
  { key: "baron_1", label: "Baron Nashor #1 (25m)", minute: 25 },
  { key: "drake_5", label: "Drake #5 (29m)", minute: 29 },
  { key: "baron_2", label: "Baron Nashor #2 (32m)", minute: 32 },
];

const EVENT_TAG: Record<string, { short: string; badge: string }> = {
  what_if: { short: "⚡", badge: "WHAT-IF" },
  drake: { short: "D", badge: "DRAKE" },
  soul: { short: "S", badge: "SOUL" },
  grubs: { short: "G", badge: "GRUBS" },
  tower: { short: "T", badge: "TOWER" },
  herald: { short: "H", badge: "HERALD" },
  baron: { short: "B", badge: "BARON" },
  elder: { short: "E", badge: "ELDER" },
  turning_point: { short: "⇄", badge: "FLIP" },
  victory: { short: "★", badge: "NEXUS" },
  objective: { short: "O", badge: "OBJ" },
};

function makeId() {
  return `wi_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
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
  const presets = useMemo<SimPreset[]>(() => {
    const extra = (meta.presets ?? []).slice(0, 6).map((p) => ({
      id: p.id,
      label: p.label,
      subtitle: p.subtitle,
      blue: p.blue,
      red: p.red,
    }));
    return [...BUILTIN_PRESETS, ...extra];
  }, [meta.presets]);

  const [blue, setBlue] = useState<string[]>(BUILTIN_PRESETS[0].blue);
  const [red, setRed] = useState<string[]>(BUILTIN_PRESETS[0].red);
  const [presetLabel, setPresetLabel] = useState<string>(BUILTIN_PRESETS[0].label);
  const [whatIfs, setWhatIfs] = useState<GameSimWhatIf[]>([]);
  const [viewMode, setViewMode] = useState<"expected" | "rollout">("expected");
  const [seed, setSeed] = useState<number>(42);

  // Champion picker popover state
  const [editingSlot, setEditingSlot] = useState<{ side: Side; idx: number } | null>(null);
  const [champQ, setChampQ] = useState("");
  const pickerRef = useRef<HTMLDivElement>(null);

  // What-If composer state
  const [wiKind, setWiKind] = useState<GameSimWhatIf["kind"]>("solo_kill");
  const [wiSide, setWiSide] = useState<Side>("blue");
  const [wiRole, setWiRole] = useState<string>("top");
  const [wiMinute, setWiMinute] = useState<number>(5);
  const [wiKills, setWiKills] = useState<number>(1);
  const [wiAmount, setWiAmount] = useState<number>(2500);
  const [wiGoldMode, setWiGoldMode] = useState<"delta" | "set">("set");
  const [wiRoles, setWiRoles] = useState<string[]>(["top", "jng", "mid"]);
  const [wiObj, setWiObj] = useState<string>("drake_1");

  // Simulation payload + chart scrubber state
  const [sim, setSim] = useState<GameSimResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [scrubMin, setScrubMin] = useState<number | null>(null);

  // Handle cross-tab handoff (from Pro Games or Draft Board)
  useEffect(() => {
    if (!handoff) return;
    if (handoff.blue.length === 5 && handoff.red.length === 5) {
      setBlue([...handoff.blue]);
      setRed([...handoff.red]);
      setPresetLabel(handoff.label || "Loaded draft");
      setWhatIfs([]);
      setScrubMin(null);
    }
    onClearHandoff?.();
  }, [handoff, onClearHandoff]);

  // Close champion picker on outside click
  useEffect(() => {
    if (!editingSlot) return;
    const onDown = (e: MouseEvent) => {
      if (pickerRef.current && !pickerRef.current.contains(e.target as Node)) {
        setEditingSlot(null);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [editingSlot]);

  // Fetch simulation whenever draft, what-ifs, mode, or seed changes
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr(null);
    const timer = window.setTimeout(() => {
      api
        .runGameSim({
          blue,
          red,
          what_ifs: whatIfs,
          n_rollouts: 300,
          seed,
          sample_game: viewMode === "rollout",
        })
        .then((res) => {
          if (!alive) return;
          setSim(res);
          setLoading(false);
        })
        .catch((e) => {
          if (!alive) return;
          setErr(String(e));
          setLoading(false);
        });
    }, 55);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [blue, red, whatIfs, seed, viewMode]);

  const activeRun = sim?.scenario ?? null;
  const baseRun = sim?.baseline ?? null;
  const sampled = viewMode === "rollout" ? sim?.sampled_game ?? null : null;
  const hasWhatIfs = Boolean(sim?.delta.has_what_ifs);

  // Unified timeline & events for whichever mode is active
  const horizon = sampled ? sampled.end_minute : activeRun?.horizon ?? 35;
  const activeEvents: GameSimEvent[] = sampled ? sampled.events : activeRun?.events ?? [];
  const defaultScrub = sampled ? Math.min(25, sampled.end_minute) : Math.min(25, activeRun?.summary.script_end_minute ?? 25);
  const inspectedMin = Math.min(horizon, Math.max(0, scrubMin ?? defaultScrub));

  const swapSides = () => {
    setBlue(red);
    setRed(blue);
    setWhatIfs((prev) => prev.map((w) => ({ ...w, side: w.side === "blue" ? "red" : "blue" })));
  };

  const applyPreset = (id: string) => {
    const p = presets.find((x) => x.id === id);
    if (!p) return;
    setBlue([...p.blue]);
    setRed([...p.red]);
    setPresetLabel(p.label);
    setWhatIfs([]);
    setScrubMin(null);
  };

  const pickChampion = (champ: string) => {
    if (!editingSlot) return;
    if (editingSlot.side === "blue") {
      setBlue((prev) => prev.map((c, i) => (i === editingSlot.idx ? champ : c)));
    } else {
      setRed((prev) => prev.map((c, i) => (i === editingSlot.idx ? champ : c)));
    }
    setPresetLabel("Custom draft");
    setEditingSlot(null);
    setChampQ("");
  };

  const filteredChamps = useMemo(() => {
    if (!editingSlot) return [];
    const role = ROLES[editingSlot.idx];
    const pool = new Set(meta.deep_role_pools?.[role] ?? meta.role_pools?.[role] ?? []);
    const taken = new Set([...blue, ...red]);
    const q = champQ.trim().toLowerCase();
    return meta.champions
      .filter((c) => !q || c.toLowerCase().includes(q))
      .sort((a, b) => {
        const aPool = pool.has(a) ? 0 : 1;
        const bPool = pool.has(b) ? 0 : 1;
        if (aPool !== bPool) return aPool - bPool;
        const aTaken = taken.has(a) ? 1 : 0;
        const bTaken = taken.has(b) ? 1 : 0;
        if (aTaken !== bTaken) return aTaken - bTaken;
        return a.localeCompare(b);
      })
      .slice(0, 48);
  }, [editingSlot, meta.champions, meta.role_pools, meta.deep_role_pools, blue, red, champQ]);

  const addCustomWhatIf = () => {
    let item: GameSimWhatIf;
    if (wiKind === "solo_kill") {
      item = {
        id: makeId(),
        kind: "solo_kill",
        side: wiSide,
        role: wiRole,
        minute: wiMinute,
        kills: wiKills,
        enabled: true,
      };
    } else if (wiKind === "gold_lead") {
      const roles = wiRoles.length > 0 ? wiRoles : [...ROLES];
      item = {
        id: makeId(),
        kind: "gold_lead",
        side: wiSide,
        minute: wiMinute,
        amount: wiAmount,
        mode: wiGoldMode,
        roles,
        enabled: true,
      };
    } else if (wiKind === "objective") {
      const metaObj = OBJECTIVE_OPTIONS.find((o) => o.key === wiObj) ?? OBJECTIVE_OPTIONS[0];
      item = {
        id: makeId(),
        kind: "objective",
        side: wiSide,
        minute: metaObj.minute,
        objective: metaObj.key,
        enabled: true,
      };
    } else {
      item = {
        id: makeId(),
        kind: "teamfight",
        side: wiSide,
        minute: wiMinute,
        kills: wiKills,
        enabled: true,
      };
    }
    setWhatIfs((prev) => [...prev, item]);
    setScrubMin(item.minute);
  };

  const addQuickPreset = (preset: Omit<GameSimWhatIf, "id" | "enabled">) => {
    const item: GameSimWhatIf = { ...preset, id: makeId(), enabled: true };
    setWhatIfs((prev) => [...prev, item]);
    setScrubMin(item.minute);
  };

  const toggleWhatIf = (id: string) => {
    setWhatIfs((prev) => prev.map((w) => (w.id === id ? { ...w, enabled: !w.enabled } : w)));
  };

  const removeWhatIf = (id: string) => {
    setWhatIfs((prev) => prev.filter((w) => w.id !== id));
  };

  const toggleRoleInGoldSpread = (r: string) => {
    setWiRoles((prev) =>
      prev.includes(r) ? (prev.length > 1 ? prev.filter((x) => x !== r) : prev) : [...prev, r]
    );
  };

  // Current scrubbed point metrics
  const scrubPoint = useMemo(() => {
    if (sampled) {
      const pt = sampled.timeline[Math.min(inspectedMin, sampled.timeline.length - 1)];
      const basePt = baseRun?.timeline[Math.min(inspectedMin, (baseRun?.timeline.length ?? 1) - 1)];
      return pt
        ? {
            minute: pt.minute,
            gold: pt.gold,
            baseGold: basePt?.gold_mean ?? null,
            par: pt.gold_par,
            winProb: pt.win_prob,
            baseWinProb: basePt?.win_prob ?? null,
            roleGold: pt.role_gold,
          }
        : null;
    }
    if (!activeRun) return null;
    const pt = activeRun.timeline[Math.min(inspectedMin, activeRun.timeline.length - 1)];
    const basePt = baseRun?.timeline[Math.min(inspectedMin, (baseRun?.timeline.length ?? 1) - 1)];
    return pt
      ? {
          minute: pt.minute,
          gold: pt.gold_mean,
          baseGold: basePt?.gold_mean ?? null,
          par: pt.gold_par,
          winProb: pt.win_prob,
          baseWinProb: basePt?.win_prob ?? null,
          roleGold: pt.role_gold,
        }
      : null;
  }, [sampled, activeRun, baseRun, inspectedMin]);

  // Build SVG geometry for Dual Charts
  const chartGeom = useMemo(() => {
    if (!activeRun) return null;
    const W = 760;
    const H_GOLD = 235;
    const H_WP = 148;
    const PL = 52;
    const PR = 18;
    const PT = 18;
    const PB = 26;
    const PW = W - PL - PR;
    const maxM = Math.max(25, horizon);
    const xAt = (m: number) => PL + (Math.min(maxM, Math.max(0, m)) / maxM) * PW;

    // Gold y-domain (symmetric around 0 for crisp visual balance)
    let maxAbs = 3500;
    if (sampled) {
      for (const p of sampled.timeline) {
        maxAbs = Math.max(maxAbs, Math.abs(p.gold), Math.abs(p.gold_par));
      }
    } else {
      for (const p of activeRun.timeline) {
        maxAbs = Math.max(maxAbs, Math.abs(p.gold_p90), Math.abs(p.gold_p10), Math.abs(p.gold_par));
      }
      if (baseRun && hasWhatIfs) {
        for (const p of baseRun.timeline) {
          maxAbs = Math.max(maxAbs, Math.abs(p.gold_mean));
        }
      }
    }
    const yMax = Math.ceil((maxAbs * 1.12) / 1000) * 1000;
    const gTop = PT;
    const gBot = H_GOLD - PB;
    const yGold = (g: number) => gTop + ((yMax - g) / (2 * yMax)) * (gBot - gTop);

    const wTop = 14;
    const wBot = H_WP - 24;
    const yWp = (wp: number) => wTop + ((100 - wp) / 100) * (wBot - wTop);

    const pts = sampled
      ? sampled.timeline.map((p) => ({ m: p.minute, g: p.gold, par: p.gold_par, wp: p.win_prob }))
      : activeRun.timeline.map((p) => ({ m: p.minute, g: p.gold_mean, par: p.gold_par, wp: p.win_prob }));

    const linePath = (arr: Array<[number, number]>) =>
      arr.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

    const areaBetween = (topPts: Array<[number, number]>, botPts: Array<[number, number]>) =>
      `${linePath(topPts)} ${botPts
        .slice()
        .reverse()
        .map(([x, y]) => `L${x.toFixed(1)},${y.toFixed(1)}`)
        .join(" ")} Z`;

    const goldLine = linePath(pts.map((p) => [xAt(p.m), yGold(p.g)]));
    const parLine = linePath(pts.map((p) => [xAt(p.m), yGold(p.par)]));
    const wpLine = linePath(pts.map((p) => [xAt(p.m), yWp(p.wp)]));

    const band90 =
      !sampled && activeRun
        ? areaBetween(
            activeRun.timeline.map((p) => [xAt(p.minute), yGold(p.gold_p90)]),
            activeRun.timeline.map((p) => [xAt(p.minute), yGold(p.gold_p10)])
          )
        : "";
    const band50 =
      !sampled && activeRun
        ? areaBetween(
            activeRun.timeline.map((p) => [xAt(p.minute), yGold(p.gold_p75)]),
            activeRun.timeline.map((p) => [xAt(p.minute), yGold(p.gold_p25)])
          )
        : "";
    const wpBand50 =
      !sampled && activeRun
        ? areaBetween(
            activeRun.timeline.map((p) => [xAt(p.minute), yWp(p.win_prob_p75)]),
            activeRun.timeline.map((p) => [xAt(p.minute), yWp(p.win_prob_p25)])
          )
        : "";

    const baseGoldLine =
      hasWhatIfs && baseRun
        ? linePath(baseRun.timeline.filter((p) => p.minute <= maxM).map((p) => [xAt(p.minute), yGold(p.gold_mean)]))
        : "";
    const baseWpLine =
      hasWhatIfs && baseRun
        ? linePath(baseRun.timeline.filter((p) => p.minute <= maxM).map((p) => [xAt(p.minute), yWp(p.win_prob)]))
        : "";

    // Deduplicate event pin positions along x-axis slightly so simultaneous events stack vertically
    const pinCounts: Record<number, number> = {};
    const pins = activeEvents
      .filter((e) => e.minute <= maxM)
      .map((e) => {
        const idx = pinCounts[e.minute] ?? 0;
        pinCounts[e.minute] = idx + 1;
        const pt = pts[Math.min(e.minute, pts.length - 1)];
        return {
          event: e,
          x: xAt(e.minute),
          yG: yGold(pt?.g ?? 0) - 15 - idx * 17,
          yW: yWp(pt?.wp ?? 50),
        };
      });

    const xTicks: number[] = [];
    for (let m = 0; m <= maxM; m += 5) xTicks.push(m);
    const yTicks = [yMax, yMax / 2, 0, -yMax / 2, -yMax];

    return {
      W,
      H_GOLD,
      H_WP,
      PL,
      PR,
      PW,
      gTop,
      gBot,
      wTop,
      wBot,
      maxM,
      xAt,
      yGold,
      yWp,
      goldLine,
      parLine,
      wpLine,
      band90,
      band50,
      wpBand50,
      baseGoldLine,
      baseWpLine,
      pins,
      xTicks,
      yTicks,
    };
  }, [activeRun, baseRun, sampled, hasWhatIfs, horizon, activeEvents]);

  const handleSvgScrub = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!chartGeom) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const xSvg = ((e.clientX - rect.left) / rect.width) * chartGeom.W;
    const frac = (xSvg - chartGeom.PL) / chartGeom.PW;
    const m = Math.round(Math.min(1, Math.max(0, frac)) * chartGeom.maxM);
    setScrubMin(m);
  };

  const sum = activeRun?.summary;
  const delta = sim?.delta;

  return (
    <div className="stack sim-view">
      {/* Header & Controls Bar */}
      <section className="panel sim-toolbar">
        <div className="row between" style={{ gap: 12 }}>
          <div>
            <h1 className="display sim-title">Game simulator</h1>
            <p className="sm muted">
              Coupled 0m→45m gold curves, objective timeline, and causal What-If sandbox — driven by Parline physics.
            </p>
          </div>
          <div className="row" style={{ gap: 8 }}>
            <select
              className="sim-select"
              aria-label="Load draft preset"
              value=""
              onChange={(e) => e.target.value && applyPreset(e.target.value)}
            >
              <option value="">Presets: {presetLabel}</option>
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
            <button type="button" className="btn-ghost sm" onClick={swapSides}>
              Swap sides
            </button>
            <div className="seg-group" role="tablist" aria-label="Simulation view mode">
              <button
                type="button"
                className={`seg-btn ${viewMode === "expected" ? "active" : ""}`}
                onClick={() => setViewMode("expected")}
              >
                Expected (300 sims)
              </button>
              <button
                type="button"
                className={`seg-btn ${viewMode === "rollout" ? "active" : ""}`}
                onClick={() => setViewMode("rollout")}
              >
                Single game
              </button>
            </div>
            {viewMode === "rollout" && (
              <button
                type="button"
                className="btn-accent sm"
                onClick={() => setSeed((s) => s + 1)}
                title="Roll another stochastic game timeline"
              >
                Re-roll #{seed - 41}
              </button>
            )}
          </div>
        </div>

        {/* Editable 5v5 Draft Strip */}
        <div className="sim-draft-strip">
          <div className="sim-team-row blue">
            <span className="sim-side-pill blue">BLUE</span>
            {ROLES.map((role, idx) => (
              <button
                key={`b-${role}`}
                type="button"
                className={`sim-slot ${editingSlot?.side === "blue" && editingSlot.idx === idx ? "editing" : ""}`}
                onClick={() => {
                  setEditingSlot({ side: "blue", idx });
                  setChampQ("");
                }}
                title={`Click to change Blue ${labelRole(role)}`}
              >
                <ChampIcon name={blue[idx]} size={24} side="blue" />
                <span className="sim-slot-meta">
                  <span className="xs dim">{role.toUpperCase()}</span>
                  <span className="sm strong">{blue[idx]}</span>
                </span>
              </button>
            ))}
          </div>

          <div className="sim-team-row red">
            <span className="sim-side-pill red">RED</span>
            {ROLES.map((role, idx) => (
              <button
                key={`r-${role}`}
                type="button"
                className={`sim-slot ${editingSlot?.side === "red" && editingSlot.idx === idx ? "editing" : ""}`}
                onClick={() => {
                  setEditingSlot({ side: "red", idx });
                  setChampQ("");
                }}
                title={`Click to change Red ${labelRole(role)}`}
              >
                <ChampIcon name={red[idx]} size={24} side="red" />
                <span className="sim-slot-meta">
                  <span className="xs dim">{role.toUpperCase()}</span>
                  <span className="sm strong">{red[idx]}</span>
                </span>
              </button>
            ))}
          </div>

          {editingSlot && (
            <div className="sim-picker-pop" ref={pickerRef}>
              <div className="row between" style={{ marginBottom: 8 }}>
                <span className="xs strong">
                  Pick{" "}
                  <span className={editingSlot.side === "blue" ? "blue" : "red"}>
                    {editingSlot.side.toUpperCase()} {labelRole(ROLES[editingSlot.idx])}
                  </span>
                </span>
                <div className="row" style={{ gap: 6 }}>
                  <button
                    type="button"
                    className="link-btn xs"
                    onClick={() =>
                      onInspectChampion(
                        editingSlot.side === "blue" ? blue[editingSlot.idx] : red[editingSlot.idx],
                        ROLES[editingSlot.idx]
                      )
                    }
                  >
                    Open dossier →
                  </button>
                  <button type="button" className="link-btn xs" onClick={() => setEditingSlot(null)}>
                    Close
                  </button>
                </div>
              </div>
              <input
                type="text"
                autoFocus
                className="sim-input"
                placeholder="Search champion…"
                value={champQ}
                onChange={(e) => setChampQ(e.target.value)}
              />
              <div className="sim-picker-grid">
                {filteredChamps.map((c) => (
                  <button key={c} type="button" className="sim-picker-item" onClick={() => pickChampion(c)}>
                    <ChampIcon name={c} size={20} />
                    <span className="xs">{c}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>

      {err && <div className="panel error">{err}</div>}

      {/* Hero Verdict Strip */}
      {sum && (
        <section className="sim-kpi-grid">
          <div className="panel sim-kpi">
            <span className="xs muted">
              {sampled ? "Simulated victor" : "Projected victor"}
              {loading && <span className="dim"> · updating…</span>}
            </span>
            <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
              <strong
                className={`display sim-kpi-big ${
                  (sampled ? sampled.winner : sum.projected_victor) === "blue" ? "blue" : "red"
                }`}
              >
                {sampled
                  ? `${sampled.winner === "blue" ? "Blue" : "Red"} wins`
                  : `${sum.projected_victor === "blue" ? "Blue" : "Red"} ${Math.max(
                      sum.blue_win_pct,
                      sum.red_win_pct
                    ).toFixed(1)}%`}
              </strong>
              {hasWhatIfs && delta && Math.abs(delta.blue_win_pp) >= 0.1 && (
                <span className={`sim-delta-pill ${delta.blue_win_pp > 0 ? "blue" : "red"}`}>
                  {fmtPP(delta.blue_win_pp)} Blue
                </span>
              )}
            </div>
            <span className="xs muted">
              Pre-game draft: {sim!.draft_physics.pregame_blue_win_pct.toFixed(1)}% Blue ·{" "}
              {hasWhatIfs ? `Baseline ${baseRun!.summary.blue_win_pct.toFixed(1)}%` : `${sim!.n_rollouts} antithetic sims`}
            </span>
          </div>

          <div className="panel sim-kpi">
            <span className="xs muted">Game length & turning point</span>
            <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
              <strong className="display sim-kpi-big num">
                {sampled ? sampled.end_clock : sum.expected_duration_clock}
              </strong>
              {hasWhatIfs && delta && Math.abs(delta.duration_m) >= 0.1 && (
                <span className="sim-delta-pill muted">
                  {delta.duration_m > 0 ? "+" : ""}
                  {delta.duration_m.toFixed(1)}m
                </span>
              )}
            </div>
            <span className="xs muted">
              {sum.turning_point_minute
                ? `Parline inflection at ${sum.turning_point_minute}:00`
                : "No major mid-game lead flip"}
            </span>
          </div>

          <div className="panel sim-kpi">
            <span className="xs muted">Drake sequence & Soul odds</span>
            <div className="row" style={{ gap: 6, marginTop: 2 }}>
              {(sampled
                ? activeEvents
                    .filter((e) => e.kind === "drake" || e.kind === "soul")
                    .map((e) => e.side)
                : sum.drake_sequence
              ).map((side, i) => (
                <span
                  key={i}
                  className={`drake-pip ${side}`}
                  title={`Drake #${i + 1}: ${side === "blue" ? "Blue" : "Red"}`}
                >
                  {i + 1}
                </span>
              ))}
              {sum.drake_sequence.length === 0 && <span className="xs dim">—</span>}
            </div>
            <span className="xs muted">
              Avg {sum.drakes_blue_avg.toFixed(1)}–{sum.drakes_red_avg.toFixed(1)} · Soul:{" "}
              <span className="blue">B {sum.blue_soul_pct.toFixed(0)}%</span> /{" "}
              <span className="red">R {sum.red_soul_pct.toFixed(0)}%</span>
            </span>
          </div>

          <div className="panel sim-kpi">
            <span className="xs muted">Gold curve vs 25m Par</span>
            <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
              <strong className={`display sim-kpi-big num ${sum.gold_at_25 >= 0 ? "blue" : "red"}`}>
                {fmtGoldK(sum.gold_at_25)}
              </strong>
              <span className="xs muted">at 25m</span>
              {hasWhatIfs && delta && Math.abs(delta.gold_at_25) >= 50 && (
                <span className={`sim-delta-pill ${delta.gold_at_25 > 0 ? "blue" : "red"}`}>
                  {fmtGoldK(delta.gold_at_25)}
                </span>
              )}
            </div>
            <span className="xs muted">
              15m {fmtGoldK(sum.gold_at_15)} · Par25{" "}
              <span className="gold">{fmtGoldK(sim!.draft_physics.gold_par_25)}</span> · Baron1{" "}
              {sum.first_baron_blue_pct.toFixed(0)}% B
            </span>
          </div>
        </section>
      )}

      {/* Dual Synchronized Charts Stage */}
      {chartGeom && (
        <section className="panel sim-charts-panel">
          <div className="row between" style={{ marginBottom: 8 }}>
            <div className="row" style={{ gap: 14 }}>
              <span className="sm strong">Gold trajectory & Par line</span>
              <span className="xs muted sim-legend-item">
                <i className="swatch solid-ink" /> {sampled ? "Simulated game" : hasWhatIfs ? "What-If mean" : "Expected gold"}
              </span>
              {hasWhatIfs && (
                <span className="xs muted sim-legend-item">
                  <i className="swatch dash-muted" /> Baseline draft
                </span>
              )}
              <span className="xs muted sim-legend-item">
                <i className="swatch dash-gold" /> Gold Par G*(t)
              </span>
              {!sampled && (
                <span className="xs muted sim-legend-item">
                  <i className="swatch band" /> P25–P75 / P10–P90
                </span>
              )}
            </div>
            <span className="xs dim">Hover or click timeline to inspect per-role gold at any minute</span>
          </div>

          {/* Chart 1: Gold Curve + Par + Event Pins */}
          <svg
            viewBox={`0 0 ${chartGeom.W} ${chartGeom.H_GOLD}`}
            className="sim-svg"
            onMouseMove={handleSvgScrub}
            onClick={handleSvgScrub}
          >
            {/* Horizontal gridlines */}
            {chartGeom.yTicks.map((yv) => {
              const y = chartGeom.yGold(yv);
              return (
                <g key={yv}>
                  <line
                    x1={chartGeom.PL}
                    x2={chartGeom.W - chartGeom.PR}
                    y1={y}
                    y2={y}
                    stroke={yv === 0 ? "var(--border-strong)" : "var(--border)"}
                    strokeWidth={yv === 0 ? 1.2 : 0.8}
                    strokeDasharray={yv === 0 ? undefined : "3 3"}
                  />
                  <text
                    x={chartGeom.PL - 8}
                    y={y + 3.5}
                    textAnchor="end"
                    fontSize="10.5"
                    fill={yv > 0 ? "var(--blue)" : yv < 0 ? "var(--red)" : "var(--text-dim)"}
                  >
                    {yv === 0 ? "0g" : fmtGoldK(yv)}
                  </text>
                </g>
              );
            })}

            {/* Vertical minute ticks */}
            {chartGeom.xTicks.map((m) => (
              <g key={m}>
                <line
                  x1={chartGeom.xAt(m)}
                  x2={chartGeom.xAt(m)}
                  y1={chartGeom.gTop}
                  y2={chartGeom.gBot}
                  stroke="var(--border)"
                  strokeWidth="0.6"
                  opacity="0.55"
                />
                <text
                  x={chartGeom.xAt(m)}
                  y={chartGeom.H_GOLD - 7}
                  textAnchor="middle"
                  fontSize="10.5"
                  fill="var(--text-dim)"
                >
                  {m}m
                </text>
              </g>
            ))}

            {/* MC Confidence fan bands */}
            {chartGeom.band90 && <path d={chartGeom.band90} fill="var(--blue)" opacity="0.07" />}
            {chartGeom.band50 && <path d={chartGeom.band50} fill="var(--blue)" opacity="0.14" />}

            {/* Gold-Par Line */}
            <path
              d={chartGeom.parLine}
              fill="none"
              stroke="var(--gold)"
              strokeWidth="1.9"
              strokeDasharray="6 4"
            />

            {/* Baseline Ghost Curve when What-Ifs are active */}
            {chartGeom.baseGoldLine && (
              <path
                d={chartGeom.baseGoldLine}
                fill="none"
                stroke="var(--text-dim)"
                strokeWidth="1.6"
                strokeDasharray="4 4"
                opacity="0.8"
              />
            )}

            {/* Main Scenario Gold Curve */}
            <path d={chartGeom.goldLine} fill="none" stroke="var(--text)" strokeWidth="2.5" strokeLinejoin="round" />

            {/* Scrubber crosshair */}
            <line
              x1={chartGeom.xAt(inspectedMin)}
              x2={chartGeom.xAt(inspectedMin)}
              y1={chartGeom.gTop}
              y2={chartGeom.gBot}
              stroke="var(--gold)"
              strokeWidth="1.2"
              strokeDasharray="3 3"
            />
            {scrubPoint && (
              <circle
                cx={chartGeom.xAt(inspectedMin)}
                cy={chartGeom.yGold(scrubPoint.gold)}
                r="4.5"
                fill={scrubPoint.gold >= 0 ? "var(--blue)" : "var(--red)"}
                stroke="var(--bg-card)"
                strokeWidth="2"
              />
            )}

            {/* Event Pins on Gold Curve */}
            {chartGeom.pins.map((pin, idx) => {
              const tag = EVENT_TAG[pin.event.kind] ?? EVENT_TAG.objective;
              const isWi = pin.event.kind === "what_if" || pin.event.forced;
              const isTp = pin.event.kind === "turning_point";
              const fill = isWi
                ? "var(--gold)"
                : isTp
                ? "var(--pos)"
                : pin.event.side === "blue"
                ? "var(--blue)"
                : "var(--red)";
              const cy = Math.max(chartGeom.gTop + 9, Math.min(chartGeom.gBot - 9, pin.yG));
              return (
                <g key={idx} style={{ cursor: "pointer" }} onClick={() => setScrubMin(pin.event.minute)}>
                  <title>{`${pin.event.clock} · ${pin.event.title}\n${pin.event.detail}`}</title>
                  <circle cx={pin.x} cy={cy} r="7.5" fill={fill} stroke="var(--bg-card)" strokeWidth="1.5" />
                  <text
                    x={pin.x}
                    y={cy + 3.2}
                    textAnchor="middle"
                    fontSize="8.5"
                    fontWeight="700"
                    fill="#ffffff"
                  >
                    {tag.short}
                  </text>
                </g>
              );
            })}
          </svg>

          {/* Chart 2: Synchronized Blue Win Probability */}
          <div className="row between" style={{ margin: "10px 0 4px" }}>
            <span className="xs strong muted">Win probability over time (Blue % — above 50% favors Blue, below favors Red)</span>
            {scrubPoint && (
              <span className="xs num">
                @{scrubPoint.minute}m:{" "}
                <strong className={scrubPoint.winProb >= 50 ? "blue" : "red"}>
                  {scrubPoint.winProb >= 50
                    ? `Blue ${scrubPoint.winProb.toFixed(1)}%`
                    : `Red ${(100 - scrubPoint.winProb).toFixed(1)}%`}
                </strong>
                {hasWhatIfs && scrubPoint.baseWinProb !== null && (
                  <span className="muted"> ({fmtPP(scrubPoint.winProb - scrubPoint.baseWinProb)} vs baseline)</span>
                )}
              </span>
            )}
          </div>
          <svg
            viewBox={`0 0 ${chartGeom.W} ${chartGeom.H_WP}`}
            className="sim-svg"
            onMouseMove={handleSvgScrub}
            onClick={handleSvgScrub}
          >
            {[80, 50, 20].map((v) => {
              const y = chartGeom.yWp(v);
              return (
                <g key={v}>
                  <line
                    x1={chartGeom.PL}
                    x2={chartGeom.W - chartGeom.PR}
                    y1={y}
                    y2={y}
                    stroke={v === 50 ? "var(--border-strong)" : "var(--border)"}
                    strokeWidth={v === 50 ? 1.2 : 0.7}
                    strokeDasharray={v === 50 ? undefined : "3 3"}
                  />
                  <text x={chartGeom.PL - 8} y={y + 3.5} textAnchor="end" fontSize="10" fill="var(--text-dim)">
                    {v}%
                  </text>
                </g>
              );
            })}

            {chartGeom.xTicks.map((m) => (
              <text
                key={m}
                x={chartGeom.xAt(m)}
                y={chartGeom.H_WP - 6}
                textAnchor="middle"
                fontSize="10"
                fill="var(--text-dim)"
              >
                {m}m
              </text>
            ))}

            {chartGeom.wpBand50 && <path d={chartGeom.wpBand50} fill="var(--pos)" opacity="0.11" />}
            {chartGeom.baseWpLine && (
              <path
                d={chartGeom.baseWpLine}
                fill="none"
                stroke="var(--text-dim)"
                strokeWidth="1.5"
                strokeDasharray="4 4"
                opacity="0.8"
              />
            )}
            <path d={chartGeom.wpLine} fill="none" stroke="var(--blue)" strokeWidth="2.4" strokeLinejoin="round" />

            <line
              x1={chartGeom.xAt(inspectedMin)}
              x2={chartGeom.xAt(inspectedMin)}
              y1={chartGeom.wTop}
              y2={chartGeom.wBot}
              stroke="var(--gold)"
              strokeWidth="1.2"
              strokeDasharray="3 3"
            />
            {scrubPoint && (
              <circle
                cx={chartGeom.xAt(inspectedMin)}
                cy={chartGeom.yWp(scrubPoint.winProb)}
                r="4.5"
                fill={scrubPoint.winProb >= 50 ? "var(--blue)" : "var(--red)"}
                stroke="var(--bg-card)"
                strokeWidth="2"
              />
            )}
          </svg>

          {/* Per-Role Gold Inspector Strip at Scrubbed Minute */}
          {scrubPoint && (
            <div className="sim-role-strip">
              <div className="sim-role-head">
                <span className="xs strong">Role gold diff at {scrubPoint.minute}:00</span>
                <span className="xs muted num">
                  Team{" "}
                  <strong className={scrubPoint.gold >= 0 ? "blue" : "red"}>{fmtGold(scrubPoint.gold)}</strong> · Par{" "}
                  <strong className="gold">{fmtGold(scrubPoint.par)}</strong> ·{" "}
                  <span className={scrubPoint.gold - scrubPoint.par >= 0 ? "blue" : "red"}>
                    {fmtGold(scrubPoint.gold - scrubPoint.par)} vs Par
                  </span>
                </span>
              </div>
              <div className="sim-role-bars">
                {ROLES.map((role, i) => {
                  const val = scrubPoint.roleGold[role] ?? 0;
                  const pct = Math.min(100, (Math.abs(val) / 2200) * 100);
                  return (
                    <div key={role} className="sim-role-bar-card">
                      <div className="row between" style={{ gap: 4 }}>
                        <div className="row" style={{ gap: 4 }}>
                          <ChampIcon name={blue[i]} size={18} side="blue" />
                          <span className="xs muted">{role.toUpperCase()}</span>
                          <ChampIcon name={red[i]} size={18} side="red" />
                        </div>
                        <span className={`xs strong num ${val >= 0 ? "blue" : "red"}`}>{fmtGold(val)}</span>
                      </div>
                      <div className="sim-div-track">
                        <div className="sim-div-mid" />
                        <div
                          className={`sim-div-fill ${val >= 0 ? "blue" : "red"}`}
                          style={{
                            width: `${pct / 2}%`,
                            left: val >= 0 ? "50%" : `${50 - pct / 2}%`,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Two-Column Bottom Workspace: What-If Lab + Play-by-Play Script & Objectives */}
      <section className="sim-bottom-grid">
        {/* Left: What-If Scenario Lab */}
        <div className="panel stack" style={{ gap: 14 }}>
          <div className="row between">
            <div>
              <h2 className="sm strong">What-If Scenario Lab</h2>
              <p className="xs muted">Inject kills, role-spread gold leads, or objective steals — compare causally vs baseline.</p>
            </div>
            {whatIfs.length > 0 && (
              <button type="button" className="link-btn xs" onClick={() => setWhatIfs([])}>
                Clear all ({whatIfs.length})
              </button>
            )}
          </div>

          {/* One-click quick What-If chips */}
          <div className="sim-quick-chips">
            <button
              type="button"
              className="chip-btn"
              onClick={() =>
                addQuickPreset({ kind: "solo_kill", side: "blue", role: "top", minute: 5, kills: 1 })
              }
            >
              ⚡ Blue Top solo kill @ 5m
            </button>
            <button
              type="button"
              className="chip-btn"
              onClick={() =>
                addQuickPreset({ kind: "solo_kill", side: "red", role: "bot", minute: 6, kills: 2 })
              }
            >
              ⚡ Red Bot double kill @ 6m
            </button>
            <button
              type="button"
              className="chip-btn"
              onClick={() =>
                addQuickPreset({
                  kind: "gold_lead",
                  side: "red",
                  minute: 15,
                  amount: 3000,
                  mode: "set",
                  roles: ["top", "mid", "bot"],
                })
              }
            >
              💰 Red +3k @ 15m (Top/Mid/Bot)
            </button>
            <button
              type="button"
              className="chip-btn"
              onClick={() => addQuickPreset({ kind: "objective", side: "red", minute: 6, objective: "drake_1" })}
            >
              🐉 Red gets Early Drake #1
            </button>
            <button
              type="button"
              className="chip-btn"
              onClick={() => addQuickPreset({ kind: "objective", side: "blue", minute: 25, objective: "baron_1" })}
            >
              👑 Blue steals Baron #1
            </button>
          </div>

          {/* Custom What-If Builder */}
          <div className="sim-builder">
            <div className="seg-group" style={{ width: "100%" }}>
              {(
                [
                  ["solo_kill", "Solo kill"],
                  ["gold_lead", "Gold lead"],
                  ["objective", "Objective"],
                  ["teamfight", "Teamfight"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  className={`seg-btn ${wiKind === k ? "active" : ""}`}
                  style={{ flex: 1 }}
                  onClick={() => {
                    setWiKind(k);
                    if (k === "solo_kill") setWiMinute(5);
                    if (k === "gold_lead") setWiMinute(15);
                    if (k === "teamfight") setWiMinute(22);
                  }}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="sim-builder-fields">
              <div className="sim-field">
                <span className="xs muted">Team</span>
                <div className="seg-group">
                  <button
                    type="button"
                    className={`seg-btn ${wiSide === "blue" ? "active blue" : ""}`}
                    onClick={() => setWiSide("blue")}
                  >
                    Blue
                  </button>
                  <button
                    type="button"
                    className={`seg-btn ${wiSide === "red" ? "active red" : ""}`}
                    onClick={() => setWiSide("red")}
                  >
                    Red
                  </button>
                </div>
              </div>

              {wiKind !== "objective" && (
                <div className="sim-field" style={{ flex: 1 }}>
                  <span className="xs muted">Minute: {wiMinute}:00</span>
                  <input
                    type="range"
                    min={wiKind === "solo_kill" ? 2 : 5}
                    max={38}
                    value={wiMinute}
                    onChange={(e) => setWiMinute(Number(e.target.value))}
                  />
                </div>
              )}
            </div>

            {wiKind === "solo_kill" && (
              <div className="sim-builder-fields">
                <div className="sim-field">
                  <span className="xs muted">Role</span>
                  <div className="row" style={{ gap: 4 }}>
                    {ROLES.map((r) => (
                      <button
                        key={r}
                        type="button"
                        className={`pill-toggle ${wiRole === r ? "active" : ""}`}
                        onClick={() => setWiRole(r)}
                      >
                        {r.toUpperCase()}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="sim-field">
                  <span className="xs muted">Kills</span>
                  <div className="row" style={{ gap: 4 }}>
                    {[1, 2, 3].map((k) => (
                      <button
                        key={k}
                        type="button"
                        className={`pill-toggle ${wiKills === k ? "active" : ""}`}
                        onClick={() => setWiKills(k)}
                      >
                        +{k}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {wiKind === "gold_lead" && (
              <div className="stack" style={{ gap: 8 }}>
                <div className="sim-builder-fields">
                  <div className="sim-field" style={{ flex: 1 }}>
                    <span className="xs muted">Gold lead: +{wiAmount.toLocaleString()}g</span>
                    <input
                      type="range"
                      min={500}
                      max={8000}
                      step={250}
                      value={wiAmount}
                      onChange={(e) => setWiAmount(Number(e.target.value))}
                    />
                  </div>
                  <div className="sim-field">
                    <span className="xs muted">Apply as</span>
                    <div className="seg-group">
                      <button
                        type="button"
                        className={`seg-btn ${wiGoldMode === "set" ? "active" : ""}`}
                        onClick={() => setWiGoldMode("set")}
                        title="Pin the gold lead to this exact value at minute t"
                      >
                        Set lead
                      </button>
                      <button
                        type="button"
                        className={`seg-btn ${wiGoldMode === "delta" ? "active" : ""}`}
                        onClick={() => setWiGoldMode("delta")}
                        title="Add on top of the draft's natural trajectory"
                      >
                        +Swing
                      </button>
                    </div>
                  </div>
                </div>
                <div className="sim-field">
                  <div className="row between">
                    <span className="xs muted">Spread across roles</span>
                    <div className="row" style={{ gap: 6 }}>
                      <button type="button" className="link-btn xs" onClick={() => setWiRoles(["top", "jng", "mid", "bot", "sup"])}>
                        All 5
                      </button>
                      <button type="button" className="link-btn xs" onClick={() => setWiRoles(["top", "mid", "bot"])}>
                        Carries
                      </button>
                      <button type="button" className="link-btn xs" onClick={() => setWiRoles(["bot", "sup"])}>
                        Bot/Sup
                      </button>
                    </div>
                  </div>
                  <div className="row" style={{ gap: 5 }}>
                    {ROLES.map((r) => (
                      <button
                        key={r}
                        type="button"
                        className={`pill-toggle ${wiRoles.includes(r) ? "active" : ""}`}
                        onClick={() => toggleRoleInGoldSpread(r)}
                      >
                        {r.toUpperCase()}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {wiKind === "objective" && (
              <div className="sim-field">
                <span className="xs muted">Force objective winner</span>
                <select className="sim-select" value={wiObj} onChange={(e) => setWiObj(e.target.value)}>
                  {OBJECTIVE_OPTIONS.map((o) => (
                    <option key={o.key} value={o.key}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {wiKind === "teamfight" && (
              <div className="sim-field">
                <span className="xs muted">Fight outcome</span>
                <div className="row" style={{ gap: 5 }}>
                  {[
                    [1, "Pick (+1k)"],
                    [2, "Skirmish (+1.7k)"],
                    [3, "Won 5v5 (+2.3k)"],
                    [5, "Clean Ace (+3.6k)"],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      className={`pill-toggle ${wiKills === k ? "active" : ""}`}
                      onClick={() => setWiKills(Number(k))}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <button type="button" className="btn-accent" onClick={addCustomWhatIf}>
              + Add What-If to simulation
            </button>
          </div>

          {/* Active What-If Stack */}
          {whatIfs.length > 0 ? (
            <div className="stack" style={{ gap: 6 }}>
              <span className="xs strong muted">Active scenario interventions</span>
              {whatIfs.map((w) => {
                const applied = sim?.what_ifs_applied.find((x) => x.id === w.id);
                const lbl =
                  applied?.label ||
                  w.label ||
                  `${w.side === "blue" ? "Blue" : "Red"} ${w.kind.replace("_", " ")} @ ${w.minute}m`;
                return (
                  <div key={w.id} className={`sim-wi-item ${w.enabled ? "" : "disabled"}`}>
                    <label className="row" style={{ gap: 8, cursor: "pointer", flex: 1 }}>
                      <input type="checkbox" checked={w.enabled} onChange={() => toggleWhatIf(w.id)} />
                      <span className={`sim-wi-dot ${w.side}`} />
                      <span className="sm">{lbl}</span>
                    </label>
                    <button
                      type="button"
                      className="link-btn xs"
                      aria-label="Remove what-if"
                      onClick={() => removeWhatIf(w.id)}
                    >
                      ×
                    </button>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="xs dim">
              No What-Ifs active — showing pure draft simulation. Click a preset chip above or build a custom event.
            </p>
          )}
        </div>

        {/* Right: Play-by-Play Event Script + Objective Odds */}
        <div className="stack" style={{ gap: 14 }}>
          <div className="panel stack" style={{ gap: 10 }}>
            <div className="row between">
              <div>
                <h2 className="sm strong">
                  {sampled ? `Simulated Game #${seed - 41} Play-by-Play` : "Projected Game Script"}
                </h2>
                <p className="xs muted">Hover or click any event to jump the chart scrubber to that minute.</p>
              </div>
              {sum && (
                <span className="xs muted num">
                  Drakes{" "}
                  <strong className="blue">{sampled ? sampled.drakes[0] : activeEvents.at(-1)?.drakes_after?.[0] ?? 0}</strong>–
                  <strong className="red">{sampled ? sampled.drakes[1] : activeEvents.at(-1)?.drakes_after?.[1] ?? 0}</strong>
                </span>
              )}
            </div>

            <div className="sim-timeline-list">
              {activeEvents.map((ev, i) => {
                const tag = EVENT_TAG[ev.kind] ?? EVENT_TAG.objective;
                const isSelected = ev.minute === inspectedMin;
                return (
                  <button
                    key={`${ev.minute}-${ev.kind}-${i}`}
                    type="button"
                    className={`sim-ev-row ${ev.kind} ${isSelected ? "selected" : ""}`}
                    onMouseEnter={() => setScrubMin(ev.minute)}
                    onClick={() => setScrubMin(ev.minute)}
                  >
                    <span className="sim-ev-clock num xs">{ev.clock}</span>
                    <span
                      className={`sim-ev-badge ${
                        ev.kind === "what_if" || ev.forced
                          ? "gold"
                          : ev.kind === "turning_point"
                          ? "pos"
                          : ev.side
                      }`}
                    >
                      {tag.badge}
                    </span>
                    <span className="sim-ev-body">
                      <span className="sm strong">{ev.title}</span>
                      <span className="xs muted">{ev.detail}</span>
                    </span>
                    <span className="sim-ev-right num xs">
                      <strong className={ev.win_prob_after >= 50 ? "blue" : "red"}>
                        {ev.win_prob_after >= 50
                          ? `B ${ev.win_prob_after.toFixed(0)}%`
                          : `R ${(100 - ev.win_prob_after).toFixed(0)}%`}
                      </strong>
                      <span className="dim">
                        {ev.drakes_after[0]}–{ev.drakes_after[1]} D
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Objective Probability Breakdown */}
          {activeRun && baseRun && (
            <div className="panel stack" style={{ gap: 8 }}>
              <div className="row between">
                <h2 className="sm strong">Objective Control Forecast</h2>
                <span className="xs muted">Blue % vs Red % across {sim!.n_rollouts} rollouts</span>
              </div>
              <div className="sim-obj-table">
                {activeRun.objectives.map((o) => {
                  const baseO = baseRun.objectives.find((x) => x.key === o.key);
                  const shift = baseO ? o.blue_pct - baseO.blue_pct : 0;
                  return (
                    <div key={o.key} className="sim-obj-row">
                      <span className="xs strong sim-obj-name">
                        {o.label} <span className="dim">({o.minute}m)</span>
                      </span>
                      <span className="xs num blue" style={{ width: 42, textAlign: "right" }}>
                        {o.blue_pct.toFixed(0)}%
                      </span>
                      <div className="sim-tug-bar">
                        <div className="sim-tug-blue" style={{ width: `${o.blue_pct}%` }} />
                        <div className="sim-tug-mid" />
                      </div>
                      <span className="xs num red" style={{ width: 42 }}>
                        {(100 - o.blue_pct).toFixed(0)}%
                      </span>
                      {hasWhatIfs && (
                        <span
                          className={`xs num sim-obj-shift ${
                            Math.abs(shift) < 0.5 ? "dim" : shift > 0 ? "blue" : "red"
                          }`}
                        >
                          {Math.abs(shift) < 0.5 ? "—" : fmtPP(shift)}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
