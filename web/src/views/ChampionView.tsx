import { useEffect, useState } from "react";
import { api, ChampionDirRow, MetaPayload } from "../api";
import { ChampChip, ChampIcon, fmtDate, fmtGold, fmtPP, GoldParCurve, InfoTip, labelRole, ScalingCurve, sentence, Stat, useChampSplash } from "../ui";

const ROLES = ["ALL", "top", "jng", "mid", "bot", "sup"];
const META_TAGS = ["ALL", "Late King", "Sleeper", "Meta Trap", "Late Scaler", "Early Tempo"];
const SPOTLIGHTS = ["Ornn", "Ezreal", "Jayce", "Xayah", "Aurelion Sol", "Yone", "Azir", "Jinx", "Lee Sin", "K'Sante"];
const TAG_BADGE: Record<string, string> = { "Meta Trap": "badge-neg", "Late King": "badge-pos", Sleeper: "badge-pos" };

const tone = (v: number | null | undefined, band = 0) => ((v ?? 0) > band ? "pos" : (v ?? 0) < -band ? "neg" : "");
const words = (s: string) => s.replace(/_/g, " ");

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
  const splash = useChampSplash(dossier?.champion ?? champ);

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
        .then((res) => alive && setDirRows(res.champions))
        .finally(() => alive && setDirBusy(false));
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
      .finally(() => alive && setBusy(false));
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

  // === Directory ===
  if (mode === "directory") {
    return (
      <>
        <div className="page-header">
          <div>
            <h1 className="page-title">Champions</h1>
            <p className="page-desc">
              All {meta.counts.champions} champions, modelled from their kits and the combat calculator, then set beside what pros did with them in
              2026 once team and player skill are removed.
            </p>
          </div>
          <div className="row">
            <input
              type="text"
              aria-label="Filter champions"
              placeholder="Filter by champion or archetype"
              value={dirQ}
              onChange={(e) => setDirQ(e.target.value)}
              style={{ width: 240 }}
            />
            <select aria-label="Sort champions" value={dirSort} onChange={(e) => setDirSort(e.target.value)}>
              <option value="n_2026">Most picked in 2026</option>
              <option value="even35">Best at even gold, 35m</option>
              <option value="par35">Lowest par at 35m</option>
              <option value="late_wr">Best in late games</option>
              <option value="gd15">Best lane gold at 15m</option>
              <option value="name">Name, A to Z</option>
            </select>
          </div>
        </div>

        <div className="filters">
          <div className="chip-row">
            {ROLES.map((r) => (
              <button key={r} className={`chip ${dirRole === r ? "active" : ""}`} onClick={() => setDirRole(r)}>
                {r === "ALL" ? "All roles" : labelRole(r)}
              </button>
            ))}
          </div>
          <div className="chip-row">
            {META_TAGS.map((tg) => (
              <button key={tg} className={`chip ${dirTag === tg ? "active" : ""}`} onClick={() => setDirTag(tg)}>
                {tg === "ALL" ? "All types" : sentence(tg)}
              </button>
            ))}
          </div>
        </div>

        <div className="panel flush">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Champion</th>
                  <th>Role</th>
                  <th>Archetype</th>
                  <th>Range, attack / combat</th>
                  <th>Even-gold win, 15m to 35m</th>
                  <th>Par at 35m</th>
                  <th>2026 picks / bans</th>
                  <th>Lane gold at 15m</th>
                  <th>Late games (34m+)</th>
                  <th>Type</th>
                </tr>
              </thead>
              <tbody>
                {dirRows.length === 0 && (
                  <tr>
                    <td colSpan={10} className="muted" style={{ padding: 24 }}>
                      {dirBusy ? "Loading champions…" : "No champions match. Clear a filter to see more."}
                    </td>
                  </tr>
                )}
                {dirRows.map((row) => (
                  <tr
                    key={`${row.champion}-${row.role}`}
                    className="clickable"
                    tabIndex={0}
                    onClick={() => openDossier(row.champion, row.role)}
                    onKeyDown={(e) => e.key === "Enter" && openDossier(row.champion, row.role)}
                  >
                    <td>
                      <ChampChip name={row.champion} size={24} />
                    </td>
                    <td className="sm muted">{labelRole(row.role)}</td>
                    <td className="sm muted">{words(row.archetype)}</td>
                    <td className="num">
                      {row.attack_range} <span className="dim">/ {row.combat_range}</span>
                    </td>
                    <td className="num">
                      <span className="muted">{row.even15.toFixed(1)}% to</span>{" "}
                      <strong className={tone(row.even35 - 50, 1.5)}>{row.even35.toFixed(1)}%</strong>
                    </td>
                    <td className={`num strong ${tone(-row.par35, 250)}`}>{fmtGold(row.par35)}</td>
                    <td className="num">
                      {row.n_2026.toLocaleString()} <span className="dim">/ {row.bans_2026_t1}</span>
                    </td>
                    <td className={`num ${tone(row.deconf_gd15_26, 80)}`}>{fmtGold(row.deconf_gd15_26)}</td>
                    <td className={`num ${tone(row.late_wr_pp_26, 2)}`}>
                      {row.late_n_26 >= 10 ? (
                        <>
                          {fmtPP(row.late_wr_pp_26)} <span className="xs dim">{row.late_n_26} games</span>
                        </>
                      ) : (
                        <span className="dim">—</span>
                      )}
                    </td>
                    <td>{row.meta_tag && <span className={`badge ${TAG_BADGE[row.meta_tag] ?? ""}`}>{sentence(row.meta_tag)}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </>
    );
  }

  // === Champion dossier ===
  const filtered = query.trim() ? meta.champions.filter((c) => c.toLowerCase().includes(query.toLowerCase())).slice(0, 12) : [];
  const curve: Array<{ minute: number; even_win_pct: number; par_gold: number; role_par_gold?: number }> = dossier?.scaling_curve ?? [];
  const kit = dossier?.kit_profile ?? null;
  const calc = dossier?.calc_specs ?? null;
  const v2pro = dossier?.v2_pro_stats ?? null;
  const p26 = v2pro?.pro_2026 ?? null;
  const pall = v2pro?.pro_all ?? null;
  const bucket = (d: any, k: string) => (d?.[`${k}_n`] >= 5 ? `${fmtPP(d[`${k}_wr_pp`])} (${d[`${k}_n`]})` : "—");

  return (
    <>
      <div className="row between">
        <div className="row">
          <button className="btn-ghost" onClick={() => setMode("directory")}>
            All champions
          </button>
          <div className="chip-row">
            {SPOTLIGHTS.map((c) => (
              <button key={c} className={`chip has-icon ${champ === c ? "active" : ""}`} onClick={() => openDossier(c)}>
                <ChampIcon name={c} size={18} />
                {c}
              </button>
            ))}
          </div>
        </div>

        <div className="jump">
          <input
            type="text"
            aria-label="Jump to a champion"
            placeholder="Jump to a champion"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && filtered.length > 0) {
                e.preventDefault();
                openDossier(filtered[0]);
              } else if (e.key === "Escape") {
                setQuery("");
              }
            }}
            style={{ width: 200 }}
          />
          {filtered.length > 0 && (
            <div className="jump-menu">
              {filtered.map((c) => (
                <ChampChip key={c} name={c} size={20} onClick={() => openDossier(c)} />
              ))}
            </div>
          )}
        </div>
      </div>

      {busy && !dossier && <div className="loading">Loading the champion…</div>}

      {dossier && kit && calc && (
        <>
          <section className="panel dossier-head">
            {splash && <div className="dossier-art" style={{ backgroundImage: `url(${splash})` }} />}
            <div className="dossier-id">
              <h1 className="dossier-name display">{dossier.champion}</h1>
              <div className="row">
                <div className="chip-row">
                  {dossier.played_roles.map((r: string) => (
                    <button key={r} className={`chip ${dossier.role === r ? "active" : ""}`} onClick={() => setRole(r)}>
                      {labelRole(r)}
                    </button>
                  ))}
                </div>
                {v2pro?.meta_tag && <span className={`badge ${TAG_BADGE[v2pro.meta_tag] ?? ""}`}>{sentence(v2pro.meta_tag)}</span>}
                {(kit.tags as string[]).slice(0, 4).map((t) => (
                  <span key={t} className="badge">{sentence(t)}</span>
                ))}
              </div>
            </div>

            <div className="spec">
              <span>Archetype <strong>{words(calc.archetype)}</strong></span>
              <span>Build cost <strong>{kit.item_cost.toLocaleString()}g</strong>, {kit.items_at_25m} items by 25m</span>
              <span>Range <strong>{calc.ranges.attack}</strong> attack, <strong>{calc.ranges.combat}</strong> combat</span>
              <span>
                Damage <strong>{kit.damage_mix.phys_pct}%</strong> physical, <strong>{kit.damage_mix.magic_pct}%</strong> magic
                {kit.damage_mix.true_pct >= 1 && <>, <strong>{kit.damage_mix.true_pct}%</strong> true</>}
              </span>
            </div>

            <div className="stats">
              <Stat
                label="Power curve"
                value={sentence(dossier.curve_shape)}
                sub={`Team ${fmtGold(dossier.par_25m)} · ${labelRole(dossier.role)} ${fmtGold(dossier.role_par_25m ?? dossier.par_25m)} at 25m`}
              />
              <Stat label="2026 picks" value={(p26?.n ?? 0).toLocaleString()} sub={`${v2pro?.bans_2026_t1 ?? 0} Tier-1 bans`} />
              <Stat
                label="Lane gold at 15m"
                tone={tone(p26?.deconf_gd15) || undefined}
                value={fmtGold(p26?.deconf_gd15)}
                sub={`Matchups predicted ${fmtGold(p26?.phys_gd15)}`}
              />
              <Stat
                label="Late games (34m+)"
                tone={(p26?.late_n >= 8 && tone(p26?.late_wr_pp)) || undefined}
                value={p26?.late_n >= 8 ? fmtPP(p26?.late_wr_pp) : "—"}
                sub={`${p26?.late_n ?? 0} games`}
              />
            </div>
          </section>

          <div className="grid-2">
            <div className="panel">
              <div className="panel-title">
                <span>
                  Scaling at even gold
                  <InfoTip text="5v5 win rate at equal gold, and the team gold par, computed by the combat calculator against four balanced pro team shapes. Nothing here comes from match results." />
                </span>
                <span className="badge">{sentence(dossier.curve_shape)}</span>
              </div>
              <div className="panel-sub">Win rate with gold level. Par below zero means the team can trail by that much and still be even.</div>
              <ScalingCurve tone="self" points={curve.map((c) => ({ minute: c.minute, win: c.even_win_pct, par: c.par_gold }))} />
            </div>

            <div className="panel">
              <div className="panel-title">
                <span>
                  Gold par: {labelRole(dossier.role)} 1v1 vs. Team
                  <InfoTip text="Solid line = individual role gold par assuming the other 4v4 lanes are dead even (0g). Dashed gold line = 5v5 team gold par. Below 0g means you can trail by that much and stay 50/50." />
                </span>
                <span className="sm muted" style={{ fontWeight: 400 }}>
                  Solid = {labelRole(dossier.role)} only · Dashed = Team
                </span>
              </div>
              <div className="panel-sub">
                How far behind (negative) or ahead (positive) {dossier.champion} alone can be vs. their {labelRole(dossier.role).toLowerCase()} opponent with the other 4v4 equal.
              </div>
              <GoldParCurve
                roleLabel={labelRole(dossier.role)}
                points={curve.map((c) => ({
                  minute: c.minute,
                  teamPar: c.par_gold,
                  rolePar: c.role_par_gold ?? c.par_gold,
                }))}
              />
            </div>
          </div>

          <div className="panel">
              <div className="panel-title">
                <span>
                  What pros did with it
                  <InfoTip text="Used to check the model, never to build it. Results after subtracting the gap in team and player ratings." />
                </span>
              </div>
              <div className="panel-sub">Win rate above or below what skill alone predicted, by game length.</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Seasons</th>
                      <th>Games</th>
                      <th>Overall</th>
                      <th>Under 28m</th>
                      <th>28 to 34m</th>
                      <th>34m+</th>
                      <th>Lane gold at 15m</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      { label: "2026", d: p26 },
                      { label: "2024 to 2026", d: pall },
                    ].map(({ label, d }) => (
                      <tr key={label}>
                        <td className="strong">{label}</td>
                        <td className="num">{d?.n?.toLocaleString() ?? 0}</td>
                        <td className={`num ${tone(d?.deconf_wr_pp)}`}>{fmtPP(d?.deconf_wr_pp)}</td>
                        <td className={`num ${tone(d?.early_wr_pp)}`}>{bucket(d, "early")}</td>
                        <td className={`num ${tone(d?.mid_wr_pp)}`}>{bucket(d, "mid")}</td>
                        <td className={`num strong ${tone(d?.late_wr_pp)}`}>{bucket(d, "late")}</td>
                        <td className={`num ${tone(d?.deconf_gd15)}`}>{fmtGold(d?.deconf_gd15)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="stats compact" style={{ marginTop: 18 }}>
                <Stat label="Gold elasticity" value={calc.scaling_ratios.gold_elast_dmg.toFixed(2)} />
                <Stat label="2 to 4 item slope" value={`${calc.scaling_ratios.late_slope_2to4.toFixed(2)}×`} />
                <Stat label="Tank shred" value={calc.scaling_ratios.tank_shred_ratio.toFixed(2)} />
                <Stat label="Level 6 spike" value={`${calc.scaling_ratios.lv6_ult_spike.toFixed(2)}×`} />
                <Stat label="Auto share, 3 items" value={`${calc.scaling_ratios.aa_frac_k3}%`} />
                <Stat label="Waveclear" value={calc.scaling_ratios.waveclear.toFixed(2)} />
                <Stat label="Jungle DPS" value={calc.scaling_ratios.jg_clear_dps} />
                <Stat label="Defensive tools" value={kit.defensive_tools.toFixed(2)} />
              </div>
          </div>

          <div className="panel">
            <div className="panel-title">
              <span>Damage and durability, level 3 to four items</span>
              <span className="sm muted num" style={{ fontWeight: 400 }}>
                Base {calc.base_stats.hp} HP (+{calc.base_stats.hp_pl}), {calc.base_stats.ar} armor (+{calc.base_stats.ar_pl}), {calc.base_stats.mr} MR,{" "}
                {calc.base_stats.ad} AD (+{calc.base_stats.ad_pl}), {calc.base_stats.ms} move speed
                {calc.base_stats.manaless ? ", no mana" : ""}
              </span>
            </div>
            <div className="grid-asymmetric">
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Stage</th>
                      <th>10s damage to a squishy</th>
                      <th>To a tank</th>
                      <th>HP</th>
                      <th>Armor / MR</th>
                      <th>Self heal</th>
                    </tr>
                  </thead>
                  <tbody>
                    {calc.combat_stages.map((st: any) => (
                      <tr key={st.stage}>
                        <td className="strong">{st.stage}</td>
                        <td>
                          <div className="row" style={{ flexWrap: "nowrap" }}>
                            <div className="bar-track">
                              <div
                                className="bar-fill"
                                style={{ width: `${(st.dmg_sq / Math.max(1, ...calc.combat_stages.map((x: any) => x.dmg_sq))) * 100}%` }}
                              />
                            </div>
                            <span className="num" style={{ minWidth: 48, textAlign: "right" }}>{st.dmg_sq.toLocaleString()}</span>
                          </div>
                        </td>
                        <td className="num">{st.dmg_tk.toLocaleString()}</td>
                        <td className="num">{st.hp.toLocaleString()}</td>
                        <td className="num muted">{st.ar} / {st.mr}</td>
                        <td className="num">{st.heal > 0 ? `+${st.heal}` : <span className="dim">—</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="stack">
                <div className="well">
                  <div className="sub-title">Range and reach</div>
                  <div className="kv-grid num">
                    <div>Auto attack <strong>{calc.ranges.attack}</strong></div>
                    <div>Effective combat <strong>{calc.ranges.combat}</strong></div>
                    <div>Median spell <strong>{calc.ranges.spell_med}</strong></div>
                    <div>Longest spell <strong>{calc.ranges.spell_max}</strong></div>
                    <div>Area crowd control <strong>{kit.aoe_cc_sec}s</strong></div>
                    <div>Mobility <strong>{kit.mobility_score}</strong></div>
                    <div>Ally shield and heal <strong>{kit.ally_shield_heal_10s}</strong></div>
                    <div>Global reach <strong>{kit.global_reach}</strong></div>
                  </div>
                </div>
                <div className="well">
                  <div className="sub-title">Kit mechanics found in the game files</div>
                  <div className="chip-row">
                    {calc.mechanics.length > 0 ? (
                      calc.mechanics.map((m: string) => (
                        <span key={m} className="badge" style={{ background: "var(--bg-card)" }}>{m}</span>
                      ))
                    ) : (
                      <span className="sm muted">Nothing unusual</span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="panel">
              <div className="panel-title">
                <span>{labelRole(dossier.role)} matchups, gold at 15m</span>
              </div>
              <div className="sub-tables">
                {[
                  { title: "Best", rows: dossier.best_matchups ?? [] },
                  { title: "Hardest", rows: dossier.worst_matchups ?? [] },
                ].map((sec) => (
                  <div key={sec.title} className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>{sec.title}</th>
                          <th>Predicted</th>
                          <th>Pros</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sec.rows.slice(0, 7).map((m: any) => (
                          <tr key={m.opponent} className="clickable" onClick={() => openDossier(m.opponent, dossier.role)}>
                            <td><ChampChip name={m.opponent} size={20} /></td>
                            <td className={`num ${tone(m.delta_gd15)}`}>{fmtGold(m.delta_gd15)}</td>
                            <td className="num sm muted">{m.pro_n >= 10 ? `${fmtGold(m.pro_deconf_gd15)} (${m.pro_n})` : "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </div>
            </div>

            <div className="panel">
              <div className="panel-title">
                <span>Partners</span>
              </div>
              <div className="sub-tables">
                {[
                  { title: "Best with", rows: dossier.best_synergies ?? [] },
                  { title: "Worst with", rows: dossier.worst_synergies ?? [] },
                ].map((sec) => (
                  <div key={sec.title} className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>{sec.title}</th>
                          <th>Role</th>
                          <th>Synergy</th>
                        </tr>
                      </thead>
                      <tbody>
                        {sec.rows.slice(0, 7).map((s: any) => (
                          <tr key={`${s.partner}-${s.partner_role}`} className="clickable" onClick={() => openDossier(s.partner, s.partner_role)}>
                            <td><ChampChip name={s.partner} size={20} /></td>
                            <td className="sm muted">{labelRole(s.partner_role)}</td>
                            <td className={`num ${tone(s.synergy_pp)}`}>{fmtPP(s.synergy_pp)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="panel">
              <div className="panel-title">
                <span>Best 2026 pilots, {labelRole(dossier.role)}</span>
              </div>
              <div className="panel-sub">Ranked by how far their lane gold at 15m beat what the matchup predicted.</div>
              {(v2pro?.top_pilots_2026?.length ?? 0) === 0 ? (
                <div className="empty">No Tier-1 player has two or more 2026 games on this pick in this role.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Player</th>
                        <th>Team</th>
                        <th>Games</th>
                        <th>Win rate</th>
                        <th>Lane gold</th>
                        <th>vs prediction</th>
                      </tr>
                    </thead>
                    <tbody>
                      {v2pro.top_pilots_2026.map((p: any) => (
                        <tr key={`${p.player}-${p.team}`}>
                          <td className="strong">{p.player}</td>
                          <td className="sm muted">{p.team}</td>
                          <td className="num">{p.n}</td>
                          <td className="num">{p.win_pct}%</td>
                          <td className={`num ${tone(p.gd15)}`}>{fmtGold(p.gd15)}</td>
                          <td className={`num strong ${tone(p.poe_gd15)}`}>{fmtGold(p.poe_gd15)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="panel">
              <div className="panel-title">
                <span>Recent 2026 games</span>
              </div>
              <div className="panel-sub">Select a game to open its draft grades and gold against par.</div>
              {(v2pro?.recent_games_2026?.length ?? 0) === 0 ? (
                <div className="empty">No 2026 Tier-1 games on this pick in this role yet.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Match</th>
                        <th>Pilot, against</th>
                        <th>Lane gold</th>
                        <th>Result</th>
                      </tr>
                    </thead>
                    <tbody>
                      {v2pro.recent_games_2026.slice(0, 10).map((rg: any) => (
                        <tr
                          key={rg.game_id}
                          className="clickable"
                          tabIndex={0}
                          onClick={() => onOpenGame(rg.game_id)}
                          onKeyDown={(e) => e.key === "Enter" && onOpenGame(rg.game_id)}
                        >
                          <td className="sm muted">
                            <strong className="league" style={{ fontSize: 13, marginRight: 6 }}>{rg.league}</strong>
                            {fmtDate(rg.date)}
                          </td>
                          <td className="sm">
                            <strong>{rg.team}</strong> <span className="dim">vs</span> {rg.opponent_team}
                          </td>
                          <td className="sm">
                            <span className="row" style={{ flexWrap: "nowrap", gap: 6 }}>
                              {rg.player}
                              <ChampIcon name={rg.opponent_champ} size={18} />
                            </span>
                          </td>
                          <td className={`num ${tone(rg.gd15)}`}>{fmtGold(rg.gd15)}</td>
                          <td className={rg.won ? "strong" : "muted"}>{rg.won ? "Won" : "Lost"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </>
  );
}
