import { createContext, useContext, useEffect, useRef, useState } from "react";
import { AssetsManifest } from "./api";

export const AssetsContext = createContext<AssetsManifest>({ champions: {}, items: {}, teams: {} });

export const ROLE_LABEL: Record<string, string> = {
  top: "Top",
  jng: "Jungle",
  jungle: "Jungle",
  mid: "Mid",
  bot: "Bot",
  bottom: "Bot",
  sup: "Support",
  support: "Support",
};

export const UNIT_LABEL: Record<string, string> = {
  top_jng: "Top + Jungle",
  mid_jng: "Mid + Jungle",
  bot_sup: "Bot + Support",
  jng_sup: "Jungle + Support",
  top_jng_mid_trio: "Topside Trio",
  "top+jng+mid": "Topside Trio",
  cross_role: "Cross-Role",
  sup_vs_bot: "Support vs Bot",
  jng_vs_mid: "Jungle vs Mid",
};

export const STRATEGY_LABEL: Record<string, string> = {
  greedy: "Greedy (Single-Game)",
  save_ace: "Save Comfort Aces",
  choke_top: "Pinch Top Pool",
  choke_jng: "Pinch Jungle Pool",
  choke_mid: "Pinch Mid Pool",
  choke_bot: "Pinch Bot Pool",
  choke_sup: "Pinch Support Pool",
};

export const MECHANISM_LABEL: Record<string, string> = {
  top_prio: "Top Lane Priority",
  mid_prio: "Mid Lane Priority",
  bot_prio: "Bot Lane Priority",
  jng_tempo: "Jungle Tempo",
  dragon_prio: "Dragon Control",
  grubs_prio: "Voidgrub Control",
  true_scaling: "Late-Game Scaling",
  early_space: "Early Space Control",
  mid_control: "Mid-Game Map Control",
  late_teamfight: "Late Teamfight Power",
};

export function labelRole(r: string): string {
  return ROLE_LABEL[r.toLowerCase()] ?? r;
}

