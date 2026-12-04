import { VisualizerRow } from "../api";
import { labelRole, sentence } from "../ui";

export type Row = VisualizerRow;
export type Unit = "gold" | "cost" | "pct" | "pp" | "int" | "num" | "sec";
export const ROLES = ["top", "jng", "mid", "bot", "sup"];
export const rowKey = (r: { champion: string; role: string }) => `${r.champion}|${r.role}`;

export interface Measure {
  key: keyof Row & string;
  label: string;
  family: string;
  unit: Unit;
  /** Reference line: 0g of par, 50% of win rate. */
  zero?: number;
  /** Which side of the reference line is good for the champion. Unset means neither. */
  good?: "low" | "high";
  /** What the low and high ends mean, in the reader's words. */
  ends?: readonly [string, string];
}

const PAR = { family: "Gold par", unit: "gold", zero: 0, good: "low", ends: ["Wins from behind", "Has to be ahead"] } as const;
const EVEN = { family: "Even-gold win rate", unit: "pct", zero: 50, good: "high", ends: ["Weak at even gold", "Strong at even gold"] } as const;
const PRO = { family: "Pro results", zero: 0, good: "high" } as const;

export const MEASURES: Measure[] = [
  { key: "role_par_15m", label: "Role par at 15m", ...PAR },
  { key: "role_par_25m", label: "Role par at 25m", ...PAR },
  { key: "role_par_30m", label: "Role par at 30m", ...PAR },
  { key: "role_par_35m", label: "Role par at 35m", ...PAR },
  { key: "team_par_25m", label: "Team par at 25m", ...PAR },
  { key: "team_par_35m", label: "Team par at 35m", ...PAR },
  { key: "even_15m", label: "Even-gold win at 15m", ...EVEN },
  { key: "even_25m", label: "Even-gold win at 25m", ...EVEN },
  { key: "even_30m", label: "Even-gold win at 30m", ...EVEN },
  { key: "even_35m", label: "Even-gold win at 35m", ...EVEN },
  { key: "scaling_slope", label: "Scaling, 15m to 35m", family: "Even-gold win rate", unit: "pp", zero: 0, ends: ["Early tempo", "Late scaler"] },
  { key: "volatility_spread_g", label: "Draft volatility", family: "Draft spread", unit: "cost", ends: ["Same in any draft", "Depends on the draft"] },
  { key: "comp_swing_g", label: "Swing between team shapes", family: "Draft spread", unit: "cost" },
  { key: "ideal_role_par_25m", label: "Par in its best spot", family: "Draft spread", unit: "gold", zero: 0, good: "low" },
  { key: "worst_role_par_25m", label: "Par in its worst spot", family: "Draft spread", unit: "gold", zero: 0, good: "low" },
  { key: "deconf_wr_all", label: "Win rate vs skill, 2024 to 2026", unit: "pp", ...PRO, ends: ["Underperforms", "Outperforms"] },
  { key: "deconf_wr_26", label: "Win rate vs skill, 2026", unit: "pp", ...PRO, ends: ["Underperforms", "Outperforms"] },
  { key: "late_wr_all", label: "Late games (34m+) vs skill", unit: "pp", ...PRO, ends: ["Falls off late", "Owns late games"] },
  { key: "gd15_all", label: "Lane gold at 15m, 2024 to 2026", unit: "gold", ...PRO, ends: ["Concedes lane", "Wins lane"] },
  { key: "gd15_26", label: "Lane gold at 15m, 2026", unit: "gold", ...PRO, ends: ["Concedes lane", "Wins lane"] },
  { key: "n_2026", label: "2026 picks", family: "Pro results", unit: "int" },
  { key: "bans_2026", label: "2026 bans", family: "Pro results", unit: "int" },
  { key: "item_cost", label: "Build cost", family: "Kit", unit: "cost" },
  { key: "gold_elasticity", label: "Gold elasticity", family: "Kit", unit: "num" },
  { key: "combat_range", label: "Combat range", family: "Kit", unit: "int" },
  { key: "attack_range", label: "Attack range", family: "Kit", unit: "int" },
  { key: "aoe_cc_sec", label: "Area crowd control", family: "Kit", unit: "sec" },
  { key: "mobility_score", label: "Mobility", family: "Kit", unit: "num" },
  { key: "tank_shred_ratio", label: "Tank shred", family: "Kit", unit: "num" },
  { key: "ally_shield_heal_10s", label: "Ally shield and heal", family: "Kit", unit: "int" },
];
export const NOTES: Record<string, string> = {
  "Gold par": "Below even, the champion can trail by that much and still be 50/50.",
  "Even-gold win rate": "5v5 win rate when both teams hold the same gold.",
  "Draft spread": "How far the par at 25m moves between the champion's best and worst draft.",
  "Pro results": "What pros did with it, after removing team and player skill.",
  Kit: "From the game files and the combat calculator.",
};
export const measureOf = (key: string) => MEASURES.find((m) => m.key === key) ?? MEASURES[1];
export const FAMILIES = [...new Set(MEASURES.map((m) => m.family))];
export const valueOf = (r: Row, m: Measure): number | null => {
  const v = r[m.key];
  return typeof v === "number" && !Number.isNaN(v) ? v : null;
};

