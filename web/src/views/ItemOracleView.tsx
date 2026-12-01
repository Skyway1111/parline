import { useEffect, useState } from "react";
import { api, MetaPayload } from "../api";
import { ChampIcon, InfoTip, ItemIcon, labelRole } from "../ui";

const ROLE_CANDIDATES: Record<string, string[]> = {
  top: ["Death's Dance", "Sterak's Gage", "Black Cleaver", "Sundered Sky", "Spear of Shojin", "Maw of Malmortius", "Randuin's Omen"],
  jungle: ["Locket of the Iron Solari", "Staff of Flowing Water", "Moonstone Renewer", "Ardent Censer", "Black Cleaver", "Sterak's Gage", "Death's Dance"],
  mid: ["Cryptbloom", "Void Staff", "Rabadon's Deathcap", "Shadowflame", "Morellonomicon", "Liandry's Torment"],
  bottom: ["Lord Dominik's Regards", "Mortal Reminder", "Infinity Edge", "Rapid Firecannon", "Phantom Dancer", "Bloodthirster"],
  support: ["Locket of the Iron Solari", "Abyssal Mask", "Redemption", "Ardent Censer", "Moonstone Renewer", "Frozen Heart", "Randuin's Omen"],
};

interface OraclePreset {
  id: string;
  label: string;
  subjectIndex: number;
  candidates: string[];
  allies: Array<{ champion: string; level: number; role: string; items: string[]; boots: string }>;
  enemies: Array<{ champion: string; level: number; role: string; items: string[]; boots: string }>;
}

