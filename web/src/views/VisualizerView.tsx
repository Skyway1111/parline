import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, MetaPayload, VisualizerChampionCard, VisualizerDataset } from "../api";
import { AssetsContext, ChampChip, ChampIcon, labelRole, sentence, useWidth, withTransition } from "../ui";
import { copySvgAsPng, downloadCsv, downloadSvgAsPng, proxiedAssetUrl } from "../visualizerExport";
import { Basis, CardCtx, ChampionCard, ChartCard, DuelCard, ExtremesCard, MatchupCard, VolatilityCard, WindowsCard } from "../viz/cards";
import { APP, CARD, ChartBase, GroupChart, RankChart, ScatterChart, TimeChart } from "../viz/charts";
import {
  applyFilters,
  correlation,
  describeFilter,
  dimensionOf,
  DIMENSIONS,
  FAMILIES,
  Filter,
  filterId,
  fmt,
  Group,
  groupRows,
  Measure,
  measureOf,
  MEASURES,
  NOTES,
  polarity,
  ranked,
  Row,
  rowKey,
  SERIES,
  SeriesKey,
  summarize,
  valueOf,
} from "../viz/query";

type View = "rank" | "scatter" | "time";
type CardId = "champion" | "matchups" | "duel" | "extremes" | "volatility" | "windows" | "chart";

interface Query {
  filters: Filter[];
  measure: string;
  versus: string;
  slice: string | null;
  view: View;
  series: SeriesKey;
  dir: "asc" | "desc";
  limit: number;
}

interface Studio {
  card: CardId;
  theme: "dark" | "light";
  champ: string;
  role: string;
  rival: string;
  basis: Basis;
  showTrap: boolean;
  shell: string;
  field: "tiered" | "top12";
  extremes: string;
  under: "even" | "picks" | "none";
  volSort: "volatility_spread_g" | "comp_swing_g";
  windows: SeriesKey;
  windowCount: number;
  title: string;
  sub: string;
}

const CARDS: Array<{ id: CardId; name: string; about: string }> = [
  { id: "champion", name: "Champion", about: "Par curve, best and worst spot, teammates" },
  { id: "matchups", name: "Matchups", about: "The 2026 field in its role, best to hardest" },
  { id: "duel", name: "Head to head", about: "Two champions in one role, side by side" },
  { id: "extremes", name: "Role extremes", about: "The lowest and highest in every role" },
  { id: "volatility", name: "Draft volatility", about: "Best spot to worst spot, widest first" },
  { id: "windows", name: "Power windows", about: "Who owns which minute of the game" },
  { id: "chart", name: "Your Explore view", about: "The chart you built, set on a card" },
];

const MeasureOptions = ({ only }: { only?: (m: Measure) => boolean }) => (
  <>
    {FAMILIES.map((fam) => {
      const ms = MEASURES.filter((m) => m.family === fam && (!only || only(m)));
      return ms.length === 0 ? null : (
        <optgroup key={fam} label={fam}>
          {ms.map((m) => (
            <option key={m.key} value={m.key}>{m.label}</option>
          ))}
        </optgroup>
      );
    })}
  </>
);

/** What the current Explore view is called and how to read it; the chart panel and the chart card share it. */
function captions(q: Query, shown: number, total: number, r: number | null) {
  const m = measureOf(q.measure);
  const dim = q.slice ? dimensionOf(q.slice) : null;
  const by = dim ? ` by ${dim.label.toLowerCase()}` : "";
  if (q.view === "scatter")
    return { title: `${m.label} against ${measureOf(q.versus).label.toLowerCase()}`, note: `Dot size is 2026 picks.${r == null ? "" : ` Correlation ${r >= 0 ? "+" : "−"}${Math.abs(r).toFixed(2)}.`}` };
  if (q.view === "time") return { title: `${SERIES[q.series].label}, 15m to 35m${by}`, note: `One line per champion${dim ? ", heavy lines for each group's average" : ""}. ${NOTES[SERIES[q.series].of(15).family]}` };
  if (dim) return { title: `${m.label}${by}`, note: `Each dot is a champion, the tick is the group's average. ${NOTES[m.family]}` };
  return { title: `${m.label}, ${q.dir === "asc" ? "lowest" : "highest"} ${shown === total ? "first" : `${shown} of ${total}`}`, note: NOTES[m.family] };
}

