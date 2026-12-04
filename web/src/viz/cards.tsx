import { ReactNode, Ref, useId } from "react";
import { VisualizerChampionCard, VisualizerCurvePt } from "../api";
import { labelRole, sentence } from "../ui";
import { FONT, Icon, Palette } from "./charts";
import { dimensionOf, fmt, Measure, measureOf, niceTicks, polarity, ROLES, Row, SERIES, SeriesKey, valueOf } from "./query";

export interface CardCtx {
  T: Palette;
  icon: (champion: string) => string | undefined;
  splash: (champion: string) => string | undefined;
  svgRef: Ref<SVGSVGElement>;
  title?: string;
  sub?: string;
}
export type Basis = "role_par" | "team_par" | "even_win_pct";

const NARROW = { fontStretch: "72%" } as const;
const NUM = { fontStretch: "84%" } as const;
const archetype = dimensionOf("archetype").name;
/** Largest type size at which `text` set in the condensed display cut still fits `room` pixels. */
const fit = (text: string, max: number, room: number) => Math.min(max, Math.floor(room / (Math.max(4, text.length) * 0.44)));
const chartBase = (c: CardCtx) => ({ T: c.T, icon: c.icon, width: 0, height: 0 });

function Card({ c, w, h, children }: { c: CardCtx; w: number; h: number; children: (clip: string, id: string) => ReactNode }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg ref={c.svgRef} className={`viz-card ${h > w ? "tall" : ""}`} viewBox={`0 0 ${w} ${h}`} xmlns="http://www.w3.org/2000/svg" fontFamily={FONT}>
      <defs>
        <clipPath id={id} clipPathUnits="objectBoundingBox">
          <rect width="1" height="1" rx="0.22" />
        </clipPath>
      </defs>
      <rect width={w} height={h} fill={c.T.bg} />
      {children(`url(#${id})`, id)}
    </svg>
  );
}

function Brand({ T, x, y, kicker }: { T: Palette; x: number; y: number; kicker: string }) {
  return (
    <g>
      <line x1={x} x2={x + 22} y1={y} y2={y} stroke={T.text} strokeWidth={2.2} />
      <circle cx={x + 14.5} cy={y - 8} r={3.7} fill={T.gold} />
      <text x={x + 32} y={y + 2} fill={T.text} fontSize={25} fontWeight={700} style={{ fontStretch: "70%" }}>Parline</text>
      <text x={x + 112} y={y + 1} fill={T.muted} fontSize={14.5}>{kicker}</text>
    </g>
  );
}

function Foot({ T, w, h, left, right }: { T: Palette; w: number; h: number; left: string; right?: string }) {
  return (
    <g fontSize={12.5} fill={T.dim}>
      <line x1={44} x2={w - 44} y1={h - 46} y2={h - 46} stroke={T.rule} />
      <text x={44} y={h - 20}>{left}</text>
      {right && <text x={w - 44} y={h - 20} textAnchor="end">{right}</text>}
    </g>
  );
}

/** Wide card chrome: brand line, headline, standfirst, then a ruled body. */
function Sheet({ c, w, h, kicker, tag, title, sub, foot, footRight, children }: { c: CardCtx; w: number; h: number; kicker: string; tag?: string; title: string; sub: string; foot: string; footRight?: string; children: (clip: string) => ReactNode }) {
  const { T } = c;
  const head = c.title || title;
  return (
    <Card c={c} w={w} h={h}>
      {(clip) => (
        <>
          <Brand T={T} x={44} y={50} kicker={kicker} />
          {tag && <text x={w - 44} y={51} textAnchor="end" fill={T.muted} fontSize={14.5}>{tag}</text>}
          <text x={44} y={120} fill={T.text} fontSize={fit(head, 58, w - 88)} fontWeight={750} style={NARROW}>{head}</text>
          <text x={44} y={152} fill={T.muted} fontSize={17}>{c.sub || sub}</text>
          <rect x={44} y={178} width={w - 88} height={h - 178 - 62} rx={14} fill={T.panel} stroke={T.rule} />
          {children(clip)}
          <Foot T={T} w={w} h={h} left={foot} right={footRight} />
        </>
      )}
    </Card>
  );
}

/** Splash art bled off one edge and faded into the page, as on the champion dossier. */
function Splash({ T, id, href, x, w, h, from }: { T: Palette; id: string; href?: string; x: number; w: number; h: number; from: "left" | "right" }) {
  const gid = `${id}${from}`;
  return (
    <g>
      <defs>
        <linearGradient id={`${gid}h`} x1={from === "left" ? 0 : 1} x2={from === "left" ? 1 : 0} y1="0" y2="0">
          <stop offset="0" stopColor={T.bg} stopOpacity="1" />
          <stop offset="0.3" stopColor={T.bg} stopOpacity="0.9" />
          <stop offset="0.75" stopColor={T.bg} stopOpacity="0.3" />
          <stop offset="1" stopColor={T.bg} stopOpacity="0.1" />
        </linearGradient>
        <linearGradient id={`${gid}v`} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={T.bg} stopOpacity="0.3" />
          <stop offset="0.45" stopColor={T.bg} stopOpacity="0" />
          <stop offset="1" stopColor={T.bg} stopOpacity="1" />
        </linearGradient>
        <clipPath id={`${gid}c`}>
          <rect x={x} width={w} height={h} />
        </clipPath>
      </defs>
      {href && <image href={href} x={x} y={-10} width={w} height={h + 30} preserveAspectRatio="xMidYMin slice" clipPath={`url(#${gid}c)`} />}
      {/* The fades overshoot the clip, unclipped, so its antialiased edge never shows the art through */}
      <rect x={x - 2} y={-2} width={w + 4} height={h + 4} fill={`url(#${gid}h)`} />
      <rect x={x - 2} y={-2} width={w + 4} height={h + 4} fill={`url(#${gid}v)`} />
    </g>
  );
}

