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
  counts: { champions: number; teams: number; players: number };
}

export interface PickGrade {
  side: "blue" | "red";
  role: string;
  champion: string;
  grade: "S" | "A" | "B" | "C" | "D";
  verdict: string;
  delta_vs_avg_pp: number;
  best_alt: string | null;
  best_alt_gain_pp: number;
}

export interface DraftAnalysis {
  blue: string[];
  red: string[];
  summary: {
    blue_win_pct: number;
    closed_loop_blue_win_pct: number;
    par_25m_gold: number;
    par_arbitrage_25m: number;
    par_tax_g_per_min: number;
    blue_deficit_tolerance_25m: number;
    even_gold_win_15m: number;
    even_gold_win_40m: number;
    expected_gd_15m: number;
    expected_gd_25m: number;
  };
  story: {
    headline: string;
    plain_summary?: string;
    favored_side: "Blue" | "Red";
    favored_win_pct: number;
    par_short: string;
    par_plain: string;
    scaler_label: string;
    scaler_detail: string;
    best_pick: PickGrade;
    worst_pick: PickGrade;
    odds_drivers: {
      gold_vs_par_pp: number;
      lane_matchups_pp: number;
      synergy_pp: number;
      items_pp: number;
    };
  };
  pick_grades: PickGrade[];
  scaling_curve: {
    even_gold_win_pct: Record<string, number>;
    gold_par: Record<string, number>;
    expected_gold: Record<string, number>;
    par_arbitrage: Record<string, number>;
    par_tax_g_per_min: number;
    per_role_par_25m: Record<string, number>;
    interaction_par_25m: number;
    meta_shift_par_25m: number;
  };
  lane_counters: Array<{
    role: string;
    blue: string;
    red: string;
    delta_gd15: number;
    delta_win_pp: number;
    weighted_win_pp?: number;
    role_weight?: number;
    phys_gd15: number;
    emp_gd15: number;
    n_games: number;
  }>;
  synergy_rows?: Array<{
    unit: string;
    kind: "duo" | "trio" | "cross";
    blue_champs: string[];
    red_champs: string[];
    detail?: string;
    delta_gd15: number;
    raw_win_pp: number;
    weighted_win_pp: number;
    n_blue: number | null;
    n_red: number | null;
  }>;
  default_loadouts?: {
    blue: Array<{ champion: string; level: number; role: string; items: string[]; boots: string }>;
    red: Array<{ champion: string; level: number; role: string; items: string[]; boots: string }>;
  };
  synergy: {
    blue_damage_profile: {
      topside_ap_carries: number;
      four_carry_ad_count: number;
      topside_magic_share_pct: number;
      damage_profile_tag: string;
    };
    red_damage_profile: {
      topside_ap_carries: number;
      four_carry_ad_count: number;
      topside_magic_share_pct: number;
      damage_profile_tag: string;
    };
    structural_gd15_by_group: Record<string, number>;
    structural_win_pp_by_group: Record<string, number>;
    empirical_ally_duos: Record<string, {
      blue_pair: string;
      red_pair: string;
      delta_gd15: number;
      delta_obj: number;
      delta_win_pp: number;
      n_blue: number;
      n_red: number;
    }>;
    empirical_cross_counters: Record<string, {
      blue_match: string;
      red_match: string;
      delta_gd15: number;
      delta_win_pp: number;
    }>;
    total_synergy_gd15: number;
    total_synergy_grubs: number;
    total_synergy_win_pp: number;
  };
  item_synergy: null | {
    net_item_unlock_pp?: number;
    blue?: Record<string, any>;
    red?: Record<string, any>;
    error?: string;
  };
  item_spike_clocks: null | {
    even_item_curve?: Record<string, { blue_fight_win_pct: number; blue_dps_ratio_pct: number }>;
    asymmetric_spike_windows?: Record<string, { blue_fight_win_pct: number; blue_dps_ratio_pct: number }>;
    error?: string;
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
  analyzeDraft: (blue: string[], red: string[]) =>
    reqJson<DraftAnalysis>("/api/draft/analyze", {
      method: "POST",
      body: JSON.stringify({ blue, red, include_item_clocks: true, include_item_synergy: true }),
    }),
  copilotPick: (body: Record<string, unknown>) =>
    reqJson<{ recommendations: any[]; deep_bag_active: boolean }>("/api/copilot/pick", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  copilotBans: (body: Record<string, unknown>) =>
    reqJson<{ bans: any[] }>("/api/copilot/bans", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  fearlessAttrition: () => reqJson<any>("/api/fearless/attrition"),
  fearlessSolve: (body: { team_a_name: string; team_b_name: string; team_a_elo_logit: number; n_rollouts: number }) =>
    reqJson<any>("/api/fearless/solve", { method: "POST", body: JSON.stringify(body) }),
  championDossier: (champion: string, role?: string) =>
    reqJson<any>(`/api/champions/${encodeURIComponent(champion)}${role ? `?role=${role}` : ""}`),
  itemOracle: (body: Record<string, unknown>) =>
    reqJson<{ subject: any; ranked_items: any[] }>("/api/items/oracle", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  teamsDna: (league = "TIER1", minGames = 15) =>
    reqJson<{ leagues: string[]; teams: any[]; total: number }>(
      `/api/teams/dna?league=${encodeURIComponent(league)}&min_games=${minGames}`
    ),
  playersPoe: (role = "ALL", league = "TIER1", sortBy = "poe_gd15", order = "desc", minGames = 20) =>
    reqJson<{ players: any[]; total: number }>(
      `/api/players/poe?role=${encodeURIComponent(role)}&league=${encodeURIComponent(league)}&sort_by=${encodeURIComponent(sortBy)}&order=${encodeURIComponent(order)}&min_games=${minGames}`
    ),
};