export function VisualizerView({ meta, onInspectChampion }: { meta: MetaPayload; onInspectChampion: (champion: string, role?: string) => void }) {
  const assets = useContext(AssetsContext);
  const [ds, setDs] = useState<VisualizerDataset | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [mode, setMode] = useState<"explore" | "cards">("explore");
  const [q, setQ] = useState<Query>({ filters: [{ type: "cmp", measure: "n_2026", op: "min", value: 20 }], measure: "role_par_25m", versus: "deconf_wr_all", slice: null, view: "rank", series: "even", dir: "asc", limit: 15 });
  const [st, setSt] = useState<Studio>({ card: "champion", theme: "dark", champ: "Ivern", role: "jng", rival: "", basis: "role_par", showTrap: true, shell: "frontline_hypercarry", field: "tiered", extremes: "role_par_25m", under: "even", volSort: "volatility_spread_g", windows: "even", windowCount: 12, title: "", sub: "" });
  const patchQ = (p: Partial<Query>) => setQ((prev) => ({ ...prev, ...p }));
  const patchSt = (p: Partial<Studio>) => setSt((prev) => ({ ...prev, title: "", sub: "", ...p }));

  useEffect(() => {
    api.visualizerDataset().then(setDs).catch((e) => setErr(String(e)));
  }, []);

  const rows = useMemo(() => (ds ? applyFilters(ds.rows, q.filters) : []), [ds, q.filters]);
  const openCard = (card: CardId, row?: Row) => {
    withTransition(() => {
      patchSt({ card, ...(row ? { champ: row.champion, role: row.role } : {}) });
      setMode("cards");
    });
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Data visualizer</h1>
          <p className="page-desc">
            Every champion in every role it is played, with the physics model's numbers beside what pros did. Filter it, rank it, plot one number
            against another, then put what you find on a card.
          </p>
        </div>
        <div className="seg" role="group" aria-label="Mode">
          <button className={mode === "explore" ? "on" : ""} aria-pressed={mode === "explore"} onClick={() => withTransition(() => setMode("explore"))}>Explore</button>
          <button className={mode === "cards" ? "on" : ""} aria-pressed={mode === "cards"} onClick={() => withTransition(() => setMode("cards"))}>Cards</button>
        </div>
      </div>

      {err && <div className="panel error">The dataset didn't load. {err}</div>}
      {!ds && !err && <div className="loading">Running the physics model over every champion and role…</div>}

      {ds && (
        <>
          <section className="panel viz-where">
            <Where all={ds.rows} rows={rows} filters={q.filters} champions={meta.champions} onChange={(filters) => patchQ({ filters })} />
            {mode === "explore" && (
              <div className="viz-clause">
                <span>Show</span>
                <div className="row">
                  {q.view === "time" ? (
                    <select aria-label="Measure over time" value={q.series} onChange={(e) => patchQ({ series: e.target.value as SeriesKey })}>
                      {Object.entries(SERIES).map(([k, s]) => (
                        <option key={k} value={k}>{s.label}</option>
                      ))}
                    </select>
                  ) : (
                    <select aria-label="Measure" value={q.measure} onChange={(e) => patchQ({ measure: e.target.value })}>
                      <MeasureOptions />
                    </select>
                  )}
                  {q.view === "scatter" && (
                    <>
                      <span className="muted">against</span>
                      <select aria-label="Horizontal measure" value={q.versus} onChange={(e) => patchQ({ versus: e.target.value })}>
                        <MeasureOptions />
                      </select>
                    </>
                  )}
                  <span className="muted">for</span>
                  <select aria-label="Slice by" value={q.slice ?? ""} onChange={(e) => patchQ({ slice: e.target.value || null })}>
                    <option value="">each champion</option>
                    {DIMENSIONS.map((d) => (
                      <option key={d.key} value={d.key}>each {d.label.toLowerCase()}</option>
                    ))}
                  </select>
                  <div className="seg viz-views" role="group" aria-label="Chart">
                    {([["rank", "Ranking"], ["scatter", "Scatter"], ["time", "Over time"]] as const).map(([v, label]) => (
                      <button key={v} className={q.view === v ? "on" : ""} aria-pressed={q.view === v} onClick={() => patchQ({ view: v })}>{label}</button>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </section>

          {mode === "explore" ? (
            <Explore q={q} patchQ={patchQ} rows={rows} all={ds.rows} icon={(c) => assets.champions[c]} openCard={openCard} onInspectChampion={onInspectChampion} />
          ) : (
            <StudioView ds={ds} q={q} rows={rows} st={st} patchSt={patchSt} setSt={setSt} champions={meta.champions} />
          )}
        </>
      )}
    </>
  );
}

/* The population: a row of removable conditions, each opening an editor drawer */
function Where({ all, rows, filters, champions, onChange }: { all: Row[]; rows: Row[]; filters: Filter[]; champions: string[]; onChange: (f: Filter[]) => void }) {
  const [editing, setEditing] = useState<string | null>(null);
  return (
    <>
      <div className="viz-clause">
        <span>Where</span>
        <div className="chip-row">
          {filters.map((f) => {
            const id = filterId(f);
            return (
              <span key={id} className={`viz-filter ${editing === id ? "open" : ""}`}>
                <button aria-expanded={editing === id} onClick={() => setEditing(editing === id ? null : id)}>{describeFilter(f)}</button>
                <button aria-label={`Remove filter: ${describeFilter(f)}`} onClick={() => { onChange(filters.filter((x) => x !== f)); setEditing(null); }}>
                  <svg width="9" height="9" viewBox="0 0 9 9" aria-hidden="true"><path d="M1 1l7 7M8 1l-7 7" stroke="currentColor" strokeWidth="1.5" /></svg>
                </button>
              </span>
            );
          })}
          <button className={`chip viz-add ${editing === "new" ? "active" : ""}`} aria-expanded={editing === "new"} onClick={() => setEditing(editing === "new" ? null : "new")}>
            Add a filter
          </button>
          <span className="viz-count sm muted">
            <strong className="num">{rows.length}</strong> of {all.length} champion roles
          </span>
        </div>
      </div>
      {editing && <FilterEditor key={editing} all={all} filters={filters} id={editing} champions={champions} onChange={onChange} onClose={() => setEditing(null)} />}
    </>
  );
}

function FilterEditor({ all, filters, id, champions, onChange, onClose }: { all: Row[]; filters: Filter[]; id: string; champions: string[]; onChange: (f: Filter[]) => void; onClose: () => void }) {
  const [draft, setDraft] = useState<Filter>(() => filters.find((f) => filterId(f) === id) ?? { type: "is", dim: "role", values: [] });
  const [currentId, setCurrentId] = useState(id);
  const [text, setText] = useState("");
  const others = useMemo(() => filters.filter((f) => filterId(f) !== currentId), [filters, currentId]);
  const pool = useMemo(() => applyFilters(all, others), [all, others]);

  // Every edit applies at once; an empty condition removes itself
  const commit = (next: Filter) => {
    const empty = next.type === "is" ? next.values.length === 0 : next.type === "not" ? next.champions.length === 0 : Number.isNaN(next.value);
    const nid = filterId(next);
    setDraft(next);
    setCurrentId(nid);
    onChange([...others.filter((f) => filterId(f) !== nid), ...(empty ? [] : [next])]);
  };
  const field = draft.type === "is" ? `is:${draft.dim}` : draft.type === "cmp" ? `cmp:${draft.measure}` : "not";
  const setField = (v: string) => {
    const [type, key] = v.split(":");
    if (type === "is") commit({ type: "is", dim: key, values: [] });
    else if (type === "not") commit(filters.find((f) => f.type === "not") ?? { type: "not", champions: [] });
    else {
      const vals = pool.map((r) => valueOf(r, measureOf(key))).filter((x): x is number => x != null).sort((a, b) => a - b);
      commit({ type: "cmp", measure: key, op: "min", value: vals[vals.length >> 1] ?? 0 });
    }
  };

  let body = null;
  if (draft.type === "is") {
    const dim = dimensionOf(draft.dim);
    const counts = new Map<string, number>();
    for (const r of pool) counts.set(dim.of(r), (counts.get(dim.of(r)) ?? 0) + 1);
    body = (
      <div className="chip-row">
        {[...counts].sort((a, b) => b[1] - a[1]).map(([value, n]) => {
          const on = draft.values.includes(value);
          return (
            <button key={value} className={`chip ${on ? "active" : ""}`} aria-pressed={on} onClick={() => commit({ ...draft, values: on ? draft.values.filter((v) => v !== value) : [...draft.values, value] })}>
              {dim.name(value)}
              <span className="count num">{n}</span>
            </button>
          );
        })}
      </div>
    );
  } else if (draft.type === "cmp") {
    const m = measureOf(draft.measure);
    const vals = pool.map((r) => valueOf(r, m)).filter((x): x is number => x != null);
    const lo = Math.min(...vals, draft.value);
    const hi = Math.max(...vals, draft.value);
    const step = m.unit === "gold" || m.unit === "cost" ? 25 : m.unit === "int" ? (hi - lo > 400 ? 5 : 1) : m.unit === "num" ? 0.05 : 0.5;
    const kept = vals.filter((v) => (draft.op === "min" ? v >= draft.value : v <= draft.value)).length;
    body = (
      <div className="row viz-range">
        <div className="seg">
          <button className={draft.op === "min" ? "on" : ""} onClick={() => commit({ ...draft, op: "min" })}>At least</button>
          <button className={draft.op === "max" ? "on" : ""} onClick={() => commit({ ...draft, op: "max" })}>At most</button>
        </div>
        <input type="number" aria-label={`${m.label} threshold`} value={draft.value} step={step} onChange={(e) => commit({ ...draft, value: e.target.valueAsNumber })} />
        <input type="range" aria-label={`${m.label} threshold`} min={lo} max={hi} step={step} value={Number.isNaN(draft.value) ? lo : draft.value} onChange={(e) => commit({ ...draft, value: Number(e.target.value) })} />
        <span className="sm muted num">
          Keeps {kept} of {vals.length}, which run {fmt(Math.min(...vals), m.unit)} to {fmt(Math.max(...vals), m.unit)}
        </span>
      </div>
    );
  } else {
    const matches = text.trim() ? champions.filter((c) => c.toLowerCase().includes(text.trim().toLowerCase()) && !draft.champions.includes(c)).slice(0, 8) : [];
    const add = (c: string) => { commit({ ...draft, champions: [...draft.champions, c] }); setText(""); };
    body = (
      <div className="row">
        <div className="jump">
          <input type="text" autoFocus aria-label="Champion to leave out" placeholder="Champion to leave out" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && matches[0] && add(matches[0])} style={{ width: 210 }} />
          {matches.length > 0 && (
            <div className="jump-menu" style={{ left: 0, right: "auto" }}>
              {matches.map((c) => (
                <ChampChip key={c} name={c} size={20} onClick={() => add(c)} />
              ))}
            </div>
          )}
        </div>
        <div className="chip-row">
          {draft.champions.map((c) => (
            <button key={c} className="chip has-icon active" title="Put back" onClick={() => commit({ ...draft, champions: draft.champions.filter((x) => x !== c) })}>
              <ChampIcon name={c} size={18} />
              {c}
            </button>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="viz-editor drawer">
      <select aria-label="Filter on" value={field} onChange={(e) => setField(e.target.value)}>
        <optgroup label="Group">
          {DIMENSIONS.map((d) => (
            <option key={d.key} value={`is:${d.key}`}>{d.label}</option>
          ))}
          <option value="not">Leave out champions</option>
        </optgroup>
        {FAMILIES.map((fam) => (
          <optgroup key={fam} label={fam}>
            {MEASURES.filter((m) => m.family === fam).map((m) => (
              <option key={m.key} value={`cmp:${m.key}`}>{m.label}</option>
            ))}
          </optgroup>
        ))}
      </select>
      {body}
      <button className="btn-ghost btn-sm" onClick={onClose}>Done</button>
    </div>
  );
}

/* Explore: the query drawn in the app's own theme, with a reading panel and the table it came from */
function Explore({
  q,
  patchQ,
  rows,
  all,
  icon,
  openCard,
  onInspectChampion,
}: {
  q: Query;
  patchQ: (p: Partial<Query>) => void;
  rows: Row[];
  all: Row[];
  icon: (champion: string) => string | undefined;
  openCard: (card: CardId, row?: Row) => void;
  onInspectChampion: (champion: string, role?: string) => void;
}) {
  const [ref, width] = useWidth(900);
  const [hover, setHover] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string | null>(null);
  const [focusGroup, setFocusGroup] = useState<string | null>(null);

  const m = measureOf(q.measure);
  const mx = measureOf(q.versus);
  const dim = q.slice ? dimensionOf(q.slice) : null;
  const order = useMemo(() => ranked(rows, m, q.dir), [rows, m, q.dir]);
  const shown = order.slice(0, q.limit);
  const groups = useMemo(() => (dim ? groupRows(rows, dim, m, q.dir) : []), [rows, dim, m, q.dir]);
  const cap = captions(q, shown.length, order.length, q.view === "scatter" ? correlation(rows, mx, m) : null);
  const subject = all.find((r) => rowKey(r) === (pinned ?? hover)) ?? null;
  const inFocus = dim && focusGroup ? (r: Row) => dim.of(r) === focusGroup : undefined;

  const drill = (key: string) => {
    if (!dim) return;
    setFocusGroup(null);
    patchQ({ slice: null, filters: [...q.filters.filter((f) => filterId(f) !== `is:${dim.key}`), { type: "is", dim: dim.key, values: [key] }] });
  };
  const pick = (r: Row) => setPinned((p) => (p === rowKey(r) ? null : rowKey(r)));
  const base: ChartBase = { T: APP, icon, width, height: 0, hover, focus: pinned, onHover: setHover, onPick: pick };
  const height = q.view === "scatter" ? Math.round(Math.min(580, Math.max(380, width * 0.58))) : q.view === "time" ? 460 : dim ? groups.length * 46 + 42 : shown.length * 31 + 42;

  const columns = [...new Set([q.measure, ...(q.view === "scatter" ? [q.versus] : []), "role_par_25m", "even_25m", "scaling_slope", "volatility_spread_g", "deconf_wr_all", "gd15_all", "n_2026"])].map(measureOf);
  const tableRows = [...order, ...rows.filter((r) => valueOf(r, m) == null)];

  return (
    <>
      <div className="viz-main">
        <section className="panel">
          <div className="panel-title">
            <span>{cap.title}</span>
            <div className="row">
              {q.view === "rank" && (
                <div className="seg">
                  <button className={q.dir === "asc" ? "on" : ""} onClick={() => patchQ({ dir: "asc" })}>Lowest first</button>
                  <button className={q.dir === "desc" ? "on" : ""} onClick={() => patchQ({ dir: "desc" })}>Highest first</button>
                </div>
              )}
              {q.view === "rank" && !dim && (
                <select aria-label="How many to show" value={q.limit} onChange={(e) => patchQ({ limit: Number(e.target.value) })}>
                  {[10, 15, 25, 40].map((n) => (
                    <option key={n} value={n}>Top {n}</option>
                  ))}
                  <option value={9999}>All {order.length}</option>
                </select>
              )}
              <button className="btn-ghost" disabled={rows.length === 0} onClick={() => openCard("chart")}>Make this a card</button>
            </div>
          </div>
          <div className="panel-sub">{cap.note}</div>

          {dim && q.view !== "rank" && (
            <div className="chip-row viz-groups" onPointerLeave={() => setFocusGroup(null)}>
              {groups.map((g) => (
                <button key={g.key} className={`chip ${focusGroup === g.key ? "active" : ""}`} title={`Open ${g.label}`} onPointerEnter={() => setFocusGroup(g.key)} onFocus={() => setFocusGroup(g.key)} onClick={() => drill(g.key)}>
                  {g.label}
                  <span className="count num">{g.stats.n}</span>
                </button>
              ))}
            </div>
          )}

          <div ref={ref} className="viz-plot">
            {rows.length === 0 ? (
              <div className="empty">No champion role matches every filter. Remove one to see data again.</div>
            ) : q.view === "scatter" ? (
              <ScatterChart {...base} height={height} rows={rows} mx={mx} my={m} inFocus={inFocus} />
            ) : q.view === "time" ? (
              <TimeChart {...base} height={height} rows={rows} series={q.series} groups={dim ? groups : undefined} inFocus={inFocus} />
            ) : dim ? (
              <GroupChart {...base} height={height} groups={groups} m={m} onDrill={(g: Group) => drill(g.key)} />
            ) : (
              <RankChart {...base} height={height} rows={shown} m={m} />
            )}
          </div>
        </section>

        <aside className="panel viz-inspect">
          {subject ? (
            <Subject key={rowKey(subject)} r={subject} m={m} order={order} pinned={pinned === rowKey(subject)} onUnpin={() => setPinned(null)} openCard={openCard} onInspectChampion={onInspectChampion} onLeaveOut={() => {
              const not = q.filters.find((f) => f.type === "not");
              setPinned(null);
              patchQ({ filters: [...q.filters.filter((f) => f.type !== "not"), { type: "not", champions: [...(not?.type === "not" ? not.champions : []), subject.champion] }] });
            }} />
          ) : (
            <Population rows={rows} order={order} m={m} />
          )}
        </aside>
      </div>

      <section className="panel flush">
        <div className="viz-table-head">
          <span className="panel-title">{rows.length} champion roles</span>
          <span className="sm muted">Select a column to rank by it, a row to pin it.</span>
          <button className="btn-ghost btn-sm" disabled={rows.length === 0} onClick={() => downloadCsv(tableRows, "parline_champion_roles.csv")}>Download CSV</button>
        </div>
        <div className="table-wrap viz-table">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Champion</th>
                <th>Role</th>
                <th>{dim && dim.key !== "role" ? dim.label : "Archetype"}</th>
                {columns.map((col) => (
                  <th key={col.key} aria-sort={col.key === q.measure ? (q.dir === "asc" ? "ascending" : "descending") : undefined}>
                    <button className={col.key === q.measure ? "on" : ""} onClick={() => patchQ(col.key === q.measure ? { dir: q.dir === "asc" ? "desc" : "asc" } : { measure: col.key })}>
                      {col.label}
                      {col.key === q.measure && <span aria-hidden="true">{q.dir === "asc" ? " ↑" : " ↓"}</span>}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tableRows.map((r, i) => {
                const k = rowKey(r);
                return (
                  <tr key={k} className={`clickable ${pinned === k ? "pinned" : hover === k ? "hot" : ""}`} tabIndex={0} onClick={() => pick(r)} onKeyDown={(e) => e.key === "Enter" && pick(r)} onPointerEnter={() => setHover(k)}>
                    <td className="num dim">{i + 1}</td>
                    <td><ChampChip name={r.champion} size={22} /></td>
                    <td className="sm muted">{labelRole(r.role)}</td>
                    <td className="sm muted">{(dim && dim.key !== "role" ? dim : dimensionOf("archetype")).name((dim && dim.key !== "role" ? dim : dimensionOf("archetype")).of(r))}</td>
                    {columns.map((col) => {
                      const v = valueOf(r, col);
                      const p = v == null ? "flat" : polarity(v, col);
                      return (
                        <td key={col.key} className={`num ${col.key === q.measure ? "strong" : ""} ${p === "flat" ? "" : p}`}>{fmt(v, col.unit)}</td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

function Population({ rows, order, m }: { rows: Row[]; order: Row[]; m: Measure }) {
  const s = summarize(order.map((r) => valueOf(r, m)!));
  const lowFirst = order.length > 0 && valueOf(order[0], m)! <= valueOf(order[order.length - 1], m)!;
  const [lo, hi] = lowFirst ? [order[0], order[order.length - 1]] : [order[order.length - 1], order[0]];
  return (
    <>
      <div>
        <div className="stat-lbl">Matching the filters</div>
        <div className="viz-big display">{rows.length}</div>
        <div className="stat-sub">champion roles, {new Set(rows.map((r) => r.champion)).size} champions</div>
      </div>
      {s && (
        <>
          <dl className="sim-kv num">
            <dt className="viz-kv-head">{m.label}</dt>
            <dt>Average</dt>
            <dd>{fmt(s.mean, m.unit)}</dd>
            <dt>Median</dt>
            <dd>{fmt(s.median, m.unit)}</dd>
            <dt>Lowest, {lo.champion}</dt>
            <dd>{fmt(s.min, m.unit)}</dd>
            <dt>Highest, {hi.champion}</dt>
            <dd>{fmt(s.max, m.unit)}</dd>
          </dl>
          <p className="sm muted">Hover a mark to read a champion here. Select it to keep it and make its card.</p>
        </>
      )}
    </>
  );
}

function Subject({ r, m, order, pinned, onUnpin, openCard, onInspectChampion, onLeaveOut }: { r: Row; m: Measure; order: Row[]; pinned: boolean; onUnpin: () => void; openCard: (card: CardId, row?: Row) => void; onInspectChampion: (c: string, role?: string) => void; onLeaveOut: () => void }) {
  const v = valueOf(r, m);
  const rank = order.indexOf(r);
  const p = v == null ? "flat" : polarity(v, m);
  const even = [r.even_15m, r.even_25m, r.even_30m, r.even_35m];
  const y = (w: number) => 17 - ((w - 50) / Math.max(4, ...even.map((e) => Math.abs(e - 50)))) * 14;
  const extra = ["role_par_25m", "even_25m", "volatility_spread_g", "deconf_wr_all", "n_2026"].filter((k) => k !== m.key).map(measureOf);
  return (
    <>
      <div className="viz-who">
        <ChampIcon name={r.champion} size={44} />
        <div>
          <div className="viz-name display">{r.champion}</div>
          <div className="sm muted">{labelRole(r.role)}, {dimensionOf("archetype").name(r.archetype).toLowerCase()}</div>
        </div>
      </div>
      <div>
        <div className="stat-lbl">{m.label}</div>
        <div className={`viz-big display ${p === "flat" ? "" : p}`}>{fmt(v, m.unit)}</div>
        <div className="stat-sub">{rank >= 0 ? `${rank + 1} of ${order.length} in this ranking` : "Outside the current filters"}</div>
      </div>
      <dl className="sim-kv num">
        {extra.map((x) => {
          const xv = valueOf(r, x);
          const xp = xv == null ? "flat" : polarity(xv, x);
          return [<dt key={x.key}>{x.label}</dt>, <dd key={`${x.key}v`} className={xp === "flat" ? "" : xp}>{fmt(xv, x.unit)}</dd>];
        })}
        <dt>Even-gold win, 15m to 35m</dt>
        <dd>
          <svg width="64" height="34" viewBox="0 0 64 34" aria-label={even.map((e) => `${e}%`).join(", ")}>
            <line x1="0" x2="64" y1="17" y2="17" stroke="var(--border-strong)" />
            <polyline points={even.map((e, i) => `${4 + i * 18.6},${y(e)}`).join(" ")} fill="none" stroke="var(--text)" strokeWidth="1.5" strokeLinejoin="round" />
            <circle cx={4 + 3 * 18.6} cy={y(even[3])} r="3" className={`fill-${even[3] >= 50 ? "pos" : "neg"}`} />
          </svg>
        </dd>
      </dl>
      <p className="sm muted">{sentence(r.curve_shape)}. Best spot: {r.ideal_spot}.</p>
      <div className="viz-actions">
        <button className="btn" onClick={() => openCard("champion", r)}>Make its champion card</button>
        <button className="btn-ghost" onClick={() => openCard("matchups", r)}>Matchups</button>
        <button className="btn-ghost" onClick={() => openCard("duel", r)}>Head to head</button>
      </div>
      <div className="viz-links">
        <button className="link-btn" onClick={() => onInspectChampion(r.champion, r.role)}>Open the dossier</button>
        <button className="link-btn" onClick={onLeaveOut}>Leave out</button>
        {pinned && <button className="link-btn" onClick={onUnpin}>Unpin</button>}
      </div>
    </>
  );
}

/* Cards: the same data set as fixed-size graphics, exported at 2x */
function ChampInput({ value, options, onPick, label }: { value: string; options: string[]; onPick: (c: string) => void; label: string }) {
  const [text, setText] = useState("");
  const matches = text.trim() ? options.filter((c) => c.toLowerCase().includes(text.trim().toLowerCase())).slice(0, 8) : [];
  const choose = (c: string) => { onPick(c); setText(""); };
  return (
    <div className="jump">
      <input type="text" className="viz-pick" aria-label={label} placeholder={value || "Search champions"} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && matches[0]) choose(matches[0]); else if (e.key === "Escape") setText(""); }} />
      {matches.length > 0 && (
        <div className="jump-menu" style={{ left: 0, right: "auto" }}>
          {matches.map((c) => (
            <ChampChip key={c} name={c} size={20} onClick={() => choose(c)} />
          ))}
        </div>
      )}
    </div>
  );
}

function StudioView({ ds, q, rows, st, patchSt, setSt, champions }: { ds: VisualizerDataset; q: Query; rows: Row[]; st: Studio; patchSt: (p: Partial<Studio>) => void; setSt: (f: (s: Studio) => Studio) => void; champions: string[] }) {
  const assets = useContext(AssetsContext);
  const svgRef = useRef<SVGSVGElement>(null);
  const [status, setStatus] = useState("");
  const [data, setData] = useState<{ key: string; a: VisualizerChampionCard; b?: VisualizerChampionCard } | null>(null);
  const [busy, setBusy] = useState(false);

  const roles = ds.rows.filter((r) => r.champion === st.champ).sort((a, b) => b.n_2026 - a.n_2026).map((r) => r.role);
  const role = roles.includes(st.role) ? st.role : roles[0] ?? st.role;
  const field = useMemo(() => ds.rows.filter((r) => r.role === role), [ds, role]);
  const rivals = useMemo(() => [...field].sort((a, b) => b.n_2026 - a.n_2026).map((r) => r.champion).filter((c) => c !== st.champ), [field, st.champ]);
  const rival = rivals.includes(st.rival) ? st.rival : rivals[0] ?? "";
  const needs = st.card === "champion" || st.card === "matchups" ? "one" : st.card === "duel" ? "two" : null;
  const minPicks = Math.max(5, ...q.filters.map((f) => (f.type === "cmp" && f.measure === "n_2026" && f.op === "min" ? f.value : 0)));
  const exclude = q.filters.flatMap((f) => (f.type === "not" ? f.champions : []));
  const key = `${needs}|${st.champ}|${role}|${needs === "two" ? rival : st.shell}|${minPicks}|${exclude.join()}`;

  useEffect(() => {
    if (!needs || (needs === "two" && !rival)) return;
    let alive = true;
    setBusy(true);
    const common = { role, shell_id: st.shell, min_picks: minPicks, exclude };
    Promise.all([
      api.visualizerChampionCard({ champion: st.champ, ...common, ...(needs === "two" ? { custom_opponents: [rival] } : {}) }),
      needs === "two" ? api.visualizerChampionCard({ champion: rival, ...common }) : undefined,
    ])
      .then(([a, b]) => alive && setData({ key, a, b }))
      .catch((e) => alive && setStatus(`The card didn't load. ${e}`))
      .finally(() => alive && setBusy(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const c: CardCtx = {
    T: CARD[st.theme],
    icon: (name) => proxiedAssetUrl(assets.champions[name]) || undefined,
    splash: (name) => {
      const file = assets.champions[name]?.match(/\/([^/]+)\.png$/)?.[1];
      return file && proxiedAssetUrl(`https://ddragon.leagueoflegends.com/cdn/img/champion/splash/${file}_0.jpg`);
    },
    svgRef,
    title: st.title,
    sub: st.sub,
  };
  const pool = q.filters.length ? q.filters.map(describeFilter).join("; ") : "Every 2026 champion role";
  const poolNote = pool.length > 64 ? `${pool.slice(0, 62)}…` : pool;
  const toChampion = (r: Row) => patchSt({ card: "champion", champ: r.champion, role: r.role });
  const m = measureOf(q.measure);
  const dim = q.slice ? dimensionOf(q.slice) : null;
  const order = ranked(rows, m, q.dir);
  const cap = captions(q, Math.min(q.limit, 15, order.length), order.length, q.view === "scatter" ? correlation(rows, measureOf(q.versus), m) : null);
  const chartBase = { T: c.T, icon: c.icon };
  const slug = (st.card === "chart" ? cap.title : needs ? `${st.champ} ${role} ${st.card}${needs === "two" ? ` ${rival}` : ""}` : st.card).toLowerCase().replace(/[^a-z0-9]+/g, "_");
  const fresh = data && data.key === key;

  const run = async (verb: string, done: string, job: (svg: SVGSVGElement) => Promise<void>) => {
    if (!svgRef.current) return;
    setStatus(verb);
    try {
      await job(svgRef.current);
      setStatus(done);
    } catch (e) {
      setStatus(`That didn't work. ${e instanceof Error ? e.message : e}`);
    }
  };

  return (
    <div className="viz-layout">
      <aside className="panel flush viz-rail">
        <div className="viz-cardlist">
          {CARDS.map((card) => (
            <button key={card.id} className={st.card === card.id ? "current" : ""} aria-pressed={st.card === card.id} onClick={() => patchSt({ card: card.id })}>
              <strong>{card.name}</strong>
              <span>{card.id === "chart" ? cap.title : card.about}</span>
            </button>
          ))}
        </div>

        <div className="viz-options">
          {needs && (
            <div className="field">
              <span>Champion</span>
              <ChampInput label="Champion" value={st.champ} options={champions.filter((ch) => ds.rows.some((r) => r.champion === ch))} onPick={(champ) => patchSt({ champ })} />
            </div>
          )}
          {needs && roles.length > 1 && (
            <div className="field">
              <span>Role</span>
              <div className="chip-row">
                {roles.map((r) => (
                  <button key={r} className={`chip ${role === r ? "active" : ""}`} onClick={() => patchSt({ role: r })}>{labelRole(r)}</button>
                ))}
              </div>
            </div>
          )}
          {needs === "two" && (
            <div className="field">
              <span>Against</span>
              <ChampInput label="Opponent" value={rival} options={rivals} onPick={(r) => patchSt({ rival: r })} />
            </div>
          )}
          {(st.card === "champion" || st.card === "duel") && (
            <div className="field">
              <span>Curve</span>
              <select value={st.basis} onChange={(e) => patchSt({ basis: e.target.value as Basis })}>
                <option value="role_par">Role par</option>
                <option value="team_par">Team par</option>
                <option value="even_win_pct">Win rate at even gold</option>
              </select>
            </div>
          )}
          {st.card === "champion" && (
            <label className="viz-check">
              <input type="checkbox" checked={st.showTrap} onChange={(e) => patchSt({ showTrap: e.target.checked })} />
              Draw the worst-spot curve
            </label>
          )}
          {st.card === "matchups" && (
            <>
              <div className="field">
                <span>Team shape</span>
                <select value={st.shell} onChange={(e) => patchSt({ shell: e.target.value })}>
                  {ds.shells.map((s) => (
                    <option key={s.id} value={s.id}>{s.label}</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <span>Opponents</span>
                <div className="seg">
                  <button className={st.field === "tiered" ? "on" : ""} onClick={() => patchSt({ field: "tiered" })}>Best, middle, worst</button>
                  <button className={st.field === "top12" ? "on" : ""} onClick={() => patchSt({ field: "top12" })}>Most picked</button>
                </div>
              </div>
            </>
          )}
          {st.card === "extremes" && (
            <>
              <div className="field">
                <span>Measure</span>
                <select value={st.extremes} onChange={(e) => patchSt({ extremes: e.target.value })}>
                  <MeasureOptions only={(x) => x.zero !== undefined} />
                </select>
              </div>
              <div className="field">
                <span>Under names</span>
                <div className="seg">
                  {([["even", "Even-gold win"], ["picks", "Picks"], ["none", "Nothing"]] as const).map(([v, label]) => (
                    <button key={v} className={st.under === v ? "on" : ""} onClick={() => patchSt({ under: v })}>{label}</button>
                  ))}
                </div>
              </div>
            </>
          )}
          {st.card === "volatility" && (
            <div className="field">
              <span>Rank by</span>
              <div className="seg">
                <button className={st.volSort === "volatility_spread_g" ? "on" : ""} onClick={() => patchSt({ volSort: "volatility_spread_g" })}>Full spread</button>
                <button className={st.volSort === "comp_swing_g" ? "on" : ""} onClick={() => patchSt({ volSort: "comp_swing_g" })}>Team shape only</button>
              </div>
            </div>
          )}
          {st.card === "windows" && (
            <>
              <div className="field">
                <span>Measure</span>
                <div className="seg">
                  {Object.entries(SERIES).map(([k, s]) => (
                    <button key={k} className={st.windows === k ? "on" : ""} onClick={() => patchSt({ windows: k as SeriesKey })}>{s.label}</button>
                  ))}
                </div>
              </div>
              <div className="field">
                <span>Champions</span>
                <div className="seg">
                  {[8, 12, 16].map((n) => (
                    <button key={n} className={st.windowCount === n ? "on" : ""} onClick={() => patchSt({ windowCount: n })}>{n}</button>
                  ))}
                </div>
              </div>
            </>
          )}
          {!needs && <p className="sm muted">Uses the filters above: {rows.length} champion roles.</p>}
          <div className="field">
            <span>Headline</span>
            <input type="text" aria-label="Headline" placeholder="Written for you" value={st.title} onChange={(e) => setSt((s) => ({ ...s, title: e.target.value }))} />
          </div>
          <div className="field">
            <span>Subheading</span>
            <input type="text" aria-label="Subheading" placeholder="Written for you" value={st.sub} onChange={(e) => setSt((s) => ({ ...s, sub: e.target.value }))} />
          </div>
        </div>
      </aside>

      <section className="viz-stage">
        <div className="row between">
          <div className="row">
            <div className="seg" role="group" aria-label="Card colours">
              <button className={st.theme === "dark" ? "on" : ""} onClick={() => setSt((s) => ({ ...s, theme: "dark" }))}>Dark</button>
              <button className={st.theme === "light" ? "on" : ""} onClick={() => setSt((s) => ({ ...s, theme: "light" }))}>Light</button>
            </div>
            <span className="sm muted" role="status">{status || "Exports at twice this size."}</span>
          </div>
          <div className="row">
            <button className="btn-ghost" onClick={() => run("Copying…", "Copied to the clipboard.", (svg) => copySvgAsPng(svg, 2))}>Copy image</button>
            <button className="btn" onClick={() => run("Drawing the PNG…", `Downloaded parline_${slug}.png.`, (svg) => downloadSvgAsPng(svg, `parline_${slug}.png`, 2))}>Download PNG</button>
          </div>
        </div>

        <div className={`viz-canvas ${busy ? "busy" : ""}`} data-theme={st.theme}>
          {needs && !fresh ? (
            <div className="loading">{busy ? `Scoring ${st.champ}'s drafts…` : "Pick a champion to draw its card."}</div>
          ) : st.card === "champion" ? (
            <ChampionCard c={c} data={data!.a} basis={st.basis} showTrap={st.showTrap} />
          ) : st.card === "matchups" ? (
            <MatchupCard c={c} data={data!.a} mode={st.field} />
          ) : st.card === "duel" ? (
            data!.b && <DuelCard c={c} a={data!.a} b={data!.b} rowA={field.find((r) => r.champion === st.champ)!} rowB={field.find((r) => r.champion === rival)!} field={field} basis={st.basis} />
          ) : rows.length === 0 ? (
            <div className="empty">No champion role matches every filter. Remove one to draw this card.</div>
          ) : st.card === "extremes" ? (
            <ExtremesCard c={c} rows={rows} m={measureOf(st.extremes)} sub={st.under} poolNote={poolNote} onPick={toChampion} />
          ) : st.card === "volatility" ? (
            <VolatilityCard c={c} rows={rows} sort={st.volSort} poolNote={poolNote} onPick={toChampion} />
          ) : st.card === "windows" ? (
            <WindowsCard c={c} rows={rows} series={st.windows} count={st.windowCount} poolNote={poolNote} onPick={toChampion} />
          ) : (
            (() => {
              const groups = dim ? groupRows(rows, dim, m, q.dir) : [];
              const shown = order.slice(0, Math.min(q.limit, 15));
              const height = q.view === "scatter" ? 620 : q.view === "time" ? 560 : dim ? groups.length * 58 + 54 : shown.length * 40 + 54;
              return (
                <ChartCard c={c} kicker={q.view === "time" ? SERIES[q.series].label : m.label} tag={poolNote} title={cap.title} sub={cap.note} height={height}>
                  {(box) =>
                    q.view === "scatter" ? (
                      <ScatterChart {...chartBase} {...box} rows={rows} mx={measureOf(q.versus)} my={m} />
                    ) : q.view === "time" ? (
                      <TimeChart {...chartBase} {...box} rows={rows} series={q.series} groups={dim ? groups : undefined} />
                    ) : dim ? (
                      <GroupChart {...chartBase} {...box} groups={groups} m={m} />
                    ) : (
                      <RankChart {...chartBase} {...box} rows={shown} m={m} />
                    )
                  }
                </ChartCard>
              );
            })()
          )}
        </div>
      </section>
    </div>
  );
}
