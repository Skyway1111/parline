import { useEffect, useState } from "react";
import { api, ChampionDirRow, MetaPayload } from "../api";
import { ChampChip, ChampIcon, InfoTip, labelRole } from "../ui";

const ROLES = ["ALL", "top", "jng", "mid", "bot", "sup"];
const META_TAGS = ["ALL", "Late King", "Sleeper", "Meta Trap", "Late Scaler", "Early Tempo"];
const SPOTLIGHTS = ["Ornn", "Ezreal", "Jayce", "Xayah", "Aurelion Sol", "Yone", "Azir", "Jinx", "Lee Sin", "K'Sante"];

function fmtSigned(v: number | null | undefined, suffix = ""): string {
  if (v == null || Number.isNaN(v)) return "—";
  const r = Math.round(v);
  return `${r > 0 ? "+" : ""}${r.toLocaleString()}${suffix}`;
}

function fmtPP(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return "—";
  const clean = Math.abs(v) < 0.05 ? 0 : v;
  return `${clean > 0 ? "+" : ""}${clean.toFixed(1)}pp`;
}

function tagBadgeClass(tag: string | null | undefined): string {
  if (!tag) return "badge-blue";
  if (tag === "Meta Trap") return "badge-rose";
  if (tag === "Late King" || tag === "Sleeper") return "badge-teal";
  if (tag === "Late Scaler") return "badge-violet";
  if (tag === "Early Tempo") return "badge-amber";
  return "badge-blue";
}

