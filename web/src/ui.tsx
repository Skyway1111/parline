import { createContext, ReactNode, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { AssetsManifest } from "./api";

/** Runs a state change as a view transition, so the browser cross-fades the page and slides shared marks. */
export function withTransition(update: () => void) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) update();
  else document.startViewTransition(() => flushSync(update));
}

/** Live pixel width of whatever the returned ref is attached to, so charts draw at 1:1 and type never scales. */
export function useWidth(fallback = 960) {
  const [width, setWidth] = useState(fallback);
  const observer = useRef<ResizeObserver | null>(null);
  const ref = useCallback((el: Element | null) => {
    observer.current?.disconnect();
    if (!el) return;
    observer.current = new ResizeObserver(([e]) => e.contentRect.width > 0 && setWidth(Math.round(e.contentRect.width)));
    observer.current.observe(el);
  }, []);
  return [ref, width] as const;
}

export const AssetsContext = createContext<AssetsManifest>({ champions: {}, items: {}, teams: {} });

export type Side = "blue" | "red";
export const SIDE_NAME: Record<Side, string> = { blue: "Blue", red: "Red" };

const ROLE_LABEL: Record<string, string> = {
  top: "Top",
  jng: "Jungle",
  jungle: "Jungle",
  mid: "Mid",
  bot: "Bot",
  bottom: "Bot",
  sup: "Support",
  support: "Support",
};

const UNIT_LABEL: Record<string, string> = {
  top_jng: "Top + Jungle",
  mid_jng: "Mid + Jungle",
  bot_sup: "Bot + Support",
  jng_sup: "Jungle + Support",
  top_jng_mid_trio: "Topside trio",
  "top+jng+mid": "Topside trio",
  cross_role: "Cross-role",
  sup_vs_bot: "Support vs Bot",
  jng_vs_mid: "Jungle vs Mid",
};

export function labelRole(r: string): string {
  return ROLE_LABEL[r.toLowerCase()] ?? r;
}

export function labelUnit(u: string): string {
  return UNIT_LABEL[u] ?? u.replace(/_/g, " ");
}

/** API labels arrive in Title Case; the interface speaks sentence case. */
export const sentence = (s: string) => s.replace(/(?<=[\s-])[A-Z](?=[a-z])/g, (c) => c.toLowerCase());

const sign = (v: number) => (v > 0 ? "+" : v < 0 ? "−" : "");

export function fmtSigned(v: number | null | undefined, suffix = ""): string {
  if (v == null || Number.isNaN(v)) return "—";
  const r = Math.round(v);
  return `${sign(r)}${Math.abs(r).toLocaleString()}${suffix}`;
}

export const fmtGold = (v: number | null | undefined) => fmtSigned(v, "g");

export function fmtGoldK(v: number): string {
  const a = Math.abs(v);
  return a >= 1000 ? `${sign(v)}${(a / 1000).toFixed(1)}k` : fmtSigned(v);
}

export function fmtPP(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  const clean = Math.abs(v) < 0.05 ? 0 : v;
  return `${sign(clean)}${Math.abs(clean).toFixed(1)}pp`;
}

export function fmtDur(sec: number): string {
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}

export function fmtDate(iso: string, withYear = false): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en", {
    month: "short",
    day: "numeric",
    year: withYear ? "numeric" : undefined,
  });
}

/** Which side a Blue-perspective value favours. */
export const sideOf = (v: number, even = 0): Side => (v >= even ? "blue" : "red");

export function ChampIcon({ name, size = 24, side }: { name: string; size?: number; side?: Side }) {
  const assets = useContext(AssetsContext);
  const [failed, setFailed] = useState(false);
  const src = assets.champions[name];
  const box = { width: size, height: size };

  if (!src || failed) {
    return (
      <span className={`icon-fallback ${side ?? ""}`} style={{ ...box, fontSize: Math.max(9, Math.round(size * 0.42)) }} title={name}>
        {name.slice(0, 2)}
      </span>
    );
  }
  return (
    <img
      src={src}
      alt={name}
      title={name}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      className={`champ-icon ${side ?? ""}`}
      style={box}
    />
  );
}

export function ChampChip({
  name,
  size = 22,
  side,
  onClick,
}: {
  name: string;
  size?: number;
  side?: Side;
  onClick?: () => void;
}) {
  const body = (
    <>
      <ChampIcon name={name} size={size} side={side} />
      <span>{name}</span>
    </>
  );
  return onClick ? (
    <button type="button" className="entity-inline" onClick={onClick}>
      {body}
    </button>
  ) : (
    <span className="entity-inline">{body}</span>
  );
}

/** Splash art lives beside the square icon on the same CDN, keyed by the icon's file name. */
export function useChampSplash(name: string): string | undefined {
  const key = useContext(AssetsContext).champions[name]?.match(/\/([^/]+)\.png$/)?.[1];
  return key && `https://ddragon.leagueoflegends.com/cdn/img/champion/splash/${key}_0.jpg`;
}

