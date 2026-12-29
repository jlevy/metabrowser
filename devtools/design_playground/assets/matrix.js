// Font Matrix & Design-Space Similarity Explorer.
// Surfaces Chrome-measured metrics (opsz 16, weight 400) + typographic design dimensions
// across all 81 playground fonts with filtering, multi-column sorting, a 2D SVG similarity
// map, and nearest-neighbor comparison.
// Dogfoods Metabrowser's filterControls, .data-table, .file-header-badge, and --viz-* tokens.

const DIMENSIONS = [
  { key: "warmth", label: "Warmth / Humanism", short: "Warmth", min: 1, max: 5, fmt: (v) => v.toFixed(1), low: "Cool / Swiss", high: "Warm / Humanist" },
  { key: "personality", label: "Character / Distinctiveness", short: "Character", min: 1, max: 5, fmt: (v) => v.toFixed(1), low: "Neutral", high: "Expressive" },
  { key: "cAperture", label: "c-Aperture Openness (measured)", short: "c-Open", min: 0.20, max: 0.66, fmt: (v) => v.toFixed(2), low: "Closed / Tight", high: "Open / Humanist" },
  { key: "oSquareness", label: "o-Bowl Squareness (measured)", short: "o-Square", min: 0.78, max: 0.87, fmt: (v) => v.toFixed(3), low: "Round / Oval", high: "Squarish" },
  { key: "eEyeY", label: "e-Eye Crossbar Height (measured)", short: "e-Eye Y", min: 0.50, max: 0.72, fmt: (v) => v.toFixed(2), low: "Low-Waist", high: "High-Waist" },
  { key: "eEyeRatio", label: "e-Eye Openness (measured)", short: "e-Eye", min: 0.20, max: 0.36, fmt: (v) => v.toFixed(2), low: "Tight Eye", high: "Open Eye" },
  { key: "oAspect", label: "o-Bowl Aspect w/h (measured)", short: "o-Aspect", min: 0.74, max: 1.12, fmt: (v) => v.toFixed(2), low: "Condensed", high: "Circular / Wide" },
  { key: "contrast", label: "Stroke Contrast", short: "Contrast", min: 1, max: 5, fmt: (v) => v.toFixed(1), low: "Monoline", high: "High Contrast" },
  { key: "charWidth", label: "Set Width (em/char)", short: "Width", min: 0.38, max: 0.65, fmt: (v) => v.toFixed(3), low: "Compact", high: "Wide" },
  { key: "xHeight", label: "x-Height (ex/em)", short: "x-Height", min: 0.40, max: 0.60, fmt: (v) => v.toFixed(3), low: "Classical", high: "Tall / Screen" },
  { key: "color", label: "Page Color (ink density)", short: "Color", min: 0.18, max: 0.29, fmt: (v) => v.toFixed(3), low: "Light / Airy", high: "Dark / Sturdy" },
  { key: "num21353", label: 'Tabular "21,353" (em)', short: 'tnum "21k"', min: 2.50, max: 4.50, fmt: (v) => `${v.toFixed(2)}em`, low: "Tight Tables", high: "Wide Tables" },
  { key: "clarity", label: "I/l/1 & 0/O Clarity", short: "I/l/1", min: 0, max: 65, fmt: (v) => `${Math.round(v)}`, low: "Similar", high: "Distinct" },
];

const SIM_DIMS = [
  { key: "cAperture", weight: 1.65 },
  { key: "oSquareness", weight: 1.35 },
  { key: "eEyeY", weight: 1.1 },
  { key: "eEyeRatio", weight: 1.0 },
  { key: "oAspect", weight: 1.0 },
  { key: "gStory", weight: 1.05 },
  { key: "charWidth", weight: 1.1 },
  { key: "xHeight", weight: 1.05 },
  { key: "color", weight: 0.85 },
  { key: "contrast", weight: 0.9 },
  { key: "warmth", weight: 1.0 },
  { key: "personality", weight: 0.9 },
];

const MAP_PRESETS = [
  { id: "character", label: "Character (Warmth × Distinctiveness)", x: "warmth", y: "personality" },
  { id: "anatomy", label: "Glyph Anatomy (c-Aperture × o-Squareness)", x: "cAperture", y: "oSquareness" },
  { id: "density", label: "Optical Density (Width × x-Height)", x: "charWidth", y: "xHeight" },
  { id: "tables", label: "Tables & Ink (tnum × Page Color)", x: "num21353", y: "color" },
];

