import { useEffect, useState } from "react";
import { api, MetaPayload, ProGameCard, ProGameDetail } from "../api";
import {
  ChampChip,
  ChampIcon,
  fmtDate,
  fmtDur,
  fmtGold,
  fmtGoldK,
  InfoTip,
  labelRole,
  labelUnit,
  ParSpark,
  Side,
  SIDE_NAME,
  sideOf,
  Stat,
  useSplit,
} from "../ui";

const PAGE = 35;
const LEAGUES = ["ALL", "WLDs", "MSI", "LCK", "LPL", "LEC", "LCS", "LCP", "CBLOL", "EWC", "FST"];
const LEAGUE_NAME: Record<string, string> = { ALL: "All leagues", WLDs: "Worlds" };

const TAG_FILTERS: Array<{ id: string; label: string }> = [
  { id: "ALL", label: "All games" },
  { id: "fake_lead", label: "Fake leads" },
  { id: "draft_diff", label: "Big draft gap (4.5pp+)" },
  { id: "draft_upset", label: "Draft upsets" },
  { id: "late_game", label: "Late games (34m+)" },
];

const TAG_BADGE: Array<[string, string, string]> = [
  ["fake_lead", "Fake lead", "badge-gold"],
  ["draft_upset", "Draft upset", ""],
  ["late_game", "Late game", ""],
];

const SYM_CLASS: Record<string, string> = {
  "++": "sym-brilliant",
  "+": "sym-best",
  "·": "sym-solid",
  "−": "sym-inacc",
  "−−": "sym-mistake",
  "−−−": "sym-blunder",
};

const edge = (blueWp: number) => `${SIDE_NAME[sideOf(blueWp, 50)]} ${Math.max(blueWp, 100 - blueWp).toFixed(1)}%`;

export interface BoardHandoff {
  title: string;
  blueTeam?: string;
  redTeam?: string;
  actions: Array<[number, Side, "ban" | "pick", string, string]>;
  blueChamps: string[];
  redChamps: string[];
  jumpToPly?: number;
}

function Tags({ tags }: { tags: string[] }) {
  return (
    <>
      {TAG_BADGE.filter(([id]) => tags.includes(id)).map(([id, label, cls]) => (
        <span key={id} className={`badge ${cls}`}>{label}</span>
      ))}
    </>
  );
}

/** Blue's actual gold lead against the par its draft had to clear and the lead the draft predicted. */
function GoldChart({ game: g, physics }: { game: ProGameDetail["game"]; physics: ProGameDetail["physics"] }) {
  const mins = [10, 15, 20, 25, 30, 35, 40];
  const par = mins.map((m) => Number(physics.gold_par[String(m)] ?? 0));
  const exp = mins.map((m) => Number(physics.expected_gold[String(m)] ?? 0));
  const actual = [
    { m: 10, v: g.team_gd10 },
    { m: 15, v: g.team_gd15 },
    { m: 20, v: g.team_gd20 },
    ...(g.duration_s >= 1500 ? [{ m: 25, v: g.team_gd25 }] : []),
  ];
  const top = Math.max(2000, Math.ceil(Math.max(...[...par, ...exp, ...actual.map((p) => p.v)].map(Math.abs)) / 1000) * 1000);
  const x = (m: number) => 56 + ((m - 10) / 30) * 456;
  const y = (v: number) => 100 - (v / top) * 78;
  const split = useSplit(100, 540, 210);
  const path = (vals: number[]) => mins.map((m, i) => `${x(m)},${y(vals[i])}`).join(" ");
  const line = actual.map((p) => `${x(p.m)},${y(p.v)}`).join(" ");
  const area = `${x(10)},100 ${line} ${x(actual[actual.length - 1].m)},100`;

  return (
    <svg className="chart" viewBox="0 0 540 206" role="img" aria-label="Blue's gold lead against par, 10 to 40 minutes">
      {split.defs}
      <line className="grid" x1="48" x2="524" y1={y(top)} y2={y(top)} />
      <line className="grid" x1="48" x2="524" y1={y(-top)} y2={y(-top)} />
      <line className="base" x1="48" x2="524" y1="100" y2="100" />
      <g textAnchor="end">
        <text x="42" y={y(top) + 4}>+{top / 1000}k</text>
        <text x="42" y="104">0</text>
        <text x="42" y={y(-top) + 4}>−{top / 1000}k</text>
      </g>
      <g textAnchor="middle">
        {mins.map((m) => (
          <text key={m} x={x(m)} y="200">{m}m</text>
        ))}
        <g className="plot">
          <polygon className="fill-blue wash" clipPath={split.above} points={area} />
          <polygon className="fill-red wash" clipPath={split.below} points={area} />
          <polyline className="exp-line" points={path(exp)} />
          <polyline className="par-line" points={path(par)} />
          <polyline className="line" points={line} />
          {actual.map((p) => (
            <g key={p.m}>
              <circle className={`dot fill-${sideOf(p.v)}`} cx={x(p.m)} cy={y(p.v)} r="4.5" />
              <text className="val" x={x(p.m)} y={y(p.v) + (p.v >= 0 ? -10 : 18)}>{fmtGoldK(p.v)}</text>
            </g>
          ))}
        </g>
      </g>
    </svg>
  );
}