const ORACLE_PRESETS: OraclePreset[] = [
  {
    id: "ivern_2nd",
    label: "Ivern 2nd Item (Jungle Enchanter Economy)",
    subjectIndex: 1,
    candidates: ["Locket of the Iron Solari", "Staff of Flowing Water", "Moonstone Renewer", "Ardent Censer", "Imperial Mandate", "Dawncore"],
    allies: [
      { champion: "Rumble", level: 12, role: "top", items: ["Liandry's Torment"], boots: "Sorcerer's Shoes" },
      { champion: "Ivern", level: 11, role: "jungle", items: ["Redemption"], boots: "Ionian Boots of Lucidity" },
      { champion: "Smolder", level: 12, role: "mid", items: ["Essence Reaver"], boots: "Ionian Boots of Lucidity" },
      { champion: "Jinx", level: 11, role: "bottom", items: ["Kraken Slayer"], boots: "Berserker's Greaves" },
      { champion: "Leona", level: 9, role: "support", items: ["Knight's Vow"], boots: "Plated Steelcaps" },
    ],
    enemies: [
      { champion: "Camille", level: 12, role: "top", items: ["Trinity Force"], boots: "Plated Steelcaps" },
      { champion: "Lee Sin", level: 11, role: "jungle", items: ["Sundered Sky"], boots: "Plated Steelcaps" },
      { champion: "Ryze", level: 12, role: "mid", items: ["Rod of Ages"], boots: "Sorcerer's Shoes" },
      { champion: "Ashe", level: 11, role: "bottom", items: ["Kraken Slayer"], boots: "Berserker's Greaves" },
      { champion: "Thresh", level: 9, role: "support", items: ["Locket of the Iron Solari"], boots: "Plated Steelcaps" },
    ],
  },
  {
    id: "adc_3rd_tanks",
    label: "Jinx 3rd Item vs Double-Tank Armor Wall",
    subjectIndex: 3,
    candidates: ["Lord Dominik's Regards", "Mortal Reminder", "Infinity Edge", "Rapid Firecannon", "Phantom Dancer", "Bloodthirster"],
    allies: [
      { champion: "Gnar", level: 14, role: "top", items: ["Trinity Force", "Black Cleaver"], boots: "Plated Steelcaps" },
      { champion: "Xin Zhao", level: 13, role: "jungle", items: ["Sundered Sky", "Sterak's Gage"], boots: "Plated Steelcaps" },
      { champion: "Orianna", level: 14, role: "mid", items: ["Blackfire Torch", "Shadowflame"], boots: "Sorcerer's Shoes" },
      { champion: "Jinx", level: 13, role: "bottom", items: ["Kraken Slayer", "Runaan's Hurricane"], boots: "Berserker's Greaves" },
      { champion: "Lulu", level: 11, role: "support", items: ["Ardent Censer", "Moonstone Renewer"], boots: "Ionian Boots of Lucidity" },
    ],
    enemies: [
      { champion: "Ornn", level: 14, role: "top", items: ["Sunfire Aegis", "Thornmail", "Randuin's Omen"], boots: "Plated Steelcaps" },
      { champion: "Maokai", level: 13, role: "jungle", items: ["Sunfire Aegis", "Frozen Heart"], boots: "Plated Steelcaps" },
      { champion: "Azir", level: 14, role: "mid", items: ["Nashor's Tooth", "Shadowflame"], boots: "Sorcerer's Shoes" },
      { champion: "Kai'Sa", level: 13, role: "bottom", items: ["Kraken Slayer", "Guinsoo's Rageblade"], boots: "Berserker's Greaves" },
      { champion: "Rell", level: 11, role: "support", items: ["Locket of the Iron Solari", "Thornmail"], boots: "Plated Steelcaps" },
    ],
  },
  {
    id: "bruiser_3rd",
    label: "Ambessa 3rd Item (DD vs Sterak's vs Black Cleaver)",
    subjectIndex: 0,
    candidates: ["Death's Dance", "Sterak's Gage", "Black Cleaver", "Spear of Shojin", "Maw of Malmortius", "Randuin's Omen"],
    allies: [
      { champion: "Ambessa", level: 14, role: "top", items: ["Eclipse", "Sundered Sky"], boots: "Plated Steelcaps" },
      { champion: "Vi", level: 13, role: "jungle", items: ["Sundered Sky", "Black Cleaver"], boots: "Plated Steelcaps" },
      { champion: "Viktor", level: 14, role: "mid", items: ["Blackfire Torch", "Shadowflame"], boots: "Sorcerer's Shoes" },
      { champion: "Xayah", level: 13, role: "bottom", items: ["Essence Reaver", "Navori Flickerblade"], boots: "Berserker's Greaves" },
      { champion: "Rakan", level: 11, role: "support", items: ["Locket of the Iron Solari"], boots: "Plated Steelcaps" },
    ],
    enemies: [
      { champion: "K'Sante", level: 14, role: "top", items: ["Iceborn Gauntlet", "Jak'Sho, The Protean"], boots: "Plated Steelcaps" },
      { champion: "Xin Zhao", level: 13, role: "jungle", items: ["Sundered Sky", "Sterak's Gage"], boots: "Plated Steelcaps" },
      { champion: "Orianna", level: 14, role: "mid", items: ["Blackfire Torch", "Rabadon's Deathcap"], boots: "Sorcerer's Shoes" },
      { champion: "Caitlyn", level: 13, role: "bottom", items: ["The Collector", "Infinity Edge"], boots: "Berserker's Greaves" },
      { champion: "Nautilus", level: 11, role: "support", items: ["Locket of the Iron Solari"], boots: "Plated Steelcaps" },
    ],
  },
  {
    id: "mage_3rd",
    label: "Orianna 3rd Item (Cryptbloom vs Void Staff vs Deathcap)",
    subjectIndex: 2,
    candidates: ["Cryptbloom", "Void Staff", "Rabadon's Deathcap", "Shadowflame", "Morellonomicon", "Liandry's Torment"],
    allies: [
      { champion: "Gnar", level: 14, role: "top", items: ["Trinity Force", "Black Cleaver"], boots: "Plated Steelcaps" },
      { champion: "Nocturne", level: 13, role: "jungle", items: ["Stridebreaker", "Experimental Hexplate"], boots: "Plated Steelcaps" },
      { champion: "Orianna", level: 14, role: "mid", items: ["Blackfire Torch", "Horizon Focus"], boots: "Sorcerer's Shoes" },
      { champion: "Jinx", level: 13, role: "bottom", items: ["Kraken Slayer", "Runaan's Hurricane"], boots: "Berserker's Greaves" },
      { champion: "Nautilus", level: 11, role: "support", items: ["Locket of the Iron Solari"], boots: "Plated Steelcaps" },
    ],
    enemies: [
      { champion: "Sion", level: 14, role: "top", items: ["Sunfire Aegis", "Kaenic Rookern"], boots: "Mercury's Treads" },
      { champion: "Skarner", level: 13, role: "jungle", items: ["Heartsteel", "Abyssal Mask"], boots: "Mercury's Treads" },
      { champion: "Azir", level: 14, role: "mid", items: ["Nashor's Tooth", "Shadowflame"], boots: "Sorcerer's Shoes" },
      { champion: "Kai'Sa", level: 13, role: "bottom", items: ["Kraken Slayer", "Guinsoo's Rageblade"], boots: "Berserker's Greaves" },
      { champion: "Rell", level: 11, role: "support", items: ["Locket of the Iron Solari"], boots: "Mercury's Treads" },
    ],
  },
];

