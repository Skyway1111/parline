/** Browser-native 2x Retina PNG, Clipboard PNG & CSV export for standalone Parline SVG graphics. */

const DATA_URI_CACHE = new Map<string, string>();
let ARCHIVO_CSS_PROMISE: Promise<string> | null = null;

export function proxiedAssetUrl(rawUrl: string | undefined): string {
  if (!rawUrl) return "";
  if (rawUrl.startsWith("https://ddragon.leagueoflegends.com/")) {
    return `/api/visualizer/proxy-image?url=${encodeURIComponent(rawUrl)}`;
  }
  return rawUrl;
}

async function urlToDataUri(url: string): Promise<string> {
  if (!url || url.startsWith("data:")) return url;
  const cached = DATA_URI_CACHE.get(url);
  if (cached) return cached;
  try {
    const res = await fetch(url);
    if (!res.ok) return url;
    const blob = await res.blob();
    const dataUri = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
    DATA_URI_CACHE.set(url, dataUri);
    return dataUri;
  } catch {
    return url;
  }
}

async function getEmbeddedFontCss(): Promise<string> {
  if (ARCHIVO_CSS_PROMISE) return ARCHIVO_CSS_PROMISE;
  ARCHIVO_CSS_PROMISE = (async () => {
    try {
      for (const sheet of Array.from(document.styleSheets)) {
        let rules: CSSRuleList;
        try {
          rules = sheet.cssRules;
        } catch {
          continue;
        }
        for (const rule of Array.from(rules)) {
          if (rule instanceof CSSFontFaceRule) {
            const fam = rule.style.getPropertyValue("font-family");
            const src = rule.style.getPropertyValue("src");
            if (fam.toLowerCase().includes("archivo") && src.includes("latin") && !src.includes("latin-ext")) {
              const m = src.match(/url\(["']?([^"')]+)["']?\)/);
              if (m && m[1]) {
                const fontUri = await urlToDataUri(m[1]);
                return `@font-face { font-family: "Archivo Variable"; src: url("${fontUri}") format("woff2"); font-weight: 100 900; font-stretch: 62.5% 125%; font-style: normal; }`;
              }
            }
          }
        }
      }
    } catch {
      // Fallback gracefully to system-ui
    }
    return "";
  })();
  return ARCHIVO_CSS_PROMISE;
}

export async function svgToPngBlob(svgEl: SVGSVGElement, scale = 2): Promise<Blob> {
  const vb = svgEl.viewBox.baseVal;
  const width = vb && vb.width > 0 ? vb.width : svgEl.getBoundingClientRect().width || 1200;
  const height = vb && vb.height > 0 ? vb.height : svgEl.getBoundingClientRect().height || 860;

  const clone = svgEl.cloneNode(true) as SVGSVGElement;
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("xmlns:xlink", "http://www.w3.org/1999/xlink");
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));

  // Inline every <image> href as a base64 data URI so sandboxed SVG->Canvas never taints or drops icons
  const imgNodes = Array.from(clone.querySelectorAll("image"));
  await Promise.all(
    imgNodes.map(async (img) => {
      const href = img.getAttribute("href") || img.getAttributeNS("http://www.w3.org/1999/xlink", "href");
      if (!href || href.startsWith("data:")) return;
      const dataUri = await urlToDataUri(href);
      img.setAttribute("href", dataUri);
      img.removeAttribute("xlink:href");
    })
  );

  // Embed Archivo Variable font so exported PNG matches live typography
  const fontCss = await getEmbeddedFontCss();
  if (fontCss) {
    let defs = clone.querySelector("defs");
    if (!defs) {
      defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
      clone.insertBefore(defs, clone.firstChild);
    }
    const style = document.createElementNS("http://www.w3.org/2000/svg", "style");
    style.textContent = fontCss;
    defs.appendChild(style);
  }

  const xml = new XMLSerializer().serializeToString(clone);
  const svgBlob = new Blob([xml], { type: "image/svg+xml;charset=utf-8" });
  const svgUrl = URL.createObjectURL(svgBlob);

  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = (e) => reject(e);
      el.src = svgUrl;
    });

    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas 2D context unavailable");
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0, width, height);

    const pngBlob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!pngBlob) throw new Error("PNG serialization failed");
    return pngBlob;
  } finally {
    URL.revokeObjectURL(svgUrl);
  }
}

export async function downloadSvgAsPng(svgEl: SVGSVGElement, filename: string, scale = 2): Promise<void> {
  const blob = await svgToPngBlob(svgEl, scale);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename.endsWith(".png") ? filename : `${filename}.png`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function copySvgAsPng(svgEl: SVGSVGElement, scale = 2): Promise<void> {
  const blob = await svgToPngBlob(svgEl, scale);
  if (!navigator.clipboard || typeof ClipboardItem === "undefined") {
    throw new Error("Clipboard image API unavailable in this browser");
  }
  await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
}

export function downloadCsv(rows: Record<string, any>[], filename: string): void {
  if (!rows.length) return;
  const cols = Object.keys(rows[0]);
  const esc = (v: any) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename.endsWith(".csv") ? filename : `${filename}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