/** Blue's win probability after each pick; a node opens the board at the position just before it. */
function EvalGraph({ audit, onBranch }: { audit: ProGameDetail["draft_audit"]; onBranch: (ply: number) => void }) {
  const pts = [{ label: "Start", wp: 50, side: "blue" as Side, swing: 0, seq: 0, champion: "" }, ...audit.map((a) => ({ ...a, wp: a.blue_win_pct, swing: a.swing_pp }))];
  const lo = Math.min(44, Math.floor(Math.min(...pts.map((p) => p.wp)) - 2));
  const hi = Math.max(56, Math.ceil(Math.max(...pts.map((p) => p.wp)) + 2));
  const x = (i: number) => 56 + (i / 10) * 456;
  const y = (w: number) => 172 - ((w - lo) / (hi - lo)) * 150;
  const y50 = y(50);
  const split = useSplit(y50, 540, 210);
  const line = pts.map((p, i) => `${x(i)},${y(p.wp)}`).join(" ");
  const area = `${x(0)},${y50} ${line} ${x(pts.length - 1)},${y50}`;

  return (
    <svg className="chart" viewBox="0 0 540 206" role="img" aria-label="Blue's win probability after each pick">
      {split.defs}
      <line className="grid" x1="48" x2="524" y1={y(hi)} y2={y(hi)} />
      <line className="grid" x1="48" x2="524" y1={y(lo)} y2={y(lo)} />
      <line className="base" x1="48" x2="524" y1={y50} y2={y50} />
      <g textAnchor="end">
        <text x="42" y={y(hi) + 4}>{hi}%</text>
        <text x="42" y={y50 + 4}>50%</text>
        <text x="42" y={y(lo) + 4}>{lo}%</text>
      </g>
      <g className="plot" textAnchor="middle">
        <polygon className="fill-blue wash" clipPath={split.above} points={area} />
        <polygon className="fill-red wash" clipPath={split.below} points={area} />
        <polyline className="line" points={line} />
        {pts.map((p, i) => (
          <g key={i} className={i ? "hit" : undefined} onClick={i ? () => onBranch(Math.max(0, p.seq - 1)) : undefined}>
            {i > 0 && <title>{`${p.label} ${p.champion}: Blue ${p.wp.toFixed(1)}%. Open the board before this pick.`}</title>}
            <rect x={x(i) - 22} y="16" width="44" height="190" fill="transparent" />
            <circle className={`dot fill-${i ? p.side : "dim"}`} cx={x(i)} cy={y(p.wp)} r={i ? 5 : 3.5} />
            {i > 0 && Math.abs(p.swing) >= 0.4 && (
              <text className={`val ${p.swing >= 1.0 ? "fill-pos" : p.swing <= -1.0 ? "fill-neg" : ""}`} x={x(i)} y={y(p.wp) + (p.wp >= 50 ? -10 : 18)}>
                {p.swing > 0 ? `+${p.swing.toFixed(1)}` : p.swing.toFixed(1)}
              </text>
            )}
            <text x={x(i)} y="200">{p.label}</text>
          </g>
        ))}
      </g>
    </svg>
  );
}

