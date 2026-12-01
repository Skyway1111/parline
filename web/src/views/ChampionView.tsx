import { useEffect, useState } from "react";
import { api, MetaPayload } from "../api";
import { ChampChip, ChampIcon, InfoTip, ItemIcon, labelRole } from "../ui";

const SPOTLIGHTS = ["Ivern", "Ornn", "Smolder", "Rumble", "Azir", "Jinx", "Lee Sin", "Ambessa", "K'Sante", "Teemo"];

function fmtSigned(v: number, suffix = ""): string {
  const r = Math.round(v);
  return `${r > 0 ? "+" : ""}${r.toLocaleString()}${suffix}`;
}

function fmtPP(v: number): string {
  const clean = Math.abs(v) < 0.05 ? 0 : v;
  return `${clean > 0 ? "+" : ""}${clean.toFixed(1)}pp`;
}

export function ChampionView({
  meta,
  initialChampion,
  initialRole,
  onSelectChampion,
}: {
  meta: MetaPayload;
  initialChampion: string;
  initialRole?: string;
  onSelectChampion: (c: string, role?: string) => void;
}) {
  const [champ, setChamp] = useState(initialChampion);
  const [role, setRole] = useState<string | undefined>(initialRole);
  const [query, setQuery] = useState("");
  const [dossier, setDossier] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setChamp(initialChampion);
    setRole(initialRole);
  }, [initialChampion, initialRole]);

  useEffect(() => {
    setBusy(true);
    api.championDossier(champ, role)
      .then((res) => {
        setDossier(res);
        onSelectChampion(champ, role);
      })
      .finally(() => setBusy(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [champ, role]);

  const filtered = query.trim()
    ? meta.champions.filter((c) => c.toLowerCase().includes(query.toLowerCase())).slice(0, 12)
    : [];

  const curve: Array<{ minute: number; even_win_pct: number; par_gold: number }> = dossier?.scaling_curve ?? [];
  const kit = dossier?.kit_profile ?? null;
  const proVal = dossier?.pro_validation ?? null;
  const durCurve: Array<{ bucket: string; win_pct: number; n: number }> = proVal?.duration_curve ?? [];

  const shapeBadge = (shape: string) => {
    if (shape.includes("U-Shaped")) return "badge-violet";
    if (shape.includes("Late")) return "badge-teal";
    if (shape.includes("Early")) return "badge-amber";
    return "badge-blue";
  };

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Champion Atlas</h1>
          <p className="page-desc">
            100% pure first-principles kit physics: standalone 10m→40m scaling curve, item economy, 1v1 lane mechanics, and 2nd-order partner synergies — zero win-rate lookup tables.
          </p>
        </div>
        <div style={{ position: "relative" }}>
          <input
            type="text"
            placeholder="Search 173 champions…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && filtered.length > 0) {
                e.preventDefault();
                setChamp(filtered[0]);
                setRole(undefined);
                setQuery("");
              } else if (e.key === "Escape") {
                setQuery("");
              }
            }}
            style={{ width: 220 }}
          />
          {filtered.length > 0 && (
            <div
              style={{
                position: "absolute",
                top: 36,
                right: 0,
                width: 220,
                background: "var(--bg-card)",
                border: "1px solid var(--border-strong)",
                borderRadius: 8,
                zIndex: 15,
                overflow: "hidden",
              }}
            >
              {filtered.map((c) => (
                <div
                  key={c}
                  style={{ padding: "7px 11px", cursor: "pointer", borderBottom: "1px solid var(--border)" }}
                  onClick={() => {
                    setChamp(c);
                    setRole(undefined);
                    setQuery("");
                  }}
                >
                  <ChampChip name={c} size={20} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Spotlight Chips */}
      <div className="chip-row">
        {SPOTLIGHTS.map((c) => (
          <button
            key={c}
            className={`chip ${champ === c ? "active" : ""}`}
            style={{ display: "inline-flex", alignItems: "center", gap: 6, paddingLeft: 6 }}
            onClick={() => {
              setChamp(c);
              setRole(undefined);
            }}
          >
            <ChampIcon name={c} size={18} />
            {c}
          </button>
        ))}
      </div>

      {busy && !dossier && <div className="loading">Simulating pure kit physics…</div>}

      {dossier && kit && (
        <>
          {/* Champion Header Card */}
          <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <ChampIcon name={dossier.champion} size={52} borderColor="rgba(45, 212, 191, 0.55)" />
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
                  {(kit.tags as string[]).map((t) => (
                    <span key={t} className="badge badge-blue">{t}</span>
                  ))}
                </div>
                <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 6 }}>
                  Item Economy: <strong style={{ color: "var(--text)" }}>{kit.item_cost.toLocaleString()}g/item</strong>
                  {" · "}
                  <strong className="pos">{kit.items_at_25m} items @ 25m</strong>
                  {" · "}Combat Range: <strong style={{ color: "var(--text)" }}>{kit.combat_range}</strong>
                  {" · "}Damage Mix:{" "}
                  <strong style={{ color: "var(--amber)" }}>{kit.damage_mix.phys_pct}% AD</strong>
                  {" / "}
                  <strong style={{ color: "var(--violet)" }}>{kit.damage_mix.magic_pct}% AP</strong>
                  {kit.damage_mix.true_pct >= 1 && (
                    <>
                      {" / "}
                      <strong style={{ color: "var(--text)" }}>{kit.damage_mix.true_pct}% True</strong>
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Instant Pure-Physics Summary Strip */}
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              {(() => {
                const p25 = dossier.par_25m ?? 0;
                const bestM = dossier.best_matchups?.[0];
                const worstM = dossier.worst_matchups?.[0];
                return (
                  <>
                    <div className="mini-kpi" style={{ minWidth: 142 }}>
                      <div className="mini-kpi-lbl">
                        Physics Curve
                        <InfoTip text="Derived purely from 10m→40m even-gold 5v5 combat simulation against a 4-comp pro benchmark ensemble (zero win data)." />
                      </div>
                      <div style={{ marginTop: 4 }}>
                        <span className={`badge ${shapeBadge(dossier.curve_shape)}`}>{dossier.curve_shape}</span>
                      </div>
                    </div>
                    <div className="mini-kpi" style={{ minWidth: 148 }}>
                      <div className="mini-kpi-lbl">25m Gold-Par</div>
                      <div className={`mini-kpi-val ${p25 <= 0 ? "pos" : "warn"}`} style={{ fontSize: 14 }}>
                        {p25 <= 0 ? `Can trail ${Math.round(p25)}g` : `Needs +${Math.round(p25)}g`}
                      </div>
                    </div>
                    {bestM && (
                      <div className="mini-kpi" style={{ minWidth: 140, cursor: "pointer" }} onClick={() => setChamp(bestM.opponent)}>
                        <div className="mini-kpi-lbl">Best 1v1</div>
                        <div style={{ marginTop: 3 }}>
                          <ChampChip name={bestM.opponent} size={18} />{" "}
                          <span className="mono pos" style={{ fontSize: 11.5 }}>{fmtPP(bestM.delta_win_pp)}</span>
                        </div>
                      </div>
                    )}
                    {worstM && (
                      <div className="mini-kpi" style={{ minWidth: 140, cursor: "pointer" }} onClick={() => setChamp(worstM.opponent)}>
                        <div className="mini-kpi-lbl">Hardest 1v1</div>
                        <div style={{ marginTop: 3 }}>
                          <ChampChip name={worstM.opponent} size={18} />{" "}
                          <span className="mono neg" style={{ fontSize: 11.5 }}>{fmtPP(worstM.delta_win_pp)}</span>
                        </div>
                      </div>
                    )}
                  </>
                );
              })()}
            </div>
          </div>

          {/* ROW 1: Pure-Physics Scaling Curve + Mechanistic Kit Physics Profile */}
          <div className="grid-2">
            {/* Standalone Pure-Physics Scaling Curve (10m -> 40m) */}
            <div className="card">
              <div className="card-title">
                <span>
                  Pure-Physics Scaling Curve (10m → 40m)
                  <InfoTip text="Even-gold 5v5 teamfight win % (teal line) and exact bisected Gold-Par (amber values below each milestone) simulated against 4 balanced pro benchmarks." />
                </span>
                <span className={`badge ${shapeBadge(dossier.curve_shape)}`}>{dossier.curve_shape}</span>
              </div>
              <div className="card-sub" style={{ marginBottom: 6 }}>
                Teal = 5v5 Win % at equal gold · Amber = Gold needed (or deficit tolerated) to break even.
              </div>
              <svg viewBox="0 0 540 212" width="100%" height="212">
                {(() => {
                  const vals = curve.map((c) => c.even_win_pct);
                  const minW = Math.min(42, Math.floor((Math.min(...vals) - 3) / 2) * 2);
                  const maxW = Math.max(58, Math.ceil((Math.max(...vals) + 3) / 2) * 2);
                  const span = Math.max(12, maxW - minW);
                  const yW = (w: number) => 152 - ((w - minW) / span) * 124;
                  const xM = (m: number) => 56 + ((m - 10) / 30) * 448;
                  const y50 = yW(50);
                  const pts = curve.map((c) => ({ ...c, x: xM(c.minute), y: yW(c.even_win_pct) }));
                  return (
                    <>
                      <g stroke="var(--border)" strokeWidth="1" strokeDasharray="2,3">
                        <line x1="48" y1="28" x2="516" y2="28" />
                        <line x1="48" y1="152" x2="516" y2="152" />
                      </g>
                      <line x1="48" y1={y50} x2="516" y2={y50} stroke="var(--text-dim)" strokeWidth="1.2" strokeDasharray="4,3" />
                      <g fill="var(--text-muted)" fontSize="9.5" fontFamily="var(--font-mono)" textAnchor="end">
                        <text x="42" y="32">{maxW}%</text>
                        <text x="42" y={y50 + 3}>50%</text>
                        <text x="42" y="156">{minW}%</text>
                      </g>
                      {pts.length > 1 && (
                        <>
                          <polygon
                            fill="rgba(45, 212, 191, 0.10)"
                            points={`${pts[0].x},${y50} ${pts.map((p) => `${p.x},${p.y}`).join(" ")} ${pts[pts.length - 1].x},${y50}`}
                          />
                          <polyline
                            fill="none"
                            stroke="var(--teal)"
                            strokeWidth="2.6"
                            points={pts.map((p) => `${p.x},${p.y}`).join(" ")}
                          />
                        </>
                      )}
                      {pts.map((p) => (
                        <g key={p.minute}>
                          <circle cx={p.x} cy={p.y} r="4" fill="var(--teal)" />
                          <text
                            x={p.x}
                            y={Math.max(16, p.y - 10)}
                            fill="var(--teal)"
                            fontSize="9.5"
                            fontWeight="600"
                            fontFamily="var(--font-mono)"
                            textAnchor="middle"
                          >
                            {p.even_win_pct.toFixed(1)}%
                          </text>
                          <text x={p.x} y="172" fill="var(--text-muted)" fontSize="10" fontFamily="var(--font-mono)" textAnchor="middle">
                            {p.minute}m
                          </text>
                          <text
                            x={p.x}
                            y="188"
                            fill={p.par_gold <= 0 ? "var(--teal)" : "var(--amber)"}
                            fontSize="9"
                            fontFamily="var(--font-mono)"
                            textAnchor="middle"
                          >
                            {fmtSigned(p.par_gold, "g")}
                          </text>
                        </g>
                      ))}
                    </>
                  );
                })()}
              </svg>
            </div>

            {/* Mechanistic Kit Physics Profile */}
            <div className="card">
              <div className="card-title">
                <span>
                  Mechanistic Kit Profile
                  <InfoTip text="Direct combat-physics tensors extracted from Riot base stats, P/Q/W/E/R spell data, and item economy rules (zero outcome fitting)." />
                </span>
                <span className="badge badge-teal">Zero Outcomes</span>
              </div>

              {/* Damage Mix Stacked Bar */}
              <div style={{ marginTop: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, marginBottom: 4 }}>
                  <span style={{ color: "var(--text-muted)" }}>3-Item Damage Mix</span>
                  <span className="mono">
                    <span style={{ color: "var(--amber)" }}>AD {kit.damage_mix.phys_pct}%</span>
                    {" · "}
                    <span style={{ color: "var(--violet)" }}>AP {kit.damage_mix.magic_pct}%</span>
                    {kit.damage_mix.true_pct >= 0.5 && (
                      <> · <span style={{ color: "var(--text)" }}>True {kit.damage_mix.true_pct}%</span></>
                    )}
                  </span>
                </div>
                <div style={{ display: "flex", height: 9, borderRadius: 5, overflow: "hidden", background: "var(--bg-elev)" }}>
                  <div style={{ width: `${kit.damage_mix.phys_pct}%`, background: "var(--amber)" }} />
                  <div style={{ width: `${kit.damage_mix.magic_pct}%`, background: "var(--violet)" }} />
                  <div style={{ width: `${kit.damage_mix.true_pct}%`, background: "#e2e8f0" }} />
                </div>
              </div>

              {/* 6 Physical Dimension Bars */}
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 14 }}>
                {[
                  { label: "Combat DPS Range", val: `${kit.combat_range} (AA ${kit.attack_range})`, pct: Math.min(100, (kit.combat_range / 760) * 100), color: "var(--blue)" },
                  { label: "AoE Hard CC", val: `${kit.aoe_cc_sec.toFixed(1)}s`, pct: Math.min(100, (kit.aoe_cc_sec / 6.0) * 100), color: "var(--amber)" },
                  { label: "Mobility & Evasion", val: `${kit.mobility_score.toFixed(2)}`, pct: Math.min(100, (kit.mobility_score / 1.6) * 100), color: "var(--teal)" },
                  { label: "Ally Shield/Heal (10s)", val: `${kit.ally_shield_heal_10s} HP`, pct: Math.min(100, (kit.ally_shield_heal_10s / 1400) * 100), color: "var(--teal)" },
                  { label: "Self-Sustain (10s)", val: `${kit.self_sustain_10s} HP`, pct: Math.min(100, (kit.self_sustain_10s / 1400) * 100), color: "var(--violet)" },
                  { label: "Global Map Reach", val: `${Math.round(kit.global_reach * 100)}%`, pct: Math.min(100, kit.global_reach * 100), color: "var(--rose)" },
                ].map((m) => (
                  <div key={m.label} style={{ background: "var(--bg-elev)", borderRadius: 8, padding: "8px 10px", border: "1px solid var(--border)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, marginBottom: 5 }}>
                      <span style={{ color: "var(--text-muted)" }}>{m.label}</span>
                      <strong className="mono" style={{ fontSize: 11.5 }}>{m.val}</strong>
                    </div>
                    <div style={{ height: 5, borderRadius: 3, background: "var(--bg-card)", overflow: "hidden" }}>
                      <div style={{ width: `${m.pct}%`, height: "100%", background: m.color }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* ROW 2: Pure-Physics 1v1 Lane Matchups + Pure-Physics 2nd-Order Partner Synergies */}
          <div className="grid-2">
            {/* Pure-Physics 1v1 Lane Matchups */}
            <div className="card">
              <div className="card-title">
                <span>
                  1v1 Lane Physics ({labelRole(dossier.role)})
                  <InfoTip text="Vectorized 1v1 lane combat + resource allocation + 25m 5v5 physics edge against all meta role opponents — works identically even for untested champions." />
                </span>
              </div>
              <div className="grid-2" style={{ gap: 12, marginTop: 10 }}>
                <div>
                  <div style={{ fontSize: 11, fontWeight: 700, color: "var(--teal)", textTransform: "uppercase", marginBottom: 6 }}>
                    Favorable Matchups
                  </div>
                  {(dossier.best_matchups ?? []).map((m: any) => (
                    <div
                      key={m.opponent}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "5px 6px",
                        borderBottom: "1px solid var(--border)",
                        cursor: "pointer",
                      }}
                      onClick={() => setChamp(m.opponent)}
                    >
                      <ChampChip name={m.opponent} size={18} />
                      <span className="mono" style={{ fontSize: 11.5, display: "flex", gap: 8 }}>
                        <span className={m.delta_win_pp >= 0 ? "pos" : "neg"}>{fmtPP(m.delta_win_pp)}</span>
                        <span style={{ color: "var(--text-muted)" }}>{fmtSigned(m.delta_gd15, "g")}</span>
                      </span>
                    </div>
                  ))}
                </div>
                <div>
                  <div style={{ fontSize: 11, fontWeight: 700, color: "var(--rose)", textTransform: "uppercase", marginBottom: 6 }}>
                    Hardest Matchups
                  </div>
                  {(dossier.worst_matchups ?? []).map((m: any) => (
                    <div
                      key={m.opponent}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "5px 6px",
                        borderBottom: "1px solid var(--border)",
                        cursor: "pointer",
                      }}
                      onClick={() => setChamp(m.opponent)}
                    >
                      <ChampChip name={m.opponent} size={18} />
                      <span className="mono" style={{ fontSize: 11.5, display: "flex", gap: 8 }}>
                        <span className={m.delta_win_pp >= 0 ? "pos" : "neg"}>{fmtPP(m.delta_win_pp)}</span>
                        <span style={{ color: "var(--text-muted)" }}>{fmtSigned(m.delta_gd15, "g")}</span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Pure-Physics 2nd-Order Partner Synergies (Δ²) */}
            <div className="card">
              <div className="card-title">
                <span>
                  2nd-Order Comp Synergies (Δ²)
                  <InfoTip text="Pure non-linear interaction synergy Δ² = W(A+B) - W(A) - W(B) + W(base): isolates frontline-shield multiplication, damage-mix balance, and double-enchanter anti-synergy traps." />
                </span>
              </div>
              <div className="grid-2" style={{ gap: 12, marginTop: 10 }}>
                <div>
                  <div style={{ fontSize: 11, fontWeight: 700, color: "var(--teal)", textTransform: "uppercase", marginBottom: 6 }}>
                    Best Physical Synergies
                  </div>
                  {(dossier.best_synergies ?? []).map((s: any) => (
                    <div
                      key={`${s.partner}-${s.partner_role}`}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "5px 6px",
                        borderBottom: "1px solid var(--border)",
                        cursor: "pointer",
                      }}
                      onClick={() => {
                        setChamp(s.partner);
                        setRole(s.partner_role);
                      }}
                    >
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <ChampChip name={s.partner} size={18} />
                        <span style={{ fontSize: 10.5, color: "var(--text-dim)" }}>{labelRole(s.partner_role)}</span>
                      </span>
                      <span className={`mono ${s.synergy_pp >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11.5 }}>
                        {fmtPP(s.synergy_pp)}
                      </span>
                    </div>
                  ))}
                </div>
                <div>
                  <div style={{ fontSize: 11, fontWeight: 700, color: "var(--rose)", textTransform: "uppercase", marginBottom: 6 }}>
                    Anti-Synergy Traps
                  </div>
                  {(dossier.worst_synergies ?? []).map((s: any) => (
                    <div
                      key={`${s.partner}-${s.partner_role}`}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "5px 6px",
                        borderBottom: "1px solid var(--border)",
                        cursor: "pointer",
                      }}
                      onClick={() => {
                        setChamp(s.partner);
                        setRole(s.partner_role);
                      }}
                    >
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <ChampChip name={s.partner} size={18} />
                        <span style={{ fontSize: 10.5, color: "var(--text-dim)" }}>{labelRole(s.partner_role)}</span>
                      </span>
                      <span className={`mono ${s.synergy_pp >= 0 ? "pos" : "neg"}`} style={{ fontSize: 11.5 }}>
                        {fmtPP(s.synergy_pp)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* ROW 3: Optional Read-Only Large-n Pro Reality Check (NEVER ingested into model!) */}
          {proVal && (
            <div className="card" style={{ borderColor: "rgba(167, 139, 250, 0.35)" }}>
              <div className="card-title">
                <span>
                  Pro Reality Check · Large-n Validation (n={proVal.n_games?.toLocaleString() ?? proVal.n_total})
                  <InfoTip text="Strictly read-only historical pro benchmark (n >= 80) shown so you can verify our zero-outcome physics against pro outcomes. None of these win rates are fed into the model." />
                </span>
                <span className="badge badge-violet">Read-Only Validation · Not Ingested</span>
              </div>
              <div className="grid-2" style={{ gap: 16, marginTop: 10 }}>
                {/* Pro Duration Buckets */}
                <div>
                  <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginBottom: 8 }}>
                    {proVal.curve_summary || `Observed Pro WR by Game Length (${proVal.curve_shape})`}
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 8 }}>
                    {durCurve.map((b) => (
                      <div
                        key={b.bucket}
                        style={{
                          background: "var(--bg-elev)",
                          borderRadius: 8,
                          padding: "8px 10px",
                          border: "1px solid var(--border)",
                          textAlign: "center",
                        }}
                      >
                        <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>{b.bucket}</div>
                        <div className={`mono ${b.win_pct >= 50 ? "pos" : "neg"}`} style={{ fontSize: 15, fontWeight: 700, marginTop: 2 }}>
                          {b.win_pct.toFixed(1)}%
                        </div>
                        <div className="mono" style={{ fontSize: 10, color: "var(--text-dim)" }}>n={b.n}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Pro Comp-Fit Splits & Core Items */}
                <div>
                  {proVal.comp_splits && proVal.comp_splits.length > 0 && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 8 }}>
                      {proVal.comp_splits.slice(0, 2).map((sp: any) => (
                        <div
                          key={sp.label}
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            background: "var(--bg-elev)",
                            borderRadius: 8,
                            padding: "7px 10px",
                            border: "1px solid var(--border)",
                            fontSize: 11.5,
                          }}
                        >
                          <span style={{ color: "var(--text-muted)" }}>{sp.label}</span>
                          <span className="mono">
                            <strong className={sp.a_wr >= sp.b_wr ? "pos" : "neg"}>{sp.a_label}: {sp.a_wr}%</strong>
                            {" vs "}
                            <strong className={sp.b_wr > sp.a_wr ? "pos" : "neg"}>{sp.b_label}: {sp.b_wr}%</strong>
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                  {proVal.item_economy?.core_items && proVal.item_economy.core_items.length > 0 && (
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", fontSize: 11.5, color: "var(--text-muted)" }}>
                      <span>Pro Core ({proVal.item_economy.total_core_gold?.toLocaleString()}g):</span>
                      {proVal.item_economy.core_items.map((it: any) => (
                        <span key={it.name} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                          <ItemIcon name={it.name} size={18} />
                          <span style={{ color: "var(--text)" }}>{it.name}</span>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </>
  );
}
