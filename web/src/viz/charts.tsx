import { ReactNode, useId } from "react";
import { labelRole } from "../ui";
import { fmt, Group, Measure, niceTicks, polarity, Row, rowKey, SERIES, SeriesKey, valueOf } from "./query";

/** Every colour a chart may use. In the app these are the live theme variables; a card bakes the same tokens to hex so it exports standalone. */
export interface Palette {
  bg: string;
  panel: string;
  elev: string;
  rule: string;
  ruleStrong: string;
  text: string;
  muted: string;
  dim: string;
  pos: string;
  neg: string;
  gold: string;
  goldInk: string;
  blue: string;
  red: string;
}

export const APP: Palette = {
  bg: "var(--bg)",
  panel: "var(--bg-card)",
  elev: "var(--bg-elev)",
  rule: "var(--border)",
  ruleStrong: "var(--border-strong)",
  text: "var(--text)",
  muted: "var(--text-muted)",
  dim: "var(--text-dim)",
  pos: "var(--pos)",
  neg: "var(--neg)",
  gold: "var(--gold)",
  goldInk: "var(--gold-ink)",
  blue: "var(--blue)",
  red: "var(--red)",
};

// Mirrors :root in styles.css
export const CARD: Record<"dark" | "light", Palette> = {
  dark: { bg: "#121614", panel: "#171c1a", elev: "#212825", rule: "#29312d", ruleStrong: "#3d4842", text: "#e9ede9", muted: "#a3aea8", dim: "#7c8882", pos: "#3cc4b4", neg: "#d9619a", gold: "#d9a520", goldInk: "#e2b540", blue: "#4f9bf5", red: "#f0604f" },
  light: { bg: "#f3f5f1", panel: "#fbfcfa", elev: "#eaede7", rule: "#dde2da", ruleStrong: "#b9c2b8", text: "#17211e", muted: "#55625b", dim: "#6e7a74", pos: "#0b8478", neg: "#a3295f", gold: "#c9960a", goldInk: "#8a6500", blue: "#1f6fe5", red: "#d63a2f" },
};

export const FONT = '"Archivo Variable", system-ui, sans-serif';
const NARROW = { fontStretch: "86%" } as const;

export interface ChartBase {
  T: Palette;
  icon: (champion: string) => string | undefined;
  width: number;
  height: number;
  x?: number;
  y?: number;
  /** Type and mark scale: 1 in the app, larger on a card that will be read on a phone. */
  scale?: number;
  hover?: string | null;
  focus?: string | null;
  onHover?: (key: string | null) => void;
  onPick?: (row: Row) => void;
}

const tone = (T: Palette, p: "pos" | "neg" | "flat") => (p === "pos" ? T.pos : p === "neg" ? T.neg : T.text);

function Frame({ c, children, label }: { c: ChartBase; children: (clip: string) => ReactNode; label: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className="viz-chart" x={c.x} y={c.y} width={c.width} height={c.height} viewBox={`0 0 ${c.width} ${c.height}`} fontFamily={FONT} role="img" aria-label={label} onPointerLeave={() => c.onHover?.(null)}>
      <defs>
        <clipPath id={id} clipPathUnits="objectBoundingBox">
          <rect width="1" height="1" rx="0.22" />
        </clipPath>
      </defs>
      {children(`url(#${id})`)}
    </svg>
  );
}

export function Icon({ c, clip, name, x, y, size }: { c: ChartBase; clip: string; name: string; x: number; y: number; size: number }) {
  const href = c.icon(name);
  return (
    <>
      <rect x={x} y={y} width={size} height={size} rx={size * 0.22} fill={c.T.elev} />
      {href && <image href={href} x={x} y={y} width={size} height={size} clipPath={clip} preserveAspectRatio="xMidYMid slice" />}
    </>
  );
}