const pick = (basis: Basis) => (p: VisualizerCurvePt) => p[basis];
const BASIS: Record<Basis, { unit: "gold" | "pct"; zero: number; title: (role: string) => string; note: (champ: string, role: string) => string }> = {
  role_par: { unit: "gold", zero: 0, title: (r) => `${r} gold par, 10m to 40m`, note: (c, r) => `How far ${c} can trail the enemy ${r.toLowerCase()} and still be even, with the other four lanes level.` },
  team_par: { unit: "gold", zero: 0, title: () => "Team gold par, 10m to 40m", note: (c) => `How far ${c}'s team can trail on gold and still be even.` },
  even_win_pct: { unit: "pct", zero: 50, title: () => "Win rate at even gold, 10m to 40m", note: () => "5v5 win rate when both teams hold the same gold." },
};

/** Shared plot for the champion and head-to-head cards: a few named curves over the seven milestones. */
function Curves({ T, x, y, w, h, basis, curves }: { T: Palette; x: number; y: number; w: number; h: number; basis: Basis; curves: Array<{ name: string; pts: VisualizerCurvePt[]; color: string; dash?: boolean; fill?: number; labelAt: "above" | "below" }> }) {
  const B = BASIS[basis];
  const minutes = curves[0].pts.map((p) => p.minute);
  const vals = curves.map((cv) => cv.pts.map(pick(basis)));
  const flat = [...vals.flat(), B.zero];
  const pad = (Math.max(...flat) - Math.min(...flat) || 1) * 0.16;
  const ticks = niceTicks(Math.min(...flat) - pad, Math.max(...flat) + pad, 5);
  const lo = Math.min(ticks[0], Math.min(...flat) - pad);
  const hi = Math.max(ticks[ticks.length - 1], Math.max(...flat) + pad);
  const sx = (i: number) => x + (i / (minutes.length - 1)) * w;
  const sy = (v: number) => y + ((hi - v) / (hi - lo)) * h;
  const pts = (vs: number[]) => vs.map((v, i) => `${sx(i).toFixed(1)},${sy(v).toFixed(1)}`).join(" ");
  const f = (v: number) => fmt(v, B.unit, true);

  // Value labels at 10, 15, 25, 30 and 40 minutes; a label gives way if an earlier curve already claimed the spot
  const taken: Array<[number, number]> = [];
  const labels = curves.flatMap((cv, ci) =>
    [0, 1, 3, 4, minutes.length - 1].flatMap((i) => {
      const ly = sy(vals[ci][i]) + (cv.labelAt === "below" ? 23 : -13);
      if (taken.some(([ti, ty]) => ti === i && Math.abs(ty - ly) < 17) || Math.abs(ly - 4 - sy(B.zero)) < 9) return [];
      taken.push([i, ly]);
      return [<text key={`${ci}-${i}`} x={sx(i) + (i === 0 ? 8 : i === minutes.length - 1 ? -8 : 0)} y={ly} textAnchor={i === 0 ? "start" : i === minutes.length - 1 ? "end" : "middle"} fill={T.text} fontSize={14} fontWeight={650} style={NUM} paintOrder="stroke" stroke={T.panel} strokeWidth={4} strokeLinejoin="round">{f(vals[ci][i])}</text>];
    })
  );

  return (
    <g>
      {ticks.map((v) => (
        <g key={v}>
          <line x1={x} x2={x + w} y1={sy(v)} y2={sy(v)} stroke={v === B.zero ? T.ruleStrong : T.rule} strokeDasharray={v === B.zero ? "6 5" : undefined} strokeWidth={v === B.zero ? 1.5 : 1} />
          <text x={x - 12} y={sy(v) + 4.5} textAnchor="end" fill={v === B.zero ? T.text : T.muted} fontSize={13} style={NUM}>{v === B.zero && basis !== "even_win_pct" ? "Even" : f(v)}</text>
        </g>
      ))}
      {minutes.map((m, i) => (
        <text key={m} x={sx(i)} y={y + h + 26} textAnchor="middle" fill={T.muted} fontSize={13.5} style={NUM}>{m}m</text>
      ))}
      {curves.map((cv, ci) => cv.fill && <polygon key={cv.name} points={`${pts(vals[ci])} ${sx(minutes.length - 1)},${sy(B.zero)} ${sx(0)},${sy(B.zero)}`} fill={cv.color} opacity={cv.fill} />)}
      {curves.map((cv, ci) => (
        <g key={cv.name}>
          <polyline points={pts(vals[ci])} fill="none" stroke={cv.color} strokeWidth={cv.dash ? 2.4 : 3.2} strokeDasharray={cv.dash ? "7 5" : undefined} strokeLinejoin="round" strokeLinecap="round" />
          {vals[ci].map((v, i) => (
            <circle key={i} cx={sx(i)} cy={sy(v)} r={cv.dash ? 3.6 : 4.6} fill={cv.dash ? T.panel : cv.color} stroke={cv.dash ? cv.color : T.panel} strokeWidth={2} />
          ))}
        </g>
      ))}
      {labels}
    </g>
  );
}