function computePairingScore(a, b) {
  const isSansSerif =
    (a.role === "sans" && b.role === "serif") ||
    (a.role === "serif" && b.role === "sans");
  const sans = a.role === "sans" ? a : b.role === "sans" ? b : null;
  const serif = a.role === "serif" ? a : b.role === "serif" ? b : null;

  const xCapA = a.xHeight / Math.max(a.capHeight, 0.01);
  const xCapB = b.xHeight / Math.max(b.capHeight, 0.01);
  const dXCap = Math.abs(xCapA - xCapB) / 0.08;
  const dXH = Math.abs(a.xHeight - b.xHeight) / 0.075;

  // Measured 'e' eye harmony (crossbar height + eye vertical openness).
  // Across Sans<->Serif, Transitional serifs (Charter / Charis SIL / STIX Two) naturally
  // sit their 'e' crossbar slightly higher and draw rounder 'o' bowls than Neo-Grotesques.
  const dEyeY =
    Math.abs((a.eEyeY ?? 0.59) - (b.eEyeY ?? 0.59)) / (isSansSerif ? 0.075 : 0.055);
  const dEyeR = Math.abs((a.eEyeRatio ?? 0.28) - (b.eEyeRatio ?? 0.28)) / 0.06;

  // Measured 'c' aperture & 'o' bowl geometry harmony.
  // Across Sans<->Serif, compare raw aperture gently so closed Neo-Grotesque sans
  // (e.g., Public Sans) pairs naturally with open Transitional serifs.
  const dAper =
    Math.abs((a.cAperture ?? 0.42) - (b.cAperture ?? 0.42)) /
    (isSansSerif ? 0.24 : 0.16);
  const dOSq =
    Math.abs((a.oSquareness ?? 0.81) - (b.oSquareness ?? 0.81)) /
    (isSansSerif ? 0.052 : 0.038);
  const dOAsp = Math.abs((a.oAspect ?? 0.88) - (b.oAspect ?? 0.88)) / 0.14;

  // Letterform story structure ('a' and 'g').
  // A mono face with OpenType story_features (e.g., Google Sans Code ss01) can match
  // either 1-story or 2-story 'g' on its paired sans.
  const aStoryPen = a.aStory === b.aStory ? 0 : 0.7;
  const supportsGStory = (row, target) =>
    row.gStory === target ||
    Boolean(row.option?.story_features && Object.hasOwn(row.option.story_features, `g${target}`));
  const gStoryMatchedByFeature =
    a.gStory !== b.gStory &&
    ((b.role === "mono" && supportsGStory(b, a.gStory)) ||
      (a.role === "mono" && supportsGStory(a, b.gStory)));
  const gStoryMatches = a.gStory === b.gStory || gStoryMatchedByFeature;
  // Sans <-> Mono benefit strongly from matching 'g' story; Serif almost always has 2-story 'g'
  const gStoryPen = gStoryMatches
    ? 0
    : a.role !== "serif" && b.role !== "serif"
      ? 0.55
      : 0.2;

  // Ink color (softened when either face is a Variable Font that can nudge weight)
  const rawColorDiff = Math.abs(a.color - b.color);
  const vfColorCredit = a.vf || b.vf ? 0.72 : 1.0;
  const dColor = (rawColorDiff / 0.042) * vfColorCredit;

  // Complementary warmth, restraint budget, and stress-axis lineage affinity for Sans<->Serif
  let dWarm = Math.abs(a.warmth - b.warmth) / 1.35;
  let dPers = Math.abs(a.personality - b.personality) / 1.45;
  let dLin = 0;
  if (isSansSerif && sans && serif) {
    // A serif ~0.55 warmer than a cool/neutral sans yields classic editorial contrast.
    const idealSerifWarm = Math.min(4.0, sans.warmth + 0.55);
    dWarm = Math.abs(serif.warmth - idealSerifWarm) / 1.15;
    // Distinctiveness is a budget, not a mirror: quirky serifs (>2.6) fight both cool
    // grotesques and high-character functional sans faces like Atkinson Hyperlegible.
    dPers = Math.max(0, serif.personality - 2.2) / 0.85;
    const coolNeutralSans =
      sans.lineage === "Neo-Grotesque" ||
      sans.lineage === "Technical" ||
      sans.lineage === "Geometric" ||
      sans.warmth <= 2.6;
    const linMap = coolNeutralSans
      ? {
          Transitional: 0.0,
          "Screen Technical": 0.05,
          Scientific: 0.15,
          "Screen Editorial": 0.35,
          Humanist: 0.7,
          "Slab Serif": 0.85,
          Garalde: 0.9,
          "Soft / Expressive": 1.7,
        }
      : {
          Transitional: 0.0,
          "Screen Editorial": 0.2,
          "Screen Technical": 0.2,
          Scientific: 0.25,
          Humanist: 0.35,
          Garalde: 0.55,
          "Slab Serif": 0.75,
          "Soft / Expressive": 1.4,
        };
    dLin = linMap[serif.lineage] ?? 0.4;
  }

  // Horizontal rhythm: Sans <-> Serif should match width; Mono should suit prose width
  let dWidth = 0;
  if (a.role !== "mono" && b.role !== "mono") {
    dWidth = Math.abs(a.charWidth - b.charWidth) / 0.065;
  } else {
    const mono = a.role === "mono" ? a : b;
    const prop = a.role === "mono" ? b : a;
    const idealMonoAdv = prop.charWidth < 0.43 ? 0.55 : 0.59;
    dWidth = Math.abs(mono.charWidth - idealMonoAdv) / 0.085;
  }

  const terms = [
    [dXCap, 1.45],
    [dXH, 1.25],
    [dEyeY, 1.05],
    [dEyeR, 0.85],
    [dAper, isSansSerif ? 0.75 : 1.6],
    [dOSq, isSansSerif ? 1.0 : 1.35],
    [dOAsp, 0.8],
    [aStoryPen, 0.65],
    [gStoryPen, 0.75],
    [dColor, 1.1],
    [dWarm, 1.2],
    [dPers, isSansSerif ? 1.55 : 0.9],
    [dWidth, 0.9],
  ];
  if (isSansSerif) {
    terms.push([dLin, 1.35]);
  }
  const wSum = terms.reduce((acc, [, w]) => acc + w, 0);
  const sqSum = terms.reduce((acc, [v, w]) => acc + w * Math.min(v, 2.2) ** 2, 0);
  const rms = Math.sqrt(sqSum / wSum);

  const sameSuper = Boolean(a.superfamily && a.superfamily === b.superfamily);
  const superBonus = sameSuper ? 11 : 0;
  // Moderate bias toward variable fonts (+3 VF, +1.5 opsz) without burying top static faces.
  const vfBonus = (b.vf ? 3 : 0) + (b.hasOpsz ? 1.5 : 0);
  // Hard quality penalty when a document serif ships no true italic (faux oblique).
  const italicPen = b.role === "serif" && !b.hasItalic ? 14 : 0;
  const score = Math.max(
    20,
    Math.min(99, Math.round((1 - rms * 0.46) * 100 + superBonus + vfBonus - italicPen)),
  );

  const reasons = [];
  if (sameSuper) {
    reasons.push(`same superfamily (${a.superfamily})`);
  }
  if (b.role === "serif" && !b.hasItalic) {
    reasons.push("faux italic only");
  }
  if (b.vf && b.hasOpsz && reasons.length < 3) {
    reasons.push("VF + opsz");
  }
  if (isSansSerif && serif && serif.personality <= 2.5 && reasons.length < 3) {
    reasons.push("calm restraint");
  }
  if (Math.abs(xCapA - xCapB) <= 0.025 && reasons.length < 3) {
    reasons.push(`x/cap ${xCapB.toFixed(2)}`);
  }
  if (
    Math.abs((a.eEyeY ?? 0.59) - (b.eEyeY ?? 0.59)) <= 0.018 &&
    Math.abs((a.eEyeRatio ?? 0.28) - (b.eEyeRatio ?? 0.28)) <= 0.03 &&
    reasons.length < 3
  ) {
    reasons.push("matched e-eye");
  }
  if (gStoryMatches && !isSansSerif && reasons.length < 3) {
    reasons.push(gStoryMatchedByFeature ? `${a.gStory}-story g (alt)` : `${b.gStory}-story g`);
  }
  if (rawColorDiff <= 0.016 && reasons.length < 3) {
    reasons.push("matched ink");
  }

  let tip = "";
  if (b.role === "serif" && !b.hasItalic) {
    tip = "Ships no true italic — italic H2s and emphasis will use faux oblique slant";
  } else if (rawColorDiff >= 0.026) {
    const mono = a.role === "mono" ? a : b.role === "mono" ? b : null;
    const other = mono === a ? b : a;
    if (mono && mono.vf && mono.color < other.color - 0.022) {
      const targetW = Math.min(mono.wMax, 450);
      tip = `Lighter mono ink (${mono.color.toFixed(3)} vs ${other.color.toFixed(3)}) — try Mono Regular ~${targetW}`;
    } else if (mono && mono.vf && mono.color > other.color + 0.026) {
      const targetW = Math.max(mono.wMin, 370);
      tip = `Heavier mono ink (${mono.color.toFixed(3)} vs ${other.color.toFixed(3)}) — try Mono Regular ~${targetW}`;
    }
  }

  return { score, reasons: reasons.slice(0, 3), tip, sameSuper };
}

function getLineagePalette() {
  // Distinct semantic palette tokens across light & dark themes (zero literal colors).
  return [
    "var(--link)",
    "var(--status-success)",
    "var(--color-syntax-title)",
    "var(--status-warning)",
    "var(--status-error)",
    "var(--color-syntax-keyword)",
    "var(--color-syntax-string)",
  ];
}

function dimSpec(key) {
  return DIMENSIONS.find((d) => d.key === key) || DIMENSIONS[0];
}

function isCleanTnum(p) {
  return Boolean(p.tnumUniform && !p.tnumWidePunct);
}

function buildRows(config) {
  const profiles = config.catalog.profiles || {};
  const rows = [];
  for (const role of ["sans", "serif", "mono"]) {
    for (const opt of config.catalog[role] || []) {
      const p = profiles[opt.id];
      if (!p) {
        continue;
      }
      rows.push({
        id: opt.id,
        role,
        label: opt.label.replace(/\s*\([^)]*\)\s*$/, ""),
        fullLabel: opt.label,
        stack: opt.stack,
        note: opt.note,
        option: opt,
        ...p,
        cleanTnum: isCleanTnum(p),
        zeroBoldShift: p.tnumBoldDelta <= 0.005,
      });
    }
  }
  return rows;
}