/** A value axis along the bottom: gridlines, round ticks, the reference line, and what each end means. */
function ValueAxis({ T, m, x, ticks, top, bottom, left, right, s }: { T: Palette; m: Measure; x: (v: number) => number; ticks: number[]; top: number; bottom: number; left: number; right: number; s: number }) {
  return (
    <g fontSize={11 * s} fill={T.muted} style={NARROW}>
      {ticks.map((v) => (
        <g key={v}>
          <line x1={x(v)} x2={x(v)} y1={top} y2={bottom} stroke={v === (m.zero ?? 0) ? T.ruleStrong : T.rule} />
          <text x={x(v)} y={bottom + 15 * s} textAnchor="middle" fill={v === m.zero ? T.text : T.muted}>{fmt(v, m.unit, true)}</text>
        </g>
      ))}
      {m.ends && right - left > 240 * s && (
        <>
          <text x={left} y={bottom + 31 * s} fill={T.dim}>{m.ends[0]}</text>
          <text x={right} y={bottom + 31 * s} textAnchor="end" fill={T.dim}>{m.ends[1]}</text>
        </>
      )}
    </g>
  );
}

function valueScale(values: number[], m: Measure, left: number, right: number) {
  const base = m.zero ?? 0;
  const lo = Math.min(base, ...values);
  const hi = Math.max(base, ...values);
  const pad = (hi - lo || 1) * 0.04;
  const d0 = lo < base ? lo - pad : lo;
  const d1 = hi > base ? hi + pad : hi;
  return { base, x: (v: number) => left + ((v - d0) / (d1 - d0 || 1)) * (right - left), ticks: niceTicks(d0, d1, Math.max(1, Math.min(5, Math.floor((right - left) / 64)))) };
}

/** One bar per champion, growing from the reference line, already in rank order. */
export function RankChart({ rows, m, startRank = 1, ...c }: ChartBase & { rows: Row[]; m: Measure; startRank?: number }) {
  const { T, width: W, height: H } = c;
  const s = c.scale ?? 1;
  const axisH = (m.ends ? 40 : 24) * s;
  const rowH = (H - axisH) / Math.max(1, rows.length);
  const values = rows.map((r) => valueOf(r, m)!);
  const hasNeg = values.some((v) => v < (m.zero ?? 0));
  const nameW = Math.min(250 * s, W * 0.36);
  const left = nameW + (hasNeg ? 62 * s : 8);
  const right = W - 62 * s;
  const { base, x, ticks } = valueScale(values, m, left, right);
  const iconS = Math.min(26 * s, rowH - 6);
  const barH = Math.min(12 * s, rowH * 0.4);

  return (
    <Frame c={c} label={`${m.label}, ranked`}>
      {(clip) => (
        <>
          <ValueAxis T={T} m={m} x={x} ticks={ticks} top={0} bottom={H - axisH} left={left} right={right} s={s} />
          {rows.map((r, i) => {
            const k = rowKey(r);
            const v = values[i];
            const on = c.hover === k || c.focus === k;
            const x0 = Math.min(x(base), x(v));
            const w = Math.max(2, Math.abs(x(v) - x(base)));
            return (
              <g key={k} className="move" style={{ transform: `translateY(${i * rowH}px)`, cursor: c.onPick ? "pointer" : undefined }} onPointerEnter={() => c.onHover?.(k)} onClick={() => c.onPick?.(r)}>
                <rect width={W} height={rowH} fill={on ? T.elev : "transparent"} rx={6} />
                <text x={20 * s} y={rowH / 2 + 4 * s} textAnchor="end" fontSize={11.5 * s} fill={T.dim} style={NARROW}>{startRank + i}</text>
                <Icon c={c} clip={clip} name={r.champion} x={30 * s} y={(rowH - iconS) / 2} size={iconS} />
                <text x={30 * s + iconS + 9 * s} y={rowH / 2 + 4.5 * s} fontSize={13.5 * s} fontWeight={c.focus === k ? 750 : 600} fill={T.text}>
                  {r.champion}
                  <tspan dx={7 * s} fontSize={11.5 * s} fontWeight={400} fill={T.muted}>{labelRole(r.role)}</tspan>
                </text>
                <rect className="bar" x={x0} y={(rowH - barH) / 2} width={w} height={barH} rx={Math.min(3, barH / 2)} fill={tone(T, polarity(v, m))} opacity={polarity(v, m) === "flat" ? 0.82 : 1} />
                <text x={v < base ? x0 - 7 * s : x0 + w + 7 * s} y={rowH / 2 + 4.5 * s} textAnchor={v < base ? "end" : "start"} fontSize={12.5 * s} fontWeight={650} fill={T.text} style={NARROW}>
                  {fmt(v, m.unit)}
                </text>
              </g>
            );
          })}
        </>
      )}
    </Frame>
  );
}