function Legend({ T, x, y, items }: { T: Palette; x: number; y: number; items: Array<{ name: string; color: string; dash?: boolean }> }) {
  let cx = x;
  return (
    <g fontSize={13.5} fill={T.text}>
      {[...items].reverse().map((it) => {
        const w = it.name.length * 7.2 + 44;
        cx -= w;
        return (
          <g key={it.name}>
            <line x1={cx} x2={cx + 20} y1={y - 4.5} y2={y - 4.5} stroke={it.color} strokeWidth={3} strokeDasharray={it.dash ? "5 3" : undefined} />
            <text x={cx + 28} y={y}>{it.name}</text>
          </g>
        );
      })}
    </g>
  );
}

function Badges({ T, x, y, items, anchor = "start" }: { T: Palette; x: number; y: number; items: string[]; anchor?: "start" | "end" }) {
  const widths = items.map((t) => t.length * 7.1 + 18);
  let cx = anchor === "end" ? x - widths.reduce((a, b) => a + b + 8, -8) : x;
  return (
    <g fontSize={13.5} fontWeight={600} style={{ fontStretch: "90%" }}>
      {items.map((t, i) => {
        const bx = cx;
        cx += widths[i] + 8;
        return (
          <g key={t}>
            <rect x={bx} y={y - 17} width={widths[i]} height={24} rx={5} fill={T.elev} fillOpacity={0.92} />
            <text x={bx + widths[i] / 2} y={y} textAnchor="middle" fill={T.muted}>{t}</text>
          </g>
        );
      })}
    </g>
  );
}

/* Champion: how far it can trail, in its best spot, on average and in its worst, with who to draft beside it */
export function ChampionCard({ c, data, basis, showTrap }: { c: CardCtx; data: VisualizerChampionCard; basis: Basis; showTrap: boolean }) {
  const { T } = c;
  const W = 1080;
  const H = 1350;
  const B = BASIS[basis];
  const role = labelRole(data.role);
  const kit = data.kit_profile ?? {};
  const at = (pts: VisualizerCurvePt[], minute: number) => pick(basis)(pts.find((p) => p.minute === minute) ?? pts[pts.length - 1]);
  const big = (v: number) => fmt(v, B.unit);
  const later = (pts: VisualizerCurvePt[]) => `${fmt(at(pts, 35), B.unit, true)} at 35m, ${fmt(at(pts, 40), B.unit, true)} at 40m`;
  const stats = [
    { label: "In its best spot", value: at(data.ideal_curve, 25), sub: data.ideal_spot_label, color: T.pos },
    { label: "In an average draft", value: at(data.avg_curve, 25), sub: later(data.avg_curve), color: T.goldInk },
    { label: "In its worst spot", value: at(data.trap_curve, 25), sub: data.trap_spot_label, color: T.neg },
  ];
  const name = c.title || data.champion;
  const sides = [
    { title: "Best teammates", list: data.best_synergies.slice(0, 5) },
    { title: "Worst teammates", list: data.worst_synergies.slice(0, 5) },
  ];

  return (
    <Card c={c} w={W} h={H}>
      {(clip, id) => (
        <>
          <Splash T={T} id={id} href={c.splash(data.champion)} x={220} w={860} h={372} from="left" />
          <Brand T={T} x={44} y={50} kicker="Champion card" />
          <Badges T={T} x={W - 44} y={54} anchor="end" items={[role, archetype(kit.archetype ?? ""), sentence(data.curve_shape)].filter(Boolean)} />
          <text x={42} y={166} fill={T.text} fontSize={fit(name, 108, 640)} fontWeight={750} style={NARROW}>{name}</text>
          <text x={44} y={200} fill={T.muted} fontSize={17}>
            {c.sub || `${kit.attack_range ?? "—"} attack range, ${kit.combat_range ?? "—"} in a fight. ${kit.item_cost?.toLocaleString() ?? "—"}g build, ${kit.items_at_25m ?? "—"} items by 25m.`}
          </text>

          {stats.map((s, i) => {
            const x = 44 + i * 336;
            return (
              <g key={s.label}>
                {i > 0 && <line x1={x - 20} x2={x - 20} y1={238} y2={340} stroke={T.ruleStrong} />}
                <text x={x} y={252} fill={T.muted} fontSize={14.5}>{s.label}</text>
                <text x={x} y={304} fill={s.color} fontSize={52} fontWeight={700} style={NARROW}>
                  {big(s.value)}
                  <tspan dx={9} fontSize={15} fontWeight={400} fill={T.muted} style={{ fontStretch: "100%" }}>at 25m</tspan>
                </text>
                <text x={x} y={332} fill={T.dim} fontSize={13.5}>{s.sub.length > 42 ? `${s.sub.slice(0, 41)}…` : s.sub}</text>
              </g>
            );
          })}

          <rect x={44} y={372} width={992} height={418} rx={14} fill={T.panel} stroke={T.rule} />
          <text x={68} y={410} fill={T.text} fontSize={21} fontWeight={650}>{B.title(role)}</text>
          <text x={68} y={434} fill={T.muted} fontSize={14}>{B.note(data.champion, role)}</text>
          <Legend T={T} x={1012} y={410} items={[{ name: "Best spot", color: T.pos }, { name: "Average", color: T.gold }, ...(showTrap ? [{ name: "Worst spot", color: T.neg, dash: true }] : [])]} />
          <Curves
            T={T}
            x={116}
            y={462}
            w={884}
            h={268}
            basis={basis}
            curves={[
              { name: "ideal", pts: data.ideal_curve, color: T.pos, fill: 0.1, labelAt: "below" },
              { name: "avg", pts: data.avg_curve, color: T.gold, labelAt: "above" },
              ...(showTrap ? [{ name: "trap", pts: data.trap_curve, color: T.neg, dash: true, labelAt: "above" as const }] : []),
            ]}
          />

          {sides.map((sec, si) => {
            const x = 44 + si * 508;
            const good = si === 0;
            const max = Math.max(0.1, ...sec.list.map((m) => Math.abs(m.synergy_pp)));
            return (
              <g key={sec.title}>
                <rect x={x} y={810} width={484} height={470} rx={14} fill={T.panel} stroke={T.rule} />
                <text x={x + 24} y={850} fill={T.text} fontSize={21} fontWeight={650}>{sec.title}</text>
                <text x={x + 24} y={874} fill={T.muted} fontSize={14}>Change in even-gold win rate when paired</text>
                {sec.list.map((m, i) => {
                  const y = 896 + i * 74;
                  const bw = Math.max(6, (Math.abs(m.synergy_pp) / max) * 120);
                  return (
                    <g key={`${m.partner}${m.partner_role}`}>
                      <line x1={x + 24} x2={x + 460} y1={y} y2={y} stroke={T.rule} />
                      <Icon c={chartBase(c)} clip={clip} name={m.partner} x={x + 24} y={y + 15} size={44} />
                      <text x={x + 82} y={y + 35} fill={T.text} fontSize={18} fontWeight={650}>{m.partner}</text>
                      <text x={x + 82} y={y + 56} fill={T.muted} fontSize={14}>{labelRole(m.partner_role)}</text>
                      <text x={x + 460} y={y + 36} textAnchor="end" fill={good ? T.pos : T.neg} fontSize={21} fontWeight={700} style={NUM}>{fmt(m.synergy_pp, "pp")}</text>
                      <rect x={x + 340} y={y + 49} width={120} height={5} rx={2.5} fill={T.elev} />
                      <rect x={x + 460 - bw} y={y + 49} width={bw} height={5} rx={2.5} fill={good ? T.pos : T.neg} />
                    </g>
                  );
                })}
              </g>
            );
          })}

          <Foot T={T} w={W} h={H} left="Parline. Kit and combat physics, checked against 2024 to 2026 Tier-1 pro play." right="Below even: the champion can trail and still be 50/50" />
        </>
      )}
    </Card>
  );
}