export function labelUnit(u: string): string {
  return UNIT_LABEL[u] ?? u.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function labelStrategy(s: string): string {
  return STRATEGY_LABEL[s] ?? s;
}

export function labelMechanism(m: string): string {
  return MECHANISM_LABEL[m] ?? m.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatDamageTag(tag: string): string {
  if (!tag) return "Balanced";
  if (tag.includes("3-AP")) return "3-AP Topside (MR Tax)";
  if (tag.includes("4-AD")) return "4-AD Comp (Armor Tax)";
  if (tag.includes("2-AP")) return "Balanced AP/AD (2-AP Topside)";
  if (tag === "BALANCED") return "Balanced Damage";
  return tag
    .toLowerCase()
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .replace(/\bAp\b/g, "AP")
    .replace(/\bAd\b/g, "AD");
}

export function formatThreatRole(raw: string): string {
  const m = raw.match(/^([a-z]+)\(#(\d+)\)$/i);
  if (!m) return raw;
  return `${labelRole(m[1])} #${m[2]}`;
}

export function ChampIcon({
  name,
  size = 24,
  borderColor,
}: {
  name: string;
  size?: number;
  borderColor?: string;
}) {
  const assets = useContext(AssetsContext);
  const [failed, setFailed] = useState(false);
  const src = assets.champions[name];
  const radius = Math.round(size * 0.24);

  if (!src || failed) {
    return (
      <span
        className="icon-fallback"
        style={{
          width: size,
          height: size,
          borderRadius: radius,
          fontSize: Math.max(9, Math.round(size * 0.42)),
          borderColor: borderColor ?? "var(--border-strong)",
        }}
        title={name}
      >
        {name.slice(0, 2).toUpperCase()}
      </span>
    );
  }
  return (
    <img
      src={src}
      alt={name}
      title={name}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      className="champ-icon"
      style={{
        width: size,
        height: size,
        borderRadius: radius,
        borderColor: borderColor ?? "var(--border-strong)",
      }}
    />
  );
}

export function ChampChip({
  name,
  size = 22,
  side,
  onClick,
}: {
  name: string;
  size?: number;
  side?: "blue" | "red";
  onClick?: () => void;
}) {
  const borderColor =
    side === "blue"
      ? "rgba(56, 189, 248, 0.55)"
      : side === "red"
      ? "rgba(251, 113, 133, 0.55)"
      : undefined;
  const textColor = side === "blue" ? "var(--blue)" : side === "red" ? "var(--rose)" : "var(--text)";
  return (
    <span
      className={`entity-inline ${onClick ? "clickable-inline" : ""}`}
      style={{ color: textColor }}
      onClick={onClick}
    >
      <ChampIcon name={name} size={size} borderColor={borderColor} />
      <span>{name}</span>
    </span>
  );
}

export function ChampPair({
  pairStr,
  side,
  size = 18,
  onInspect,
}: {
  pairStr: string;
  side: "blue" | "red";
  size?: number;
  onInspect?: (c: string) => void;
}) {
  const parts = pairStr.split("+").map((s) => s.trim()).filter(Boolean);
  return (
    <span className="pair-inline">
      {parts.map((ch, idx) => (
        <span key={`${ch}-${idx}`} className="pair-inline">
          {idx > 0 && <span className="pair-plus">+</span>}
          <ChampChip name={ch} size={size} side={side} onClick={onInspect ? () => onInspect(ch) : undefined} />
        </span>
      ))}
    </span>
  );
}

export function ItemIcon({ name, size = 22 }: { name: string; size?: number }) {
  const assets = useContext(AssetsContext);
  const [failed, setFailed] = useState(false);
  const src = assets.items[name];
  const radius = Math.round(size * 0.22);

  if (!src || failed) {
    return (
      <span
        className="icon-fallback"
        style={{
          width: size,
          height: size,
          borderRadius: radius,
          fontSize: Math.max(8, Math.round(size * 0.38)),
          borderColor: "rgba(251, 191, 36, 0.45)",
          color: "var(--amber)",
        }}
        title={name}
      >
        {name.slice(0, 2).toUpperCase()}
      </span>
    );
  }
  return (
    <img
      src={src}
      alt={name}
      title={name}
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      className="item-icon"
      style={{ width: size, height: size, borderRadius: radius }}
    />
  );
}

export function ItemChip({
  name,
  rolePrefix,
  size = 20,
}: {
  name: string;
  rolePrefix?: string;
  size?: number;
}) {
  return (
    <span className="entity-inline item-pill">
      {rolePrefix && <span className="item-role-prefix">{labelRole(rolePrefix)}</span>}
      <ItemIcon name={name} size={size} />
      <span>{name}</span>
    </span>
  );
}

export function InfoTip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top: number; below: boolean }>({ left: 12, top: 60, below: false });
  const ref = useRef<HTMLSpanElement>(null);

  const updatePos = () => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const popW = Math.min(244, window.innerWidth - 24);
    const left = Math.max(12, Math.min(window.innerWidth - popW - 12, rect.left + rect.width / 2 - popW / 2));
    const below = rect.top < 110;
    const top = below ? rect.bottom + 8 : rect.top - 8;
    setPos({ left, top, below });
  };

  useEffect(() => {
    if (!open) return;
    updatePos();
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onScrollOrResize = () => updatePos();
    document.addEventListener("mousedown", onDoc);
    window.addEventListener("scroll", onScrollOrResize, true);
    window.addEventListener("resize", onScrollOrResize);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      window.removeEventListener("scroll", onScrollOrResize, true);
      window.removeEventListener("resize", onScrollOrResize);
    };
  }, [open]);

  return (
    <span
      ref={ref}
      className={`info-tip ${open ? "open" : ""}`}
      tabIndex={0}
      role="button"
      aria-label={text}
      aria-expanded={open}
      onMouseEnter={() => {
        updatePos();
        setOpen(true);
      }}
      onMouseLeave={() => setOpen(false)}
      onClick={(e) => {
        e.stopPropagation();
        updatePos();
        setOpen((v) => !v);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          updatePos();
          setOpen((v) => !v);
        } else if (e.key === "Escape") {
          setOpen(false);
        }
      }}
    >
      ?
      {open && (
        <span
          className="info-tip-pop-fixed"
          style={{
            left: pos.left,
            top: pos.top,
            transform: pos.below ? "none" : "translateY(-100%)",
          }}
        >
          {text}
        </span>
      )}
    </span>
  );
}