/** One row per slice: every member as a dot on a shared axis, the slice mean as a heavy tick. */
export function GroupChart({ groups, m, onDrill, ...c }: ChartBase & { groups: Group[]; m: Measure; onDrill?: (group: Group) => void }) {
  const { T, width: W, height: H } = c;
  const s = c.scale ?? 1;
  const axisH = (m.ends ? 40 : 24) * s;
  const rowH = (H - axisH) / Math.max(1, groups.length);
  const left = Math.min(210 * s, W * 0.3);
  const right = W - 78 * s;
  const all = groups.flatMap((g) => g.rows.map((r) => valueOf(r, m)!));
  const { x, ticks } = valueScale(all, m, left + 10 * s, right - 10 * s);
  const hovered = groups.flatMap((g) => g.rows).find((r) => rowKey(r) === c.hover);

  return (
    <Frame c={c} label={`${m.label} by group`}>
      {() => (
        <>
          <ValueAxis T={T} m={m} x={x} ticks={ticks} top={0} bottom={H - axisH} left={left + 10 * s} right={right - 10 * s} s={s} />
          {groups.map((g, i) => {
            const cy = rowH / 2;
            const p = polarity(g.stats.mean, m);
            return (
              <g key={g.key} className="move" style={{ transform: `translateY(${i * rowH}px)` }}>
                {i > 0 && <line x1={0} x2={W} stroke={T.rule} />}
                <g style={{ cursor: onDrill ? "pointer" : undefined }} onClick={() => onDrill?.(g)}>
                  <rect width={left} height={rowH} fill="transparent" />
                  <text x={0} y={cy + 1 * s} fontSize={13.5 * s} fontWeight={650} fill={T.text}>{g.label}</text>
                  <text x={0} y={cy + 16 * s} fontSize={11.5 * s} fill={T.muted} style={NARROW}>{g.stats.n} {g.stats.n === 1 ? "champion" : "champions"}</text>
                </g>
                {g.rows.map((r) => {
                  const k = rowKey(r);
                  const on = c.hover === k || c.focus === k;
                  return (
                    <circle key={k} className="move" r={(on ? 6 : 4.5) * s} cy={cy} style={{ transform: `translateX(${x(valueOf(r, m)!)}px)`, cursor: c.onPick ? "pointer" : undefined }} fill={T.text} fillOpacity={on ? 1 : 0.3} stroke={T.panel} strokeWidth={on ? 2 : 0} onPointerEnter={() => c.onHover?.(k)} onClick={() => c.onPick?.(r)} />
                  );
                })}
                <line className="move" y1={cy - rowH * 0.3} y2={cy + rowH * 0.3} style={{ transform: `translateX(${x(g.stats.mean)}px)` }} stroke={tone(T, p)} strokeWidth={3 * s} strokeLinecap="round" />
                <text x={W} y={cy + 4.5 * s} textAnchor="end" fontSize={13.5 * s} fontWeight={700} fill={T.text} style={NARROW}>{fmt(g.stats.mean, m.unit)}</text>
              </g>
            );
          })}
          {hovered && (() => {
            const gi = groups.findIndex((g) => g.rows.includes(hovered));
            const hx = x(valueOf(hovered, m)!);
            const end = hx > right - 120 * s;
            return (
              <text x={hx + (end ? -10 : 10) * s} y={gi * rowH + rowH / 2 - 9 * s} textAnchor={end ? "end" : "start"} fontSize={12 * s} fontWeight={650} fill={T.text} paintOrder="stroke" stroke={T.panel} strokeWidth={4} strokeLinejoin="round" pointerEvents="none">
                {hovered.champion} {fmt(valueOf(hovered, m), m.unit)}
              </text>
            );
          })()}
        </>
      )}
    </Frame>
  );
}

interface Box {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}
const overlaps = (a: Box, b: Box) => a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;