export function ChampionView({
  meta,
  initialChampion,
  initialRole,
  onSelectChampion,
  onOpenGame,
}: {
  meta: MetaPayload;
  initialChampion: string | null;
  initialRole?: string;
  onSelectChampion: (c: string | null, role?: string) => void;
  onOpenGame: (gameId: string) => void;
}) {
  const [mode, setMode] = useState<"directory" | "dossier">(initialChampion ? "dossier" : "directory");
  const [champ, setChamp] = useState<string>(initialChampion || "Ornn");
  const [role, setRole] = useState<string | undefined>(initialRole);

  // Directory state
  const [dirRole, setDirRole] = useState("ALL");
  const [dirTag, setDirTag] = useState("ALL");
  const [dirSort, setDirSort] = useState("n_2026");
  const [dirQ, setDirQ] = useState("");
  const [dirRows, setDirRows] = useState<ChampionDirRow[]>([]);
  const [dirBusy, setDirBusy] = useState(false);

  // Dossier state
  const [query, setQuery] = useState("");
  const [dossier, setDossier] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (initialChampion) {
      setChamp(initialChampion);
      setRole(initialRole);
      setMode("dossier");
    }
  }, [initialChampion, initialRole]);

  useEffect(() => {
    if (mode !== "directory") return;
    let alive = true;
    setDirBusy(true);
    const t = setTimeout(() => {
      api
        .championsDirectory({ role: dirRole, tag: dirTag, q: dirQ, sort: dirSort })
        .then((res) => {
          if (alive) setDirRows(res.champions);
        })
        .finally(() => {
          if (alive) setDirBusy(false);
        });
    }, 90);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [mode, dirRole, dirTag, dirQ, dirSort]);

  useEffect(() => {
    if (mode !== "dossier") return;
    let alive = true;
    setBusy(true);
    api
      .championDossier(champ, role)
      .then((res) => {
        if (alive) {
          setDossier(res);
          onSelectChampion(champ, role);
        }
      })
      .finally(() => {
        if (alive) setBusy(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, champ, role]);

  const openDossier = (c: string, r?: string) => {
    setChamp(c);
    setRole(r);
    setQuery("");
    setMode("dossier");
  };

  // === DIRECTORY VIEW ===
  if (mode === "directory") {
    return (
      <>
        <div className="page-header">
          <div>
            <h1 className="page-title">Champions — First-Principles Physics &amp; 2026 Pro Reality</h1>
            <p className="page-desc">
              All {meta.counts.champions} champions evaluated from the combat calculator &amp; Riot ability physics, cross-checked against 2026 skill-deconfounded pro data.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="text"
              placeholder="Filter champion or archetype…"
              value={dirQ}
              onChange={(e) => setDirQ(e.target.value)}
              style={{ width: 220 }}
            />
            <select value={dirSort} onChange={(e) => setDirSort(e.target.value)}>
              <option value="n_2026">Sort: 2026 Pro Picks</option>
              <option value="even35">Sort: Physics Even35%</option>
              <option value="par35">Sort: Best 35m Gold-Par</option>
              <option value="late_wr">Sort: 2026 Late WR (≥34m)</option>
              <option value="gd15">Sort: 2026 Deconf GD@15</option>
              <option value="name">Sort: Name (A–Z)</option>
            </select>
          </div>
        </div>

        <div className="card" style={{ padding: "12px 14px", display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="chip-row">
            {ROLES.map((r) => (
              <button key={r} className={`chip ${dirRole === r ? "active" : ""}`} onClick={() => setDirRole(r)}>
                {r === "ALL" ? "All Roles" : labelRole(r)}
              </button>
            ))}
          </div>
          <div className="chip-row">
            {META_TAGS.map((tg) => (
              <button key={tg} className={`chip ${dirTag === tg ? "active" : ""}`} onClick={() => setDirTag(tg)} style={{ fontSize: 11.5 }}>
                {tg === "ALL" ? "All Classifications" : tg}
              </button>
            ))}
          </div>
        </div>

        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div style={{ overflowX: "auto" }}>
            <table className="compact-table">
              <thead>
                <tr>
                  <th>Champion</th>
                  <th>Role</th>
                  <th>Archetype</th>
                  <th>Atk / Combat Rng</th>
                  <th>Phys Even 15→35m</th>
                  <th>35m Gold-Par</th>
                  <th>2026 Picks / T1 Bans</th>
                  <th>2026 Deconf GD@15</th>
                  <th>2026 Late (≥34m)</th>
                  <th>Tag</th>
                </tr>
              </thead>
              <tbody>
                {dirBusy && dirRows.length === 0 && (
                  <tr>
                    <td colSpan={10} style={{ textAlign: "center", padding: 24, color: "var(--text-muted)" }}>
                      Loading champion directory…
                    </td>
                  </tr>
                )}
                {dirRows.map((row) => (
                  <tr
                    key={`${row.champion}-${row.role}`}
                    style={{ cursor: "pointer" }}
                    onClick={() => openDossier(row.champion, row.role)}
                  >
                    <td>
                      <ChampChip name={row.champion} size={22} />
                    </td>
                    <td style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{labelRole(row.role)}</td>
                    <td className="mono" style={{ fontSize: 11, color: "var(--text-dim)" }}>
                      {row.archetype.replace(/_/g, " ")}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {row.attack_range} / <span style={{ color: "var(--text-muted)" }}>{row.combat_range}</span>
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {row.even15.toFixed(1)}% →{" "}
                      <strong className={row.even35 >= 51.5 ? "pos" : row.even35 <= 48.5 ? "neg" : ""}>
                        {row.even35.toFixed(1)}%
                      </strong>
                    </td>
                    <td className={`mono ${row.par35 <= -250 ? "pos" : row.par35 >= 250 ? "neg" : ""}`} style={{ fontWeight: 600 }}>
                      {fmtSigned(row.par35, "g")}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {row.n_2026.toLocaleString()}{" "}
                      <span style={{ color: "var(--text-dim)" }}>/ {row.bans_2026_t1}</span>
                    </td>
                    <td className={`mono ${(row.deconf_gd15_26 ?? 0) >= 80 ? "pos" : (row.deconf_gd15_26 ?? 0) <= -80 ? "neg" : ""}`}>
                      {fmtSigned(row.deconf_gd15_26, "g")}
                    </td>
                    <td className={`mono ${(row.late_wr_pp_26 ?? 0) >= 2 ? "pos" : (row.late_wr_pp_26 ?? 0) <= -2 ? "neg" : ""}`}>
                      {row.late_n_26 >= 10 ? (
                        <>
                          {fmtPP(row.late_wr_pp_26)}{" "}
                          <span style={{ color: "var(--text-dim)", fontSize: 10 }}>({row.late_n_26})</span>
                        </>
                      ) : (
                        <span style={{ color: "var(--text-dim)" }}>—</span>
                      )}
                    </td>
                    <td>
                      {row.meta_tag && <span className={`badge ${tagBadgeClass(row.meta_tag)}`}>{row.meta_tag}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </>
    );
  }

  // === FULL CHAMPION ANALYSIS DOSSIER ===
  const filtered = query.trim()
    ? meta.champions.filter((c) => c.toLowerCase().includes(query.toLowerCase())).slice(0, 12)
    : [];

  const curve: Array<{ minute: number; even_win_pct: number; par_gold: number }> = dossier?.scaling_curve ?? [];
  const kit = dossier?.kit_profile ?? null;
  const calc = dossier?.calc_specs ?? null;
  const v2pro = dossier?.v2_pro_stats ?? null;
  const p26 = v2pro?.pro_2026 ?? null;
  const pall = v2pro?.pro_all ?? null;

  return (
    <>
      <div className="page-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button className="btn-ghost" onClick={() => setMode("directory")}>
            ← All {meta.counts.champions} Champions
          </button>
          <div className="chip-row">
            {SPOTLIGHTS.map((c) => (
              <button
                key={c}
                className={`chip ${champ === c ? "active" : ""}`}
                style={{ display: "inline-flex", alignItems: "center", gap: 5, paddingLeft: 5, fontSize: 11.5 }}
                onClick={() => openDossier(c, undefined)}
              >
                <ChampIcon name={c} size={16} />
                {c}
              </button>
            ))}
          </div>
        </div>

        <div style={{ position: "relative" }}>
          <input
            type="text"
            placeholder="Jump to champion…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && filtered.length > 0) {
                e.preventDefault();
                openDossier(filtered[0], undefined);
              } else if (e.key === "Escape") {
                setQuery("");
              }
            }}
            style={{ width: 200 }}
          />
          {filtered.length > 0 && (
            <div
              style={{
                position: "absolute",
                top: 36,
                right: 0,
                width: 210,
                background: "var(--bg-card)",
                border: "1px solid var(--border-strong)",
                borderRadius: 8,
                zIndex: 25,
                overflow: "hidden",
              }}
            >
              {filtered.map((c) => (
                <div
                  key={c}
                  style={{ padding: "7px 10px", cursor: "pointer", borderBottom: "1px solid var(--border)" }}
                  onClick={() => openDossier(c, undefined)}
                >
                  <ChampChip name={c} size={20} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {busy && !dossier && <div className="loading">Loading complete champion telemetry…</div>}

      {dossier && kit && calc && (
        <>
          {/* Champion Header Card */}
          <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <ChampIcon name={dossier.champion} size={56} borderColor="rgba(45, 212, 191, 0.55)" />
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <h2 style={{ fontSize: 22, fontWeight: 700 }}>{dossier.champion}</h2>
                  <div className="chip-row">
                    {dossier.played_roles.map((r: string) => (
                      <button
                        key={r}
                        className={`chip ${dossier.role === r ? "active" : ""}`}
                        onClick={() => setRole(r)}
                        style={{ fontSize: 11.5 }}
                      >
                        {labelRole(r)}
                      </button>
                    ))}
                  </div>
                  {v2pro?.meta_tag && <span className={`badge ${tagBadgeClass(v2pro.meta_tag)}`}>{v2pro.meta_tag}</span>}
                  {(kit.tags as string[]).slice(0, 4).map((t) => (
                    <span key={t} className="badge badge-blue">{t}</span>
                  ))}
                </div>
                <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 6 }}>
                  Archetype: <strong style={{ color: "var(--text)" }}>{calc.archetype.replace(/_/g, " ")}</strong>
                  {" · "}Item Economy: <strong style={{ color: "var(--text)" }}>{kit.item_cost.toLocaleString()}g</strong> ({kit.items_at_25m} @ 25m)
                  {" · "}Range: <strong style={{ color: "var(--text)" }}>{calc.ranges.attack} AA / {calc.ranges.combat} Combat</strong>
                  {" · "}Mix:{" "}
                  <strong style={{ color: "var(--amber)" }}>{kit.damage_mix.phys_pct}% AD</strong> /{" "}
                  <strong style={{ color: "var(--violet)" }}>{kit.damage_mix.magic_pct}% AP</strong>
                  {kit.damage_mix.true_pct >= 1 && <> / <strong>{kit.damage_mix.true_pct}% True</strong></>}
                </div>
              </div>
            </div>

            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <div className="mini-kpi" style={{ minWidth: 128 }}>
                <div className="mini-kpi-lbl">Physics Curve</div>
                <div className="mini-kpi-val" style={{ fontSize: 13.5, color: "var(--teal)" }}>{dossier.curve_shape}</div>
                <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                  Par25: {fmtSigned(dossier.par_25m, "g")}
                </div>
              </div>
              <div className="mini-kpi" style={{ minWidth: 128 }}>
                <div className="mini-kpi-lbl">2026 Pro Presence</div>
                <div className="mini-kpi-val">{p26?.n ?? 0} picks</div>
                <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                  {v2pro?.bans_2026_t1 ?? 0} T1 bans
                </div>
              </div>
              <div className="mini-kpi" style={{ minWidth: 128 }}>
                <div className="mini-kpi-lbl">2026 Deconf GD@15</div>
                <div className={`mini-kpi-val ${(p26?.deconf_gd15 ?? 0) >= 0 ? "pos" : "neg"}`}>
                  {fmtSigned(p26?.deconf_gd15, "g")}
                </div>
                <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                  Phys Exp: {fmtSigned(p26?.phys_gd15, "g")}
                </div>
              </div>
              <div className="mini-kpi" style={{ minWidth: 128 }}>
                <div className="mini-kpi-lbl">2026 Late (≥34m)</div>
                <div className={`mini-kpi-val ${(p26?.late_wr_pp ?? 0) >= 0 ? "pos" : "neg"}`}>
                  {p26?.late_n >= 8 ? fmtPP(p26?.late_wr_pp) : "—"}
                </div>
                <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                  n = {p26?.late_n ?? 0} late games
                </div>
              </div>
            </div>
          </div>

          {/* ROW 1: Pure-Physics Scaling Curve + Skill-Deconfounded Pro Reality */}
          <div className="grid-2">
            <div className="card">
              <div className="card-title">
                <span>
                  Pure-Physics Scaling Curve (10m → 40m)
                  <InfoTip text="Zero-shot 5v5 win % at flat gold (teal) and bisected Gold-Par (amber) from the combat calculator against 4 balanced pro benchmarks." />
                </span>
                <span className="badge badge-teal">{dossier.curve_shape}</span>
              </div>
              <div className="card-sub">Teal = Even-Gold Win% · Amber = Gold-Par needed (negative = deficit tolerated)</div>
              <svg viewBox="0 0 540 210" width="100%" height="210">
                {(() => {
                  const vals = curve.map((c) => c.even_win_pct);
                  const minW = Math.min(43, Math.floor((Math.min(...vals) - 2) / 2) * 2);
                  const maxW = Math.max(57, Math.ceil((Math.max(...vals) + 2) / 2) * 2);
                  const span = Math.max(10, maxW - minW);
                  const yW = (w: number) => 148 - ((w - minW) / span) * 120;
                  const xM = (m: number) => 56 + ((m - 10) / 30) * 448;
                  const y50 = yW(50);
                  const pts = curve.map((c) => ({ ...c, x: xM(c.minute), y: yW(c.even_win_pct) }));
                  return (
                    <>
                      <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                        <line x1="48" y1="28" x2="516" y2="28" />
                        <line x1="48" y1="148" x2="516" y2="148" />
                      </g>
                      <line x1="48" y1={y50} x2="516" y2={y50} stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                      <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                        <text x="42" y="32">{maxW}%</text>
                        <text x="42" y={y50 + 3}>50%</text>
                        <text x="42" y="152">{minW}%</text>
                      </g>
                      {pts.length > 1 && (
                        <>
                          <polygon
                            fill="rgba(45, 212, 191, 0.10)"
                            points={`${pts[0].x},${y50} ${pts.map((p) => `${p.x},${p.y}`).join(" ")} ${pts[pts.length - 1].x},${y50}`}
                          />
                          <polyline fill="none" stroke="var(--teal)" strokeWidth="2.5" points={pts.map((p) => `${p.x},${p.y}`).join(" ")} />
                        </>
                      )}
                      {pts.map((p) => (
                        <g key={p.minute}>
                          <circle cx={p.x} cy={p.y} r="4" fill="var(--teal)" />
                          <text x={p.x} y={Math.max(16, p.y - 9)} fill="var(--teal)" fontSize="9.5" fontWeight="600" fontFamily="var(--font-mono)" textAnchor="middle">
                            {p.even_win_pct.toFixed(1)}%
                          </text>
                          <text x={p.x} y="168" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                            {p.minute}m
                          </text>
                          <text x={p.x} y="186" fill={p.par_gold <= 0 ? "var(--teal)" : "var(--amber)"} fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="middle">
                            {p.par_gold > 0 ? "+" : ""}{Math.round(p.par_gold)}g
                          </text>
                        </g>
                      ))}
                    </>
                  );
                })()}
              </svg>
            </div>

            {/* Skill-Deconfounded Pro Reality Check */}
            <div className="card">
              <div className="card-title">
                <span>
                  Skill-Deconfounded Pro Reality (Validation Only)
                  <InfoTip text="Never fed into the physics engine! Shows actual pro performance after subtracting team & player rating gaps." />
                </span>
              </div>
              <div className="card-sub">Win-rate residual (Actual − Pregame Skill Exp) by game length bucket</div>

              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Cohort</th>
                    <th>Games</th>
                    <th>Overall Res</th>
                    <th>Early (&lt;28m)</th>
                    <th>Mid (28–34m)</th>
                    <th>Late (≥34m)</th>
                    <th>Deconf GD@15</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    { label: "2026 OOS", d: p26 },
                    { label: "2024–2026", d: pall },
                  ].map(({ label, d }) => (
                    <tr key={label}>
                      <td style={{ fontWeight: 600 }}>{label}</td>
                      <td className="mono">{d?.n?.toLocaleString() ?? 0}</td>
                      <td className={`mono ${(d?.deconf_wr_pp ?? 0) >= 0 ? "pos" : "neg"}`}>{fmtPP(d?.deconf_wr_pp)}</td>
                      <td className={`mono ${(d?.early_wr_pp ?? 0) >= 0 ? "pos" : "neg"}`}>
                        {d?.early_n >= 5 ? `${fmtPP(d.early_wr_pp)} (${d.early_n})` : "—"}
                      </td>
                      <td className={`mono ${(d?.mid_wr_pp ?? 0) >= 0 ? "pos" : "neg"}`}>
                        {d?.mid_n >= 5 ? `${fmtPP(d.mid_wr_pp)} (${d.mid_n})` : "—"}
                      </td>
                      <td className={`mono ${(d?.late_wr_pp ?? 0) >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        {d?.late_n >= 5 ? `${fmtPP(d.late_wr_pp)} (${d.late_n})` : "—"}
                      </td>
                      <td className={`mono ${(d?.deconf_gd15 ?? 0) >= 0 ? "pos" : "neg"}`}>{fmtSigned(d?.deconf_gd15, "g")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* Kit Mechanics & Scaling Ratios */}
              <div style={{ marginTop: 14, display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gap: 8 }}>
                {[
                  { lbl: "Gold Elast", val: calc.scaling_ratios.gold_elast_dmg.toFixed(2) },
                  { lbl: "2→4 Slope", val: `${calc.scaling_ratios.late_slope_2to4.toFixed(2)}×` },
                  { lbl: "Tank Shred", val: calc.scaling_ratios.tank_shred_ratio.toFixed(2) },
                  { lbl: "Lv6 Spike", val: `${calc.scaling_ratios.lv6_ult_spike.toFixed(2)}×` },
                  { lbl: "AA Share @3", val: `${calc.scaling_ratios.aa_frac_k3}%` },
                  { lbl: "Waveclear", val: calc.scaling_ratios.waveclear.toFixed(2) },
                  { lbl: "Jg DPS", val: `${calc.scaling_ratios.jg_clear_dps}` },
                  { lbl: "Def Tools", val: kit.defensive_tools.toFixed(2) },
                ].map((m) => (
                  <div key={m.lbl} className="mini-kpi" style={{ padding: "7px 9px" }}>
                    <div className="mini-kpi-lbl">{m.lbl}</div>
                    <div className="mini-kpi-val" style={{ fontSize: 13 }}>{m.val}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* ROW 2: Complete First-Principles Combat Calculator Telemetry */}
          <div className="card">
            <div className="card-title">
              <span>Combat Calculator Progression (Lv 3 → 4 Items) &amp; Riot Kit Attributes</span>
              <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                Base: {calc.base_stats.hp} HP (+{calc.base_stats.hp_pl}) · {calc.base_stats.ar} AR (+{calc.base_stats.ar_pl}) · {calc.base_stats.mr} MR · {calc.base_stats.ad} AD (+{calc.base_stats.ad_pl}) · {calc.base_stats.ms} MS{calc.base_stats.manaless ? " · Manaless" : ""}
              </span>
            </div>
            <div className="grid-asymmetric" style={{ marginTop: 8 }}>
              <div style={{ overflowX: "auto" }}>
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Stage</th>
                      <th>10s Dmg vs Squishy</th>
                      <th>10s Dmg vs Tank</th>
                      <th>HP</th>
                      <th>AR / MR</th>
                      <th>Self Heal</th>
                    </tr>
                  </thead>
                  <tbody>
                    {calc.combat_stages.map((st: any) => {
                      const maxSq = Math.max(1, ...calc.combat_stages.map((x: any) => x.dmg_sq));
                      const pctSq = Math.min(100, (st.dmg_sq / maxSq) * 100);
                      return (
                        <tr key={st.stage}>
                          <td style={{ fontWeight: 600 }}>{st.stage}</td>
                          <td>
                            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                              <div style={{ flex: 1, height: 8, background: "var(--bg-elev)", borderRadius: 4, overflow: "hidden", minWidth: 70 }}>
                                <div style={{ width: `${pctSq}%`, height: "100%", background: "var(--teal)" }} />
                              </div>
                              <span className="mono" style={{ minWidth: 46, textAlign: "right" }}>{st.dmg_sq.toLocaleString()}</span>
                            </div>
                          </td>
                          <td className="mono" style={{ color: "var(--amber)" }}>{st.dmg_tk.toLocaleString()}</td>
                          <td className="mono">{st.hp.toLocaleString()}</td>
                          <td className="mono" style={{ color: "var(--text-muted)" }}>{st.ar} / {st.mr}</td>
                          <td className="mono pos">{st.heal > 0 ? `+${st.heal}` : "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ background: "var(--bg-elev)", borderRadius: 8, padding: 11, border: "1px solid var(--border)" }}>
                  <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600, marginBottom: 6 }}>Range &amp; Reach Envelope</div>
                  <div className="mono" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6, fontSize: 11.5 }}>
                    <div>Auto Attack: <strong>{calc.ranges.attack}</strong></div>
                    <div>Effective Combat: <strong className="pos">{calc.ranges.combat}</strong></div>
                    <div>Median Spell: <strong>{calc.ranges.spell_med}</strong></div>
                    <div>Max Spell: <strong>{calc.ranges.spell_max}</strong></div>
                    <div>AoE CC: <strong>{kit.aoe_cc_sec}s</strong></div>
                    <div>Mobility: <strong>{kit.mobility_score}</strong></div>
                    <div>Ally Shield/Heal: <strong>{kit.ally_shield_heal_10s}</strong></div>
                    <div>Global Reach: <strong>{kit.global_reach}</strong></div>
                  </div>
                </div>
                <div style={{ background: "var(--bg-elev)", borderRadius: 8, padding: 11, border: "1px solid var(--border)" }}>
                  <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600, marginBottom: 6 }}>Detected Kit Mechanics (Riot .bin)</div>
                  <div className="chip-row">
                    {calc.mechanics.length > 0 ? (
                      calc.mechanics.map((m: string) => (
                        <span key={m} className="badge badge-violet" style={{ fontSize: 10.5 }}>{m}</span>
                      ))
                    ) : (
                      <span style={{ color: "var(--text-dim)", fontSize: 11.5 }}>Standard combat profile</span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* ROW 3: 1v1 Matchups (Physics + Pro Reality) & Partner Synergies */}
          <div className="grid-2">
            <div className="card">
              <div className="card-title">
                <span>1v1 Lane Matchups — Physics vs. Pro Reality ({labelRole(dossier.role)})</span>
              </div>
              <div className="grid-2" style={{ gap: 10, marginTop: 8 }}>
                {[
                  { title: "Best Matchups", rows: dossier.best_matchups ?? [], tone: "pos" },
                  { title: "Hardest Matchups", rows: dossier.worst_matchups ?? [], tone: "neg" },
                ].map((sec) => (
                  <div key={sec.title}>
                    <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", marginBottom: 6 }}>{sec.title}</div>
                    <table className="compact-table">
                      <thead>
                        <tr>
                          <th>Opp</th>
                          <th>Phys GD15</th>
                          <th>Pro GD15</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sec.rows.slice(0, 7).map((m: any) => (
                          <tr key={m.opponent} style={{ cursor: "pointer" }} onClick={() => openDossier(m.opponent, dossier.role)}>
                            <td><ChampChip name={m.opponent} size={18} /></td>
                            <td className={`mono ${m.delta_gd15 >= 0 ? "pos" : "neg"}`}>{fmtSigned(m.delta_gd15, "g")}</td>
                            <td className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                              {m.pro_n >= 10 ? `${fmtSigned(m.pro_deconf_gd15, "g")} (${m.pro_n})` : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </div>
            </div>

            <div className="card">
              <div className="card-title">
                <span>2nd-Order Partner Synergies (Pure Physics)</span>
              </div>
              <div className="grid-2" style={{ gap: 10, marginTop: 8 }}>
                {[
                  { title: "Best Partners", rows: dossier.best_synergies ?? [] },
                  { title: "Anti-Synergies", rows: dossier.worst_synergies ?? [] },
                ].map((sec) => (
                  <div key={sec.title}>
                    <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", marginBottom: 6 }}>{sec.title}</div>
                    <table className="compact-table">
                      <thead>
                        <tr>
                          <th>Partner</th>
                          <th>Role</th>
                          <th>Synergy</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sec.rows.slice(0, 7).map((s: any) => (
                          <tr key={`${s.partner}-${s.partner_role}`} style={{ cursor: "pointer" }} onClick={() => openDossier(s.partner, s.partner_role)}>
                            <td><ChampChip name={s.partner} size={18} /></td>
                            <td style={{ color: "var(--text-dim)", fontSize: 11 }}>{labelRole(s.partner_role)}</td>
                            <td className={`mono ${s.synergy_pp >= 0 ? "pos" : "neg"}`}>{fmtPP(s.synergy_pp)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* ROW 4: Top 2026 Tier-1 Pilots + Recent 2026 Tier-1 Games */}
          <div className="grid-2">
            <div className="card">
              <div className="card-title">
                <span>Top 2026 Tier-1 Pilots on {dossier.champion} ({labelRole(dossier.role)})</span>
              </div>
              <div className="card-sub">Ranked by Physics-Adjusted Lane Overperformance (Actual GD@15 − Matchup Physics)</div>
              {(v2pro?.top_pilots_2026?.length ?? 0) === 0 ? (
                <div style={{ color: "var(--text-dim)", fontSize: 12 }}>No 2026 Tier-1 pilot with ≥2 games in this role.</div>
              ) : (
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Player</th>
                      <th>Team</th>
                      <th>G</th>
                      <th>WR</th>
                      <th>Act GD@15</th>
                      <th>vs. Physics</th>
                    </tr>
                  </thead>
                  <tbody>
                    {v2pro.top_pilots_2026.map((p: any) => (
                      <tr key={`${p.player}-${p.team}`}>
                        <td style={{ fontWeight: 600 }}>{p.player}</td>
                        <td style={{ color: "var(--text-muted)", fontSize: 11.5 }}>{p.team}</td>
                        <td className="mono">{p.n}</td>
                        <td className="mono">{p.win_pct}%</td>
                        <td className={`mono ${p.gd15 >= 0 ? "pos" : "neg"}`}>{fmtSigned(p.gd15, "g")}</td>
                        <td className={`mono ${p.poe_gd15 >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                          {fmtSigned(p.poe_gd15, "g")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="card">
              <div className="card-title">
                <span>Recent 2026 Tier-1 Games ({dossier.champion} {labelRole(dossier.role)})</span>
              </div>
              <div className="card-sub">Click any game to open its full draft audit &amp; Gold-Par breakdown.</div>
              {(v2pro?.recent_games_2026?.length ?? 0) === 0 ? (
                <div style={{ color: "var(--text-dim)", fontSize: 12 }}>No 2026 Tier-1 games recorded in this role.</div>
              ) : (
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Match</th>
                      <th>Pilot vs Opp</th>
                      <th>GD@15</th>
                      <th>Res</th>
                    </tr>
                  </thead>
                  <tbody>
                    {v2pro.recent_games_2026.slice(0, 10).map((rg: any) => (
                      <tr key={rg.game_id} style={{ cursor: "pointer" }} onClick={() => onOpenGame(rg.game_id)}>
                        <td className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                          <span className="badge badge-blue" style={{ fontSize: 9.5, marginRight: 4 }}>{rg.league}</span>
                          {rg.date.slice(5)}
                        </td>
                        <td style={{ fontSize: 11.5 }}>
                          <strong>{rg.team}</strong> <span style={{ color: "var(--text-dim)" }}>vs</span> {rg.opponent_team}
                        </td>
                        <td style={{ fontSize: 11.5 }}>
                          <span>{rg.player}</span>{" "}
                          <span style={{ color: "var(--text-dim)" }}>vs</span>{" "}
                          <ChampChip name={rg.opponent_champ} size={16} />
                        </td>
                        <td className={`mono ${rg.gd15 >= 0 ? "pos" : "neg"}`}>{fmtSigned(rg.gd15, "g")}</td>
                        <td>
                          <span className={`badge ${rg.won ? "badge-teal" : "badge-rose"}`} style={{ fontSize: 10 }}>
                            {rg.won ? "W" : "L"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </>
      )}
    </>
  );
}