export function ChampionPicker({
  value,
  champions,
  rolePool,
  disabledMap,
  placeholder = "Select champion…",
  allowClear = false,
  onChange,
}: {
  value: string;
  champions: string[];
  rolePool?: string[];
  disabledMap?: Record<string, string>;
  placeholder?: string;
  allowClear?: boolean;
  onChange: (champ: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const wrapRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    const onDoc = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
        setQ("");
      }
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const ql = q.trim().toLowerCase();
  const roleSet = new Set(rolePool ?? []);
  const ordered = [
    ...(rolePool ?? []).filter((c) => champions.includes(c)),
    ...champions.filter((c) => !roleSet.has(c)),
  ];
  const matches = ql ? ordered.filter((c) => c.toLowerCase().includes(ql)) : ordered;
  const roleMatches = matches.filter((c) => roleSet.has(c));
  const otherMatches = matches.filter((c) => !roleSet.has(c));

  const pick = (ch: string) => {
    onChange(ch);
    setOpen(false);
    setQ("");
  };

  const firstEnabled = matches.find((c) => c === value || !disabledMap?.[c]);

  const renderOpt = (ch: string) => {
    const reason = ch !== value ? disabledMap?.[ch] : undefined;
    const isSel = ch === value;
    return (
      <button
        key={ch}
        type="button"
        disabled={Boolean(reason)}
        className={`champ-picker-opt ${isSel ? "selected" : ""} ${reason ? "disabled" : ""}`}
        onClick={() => !reason && pick(ch)}
      >
        <span className="entity-inline" style={{ gap: 6 }}>
          <ChampIcon name={ch} size={18} />
          <span>{ch}</span>
        </span>
        {reason && <span className="champ-picker-reason">{reason}</span>}
      </button>
    );
  };

  return (
    <div className="champ-picker" ref={wrapRef}>
      <button
        type="button"
        className="champ-picker-btn"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        title={value || placeholder}
      >
        <span className="champ-picker-label">{value || placeholder}</span>
        <span className="champ-picker-caret">▾</span>
      </button>
      {open && (
        <div className="champ-picker-menu">
          <input
            ref={inputRef}
            type="text"
            className="champ-picker-search"
            placeholder="Type champion…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && firstEnabled) {
                e.preventDefault();
                pick(firstEnabled);
              } else if (e.key === "Escape") {
                setOpen(false);
                setQ("");
              }
            }}
          />
          <div className="champ-picker-list">
            {allowClear && value && (
              <button
                type="button"
                className="champ-picker-opt"
                style={{ color: "var(--text-muted)" }}
                onClick={() => pick("")}
              >
                — Open slot —
              </button>
            )}
            {roleMatches.length > 0 && (
              <>
                <div className="champ-picker-sec">Role Pool</div>
                {roleMatches.slice(0, 40).map(renderOpt)}
              </>
            )}
            {otherMatches.length > 0 && (
              <>
                {roleMatches.length > 0 && <div className="champ-picker-sec">All Champions</div>}
                {otherMatches.slice(0, ql ? 40 : 60).map(renderOpt)}
              </>
            )}
            {matches.length === 0 && (
              <div style={{ padding: "8px 10px", fontSize: 11.5, color: "var(--text-dim)" }}>No match</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function GradePill({
  grade,
  delta,
  title,
}: {
  grade: string;
  delta: number;
  title?: string;
}) {
  const cls =
    grade === "S"
      ? "grade-s"
      : grade === "A"
      ? "grade-a"
      : grade === "B"
      ? "grade-b"
      : grade === "C"
      ? "grade-c"
      : "grade-d";
  return (
    <span className={`grade-pill ${cls}`} title={title}>
      <strong>{grade}</strong>
      <span>{delta >= 0 ? "+" : ""}{delta.toFixed(1)}</span>
    </span>
  );
}

export function TeamBadge({
  name,
  league,
  size = 22,
}: {
  name: string;
  league?: string;
  size?: number;
}) {
  const assets = useContext(AssetsContext);
  const [failed, setFailed] = useState(false);
  const info = assets.teams[name];
  const abbr =
    info?.abbr ??
    name
      .split(/\s+/)
      .map((w) => w[0])
      .join("")
      .slice(0, 3)
      .toUpperCase();

  return (
    <span className="entity-inline">
      {info?.logo && !failed ? (
        <span className="team-logo-wrap" style={{ width: size, height: size }}>
          <img
            src={info.logo}
            alt={name}
            title={name}
            loading="lazy"
            onError={() => setFailed(true)}
            style={{ width: size - 4, height: size - 4, objectFit: "contain" }}
          />
        </span>
      ) : (
        <span
          className="team-monogram"
          style={{
            width: size,
            height: size,
            borderColor: info?.color ?? "var(--border-strong)",
            fontSize: Math.max(8, Math.round(size * 0.36)),
          }}
        >
          {abbr}
        </span>
      )}
      <span style={{ fontWeight: 600 }}>{name}</span>
      {league && (
        <span className="mono" style={{ fontSize: 10, color: "var(--text-dim)" }}>
          {league}
        </span>
      )}
    </span>
  );
}
