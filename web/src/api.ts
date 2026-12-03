export interface PresetMatchup {
  id: string;
  label: string;
  subtitle: string;
  blue_team?: string;
  red_team?: string;
  blue: string[];
  red: string[];
}

export interface AssetsManifest {
  ddragon_version?: string;
  champions: Record<string, string>;
  items: Record<string, string>;
  teams: Record<string, { logo: string; abbr: string; color: string }>;
}

export interface MetaPayload {
  champions: string[];
  roles: string[];
  role_pools: Record<string, string[]>;
  deep_role_pools: Record<string, string[]>;
  presets: PresetMatchup[];
  assets: AssetsManifest;
  calculator_available: boolean;
  engine_mode?: string;
  tier1_leagues?: string[];
  tier1_patches?: string[];
  counts: { champions: number; teams: number; players: number; tier1_games_2026?: number };
}

export interface ProGameCard {
  game_id: string;
  series_id: string;
  game_no: number;
  best_of: number;
  date: string;
  league: string;
  patch: string;
  duration_s: number;
  blue_team: string;
  red_team: string;
  blue_won: boolean;
  blue_champs: string[];
  red_champs: string[];
  team_gd15: number;
  team_gd25: number;
  pregame_blue_wp: number;
  phys_blue_wp: number;
  even35: number;
  par25: number;
  par35: number;
  tags: string[];
}

export interface ProGameDetail {
  game: ProGameCard & {
    blue_players: string[];
    red_players: string[];
    blue_kda: number[][];
    red_kda: number[][];
    blue_dpm: number[];
    red_dpm: number[];
    team_gd10: number;
    team_gd20: number;
    deconf_team_gd15: number;
    deconf_team_gd25: number;
    sf_blue_wp: number;
    even15: number;
    even25: number;
    even40: number;
    par15: number;
    par40: number;
    exp_gd15: number;
    exp_gd25: number;
    blue_obj: Record<string, number>;
    red_obj: Record<string, number>;
    draft_actions: Array<[number, "blue" | "red", "ban" | "pick", string, string]>;
  };
  series_games: Array<{
    game_id: string;
    game_no: number;
    blue_team: string;
    red_team: string;
    blue_won: boolean;
    duration_s: number;
    phys_blue_wp: number;
  }>;
  blue_bans: string[];
  red_bans: string[];
  draft_audit: Array<{
    ply: number;
    seq: number;
    label: string;
    side: "blue" | "red";
    champion: string;
    role: string;
    blue_win_pct: number;
    swing_pp: number;
    regret_pp: number;
    symbol: "!!" | "!" | "✓" | "?!" | "?" | "??";
    verdict: string;
    best_alt: string | null;
    best_alt_blue_wp: number | null;
  }>;
  lanes: Array<{
    role: string;
    blue_champ: string;
    red_champ: string;
    blue_player: string;
    red_player: string;
    blue_kda: number[];
    red_kda: number[];
    blue_dpm: number;
    red_dpm: number;
    phys_gd15: number;
    actual_gd15: number;
    deconf_gd15: number;
    blue_vs_physics: number;
    csd15: number;
    xpd15: number;
    lane_win_pct: number;
  }>;
  physics: {
    blue_win_pct: number;
    even_gold_win_pct: Record<string, number>;
    gold_par: Record<string, number>;
    expected_gold: Record<string, number>;
    par_arbitrage: Record<string, number>;
    unit_skirmishes: Array<{
      unit: string;
      fight_win_pct: number;
      delta_gd15: number;
    }>;
    damage_profiles: {
      blue_phys_pct: number;
      blue_magic_pct: number;
      red_phys_pct: number;
      red_magic_pct: number;
    };
    teamfight_decomp: Record<string, number>;
  };
}

export interface ChampionDirRow {
  champion: string;
  role: string;
  is_primary: boolean;
  archetype: string;
  attack_range: number;
  combat_range: number;
  even15: number;
  even25: number;
  even35: number;
  par35: number;
  meta_tag: string | null;
  n_2026: number;
  bans_2026_t1: number;
  deconf_gd15_26: number | null;
  late_wr_pp_26: number | null;
  late_n_26: number;
  n_all: number;
}

export interface BoardLineMove {
  side: "blue" | "red";
  kind: "pick" | "ban";
  champion: string;
  role: string;
}

export interface BoardEngineLine {
  kind: "pick" | "ban";
  side: "blue" | "red";
  champion: string;
  role: string;
  blue_win_pct: number;
  delta_pp: number;
  par25: number;
  par35: number;
  exp_gd15: number;
  lane_gd15?: number | null;
  pv: BoardLineMove[];
  tags: string[];
}