export function InfoTip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState({ left: 12, top: 60, below: false });
  const ref = useRef<HTMLSpanElement>(null);

  const updatePos = () => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const popW = Math.min(248, window.innerWidth - 24);
    const left = Math.max(12, Math.min(window.innerWidth - popW - 12, rect.left + rect.width / 2 - popW / 2));
    const below = rect.top < 110;
    setPos({ left, top: below ? rect.bottom + 8 : rect.top - 8, below });
  };

  useEffect(() => {
    if (!open) return;
    updatePos();
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    window.addEventListener("scroll", updatePos, true);
    window.addEventListener("resize", updatePos);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      window.removeEventListener("scroll", updatePos, true);
      window.removeEventListener("resize", updatePos);
    };
  }, [open]);

  return (
    <span
      ref={ref}
      className="info-tip"
      tabIndex={0}
      role="button"
      aria-label={text}
      aria-expanded={open}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onClick={(e) => {
        e.stopPropagation();
        setOpen((v) => !v);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          setOpen((v) => !v);
        } else if (e.key === "Escape") {
          setOpen(false);
        }
      }}
    >
      ?
      {open && (
        <span className="info-tip-pop" style={{ left: pos.left, top: pos.top, transform: pos.below ? "none" : "translateY(-100%)" }}>
          {text}
        </span>
      )}
    </span>
  );
}