/* Matchups: the 2026 field in this role, best to hardest */
export function MatchupCard({ c, data, mode }: { c: CardCtx; data: VisualizerChampionCard; mode: "tiered" | "top12" }) {
  const { T } = c;
  const W = 1080;
  const H = 1350;
  const all = data.matchups;
  const role = labelRole(data.role);
  let rows = all;
  if (mode === "top12") rows = [...all].sort((a, b) => b.n_2026 - a.n_2026).slice(0, 12).sort((a, b) => b.wp_30m - a.wp_30m);
  else if (all.length > 12) {
    const mid = all.slice(4, -4);
    const start = Math.max(0, Math.floor((mid.length - 4) / 2));
    rows = [...all.slice(0, 4), ...mid.slice(start, start + 4), ...all.slice(-4)];
  }
  const groups = [
    { label: "Best matchups", color: T.pos, rows: rows.slice(0, 4) },
    { label: "Middle of the field", color: T.gold, rows: rows.slice(4, 8) },
    { label: "Hardest matchups", color: T.neg, rows: rows.slice(8, 12) },
  ].filter((g) => g.rows.length > 0);
  const bar = (wp: number) => 548 + Math.max(0, Math.min(1, (wp - 38) / 24)) * 150;
  const head = c.title || `${data.champion} into the 2026 ${role.toLowerCase()} field`;

  return (
    <Card c={c} w={W} h={H}>
      {(clip, id) => (
        <>
          <Splash T={T} id={id} href={c.splash(data.champion)} x={300} w={780} h={226} from="left" />
          <Brand T={T} x={44} y={50} kicker="Matchup card" />
          <Badges T={T} x={W - 44} y={54} anchor="end" items={["Win rate at even gold"]} />
          <text x={42} y={142} fill={T.text} fontSize={fit(head, 64, 900)} fontWeight={750} style={NARROW}>{head}</text>
          <text x={44} y={178} fill={T.muted} fontSize={16.5}>
            {c.sub || `Inside ${data.shell.label.toLowerCase()} (${data.shell.short}), the other four lanes mirrored.`}
          </text>

          <g fontSize={13.5} fill={T.muted}>
            <text x={66} y={266}>Opponent</text>
            <text x={388} y={266} textAnchor="end">15m</text>
            <text x={474} y={266} textAnchor="end">25m</text>
            <text x={698} y={266} textAnchor="end">30m, against 50%</text>
            <text x={808} y={266} textAnchor="end">Par at 25m</text>
            <text x={836} y={266}>Lane gold at 15m</text>
          </g>

          {groups.map((g, gi) => {
            const top = 292 + groups.slice(0, gi).reduce((a, p) => a + 60 + p.rows.length * 66, 0);
            const height = 44 + g.rows.length * 66;
            return (
              <g key={g.label}>
                <rect x={44} y={top} width={992} height={height} rx={14} fill={T.panel} stroke={T.rule} />
                <rect x={44} y={top + 14} width={4} height={18} rx={2} fill={g.color} />
                <text x={66} y={top + 29} fill={T.text} fontSize={16} fontWeight={650}>{g.label}</text>
                {g.rows.map((r, i) => {
                  const ry = top + 44 + i * 66;
                  const cy = ry + 33;
                  const up = r.wp_30m >= 50;
                  return (
                    <g key={r.opponent}>
                      <line x1={66} x2={1014} y1={ry} y2={ry} stroke={T.rule} />
                      <Icon c={chartBase(c)} clip={clip} name={r.opponent} x={66} y={cy - 23} size={46} />
                      <text x={126} y={cy - 1} fill={T.text} fontSize={18} fontWeight={650}>{r.opponent}</text>
                      <text x={126} y={cy + 19} fill={T.muted} fontSize={13.5} style={NUM}>{r.n_2026.toLocaleString()} picks, {archetype(r.archetype)}</text>
                      <g fontSize={17} style={NUM}>
                        <text x={388} y={cy + 6} textAnchor="end" fill={T.muted}>{r.wp_15m.toFixed(1)}%</text>
                        <text x={474} y={cy + 6} textAnchor="end" fill={T.text}>{r.wp_25m.toFixed(1)}%</text>
                        <text x={698} y={cy - 3} textAnchor="end" fill={up ? T.pos : T.neg} fontSize={21} fontWeight={700}>{r.wp_30m.toFixed(1)}%</text>
                        <text x={808} y={cy + 6} textAnchor="end" fill={r.role_par_25m <= 0 ? T.pos : T.neg} fontWeight={650}>{fmt(r.role_par_25m, "gold")}</text>
                        <text x={836} y={cy + 6} fill={T.text}>{fmt(r.gd15, "gold")}</text>
                      </g>
                      <rect x={548} y={cy + 9} width={150} height={5} rx={2.5} fill={T.elev} />
                      <rect x={Math.min(bar(50), bar(r.wp_30m))} y={cy + 9} width={Math.max(3, Math.abs(bar(r.wp_30m) - bar(50)))} height={5} rx={2.5} fill={up ? T.pos : T.neg} />
                      <line x1={bar(50)} x2={bar(50)} y1={cy + 5} y2={cy + 18} stroke={T.text} strokeWidth={1.5} />
                    </g>
                  );
                })}
              </g>
            );
          })}

          <Foot T={T} w={W} h={H} left={`Parline. 2026 Tier-1 pick counts. Par below even means ${data.champion} can trail.`} right="The tick on each bar is 50%" />
        </>
      )}
    </Card>
  );
}

