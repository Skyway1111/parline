import { createContext, useContext, useState } from "react";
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
  return (
    <span className="info-tip" tabIndex={0} aria-label={text}>
      ?
      <span className="info-tip-pop">{text}</span>
    </span>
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