const ROLE_STARTERS: Array<{ role: string; level: number; items: string[]; boots: string }> = [
  { role: "top", level: 13, items: ["Black Cleaver"], boots: "Plated Steelcaps" },
  { role: "jungle", level: 12, items: ["Sundered Sky"], boots: "Plated Steelcaps" },
  { role: "mid", level: 13, items: ["Blackfire Torch"], boots: "Sorcerer's Shoes" },
  { role: "bottom", level: 12, items: ["Kraken Slayer"], boots: "Berserker's Greaves" },
  { role: "support", level: 10, items: ["Locket of the Iron Solari"], boots: "Plated Steelcaps" },
];

function buildDraftPreset(blue: string[], red: string[]): OraclePreset {
  const mk = (champs: string[]) =>
    champs.map((ch, idx) => ({
      champion: ch,
      level: ROLE_STARTERS[idx].level,
      role: ROLE_STARTERS[idx].role,
      items: [...ROLE_STARTERS[idx].items],
      boots: ROLE_STARTERS[idx].boots,
    }));
  const allies = mk(blue);
  const sub = allies[3]; // default to Bot Carry 2nd item
  return {
    id: "draft_lab_current",
    label: `Current Draft (${blue[0]}/${blue[1]} vs ${red[0]}/${red[1]})`,
    subjectIndex: 3,
    candidates: ROLE_CANDIDATES[sub.role].filter((c) => !sub.items.includes(c)).slice(0, 6),
    allies,
    enemies: mk(red),
  };
}

