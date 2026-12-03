import { useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  MetaPayload,
  VisualizerChampionCard,
  VisualizerDataset,
  VisualizerRow,
} from "../api";
import { AssetsContext, labelRole } from "../ui";
import { copySvgAsPng, downloadCsv, downloadSvgAsPng, proxiedAssetUrl } from "../visualizerExport";

type ReportId = "extremes" | "champ_card" | "matchups" | "volatility" | "explorer";
type CardTheme = "dark" | "light";
type ParBasis = "role_par" | "team_par" | "even_win_pct";

interface MetricDef {
  key: keyof VisualizerRow;
  label: string;
  short: string;
  unit: "gold" | "pct" | "pp" | "int" | "num";
  zeroLine?: number;
  lowerIsBetter?: boolean;
  leftTag?: string;
  rightTag?: string;
}

const METRICS: MetricDef[] = [
  { key: "role_par_25m", label: "Role Gold Par (25m)", short: "25m Role Par", unit: "gold", zeroLine: 0, lowerIsBetter: true, leftTag: "← Plays Best From Behind", rightTag: "Must Snowball →" },
  { key: "role_par_30m", label: "Role Gold Par (30m)", short: "30m Role Par", unit: "gold", zeroLine: 0, lowerIsBetter: true, leftTag: "← Plays Best From Behind", rightTag: "Must Snowball →" },
  { key: "role_par_35m", label: "Role Gold Par (35m)", short: "35m Role Par", unit: "gold", zeroLine: 0, lowerIsBetter: true, leftTag: "← Plays Best From Behind", rightTag: "Must Snowball →" },
  { key: "team_par_25m", label: "Team Gold Par (25m)", short: "25m Team Par", unit: "gold", zeroLine: 0, lowerIsBetter: true, leftTag: "← Best Team Scaling Par", rightTag: "Needs Team Lead →" },
  { key: "even_25m", label: "Even-Gold Win% (25m)", short: "25m 0g Win%", unit: "pct", zeroLine: 50, lowerIsBetter: false, leftTag: "← Weakest at 0g", rightTag: "Strongest at 0g →" },
  { key: "even_30m", label: "Even-Gold Win% (30m)", short: "30m 0g Win%", unit: "pct", zeroLine: 50, lowerIsBetter: false, leftTag: "← Weakest at 0g", rightTag: "Strongest at 0g →" },
  { key: "even_35m", label: "Even-Gold Win% (35m)", short: "35m 0g Win%", unit: "pct", zeroLine: 50, lowerIsBetter: false, leftTag: "← Weakest at 0g", rightTag: "Strongest at 0g →" },
  { key: "scaling_slope", label: "Scaling Slope (35m − 15m)", short: "Scaling Slope", unit: "pp", zeroLine: 0, lowerIsBetter: false, leftTag: "← Early Tempo", rightTag: "Late Scaler →" },
  { key: "volatility_spread_g", label: "Draft Volatility Spread (25m)", short: "Volatility Spread", unit: "gold", zeroLine: 0, lowerIsBetter: false },
  { key: "comp_swing_g", label: "Pure Comp Swing (25m)", short: "Comp Swing", unit: "gold", zeroLine: 0, lowerIsBetter: false },
  { key: "deconf_wr_all", label: "Pro Deconfounded WR (2024–26)", short: "Pro WR (24–26)", unit: "pp", zeroLine: 0, lowerIsBetter: false, leftTag: "← Underperforms Skill", rightTag: "Outperforms Skill →" },
  { key: "late_wr_all", label: "Pro Late 34m+ WR (2024–26)", short: "Pro 34m+ WR", unit: "pp", zeroLine: 0, lowerIsBetter: false, leftTag: "← Falls Off Late", rightTag: "Late King →" },
  { key: "gd15_all", label: "Pro Lane GD15 (2024–26)", short: "Pro GD15", unit: "gold", zeroLine: 0, lowerIsBetter: false, leftTag: "← Concedes Lane", rightTag: "Lane Bully →" },
  { key: "item_cost", label: "Avg Item Cost", short: "Item Cost", unit: "gold" },
  { key: "gold_elasticity", label: "Gold Elasticity", short: "Gold Elasticity", unit: "num" },
  { key: "combat_range", label: "Effective Combat Range", short: "Combat Range", unit: "int" },
  { key: "n_2026", label: "2026 Pro Picks", short: "2026 Picks", unit: "int" },
];

const METRIC_MAP: Record<string, MetricDef> = Object.fromEntries(METRICS.map((m) => [m.key, m]));
const ROLES = ["top", "jng", "mid", "bot", "sup"] as const;
const ROLE_BADGE: Record<string, string> = { top: "TOP", jng: "JNG", mid: "MID", bot: "BOT", sup: "SUP" };
const ROLE_COLOR: Record<string, string> = {
  top: "#e2b540",
  jng: "#3cc4b4",
  mid: "#4f9bf5",
  bot: "#df6096",
  sup: "#a78bfa",
};
const PALETTE_CAT = ["#3cc4b4", "#e2b540", "#4f9bf5", "#df6096", "#a78bfa", "#fb923c", "#4ade80", "#f87171", "#38bdf8", "#facc15"];

const THEME = {
  dark: {
    bg: "#0d1210",
    panel: "#131917",
    elev: "#19211e",
    headBg: "#171f1c",
    footBg: "#0b0f0e",
    border: "#242f2a",
    borderSub: "#1d2622",
    text: "#eef3ef",
    textHi: "#f6faf7",
    muted: "#95a59c",
    dim: "#77877e",
    pos: "#3cc4b4",
    posHi: "#5ce0d0",
    posInk: "#0a1210",
    neg: "#df6096",
    negHi: "#f07eb0",
    negInk: "#0a1210",
    gold: "#e2b540",
    goldHi: "#efc249",
    blue: "#4f9bf5",
    zero: "#8b9d94",
    pillBg: "#161e1b",
    pillBorder: "#2d3b34",
  },
  light: {
    bg: "#f3f5f1",
    panel: "#fbfcfa",
    elev: "#eef1eb",
    headBg: "#f0f3ed",
    footBg: "#eaede7",
    border: "#d7ddd4",
    borderSub: "#e4e9e1",
    text: "#17211e",
    textHi: "#0f1714",
    muted: "#53615a",
    dim: "#6c7973",
    pos: "#0b8478",
    posHi: "#096d63",
    posInk: "#ffffff",
    neg: "#b82d68",
    negHi: "#9b2055",
    negInk: "#ffffff",
    gold: "#b78509",
    goldHi: "#966c00",
    blue: "#1f6fe5",
    zero: "#6d7b74",
    pillBg: "#eaede7",
    pillBorder: "#c5cec2",
  },
};

const FONT = '"Archivo Variable", system-ui, -apple-system, sans-serif';

function fmtMetric(v: number | null | undefined, unit: MetricDef["unit"]): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const neg = v < 0;
  const av = Math.abs(v);
  const s = neg ? "−" : v > 0 ? "+" : "";
  if (unit === "gold") {
    if (av >= 10000) return `${s}${(av / 1000).toFixed(1)}k`;
    return `${s}${Math.round(av).toLocaleString()}g`;
  }
  if (unit === "pct") return `${v.toFixed(1)}%`;
  if (unit === "pp") return `${s}${av.toFixed(1)}pp`;
  if (unit === "int") return Math.round(v).toLocaleString();
  return v.toFixed(2);
}

function fmtKGold(v: number): string {
  const s = v > 0 ? "+" : v < 0 ? "−" : "";
  const av = Math.abs(v);
  if (av >= 1000) return `${s}${(av / 1000).toFixed(2)}k`;
  return `${s}${Math.round(av)}g`;
}

function champIconUrl(assets: Record<string, string>, champ: string): string {
  return proxiedAssetUrl(assets[champ]);
}

function champSplashUrl(assets: Record<string, string>, champ: string): string {
  const icon = assets[champ];
  if (!icon) return "";
  const m = icon.match(/\/([^/]+)\.png$/);
  if (!m) return "";
  return proxiedAssetUrl(`https://ddragon.leagueoflegends.com/cdn/img/champion/splash/${m[1]}_0.jpg`);
}