/** The two measures that exist at every milestone, for the over-time view and the heat card. */
export const SERIES = {
  role_par: { label: "Role par", minutes: [15, 25, 30, 35], of: (m: number) => measureOf(`role_par_${m}m`) },
  even: { label: "Even-gold win rate", minutes: [15, 25, 30, 35], of: (m: number) => measureOf(`even_${m}m`) },
} as const;
export type SeriesKey = keyof typeof SERIES;

export function fmt(v: number | null | undefined, unit: Unit, compact = false): string {
  if (v == null || Number.isNaN(v)) return "—";
  const a = Math.abs(v);
  const s = v > 0 ? "+" : v < 0 ? "−" : "";
  // Compact is for axis ticks and tight labels: no unit suffix on gold and points, no trailing ".0"
  const dp = (x: number, d: number) => (compact ? x.toFixed(d).replace(/\.0+$/, "") : x.toFixed(d));
  const gold = compact && a >= 1000 ? `${dp(a / 1000, a >= 10000 ? 0 : 1)}k` : `${Math.round(a).toLocaleString()}${compact ? "" : "g"}`;
  if (unit === "gold") return `${s}${gold}`;
  if (unit === "cost") return gold;
  if (unit === "pct") return `${dp(v, 1)}%`;
  if (unit === "pp") return `${s}${dp(a, 1)}${compact ? "" : "pp"}`;
  if (unit === "sec") return `${v.toFixed(1)}s`;
  if (unit === "int") return Math.round(v).toLocaleString();
  return v.toFixed(2);
}

/** Whether a value sits on the good or bad side of the measure's reference line. */
export function polarity(v: number, m: Measure): "pos" | "neg" | "flat" {
  if (!m.good || m.zero === undefined || v === m.zero) return "flat";
  return v > m.zero === (m.good === "high") ? "pos" : "neg";
}

export interface Dimension {
  key: string;
  label: string;
  of: (r: Row) => string;
  name: (value: string) => string;
}
const archetype = (v: string) => sentence(v.replace(/_/g, " ").replace(/\b(ad|ap)\b/g, (x) => x.toUpperCase()).replace(/\bsup\b/, "support").replace(/^[a-z]/, (c) => c.toUpperCase()));
export const DIMENSIONS: Dimension[] = [
  { key: "role", label: "Role", of: (r) => r.role, name: labelRole },
  { key: "archetype", label: "Archetype", of: (r) => r.archetype, name: archetype },
  { key: "curve_shape", label: "Power curve", of: (r) => r.curve_shape, name: sentence },
  { key: "meta_tag", label: "Type", of: (r) => r.meta_tag, name: sentence },
  { key: "fight", label: "Place in fights", of: (r) => (r.is_frontliner ? "Frontline" : "Backline"), name: (v) => v },
  { key: "main", label: "Main or off role", of: (r) => (r.is_primary ? "Main role" : "Off role"), name: (v) => v },
];
export const dimensionOf = (key: string) => DIMENSIONS.find((d) => d.key === key) ?? DIMENSIONS[0];