/* Head to head: two champions in one role, their direct matchup, their curves and the tale of the tape */
const TAPE = ["role_par_25m", "even_25m", "scaling_slope", "volatility_spread_g", "gd15_all", "deconf_wr_all", "combat_range", "n_2026"];

export function DuelCard({ c, a, b, rowA, rowB, field, basis }: { c: CardCtx; a: VisualizerChampionCard; b: VisualizerChampionCard; rowA: Row; rowB: Row; field: Row[]; basis: Basis }) {
  const { T } = c;
  const W = 1080;
  const H = 1350;
  const role = labelRole(a.role);
  const direct = a.matchups.find((m) => m.opponent === b.champion);
  const B = BASIS[basis];
  const sides = [
    { d: a, row: rowA, color: T.blue, x: 44, anchor: "start" as const },
    { d: b, row: rowB, color: T.red, x: W - 44, anchor: "end" as const },
  ];
  // Where a value sits among every champion in the role, longer always meaning more (or better, where one end is good)
  const share = (m: Measure, v: number) => {
    const vs = field.map((r) => valueOf(r, m)).filter((x): x is number => x != null);
    const t = (v - Math.min(...vs)) / (Math.max(...vs) - Math.min(...vs) || 1);
    return Math.max(0.04, Math.min(1, m.good === "low" ? 1 - t : t));
  };

  return (
    <Card c={c} w={W} h={H}>
      {(_, id) => (
        <>
          <Splash T={T} id={`${id}a`} href={c.splash(a.champion)} x={0} w={540} h={330} from="left" />
          <Splash T={T} id={`${id}b`} href={c.splash(b.champion)} x={540} w={540} h={330} from="right" />
          <Brand T={T} x={44} y={50} kicker="Head to head" />
          <Badges T={T} x={W - 44} y={54} anchor="end" items={[`${role} matchup`]} />
          {sides.map((s) => (
            <g key={s.d.champion}>
              <rect x={s.anchor === "start" ? 44 : W - 44 - 400} y={96} width={400} height={4} fill={s.color} />
              <text x={s.x} y={178} textAnchor={s.anchor} fill={T.text} fontSize={fit(s.d.champion, 84, 440)} fontWeight={750} style={NARROW}>{s.d.champion}</text>
              <text x={s.x} y={208} textAnchor={s.anchor} fill={T.muted} fontSize={16}>{archetype(s.row.archetype)}, {sentence(s.d.curve_shape).toLowerCase()}</text>
            </g>
          ))}
          <text x={W / 2} y={170} textAnchor="middle" fill={T.muted} fontSize={22} style={NARROW}>{c.title || "vs"}</text>

          {direct &&
            ([["15m", direct.wp_15m], ["25m", direct.wp_25m], ["30m", direct.wp_30m]] as const).map(([label, wp], i) => {
              const x = 44 + i * 340;
              return (
                <g key={label}>
                  <text x={x + 156} y={254} textAnchor="middle" fill={T.muted} fontSize={14}>Win at even gold, {label}</text>
                  <text x={x} y={292} fill={wp >= 50 ? T.blue : T.muted} fontSize={30} fontWeight={700} style={NARROW}>{wp.toFixed(1)}%</text>
                  <text x={x + 312} y={292} textAnchor="end" fill={wp < 50 ? T.red : T.muted} fontSize={30} fontWeight={700} style={NARROW}>{(100 - wp).toFixed(1)}%</text>
                  <rect x={x} y={304} width={312} height={8} rx={3} fill={T.red} />
                  <rect x={x} y={304} width={(312 * wp) / 100 - 1.5} height={8} rx={3} fill={T.blue} />
                  <line x1={x + 156} x2={x + 156} y1={299} y2={317} stroke={T.text} strokeWidth={1.5} strokeDasharray="3 3" />
                </g>
              );
            })}

          <rect x={44} y={346} width={992} height={396} rx={14} fill={T.panel} stroke={T.rule} />
          <text x={68} y={384} fill={T.text} fontSize={21} fontWeight={650}>{B.title(role)}</text>
          <text x={68} y={408} fill={T.muted} fontSize={14}>{c.sub || (basis === "even_win_pct" ? B.note("", role) : "Each against a balanced field. Below even, the champion can trail and still be 50/50.")}</text>
          <Legend T={T} x={1012} y={384} items={[{ name: a.champion, color: T.blue }, { name: b.champion, color: T.red }]} />
          <Curves T={T} x={116} y={436} w={884} h={246} basis={basis} curves={[{ name: "a", pts: a.avg_curve, color: T.blue, labelAt: "above" }, { name: "b", pts: b.avg_curve, color: T.red, labelAt: "below" }]} />

          <rect x={44} y={762} width={992} height={518} rx={14} fill={T.panel} stroke={T.rule} />
          {TAPE.map((key, i) => {
            const m = measureOf(key);
            const y = 786 + i * 61;
            const va = valueOf(rowA, m);
            const vb = valueOf(rowB, m);
            const lead = va == null || vb == null || va === vb || !m.good ? 0 : va < vb === (m.good === "low") ? -1 : 1;
            return (
              <g key={key}>
                {i > 0 && <line x1={68} x2={1012} y1={y} y2={y} stroke={T.rule} />}
                <text x={W / 2} y={y + 37} textAnchor="middle" fill={T.muted} fontSize={14.5}>{m.label}</text>
                {[{ v: va, dir: -1, color: T.blue, edge: 68 }, { v: vb, dir: 1, color: T.red, edge: 1012 }].map(({ v, dir, color, edge }) => {
                  const len = v == null ? 0 : share(m, v) * 190;
                  const x0 = W / 2 + dir * 150;
                  return (
                    <g key={dir}>
                      <text x={edge} y={y + 39} textAnchor={dir < 0 ? "start" : "end"} fill={T.text} fontSize={21} fontWeight={lead === dir ? 750 : 450} style={NUM}>{fmt(v, m.unit)}</text>
                      <rect x={dir < 0 ? x0 - 190 : x0} y={y + 27} width={190} height={8} rx={3} fill={T.elev} />
                      <rect x={dir < 0 ? x0 - len : x0} y={y + 27} width={len} height={8} rx={3} fill={color} opacity={lead === -dir ? 0.4 : 1} />
                    </g>
                  );
                })}
              </g>
            );
          })}

          <Foot T={T} w={W} h={H} left={`Parline. Bars place each champion among every ${role.toLowerCase()} in the 2026 pool.`} right="Longer is better, or simply more" />
        </>
      )}
    </Card>
  );
}