export function ProGamesView({
  meta,
  initialGameId,
  onClearInitialGame,
  onInspectChampion,
  onOpenInBoard,
  onOpenInSimulator,
}: {
  meta: MetaPayload;
  initialGameId?: string | null;
  onClearInitialGame?: () => void;
  onInspectChampion: (champ: string, role?: string) => void;
  onOpenInBoard: (handoff: BoardHandoff) => void;
  onOpenInSimulator?: (handoff: { blue: string[]; red: string[]; label?: string }) => void;
}) {
  const [league, setLeague] = useState("ALL");
  const [tag, setTag] = useState("ALL");
  const [sort, setSort] = useState("date");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [listData, setListData] = useState<{
    total: number;
    games: ProGameCard[];
    tag_counts: Record<string, number>;
  } | null>(null);
  const [listBusy, setListBusy] = useState(false);

  const [selectedId, setSelectedId] = useState<string | null>(initialGameId ?? null);
  const [detail, setDetail] = useState<ProGameDetail | null>(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (initialGameId) setSelectedId(initialGameId);
  }, [initialGameId]);

  useEffect(() => {
    let alive = true;
    setListBusy(true);
    const t = setTimeout(() => {
      api
        .listGames({ league, tag, sort, q, offset, limit: PAGE })
        .then((res) => alive && setListData(res))
        .catch((e) => alive && setErr(String(e)))
        .finally(() => alive && setListBusy(false));
    }, 120);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [league, tag, sort, q, offset]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let alive = true;
    setDetailBusy(true);
    setErr(null);
    api
      .gameDetail(selectedId)
      .then((res) => alive && setDetail(res))
      .catch((e) => alive && setErr(String(e)))
      .finally(() => alive && setDetailBusy(false));
    return () => {
      alive = false;
    };
  }, [selectedId]);

  const openGameInBoard = (d: ProGameDetail, jumpToPly?: number) => {
    onOpenInBoard({
      title: `${LEAGUE_NAME[d.game.league] ?? d.game.league}, game ${d.game.game_no}`,
      blueTeam: d.game.blue_team,
      redTeam: d.game.red_team,
      actions: d.game.draft_actions,
      blueChamps: d.game.blue_champs,
      redChamps: d.game.red_champs,
      jumpToPly,
    });
  };

  // === Game deep dive ===
  if (selectedId) {
    const g = detail?.game;
    const phys = detail?.physics;
    const audit = detail?.draft_audit ?? [];
    const lanes = detail?.lanes ?? [];

    return (
      <>
        <div className="row between">
          <div className="row">
            <button
              className="btn-ghost"
              onClick={() => {
                setSelectedId(null);
                onClearInitialGame?.();
              }}
            >
              Back to all games
            </button>
            {detail && detail.series_games.length > 1 && (
              <div className="chip-row">
                {detail.series_games.map((sg) => (
                  <button key={sg.game_id} className={`chip ${sg.game_id === selectedId ? "active" : ""}`} onClick={() => setSelectedId(sg.game_id)}>
                    Game {sg.game_no}
                    <span className="count">{fmtDur(sg.duration_s)}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          {detail && (
            <div className="row" style={{ gap: 8 }}>
              {onOpenInSimulator && (
                <button
                  className="btn-ghost"
                  onClick={() =>
                    onOpenInSimulator({
                      blue: detail.game.blue_champs,
                      red: detail.game.red_champs,
                      label: `${detail.game.blue_team} vs ${detail.game.red_team} (G${detail.game.game_no})`,
                    })
                  }
                >
                  Simulate game
                </button>
              )}
              <button className="btn" onClick={() => openGameInBoard(detail)}>
                Open on the draft board
              </button>
            </div>
          )}
        </div>

        {err && <div className="panel error">{err}</div>}
        {detailBusy && !detail && <div className="loading">Loading the game…</div>}

        {detail && g && phys && (
          <>
            <section className="panel scoreboard">
              <div className="meta-row sm">
                <strong className="league">{LEAGUE_NAME[g.league] ?? g.league}</strong>
                <span>{fmtDate(g.date, true)}</span>
                <span>Patch {g.patch || "?"}</span>
                <span>Game {g.game_no} of a best of {g.best_of}</span>
                <span>{fmtDur(g.duration_s)}</span>
                <Tags tags={g.tags} />
              </div>

              <div className="sb-main">
                {(["blue", "red"] as const).map((side) => {
                  const bans = side === "blue" ? detail.blue_bans : detail.red_bans;
                  return (
                    <div key={side} className="sb-team" data-side={side}>
                      <div className="row">
                        <span className="sm muted">{SIDE_NAME[side]} side</span>
                        {g.blue_won === (side === "blue") && <span className="badge badge-ink">Won</span>}
                      </div>
                      <h1 className="sb-name display">{side === "blue" ? g.blue_team : g.red_team}</h1>
                      {bans.length > 0 && (
                        <div className="row">
                          <span className="xs muted">Bans</span>
                          <div className="icon-row banned">
                            {bans.map((b, i) => (
                              <button key={`${b}-${i}`} aria-label={`Open ${b}`} onClick={() => onInspectChampion(b)}>
                                <ChampIcon name={b} size={24} />
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
                <div className="sb-center">
                  <b className="k display blue">{g.blue_obj?.kills ?? "?"}</b>
                  <span>kills</span>
                  <b className="k display red">{g.red_obj?.kills ?? "?"}</b>
                  {["dragons", "barons", "towers"].map((o) => [
                    <b key={`b${o}`}>{g.blue_obj?.[o] ?? 0}</b>,
                    <span key={o}>{o}</span>,
                    <b key={`r${o}`}>{g.red_obj?.[o] ?? 0}</b>,
                  ])}
                </div>
              </div>

              <div className="stats">
                <Stat
                  label="Draft, by physics"
                  tip="Win probability from the draft alone at equal skill. No champion win-rate tables are used."
                  tone={sideOf(g.phys_blue_wp, 50)}
                  value={edge(g.phys_blue_wp)}
                  sub={`Pregame skill had ${edge(g.pregame_blue_wp)}`}
                />
                <Stat
                  label="Par at 35m"
                  tip="The gold lead Blue needs at 35 minutes for an even fight. Below zero, Blue can trail and still be favoured."
                  tone={sideOf(-g.par35)}
                  value={fmtGoldK(g.par35)}
                  sub={`Blue wins ${g.even35.toFixed(1)}% at even gold`}
                />
                <Stat label="Gold lead at 15m" tone={sideOf(g.team_gd15)} value={fmtGoldK(g.team_gd15)} sub={`Draft predicted ${fmtGoldK(g.exp_gd15)}`} />
                <Stat
                  label="Gold lead at 25m"
                  tone={sideOf(g.team_gd25)}
                  value={g.duration_s >= 1500 ? fmtGoldK(g.team_gd25) : "—"}
                  sub={`Par was ${fmtGoldK(g.par25)}`}
                />
              </div>
            </section>

            <div className="grid-2">
              <div className="panel">
                <div className="panel-title">
                  <span>
                    Gold lead against par
                    <InfoTip text="Par is the lead Blue's draft needs to be even. A lead that sits under the gold line is a fake lead: Blue is ahead on gold and still behind." />
                  </span>
                </div>
                <div className="legend">
                  <span><i />Blue's actual lead</span>
                  <span><i className="par" />Par</span>
                  <span><i className="exp" />Lead the draft predicted</span>
                </div>
                <GoldChart key={g.game_id} game={g} physics={phys} />
              </div>

              <div className="panel">
                <div className="panel-title">
                  <span>
                    Draft, pick by pick
                    <InfoTip text="Blue's win probability after each pick. Select a point to open the board right before that pick." />
                  </span>
                </div>
                <div className="legend">
                  <span><i className="sw blue" />{g.blue_team} pick</span>
                  <span><i className="sw red" />{g.red_team} pick</span>
                  <span>Above 50% favours Blue</span>
                </div>
                <EvalGraph key={g.game_id} audit={audit} onBranch={(ply) => openGameInBoard(detail, ply)} />
              </div>
            </div>

            <div className="panel">
              <div className="panel-title">
                <span>
                  Lanes at 15 minutes
                  <InfoTip text="Gold lead for the Blue laner: what the matchup predicted, what happened, and what happened once team and player skill are removed. 'Blue vs prediction' is how far the player beat their matchup." />
                </span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Role</th>
                      <th>{g.blue_team}</th>
                      <th>{g.red_team}</th>
                      <th>Matchup predicted</th>
                      <th>Actual</th>
                      <th>Skill removed</th>
                      <th>Blue vs prediction</th>
                      <th>CS / XP lead</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lanes.map((ln) => (
                      <tr key={ln.role}>
                        <td className="strong">{labelRole(ln.role)}</td>
                        {(["blue", "red"] as const).map((side) => (
                          <td key={side}>
                            <div className="row" style={{ flexWrap: "nowrap" }}>
                              <ChampChip name={ln[`${side}_champ`]} side={side} onClick={() => onInspectChampion(ln[`${side}_champ`], ln.role)} />
                              <span className="sm muted">{ln[`${side}_player`]}</span>
                              <span className="xs dim num">{ln[`${side}_kda`].join("/")}</span>
                            </div>
                          </td>
                        ))}
                        <td className={`num ${sideOf(ln.phys_gd15)}`}>{fmtGold(ln.phys_gd15)}</td>
                        <td className={`num strong ${sideOf(ln.actual_gd15)}`}>{fmtGold(ln.actual_gd15)}</td>
                        <td className="num muted">{fmtGold(ln.deconf_gd15)}</td>
                        <td className={`num strong ${ln.blue_vs_physics >= 150 ? "pos" : ln.blue_vs_physics <= -150 ? "neg" : ""}`}>
                          {fmtGold(ln.blue_vs_physics)}
                        </td>
                        <td className="num sm muted">
                          {fmtGoldK(ln.csd15)} / {fmtGoldK(ln.xpd15)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="grid-asymmetric">
              <div className="panel">
                <div className="panel-title">
                  <span>Draft, pick-by-pick model shift</span>
                </div>
                <div className="panel-sub">
                  Model-estimated shift and gap vs. the highest-scored legal pick in the same role. Heuristic estimate — pre-game draft signal is small; strongest signal is 15m–35m+ scaling and par.
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Pick</th>
                        <th>Champion</th>
                        <th>Role</th>
                        <th>Blue est.</th>
                        <th>vs. model top</th>
                        <th>Model preferred</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {audit.map((a) => (
                        <tr key={`${a.ply}-${a.champion}`}>
                          <td className={`num strong ${a.side}`}>{a.label}</td>
                          <td>
                            <ChampChip name={a.champion} side={a.side} onClick={() => onInspectChampion(a.champion, a.role)} />
                          </td>
                          <td className="sm muted">{labelRole(a.role)}</td>
                          <td className="num">{a.blue_win_pct.toFixed(1)}%</td>
                          <td>
                            <span className={`sym-pill ${SYM_CLASS[a.symbol] ?? "sym-solid"}`}>
                              {a.regret_pp >= 0.5 ? `−${a.regret_pp.toFixed(1)}pp` : a.verdict}
                            </span>
                          </td>
                          <td>
                            {a.best_alt ? (
                              <span className="row" style={{ flexWrap: "nowrap" }}>
                                <ChampChip name={a.best_alt} size={20} onClick={() => onInspectChampion(a.best_alt!, a.role)} />
                                <span className="num sm muted">{a.best_alt_blue_wp?.toFixed(1)}%</span>
                              </span>
                            ) : (
                              <span className="sm dim">This pick</span>
                            )}
                          </td>
                          <td>
                            <button className="link-btn" onClick={() => openGameInBoard(detail, Math.max(0, a.seq - 1))}>
                              Branch here
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="panel stack">
                <div className="panel-title">
                  <span>Damage mix and skirmishes</span>
                </div>
                {(["blue", "red"] as const).map((side) => {
                  const ad = phys.damage_profiles[`${side}_phys_pct`];
                  const ap = phys.damage_profiles[`${side}_magic_pct`];
                  return (
                    <div key={side} className="row sm" style={{ flexWrap: "nowrap" }}>
                      <span className="row strong" style={{ width: 52, flexShrink: 0 }}>
                        <i className={`side-dot ${side}`} />
                        {SIDE_NAME[side]}
                      </span>
                      <div className="bar-track">
                        <div className="bar-fill" style={{ width: `${ad}%` }} />
                      </div>
                      <span className="num muted" style={{ whiteSpace: "nowrap" }}>
                        {ad.toFixed(0)}% physical, {ap.toFixed(0)}% magic
                      </span>
                    </div>
                  );
                })}
                <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Skirmish</th>
                      <th>Blue wins fight</th>
                      <th>Gold at 15m</th>
                    </tr>
                  </thead>
                  <tbody>
                    {phys.unit_skirmishes.map((u) => (
                      <tr key={u.unit}>
                        <td>{labelUnit(u.unit)}</td>
                        <td className={`num strong ${sideOf(u.fight_win_pct, 50)}`}>{u.fight_win_pct.toFixed(1)}%</td>
                        <td className={`num ${sideOf(u.delta_gd15)}`}>{fmtGold(u.delta_gd15)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                </div>
              </div>
            </div>
          </>
        )}
      </>
    );
  }

  // === Games browser ===
  const total = listData?.total ?? 0;
  const pager = (
    <div className="pager">
      <span>
        {listBusy && !listData
          ? "Loading games…"
          : total === 0
          ? "No games match. Clear a filter or the search to see more."
          : `${(offset + 1).toLocaleString()} to ${Math.min(offset + PAGE, total).toLocaleString()} of ${total.toLocaleString()} games`}
      </span>
      {total > PAGE && (
        <div className="row">
          <button className="btn-ghost btn-sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
            Previous
          </button>
          <button className="btn-ghost btn-sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
            Next
          </button>
        </div>
      )}
    </div>
  );

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Pro games, 2026</h1>
          <p className="page-desc">
            All {(meta.counts.tier1_games_2026 ?? 2900).toLocaleString()} Tier-1 games this season. Each draft is scored by the physics engine, and each
            gold lead is measured against the par that draft had to clear.
          </p>
        </div>
        <div className="row">
          <input
            type="text"
            aria-label="Search games"
            placeholder="Search a team, player or champion"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            style={{ width: 250 }}
          />
          <select
            aria-label="Sort games"
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              setOffset(0);
            }}
          >
            <option value="date">Most recent</option>
            <option value="fake_lead">Wildest fake leads</option>
            <option value="draft_diff">Biggest draft gap</option>
            <option value="par35">Steepest par at 35m</option>
            <option value="duration">Longest games</option>
          </select>
        </div>
      </div>

      <div className="filters">
        <div className="chip-row">
          {LEAGUES.map((lg) => (
            <button
              key={lg}
              className={`chip ${league === lg ? "active" : ""}`}
              onClick={() => {
                setLeague(lg);
                setOffset(0);
              }}
            >
              {LEAGUE_NAME[lg] ?? lg}
            </button>
          ))}
        </div>
        <div className="chip-row">
          {TAG_FILTERS.map((tf) => {
            const cnt = listData?.tag_counts?.[tf.id === "ALL" ? "all" : tf.id];
            return (
              <button
                key={tf.id}
                className={`chip ${tag === tf.id ? "active" : ""}`}
                onClick={() => {
                  setTag(tf.id);
                  setOffset(0);
                }}
              >
                {tf.label}
                {cnt != null && <span className="count num">{cnt.toLocaleString()}</span>}
              </button>
            );
          })}
        </div>
      </div>

      {err && <div className="panel error">{err}</div>}
      {pager}

      {total > 0 && (
        <div className={`panel flush ${listBusy ? "busy" : ""}`}>
          <div className="ledger-head">
            <span>Date</span>
            <span>Match</span>
            <span>Drafts</span>
            <span>
              Draft edge
              <InfoTip text="Who the draft favours at equal skill, from physics alone." />
            </span>
            <span>
              Gold lead vs par
              <InfoTip text="Blue's gold lead at 15 and 25 minutes. The gold dash is par: the lead Blue's draft needed at 25 to be even. A lead under the dash is a fake lead." />
            </span>
          </div>
          {listData!.games.map((g) => {
            const gd25 = g.duration_s >= 1500 ? g.team_gd25 : null;
            return (
              <div
                key={g.game_id}
                className="game-row"
                role="button"
                tabIndex={0}
                onClick={() => setSelectedId(g.game_id)}
                onKeyDown={(e) => e.key === "Enter" && setSelectedId(g.game_id)}
              >
                <div>
                  <div className="league">{LEAGUE_NAME[g.league] ?? g.league}</div>
                  <div className="xs dim">{fmtDate(g.date)}</div>
                </div>

                <div>
                  <div className="matchup">
                    <span className={`team ${g.blue_won ? "won" : ""}`}>
                      <i className="side-dot blue" />
                      {g.blue_team}
                    </span>
                    <span className="xs dim">vs</span>
                    <span className={`team ${g.blue_won ? "" : "won"}`}>
                      <i className="side-dot red" />
                      {g.red_team}
                    </span>
                  </div>
                  <div className="meta-row">
                    <span>Game {g.game_no} of {g.best_of}</span>
                    <span>{fmtDur(g.duration_s)}</span>
                    <span>Patch {g.patch}</span>
                    <Tags tags={g.tags.filter((t) => t !== "late_game")} />
                  </div>
                </div>

                <div className="drafts">
                  {(["blue", "red"] as const).map((side) => (
                    <div key={side} className="icon-row">
                      {g[`${side}_champs`].map((c) => (
                        <ChampIcon key={c} name={c} size={24} />
                      ))}
                    </div>
                  ))}
                </div>

                <div className={`edge num strong ${sideOf(g.phys_blue_wp, 50)}`}>{edge(g.phys_blue_wp)}</div>

                <div className="gold-cell">
                  <ParSpark gd15={g.team_gd15} gd25={gd25} par25={g.par25} />
                  <dl>
                    <dt>15m</dt>
                    <dd className={sideOf(g.team_gd15)}>{fmtGoldK(g.team_gd15)}</dd>
                    <dt>25m</dt>
                    <dd className={gd25 == null ? "dim" : sideOf(gd25)}>{gd25 == null ? "—" : fmtGoldK(gd25)}</dd>
                    <dt>Par</dt>
                    <dd className="gold">{fmtGoldK(g.par25)}</dd>
                  </dl>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {total > PAGE && pager}
    </>
  );
}