export type Filter =
  | { type: "is"; dim: string; values: string[] }
  | { type: "cmp"; measure: string; op: "min" | "max"; value: number }
  | { type: "not"; champions: string[] };

/** One filter per field: adding a second on the same field replaces the first. */
export const filterId = (f: Filter) => (f.type === "is" ? `is:${f.dim}` : f.type === "cmp" ? `cmp:${f.measure}:${f.op}` : "not");

export function describeFilter(f: Filter): string {
  if (f.type === "is") {
    const d = dimensionOf(f.dim);
    return `${d.label}: ${f.values.map(d.name).join(", ")}`;
  }
  if (f.type === "not") return `Without ${f.champions.join(", ")}`;
  const m = measureOf(f.measure);
  return `${m.label} ${f.op === "min" ? "at least" : "at most"} ${fmt(f.value, m.unit)}`;
}

export function passes(r: Row, f: Filter): boolean {
  if (f.type === "is") return f.values.includes(dimensionOf(f.dim).of(r));
  if (f.type === "not") return !f.champions.includes(r.champion);
  const v = valueOf(r, measureOf(f.measure));
  return v != null && (f.op === "min" ? v >= f.value : v <= f.value);
}
export const applyFilters = (rows: Row[], filters: Filter[]) => rows.filter((r) => filters.every((f) => passes(r, f)));

export interface Summary {
  n: number;
  mean: number;
  median: number;
  min: number;
  max: number;
}
export function summarize(values: number[]): Summary | null {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return { n: s.length, mean: s.reduce((a, b) => a + b, 0) / s.length, median: s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2, min: s[0], max: s[s.length - 1] };
}

export interface Group {
  key: string;
  label: string;
  rows: Row[];
  stats: Summary;
}
/** Rows bucketed by a dimension, each with the measure summarised, ordered by mean. */
export function groupRows(rows: Row[], dim: Dimension, m: Measure, dir: "asc" | "desc"): Group[] {
  const buckets = new Map<string, Row[]>();
  for (const r of rows) {
    if (valueOf(r, m) == null) continue;
    const k = dim.of(r);
    buckets.set(k, [...(buckets.get(k) ?? []), r]);
  }
  return [...buckets]
    .map(([key, rs]) => ({ key, label: dim.name(key), rows: rs, stats: summarize(rs.map((r) => valueOf(r, m)!))! }))
    .sort((a, b) => (dir === "asc" ? a.stats.mean - b.stats.mean : b.stats.mean - a.stats.mean));
}

export function ranked(rows: Row[], m: Measure, dir: "asc" | "desc"): Row[] {
  return rows.filter((r) => valueOf(r, m) != null).sort((a, b) => (dir === "asc" ? valueOf(a, m)! - valueOf(b, m)! : valueOf(b, m)! - valueOf(a, m)!));
}

export function correlation(rows: Row[], x: Measure, y: Measure): number | null {
  const pts = rows.map((r) => [valueOf(r, x), valueOf(r, y)]).filter((p): p is [number, number] => p[0] != null && p[1] != null);
  if (pts.length < 3) return null;
  const mx = pts.reduce((a, p) => a + p[0], 0) / pts.length;
  const my = pts.reduce((a, p) => a + p[1], 0) / pts.length;
  const sxy = pts.reduce((a, p) => a + (p[0] - mx) * (p[1] - my), 0);
  const sxx = pts.reduce((a, p) => a + (p[0] - mx) ** 2, 0);
  const syy = pts.reduce((a, p) => a + (p[1] - my) ** 2, 0);
  return sxx && syy ? sxy / Math.sqrt(sxx * syy) : null;
}

/** Evenly spaced round ticks covering [lo, hi]. */
export function niceTicks(lo: number, hi: number, target = 5): number[] {
  const span = hi - lo || 1;
  const raw = span / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => span / s <= target + 1) ?? 10 * mag;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step) out.push(Math.abs(v) < step * 1e-6 ? 0 : v);
  return out;
}