function computeSimilarityMap(pool, refRow) {
  const map = new Map();
  if (!refRow || pool.length === 0) {
    return map;
  }
  const bounds = {};
  for (const d of SIM_DIMS) {
    const vals = pool.map((r) => Number(r[d.key]));
    const lo = Math.min(...vals);
    const hi = Math.max(...vals);
    bounds[d.key] = { lo, span: Math.max(hi - lo, 1e-6) };
  }
  const totalWeight = SIM_DIMS.reduce((acc, d) => acc + d.weight, 0);
  for (const r of pool) {
    if (r.id === refRow.id) {
      map.set(r.id, 100);
      continue;
    }
    let sumSq = 0;
    for (const d of SIM_DIMS) {
      const b = bounds[d.key];
      const delta = (Number(r[d.key]) - Number(refRow[d.key])) / b.span;
      sumSq += d.weight * delta * delta;
    }
    const rms = Math.sqrt(sumSq / totalWeight);
    const lineageBonus = r.lineage === refRow.lineage ? 4 : 0;
    const score = Math.max(0, Math.min(99, Math.round((1 - rms * 1.15) * 100 + lineageBonus)));
    map.set(r.id, score);
  }
  return map;
}

function describeDeltas(row, ref) {
  const notes = [];
  const wPct = Math.round(((row.charWidth - ref.charWidth) / ref.charWidth) * 100);
  if (Math.abs(wPct) >= 5) {
    notes.push(wPct < 0 ? `tighter ${wPct}%` : `wider +${wPct}%`);
  }
  const nPct = Math.round(((row.num21353 - ref.num21353) / ref.num21353) * 100);
  if (Math.abs(nPct) >= 7) {
    notes.push(nPct < 0 ? `tnum ${nPct}%` : `tnum +${nPct}%`);
  }
  if (!ref.cleanTnum && row.cleanTnum) {
    notes.push("clean tnum");
  } else if (row.tnumWidePunct) {
    notes.push("wide tnum ,");
  } else if (!row.tnumUniform) {
    notes.push("uneven tnum");
  }
  if (!ref.vf && row.vf) {
    notes.push("VF");
  }
  if (!ref.hasOpsz && row.hasOpsz) {
    notes.push("+opsz");
  }
  if (!ref.hasLight && row.hasLight) {
    notes.push("+<400 light");
  }
  if (row.role !== "mono" && !row.hasItalic) {
    notes.push("no italic");
  }
  if (row.warmth - ref.warmth >= 0.8) {
    notes.push("warmer");
  } else if (ref.warmth - row.warmth >= 0.8) {
    notes.push("cooler");
  }
  if (row.color - ref.color >= 0.022) {
    notes.push("darker");
  } else if (ref.color - row.color >= 0.022) {
    notes.push("lighter");
  }
  return notes.slice(0, 3);
}

function renderScatterSvg(rows, refRow, activeIds, simMap, xKey, yKey, lineageColors, esc) {
  const W = 640;
  const H = 370;
  const pad = { top: 22, right: 26, bottom: 42, left: 54 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const xSpec = dimSpec(xKey);
  const ySpec = dimSpec(yKey);
  const xVals = rows.map((r) => Number(r[xKey]));
  const yVals = rows.map((r) => Number(r[yKey]));
  let xMin = Math.min(...xVals);
  let xMax = Math.max(...xVals);
  let yMin = Math.min(...yVals);
  let yMax = Math.max(...yVals);
  const xPad = Math.max((xMax - xMin) * 0.1, 0.02);
  const yPad = Math.max((yMax - yMin) * 0.12, 0.02);
  xMin -= xPad;
  xMax += xPad;
  yMin -= yPad;
  yMax += yPad;

  const sx = (v) => pad.left + ((v - xMin) / Math.max(xMax - xMin, 1e-6)) * plotW;
  const sy = (v) => pad.top + plotH - ((v - yMin) / Math.max(yMax - yMin, 1e-6)) * plotH;

  const pts = rows.map((r) => {
    const x = sx(Number(r[xKey]));
    const y = sy(Number(r[yKey]));
    const flipLeft = x > W - 135;
    return {
      row: r,
      shortName: r.label,
      x,
      y,
      flipLeft,
      lx: flipLeft ? x - 8 : x + 8,
      ly: y + 3.5,
      sim: simMap.get(r.id) ?? 0,
    };
  });

  // 2D label collision relaxation + dot avoidance so every font name reads cleanly.
  for (let iter = 0; iter < 28; iter++) {
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i];
      for (let j = i + 1; j < pts.length; j++) {
        const b = pts[j];
        const aLeft = a.flipLeft ? a.lx - a.shortName.length * 5.8 : a.lx;
        const aRight = a.flipLeft ? a.lx : a.lx + a.shortName.length * 5.8;
        const bLeft = b.flipLeft ? b.lx - b.shortName.length * 5.8 : b.lx;
        const bRight = b.flipLeft ? b.lx : b.lx + b.shortName.length * 5.8;
        const xOverlap = aLeft < bRight + 4 && bLeft < aRight + 4;
        const dy = a.ly - b.ly;
        if (xOverlap && Math.abs(dy) < 13.5) {
          const push = (13.5 - Math.abs(dy)) * 0.5 + 0.4;
          if (dy <= 0) {
            a.ly -= push;
            b.ly += push;
          } else {
            a.ly += push;
            b.ly -= push;
          }
        }
      }
      a.ly = Math.max(pad.top + 9, Math.min(pad.top + plotH - 4, a.ly));
    }
  }

  // Grid ticks
  const grid = [];
  for (let i = 0; i <= 4; i++) {
    const gx = pad.left + (plotW * i) / 4;
    const gy = pad.top + (plotH * i) / 4;
    const xv = xMin + ((xMax - xMin) * i) / 4;
    const yv = yMax - ((yMax - yMin) * i) / 4;
    grid.push(
      `<line x1="${gx.toFixed(1)}" y1="${pad.top}" x2="${gx.toFixed(1)}" y2="${pad.top + plotH}" class="pg-plot-grid"/>`,
      `<line x1="${pad.left}" y1="${gy.toFixed(1)}" x2="${pad.left + plotW}" y2="${gy.toFixed(1)}" class="pg-plot-grid"/>`,
      `<text x="${gx.toFixed(1)}" y="${H - 22}" text-anchor="middle" class="pg-plot-tick">${esc(xSpec.fmt(xv))}</text>`,
      `<text x="${pad.left - 8}" y="${(gy + 3).toFixed(1)}" text-anchor="end" class="pg-plot-tick">${esc(ySpec.fmt(yv))}</text>`,
    );
  }

  // Dashed connectors from Reference Font to its top 3 nearest neighbors in this plot
  const refPt = refRow ? pts.find((p) => p.row.id === refRow.id) : null;
  const connectors = [];
  if (refPt) {
    const top3 = pts
      .filter((p) => p.row.id !== refPt.row.id)
      .sort((a, b) => b.sim - a.sim)
      .slice(0, 3);
    for (const nb of top3) {
      connectors.push(
        `<line x1="${refPt.x.toFixed(1)}" y1="${refPt.y.toFixed(1)}" x2="${nb.x.toFixed(1)}" y2="${nb.y.toFixed(1)}" class="pg-plot-link"/>`,
      );
    }
  }

  const dots = pts
    .map((p) => {
      const r = p.row;
      const color = lineageColors.get(r.lineage) || "var(--link)";
      const isRef = refRow && r.id === refRow.id;
      const isActive = activeIds.has(r.id);
      const radius = isRef ? 6.5 : isActive ? 5.5 : 4.2;
      const anchor = p.flipLeft ? "end" : "start";
      const tip = `${r.label} (${r.lineage}) · ${xSpec.short}: ${xSpec.fmt(Number(r[xKey]))} · ${ySpec.short}: ${ySpec.fmt(Number(r[yKey]))} · Match ${p.sim}%`;
      const leader =
        Math.abs(p.ly - 3.5 - p.y) > 9
          ? `<line x1="${p.x.toFixed(1)}" y1="${p.y.toFixed(1)}" x2="${p.lx.toFixed(1)}" y2="${(p.ly - 3).toFixed(1)}" class="pg-plot-leader"/>`
          : "";
      return (
        `<g class="pg-plot-node${isRef ? " is-ref" : ""}${isActive ? " is-active" : ""}" data-pg-matrix-ref="${esc(r.id)}" tabindex="0" role="button" aria-label="${esc(tip)}">` +
        `<title>${esc(tip)}</title>` +
        leader +
        (isRef
          ? `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="10" class="pg-plot-ref-ring"/>`
          : "") +
        `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${radius}" fill="${color}" class="pg-plot-dot"/>` +
        `<text x="${p.lx.toFixed(1)}" y="${p.ly.toFixed(1)}" text-anchor="${anchor}" class="pg-plot-label${isRef || isActive ? " is-strong" : ""}">${esc(p.shortName)}</text>` +
        `</g>`
      );
    })
    .join("");

  return (
    `<svg class="pg-plot-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Font design-space scatter plot">` +
    grid.join("") +
    connectors.join("") +
    dots +
    `<text x="${(pad.left + plotW / 2).toFixed(1)}" y="${H - 4}" text-anchor="middle" class="pg-plot-axis">${esc(xSpec.label)} (${esc(xSpec.low)} → ${esc(xSpec.high)})</text>` +
    `<text x="14" y="${(pad.top + plotH / 2).toFixed(1)}" text-anchor="middle" transform="rotate(-90 14 ${(pad.top + plotH / 2).toFixed(1)})" class="pg-plot-axis">${esc(ySpec.label)}</text>` +
    `</svg>`
  );
}