/** Two measures against each other. Dot area is 2026 picks; a focused slice stays in ink while the rest recede. */
export function ScatterChart({
  rows,
  mx,
  my,
  inFocus,
  ...c
}: ChartBase & { rows: Row[]; mx: Measure; my: Measure; inFocus?: (r: Row) => boolean }) {
  const { T, width: W, height: H } = c;
  const s = c.scale ?? 1;
  const pts = rows.filter((r) => valueOf(r, mx) != null && valueOf(r, my) != null);
  const L = 58 * s;
  const R = W - 16 * s;
  const TOP = 26 * s;
  const B = H - (mx.ends ? 58 : 42) * s;
  const span = (m: Measure) => {
    const vs = pts.map((r) => valueOf(r, m)!);
    const lo = Math.min(...vs, m.zero ?? Infinity);
    const hi = Math.max(...vs, m.zero ?? -Infinity);
    const pad = (hi - lo || 1) * 0.07;
    return [lo - pad, hi + pad];
  };
  const [x0, x1] = pts.length ? span(mx) : [0, 1];
  const [y0, y1] = pts.length ? span(my) : [0, 1];
  const x = (v: number) => L + ((v - x0) / (x1 - x0)) * (R - L);
  const y = (v: number) => B - ((v - y0) / (y1 - y0)) * (B - TOP);
  const dense = Math.min(1, W / (700 * s));
  const radius = (r: Row) => (3.5 + Math.min(10, Math.sqrt(r.n_2026) * 0.2) * dense) * s;

  // Name the edges of the cloud and the most-played champions, skipping any label that would sit on another
  const by = (f: (r: Row) => number) => [...pts].sort((a, b) => f(a) - f(b));
  const bx = by((r) => valueOf(r, mx)!);
  const byy = by((r) => valueOf(r, my)!);
  const wanted = [...pts.filter((r) => rowKey(r) === c.focus || rowKey(r) === c.hover), ...bx.slice(0, 3), ...bx.slice(-3), ...byy.slice(0, 3), ...byy.slice(-3), ...by((r) => -r.n_2026).slice(0, 8)];
  const placed: Array<{ r: Row; box: Box; end: boolean }> = [];
  for (const r of wanted) {
    if (placed.some((p) => p.r === r) || (inFocus && !inFocus(r) && rowKey(r) !== c.hover)) continue;
    const cx = x(valueOf(r, mx)!);
    const cy = y(valueOf(r, my)!);
    const w = r.champion.length * 6.4 * s;
    const end = cx + radius(r) + 6 * s + w > R;
    const bx0 = end ? cx - radius(r) - 5 * s - w : cx + radius(r) + 5 * s;
    const box = { x0: bx0, x1: bx0 + w, y0: cy - 7 * s, y1: cy + 7 * s };
    if (!placed.some((p) => overlaps(p.box, box))) placed.push({ r, box, end });
  }

  return (
    <Frame c={c} label={`${my.label} against ${mx.label}`}>
      {() => (
        <>
          <g fontSize={11 * s} fill={T.muted} style={NARROW}>
            {niceTicks(x0, x1, 6).map((v) => (
              <g key={`x${v}`}>
                <line x1={x(v)} x2={x(v)} y1={TOP} y2={B} stroke={T.rule} />
                <text x={x(v)} y={B + 15 * s} textAnchor="middle">{fmt(v, mx.unit, true)}</text>
              </g>
            ))}
            {niceTicks(y0, y1, 5).map((v) => (
              <g key={`y${v}`}>
                <line x1={L} x2={R} y1={y(v)} y2={y(v)} stroke={T.rule} />
                <text x={L - 8 * s} y={y(v) + 4 * s} textAnchor="end">{fmt(v, my.unit, true)}</text>
              </g>
            ))}
            {mx.zero !== undefined && <line x1={x(mx.zero)} x2={x(mx.zero)} y1={TOP} y2={B} stroke={T.ruleStrong} strokeDasharray="5 4" />}
            {my.zero !== undefined && <line x1={L} x2={R} y1={y(my.zero)} y2={y(my.zero)} stroke={T.ruleStrong} strokeDasharray="5 4" />}
            <text x={L} y={12 * s} fontSize={12 * s} fontWeight={650} fill={T.text} style={{ fontStretch: "100%" }}>
              {my.label}
              {my.ends && <tspan fontWeight={400} fill={T.dim} dx={8 * s}>up: {my.ends[1].toLowerCase()}</tspan>}
            </text>
            <text x={(L + R) / 2} y={B + 33 * s} textAnchor="middle" fontSize={12 * s} fontWeight={650} fill={T.text} style={{ fontStretch: "100%" }}>{mx.label}</text>
            {mx.ends && R - L > 420 * s && (
              <>
                <text x={L} y={B + 33 * s} fill={T.dim}>{mx.ends[0]}</text>
                <text x={R} y={B + 33 * s} textAnchor="end" fill={T.dim}>{mx.ends[1]}</text>
              </>
            )}
          </g>
          {pts.map((r) => {
            const k = rowKey(r);
            const on = c.hover === k || c.focus === k;
            const lit = !inFocus || inFocus(r);
            return (
              <g key={k} className="move" style={{ transform: `translate(${x(valueOf(r, mx)!)}px, ${y(valueOf(r, my)!)}px)`, cursor: c.onPick ? "pointer" : undefined }} onPointerEnter={() => c.onHover?.(k)} onClick={() => c.onPick?.(r)}>
                <circle r={radius(r) + 4} fill="transparent" />
                <circle className="dot" r={radius(r)} fill={T.text} fillOpacity={on ? 1 : lit ? (inFocus ? 0.8 : 0.42) : 0.1} stroke={on ? T.text : T.panel} strokeWidth={on ? 2 : 1.5} strokeOpacity={on ? 0.35 : 1} />
              </g>
            );
          })}
          <g fontSize={12 * s} fontWeight={650} fill={T.text} paintOrder="stroke" stroke={T.panel} strokeWidth={3.5} strokeLinejoin="round" pointerEvents="none">
            {placed.map(({ r, box, end }) => (
              <text key={rowKey(r)} className="move" x={0} y={4 * s} textAnchor={end ? "end" : "start"} style={{ transform: `translate(${end ? box.x1 : box.x0}px, ${(box.y0 + box.y1) / 2}px)` }}>{r.champion}</text>
            ))}
          </g>
        </>
      )}
    </Frame>
  );
}

