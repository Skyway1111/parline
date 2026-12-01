import { useEffect, useRef, useState } from "react";
import { api, MetaPayload } from "./api";
import { AssetsContext } from "./ui";
import { DraftLabView } from "./views/DraftLabView";
import { FearlessView } from "./views/FearlessView";
import { ChampionView } from "./views/ChampionView";
import { ItemOracleView } from "./views/ItemOracleView";
import { TeamDnaView } from "./views/TeamDnaView";

type TabId = "draft" | "fearless" | "champions" | "items" | "teams";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "draft", label: "Draft & Par Lab" },
  { id: "fearless", label: "Fearless Bo5" },
  { id: "champions", label: "Champion Atlas" },
  { id: "items", label: "Item Oracle" },
  { id: "teams", label: "Team DNA & POE" },
];

export interface DraftOracleHandoff {
  blue: Array<{ champion: string; level: number; role: string; items: string[]; boots: string }>;
  red: Array<{ champion: string; level: number; role: string; items: string[]; boots: string }>;
}

export function App() {
  const [tab, setTab] = useState<TabId>("draft");
  const [visited, setVisited] = useState<Set<TabId>>(() => new Set(["draft"]));
  const [meta, setMeta] = useState<MetaPayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [focusedChamp, setFocusedChamp] = useState<{ champion: string; role?: string }>({ champion: "Ivern" });
  const [oracleDraft, setOracleDraft] = useState<DraftOracleHandoff | null>(null);
  const navRef = useRef<HTMLElement>(null);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setErr(String(e)));
  }, []);

  useEffect(() => {
    const activeBtn = navRef.current?.querySelector(".nav-tab.active") as HTMLElement | null;
    activeBtn?.scrollIntoView({ behavior: "smooth", inline: "nearest", block: "nearest" });
  }, [tab]);

  const switchTab = (next: TabId) => {
    setVisited((prev) => {
      if (prev.has(next)) return prev;
      const n = new Set(prev);
      n.add(next);
      return n;
    });
    setTab(next);
  };

  const openChampion = (champ: string, role?: string) => {
    setFocusedChamp({ champion: champ, role });
    switchTab("champions");
  };

  const openItemsForDraft = (loadouts: DraftOracleHandoff) => {
    setOracleDraft({
      blue: loadouts.blue.map((m) => ({ ...m, items: [...m.items] })),
      red: loadouts.red.map((m) => ({ ...m, items: [...m.items] })),
    });
    switchTab("items");
  };

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">PL</span>
          <span>Parline</span>
        </div>

        <nav className="nav-tabs" ref={navRef} aria-label="Primary sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`nav-tab ${tab === t.id ? "active" : ""}`}
              onClick={() => switchTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="status-pill">
          <span className={`status-dot ${meta?.calculator_available ? "" : "warn"}`} />
          {meta
            ? `${meta.counts.champions} champs · ${meta.counts.teams} teams · ${
                meta.calculator_available ? "Physics Live" : "Static Mode"
              }`
            : "Loading…"}
        </div>
      </header>

      <AssetsContext.Provider value={meta?.assets ?? { champions: {}, items: {}, teams: {} }}>
      <main className="page">
        {err && (
          <div className="card" style={{ borderColor: "var(--rose)" }}>
            <strong className="neg">Backend unreachable:</strong> {err}
          </div>
        )}
        {!meta && !err && <div className="loading">Booting analytical engines…</div>}
        {meta && visited.has("draft") && (
          <div style={{ display: tab === "draft" ? "contents" : "none" }}>
            <DraftLabView meta={meta} onInspectChampion={openChampion} onOpenItemOracle={openItemsForDraft} />
          </div>
        )}
        {meta && visited.has("fearless") && (
          <div style={{ display: tab === "fearless" ? "contents" : "none" }}>
            <FearlessView meta={meta} />
          </div>
        )}
        {meta && visited.has("champions") && (
          <div style={{ display: tab === "champions" ? "contents" : "none" }}>
            <ChampionView
              meta={meta}
              initialChampion={focusedChamp.champion}
              initialRole={focusedChamp.role}
              onSelectChampion={(c, r) => setFocusedChamp({ champion: c, role: r })}
            />
          </div>
        )}
        {meta && visited.has("items") && (
          <div style={{ display: tab === "items" ? "contents" : "none" }}>
            <ItemOracleView meta={meta} customDraft={oracleDraft} />
          </div>
        )}
        {meta && visited.has("teams") && (
          <div style={{ display: tab === "teams" ? "contents" : "none" }}>
            <TeamDnaView />
          </div>
        )}
      </main>
      </AssetsContext.Provider>
    </>
  );
}