export function ItemOracleView({
  meta,
  customDraft,
}: {
  meta: MetaPayload;
  customDraft?: { blue: string[]; red: string[] } | null;
}) {
  const initialPreset = customDraft ? buildDraftPreset(customDraft.blue, customDraft.red) : ORACLE_PRESETS[0];
  const [preset, setPreset] = useState<OraclePreset>(initialPreset);
  const [subjectIdx, setSubjectIdx] = useState<number>(initialPreset.subjectIndex);
  const [candidates, setCandidates] = useState<string[]>(initialPreset.candidates);
  const [ranked, setRanked] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!customDraft) return;
    const p = buildDraftPreset(customDraft.blue, customDraft.red);
    setPreset(p);
    setSubjectIdx(p.subjectIndex);
    setCandidates(p.candidates);
  }, [customDraft]);

  const runOracle = async (p: OraclePreset, sIdx: number, cands: string[]) => {
    if (!meta.calculator_available) return;
    setBusy(true);
    setErr(null);
    const owned = new Set(p.allies[sIdx]?.items ?? []);
    const cleanCands = cands.filter((c) => !owned.has(c));
    try {
      const res = await api.itemOracle({
        allies: p.allies,
        enemies: p.enemies,
        subject_index: sIdx,
        candidates: cleanCands,
      });
      setRanked(res.ranked_items);
    } catch (e) {
      setRanked([]);
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    runOracle(preset, subjectIdx, candidates);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preset, subjectIdx, candidates]);

  const selectPreset = (p: OraclePreset) => {
    const owned = new Set(p.allies[p.subjectIndex]?.items ?? []);
    setPreset(p);
    setSubjectIdx(p.subjectIndex);
    setCandidates(p.candidates.filter((c) => !owned.has(c)));
  };

  const selectSubject = (idx: number) => {
    const member = preset.allies[idx];
    const nextCands =
      idx === preset.subjectIndex
        ? preset.candidates
        : (ROLE_CANDIDATES[member.role] ?? preset.candidates).filter((c) => !member.items.includes(c));
    setSubjectIdx(idx);
    setCandidates(nextCands.slice(0, 6));
  };

  const subject = preset.allies[subjectIdx];
  const maxVal = Math.max(100, ...ranked.map((r) => Math.max(0, r.value_per_2500g)));
  const bestItem = ranked[0];
  const worstItem = ranked[ranked.length - 1];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">10-Champion Item Oracle</h1>
          <p className="page-desc">
            Zero-shot combat-physics valuation pricing self DPS, ally buffs (Ardent/Staff), shred/amp (Cleaver/Abyssal), anti-heal, Cryptbloom nova, and DD/Sterak's/Randuin's survival.
          </p>
        </div>
      </div>

      {!meta.calculator_available && (
        <div className="card" style={{ borderColor: "var(--amber)" }}>
          <strong className="warn">Combat calculator offline:</strong> Set <code>PARLINE_CALC_SRC</code> to enable live 10-champion item physics.
        </div>
      )}

      <div className="chip-row">
        {customDraft && (
          <button
            className={`chip ${preset.id === "draft_lab_current" ? "active" : ""}`}
            onClick={() => selectPreset(buildDraftPreset(customDraft.blue, customDraft.red))}
          >
            From Draft Lab ({customDraft.blue[0]}/{customDraft.blue[1]} vs {customDraft.red[0]}/{customDraft.red[1]})
          </button>
        )}
        {ORACLE_PRESETS.map((p) => (
          <button
            key={p.id}
            className={`chip ${preset.id === p.id ? "active" : ""}`}
            onClick={() => selectPreset(p)}
          >
            {p.label}
          </button>
        ))}
      </div>

      {/* 10-Champ Context Strip */}
      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span style={{ color: "var(--blue)" }}>Allies (Click any player to evaluate)</span>
            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>Active: {subject.champion}</span>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 8 }}>
            {preset.allies.map((a, idx) => (
              <div
                key={a.champion}
                onClick={() => selectSubject(idx)}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "6px 10px",
                  borderRadius: 7,
                  cursor: "pointer",
                  background: idx === subjectIdx ? "var(--teal-soft)" : "var(--bg-elev)",
                  border: idx === subjectIdx ? "1px solid rgba(45,212,191,0.45)" : "1px solid var(--border)",
                  fontSize: 12,
                }}
              >
                <span className="entity-inline">
                  <ChampIcon name={a.champion} size={24} borderColor={idx === subjectIdx ? "var(--teal)" : "rgba(56,189,248,0.45)"} />
                  <strong className={idx === subjectIdx ? "pos" : ""}>{a.champion}</strong>
                  <span className="mono" style={{ color: "var(--text-dim)", fontSize: 11 }}>Lv {a.level}</span>
                </span>
                <span className="pair-inline">
                  {a.items.map((it) => <ItemIcon key={it} name={it} size={22} />)}
                  <ItemIcon name={a.boots} size={20} />
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-title" style={{ color: "var(--rose)" }}>Enemies</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 8 }}>
            {preset.enemies.map((e) => (
              <div
                key={e.champion}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "6px 10px",
                  borderRadius: 7,
                  background: "var(--bg-elev)",
                  border: "1px solid var(--border)",
                  fontSize: 12,
                }}
              >
                <span className="entity-inline">
                  <ChampIcon name={e.champion} size={24} borderColor="rgba(251,113,133,0.45)" />
                  <strong>{e.champion}</strong>
                  <span className="mono" style={{ color: "var(--text-dim)", fontSize: 11 }}>Lv {e.level}</span>
                </span>
                <span className="pair-inline">
                  {e.items.map((it) => <ItemIcon key={it} name={it} size={22} />)}
                  <ItemIcon name={e.boots} size={20} />
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {err && <div className="card neg">{err}</div>}
      {busy && <div className="loading">Running 10-champion coupled fight simulations…</div>}

      {!busy && ranked.length > 0 && (
        <div className="card">
          <div className="card-title">
            <span className="entity-inline">
              <ChampIcon name={subject.champion} size={22} />
              Best Next Item for {subject.champion} ({labelRole(subject.role)})
              <InfoTip text="Simulates a full 10-second 5v5 fight against the exact enemy armor/MR/HP and prices self DPS, ally buffs, armor/MR shred, anti-heal, and survival passives per 2,500g spent." />
            </span>
            {bestItem && worstItem && (
              <span className="mono pos" style={{ fontSize: 11.5 }}>
                #1 {bestItem.item} beats worst buy by +{(bestItem.delta_w_pp - worstItem.delta_w_pp).toFixed(2)}pp
              </span>
            )}
          </div>
          <div className="table-wrap" style={{ marginTop: 10 }}>
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Item</th>
                  <th>Gold</th>
                  <th>ΔW</th>
                  <th>Val / 2500g</th>
                  <th style={{ width: 220 }}>Attribution Breakdown</th>
                  <th>Mechanism Notes</th>
                </tr>
              </thead>
              <tbody>
                {ranked.map((r, i) => {
                  const tot = Math.max(1, r.self_dmg + r.ally_buff_dmg + r.shred_amp_dmg + r.antiheal_value + r.team_ehp_value);
                  const wSelf = (Math.max(0, r.self_dmg) / tot) * 100;
                  const wBuff = (Math.max(0, r.ally_buff_dmg + r.shred_amp_dmg) / tot) * 100;
                  const wEhp = (Math.max(0, r.team_ehp_value + r.antiheal_value) / tot) * 100;
                  return (
                    <tr key={r.item}>
                      <td className="mono" style={{ color: i === 0 ? "var(--teal)" : "var(--text-dim)" }}>#{i + 1}</td>
                      <td style={{ fontWeight: 600, color: i === 0 ? "var(--teal)" : "var(--text)" }}>
                        <span className="entity-inline">
                          <ItemIcon name={r.item} size={24} />
                          <span>{r.item}</span>
                        </span>
                      </td>
                      <td className="mono" style={{ color: "var(--text-muted)" }}>{r.gold}g</td>
                      <td className={`mono ${r.delta_w_pp >= 0 ? "pos" : "neg"}`} style={{ fontWeight: 700 }}>
                        {r.delta_w_pp >= 0 ? "+" : ""}{r.delta_w_pp.toFixed(2)}pp
                      </td>
                      <td className="mono">{Math.round(r.value_per_2500g)}</td>
                      <td>
                        <div className="bar-track" style={{ width: `${Math.min(100, (r.value_per_2500g / maxVal) * 100)}%` }}>
                          <div style={{ width: `${wSelf}%`, background: "var(--blue)" }} title={`Self DPS: ${Math.round(r.self_dmg)}`} />
                          <div style={{ width: `${wBuff}%`, background: "var(--amber)" }} title={`Ally Buff / Shred: ${Math.round(r.ally_buff_dmg + r.shred_amp_dmg)}`} />
                          <div style={{ width: `${wEhp}%`, background: "var(--teal)" }} title={`Team EHP / Anti-Heal: ${Math.round(r.team_ehp_value + r.antiheal_value)}`} />
                        </div>
                      </td>
                      <td style={{ fontSize: 11.5, color: "var(--text-muted)", whiteSpace: "normal", maxWidth: 280 }}>
                        {(r.notes || []).join(" · ") || "Raw combat stat upgrade"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div style={{ display: "flex", gap: 16, fontSize: 11.5, color: "var(--text-muted)", marginTop: 10 }}>
            <span><span style={{ color: "var(--blue)" }}>■</span> Self DPS</span>
            <span><span className="warn">■</span> Ally Buff &amp; Armor/MR Shred</span>
            <span><span className="pos">■</span> Team EHP / Shields / Heals / Anti-Heal</span>
          </div>
        </div>
      )}
    </>
  );
}