function prettyArch(s: string): string {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function VisualizerView({
  meta,
  onInspectChampion,
}: {
  meta: MetaPayload;
  onInspectChampion: (champion: string, role?: string) => void;
}) {
  const assets = useContext(AssetsContext);
  const svgRef = useRef<SVGSVGElement | null>(null);

  // Dataset
  const [ds, setDs] = useState<VisualizerDataset | null>(null);
  const [dsErr, setDsErr] = useState<string | null>(null);

  // Report & Presentation state
  const [report, setReport] = useState<ReportId>("extremes");
  const [cardTheme, setCardTheme] = useState<CardTheme>("dark");
  const [customTitle, setCustomTitle] = useState("");
  const [customSubtitle, setCustomSubtitle] = useState("");
  const [exportStatus, setExportStatus] = useState<string | null>(null);

  // Universal Slicers
  const [roleFilter, setRoleFilter] = useState<string>("ALL");
  const [archFilter, setArchFilter] = useState<string>("ALL");
  const [minPicks, setMinPicks] = useState<number>(5);
  const [excluded, setExcluded] = useState<string[]>([]);
  const [excludeInput, setExcludeInput] = useState("");

  // Extremes controls
  const [extremesMetric, setExtremesMetric] = useState<string>("role_par_25m");
  const [showSubMetric, setShowSubMetric] = useState<"win0" | "picks" | "none">("win0");

  // Champion Card & Matchup Parity controls
  const [targetChamp, setTargetChamp] = useState<string>("Ivern");
  const [targetRole, setTargetRole] = useState<string>("jng");
  const [champSearch, setChampSearch] = useState("");
  const [shellId, setShellId] = useState<string>("frontline_hypercarry");
  const [parBasis, setParBasis] = useState<ParBasis>("role_par");
  const [showTrapCurve, setShowTrapCurve] = useState<boolean>(true);
  const [matchupMode, setMatchupMode] = useState<"tiered" | "top12">("tiered");
  const [cardData, setCardData] = useState<VisualizerChampionCard | null>(null);
  const [cardBusy, setCardBusy] = useState(false);

  // Volatility controls
  const [volSort, setVolSort] = useState<"volatility_spread_g" | "comp_swing_g">("volatility_spread_g");

  // Slicer Explorer controls
  const [expChart, setExpChart] = useState<"scatter" | "bar">("scatter");
  const [expX, setExpX] = useState<string>("role_par_25m");
  const [expY, setExpY] = useState<string>("deconf_wr_all");
  const [expColorBy, setExpColorBy] = useState<"role" | "archetype" | "curve_shape" | "meta_tag">("role");
  const [expBarMetric, setExpBarMetric] = useState<string>("role_par_25m");
  const [expBarDir, setExpBarDir] = useState<"asc" | "desc">("asc");
  const [expTopN, setExpTopN] = useState<number>(15);
  const [hoverRow, setHoverRow] = useState<VisualizerRow | null>(null);

  useEffect(() => {
    api
      .visualizerDataset()
      .then(setDs)
      .catch((e) => setDsErr(String(e)));
  }, []);

  // Load champion card & matchups whenever Champion Card or Matchup Parity settings change
  useEffect(() => {
    if (report !== "champ_card" && report !== "matchups") return;
    let alive = true;
    setCardBusy(true);
    api
      .visualizerChampionCard({
        champion: targetChamp,
        role: targetRole,
        shell_id: shellId,
        min_picks: Math.max(5, minPicks),
        exclude: excluded,
      })
      .then((res) => alive && setCardData(res))
      .catch(() => {})
      .finally(() => alive && setCardBusy(false));
    return () => {
      alive = false;
    };
  }, [report, targetChamp, targetRole, shellId, minPicks, excluded]);

  // Available roles for selected champion
  const champRoles = useMemo(() => {
    if (!ds) return ROLES as unknown as string[];
    const found = ds.rows.filter((r) => r.champion === targetChamp).map((r) => r.role);
    return found.length > 0 ? found : (ROLES as unknown as string[]);
  }, [ds, targetChamp]);

  // Filtered dataset rows (universal slicers!)
  const slicedRows = useMemo(() => {
    if (!ds) return [];
    const ex = new Set(excluded);
    return ds.rows.filter((r) => {
      if (roleFilter !== "ALL" && r.role !== roleFilter) return false;
      if (archFilter !== "ALL" && r.archetype !== archFilter) return false;
      if (r.n_2026 < minPicks) return false;
      if (ex.has(r.champion)) return false;
      return true;
    });
  }, [ds, roleFilter, archFilter, minPicks, excluded]);

  // Helper: add/remove excluded champion
  const addExclude = (champ: string) => {
    const clean = champ.trim();
    if (!clean) return;
    const match = meta.champions.find((c) => c.toLowerCase() === clean.toLowerCase());
    const val = match || clean;
    if (!excluded.includes(val)) setExcluded([...excluded, val]);
    setExcludeInput("");
  };

  const selectChamp = (c: string) => {
    setTargetChamp(c);
    setChampSearch("");
    if (ds) {
      const roles = ds.rows.filter((r) => r.champion === c).sort((a, b) => b.n_2026 - a.n_2026);
      if (roles.length > 0 && !roles.some((r) => r.role === targetRole)) {
        setTargetRole(roles[0].role);
      }
    }
  };

  const handleExportPng = async () => {
    if (!svgRef.current) return;
    setExportStatus("Rendering 2× PNG…");
    try {
      const slug =
        report === "champ_card"
          ? `parline_${targetChamp.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_${targetRole}_card.png`
          : report === "matchups"
          ? `parline_${targetChamp.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_${targetRole}_matchups.png`
          : `parline_${report}_${extremesMetric}.png`;
      await downloadSvgAsPng(svgRef.current, slug, 2);
      setExportStatus("Saved 2× PNG!");
    } catch (e) {
      setExportStatus(`Export failed: ${String(e)}`);
    }
    setTimeout(() => setExportStatus(null), 2600);
  };

  const handleCopyPng = async () => {
    if (!svgRef.current) return;
    setExportStatus("Copying PNG…");
    try {
      await copySvgAsPng(svgRef.current, 2);
      setExportStatus("Copied PNG to clipboard!");
    } catch (e) {
      setExportStatus(`Copy failed: ${String(e)}`);
    }
    setTimeout(() => setExportStatus(null), 2600);
  };

  const handleExportCsv = () => {
    if (report === "matchups" && cardData) {
      downloadCsv(cardData.matchups, `parline_${targetChamp}_${targetRole}_matchups.csv`);
    } else {
      downloadCsv(slicedRows, `parline_visualizer_${report}.csv`);
    }
    setExportStatus("Exported CSV!");
    setTimeout(() => setExportStatus(null), 2000);
  };

  const champMatches = useMemo(() => {
    const q = champSearch.trim().toLowerCase();
    if (!q) return [];
    return meta.champions.filter((c) => c.toLowerCase().includes(q)).slice(0, 7);
  }, [champSearch, meta.champions]);

  const excludeMatches = useMemo(() => {
    const q = excludeInput.trim().toLowerCase();
    if (!q) return [];
    return meta.champions.filter((c) => c.toLowerCase().includes(q) && !excluded.includes(c)).slice(0, 6);
  }, [excludeInput, meta.champions, excluded]);

  const T = THEME[cardTheme];

  return (
    <div className="viz-shell">
      <div className="page-header">
        <div>
          <h1 className="page-title">Data visualizer</h1>
          <p className="page-desc">
            Slice the live physics engine &amp; 2026 pro dataset into publication-grade graphics, custom champion cards, and 2× PNG exports.
          </p>
        </div>
        <div className="row">
          <div className="seg" role="group" aria-label="Card theme">
            <button type="button" className={cardTheme === "dark" ? "on" : ""} onClick={() => setCardTheme("dark")}>
              Dark card
            </button>
            <button type="button" className={cardTheme === "light" ? "on" : ""} onClick={() => setCardTheme("light")}>
              Light card
            </button>
          </div>
          <button type="button" className="btn-ghost" onClick={handleExportCsv} disabled={!ds}>
            CSV
          </button>
          <button type="button" className="btn-ghost" onClick={handleCopyPng} disabled={!ds}>
            Copy PNG
          </button>
          <button type="button" className="btn" onClick={handleExportPng} disabled={!ds}>
            Export PNG (2×)
          </button>
        </div>
      </div>

      {exportStatus && (
        <div className="viz-toast" role="status">
          {exportStatus}
        </div>
      )}

      {dsErr && (
        <div className="panel error">
          <strong>Failed to load visualizer dataset:</strong> {dsErr}
        </div>
      )}

      {!ds && !dsErr && <div className="loading">Computing physics &amp; draft volatility matrix across all 2026 champion-roles…</div>}

      {ds && (
        <div className="viz-layout">
          {/* LEFT SLICER RAIL */}
          <aside className="viz-rail panel">
            <div className="viz-block">
              <div className="sub-title">Report template</div>
              <div className="viz-templates">
                {(
                  [
                    ["extremes", "Role extremes", "Diverging min / max bar per lane"],
                    ["champ_card", "Champion card", "4:5 gold par curve + teammates"],
                    ["matchups", "Matchup parity", "2026 meta junglers / laners table"],
                    ["volatility", "Draft volatility", "Ideal → worst 25m par spread"],
                    ["explorer", "Slicer explorer", "Custom scatter, ranked bar & table"],
                  ] as Array<[ReportId, string, string]>
                ).map(([id, title, sub]) => (
                  <button
                    key={id}
                    type="button"
                    className={`viz-tpl ${report === id ? "active" : ""}`}
                    onClick={() => {
                      setReport(id);
                      setCustomTitle("");
                      setCustomSubtitle("");
                    }}
                  >
                    <span className="viz-tpl-name">{title}</span>
                    <span className="viz-tpl-sub">{sub}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* REPORT-SPECIFIC CONTROLS */}
            {report === "extremes" && (
              <div className="viz-block">
                <div className="sub-title">Metric</div>
                <select className="viz-select" value={extremesMetric} onChange={(e) => setExtremesMetric(e.target.value)}>
                  {METRICS.filter((m) => m.zeroLine !== undefined).map((m) => (
                    <option key={m.key} value={m.key}>
                      {m.label}
                    </option>
                  ))}
                </select>
                <div className="sub-title" style={{ marginTop: 10 }}>Sub-label</div>
                <div className="seg">
                  {(
                    [
                      ["win0", "0g Win%"],
                      ["picks", "2026 Picks"],
                      ["none", "None"],
                    ] as const
                  ).map(([id, lbl]) => (
                    <button key={id} type="button" className={showSubMetric === id ? "on" : ""} onClick={() => setShowSubMetric(id)}>
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {(report === "champ_card" || report === "matchups") && (
              <div className="viz-block">
                <div className="sub-title">Subject champion</div>
                <div className="viz-search-wrap">
                  <input
                    type="text"
                    value={champSearch}
                    placeholder={`Selected: ${targetChamp} (type to switch)`}
                    onChange={(e) => setChampSearch(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && champMatches[0]) selectChamp(champMatches[0]);
                    }}
                  />
                  {champMatches.length > 0 && (
                    <div className="viz-dropdown">
                      {champMatches.map((c) => (
                        <button key={c} type="button" onClick={() => selectChamp(c)}>
                          {c}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                <div className="row" style={{ marginTop: 8, gap: 4 }}>
                  {champRoles.map((r) => (
                    <button
                      key={r}
                      type="button"
                      className={`viz-pill ${targetRole === r ? "on" : ""}`}
                      onClick={() => setTargetRole(r)}
                    >
                      {ROLE_BADGE[r]}
                    </button>
                  ))}
                </div>

                {report === "champ_card" && (
                  <>
                    <div className="sub-title" style={{ marginTop: 10 }}>Curve basis</div>
                    <div className="seg">
                      <button type="button" className={parBasis === "role_par" ? "on" : ""} onClick={() => setParBasis("role_par")}>
                        Role 1v1
                      </button>
                      <button type="button" className={parBasis === "team_par" ? "on" : ""} onClick={() => setParBasis("team_par")}>
                        Team Par
                      </button>
                      <button type="button" className={parBasis === "even_win_pct" ? "on" : ""} onClick={() => setParBasis("even_win_pct")}>
                        0g Win%
                      </button>
                    </div>
                    <label className="viz-check">
                      <input type="checkbox" checked={showTrapCurve} onChange={(e) => setShowTrapCurve(e.target.checked)} />
                      <span>Show worst / trap spot curve</span>
                    </label>
                  </>
                )}

                {report === "matchups" && (
                  <>
                    <div className="sub-title" style={{ marginTop: 10 }}>4v4 Comp shell</div>
                    <select className="viz-select" value={shellId} onChange={(e) => setShellId(e.target.value)}>
                      {ds.shells.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.label}
                        </option>
                      ))}
                    </select>
                    <div className="sub-title" style={{ marginTop: 10 }}>Opponent selection</div>
                    <div className="seg">
                      <button type="button" className={matchupMode === "tiered" ? "on" : ""} onClick={() => setMatchupMode("tiered")}>
                        Ideal / Avg / Tough
                      </button>
                      <button type="button" className={matchupMode === "top12" ? "on" : ""} onClick={() => setMatchupMode("top12")}>
                        Top 12 Picked
                      </button>
                    </div>
                  </>
                )}
              </div>
            )}

            {report === "volatility" && (
              <div className="viz-block">
                <div className="sub-title">Rank volatility by</div>
                <div className="seg">
                  <button type="button" className={volSort === "volatility_spread_g" ? "on" : ""} onClick={() => setVolSort("volatility_spread_g")}>
                    Full spread
                  </button>
                  <button type="button" className={volSort === "comp_swing_g" ? "on" : ""} onClick={() => setVolSort("comp_swing_g")}>
                    Comp swing
                  </button>
                </div>
              </div>
            )}

            {report === "explorer" && (
              <div className="viz-block">
                <div className="sub-title">Chart type</div>
                <div className="seg">
                  <button type="button" className={expChart === "scatter" ? "on" : ""} onClick={() => setExpChart("scatter")}>
                    Scatter plot
                  </button>
                  <button type="button" className={expChart === "bar" ? "on" : ""} onClick={() => setExpChart("bar")}>
                    Ranked bar
                  </button>
                </div>
                {expChart === "scatter" ? (
                  <>
                    <div className="sub-title" style={{ marginTop: 10 }}>X-axis</div>
                    <select className="viz-select" value={expX} onChange={(e) => setExpX(e.target.value)}>
                      {METRICS.map((m) => (
                        <option key={m.key} value={m.key}>{m.label}</option>
                      ))}
                    </select>
                    <div className="sub-title" style={{ marginTop: 8 }}>Y-axis</div>
                    <select className="viz-select" value={expY} onChange={(e) => setExpY(e.target.value)}>
                      {METRICS.map((m) => (
                        <option key={m.key} value={m.key}>{m.label}</option>
                      ))}
                    </select>
                    <div className="sub-title" style={{ marginTop: 8 }}>Color by</div>
                    <select className="viz-select" value={expColorBy} onChange={(e) => setExpColorBy(e.target.value as any)}>
                      <option value="role">Role</option>
                      <option value="archetype">Archetype</option>
                      <option value="curve_shape">Curve shape</option>
                      <option value="meta_tag">Meta tag</option>
                    </select>
                  </>
                ) : (
                  <>
                    <div className="sub-title" style={{ marginTop: 10 }}>Metric</div>
                    <select className="viz-select" value={expBarMetric} onChange={(e) => setExpBarMetric(e.target.value)}>
                      {METRICS.map((m) => (
                        <option key={m.key} value={m.key}>{m.label}</option>
                      ))}
                    </select>
                    <div className="row" style={{ marginTop: 8 }}>
                      <div className="seg" style={{ flex: 1 }}>
                        <button type="button" className={expBarDir === "asc" ? "on" : ""} onClick={() => setExpBarDir("asc")}>
                          Lowest first
                        </button>
                        <button type="button" className={expBarDir === "desc" ? "on" : ""} onClick={() => setExpBarDir("desc")}>
                          Highest first
                        </button>
                      </div>
                    </div>
                    <div className="sub-title" style={{ marginTop: 8 }}>Rows shown: {expTopN}</div>
                    <input
                      type="range"
                      min={6}
                      max={20}
                      value={expTopN}
                      onChange={(e) => setExpTopN(Number(e.target.value))}
                      style={{ width: "100%" }}
                    />
                  </>
                )}
              </div>
            )}

            {/* UNIVERSAL SLICERS */}
            <div className="viz-block">
              <div className="sub-title">Slicers ({slicedRows.length} slots)</div>

              {report !== "extremes" && report !== "champ_card" && report !== "matchups" && (
                <div className="row" style={{ gap: 4, marginBottom: 8 }}>
                  {["ALL", ...ROLES].map((r) => (
                    <button
                      key={r}
                      type="button"
                      className={`viz-pill ${roleFilter === r ? "on" : ""}`}
                      onClick={() => setRoleFilter(r)}
                    >
                      {r === "ALL" ? "All" : ROLE_BADGE[r]}
                    </button>
                  ))}
                </div>
              )}

              {report !== "champ_card" && report !== "matchups" && (
                <select className="viz-select" value={archFilter} onChange={(e) => setArchFilter(e.target.value)} style={{ marginBottom: 8 }}>
                  <option value="ALL">All archetypes</option>
                  {ds.archetypes.map((a) => (
                    <option key={a} value={a}>{prettyArch(a)}</option>
                  ))}
                </select>
              )}

              <div className="xs muted" style={{ marginBottom: 4 }}>Min 2026 pro picks</div>
              <div className="row" style={{ gap: 4, marginBottom: 10 }}>
                {[0, 5, 20, 50, 200].map((n) => (
                  <button key={n} type="button" className={`viz-pill ${minPicks === n ? "on" : ""}`} onClick={() => setMinPicks(n)}>
                    {n === 0 ? "Any" : `${n}+`}
                  </button>
                ))}
              </div>

              <div className="xs muted" style={{ marginBottom: 4 }}>Exclude champions</div>
              <div className="viz-search-wrap">
                <input
                  type="text"
                  value={excludeInput}
                  placeholder="Type champion to exclude (e.g. Maokai)"
                  onChange={(e) => setExcludeInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") addExclude(excludeMatches[0] || excludeInput);
                  }}
                />
                {excludeMatches.length > 0 && (
                  <div className="viz-dropdown">
                    {excludeMatches.map((c) => (
                      <button key={c} type="button" onClick={() => addExclude(c)}>
                        Exclude {c}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="row" style={{ gap: 5, marginTop: 6 }}>
                {excluded.map((c) => (
                  <button
                    key={c}
                    type="button"
                    className="viz-chip-x"
                    onClick={() => setExcluded(excluded.filter((x) => x !== c))}
                    title="Click to restore"
                  >
                    {c} ×
                  </button>
                ))}
                {!excluded.includes("Maokai") && (
                  <button type="button" className="viz-chip-quick" onClick={() => addExclude("Maokai")}>
                    + Exclude Maokai
                  </button>
                )}
                {excluded.length > 0 && (
                  <button type="button" className="viz-chip-quick" onClick={() => setExcluded([])}>
                    Clear all
                  </button>
                )}
              </div>
            </div>

            {/* PRESENTATION OVERRIDES */}
            <div className="viz-block">
              <div className="sub-title">Headline override (optional)</div>
              <input
                type="text"
                value={customTitle}
                placeholder="Auto title (click to customize)"
                onChange={(e) => setCustomTitle(e.target.value)}
                style={{ width: "100%", marginBottom: 6 }}
              />
              <input
                type="text"
                value={customSubtitle}
                placeholder="Auto subtitle"
                onChange={(e) => setCustomSubtitle(e.target.value)}
                style={{ width: "100%" }}
              />
            </div>
          </aside>

          {/* RIGHT PUBLICATION CANVAS */}
          <div className="viz-stage">
            <div className="viz-canvas-frame">
              {report === "extremes" && (
                <ExtremesGraphic
                  svgRef={svgRef}
                  rows={ds.rows}
                  minPicks={minPicks}
                  archFilter={archFilter}
                  excluded={excluded}
                  metric={METRIC_MAP[extremesMetric] || METRICS[0]}
                  showSub={showSubMetric}
                  assets={assets.champions}
                  theme={T}
                  customTitle={customTitle}
                  customSubtitle={customSubtitle}
                  onPickChampion={(c, r) => {
                    setTargetChamp(c);
                    setTargetRole(r);
                    setReport("champ_card");
                  }}
                />
              )}

              {report === "champ_card" && (
                cardBusy && !cardData ? (
                  <div className="loading">Building {targetChamp} ({labelRole(targetRole)}) card…</div>
                ) : cardData ? (
                  <ChampionCardGraphic
                    svgRef={svgRef}
                    data={cardData}
                    basis={parBasis}
                    showTrap={showTrapCurve}
                    assets={assets.champions}
                    theme={T}
                    customTitle={customTitle}
                    customSubtitle={customSubtitle}
                  />
                ) : null
              )}

              {report === "matchups" && (
                cardBusy && !cardData ? (
                  <div className="loading">Scoring 2026 matchups for {targetChamp}…</div>
                ) : cardData ? (
                  <MatchupParityGraphic
                    svgRef={svgRef}
                    data={cardData}
                    mode={matchupMode}
                    assets={assets.champions}
                    theme={T}
                    customTitle={customTitle}
                    customSubtitle={customSubtitle}
                  />
                ) : null
              )}

              {report === "volatility" && (
                <VolatilityGraphic
                  svgRef={svgRef}
                  rows={slicedRows}
                  roleFilter={roleFilter}
                  sortKey={volSort}
                  minPicks={minPicks}
                  excluded={excluded}
                  assets={assets.champions}
                  theme={T}
                  customTitle={customTitle}
                  customSubtitle={customSubtitle}
                  onPickChampion={(c, r) => {
                    setTargetChamp(c);
                    setTargetRole(r);
                    setReport("champ_card");
                  }}
                />
              )}

              {report === "explorer" && (
                <ExplorerGraphic
                  svgRef={svgRef}
                  rows={slicedRows}
                  chartType={expChart}
                  xMetric={METRIC_MAP[expX] || METRICS[0]}
                  yMetric={METRIC_MAP[expY] || METRICS[10]}
                  colorBy={expColorBy}
                  barMetric={METRIC_MAP[expBarMetric] || METRICS[0]}
                  barDir={expBarDir}
                  topN={expTopN}
                  assets={assets.champions}
                  theme={T}
                  customTitle={customTitle}
                  customSubtitle={customSubtitle}
                  onHover={setHoverRow}
                  onPickChampion={(c, r) => onInspectChampion(c, r)}
                />
              )}
            </div>

            {report === "explorer" && hoverRow && (
              <div className="panel viz-hover-bar">
                <strong>{hoverRow.champion}</strong> ({labelRole(hoverRow.role)} · {prettyArch(hoverRow.archetype)}) · 25m Role Par{" "}
                <strong className={hoverRow.role_par_25m < 0 ? "pos" : "neg"}>{fmtMetric(hoverRow.role_par_25m, "gold")}</strong> · 25m 0g Win%{" "}
                <strong>{hoverRow.even_25m.toFixed(1)}%</strong> · Volatility <strong>{fmtMetric(hoverRow.volatility_spread_g, "gold")}</strong> · 2026 Picks{" "}
                <strong>{hoverRow.n_2026}</strong>
                {hoverRow.deconf_wr_all !== null && (
                  <>
                    {" "}· 24–26 Pro WR <strong>{fmtMetric(hoverRow.deconf_wr_all, "pp")}</strong>
                  </>
                )}
              </div>
            )}

            {/* Live Sliced Data Table underneath Explorer & Volatility */}
            {(report === "explorer" || report === "volatility") && (
              <div className="panel" style={{ marginTop: 14 }}>
                <div className="row between" style={{ marginBottom: 10 }}>
                  <div className="sub-title" style={{ margin: 0 }}>
                    Sliced data ({slicedRows.length} champion-role slots · click any row to open Champion Card)
                  </div>
                  <button type="button" className="btn-ghost" onClick={handleExportCsv}>
                    Download CSV
                  </button>
                </div>
                <div className="viz-table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Champion</th>
                        <th>Role</th>
                        <th>Archetype</th>
                        <th>25m Role Par</th>
                        <th>25m 0g Win%</th>
                        <th>Volatility</th>
                        <th>Comp Swing</th>
                        <th>2026 Picks</th>
                        <th>Pro WR (24–26)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...slicedRows]
                        .sort((a, b) => {
                          if (report === "volatility") return (b[volSort] as number) - (a[volSort] as number);
                          const k = expChart === "bar" ? (expBarMetric as keyof VisualizerRow) : (expX as keyof VisualizerRow);
                          const av = Number(a[k] ?? 0);
                          const bv = Number(b[k] ?? 0);
                          return expChart === "bar" && expBarDir === "desc" ? bv - av : av - bv;
                        })
                        .slice(0, 30)
                        .map((r) => (
                          <tr
                            key={`${r.champion}-${r.role}`}
                            className="clickable"
                            onClick={() => {
                              setTargetChamp(r.champion);
                              setTargetRole(r.role);
                              setReport("champ_card");
                            }}
                          >
                            <td className="strong">{r.champion}</td>
                            <td className="muted">{ROLE_BADGE[r.role]}</td>
                            <td className="sm muted">{prettyArch(r.archetype)}</td>
                            <td className={`num ${r.role_par_25m < 0 ? "pos" : "neg"}`}>{fmtMetric(r.role_par_25m, "gold")}</td>
                            <td className="num">{r.even_25m.toFixed(1)}%</td>
                            <td className="num">{fmtMetric(r.volatility_spread_g, "gold")}</td>
                            <td className="num muted">{fmtMetric(r.comp_swing_g, "gold")}</td>
                            <td className="num muted">{r.n_2026}</td>
                            <td className="num">{fmtMetric(r.deconf_wr_all, "pp")}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* ============================================================================
 * 1. ROLE EXTREMES — DIVERGING 5-ROLE BAR GRAPHIC (1200 x 840)
 * ==========================================================================*/
function ExtremesGraphic({
  svgRef,
  rows,
  minPicks,
  archFilter,
  excluded,
  metric,
  showSub,
  assets,
  theme: T,
  customTitle,
  customSubtitle,
  onPickChampion,
}: {
  svgRef: React.RefObject<SVGSVGElement | null>;
  rows: VisualizerRow[];
  minPicks: number;
  archFilter: string;
  excluded: string[];
  metric: MetricDef;
  showSub: "win0" | "picks" | "none";
  assets: Record<string, string>;
  theme: typeof THEME.dark;
  customTitle: string;
  customSubtitle: string;
  onPickChampion: (c: string, r: string) => void;
}) {
  const W = 1200;
  const H = 840;
  const ex = new Set(excluded);
  const zero = metric.zeroLine ?? 0;

  const laneData = ROLES.map((role) => {
    const pool = rows.filter((r) => {
      if (r.role !== role || r.n_2026 < minPicks || ex.has(r.champion)) return false;
      if (archFilter !== "ALL" && r.archetype !== archFilter) return false;
      const val = r[metric.key];
      return typeof val === "number" && !Number.isNaN(val);
    });
    pool.sort((a, b) => Number(a[metric.key]) - Number(b[metric.key]));
    return { role, low: pool[0] ?? null, high: pool[pool.length - 1] ?? null };
  });

  const maxDev = Math.max(
    metric.unit === "gold" ? 400 : 5,
    ...laneData.flatMap((d) => [
      d.low ? Math.abs(Number(d.low[metric.key]) - zero) : 0,
      d.high ? Math.abs(Number(d.high[metric.key]) - zero) : 0,
    ])
  );
  // Nice rounded axis bound
  const step = metric.unit === "gold" ? 500 : metric.unit === "pct" || metric.unit === "pp" ? 5 : 100;
  const axisBound = Math.ceil((maxDev * 1.12) / step) * step;

  const BX = 304;
  const BW = 592;
  const B_MID = BX + BW / 2;
  const sx = (val: number) => B_MID + ((val - zero) / axisBound) * (BW / 2);

  const defaultTitle =
    metric.key === "role_par_25m"
      ? "WHO CAN FALL BEHIND — AND WHO MUST SNOWBALL"
      : `${metric.label.toUpperCase()} — ROLE EXTREMES`;
  const exclText = excluded.length > 0 ? ` (${excluded.join(", ")} excluded)` : "";
  const defaultSub = `2026 pro pool (n ≥ ${minPicks}${exclText}) · ${metric.label} across all 5 positions.`;

  const leftColor = metric.lowerIsBetter ? T.pos : T.neg;
  const leftHi = metric.lowerIsBetter ? T.posHi : T.negHi;
  const rightColor = metric.lowerIsBetter ? T.neg : T.pos;
  const rightHi = metric.lowerIsBetter ? T.negHi : T.posHi;

  const ticks = [-axisBound, -axisBound / 2, 0, axisBound / 2, axisBound];

  return (
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="viz-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="gLeftBar" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor={leftColor} />
          <stop offset="100%" stopColor={leftColor} stopOpacity="0.72" />
        </linearGradient>
        <linearGradient id="gRightBar" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor={rightColor} stopOpacity="0.72" />
          <stop offset="100%" stopColor={rightColor} />
        </linearGradient>
        {laneData.map((d, i) => (
          <g key={d.role}>
            <clipPath id={`exL-${i}`}>
              <circle cx={142} cy={292 + i * 94} r={26} />
            </clipPath>
            <clipPath id={`exR-${i}`}>
              <circle cx={1058} cy={292 + i * 94} r={26} />
            </clipPath>
          </g>
        ))}
      </defs>

      <rect width={W} height={H} fill={T.bg} />

      {/* Header */}
      <g fontFamily={FONT}>
        <line x1={44} y1={45} x2={66} y2={45} stroke={T.text} strokeWidth={2.4} />
        <circle cx={59} cy={36.5} r={3.8} fill={T.gold} />
        <text x={76} y={47} fill={T.text} fontSize={20} fontWeight={800} letterSpacing="0.04em">PARLINE</text>
        <text x={172} y={46} fill={T.dim} fontSize={14}>·</text>
        <text x={186} y={46} fill={T.muted} fontSize={12.5} fontWeight={650} letterSpacing="0.11em">{metric.short.toUpperCase()}</text>

        <rect x={950} y={26} width={206} height={28} rx={14} fill={T.pillBg} stroke={T.pillBorder} />
        <text x={1053} y={44} textAnchor="middle" fill={T.goldHi} fontSize={11.5} fontWeight={700} letterSpacing="0.07em">
          2026 PRO POOL · N ≥ {minPicks}
        </text>

        <text
          x={44}
          y={108}
          fill={T.textHi}
          fontSize={Math.min(44, Math.max(26, Math.floor(1820 / Math.max(24, (customTitle || defaultTitle).length))))}
          fontWeight={800}
          letterSpacing="-0.015em"
          style={{ fontStretch: "74%" }}
        >
          {customTitle || defaultTitle}
        </text>
        <text x={44} y={138} fill={T.muted} fontSize={15.5}>
          {customSubtitle || defaultSub}
        </text>
        <line x1={0} y1={162} x2={W} y2={162} stroke={T.border} />
      </g>

      {/* Main Chart Panel */}
      <rect x={44} y={184} width={1112} height={592} rx={16} fill={T.panel} stroke={T.border} />

      {/* Column Headers */}
      <g fontFamily={FONT}>
        <text x={68} y={219} fill={T.dim} fontSize={11} fontWeight={700} letterSpacing="0.09em">ROLE</text>
        <text x={116} y={219} fill={T.dim} fontSize={11} fontWeight={700} letterSpacing="0.09em">LOWEST</text>
        <text x={BX + 4} y={219} fill={leftHi} fontSize={12} fontWeight={800} letterSpacing="0.07em">
          {(metric.leftTag || "← LOWEST").toUpperCase()}
        </text>
        <text x={B_MID} y={219} textAnchor="middle" fill={T.muted} fontSize={11.5} fontWeight={750} letterSpacing="0.07em">
          {zero === 50 ? "50% EVEN" : "0G EVEN"}
        </text>
        <text x={BX + BW - 4} y={219} textAnchor="end" fill={rightHi} fontSize={12} fontWeight={800} letterSpacing="0.07em">
          {(metric.rightTag || "HIGHEST →").toUpperCase()}
        </text>
        <text x={1084} y={219} textAnchor="end" fill={T.dim} fontSize={11} fontWeight={700} letterSpacing="0.09em">HIGHEST</text>
        <line x1={68} y1={234} x2={1132} y2={234} stroke={T.border} />
      </g>

      {/* Vertical grid lines */}
      {ticks.map((tk) => {
        const x = sx(zero + tk);
        const isZero = tk === 0;
        return (
          <g key={tk} fontFamily={FONT}>
            <line
              x1={x}
              y1={242}
              x2={x}
              y2={722}
              stroke={isZero ? T.zero : T.borderSub}
              strokeWidth={isZero ? 1.6 : 1}
              strokeDasharray={isZero ? "5 5" : undefined}
            />
            <text
              x={x}
              y={752}
              textAnchor="middle"
              fill={isZero ? T.text : T.dim}
              fontSize={12}
              fontWeight={isZero ? 800 : 600}
            >
              {fmtMetric(zero + tk, metric.unit)}
            </text>
          </g>
        );
      })}
      <line x1={68} y1={724} x2={1132} y2={724} stroke={T.border} />

      {/* 5 Role Rows */}
      {laneData.map(({ role, low, high }, i) => {
        const cy = 292 + i * 94;
        const lv = low ? Number(low[metric.key]) : zero;
        const hv = high ? Number(high[metric.key]) : zero;
        const lx = Math.min(B_MID, sx(lv));
        const lw = Math.max(0, B_MID - lx);
        const rx = B_MID;
        const rw = Math.max(0, sx(hv) - B_MID);
        const lInside = lw >= 96;
        const rInside = rw >= 96;

        const subOf = (r: VisualizerRow | null) => {
          if (!r || showSub === "none") return "";
          if (showSub === "win0") return `${r.even_25m.toFixed(1)}% at 0g`;
          return `${r.n_2026.toLocaleString()} picks`;
        };

        return (
          <g key={role} fontFamily={FONT}>
            {i > 0 && <line x1={68} y1={cy - 47} x2={1132} y2={cy - 47} stroke={T.borderSub} />}

            {/* Role Badge */}
            <rect x={64} y={cy - 16} width={48} height={32} rx={7} fill={T.elev} stroke={T.border} />
            <text x={88} y={cy + 5} textAnchor="middle" fill={T.text} fontSize={13.5} fontWeight={800} letterSpacing="0.06em">
              {ROLE_BADGE[role]}
            </text>

            {/* Left Champion */}
            {low && (
              <g style={{ cursor: "pointer" }} onClick={() => onPickChampion(low.champion, role)}>
                <circle cx={142} cy={cy} r={27.5} fill={T.elev} stroke={leftColor} strokeWidth={2.2} />
                {assets[low.champion] && (
                  <image
                    href={champIconUrl(assets, low.champion)}
                    x={116}
                    y={cy - 26}
                    width={52}
                    height={52}
                    clipPath={`url(#exL-${i})`}
                    preserveAspectRatio="xMidYMid slice"
                  />
                )}
                <text x={180} y={showSub === "none" ? cy + 6 : cy - 2} fill={T.textHi} fontSize={18.5} fontWeight={750}>
                  {low.champion}
                </text>
                {showSub !== "none" && (
                  <text x={180} y={cy + 16} fill={leftHi} fontSize={12.5} fontWeight={650}>
                    {subOf(low)}
                  </text>
                )}
              </g>
            )}

            {/* Left Bar */}
            {low && lw > 0 && (
              <>
                <rect x={lx} y={cy - 15} width={lw} height={30} rx={5} fill="url(#gLeftBar)" />
                <text
                  x={lInside ? lx + 12 : lx - 10}
                  y={cy + 5}
                  textAnchor={lInside ? "start" : "end"}
                  fill={lInside ? T.posInk : leftHi}
                  fontSize={14.5}
                  fontWeight={800}
                >
                  {fmtMetric(lv, metric.unit)}
                </text>
              </>
            )}

            {/* Right Bar */}
            {high && rw > 0 && (
              <>
                <rect x={rx} y={cy - 15} width={rw} height={30} rx={5} fill="url(#gRightBar)" />
                <text
                  x={rInside ? rx + rw - 12 : rx + rw + 10}
                  y={cy + 5}
                  textAnchor={rInside ? "end" : "start"}
                  fill={rInside ? T.negInk : rightHi}
                  fontSize={14.5}
                  fontWeight={800}
                >
                  {fmtMetric(hv, metric.unit)}
                </text>
              </>
            )}

            {/* Right Champion */}
            {high && (
              <g style={{ cursor: "pointer" }} onClick={() => onPickChampion(high.champion, role)}>
                <text x={1020} y={showSub === "none" ? cy + 6 : cy - 2} textAnchor="end" fill={T.textHi} fontSize={18.5} fontWeight={750}>
                  {high.champion}
                </text>
                {showSub !== "none" && (
                  <text x={1020} y={cy + 16} textAnchor="end" fill={rightHi} fontSize={12.5} fontWeight={650}>
                    {subOf(high)}
                  </text>
                )}
                <circle cx={1058} cy={cy} r={27.5} fill={T.elev} stroke={rightColor} strokeWidth={2.2} />
                {assets[high.champion] && (
                  <image
                    href={champIconUrl(assets, high.champion)}
                    x={1032}
                    y={cy - 26}
                    width={52}
                    height={52}
                    clipPath={`url(#exR-${i})`}
                    preserveAspectRatio="xMidYMid slice"
                  />
                )}
              </g>
            )}
          </g>
        );
      })}

      {/* Footer */}
      <rect y={H - 44} width={W} height={44} fill={T.footBg} />
      <line x1={0} y1={H - 44} x2={W} y2={H - 44} stroke={T.border} />
      <g fontFamily={FONT} fontSize={12} fill={T.dim}>
        <text x={44} y={H - 18}>
          <tspan fill={T.muted} fontWeight={700}>PARLINE</tspan> · Zero-shot kit &amp; combat physics model · Averaged across 4 balanced pro benchmarks
        </text>
        <text x={W - 44} y={H - 18} textAnchor="end">
          Click any champion to open its social card · 2026 Tier-1 pro pool
        </text>
      </g>
    </svg>
  );
}

/* ============================================================================
 * 2. CHAMPION SOCIAL CARD — 4:5 INFOGRAPHIC (1080 x 1350)
 * ==========================================================================*/
function ChampionCardGraphic({
  svgRef,
  data,
  basis,
  showTrap,
  assets,
  theme: T,
  customTitle,
  customSubtitle,
}: {
  svgRef: React.RefObject<SVGSVGElement | null>;
  data: VisualizerChampionCard;
  basis: ParBasis;
  showTrap: boolean;
  assets: Record<string, string>;
  theme: typeof THEME.dark;
  customTitle: string;
  customSubtitle: string;
}) {
  const W = 1080;
  const H = 1350;
  const isWin = basis === "even_win_pct";
  const pickVal = (pt: { role_par: number; team_par: number; even_win_pct: number }) => pt[basis];
  const avgVals = data.avg_curve.map(pickVal);
  const idealVals = data.ideal_curve.map(pickVal);
  const trapVals = data.trap_curve.map(pickVal);
  const mins = data.avg_curve.map((p) => p.minute);

  const i25 = mins.indexOf(25) >= 0 ? mins.indexOf(25) : 3;
  const i35 = mins.indexOf(35) >= 0 ? mins.indexOf(35) : mins.length - 2;
  const i40 = mins.length - 1;

  const allShown = [...avgVals, ...idealVals, ...(showTrap ? trapVals : []), isWin ? 50 : 0];
  const rawMin = Math.min(...allShown);
  const rawMax = Math.max(...allShown);
  const pad = isWin ? 4 : 320;
  const yMin = isWin ? Math.floor((rawMin - pad) / 5) * 5 : Math.floor((rawMin - pad) / 500) * 500;
  const yMax = isWin ? Math.ceil((rawMax + pad) / 5) * 5 : Math.ceil((rawMax + pad) / 500) * 500;

  const CX = 104;
  const CW = 890;
  const CY = 468;
  const CH = 250;
  const sx = (i: number) => CX + (i / Math.max(1, mins.length - 1)) * CW;
  const sy = (v: number) => CY + ((yMax - v) / Math.max(1, yMax - yMin)) * CH;
  const poly = (vals: number[]) => vals.map((v, i) => `${sx(i).toFixed(1)},${sy(v).toFixed(1)}`).join(" ");
  const band = (a: number[], b: number[]) =>
    [...a.map((v, i) => `${sx(i).toFixed(1)},${sy(v).toFixed(1)}`), ...b.map((v, i) => `${sx(i).toFixed(1)},${sy(v).toFixed(1)}`).reverse()].join(" ");

  const zeroVal = isWin ? 50 : 0;
  const fmtPt = (v: number) => (isWin ? `${v.toFixed(1)}%` : fmtKGold(v));
  const fmtBig = (v: number) => (isWin ? `${v.toFixed(1)}%` : fmtMetric(v, "gold"));

  const basisTitle =
    basis === "role_par"
      ? `${labelRole(data.role)} 1v1 Gold Par Curve · 10m to 40m`
      : basis === "team_par"
      ? "Team Gold Par Curve · 10m to 40m"
      : "Expected Win% at 0g Gold Parity · 10m to 40m";
  const basisSub =
    basis === "role_par"
      ? `How far behind (negative) or ahead of the enemy ${labelRole(data.role).toLowerCase()} ${data.champion} alone can sit with the other 4v4 equal`
      : basis === "team_par"
      ? `Team gold deficit ${data.champion}’s team can absorb and still be 50/50 to win`
      : `Expected win probability if both teams stay at 0g parity (4v4 mirrored)`;

  const splash = champSplashUrl(assets, data.champion);
  const kp = data.kit_profile || {};
  const bestMates = data.best_synergies.slice(0, 5);
  const worstMates = data.worst_synergies.slice(0, 5);
  const maxPos = Math.max(0.1, ...bestMates.map((m) => Math.abs(m.synergy_pp)));
  const maxNeg = Math.max(0.1, ...worstMates.map((m) => Math.abs(m.synergy_pp)));

  const yStep = isWin ? 5 : yMax - yMin > 2500 ? 1000 : 500;
  const yTicks: number[] = [];
  for (let v = Math.ceil(yMin / yStep) * yStep; v <= yMax; v += yStep) yTicks.push(v);

  return (
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="viz-svg viz-svg-portrait" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <clipPath id="ccHeroClip">
          <rect x={0} y={0} width={W} height={364} />
        </clipPath>
        <linearGradient id="ccFadeH" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor={T.bg} stopOpacity="1" />
          <stop offset="38%" stopColor={T.bg} stopOpacity="0.94" />
          <stop offset="72%" stopColor={T.bg} stopOpacity="0.45" />
          <stop offset="100%" stopColor={T.bg} stopOpacity="0.18" />
        </linearGradient>
        <linearGradient id="ccFadeV" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={T.bg} stopOpacity="0.35" />
          <stop offset="50%" stopColor={T.bg} stopOpacity="0.08" />
          <stop offset="100%" stopColor={T.bg} stopOpacity="1" />
        </linearGradient>
        <linearGradient id="ccIdealBand" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={T.pos} stopOpacity="0.25" />
          <stop offset="100%" stopColor={T.pos} stopOpacity="0.04" />
        </linearGradient>
        <linearGradient id="ccAvgBand" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={T.gold} stopOpacity="0.16" />
          <stop offset="100%" stopColor={T.gold} stopOpacity="0.03" />
        </linearGradient>
        {bestMates.map((m, i) => (
          <clipPath key={`b-${m.partner}`} id={`ccBM-${i}`}>
            <circle cx={96} cy={956 + i * 62} r={20} />
          </clipPath>
        ))}
        {worstMates.map((m, i) => (
          <clipPath key={`w-${m.partner}`} id={`ccWM-${i}`}>
            <circle cx={604} cy={956 + i * 62} r={20} />
          </clipPath>
        ))}
      </defs>

      <rect width={W} height={H} fill={T.bg} />

      {/* Hero Splash Banner */}
      <g clipPath="url(#ccHeroClip)">
        {splash && <image href={splash} x={240} y={-20} width={860} height={440} preserveAspectRatio="xMidYMin slice" />}
        <rect width={W} height={364} fill="url(#ccFadeH)" />
        <rect width={W} height={364} fill="url(#ccFadeV)" />
      </g>
      <line x1={0} y1={364} x2={W} y2={364} stroke={T.border} />

      {/* Hero Typography & KPI Strip */}
      <g fontFamily={FONT}>
        <line x1={44} y1={45} x2={66} y2={45} stroke={T.text} strokeWidth={2.4} />
        <circle cx={59} cy={36.5} r={3.8} fill={T.gold} />
        <text x={76} y={47} fill={T.text} fontSize={20} fontWeight={800} letterSpacing="0.04em">PARLINE</text>
        <text x={172} y={46} fill={T.dim} fontSize={14}>·</text>
        <text x={186} y={46} fill={T.muted} fontSize={12.5} fontWeight={650} letterSpacing="0.11em">DRAFT PHYSICS CARD</text>

        <rect x={630} y={26} width={174} height={28} rx={14} fill={T.pillBg} stroke={T.pos} strokeOpacity={0.55} />
        <text x={717} y={44} textAnchor="middle" fill={T.posHi} fontSize={11.5} fontWeight={700} letterSpacing="0.06em">
          {labelRole(data.role).toUpperCase()} · {prettyArch(kp.archetype || "").toUpperCase()}
        </text>
        <rect x={814} y={26} width={116} height={28} rx={14} fill={T.pillBg} stroke={T.pillBorder} />
        <text x={872} y={44} textAnchor="middle" fill={T.text} fontSize={11.5} fontWeight={650}>
          ITEM {kp.item_cost ? `${kp.item_cost.toLocaleString()}G` : "—"}
        </text>
        <rect x={938} y={26} width={98} height={28} rx={14} fill={T.pillBg} stroke={T.pillBorder} />
        <text x={987} y={44} textAnchor="middle" fill={T.muted} fontSize={11} fontWeight={650}>
          {data.curve_shape.split(" ")[0].toUpperCase()}
        </text>

        <text
          x={44}
          y={148}
          fill={T.textHi}
          fontSize={Math.min(82, Math.max(40, Math.floor(1400 / Math.max(10, (customTitle || data.champion).length))))}
          fontWeight={800}
          letterSpacing="-0.015em"
          style={{ fontStretch: "72%" }}
        >
          {(customTitle || data.champion).toUpperCase()}
        </text>
        <text x={44} y={182} fill={T.muted} fontSize={16.5}>
          {customSubtitle || `${data.curve_shape} · ${kp.attack_range || "—"} attack / ${kp.combat_range || "—"} combat range · ${kp.items_at_25m || "—"} items by 25m.`}
        </text>

        {/* 3 KPI Boxes */}
        {[
          {
            x: 44,
            accent: T.pos,
            color: T.posHi,
            label: `IDEAL SPOT (${basis === "role_par" ? "ROLE" : basis === "team_par" ? "TEAM" : "0G WIN%"})`,
            val: fmtBig(idealVals[i25]),
            sub: `${fmtPt(idealVals[i35])} @ 35m · ${fmtPt(idealVals[i40])} @ 40m`,
          },
          {
            x: 382,
            accent: T.gold,
            color: T.goldHi,
            label: `AVERAGE DRAFT (${basis === "role_par" ? "ROLE" : basis === "team_par" ? "TEAM" : "0G WIN%"})`,
            val: fmtBig(avgVals[i25]),
            sub: `${fmtPt(avgVals[i35])} @ 35m · ${fmtPt(avgVals[i40])} @ 40m`,
          },
          {
            x: 720,
            accent: T.neg,
            color: T.negHi,
            label: "WORST / TRAP SPOT",
            val: fmtBig(trapVals[i25]),
            sub: `${data.trap_spot_label.slice(0, 34)}`,
          },
        ].map((k) => (
          <g key={k.label}>
            <rect x={k.x} y={214} width={316} height={122} rx={12} fill={T.panel} fillOpacity={0.92} stroke={T.border} />
            <rect x={k.x} y={214} width={316} height={3.5} rx={2} fill={k.accent} />
            <text x={k.x + 18} y={242} fill={T.muted} fontSize={11.5} fontWeight={700} letterSpacing="0.08em">{k.label}</text>
            <text x={k.x + 18} y={288} fill={k.color} fontSize={38} fontWeight={800}>{k.val}</text>
            <text x={k.x + 184} y={288} fill={T.dim} fontSize={13.5} fontWeight={650}>at 25m</text>
            <text x={k.x + 18} y={316} fill={T.muted} fontSize={12.5}>{k.sub}</text>
          </g>
        ))}
      </g>

      {/* Main Curve Panel */}
      <rect x={44} y={386} width={992} height={416} rx={16} fill={T.panel} stroke={T.border} />
      <g fontFamily={FONT}>
        <text x={68} y={422} fill={T.textHi} fontSize={22} fontWeight={750}>{basisTitle}</text>
        <text x={68} y={444} fill={T.muted} fontSize={13}>{basisSub}</text>

        {/* Legend */}
        <line x1={692} y1={414} x2={710} y2={414} stroke={T.pos} strokeWidth={3.5} />
        <text x={718} y={418} fill={T.text} fontSize={12.5} fontWeight={650}>Ideal</text>
        <line x1={772} y1={414} x2={790} y2={414} stroke={T.gold} strokeWidth={3} />
        <text x={798} y={418} fill={T.text} fontSize={12.5} fontWeight={650}>Average</text>
        {showTrap && (
          <>
            <line x1={874} y1={414} x2={892} y2={414} stroke={T.neg} strokeWidth={2.5} strokeDasharray="5 3" />
            <text x={900} y={418} fill={T.text} fontSize={12.5} fontWeight={650}>Trap Spot</text>
          </>
        )}

        {/* Grid */}
        {yTicks.map((v) => {
          const y = sy(v);
          const isZ = v === zeroVal;
          return (
            <g key={v}>
              <line x1={CX} y1={y} x2={CX + CW} y2={y} stroke={isZ ? T.zero : T.borderSub} strokeWidth={isZ ? 1.5 : 1} strokeDasharray={isZ ? "5 5" : undefined} />
              <text x={CX - 12} y={y + 4} textAnchor="end" fill={isZ ? T.text : T.dim} fontSize={12} fontWeight={isZ ? 750 : 500}>
                {isWin ? `${v}%` : fmtKGold(v)}
              </text>
            </g>
          );
        })}
        {mins.map((m, i) => (
          <g key={m}>
            <line x1={sx(i)} y1={CY} x2={sx(i)} y2={CY + CH} stroke={T.borderSub} strokeOpacity={0.6} />
            <text x={sx(i)} y={CY + CH + 24} textAnchor="middle" fill={T.muted} fontSize={13} fontWeight={650}>{m}m</text>
          </g>
        ))}

        {/* Bands & Curves */}
        <polygon points={band(avgVals, idealVals)} fill="url(#ccIdealBand)" />
        <polygon points={band(mins.map(() => zeroVal), avgVals)} fill="url(#ccAvgBand)" />
        {showTrap && <polyline points={poly(trapVals)} fill="none" stroke={T.neg} strokeWidth={2.3} strokeDasharray="6 4" />}
        <polyline points={poly(avgVals)} fill="none" stroke={T.gold} strokeWidth={3} />
        <polyline points={poly(idealVals)} fill="none" stroke={T.pos} strokeWidth={3.5} />

        {/* Points & Labels */}
        {mins.map((m, i) => {
          const x = sx(i);
          const showLbl = i === 0 || i === 1 || i === 3 || i === 4 || i === mins.length - 1;
          return (
            <g key={m}>
              {showTrap && (
                <>
                  <circle cx={x} cy={sy(trapVals[i])} r={3.5} fill={T.panel} stroke={T.neg} strokeWidth={2} />
                  {(i === 1 || i === 3 || i === mins.length - 1) && (
                    <text x={x} y={sy(trapVals[i]) - 11} textAnchor="middle" fill={T.negHi} fontSize={12} fontWeight={700}>
                      {fmtPt(trapVals[i])}
                    </text>
                  )}
                </>
              )}
              <circle cx={x} cy={sy(avgVals[i])} r={4.5} fill={T.panel} stroke={T.gold} strokeWidth={2.5} />
              {showLbl && (
                <text x={x + (i === 0 ? 16 : i === mins.length - 1 ? -8 : 0)} y={sy(avgVals[i]) - 12} textAnchor="middle" fill={T.goldHi} fontSize={12.5} fontWeight={700}>
                  {fmtPt(avgVals[i])}
                </text>
              )}
              <circle cx={x} cy={sy(idealVals[i])} r={5} fill={T.panel} stroke={T.pos} strokeWidth={2.8} />
              {showLbl && (
                <text x={x + (i === 0 ? 16 : i === mins.length - 1 ? -8 : 0)} y={sy(idealVals[i]) + 20} textAnchor="middle" fill={T.posHi} fontSize={13} fontWeight={750}>
                  {fmtPt(idealVals[i])}
                </text>
              )}
            </g>
          );
        })}

        <line x1={68} y1={762} x2={1012} y2={762} stroke={T.borderSub} />
        <text x={68} y={786} fill={T.muted} fontSize={12}>
          <tspan fill={T.text} fontWeight={700}>Ideal:</tspan> {data.ideal_spot_label}
        </text>
        <text x={1012} y={786} textAnchor="end" fill={T.muted} fontSize={12}>
          <tspan fill={T.text} fontWeight={700}>Trap:</tspan> {data.trap_spot_label}
        </text>
      </g>

      {/* Bottom 2-Column Teammates Panels */}
      {[
        { x: 44, list: bestMates, isBest: true, kicker: "BEST TEAMMATES", title: "Highest Synergy Partners", maxV: maxPos, clipPrefix: "ccBM" },
        { x: 552, list: worstMates, isBest: false, kicker: "WORST TEAMMATES", title: "Avoid Anti-Synergy Traps", maxV: maxNeg, clipPrefix: "ccWM" },
      ].map((sec) => {
        const acc = sec.isBest ? T.pos : T.neg;
        const accHi = sec.isBest ? T.posHi : T.negHi;
        return (
          <g key={sec.kicker} fontFamily={FONT}>
            <rect x={sec.x} y={822} width={484} height={462} rx={16} fill={T.panel} stroke={T.border} />
            <rect x={sec.x} y={822} width={484} height={3.5} rx={2} fill={acc} />
            <text x={sec.x + 24} y={856} fill={accHi} fontSize={11.5} fontWeight={800} letterSpacing="0.1em">{sec.kicker}</text>
            <text x={sec.x + 24} y={884} fill={T.textHi} fontSize={23} fontWeight={750}>{sec.title}</text>
            <text x={sec.x + 24} y={904} fill={T.muted} fontSize={12.5}>2nd-order partner even-gold win% shift</text>

            {sec.list.map((m, i) => {
              const ry = 928 + i * 62;
              const cy = ry + 28;
              const bw = Math.max(8, (Math.abs(m.synergy_pp) / sec.maxV) * 86);
              return (
                <g key={m.partner}>
                  <rect x={sec.x + 22} y={ry} width={440} height={54} rx={10} fill={T.elev} stroke={T.borderSub} />
                  <circle cx={sec.x + 52} cy={cy} r={21} fill={T.panel} stroke={T.border} strokeWidth={1.5} />
                  {assets[m.partner] && (
                    <image
                      href={champIconUrl(assets, m.partner)}
                      x={sec.x + 32}
                      y={cy - 20}
                      width={40}
                      height={40}
                      clipPath={`url(#${sec.clipPrefix}-${i})`}
                      preserveAspectRatio="xMidYMid slice"
                    />
                  )}
                  <text x={sec.x + 86} y={cy + 1} fill={T.textHi} fontSize={16} fontWeight={700}>{m.partner}</text>
                  <text x={sec.x + 86} y={cy + 17} fill={T.dim} fontSize={11.5} fontWeight={650}>{labelRole(m.partner_role).toUpperCase()}</text>

                  <text x={sec.x + 446} y={cy - 2} textAnchor="end" fill={accHi} fontSize={15.5} fontWeight={800}>
                    {fmtMetric(m.synergy_pp, "pp")}
                  </text>
                  <rect x={sec.x + 360} y={cy + 8} width={86} height={4.5} rx={2.2} fill={T.border} />
                  <rect x={sec.x + 446 - bw} y={cy + 8} width={bw} height={4.5} rx={2.2} fill={acc} />
                </g>
              );
            })}
          </g>
        );
      })}

      {/* Footer */}
      <rect y={H - 46} width={W} height={46} fill={T.footBg} />
      <line x1={0} y1={H - 46} x2={W} y2={H - 46} stroke={T.border} />
      <g fontFamily={FONT} fontSize={12} fill={T.dim}>
        <text x={44} y={H - 18}>
          <tspan fill={T.muted} fontWeight={700}>PARLINE</tspan> · Zero-shot kit &amp; combat physics model · Calibrated on 2024–2026 Tier-1 pro play
        </text>
        <text x={W - 44} y={H - 18} textAnchor="end">
          4v4 mirrored marginal slot par · Negative gold = scaling edge
        </text>
      </g>
    </svg>
  );
}

/* ============================================================================
 * 3. MATCHUP PARITY TABLE — 2026 PRO OPPONENTS CARD (1080 x 1350)
 * ==========================================================================*/
function MatchupParityGraphic({
  svgRef,
  data,
  mode,
  assets,
  theme: T,
  customTitle,
  customSubtitle,
}: {
  svgRef: React.RefObject<SVGSVGElement | null>;
  data: VisualizerChampionCard;
  mode: "tiered" | "top12";
  assets: Record<string, string>;
  theme: typeof THEME.dark;
  customTitle: string;
  customSubtitle: string;
}) {
  const W = 1080;
  const H = 1350;
  const all = data.matchups;

  // Pick 12 rows cleanly across 3 tiers (4 ideal, 4 avg, 4 tough) OR top 12 by 2026 picks sorted by 30m Win%
  let selected = all;
  if (mode === "top12") {
    selected = [...all].sort((a, b) => b.n_2026 - a.n_2026).slice(0, 12).sort((a, b) => b.wp_30m - a.wp_30m);
  } else if (all.length > 12) {
    const top4 = all.slice(0, 4);
    const bot4 = all.slice(-4);
    const midPool = all.slice(4, -4);
    const midStart = Math.max(0, Math.floor((midPool.length - 4) / 2));
    const mid4 = midPool.slice(midStart, midStart + 4);
    selected = [...top4, ...mid4, ...bot4];
  }

  const g1 = selected.slice(0, 4);
  const g2 = selected.slice(4, 8);
  const g3 = selected.slice(8, 12);
  const groups = [
    { id: "ideal", label: "IDEAL / BEST SPOTS", accent: T.pos, accentHi: T.posHi, rows: g1 },
    { id: "avg", label: "AVERAGE / META SPOTS", accent: T.gold, accentHi: T.goldHi, rows: g2 },
    { id: "tough", label: "TOUGH / HARDEST SPOTS", accent: T.neg, accentHi: T.negHi, rows: g3 },
  ].filter((g) => g.rows.length > 0);

  const splash = champSplashUrl(assets, data.champion);
  const barMin = 40;
  const barMax = 68;
  const zeroFrac = (50 - barMin) / (barMax - barMin);

  let yCursor = 282;

  return (
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="viz-svg viz-svg-portrait" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <clipPath id="mpHeroClip">
          <rect x={0} y={0} width={W} height={222} />
        </clipPath>
        <linearGradient id="mpFadeH" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor={T.bg} stopOpacity="1" />
          <stop offset="44%" stopColor={T.bg} stopOpacity="0.94" />
          <stop offset="78%" stopColor={T.bg} stopOpacity="0.45" />
          <stop offset="100%" stopColor={T.bg} stopOpacity="0.2" />
        </linearGradient>
      </defs>

      <rect width={W} height={H} fill={T.bg} />
      <g clipPath="url(#mpHeroClip)">
        {splash && <image href={splash} x={320} y={-20} width={780} height={360} preserveAspectRatio="xMidYMin slice" />}
        <rect width={W} height={222} fill="url(#mpFadeH)" />
      </g>
      <line x1={0} y1={222} x2={W} y2={222} stroke={T.border} />

      {/* Hero */}
      <g fontFamily={FONT}>
        <line x1={42} y1={43} x2={64} y2={43} stroke={T.text} strokeWidth={2.4} />
        <circle cx={57} cy={34.5} r={3.6} fill={T.gold} />
        <text x={74} y={45} fill={T.text} fontSize={19} fontWeight={800} letterSpacing="0.04em">PARLINE</text>
        <text x={168} y={44} fill={T.dim} fontSize={14}>·</text>
        <text x={182} y={44} fill={T.muted} fontSize={12.5} fontWeight={650} letterSpacing="0.11em">
          2026 PRO {labelRole(data.role).toUpperCase()} MATCHUPS
        </text>

        <rect x={858} y={24} width={180} height={28} rx={14} fill={T.pillBg} stroke={T.pos} strokeOpacity={0.5} />
        <text x={948} y={42} textAnchor="middle" fill={T.posHi} fontSize={11.5} fontWeight={700} letterSpacing="0.07em">
          0G GOLD PARITY
        </text>

        <text
          x={42}
          y={134}
          fill={T.textHi}
          fontSize={Math.min(48, Math.max(28, Math.floor(1550 / Math.max(20, (customTitle || `${data.champion} vs. 2026 ${labelRole(data.role)} meta`).length))))}
          fontWeight={800}
          letterSpacing="-0.015em"
          style={{ fontStretch: "74%" }}
        >
          {customTitle || `${data.champion.toUpperCase()} vs. 2026 ${labelRole(data.role).toUpperCase()} META`}
        </text>
        <text x={42} y={170} fill={T.muted} fontSize={15.5}>
          {customSubtitle || `Expected win% at 0g gold parity inside ${data.shell.label} (${data.shell.short}, 4v4 mirrored).`}
        </text>
      </g>

      {/* Column Headers */}
      <g fontFamily={FONT} fontSize={11.5} fontWeight={700} fill={T.dim} letterSpacing="0.08em">
        <text x={66} y={262}>OPPONENT (2026 PICKS)</text>
        <text x={356} y={262} textAnchor="end">15M</text>
        <text x={452} y={262} textAnchor="end">25M</text>
        <text x={666} y={262} textAnchor="end">30M PEAK (VS 50%)</text>
        <text x={786} y={262} textAnchor="end">25M PAR</text>
        <text x={820} y={262}>ARCHETYPE &amp; GD15</text>
      </g>

      {/* Tier Boxes */}
      {groups.map((grp) => {
        const boxY = yCursor;
        const rowH = 68;
        const headH = 40;
        const boxH = headH + grp.rows.length * rowH;
        yCursor += boxH + 18;

        return (
          <g key={grp.id} fontFamily={FONT}>
            <rect x={42} y={boxY} width={996} height={boxH} rx={14} fill={T.panel} stroke={T.border} />
            <rect x={42} y={boxY} width={4.5} height={boxH} rx={2} fill={grp.accent} />
            <rect x={46.5} y={boxY} width={991.5} height={headH} rx={12} fill={T.headBg} />
            <line x1={46.5} y1={boxY + headH} x2={1038} y2={boxY + headH} stroke={T.border} />
            <text x={66} y={boxY + 25} fill={grp.accentHi} fontSize={13} fontWeight={800} letterSpacing="0.08em">
              {grp.label}
            </text>

            {grp.rows.map((r, ri) => {
              const ry = boxY + headH + ri * rowH;
              const cy = ry + rowH / 2;
              const clipId = `mp-${grp.id}-${ri}`;
              const barX = 526;
              const barW = 140;
              const zX = barX + zeroFrac * barW;
              const pX = barX + Math.max(0, Math.min(1, (r.wp_30m - barMin) / (barMax - barMin))) * barW;
              const fillX = Math.min(zX, pX);
              const fillW = Math.max(4, Math.abs(pX - zX));
              const isNeg = r.wp_30m < 50;
              const parNeg = r.role_par_25m > 0;

              return (
                <g key={r.opponent}>
                  {ri > 0 && <line x1={58} y1={ry} x2={1022} y2={ry} stroke={T.borderSub} />}
                  <defs>
                    <clipPath id={clipId}>
                      <circle cx={86} cy={cy} r={21} />
                    </clipPath>
                  </defs>
                  <circle cx={86} cy={cy} r={22} fill={T.elev} stroke={T.border} strokeWidth={1.5} />
                  {assets[r.opponent] && (
                    <image
                      href={champIconUrl(assets, r.opponent)}
                      x={65}
                      y={cy - 21}
                      width={42}
                      height={42}
                      clipPath={`url(#${clipId})`}
                      preserveAspectRatio="xMidYMid slice"
                    />
                  )}
                  <text x={122} y={cy - 2} fill={T.textHi} fontSize={16.5} fontWeight={700}>{r.opponent}</text>
                  <text x={122} y={cy + 16} fill={T.dim} fontSize={12}>{r.n_2026.toLocaleString()} picks</text>

                  <text x={356} y={cy + 5} textAnchor="end" fill={T.muted} fontSize={15} fontWeight={600}>{r.wp_15m.toFixed(1)}%</text>
                  <text x={452} y={cy + 5} textAnchor="end" fill={T.text} fontSize={15.5} fontWeight={650}>{r.wp_25m.toFixed(1)}%</text>

                  <text x={666} y={cy - 3} textAnchor="end" fill={isNeg ? T.negHi : grp.accentHi} fontSize={17.5} fontWeight={800}>
                    {r.wp_30m.toFixed(1)}%
                  </text>
                  <rect x={barX} y={cy + 6} width={barW} height={6} rx={3} fill={T.border} />
                  <rect x={fillX} y={cy + 6} width={fillW} height={6} rx={3} fill={isNeg ? T.neg : grp.accent} />
                  <line x1={zX} y1={cy + 3} x2={zX} y2={cy + 15} stroke={T.zero} strokeWidth={1.6} />

                  <text x={786} y={cy + 5} textAnchor="end" fill={parNeg ? T.negHi : T.posHi} fontSize={15} fontWeight={750}>
                    {fmtMetric(r.role_par_25m, "gold")}
                  </text>
                  <text x={820} y={cy + 5} fill={T.muted} fontSize={13.5}>
                    {prettyArch(r.archetype)} · lane {fmtMetric(r.gd15, "gold")}
                  </text>
                </g>
              );
            })}
          </g>
        );
      })}

      {/* Footer */}
      <rect y={H - 46} width={W} height={46} fill={T.footBg} />
      <line x1={0} y1={H - 46} x2={W} y2={H - 46} stroke={T.border} />
      <g fontFamily={FONT} fontSize={12} fill={T.dim}>
        <text x={42} y={H - 18}>
          <tspan fill={T.muted} fontWeight={700}>PARLINE</tspan> · 2026 Tier-1 pro pick counts · Shell: {data.shell.label}
        </text>
        <text x={W - 42} y={H - 18} textAnchor="end">
          Tick on bar = 50% parity · Negative 25m Par = {data.champion} can trail
        </text>
      </g>
    </svg>
  );
}

/* ============================================================================
 * 4. DRAFT VOLATILITY — DUMBBELL SPREAD PLOT (1200 x 880)
 * ==========================================================================*/
function VolatilityGraphic({
  svgRef,
  rows,
  roleFilter,
  sortKey,
  minPicks,
  excluded,
  assets,
  theme: T,
  customTitle,
  customSubtitle,
  onPickChampion,
}: {
  svgRef: React.RefObject<SVGSVGElement | null>;
  rows: VisualizerRow[];
  roleFilter: string;
  sortKey: "volatility_spread_g" | "comp_swing_g";
  minPicks: number;
  excluded: string[];
  assets: Record<string, string>;
  theme: typeof THEME.dark;
  customTitle: string;
  customSubtitle: string;
  onPickChampion: (c: string, r: string) => void;
}) {
  const W = 1200;
  const H = 880;

  let shown: VisualizerRow[] = [];
  if (roleFilter === "ALL") {
    for (const r of ROLES) {
      const top2 = [...rows]
        .filter((x) => x.role === r)
        .sort((a, b) => Number(b[sortKey]) - Number(a[sortKey]))
        .slice(0, 2);
      shown.push(...top2);
    }
  } else {
    shown = [...rows].sort((a, b) => Number(b[sortKey]) - Number(a[sortKey])).slice(0, 10);
  }

  const allVals = shown.flatMap((r) => [r.ideal_role_par_25m, r.worst_role_par_25m, 0]);
  const vMin = Math.floor((Math.min(...allVals, -1000) - 180) / 500) * 500;
  const vMax = Math.ceil((Math.max(...allVals, 600) + 180) / 500) * 500;

  const AX = 318;
  const AW = 720;
  const sx = (v: number) => AX + ((v - vMin) / Math.max(1, vMax - vMin)) * AW;
  const ticks: number[] = [];
  for (let v = vMin; v <= vMax; v += 500) ticks.push(v);

  const exclText = excluded.length > 0 ? ` · excl. ${excluded.join(", ")}` : "";

  return (
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="viz-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        {shown.map((r, i) => (
          <clipPath key={`${r.champion}-${r.role}-${i}`} id={`volC-${i}`}>
            <circle cx={136} cy={272 + i * 52} r={18} />
          </clipPath>
        ))}
      </defs>

      <rect width={W} height={H} fill={T.bg} />
      <g fontFamily={FONT}>
        <line x1={44} y1={45} x2={66} y2={45} stroke={T.text} strokeWidth={2.4} />
        <circle cx={59} cy={36.5} r={3.8} fill={T.gold} />
        <text x={76} y={47} fill={T.text} fontSize={20} fontWeight={800} letterSpacing="0.04em">PARLINE</text>
        <text x={172} y={46} fill={T.dim} fontSize={14}>·</text>
        <text x={186} y={46} fill={T.muted} fontSize={12.5} fontWeight={650} letterSpacing="0.11em">DRAFT VOLATILITY</text>

        <text
          x={44}
          y={108}
          fill={T.textHi}
          fontSize={Math.min(42, Math.max(26, Math.floor(1750 / Math.max(24, (customTitle || `MOST DRAFT-VOLATILE CHAMPIONS (${roleFilter === "ALL" ? "ALL ROLES" : labelRole(roleFilter).toUpperCase()})`).length))))}
          fontWeight={800}
          letterSpacing="-0.015em"
          style={{ fontStretch: "74%" }}
        >
          {customTitle || `MOST DRAFT-VOLATILE CHAMPIONS (${roleFilter === "ALL" ? "ALL ROLES" : labelRole(roleFilter).toUpperCase()})`}
        </text>
        <text x={44} y={138} fill={T.muted} fontSize={15}>
          {customSubtitle || `Ideal Spot → Worst Spot 25m Role Par across 8 pro draft shells × top 15 opponents (n ≥ ${minPicks}${exclText}).`}
        </text>
        <line x1={0} y1={162} x2={W} y2={162} stroke={T.border} />
      </g>

      <rect x={44} y={182} width={1112} height={632} rx={16} fill={T.panel} stroke={T.border} />

      {/* Legend */}
      <g fontFamily={FONT} fontSize={12} fontWeight={700}>
        <circle cx={AX} cy={214} r={5.5} fill={T.pos} />
        <text x={AX + 12} y={218} fill={T.text}>Ideal Spot 25m Par</text>
        <circle cx={AX + 166} cy={214} r={5.5} fill={T.neg} />
        <text x={AX + 178} y={218} fill={T.text}>Worst Spot 25m Par</text>
        <text x={1124} y={218} textAnchor="end" fill={T.goldHi}>
          {sortKey === "volatility_spread_g" ? "FULL SPREAD" : "COMP SWING"}
        </text>
        <line x1={68} y1={234} x2={1132} y2={234} stroke={T.border} />
      </g>

      {ticks.map((v) => {
        const x = sx(v);
        const isZ = v === 0;
        return (
          <g key={v} fontFamily={FONT}>
            <line x1={x} y1={242} x2={x} y2={774} stroke={isZ ? T.zero : T.borderSub} strokeWidth={isZ ? 1.5 : 1} strokeDasharray={isZ ? "4 4" : undefined} />
            <text x={x} y={798} textAnchor="middle" fill={isZ ? T.text : T.dim} fontSize={12} fontWeight={isZ ? 800 : 600}>
              {fmtKGold(v)}
            </text>
          </g>
        );
      })}

      {shown.map((r, i) => {
        const cy = 272 + i * 52;
        const x1 = sx(r.ideal_role_par_25m);
        const x2 = sx(r.worst_role_par_25m);
        return (
          <g key={`${r.champion}-${r.role}`} fontFamily={FONT} style={{ cursor: "pointer" }} onClick={() => onPickChampion(r.champion, r.role)}>
            {i > 0 && <line x1={68} y1={cy - 26} x2={1132} y2={cy - 26} stroke={T.borderSub} strokeOpacity={0.7} />}
            <rect x={68} y={cy - 12} width={42} height={24} rx={5} fill={T.elev} stroke={T.border} />
            <text x={89} y={cy + 4} textAnchor="middle" fill={ROLE_COLOR[r.role]} fontSize={11.5} fontWeight={800}>
              {ROLE_BADGE[r.role]}
            </text>
            <circle cx={136} cy={cy} r={19} fill={T.elev} stroke={T.border} strokeWidth={1.4} />
            {assets[r.champion] && (
              <image
                href={champIconUrl(assets, r.champion)}
                x={118}
                y={cy - 18}
                width={36}
                height={36}
                clipPath={`url(#volC-${i})`}
                preserveAspectRatio="xMidYMid slice"
              />
            )}
            <text x={166} y={cy + 5} fill={T.textHi} fontSize={15.5} fontWeight={700}>{r.champion}</text>

            <line x1={x1} y1={cy} x2={x2} y2={cy} stroke={T.gold} strokeWidth={4} strokeOpacity={0.85} />
            <circle cx={x1} cy={cy} r={6} fill={T.pos} />
            <circle cx={x2} cy={cy} r={6} fill={T.neg} />
            <text x={x1 - 10} y={cy + 4} textAnchor="end" fill={T.posHi} fontSize={11.5} fontWeight={700}>
              {fmtKGold(r.ideal_role_par_25m)}
            </text>
            <text x={x2 + 10} y={cy + 4} textAnchor="start" fill={T.negHi} fontSize={11.5} fontWeight={700}>
              {fmtKGold(r.worst_role_par_25m)}
            </text>

            <text x={1124} y={cy + 5} textAnchor="end" fill={T.goldHi} fontSize={15} fontWeight={800}>
              {fmtMetric(Number(r[sortKey]), "gold")}
            </text>
          </g>
        );
      })}

      <rect y={H - 44} width={W} height={44} fill={T.footBg} />
      <line x1={0} y1={H - 44} x2={W} y2={H - 44} stroke={T.border} />
      <g fontFamily={FONT} fontSize={12} fill={T.dim}>
        <text x={44} y={H - 18}>
          <tspan fill={T.muted} fontWeight={700}>PARLINE</tspan> · Draft Volatility Index · 8 pro draft shells × top-15 meta opponents
        </text>
        <text x={W - 44} y={H - 18} textAnchor="end">Click any champion to inspect its full card</text>
      </g>
    </svg>
  );
}

/* ============================================================================
 * 5. SLICER EXPLORER — CUSTOM SCATTER OR RANKED BAR (1200 x 840)
 * ==========================================================================*/
function ExplorerGraphic({
  svgRef,
  rows,
  chartType,
  xMetric,
  yMetric,
  colorBy,
  barMetric,
  barDir,
  topN,
  assets,
  theme: T,
  customTitle,
  customSubtitle,
  onHover,
  onPickChampion,
}: {
  svgRef: React.RefObject<SVGSVGElement | null>;
  rows: VisualizerRow[];
  chartType: "scatter" | "bar";
  xMetric: MetricDef;
  yMetric: MetricDef;
  colorBy: "role" | "archetype" | "curve_shape" | "meta_tag";
  barMetric: MetricDef;
  barDir: "asc" | "desc";
  topN: number;
  assets: Record<string, string>;
  theme: typeof THEME.dark;
  customTitle: string;
  customSubtitle: string;
  onHover: (r: VisualizerRow | null) => void;
  onPickChampion: (c: string, r: string) => void;
}) {
  const W = 1200;
  const H = 840;

  if (chartType === "bar") {
    const valid = rows.filter((r) => typeof r[barMetric.key] === "number" && !Number.isNaN(Number(r[barMetric.key])));
    valid.sort((a, b) =>
      barDir === "asc"
        ? Number(a[barMetric.key]) - Number(b[barMetric.key])
        : Number(b[barMetric.key]) - Number(a[barMetric.key])
    );
    const shown = valid.slice(0, topN);
    const zero = barMetric.zeroLine ?? 0;
    const vals = shown.map((r) => Number(r[barMetric.key]));
    const vMin = Math.min(zero, ...vals);
    const vMax = Math.max(zero, ...vals);
    const span = Math.max(1, vMax - vMin);
    const BX = 300;
    const BW = 810;
    const sx = (v: number) => BX + ((v - (vMin - span * 0.08)) / (span * 1.18)) * BW;
    const zx = sx(zero);
    const rowH = Math.min(44, Math.floor(540 / Math.max(1, shown.length)));

    return (
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="viz-svg" xmlns="http://www.w3.org/2000/svg">
        <defs>
          {shown.map((r, i) => (
            <clipPath key={`${r.champion}-${r.role}-${i}`} id={`exb-${i}`}>
              <circle cx={110} cy={224 + i * rowH + rowH / 2} r={Math.min(15, rowH * 0.38)} />
            </clipPath>
          ))}
        </defs>
        <rect width={W} height={H} fill={T.bg} />
        <g fontFamily={FONT}>
          <line x1={44} y1={45} x2={66} y2={45} stroke={T.text} strokeWidth={2.4} />
          <circle cx={59} cy={36.5} r={3.8} fill={T.gold} />
          <text x={76} y={47} fill={T.text} fontSize={20} fontWeight={800}>PARLINE</text>
          <text x={172} y={46} fill={T.muted} fontSize={12.5} fontWeight={650} letterSpacing="0.1em">· SLICER RANKING</text>
          <text
            x={44}
            y={108}
            fill={T.textHi}
            fontSize={Math.min(42, Math.max(26, Math.floor(1750 / Math.max(24, (customTitle || `${barDir === "asc" ? "LOWEST" : "HIGHEST"} ${barMetric.label.toUpperCase()} (TOP ${shown.length})`).length))))}
            fontWeight={800}
            style={{ fontStretch: "74%" }}
          >
            {customTitle || `${barDir === "asc" ? "LOWEST" : "HIGHEST"} ${barMetric.label.toUpperCase()} (TOP ${shown.length})`}
          </text>
          <text x={44} y={136} fill={T.muted} fontSize={15}>
            {customSubtitle || `Filtered from ${rows.length} champion-role slots · Parline Physics & 2026 Pro dataset.`}
          </text>
          <line x1={0} y1={160} x2={W} y2={160} stroke={T.border} />
        </g>

        <rect x={44} y={182} width={1112} height={592} rx={16} fill={T.panel} stroke={T.border} />
        <line x1={zx} y1={206} x2={zx} y2={748} stroke={T.zero} strokeWidth={1.5} strokeDasharray="4 4" />

        {shown.map((r, i) => {
          const val = Number(r[barMetric.key]);
          const cy = 224 + i * rowH + rowH / 2;
          const x0 = Math.min(zx, sx(val));
          const bw = Math.max(4, Math.abs(sx(val) - zx));
          const isGood = barMetric.lowerIsBetter ? val < zero : val >= zero;
          const fill = isGood ? T.pos : T.neg;
          const hi = isGood ? T.posHi : T.negHi;
          const ir = Math.min(15, rowH * 0.38);
          return (
            <g
              key={`${r.champion}-${r.role}`}
              fontFamily={FONT}
              style={{ cursor: "pointer" }}
              onMouseEnter={() => onHover(r)}
              onMouseLeave={() => onHover(null)}
              onClick={() => onPickChampion(r.champion, r.role)}
            >
              <text x={82} y={cy + 4} textAnchor="end" fill={T.dim} fontSize={12} fontWeight={700}>
                {ROLE_BADGE[r.role]}
              </text>
              {assets[r.champion] && (
                <image
                  href={champIconUrl(assets, r.champion)}
                  x={110 - ir}
                  y={cy - ir}
                  width={ir * 2}
                  height={ir * 2}
                  clipPath={`url(#exb-${i})`}
                  preserveAspectRatio="xMidYMid slice"
                />
              )}
              <text x={134} y={cy + 5} fill={T.textHi} fontSize={14.5} fontWeight={700}>{r.champion}</text>
              <rect x={x0} y={cy - Math.min(11, rowH * 0.28)} width={bw} height={Math.min(22, rowH * 0.56)} rx={4} fill={fill} opacity={0.88} />
              <text
                x={val >= zero ? x0 + bw + 8 : x0 - 8}
                y={cy + 4.5}
                textAnchor={val >= zero ? "start" : "end"}
                fill={hi}
                fontSize={13}
                fontWeight={800}
              >
                {fmtMetric(val, barMetric.unit)}
              </text>
            </g>
          );
        })}

        <rect y={H - 44} width={W} height={44} fill={T.footBg} />
        <line x1={0} y1={H - 44} x2={W} y2={H - 44} stroke={T.border} />
        <text x={44} y={H - 18} fontFamily={FONT} fontSize={12} fill={T.dim}>
          <tspan fill={T.muted} fontWeight={700}>PARLINE</tspan> · Custom Slicer Ranking · Click any row to open full Champion Dossier
        </text>
      </svg>
    );
  }

  // SCATTER PLOT
  const valid = rows.filter(
    (r) =>
      typeof r[xMetric.key] === "number" &&
      typeof r[yMetric.key] === "number" &&
      !Number.isNaN(Number(r[xMetric.key])) &&
      !Number.isNaN(Number(r[yMetric.key]))
  );
  const xs = valid.map((r) => Number(r[xMetric.key]));
  const ys = valid.map((r) => Number(r[yMetric.key]));
  const xMin = xs.length ? Math.min(...xs) : 0;
  const xMax = xs.length ? Math.max(...xs) : 1;
  const yMin = ys.length ? Math.min(...ys) : 0;
  const yMax = ys.length ? Math.max(...ys) : 1;
  const xPad = (xMax - xMin || 1) * 0.1;
  const yPad = (yMax - yMin || 1) * 0.12;
  const loX = xMin - xPad;
  const hiX = xMax + xPad;
  const loY = yMin - yPad;
  const hiY = yMax + yPad;

  const PX = 112;
  const PY = 228;
  const PW = 1004;
  const PH = 492;
  const sx = (v: number) => PX + ((v - loX) / Math.max(1e-6, hiX - loX)) * PW;
  const sy = (v: number) => PY + ((hiY - v) / Math.max(1e-6, hiY - loY)) * PH;

  const cats = Array.from(new Set(valid.map((r) => String(r[colorBy])))).sort();
  const catColor = (val: string) =>
    colorBy === "role" ? ROLE_COLOR[val] || T.pos : PALETTE_CAT[cats.indexOf(val) % PALETTE_CAT.length];

  // Auto-label top outliers & highest-picked points cleanly
  const labelSet = new Set<string>();
  const byPicks = [...valid].sort((a, b) => b.n_2026 - a.n_2026);
  const byX = [...valid].sort((a, b) => Number(a[xMetric.key]) - Number(b[xMetric.key]));
  const byY = [...valid].sort((a, b) => Number(a[yMetric.key]) - Number(b[yMetric.key]));
  for (const r of [...byX.slice(0, 4), ...byX.slice(-4), ...byY.slice(0, 4), ...byY.slice(-4), ...byPicks.slice(0, 8)]) {
    labelSet.add(`${r.champion}-${r.role}`);
  }

  return (
    <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="viz-svg" xmlns="http://www.w3.org/2000/svg">
      <rect width={W} height={H} fill={T.bg} />
      <g fontFamily={FONT}>
        <line x1={44} y1={45} x2={66} y2={45} stroke={T.text} strokeWidth={2.4} />
        <circle cx={59} cy={36.5} r={3.8} fill={T.gold} />
        <text x={76} y={47} fill={T.text} fontSize={20} fontWeight={800}>PARLINE</text>
        <text x={172} y={46} fill={T.muted} fontSize={12.5} fontWeight={650} letterSpacing="0.1em">· SLICER SCATTER</text>

        <text
          x={44}
          y={108}
          fill={T.textHi}
          fontSize={Math.min(42, Math.max(26, Math.floor(1750 / Math.max(24, (customTitle || `${xMetric.short.toUpperCase()} vs. ${yMetric.short.toUpperCase()}`).length))))}
          fontWeight={800}
          style={{ fontStretch: "74%" }}
        >
          {customTitle || `${xMetric.short.toUpperCase()} vs. ${yMetric.short.toUpperCase()}`}
        </text>
        <text x={44} y={136} fill={T.muted} fontSize={15}>
          {customSubtitle || `${valid.length} champion-role slots · Dot size = 2026 pro picks · Colored by ${colorBy.replace("_", " ")}.`}
        </text>
        <line x1={0} y1={160} x2={W} y2={160} stroke={T.border} />
      </g>

      <rect x={44} y={180} width={1112} height={600} rx={16} fill={T.panel} stroke={T.border} />

      {/* Category legend */}
      <g fontFamily={FONT} fontSize={12} fontWeight={650}>
        {cats.slice(0, 7).map((cat, idx) => (
          <g key={cat} transform={`translate(${112 + idx * 140}, 206)`}>
            <circle cx={0} cy={-4} r={5} fill={catColor(cat)} />
            <text x={11} y={0} fill={T.text}>
              {colorBy === "role" ? ROLE_BADGE[cat] : prettyArch(cat).slice(0, 15)}
            </text>
          </g>
        ))}
      </g>

      {/* Grid + Reference Zero Lines */}
      {[0, 0.25, 0.5, 0.75, 1].map((f) => {
        const xv = loX + f * (hiX - loX);
        const yv = loY + f * (hiY - loY);
        return (
          <g key={f} fontFamily={FONT}>
            <line x1={sx(xv)} y1={PY} x2={sx(xv)} y2={PY + PH} stroke={T.borderSub} />
            <text x={sx(xv)} y={PY + PH + 22} textAnchor="middle" fill={T.dim} fontSize={11.5}>
              {fmtMetric(xv, xMetric.unit)}
            </text>
            <line x1={PX} y1={sy(yv)} x2={PX + PW} y2={sy(yv)} stroke={T.borderSub} />
            <text x={PX - 12} y={sy(yv) + 4} textAnchor="end" fill={T.dim} fontSize={11.5}>
              {fmtMetric(yv, yMetric.unit)}
            </text>
          </g>
        );
      })}

      {xMetric.zeroLine !== undefined && xMetric.zeroLine >= loX && xMetric.zeroLine <= hiX && (
        <line x1={sx(xMetric.zeroLine)} y1={PY} x2={sx(xMetric.zeroLine)} y2={PY + PH} stroke={T.zero} strokeWidth={1.4} strokeDasharray="5 5" />
      )}
      {yMetric.zeroLine !== undefined && yMetric.zeroLine >= loY && yMetric.zeroLine <= hiY && (
        <line x1={PX} y1={sy(yMetric.zeroLine)} x2={PX + PW} y2={sy(yMetric.zeroLine)} stroke={T.zero} strokeWidth={1.4} strokeDasharray="5 5" />
      )}

      {/* Axis labels */}
      <text x={PX + PW / 2} y={PY + PH + 44} textAnchor="middle" fontFamily={FONT} fontSize={13} fontWeight={700} fill={T.muted}>
        {xMetric.label}
      </text>
      <text
        x={64}
        y={PY + PH / 2}
        textAnchor="middle"
        fontFamily={FONT}
        fontSize={13}
        fontWeight={700}
        fill={T.muted}
        transform={`rotate(-90 64 ${PY + PH / 2})`}
      >
        {yMetric.label}
      </text>

      {/* Scatter Dots */}
      {valid.map((r) => {
        const cx = sx(Number(r[xMetric.key]));
        const cy = sy(Number(r[yMetric.key]));
        const rad = 4.5 + Math.min(9.5, Math.sqrt(r.n_2026) * 0.22);
        const col = catColor(String(r[colorBy]));
        const k = `${r.champion}-${r.role}`;
        return (
          <g
            key={k}
            style={{ cursor: "pointer" }}
            onMouseEnter={() => onHover(r)}
            onMouseLeave={() => onHover(null)}
            onClick={() => onPickChampion(r.champion, r.role)}
          >
            <circle cx={cx} cy={cy} r={rad} fill={col} fillOpacity={0.78} stroke={T.bg} strokeWidth={1.4} />
            {labelSet.has(k) && (
              <text x={cx + rad + 4} y={cy + 3.5} fontFamily={FONT} fontSize={11.5} fontWeight={700} fill={T.text}>
                {r.champion}
              </text>
            )}
          </g>
        );
      })}

      <rect y={H - 44} width={W} height={44} fill={T.footBg} />
      <line x1={0} y1={H - 44} x2={W} y2={H - 44} stroke={T.border} />
      <text x={44} y={H - 18} fontFamily={FONT} fontSize={12} fill={T.dim}>
        <tspan fill={T.muted} fontWeight={700}>PARLINE</tspan> · SlicerDicer Scatter · Hover any dot for full stats · Click to open Champion Dossier
      </text>
    </svg>
  );
}