export function renderFontMatrixTab(panel, { config, mb, tuner }) {
  const fc = mb.filterControls;
  const esc = (v) => mb.escapeHtml(String(v ?? ""));
  const allRows = buildRows(config);

  let roleFilter = "sans";
  let selectedLineages = [];
  let search = "";
  let onlyVF = false;
  let onlyOpsz = false;
  let onlyLight = false;
  let onlyItalic = false;
  let onlyCalm = false;
  let onlyCleanTnum = false;
  let onlyZeroBold = false;
  let liveSpecimens = false;
  let xAxis = "warmth";
  let yAxis = "personality";
  let sortKey = "sim";
  let sortDir = "desc";
  let refByRole = {
    sans: tuner.state.sans,
    serif: tuner.state.serif,
    mono: tuner.state.mono,
    all: tuner.state.sans,
  };

  panel.innerHTML =
    `<div class="pg-card">` +
    `  <div class="pg-toolbar-strip pg-matrix-bar">` +
    `    <div id="pg-mx-role"></div>` +
    `    <span class="pg-font-role">Compare to</span>` +
    `    <div class="pg-menu-slot pg-mx-ref-slot" id="pg-mx-ref"></div>` +
    `    <input type="search" class="field pg-mx-search" id="pg-mx-search" placeholder="Filter by font, lineage, or foundry…">` +
    `  </div>` +
    `  <div class="pg-widget-row" id="pg-mx-filters"></div>` +
    `  <div class="pg-widget-row" id="pg-mx-lineages"></div>` +
    `</div>` +
    `<div class="pg-matrix-top">` +
    `  <div class="pg-card pg-matrix-map-card">` +
    `    <div class="pg-card-head">` +
    `      <h3 class="pg-card-title">Design-Space Similarity Map</h3>` +
    `      <div class="pg-matrix-axis-controls">` +
    `        <div id="pg-mx-preset"></div>` +
    `        <div class="pg-menu-slot" id="pg-mx-x"></div>` +
    `        <span class="pg-muted-note">×</span>` +
    `        <div class="pg-menu-slot" id="pg-mx-y"></div>` +
    `      </div>` +
    `    </div>` +
    `    <div id="pg-mx-legend" class="pg-matrix-legend"></div>` +
    `    <div id="pg-mx-plot" class="pg-matrix-plot"></div>` +
    `    <p class="pg-muted-note" style="margin:6px 0 0">Click any font dot to compare similarity; dashed lines connect to its 3 closest 12-dimension design neighbors.</p>` +
    `  </div>` +
    `  <div class="pg-card pg-matrix-sim-card" id="pg-mx-inspector"></div>` +
    `</div>` +
    `<div class="pg-card" id="pg-mx-harmony"></div>` +
    `<div class="pg-card">` +
    `  <div class="pg-card-head">` +
    `    <h3 class="pg-card-title">Measured Font Scorecard <span class="file-header-badge file-header-badge-compact" id="pg-mx-count"></span></h3>` +
    `    <span class="pg-muted-note">Measured in Chrome at weight 400 &amp; opsz 16 · Click any header to sort</span>` +
    `  </div>` +
    `  <div class="pg-matrix-table-wrap" id="pg-mx-table"></div>` +
    `</div>`;

  const roleHost = panel.querySelector("#pg-mx-role");
  const refHost = panel.querySelector("#pg-mx-ref");
  const searchInput = panel.querySelector("#pg-mx-search");
  const filtersHost = panel.querySelector("#pg-mx-filters");
  const lineagesHost = panel.querySelector("#pg-mx-lineages");
  const presetHost = panel.querySelector("#pg-mx-preset");
  const xHost = panel.querySelector("#pg-mx-x");
  const yHost = panel.querySelector("#pg-mx-y");
  const legendHost = panel.querySelector("#pg-mx-legend");
  const plotHost = panel.querySelector("#pg-mx-plot");
  const inspectorHost = panel.querySelector("#pg-mx-inspector");
  const harmonyHost = panel.querySelector("#pg-mx-harmony");
  const countBadge = panel.querySelector("#pg-mx-count");
  const tableHost = panel.querySelector("#pg-mx-table");

  const getRolePool = () =>
    roleFilter === "all" ? allRows : allRows.filter((r) => r.role === roleFilter);

  const getRefRow = (pool) => {
    const wanted = refByRole[roleFilter];
    return pool.find((r) => r.id === wanted) || pool[0] || null;
  };

  let paintRefMenu = () => {};
  let refMenuMounted = false;

  const mountRefMenu = () => {
    if (!(refHost instanceof HTMLElement)) {
      return;
    }
    if (refMenuMounted) {
      paintRefMenu();
      return;
    }
    refMenuMounted = true;
    paintRefMenu = tuner.mountSingleMenu(
      refHost,
      {
        key: "pg-mx-ref-font",
        label: "Reference font",
        menuId: "pg-mx-ref-menu",
        getOptions: () =>
          getRolePool().map((r) => ({
            value: r.id,
            label: r.label,
            tip: `${r.lineage} · ${r.foundry}`,
          })),
      },
      () => getRefRow(getRolePool())?.id || "",
      (picked) => {
        refByRole[roleFilter] = picked;
        renderBody();
      },
    );
  };

  const paintRole = () => {
    if (!roleHost) {
      return;
    }
    const counts = {
      sans: allRows.filter((r) => r.role === "sans").length,
      serif: allRows.filter((r) => r.role === "serif").length,
      mono: allRows.filter((r) => r.role === "mono").length,
    };
    roleHost.innerHTML = fc.groupHtml({
      key: "pg-mx-role",
      label: "Font role",
      layout: "joined",
      select: "one",
      value: roleFilter,
      options: [
        { value: "sans", label: `Sans (${counts.sans})` },
        { value: "serif", label: `Serif (${counts.serif})` },
        { value: "mono", label: `Mono (${counts.mono})` },
        { value: "all", label: `All (${allRows.length})` },
      ],
    });
  };
  paintRole();
  if (roleHost) {
    fc.bind(roleHost, {
      onChange(_k, v) {
        if (typeof v === "string") {
          roleFilter = v;
          selectedLineages = [];
          if (v !== "all") {
            refByRole[v] = refByRole[v] || tuner.state[v];
          }
          paintRole();
          mountRefMenu();
          paintLineages();
          renderBody();
        }
      },
    });
  }

  const paintFilters = () => {
    if (!filtersHost) {
      return;
    }
    const specs = [
      ["vf", "Variable (VF)", onlyVF],
      ["opsz", "Optical Size (opsz)", onlyOpsz],
      ["light", "<400 Light", onlyLight],
      ["italic", "True Italic", onlyItalic],
      ["calm", "Calm (≤2.6)", onlyCalm],
      ["tnum", "Clean tnum", onlyCleanTnum],
      ["bold0", "0 Bold-tnum Shift", onlyZeroBold],
      ["specimens", "Live Specimens", liveSpecimens],
    ];
    filtersHost.innerHTML = specs
      .map(([key, label, pressed]) => fc.toggleHtml({ key, label, pressed }))
      .join("");
  };
  paintFilters();
  if (filtersHost) {
    fc.bind(filtersHost, {
      onToggle(key, pressed) {
        const on = Boolean(pressed);
        if (key === "vf") onlyVF = on;
        else if (key === "opsz") onlyOpsz = on;
        else if (key === "light") onlyLight = on;
        else if (key === "italic") onlyItalic = on;
        else if (key === "calm") onlyCalm = on;
        else if (key === "tnum") onlyCleanTnum = on;
        else if (key === "bold0") onlyZeroBold = on;
        else if (key === "specimens") liveSpecimens = on;
        paintFilters();
        renderBody();
      },
    });
  }

  const paintLineages = () => {
    if (!lineagesHost) {
      return;
    }
    const pool = getRolePool();
    const lineages = [...new Set(pool.map((r) => r.lineage))];
    lineagesHost.innerHTML =
      `<span class="pg-font-role">Lineage</span>` +
      fc.groupHtml({
        key: "pg-mx-lineage",
        label: "Filter by design lineage",
        layout: "wrap",
        select: "many",
        value: selectedLineages,
        options: lineages.map((l) => ({
          value: l,
          label: `${l} (${pool.filter((r) => r.lineage === l).length})`,
        })),
      });
  };
  paintLineages();
  if (lineagesHost) {
    fc.bind(lineagesHost, {
      onChange(_k, v) {
        if (typeof v !== "string") {
          return;
        }
        selectedLineages = selectedLineages.includes(v)
          ? selectedLineages.filter((x) => x !== v)
          : [...selectedLineages, v];
        paintLineages();
        renderBody();
      },
    });
  }

  const paintPresets = () => {
    if (!presetHost) {
      return;
    }
    const activePreset =
      MAP_PRESETS.find((p) => p.x === xAxis && p.y === yAxis)?.id || "";
    presetHost.innerHTML = fc.groupHtml({
      key: "pg-mx-map-preset",
      label: "Scatter plot preset",
      layout: "joined",
      select: "one",
      showCheck: false,
      value: activePreset,
      options: [
        { value: "character", label: "Character" },
        { value: "anatomy", label: "Anatomy" },
        { value: "density", label: "Density" },
        { value: "tables", label: "Tables" },
      ],
    });
  };
  paintPresets();
  if (presetHost) {
    fc.bind(presetHost, {
      onChange(_k, v) {
        const p = MAP_PRESETS.find((m) => m.id === v);
        if (p) {
          xAxis = p.x;
          yAxis = p.y;
          paintPresets();
          paintX();
          paintY();
          renderBody();
        }
      },
    });
  }

  let paintX = () => {};
  let paintY = () => {};
  if (xHost instanceof HTMLElement) {
    paintX = tuner.mountSingleMenu(
      xHost,
      {
        key: "pg-mx-x-axis",
        label: "X axis",
        menuId: "pg-mx-x-menu",
        options: DIMENSIONS.map((d) => ({ value: d.key, label: `X: ${d.short}` })),
      },
      () => xAxis,
      (v) => {
        xAxis = v;
        paintPresets();
        renderBody();
      },
    );
  }
  if (yHost instanceof HTMLElement) {
    paintY = tuner.mountSingleMenu(
      yHost,
      {
        key: "pg-mx-y-axis",
        label: "Y axis",
        menuId: "pg-mx-y-menu",
        options: DIMENSIONS.map((d) => ({ value: d.key, label: `Y: ${d.short}` })),
      },
      () => yAxis,
      (v) => {
        yAxis = v;
        paintPresets();
        renderBody();
      },
    );
  }

  mountRefMenu();

  searchInput?.addEventListener("input", () => {
    search = searchInput instanceof HTMLInputElement ? searchInput.value.trim().toLowerCase() : "";
    renderBody();
  });

  const applyFontFromMatrix = (id) => {
    const row = allRows.find((r) => r.id === id);
    if (!row) {
      return;
    }
    if (tuner.setFont) {
      tuner.setFont(row.role, row.id);
    } else {
      tuner.state[row.role] = row.id;
      tuner.syncDrawerInputs();
      tuner.applyState();
    }
    renderBody();
  };

  const setReference = (id) => {
    refByRole[roleFilter] = id;
    paintRefMenu();
    renderBody();
  };

  panel.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (!target) {
      return;
    }
    const useBtn = target.closest("[data-pg-matrix-use]");
    if (useBtn) {
      const id = useBtn.getAttribute("data-pg-matrix-use");
      if (id) {
        applyFontFromMatrix(id);
      }
      return;
    }
    const refBtn = target.closest("[data-pg-matrix-ref]");
    if (refBtn) {
      const id = refBtn.getAttribute("data-pg-matrix-ref");
      if (id) {
        const targetRow = allRows.find((r) => r.id === id);
        if (targetRow && roleFilter !== "all" && targetRow.role !== roleFilter) {
          roleFilter = targetRow.role;
          selectedLineages = [];
          paintRole();
          paintLineages();
        }
        refByRole[roleFilter] = id;
        mountRefMenu();
        renderBody();
      }
      return;
    }
    const sortTh = target.closest("[data-pg-sort]");
    if (sortTh) {
      const key = sortTh.getAttribute("data-pg-sort");
      if (key) {
        if (sortKey === key) {
          sortDir = sortDir === "asc" ? "desc" : "asc";
        } else {
          sortKey = key;
          sortDir = key === "label" || key === "lineage" || key === "charWidth" || key === "num21353" ? "asc" : "desc";
        }
        renderBody();
      }
    }
  });

  const renderInspector = (pool, refRow, simMap, activeIds) => {
    if (!inspectorHost) {
      return;
    }
    if (!refRow) {
      inspectorHost.innerHTML = `<div class="notice">No fonts match the current filters.</div>`;
      return;
    }
    const neighbors = pool
      .filter((r) => r.id !== refRow.id)
      .map((r) => ({ row: r, sim: simMap.get(r.id) ?? 0 }))
      .sort((a, b) => b.sim - a.sim)
      .slice(0, 6);

    const barDims = [
      { key: "charWidth", label: "Set Width", fmt: (v) => `${v.toFixed(3)}em` },
      { key: "xHeight", label: "x-Height", fmt: (v) => v.toFixed(3) },
      { key: "color", label: "Page Color", fmt: (v) => v.toFixed(3) },
      { key: "num21353", label: 'tnum "21,353"', fmt: (v) => `${v.toFixed(2)}em` },
      { key: "contrast", label: "Contrast", fmt: (v) => `${v.toFixed(1)}/5` },
      { key: "warmth", label: "Warmth", fmt: (v) => `${v.toFixed(1)}/5` },
      { key: "personality", label: "Character", fmt: (v) => `${v.toFixed(1)}/5` },
      { key: "clarity", label: "I/l/1 Clarity", fmt: (v) => `${v}` },
    ];
    const barsHtml = barDims
      .map((d) => {
        const vals = pool.map((r) => Number(r[d.key]));
        const lo = Math.min(...vals);
        const hi = Math.max(...vals);
        const pct = Math.max(6, Math.min(100, Math.round(((Number(refRow[d.key]) - lo) / Math.max(hi - lo, 1e-6)) * 100)));
        return (
          `<div class="pg-sim-bar-row">` +
          `  <span class="pg-sim-bar-label">${esc(d.label)}</span>` +
          `  <span class="pg-sim-bar-track"><span class="pg-sim-bar-fill" style="width:${pct}%"></span></span>` +
          `  <span class="pg-sim-bar-val">${esc(d.fmt(Number(refRow[d.key])))}</span>` +
          `</div>`
        );
      })
      .join("");

    const tnumFlag = refRow.tnumWidePunct
      ? `<span class="file-header-badge file-header-badge-compact" data-tone="warning">wide tnum , .</span>`
      : !refRow.tnumUniform
        ? `<span class="file-header-badge file-header-badge-compact" data-tone="warning">uneven tnum</span>`
        : `<span class="file-header-badge file-header-badge-compact" data-tone="info">clean tnum</span>`;

    const neighborsHtml = neighbors
      .map(({ row, sim }) => {
        const deltas = describeDeltas(row, refRow);
        const isAct = activeIds.has(row.id);
        return (
          `<div class="pg-sim-neighbor">` +
          `  <div class="pg-sim-neighbor-main">` +
          `    <button type="button" class="pg-sim-neighbor-name" data-pg-matrix-ref="${esc(row.id)}">${esc(row.label)}</button>` +
          `    <span class="file-header-badge file-header-badge-compact" data-tone="info">${sim}%</span>` +
          `    <span class="pg-muted-note">${esc(row.lineage)}</span>` +
          `  </div>` +
          `  <div class="pg-sim-neighbor-sub">` +
          `    <span class="pg-muted-note">${esc(deltas.join(" · ") || "very close across all dimensions")}</span>` +
          `    <button type="button" class="btn pg-mx-mini-btn" data-pg-matrix-use="${esc(row.id)}">${isAct ? "Active" : "Use"}</button>` +
          `  </div>` +
          `</div>`
        );
      })
      .join("");

    inspectorHost.innerHTML =
      `<div class="pg-card-head">` +
      `  <div>` +
      `    <h3 class="pg-card-title">${esc(refRow.label)}</h3>` +
      `    <div class="pg-muted-note">${esc(refRow.lineage)} · ${esc(refRow.foundry)}</div>` +
      `  </div>` +
      `  <button type="button" class="btn" data-pg-matrix-use="${esc(refRow.id)}">${activeIds.has(refRow.id) ? "Active" : "Use Font"}</button>` +
      `</div>` +
      `<div class="pg-widget-row" style="margin-bottom:8px">` +
      `  <span class="file-header-badge file-header-badge-compact">${refRow.vf ? `VF ${refRow.wMin}–${refRow.wMax}` : `fixed ${refRow.wMin}–${refRow.wMax}`}</span>` +
      (refRow.hasOpsz ? `<span class="file-header-badge file-header-badge-compact" data-tone="info">opsz</span>` : "") +
      tnumFlag +
      (refRow.role !== "mono" && !refRow.hasItalic
        ? `<span class="file-header-badge file-header-badge-compact" data-tone="warning">no italic</span>`
        : "") +
      `</div>` +
      `<div class="pg-anatomy-strip">` +
      `  <span class="file-header-badge file-header-badge-compact">a: ${refRow.aStory}-story</span>` +
      `  <span class="file-header-badge file-header-badge-compact">g: ${refRow.gStory}-story</span>` +
      `  <span class="file-header-badge file-header-badge-compact">e-eye ${(refRow.eEyeY ?? 0.59).toFixed(2)} (${(refRow.eEyeRatio ?? 0.28).toFixed(2)})</span>` +
      `  <span class="file-header-badge file-header-badge-compact">c-open ${(refRow.cAperture ?? 0.42).toFixed(2)}</span>` +
      `  <span class="file-header-badge file-header-badge-compact">o-sq ${(refRow.oSquareness ?? 0.81).toFixed(3)}</span>` +
      `</div>` +
      `<div class="pg-sim-bars">${barsHtml}</div>` +
      `<h4 class="pg-group-title" style="margin:12px 0 6px">Closest Same-Role Neighbors (glyph geometry + metrics)</h4>` +
      `<div class="pg-sim-neighbors">${neighborsHtml}</div>`;
  };

  const renderHarmony = (refRow, activeIds) => {
    if (!harmonyHost) {
      return;
    }
    const activeSans = allRows.find((r) => r.id === tuner.state.sans);
    const activeSerif = allRows.find((r) => r.id === tuner.state.serif);
    const activeMono = allRows.find((r) => r.id === tuner.state.mono);

    let trioHtml = "";
    if (activeSans && activeSerif && activeMono) {
      const ss = computePairingScore(activeSans, activeSerif);
      const sm = computePairingScore(activeSans, activeMono);
      const rm = computePairingScore(activeSerif, activeMono);
      const avg = Math.round((ss.score + sm.score + rm.score) / 3);
      const tone = avg >= 85 ? "info" : avg >= 72 ? "" : "warning";
      const tips = [rm.tip, sm.tip, ss.tip].filter(Boolean);
      const monoStyle = `font-family:${esc(activeMono.stack)};font-stretch:${esc(activeMono.option.stretch || "100%")};font-variation-settings:${esc(activeMono.option.variation || "normal")};font-feature-settings:var(--font-mono-features, normal)`;
      trioHtml =
        `<div class="pg-harmony-trio">` +
        `  <div class="pg-harmony-trio-meta">` +
        `    <div class="pg-harmony-trio-head">` +
        `      <span class="pg-group-title">Active Trio Harmony</span>` +
        `      <span class="file-header-badge file-header-badge-compact"${tone ? ` data-tone="${tone}"` : ""}>${avg}% overall</span>` +
        `    </div>` +
        `    <div class="pg-muted-note">${esc(activeSans.label)} + ${esc(activeSerif.label)} + ${esc(activeMono.label)}</div>` +
        `    <div class="pg-harmony-pairs">` +
        `      <span class="file-header-badge file-header-badge-compact">Sans↔Serif ${ss.score}%</span>` +
        `      <span class="file-header-badge file-header-badge-compact">Sans↔Mono ${sm.score}%</span>` +
        `      <span class="file-header-badge file-header-badge-compact">Serif↔Mono ${rm.score}%</span>` +
        `    </div>` +
        (tips.length > 0 ? `<div class="pg-muted-note">${esc(tips[0])}</div>` : "") +
        `  </div>` +
        `  <div class="pg-harmony-trio-specimen">` +
        `    <div class="pg-harmony-spec-h3" style="font-family:${esc(activeSans.stack)}">Heading 3 — Rhythm, Aperture &amp; e-Eye Harmony</div>` +
        `    <div class="pg-harmony-spec-prose" style="font-family:${esc(activeSerif.stack)}">Prose sets <em>agceos</em> beside inline <code style="${monoStyle}">resolve_fontset(id)</code> and <code style="${monoStyle}">0O1lI =&gt; 21,353</code>.</div>` +
        `    <div class="pg-harmony-spec-code" style="${monoStyle}">const harmony = scoreGlyphGeometry("aegco", sans, serif, mono);</div>` +
        `  </div>` +
        `</div>`;
    }

    if (!refRow) {
      harmonyHost.innerHTML = trioHtml;
      return;
    }

    const roleTitles = { sans: "UI Sans", serif: "Document Serif", mono: "Monospace" };
    const otherRoles = ["sans", "serif", "mono"].filter((r) => r !== refRow.role);

    const colsHtml = otherRoles
      .map((targetRole) => {
        const candidates = allRows
          .filter((r) => {
            if (r.role !== targetRole) return false;
            if (onlyVF && !r.vf) return false;
            if (onlyOpsz && !r.hasOpsz) return false;
            if (onlyLight && !r.hasLight) return false;
            if (onlyItalic && !r.hasItalic) return false;
            if (onlyCalm && r.personality > 2.6) return false;
            if (targetRole !== "serif" && onlyCleanTnum && !r.cleanTnum && !(r.option.overrides?.length > 0)) {
              return false;
            }
            if (targetRole !== "serif" && onlyZeroBold && !r.zeroBoldShift) return false;
            return true;
          })
          .map((r) => ({ row: r, ...computePairingScore(refRow, r) }))
          .sort((a, b) => b.score - a.score)
          .slice(0, 8);

        for (const c of candidates) {
          void tuner.loadOptionFont(c.row.option);
        }

        const itemsHtml =
          candidates.length === 0
            ? `<div class="notice">No ${roleTitles[targetRole]} fonts match the active filters.</div>`
            : candidates
                .map(({ row, score, reasons, tip }) => {
                  const isAct = activeIds.has(row.id);
                  const cStretch = row.option.stretch || "100%";
                  const cFvs = row.option.variation || "normal";
                  const cFeats =
                    row.id === tuner.state.mono
                      ? "var(--font-mono-features, normal)"
                      : row.option.feature_settings || "normal";
                  const rStretch = refRow.option.stretch || "100%";
                  const rFvs = refRow.option.variation || "normal";
                  const rFeats =
                    refRow.id === tuner.state.mono
                      ? "var(--font-mono-features, normal)"
                      : refRow.option.feature_settings || "normal";
                  let specimenHtml = "";
                  if (refRow.role === "serif" && row.role === "mono") {
                    specimenHtml = `<span style="font-family:${esc(refRow.stack)}">agceos prose </span><code style="font-family:${esc(row.stack)};font-stretch:${esc(cStretch)};font-variation-settings:${esc(cFvs)};font-feature-settings:${esc(cFeats)}">agceos 0O1lI {}</code>`;
                  } else if (refRow.role === "mono" && row.role === "serif") {
                    specimenHtml = `<span style="font-family:${esc(row.stack)}">agceos <em>italic H2</em> </span><code style="font-family:${esc(refRow.stack)};font-stretch:${esc(rStretch)};font-variation-settings:${esc(rFvs)};font-feature-settings:${esc(rFeats)}">agceos 0O1lI {}</code>`;
                  } else if (refRow.role === "sans" && row.role === "mono") {
                    specimenHtml = `<span style="font-family:${esc(refRow.stack)};font-weight:var(--weight-medium)">UI Heading </span><code style="font-family:${esc(row.stack)};font-stretch:${esc(cStretch)};font-variation-settings:${esc(cFvs)};font-feature-settings:${esc(cFeats)}">agceos 0O1lI {}</code>`;
                  } else if (refRow.role === "mono" && row.role === "sans") {
                    specimenHtml = `<span style="font-family:${esc(row.stack)};font-weight:var(--weight-medium)">UI Heading </span><code style="font-family:${esc(refRow.stack)};font-stretch:${esc(rStretch)};font-variation-settings:${esc(rFvs)};font-feature-settings:${esc(rFeats)}">agceos 0O1lI {}</code>`;
                  } else {
                    const sansR = refRow.role === "sans" ? refRow : row;
                    const serifR = refRow.role === "serif" ? refRow : row;
                    specimenHtml = `<span style="font-family:${esc(sansR.stack)};font-weight:var(--weight-medium)">H3 Sans · </span><span style="font-family:${esc(serifR.stack)}">agceos prose · <em>italic H2 slant</em></span>`;
                  }
                  const fauxBadge =
                    row.role === "serif" && !row.hasItalic
                      ? `<span class="file-header-badge file-header-badge-compact" data-tone="warning">faux italic</span>`
                      : "";
                  return (
                    `<div class="pg-harmony-item" data-active="${isAct}">` +
                    `  <div class="pg-harmony-item-top">` +
                    `    <div class="pg-harmony-item-left">` +
                    `      <button type="button" class="pg-sim-neighbor-name" data-pg-matrix-ref="${esc(row.id)}">${esc(row.label)}</button>` +
                    `      <span class="file-header-badge file-header-badge-compact" data-tone="info">${score}%</span>` +
                    `      <span class="file-header-badge file-header-badge-compact">${row.vf ? `VF ${row.wMin}–${row.wMax}` : `fix ${row.wMin}–${row.wMax}`}</span>` +
                    fauxBadge +
                    `    </div>` +
                    `    <button type="button" class="btn pg-mx-mini-btn" data-pg-matrix-use="${esc(row.id)}">${isAct ? "Active" : "Apply"}</button>` +
                    `  </div>` +
                    `  <div class="pg-harmony-item-specimen">${specimenHtml}</div>` +
                    `  <div class="pg-muted-note">${esc(reasons.join(" · ") || "balanced geometry")}${tip ? ` · ${esc(tip)}` : ""}</div>` +
                    `</div>`
                  );
                })
                .join("");

        return (
          `<div class="pg-harmony-col">` +
          `  <h4 class="pg-group-title">Best-Fitting ${roleTitles[targetRole]} for ${esc(refRow.label)}</h4>` +
          itemsHtml +
          `</div>`
        );
      })
      .join("");

    harmonyHost.innerHTML =
      `<div class="pg-card-head">` +
      `  <h3 class="pg-card-title">Cross-Role Typographic Harmony &amp; Pairing Finder</h3>` +
      `  <span class="pg-muted-note">Respects Matrix filters (VF, True Italic, Calm, opsz) · Moderate VF bias · Penalizes faux italics &amp; excessive quirkiness</span>` +
      `</div>` +
      trioHtml +
      `<div class="pg-harmony-cols">${colsHtml}</div>`;
  };

  const renderBody = () => {
    const pool = getRolePool();
    const refRow = getRefRow(pool);
    const simMap = computeSimilarityMap(pool, refRow);
    const activeIds = new Set([tuner.state.sans, tuner.state.serif, tuner.state.mono]);

    const filtered = pool.filter((r) => {
      if (selectedLineages.length > 0 && !selectedLineages.includes(r.lineage)) return false;
      if (onlyVF && !r.vf) return false;
      if (onlyOpsz && !r.hasOpsz) return false;
      if (onlyLight && !r.hasLight) return false;
      if (onlyItalic && !r.hasItalic) return false;
      if (onlyCalm && r.personality > 2.6) return false;
      if (onlyCleanTnum && !r.cleanTnum && !(r.option.overrides?.length > 0)) return false;
      if (onlyZeroBold && !r.zeroBoldShift) return false;
      if (search) {
        const hay = `${r.label} ${r.lineage} ${r.foundry} ${r.note}`.toLowerCase();
        if (!hay.includes(search)) return false;
      }
      return true;
    });

    const lineages = [...new Set(pool.map((r) => r.lineage))];
    const palette = getLineagePalette();
    const lineageColors = new Map(
      lineages.map((l, i) => [l, palette[i % palette.length]]),
    );

    if (legendHost) {
      legendHost.innerHTML = lineages
        .map(
          (l) =>
            `<span class="pg-legend-item"><span class="pg-legend-dot" style="background:${lineageColors.get(l)}"></span>${esc(l)}</span>`,
        )
        .join("");
    }
    if (plotHost) {
      plotHost.innerHTML =
        filtered.length > 0
          ? renderScatterSvg(filtered, refRow, activeIds, simMap, xAxis, yAxis, lineageColors, esc)
          : `<div class="notice">No fonts match the active filters.</div>`;
    }

    renderInspector(pool, refRow, simMap, activeIds);
    renderHarmony(refRow, activeIds);

    if (countBadge) {
      countBadge.textContent = `${filtered.length} / ${pool.length}`;
    }

    const sorted = [...filtered].sort((a, b) => {
      const av = sortKey === "sim" ? (simMap.get(a.id) ?? 0) : a[sortKey];
      const bv = sortKey === "sim" ? (simMap.get(b.id) ?? 0) : b[sortKey];
      let cmp = 0;
      if (typeof av === "string" || typeof bv === "string") {
        cmp = String(av).localeCompare(String(bv));
      } else {
        cmp = Number(av) - Number(bv);
      }
      return sortDir === "asc" ? cmp : -cmp;
    });

    if (liveSpecimens) {
      for (const r of sorted) {
        void tuner.loadOptionFont(r.option);
      }
    }

    const cols = [
      ["label", "Font"],
      ["sim", "Match"],
      ["lineage", "Lineage"],
      ["wMin", "Weights"],
      ["charWidth", "Width"],
      ["xHeight", "x-H"],
      ["color", "Color"],
      ["num21353", 'tnum "21k"'],
      ["cleanTnum", "Numerals & Flags"],
      ["clarity", "I/l/1"],
      ["contrast", "Ctr"],
      ["warmth", "Wrm"],
      ["personality", "Chr"],
    ];

    const thead =
      `<thead><tr>` +
      cols
        .map(([key, label]) => {
          const arrow = sortKey === key ? (sortDir === "asc" ? " ↑" : " ↓") : "";
          const numCls = ["sim", "charWidth", "xHeight", "color", "num21353", "clarity", "contrast", "warmth", "personality"].includes(key)
            ? ' class="num"'
            : "";
          return `<th${numCls}><button type="button" class="pg-sort-btn" data-pg-sort="${key}">${esc(label)}${arrow}</button></th>`;
        })
        .join("") +
      `<th>Actions</th></tr></thead>`;

    const tbody =
      `<tbody>` +
      sorted
        .map((r) => {
          const sim = simMap.get(r.id) ?? 0;
          const isAct = activeIds.has(r.id);
          const isRef = refRow && r.id === refRow.id;
          const flags = [];
          if (r.hasOpsz) flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="info">opsz</span>`);
          if (r.option.overrides?.length > 0) {
            flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="info">num fix ✓</span>`);
          } else if (r.tnumWidePunct) flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="warning">wide , .</span>`);
          else if (!r.tnumUniform) flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="warning">uneven</span>`);
          else if (r.zeroBoldShift) flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="info">tnum ✓</span>`);
          else flags.push(`<span class="file-header-badge file-header-badge-compact">tnum +bΔ</span>`);
          if (r.role !== "mono" && !r.hasItalic) {
            flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="warning">faux ital</span>`);
          }
          if (!r.hasLight) {
            flags.push(`<span class="file-header-badge file-header-badge-compact">≥${r.wMin}</span>`);
          }
          const specimenFeatures =
            r.role === "mono"
              ? `;font-feature-settings:${esc(
                  r.id === tuner.state.mono
                    ? "var(--font-mono-features, normal)"
                    : r.option.feature_settings || "normal",
                )}`
              : "";
          const specimen = liveSpecimens
            ? `<div class="pg-mx-specimen" style="font-family:${esc(r.stack)}${specimenFeatures}">Hamburgefonstiv · 21,353 · 14.8% · Il1| O0</div>`
            : "";
          return (
            `<tr class="${isRef ? "pg-mx-row-ref" : ""}${isAct ? " pg-mx-row-active" : ""}">` +
            `  <td><div class="pg-mx-name">${esc(r.label)}</div><div class="pg-muted-note">${esc(r.foundry)}</div>${specimen}</td>` +
            `  <td class="num"><strong>${sim}%</strong></td>` +
            `  <td><span class="pg-legend-dot" style="background:${lineageColors.get(r.lineage) || "var(--link)"}"></span> ${esc(r.lineage)}</td>` +
            `  <td>${r.vf ? `VF ${r.wMin}–${r.wMax}` : `fix ${r.wMin}–${r.wMax}`}</td>` +
            `  <td class="num">${r.charWidth.toFixed(3)}</td>` +
            `  <td class="num">${r.xHeight.toFixed(3)}</td>` +
            `  <td class="num">${r.color.toFixed(3)}</td>` +
            `  <td class="num">${r.num21353.toFixed(2)}em</td>` +
            `  <td><div class="pg-mx-flags">${flags.join("")}</div></td>` +
            `  <td class="num">${r.clarity}</td>` +
            `  <td class="num">${r.contrast.toFixed(1)}</td>` +
            `  <td class="num">${r.warmth.toFixed(1)}</td>` +
            `  <td class="num">${r.personality.toFixed(1)}</td>` +
            `  <td class="pg-mx-actions">` +
            `    <button type="button" class="btn pg-mx-mini-btn" data-pg-matrix-use="${esc(r.id)}">${isAct ? "Active" : "Use"}</button>` +
            `    <button type="button" class="btn pg-mx-mini-btn" data-pg-matrix-ref="${esc(r.id)}">${isRef ? "Ref" : "Sim"}</button>` +
            `  </td>` +
            `</tr>`
          );
        })
        .join("") +
      `</tbody>`;

    if (tableHost) {
      tableHost.innerHTML = `<table class="data-table pg-matrix-table">${thead}${tbody}</table>`;
    }
  };

  window.addEventListener("playground:state", () => {
    if (tuner.state.tab === "matrix") {
      renderBody();
    }
  });

  renderBody();
}