/* Role extremes: the lowest and highest champion in each role on one measure */
export function ExtremesCard({ c, rows, m, sub, poolNote, onPick }: { c: CardCtx; rows: Row[]; m: Measure; sub: "even" | "picks" | "none"; poolNote: string; onPick: (r: Row) => void }) {
  const { T } = c;
  const W = 1200;
  const H = 840;
  const zero = m.zero ?? 0;
  const lanes = ROLES.map((role) => {
    const pool = rows.filter((r) => r.role === role && valueOf(r, m) != null).sort((a, b) => valueOf(a, m)! - valueOf(b, m)!);
    return { role, low: pool[0], high: pool.length > 1 ? pool[pool.length - 1] : undefined };
  });
  const reach = Math.max(1e-6, ...lanes.flatMap((l) => [l.low, l.high].map((r) => (r ? Math.abs(valueOf(r, m)! - zero) : 0)))) * 1.1;
  const MID = 600;
  const HALF = 250;
  const x = (v: number) => MID + ((v - zero) / reach) * HALF;
  const ticks = niceTicks(zero - reach, zero + reach, 4);
  const under = (r: Row) => (sub === "even" ? `${r.even_25m.toFixed(1)}% at even gold` : sub === "picks" ? `${r.n_2026.toLocaleString()} picks` : "");
  const title = m.key.startsWith("role_par") ? "Who can fall behind, and who has to snowball" : `${m.label}: the two ends of every role`;

  return (
    <Sheet c={c} w={W} h={H} kicker={m.label} tag={poolNote} title={title} sub={`The lowest and highest champion in each role. ${m.good === "low" ? "Lower is better." : m.good === "high" ? "Higher is better." : ""}`} foot="Parline. Kit and combat physics, averaged over four balanced pro team shapes." footRight="2026 Tier-1 pool">
      {(clip) => (
        <>
          <g fontSize={14} fill={T.muted}>
            <text x={MID - HALF} y={214}>{m.ends?.[0] ?? "Lowest"}</text>
            <text x={MID + HALF} y={214} textAnchor="end">{m.ends?.[1] ?? "Highest"}</text>
          </g>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={x(v)} x2={x(v)} y1={228} y2={718} stroke={v === zero ? T.ruleStrong : T.rule} strokeDasharray={v === zero ? "6 5" : undefined} strokeWidth={v === zero ? 1.5 : 1} />
              <text x={x(v)} y={746} textAnchor="middle" fill={v === zero ? T.text : T.muted} fontSize={13.5} style={NUM}>{fmt(v, m.unit, true)}</text>
            </g>
          ))}
          {lanes.map(({ role, low, high }, i) => {
            const cy = 277 + i * 98;
            return (
              <g key={role}>
                {i > 0 && <line x1={68} x2={W - 68} y1={cy - 49} y2={cy - 49} stroke={T.rule} />}
                <text x={MID} y={cy - 28} textAnchor="middle" fill={T.muted} fontSize={13.5}>{labelRole(role)}</text>
                {[{ r: low, end: -1 }, { r: high, end: 1 }].map(({ r, end }) => {
                  if (!r) return null;
                  const v = valueOf(r, m)!;
                  const p = polarity(v, m);
                  const color = p === "pos" ? T.pos : p === "neg" ? T.neg : T.text;
                  const x0 = Math.min(x(zero), x(v));
                  const w = Math.max(3, Math.abs(x(v) - x(zero)));
                  const ix = end < 0 ? 68 : W - 68 - 52;
                  const tx = end < 0 ? 132 : W - 132;
                  return (
                    <g key={end} style={{ cursor: "pointer" }} onClick={() => onPick(r)}>
                      <Icon c={chartBase(c)} clip={clip} name={r.champion} x={ix} y={cy - 26} size={52} />
                      <text x={tx} y={sub === "none" ? cy + 7 : cy - 1} textAnchor={end < 0 ? "start" : "end"} fill={T.text} fontSize={21} fontWeight={650}>{r.champion}</text>
                      {sub !== "none" && <text x={tx} y={cy + 20} textAnchor={end < 0 ? "start" : "end"} fill={T.muted} fontSize={14} style={NUM}>{under(r)}</text>}
                      <rect x={x0} y={cy - 13} width={w} height={26} rx={4} fill={color} />
                      <text x={v < zero ? x0 - 9 : x0 + w + 9} y={cy + 6} textAnchor={v < zero ? "end" : "start"} fill={T.text} fontSize={17} fontWeight={700} style={NUM}>{fmt(v, m.unit)}</text>
                    </g>
                  );
                })}
              </g>
            );
          })}
        </>
      )}
    </Sheet>
  );
}