export interface BoardAnalysis {
  is_complete: boolean;
  side_to_move: "blue" | "red";
  action_kind: "pick" | "ban";
  eval: {
    blue_win_pct: number;
    even25: number;
    even35: number;
    par25: number;
    par35: number;
    exp_gd15: number;
    exp_gd25: number;
  };
  lines: BoardEngineLine[];
  projection: {
    blue: string[];
    red: string[];
    is_projected: boolean;
    even_gold_win_pct: Record<string, number>;
    gold_par: Record<string, number>;
    expected_gold: Record<string, number>;
    par_arbitrage: Record<string, number>;
    lane_1v1: Array<{ role: string; blue: string; red: string; delta_gd15: number; lane_win_pct: number }>;
    unit_skirmishes: Array<{ unit: string; fight_win_pct: number; delta_gd15: number }>;
    damage_profiles: {
      blue_phys_pct: number;
      blue_magic_pct: number;
      red_phys_pct: number;
      red_magic_pct: number;
    };
    teamfight_decomp: Record<string, number>;
  };
}

export interface VisualizerRow {
  champion: string;
  role: string;
  archetype: string;
  meta_tag: string;
  curve_shape: string;
  is_primary: boolean;
  is_frontliner: boolean;
  is_enchanter: boolean;
  role_par_15m: number;
  role_par_25m: number;
  role_par_30m: number;
  role_par_35m: number;
  team_par_25m: number;
  team_par_35m: number;
  even_15m: number;
  even_25m: number;
  even_30m: number;
  even_35m: number;
  scaling_slope: number;
  ideal_role_par_25m: number;
  worst_role_par_25m: number;
  volatility_spread_g: number;
  comp_swing_g: number;
  ideal_spot: string;
  worst_spot: string;
  item_cost: number;
  attack_range: number;
  combat_range: number;
  gold_elasticity: number;
  aoe_cc_sec: number;
  mobility_score: number;
  tank_shred_ratio: number;
  ally_shield_heal_10s: number;
  n_2026: number;
  bans_2026: number;
  n_all: number;
  deconf_wr_26: number | null;
  deconf_wr_all: number | null;
  late_wr_26: number | null;
  late_wr_all: number | null;
  gd15_26: number | null;
  gd15_all: number | null;
}

export interface VisualizerShell {
  id: string;
  label: string;
  short: string;
  comp: string[];
}

export interface VisualizerDataset {
  rows: VisualizerRow[];
  shells: VisualizerShell[];
  archetypes: string[];
  meta_tags: string[];
  roles: string[];
}

export interface VisualizerCurvePt {
  minute: number;
  even_win_pct: number;
  team_par: number;
  role_par: number;
}

export interface VisualizerMatchupRow {
  opponent: string;
  archetype: string;
  n_2026: number;
  wp_15m: number;
  wp_25m: number;
  wp_30m: number;
  role_par_25m: number;
  team_par_25m: number;
  gd15: number;
  tier: "ideal" | "avg" | "tough";
}

export interface VisualizerChampionCard {
  champion: string;
  role: string;
  curve_shape: string;
  kit_profile: any;
  shell: { id: string; label: string; short: string };
  avg_curve: VisualizerCurvePt[];
  ideal_curve: VisualizerCurvePt[];
  trap_curve: VisualizerCurvePt[];
  ideal_spot_label: string;
  trap_spot_label: string;
  best_synergies: Array<{ partner: string; partner_role: string; synergy_pp: number }>;
  worst_synergies: Array<{ partner: string; partner_role: string; synergy_pp: number }>;
  matchups: VisualizerMatchupRow[];
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`${res.status}: ${txt}`);
  }
  return res.json();
}

export interface GameSimWhatIf {
  id: string;
  kind: "solo_kill" | "gold_lead" | "objective" | "teamfight";
  side: "blue" | "red";
  minute: number;
  role?: string;
  kills?: number;
  amount?: number;
  mode?: "delta" | "set";
  roles?: string[];
  role_weights?: Record<string, number>;
  objective?: string;
  label?: string;
  enabled: boolean;
}

export interface GameSimTimelinePoint {
  minute: number;
  gold_expected: number;
  gold_mean: number;
  gold_p10: number;
  gold_p25: number;
  gold_p75: number;
  gold_p90: number;
  gold_par: number;
  win_prob: number;
  win_prob_expected: number;
  win_prob_p25: number;
  win_prob_p75: number;
  role_gold: Record<string, number>;
}

export interface GameSimEvent {
  minute: number;
  clock: string;
  kind: "what_if" | "drake" | "soul" | "grubs" | "tower" | "herald" | "baron" | "elder" | "turning_point" | "victory" | "objective";
  side: "blue" | "red";
  title: string;
  detail: string;
  blue_prob_pct: number | null;
  gold_delta: number;
  win_prob_after: number;
  drakes_after: [number, number];
  forced?: boolean;
}

export interface GameSimObjective {
  key: string;
  label: string;
  minute: number;
  blue_pct: number;
  contest_rate: number;
}

