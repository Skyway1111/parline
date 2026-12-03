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
};