/* Draft volatility: best spot to worst spot at 25m, widest first */
export function VolatilityCard({ c, rows, sort, poolNote, onPick }: { c: CardCtx; rows: Row[]; sort: "volatility_spread_g" | "comp_swing_g"; poolNote: string; onPick: (r: Row) => void }) {
  const { T } = c;
  const W = 1200;
  const H = 880;
  const top = (rs: Row[], n: number) => [...rs].sort((a, b) => b[sort] - a[sort]).slice(0, n);
  const oneRole = new Set(rows.map((r) => r.role)).size === 1;
  const shown = oneRole ? top(rows, 10) : top(ROLES.flatMap((role) => top(rows.filter((r) => r.role === role), 2)), 10);
  const vals = shown.flatMap((r) => [r.ideal_role_par_25m, r.worst_role_par_25m, 0]);
  const pad = (Math.max(...vals) - Math.min(...vals) || 1) * 0.12;
  const lo = Math.min(...vals) - pad;
  const hi = Math.max(...vals) + pad;
  const AX = 330;
  const AW = 690;
  const x = (v: number) => AX + ((v - lo) / (hi - lo)) * AW;
  const rowH = 536 / Math.max(1, shown.length);
  const m = measureOf(sort);

  return (
    <Sheet
      c={c}
      w={W}
      h={H}
      kicker="Draft volatility"
      tag={poolNote}
      title={oneRole && shown[0] ? `The most draft-dependent ${labelRole(shown[0].role).toLowerCase()} picks` : "The most draft-dependent champions"}
      sub="Role par at 25m in each champion's best and worst spot, across eight team shapes and the fifteen most-picked opponents."
      foot="Parline. Draft volatility across eight pro team shapes."
      footRight={oneRole ? undefined : "The two widest in each role"}
    >
      {(clip) => (
        <>
          <g fontSize={14} fill={T.text}>
            <circle cx={AX + 6} cy={209} r={6} fill={T.pos} />
            <text x={AX + 20} y={214}>Best spot</text>
            <circle cx={AX + 116} cy={209} r={6} fill={T.neg} />
            <text x={AX + 130} y={214}>Worst spot</text>
            <text x={W - 68} y={214} textAnchor="end" fill={T.muted}>{m.label}</text>
          </g>
          {niceTicks(lo, hi, 6).map((v) => (
            <g key={v}>
              <line x1={x(v)} x2={x(v)} y1={232} y2={772} stroke={v === 0 ? T.ruleStrong : T.rule} strokeDasharray={v === 0 ? "6 5" : undefined} />
              <text x={x(v)} y={796} textAnchor="middle" fill={v === 0 ? T.text : T.muted} fontSize={13.5} style={NUM}>{v === 0 ? "Even" : fmt(v, "gold", true)}</text>
            </g>
          ))}
          {shown.map((r, i) => {
            const cy = 236 + i * rowH + rowH / 2;
            const x1 = x(r.ideal_role_par_25m);
            const x2 = x(r.worst_role_par_25m);
            const size = Math.min(40, rowH - 10);
            return (
              <g key={`${r.champion}${r.role}`} style={{ cursor: "pointer" }} onClick={() => onPick(r)}>
                {i > 0 && <line x1={68} x2={W - 68} y1={cy - rowH / 2} y2={cy - rowH / 2} stroke={T.rule} />}
                <Icon c={chartBase(c)} clip={clip} name={r.champion} x={68} y={cy - size / 2} size={size} />
                <text x={68 + size + 12} y={cy + 6} fill={T.text} fontSize={18} fontWeight={650}>
                  {r.champion}
                  <tspan dx={8} fontSize={14} fontWeight={400} fill={T.muted}>{labelRole(r.role)}</tspan>
                </text>
                <line x1={x1} x2={x2} y1={cy} y2={cy} stroke={T.text} strokeOpacity={0.35} strokeWidth={4} strokeLinecap="round" />
                <circle cx={x1} cy={cy} r={7} fill={T.pos} stroke={T.panel} strokeWidth={2} />
                <circle cx={x2} cy={cy} r={7} fill={T.neg} stroke={T.panel} strokeWidth={2} />
                <text x={x1 - 13} y={cy + 5} textAnchor="end" fill={T.text} fontSize={14} style={NUM}>{fmt(r.ideal_role_par_25m, "gold", true)}</text>
                <text x={x2 + 13} y={cy + 5} fill={T.text} fontSize={14} style={NUM}>{fmt(r.worst_role_par_25m, "gold", true)}</text>
                <text x={W - 68} y={cy + 6} textAnchor="end" fill={T.text} fontSize={19} fontWeight={700} style={NUM}>{fmt(r[sort], "cost")}</text>
              </g>
            );
          })}
        </>
      )}
    </Sheet>
  );
}