export interface GameSimRun {
  horizon: number;
  summary: {
    projected_victor: "blue" | "red";
    blue_win_pct: number;
    red_win_pct: number;
    expected_duration_m: number;
    expected_duration_clock: string;
    script_end_minute: number;
    turning_point_minute: number | null;
    gold_at_15: number;
    gold_at_25: number;
    gold_at_end: number;
    drakes_blue_avg: number;
    drakes_red_avg: number;
    drake_sequence: Array<"blue" | "red">;
    blue_soul_pct: number;
    red_soul_pct: number;
    barons_blue_avg: number;
    barons_red_avg: number;
    first_baron_blue_pct: number;
    first_tower_blue_pct: number;
    grubs_blue_pct: number;
  };
  timeline: GameSimTimelinePoint[];
  events: GameSimEvent[];
  objectives: GameSimObjective[];
}

export interface GameSimSampledGame {
  winner: "blue" | "red";
  end_minute: number;
  end_clock: string;
  drakes: [number, number];
  barons: [number, number];
  timeline: Array<{
    minute: number;
    gold: number;
    gold_par: number;
    win_prob: number;
    role_gold: Record<string, number>;
  }>;
  events: GameSimEvent[];
}

export interface GameSimResponse {
  blue: string[];
  red: string[];
  seed: number;
  n_rollouts: number;
  what_ifs_applied: GameSimWhatIf[];
  draft_physics: {
    pregame_blue_win_pct: number;
    lane_gd15: Record<string, number>;
    exp_team_gold: Record<string, number>;
    gold_par_25: number;
    gold_par_35: number;
  };
  baseline: GameSimRun;
  scenario: GameSimRun;
  delta: {
    has_what_ifs: boolean;
    blue_win_pp: number;
    duration_m: number;
    gold_at_15: number;
    gold_at_25: number;
    blue_soul_pp: number;
    red_soul_pp: number;
    first_baron_pp: number;
  };
  sampled_game: GameSimSampledGame | null;
}

export const api = {
  meta: () => reqJson<MetaPayload>("/api/meta"),
  validationSummary: () => reqJson<any>("/api/validation/summary"),
  listGames: (params: {
    league?: string;
    patch?: string;
    tag?: string;
    q?: string;
    sort?: string;
    offset?: number;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.league && params.league !== "ALL") qs.set("league", params.league);
    if (params.patch && params.patch !== "ALL") qs.set("patch", params.patch);
    if (params.tag && params.tag !== "ALL") qs.set("tag", params.tag);
    if (params.q) qs.set("q", params.q);
    if (params.sort) qs.set("sort", params.sort);
    if (params.offset) qs.set("offset", String(params.offset));
    if (params.limit) qs.set("limit", String(params.limit));
    return reqJson<{
      total: number;
      offset: number;
      limit: number;
      games: ProGameCard[];
      tag_counts: Record<string, number>;
    }>(`/api/games?${qs.toString()}`);
  },
  gameDetail: (gameId: string) => reqJson<ProGameDetail>(`/api/games/${encodeURIComponent(gameId)}`),
  championsDirectory: (params: { role?: string; tag?: string; q?: string; sort?: string }) => {
    const qs = new URLSearchParams();
    if (params.role && params.role !== "ALL") qs.set("role", params.role);
    if (params.tag && params.tag !== "ALL") qs.set("tag", params.tag);
    if (params.q) qs.set("q", params.q);
    if (params.sort) qs.set("sort", params.sort);
    return reqJson<{ total: number; champions: ChampionDirRow[] }>(`/api/champions?${qs.toString()}`);
  },
  championDossier: (champion: string, role?: string) =>
    reqJson<any>(`/api/champions/${encodeURIComponent(champion)}${role ? `?role=${role}` : ""}`),
  analyzeBoard: (body: {
    blue: Record<string, string>;
    red: Record<string, string>;
    bans: string[];
    fearless_locked?: string[];
    side_to_move?: "blue" | "red";
    action_kind?: "pick" | "ban";
    role_filter?: string | null;
    top_k?: number;
    depth?: number;
  }) =>
    reqJson<BoardAnalysis>("/api/board/analyze", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  visualizerDataset: () => reqJson<VisualizerDataset>("/api/visualizer/dataset"),
  visualizerChampionCard: (body: {
    champion: string;
    role?: string;
    shell_id?: string;
    min_picks?: number;
    exclude?: string[];
    custom_opponents?: string[];
  }) =>
    reqJson<VisualizerChampionCard>("/api/visualizer/champion-card", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  runGameSim: (body: {
    blue: string[];
    red: string[];
    what_ifs: GameSimWhatIf[];
    n_rollouts?: number;
    seed?: number;
    sample_game?: boolean;
  }) =>
    reqJson<GameSimResponse>("/api/simulator/run", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