export function Stat({
  label,
  tip,
  value,
  sub,
  tone,
}: {
  label: string;
  tip?: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: Side | "pos" | "neg" | "gold";
}) {
  return (
    <div className="stat">
      <div className="stat-lbl">
        {label}
        {tip && <InfoTip text={tip} />}
      </div>
      <div className={`stat-val ${tone ?? ""}`}>{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

/** Two clip rects splitting a chart at `y`, so one area can be washed in a different hue above and below par. */
export function useSplit(y: number, w: number, h: number) {
  const id = useId().replace(/:/g, "");
  return {
    above: `url(#${id}a)`,
    below: `url(#${id}b)`,
    defs: (
      <>
        <clipPath id={`${id}a`}>
          <rect width={w} height={y} />
        </clipPath>
        <clipPath id={`${id}b`}>
          <rect y={y} width={w} height={h} />
        </clipPath>
      </>
    ),
  };
}

/** Even-gold win % from 10 to 40 minutes, with the gold par printed under each tick. Marks morph when the position changes. */
export function ScalingCurve({
  points,
  tone,
}: {
  points: Array<{ minute: number; win: number; par: number }>;
  tone: "side" | "self";
}) {
  const [up, down] = tone === "side" ? ["blue", "red"] : ["pos", "neg"];
  const wins = points.map((p) => p.win);
  const lo = Math.min(44, Math.floor((Math.min(...wins, 50) - 1) / 2) * 2);
  const hi = Math.max(56, Math.ceil((Math.max(...wins, 50) + 1) / 2) * 2);
  const x = (m: number) => 62 + ((m - 10) / 30) * 448;
  const y = (w: number) => 132 - ((w - lo) / (hi - lo)) * 104;
  const y50 = y(50);
  const split = useSplit(y50, 540, 178);
  if (points.length < 2) return null;
  const line = `M${points.map((p) => `${x(p.minute)},${y(p.win)}`).join("L")}`;
  const area = `${line}L${x(points[points.length - 1].minute)},${y50}L${x(points[0].minute)},${y50}Z`;

  return (
    <svg className="chart" viewBox="0 0 540 178" role="img" aria-label="Win rate at even gold by game minute, with gold par">
      {split.defs}
      <line className="grid" x1="44" x2="528" y1="28" y2="28" />
      <line className="grid" x1="44" x2="528" y1="132" y2="132" />
      <g textAnchor="end">
        <text x="38" y="32">{hi}%</text>
        <text x="38" y="136">{lo}%</text>
        <text className="fill-gold" x="38" y="170">Par</text>
        <g className="move" style={{ transform: `translateY(${y50}px)` }}>
          <line className="base" x1="44" x2="528" />
          <text x="38" y="4">50%</text>
        </g>
      </g>
      <g className="plot" textAnchor="middle">
        <path className={`fill-${up} wash`} clipPath={split.above} d={area} />
        <path className={`fill-${down} wash`} clipPath={split.below} d={area} />
        <path className="line" d={line} />
        {points.map((p) => (
          <g key={p.minute}>
            <g className="move" style={{ transform: `translate(${x(p.minute)}px, ${y(p.win)}px)` }}>
              <circle className={`dot fill-${p.win >= 50 ? up : down}`} r="4.5" />
              <text className="val" y="-10">{p.win.toFixed(1)}</text>
            </g>
            <text x={x(p.minute)} y="152">{p.minute}m</text>
            <text className={`fill-${p.par <= 0 ? up : down}`} x={x(p.minute)} y="170">{fmtGoldK(p.par)}</text>
          </g>
        ))}
      </g>
    </svg>
  );
}

/** Dual Gold-Par curve from 10 to 40 minutes: Individual Role Gold-Par (4v4 equal) vs Team Gold-Par (5v5). */
export function GoldParCurve({
  points,
  roleLabel,
}: {
  points: Array<{ minute: number; teamPar: number; rolePar: number }>;
  roleLabel: string;
}) {
  if (points.length < 2) return null;
  const allG = points.flatMap((p) => [p.teamPar, p.rolePar]);
  const maxAbs = Math.max(400, Math.ceil((Math.max(...allG.map(Math.abs)) + 80) / 200) * 200);
  const x = (m: number) => 62 + ((m - 10) / 30) * 448;
  // Positive gold needed goes UP; negative (deficit tolerated) goes DOWN
  const y = (g: number) => 80 - (g / maxAbs) * 52;
  const y0 = 80;
  const split = useSplit(y0, 540, 194);
  const roleLine = `M${points.map((p) => `${x(p.minute)},${y(p.rolePar)}`).join("L")}`;
  const teamLine = `M${points.map((p) => `${x(p.minute)},${y(p.teamPar)}`).join("L")}`;
  const roleArea = `${roleLine}L${x(points[points.length - 1].minute)},${y0}L${x(points[0].minute)},${y0}Z`;

  return (
    <svg className="chart" viewBox="0 0 540 194" role="img" aria-label="Team gold par versus individual role gold par by game minute">
      {split.defs}
      <line className="grid" x1="44" x2="528" y1="28" y2="28" />
      <line className="grid" x1="44" x2="528" y1="132" y2="132" />
      <line className="base" x1="44" x2="528" y1={y0} y2={y0} />
      <g textAnchor="end">
        <text x="38" y="32">{fmtGoldK(maxAbs)}</text>
        <text x="38" y={y0 + 4}>0g</text>
        <text x="38" y="136">{fmtGoldK(-maxAbs)}</text>
        <text x="38" y="170" style={{ fill: "var(--text)", fontWeight: 600 }}>{roleLabel}</text>
        <text className="fill-gold" x="38" y="186">Team</text>
      </g>
      <g className="plot" textAnchor="middle">
        <path className="fill-neg wash" clipPath={split.above} d={roleArea} />
        <path className="fill-pos wash" clipPath={split.below} d={roleArea} />
        <path className="par-line" d={teamLine} />
        <path className="line" d={roleLine} />
        {points.map((p) => (
          <g key={p.minute}>
            <g className="move" style={{ transform: `translate(${x(p.minute)}px, ${y(p.teamPar)}px)` }}>
              <circle className="dot fill-gold" r="3.2" />
            </g>
            <g className="move" style={{ transform: `translate(${x(p.minute)}px, ${y(p.rolePar)}px)` }}>
              <circle className={`dot fill-${p.rolePar <= 0 ? "pos" : "neg"}`} r="4.2" />
            </g>
            <text x={x(p.minute)} y="152">{p.minute}m</text>
            <text className={`fill-${p.rolePar <= 0 ? "pos" : "neg"}`} x={x(p.minute)} y="170" style={{ fontWeight: 600 }}>
              {fmtGoldK(p.rolePar)}
            </text>
            <text className={`fill-${p.teamPar <= 0 ? "pos" : "neg"}`} x={x(p.minute)} y="186" opacity="0.82">
              {fmtGoldK(p.teamPar)}
            </text>
          </g>
        ))}
      </g>
    </svg>
  );
}

/** Row-sized gold story: Blue's lead from 0 to 15 to 25 minutes, and the gold dash it had to clear at 25. */
export function ParSpark({ gd15, gd25, par25 }: { gd15: number; gd25: number | null; par25: number }) {
  const max = Math.max(2500, Math.abs(gd15), Math.abs(gd25 ?? 0), Math.abs(par25));
  const y = (v: number) => 15 - (v / max) * 12;
  const split = useSplit(15, 76, 30);
  const end = gd25 == null ? { x: 34, v: gd15 } : { x: 62, v: gd25 };
  const line = `2,15 34,${y(gd15)}${gd25 == null ? "" : ` 62,${y(gd25)}`}`;
  const area = `${line} ${end.x},15`;
  return (
    <svg className="parspark" width="76" height="30" viewBox="0 0 76 30" aria-hidden="true">
      {split.defs}
      <line x1="0" x2="76" y1="15" y2="15" stroke="var(--border-strong)" />
      <g className="plot">
        <polygon className="fill-blue" opacity="0.28" clipPath={split.above} points={area} />
        <polygon className="fill-red" opacity="0.28" clipPath={split.below} points={area} />
        <polyline points={line} fill="none" stroke="var(--text)" strokeWidth="1.5" strokeLinejoin="round" />
        {gd25 != null && <line x1="55" x2="74" y1={y(par25)} y2={y(par25)} stroke="var(--gold)" strokeWidth="2.5" strokeLinecap="round" />}
        <circle className={`fill-${sideOf(end.v)}`} cx={end.x} cy={y(end.v)} r="3" />
      </g>
    </svg>
  );
}