/* Power windows: who owns which minute. One hue either side of even, darker the further from it */
export function WindowsCard({ c, rows, series, count, poolNote, onPick }: { c: CardCtx; rows: Row[]; series: SeriesKey; count: number; poolNote: string; onPick: (r: Row) => void }) {
  const { T } = c;
  const W = 1200;
  const S = SERIES[series];
  const cols = S.minutes.map((minute) => ({ minute, m: S.of(minute) }));
  const m0 = cols[0].m;
  const zero = m0.zero ?? 0;
  const first = (r: Row) => valueOf(r, cols[0].m)!;
  const last = (r: Row) => valueOf(r, cols[cols.length - 1].m)!;
  // Most-picked champions, ordered from early peaks to late ones so the heat reads as a diagonal
  const drift = (r: Row) => (last(r) - first(r)) * (m0.good === "low" ? -1 : 1);
  const shown = [...rows].sort((a, b) => b.n_2026 - a.n_2026).slice(0, count).sort((a, b) => drift(a) - drift(b));
  const rowH = 46;
  const H = 258 + shown.length * rowH + 84;
  const reach = Math.max(1e-6, ...shown.flatMap((r) => cols.map(({ m }) => Math.abs(valueOf(r, m)! - zero))));
  const CX = 400;
  const CW = 150;
  const peak = (r: Row) => cols.reduce((best, col) => ((m0.good === "low" ? valueOf(r, col.m)! < valueOf(r, best.m)! : valueOf(r, col.m)! > valueOf(r, best.m)!) ? col : best));

  return (
    <Sheet c={c} w={W} h={H} kicker={S.label} tag={poolNote} title="Who owns which minute" sub={`${S.label} at four points of the game, for the ${shown.length} most-picked champions, early peaks first.`} foot="Parline. Kit and combat physics against four balanced pro team shapes." footRight={series === "even" ? "50% is an even game" : "Below even: can trail and still be 50/50"}>
      {(clip) => (
        <>
          <g fontSize={14} fill={T.muted}>
            {cols.map(({ minute }, j) => (
              <text key={minute} x={CX + j * CW + CW / 2} y={216} textAnchor="middle">{minute}m</text>
            ))}
            <text x={CX + cols.length * CW + 30} y={216}>Strongest at</text>
            <text x={68} y={216}>Champion</text>
          </g>
          {shown.map((r, i) => {
            const y = 232 + i * rowH;
            const pk = peak(r);
            return (
              <g key={`${r.champion}${r.role}`} style={{ cursor: "pointer" }} onClick={() => onPick(r)}>
                <line x1={68} x2={W - 68} y1={y} y2={y} stroke={T.rule} />
                <Icon c={chartBase(c)} clip={clip} name={r.champion} x={68} y={y + 7} size={32} />
                <text x={112} y={y + 29} fill={T.text} fontSize={17} fontWeight={650}>
                  {r.champion}
                  <tspan dx={8} fontSize={14} fontWeight={400} fill={T.muted}>{labelRole(r.role)}</tspan>
                </text>
                {cols.map(({ minute, m }, j) => {
                  const v = valueOf(r, m)!;
                  const p = polarity(v, m);
                  return (
                    <g key={minute}>
                      <rect x={CX + j * CW + 1} y={y + 3} width={CW - 2} height={rowH - 5} rx={4} fill={p === "neg" ? T.neg : p === "pos" ? T.pos : T.elev} opacity={p === "flat" ? 1 : 0.08 + 0.72 * (Math.abs(v - zero) / reach)} />
                      <text x={CX + j * CW + CW / 2} y={y + 29} textAnchor="middle" fill={T.text} fontSize={16} fontWeight={minute === pk.minute ? 750 : 450} style={NUM}>{fmt(v, m.unit)}</text>
                    </g>
                  );
                })}
                <text x={CX + cols.length * CW + 30} y={y + 29} fill={T.text} fontSize={16} fontWeight={650} style={NUM}>{pk.minute}m</text>
              </g>
            );
          })}
        </>
      )}
    </Sheet>
  );
}

/** Any Explore view, set on a card. */
export function ChartCard({ c, kicker, tag, title, sub, height, children }: { c: CardCtx; kicker: string; tag: string; title: string; sub: string; height: number; children: (box: { x: number; y: number; width: number; height: number; scale: number }) => ReactNode }) {
  const W = 1200;
  return (
    <Sheet c={c} w={W} h={height + 290} kicker={kicker} tag={tag} title={title} sub={sub} foot="Parline. Kit and combat physics, checked against 2024 to 2026 Tier-1 pro play." footRight="2026 Tier-1 pool">
      {() => children({ x: 68, y: 204, width: W - 136, height, scale: 1.3 })}
    </Sheet>
  );
}