/** A measure at 15, 25, 30 and 35 minutes: one faint line per champion, slice means in heavy ink with their names at the end. */
export function TimeChart({
  rows,
  series,
  groups,
  inFocus,
  ...c
}: ChartBase & { rows: Row[]; series: SeriesKey; groups?: Array<{ key: string; label: string; rows: Row[] }>; inFocus?: (r: Row) => boolean }) {
  const { T, width: W, height: H } = c;
  const s = c.scale ?? 1;
  const S = SERIES[series];
  const ms = S.minutes.map((minute) => ({ minute, m: S.of(minute) }));
  const m0 = ms[0].m;
  const L = 58 * s;
  const R = W - (groups ? 150 : 110) * s;
  const TOP = 14 * s;
  const B = H - 30 * s;
  const all = rows.flatMap((r) => ms.map(({ m }) => valueOf(r, m)!));
  const lo = Math.min(m0.zero ?? Infinity, ...all);
  const hi = Math.max(m0.zero ?? -Infinity, ...all);
  const pad = (hi - lo || 1) * 0.06;
  const x = (minute: number) => L + ((minute - 15) / 20) * (R - L);
  const y = (v: number) => B - ((v - (lo - pad)) / (hi - lo + 2 * pad)) * (B - TOP);
  const line = (vals: number[]) => `M${vals.map((v, i) => `${x(ms[i].minute).toFixed(1)},${y(v).toFixed(1)}`).join("L")}`;
  const mean = (rs: Row[]) => ms.map(({ m }) => rs.reduce((a, r) => a + valueOf(r, m)!, 0) / rs.length);

  // End labels for slice means, nudged apart so they never stack
  const ends = (groups ?? []).map((g) => ({ g, vals: mean(g.rows) })).sort((a, b) => a.vals[3] - b.vals[3]);
  let floor = Infinity;
  const labelY = new Map<string, number>();
  for (const e of ends) {
    floor = Math.min(y(e.vals[3]), floor - 14 * s);
    labelY.set(e.g.key, floor);
  }
  const marked = rows.filter((r) => rowKey(r) === c.hover || rowKey(r) === c.focus);

  return (
    <Frame c={c} label={`${S.label} from 15 to 35 minutes`}>
      {() => (
        <>
          <g fontSize={11 * s} fill={T.muted} style={NARROW}>
            {niceTicks(lo - pad, hi + pad, 5).map((v) => (
              <g key={v}>
                <line x1={L} x2={R} y1={y(v)} y2={y(v)} stroke={v === m0.zero ? T.ruleStrong : T.rule} strokeDasharray={v === m0.zero ? "5 4" : undefined} />
                <text x={L - 8 * s} y={y(v) + 4 * s} textAnchor="end" fill={v === m0.zero ? T.text : T.muted}>{fmt(v, m0.unit, true)}</text>
              </g>
            ))}
            {ms.map(({ minute }) => (
              <text key={minute} x={x(minute)} y={B + 18 * s} textAnchor="middle">{minute}m</text>
            ))}
          </g>
          {rows.map((r) => {
            const k = rowKey(r);
            const d = line(ms.map(({ m }) => valueOf(r, m)!));
            const lit = !inFocus || inFocus(r);
            return (
              <g key={k} style={{ cursor: c.onPick ? "pointer" : undefined }} onPointerEnter={() => c.onHover?.(k)} onClick={() => c.onPick?.(r)}>
                <path d={d} fill="none" stroke={T.text} strokeOpacity={lit ? (inFocus ? 0.45 : groups ? 0.1 : 0.2) : 0.04} strokeWidth={1.2 * s} strokeLinejoin="round" />
                <path d={d} fill="none" stroke="transparent" strokeWidth={9} />
              </g>
            );
          })}
          {ends.map(({ g, vals }) => {
            const dim = inFocus && !g.rows.some(inFocus);
            return (
              <g key={g.key} opacity={dim ? 0.25 : 1} pointerEvents="none">
                <path d={line(vals)} fill="none" stroke={T.panel} strokeWidth={5 * s} strokeLinejoin="round" />
                <path d={line(vals)} fill="none" stroke={T.text} strokeWidth={2.2 * s} strokeLinejoin="round" strokeLinecap="round" />
                <circle cx={x(35)} cy={y(vals[3])} r={3.5 * s} fill={T.text} />
                <path d={`M${x(35) + 5 * s},${y(vals[3])}L${x(35) + 14 * s},${labelY.get(g.key)}`} stroke={T.ruleStrong} fill="none" />
                <text x={x(35) + 18 * s} y={labelY.get(g.key)! + 4 * s} fontSize={12 * s} fontWeight={650} fill={T.text}>
                  {g.label}
                  <tspan dx={6 * s} fontWeight={400} fill={T.muted} style={NARROW}>{fmt(vals[3], m0.unit, true)}</tspan>
                </text>
              </g>
            );
          })}
          {marked.map((r) => {
            const vals = ms.map(({ m }) => valueOf(r, m)!);
            const col = tone(T, polarity(vals[3], m0));
            return (
              <g key={rowKey(r)} pointerEvents="none">
                <path d={line(vals)} fill="none" stroke={T.panel} strokeWidth={6 * s} strokeLinejoin="round" />
                <path d={line(vals)} fill="none" stroke={col} strokeWidth={2.6 * s} strokeLinejoin="round" strokeLinecap="round" />
                {vals.map((v, i) => (
                  <circle key={i} cx={x(ms[i].minute)} cy={y(v)} r={4 * s} fill={col} stroke={T.panel} strokeWidth={2} />
                ))}
                {!groups && (
                  <text x={x(35) + 10 * s} y={y(vals[3]) + 4 * s} fontSize={12.5 * s} fontWeight={700} fill={T.text} paintOrder="stroke" stroke={T.panel} strokeWidth={4} strokeLinejoin="round">
                    {r.champion}
                    <tspan dx={6 * s} fontWeight={400} fill={T.muted} style={NARROW}>{fmt(vals[3], m0.unit, true)}</tspan>
                  </text>
                )}
                {groups && (
                  <text x={x(25)} y={y(vals[1]) - 10 * s} textAnchor="middle" fontSize={12.5 * s} fontWeight={700} fill={T.text} paintOrder="stroke" stroke={T.panel} strokeWidth={4} strokeLinejoin="round">
                    {r.champion}
                  </text>
                )}
              </g>
            );
          })}
        </>
      )}
    </Frame>
  );
}
