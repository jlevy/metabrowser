// Font Matrix & Design-Space Similarity Explorer.
// Surfaces Chrome-measured metrics (opsz 16, weight 400) + typographic design dimensions
// across all playground fonts with filtering, multi-column sorting, a 2D SVG similarity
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
  { key: "italicAngle", label: "Italic Slant Angle (°)", short: "Slant", min: 0, max: 19, fmt: (v) => (v > 0 ? `${v.toFixed(1)}°` : "faux"), low: "Upright / Faux", high: "Steep Cursive" },
  { key: "num21353", label: 'Tabular "21,353" (em)', short: 'tnum "21k"', min: 2.50, max: 4.50, fmt: (v) => `${v.toFixed(2)}em`, low: "Tight Tables", high: "Wide Tables" },
  { key: "clarity", label: "I/l/1 & 0/O Clarity", short: "I/l/1", min: 0, max: 65, fmt: (v) => `${Math.round(v)}`, low: "Similar", high: "Distinct" },
];

const SCORING_FACTORS = [
  { id: "proportions", label: "Proportions", tip: "x-height and x/cap optical size match" },
  { id: "anatomy", label: "Anatomy", tip: "e-eye, c-aperture, o-bowl, and a/g story structure" },
  { id: "slant", label: "Italic Slant", tip: "Measured italic stem angle agreement and true italic check" },
  { id: "colorWidth", label: "Ink & Width", tip: "Page gray (ink density) and horizontal set-width rhythm" },
  { id: "toneLineage", label: "Tone & Lineage", tip: "Warmth contrast, calm restraint, stress-axis lineage, superfamily" },
  { id: "vfBias", label: "VF Bias", tip: "Moderate +3 VF / +1.5 opsz bonus (uncheck for pure typographic harmony)" },
];

const DEFAULT_FACTORS = {
  proportions: true,
  anatomy: true,
  slant: true,
  colorWidth: true,
  toneLineage: true,
  vfBias: true,
};

const SIM_DIMS = [
  { key: "xHeight", weight: 1.05, factor: "proportions" },
  { key: "cAperture", weight: 1.65, factor: "anatomy" },
  { key: "oSquareness", weight: 1.35, factor: "anatomy" },
  { key: "eEyeY", weight: 1.1, factor: "anatomy" },
  { key: "eEyeRatio", weight: 1.0, factor: "anatomy" },
  { key: "oAspect", weight: 1.0, factor: "anatomy" },
  { key: "gStory", weight: 1.05, factor: "anatomy" },
  { key: "italicAngle", weight: 1.0, factor: "slant" },
  { key: "charWidth", weight: 1.1, factor: "colorWidth" },
  { key: "color", weight: 0.85, factor: "colorWidth" },
  { key: "contrast", weight: 0.9, factor: "toneLineage" },
  { key: "warmth", weight: 1.0, factor: "toneLineage" },
  { key: "personality", weight: 0.9, factor: "toneLineage" },
];

const MAP_PRESETS = [
  { id: "character", label: "Character (Warmth × Distinctiveness)", x: "warmth", y: "personality" },
  { id: "anatomy", label: "Glyph Anatomy (c-Aperture × o-Squareness)", x: "cAperture", y: "oSquareness" },
  { id: "density", label: "Optical Density (Width × x-Height)", x: "charWidth", y: "xHeight" },
  { id: "tables", label: "Tables & Ink (tnum × Page Color)", x: "num21353", y: "color" },
  { id: "italics", label: "Italics & Proportion (Slant × x-Height)", x: "italicAngle", y: "xHeight" },
];

function groupSubScore(groupTerms, penalty = 0) {
  if (groupTerms.length === 0) {
    return 100;
  }
  const wSum = groupTerms.reduce((acc, [, w]) => acc + w, 0);
  const sqSum = groupTerms.reduce((acc, [v, w]) => acc + w * Math.min(v, 2.2) ** 2, 0);
  const rms = Math.sqrt(sqSum / wSum);
  return Math.max(15, Math.min(99, Math.round((1 - rms * 0.5) * 100 - penalty)));
}

function computePairingScore(a, b, factors = DEFAULT_FACTORS) {
  const f = { ...DEFAULT_FACTORS, ...factors };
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

  // Measured italic slant agreement (H2 italic serif vs H4 italic sans, plus inline italics).
  // Browsers synthesize ~14 deg faux oblique when a face lacks a true italic.
  const effSlantA = a.hasItalic && a.italicAngle > 0 ? a.italicAngle : 14.0;
  const effSlantB = b.hasItalic && b.italicAngle > 0 ? b.italicAngle : 14.0;
  const slantDelta = Math.abs(effSlantA - effSlantB);
  const dSlant = slantDelta / (isSansSerif ? 4.2 : 5.2);
  const fauxSerif = b.role === "serif" && !b.hasItalic;
  const fauxSans = b.role === "sans" && !b.hasItalic;
  const italicPen = fauxSerif ? 14 : fauxSans ? 5 : 0;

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

  const groupTerms = {
    proportions: [
      [dXCap, 1.45],
      [dXH, 1.25],
    ],
    anatomy: [
      [dEyeY, 1.05],
      [dEyeR, 0.85],
      [dAper, isSansSerif ? 0.75 : 1.6],
      [dOSq, isSansSerif ? 1.0 : 1.35],
      [dOAsp, 0.8],
      [aStoryPen, 0.65],
      [gStoryPen, 0.75],
    ],
    slant: [[dSlant, isSansSerif ? 1.35 : 0.8]],
    colorWidth: [
      [dColor, 1.15],
      [dWidth, 0.95],
    ],
    toneLineage: [
      [dWarm, 1.2],
      [dPers, isSansSerif ? 1.55 : 0.9],
      ...(isSansSerif ? [[dLin, 1.35]] : []),
    ],
  };

  const breakdown = {
    proportions: groupSubScore(groupTerms.proportions),
    anatomy: groupSubScore(groupTerms.anatomy),
    slant: groupSubScore(groupTerms.slant, italicPen),
    colorWidth: groupSubScore(groupTerms.colorWidth),
    toneLineage: groupSubScore(groupTerms.toneLineage),
  };

  let activeTerms = [];
  for (const key of ["proportions", "anatomy", "slant", "colorWidth", "toneLineage"]) {
    if (f[key]) {
      activeTerms = activeTerms.concat(groupTerms[key]);
    }
  }
  const hasMetricFactors = activeTerms.length > 0;
  if (!hasMetricFactors) {
    activeTerms = Object.values(groupTerms).flat();
  }
  const wSum = activeTerms.reduce((acc, [, w]) => acc + w, 0);
  const sqSum = activeTerms.reduce((acc, [v, w]) => acc + w * Math.min(v, 2.2) ** 2, 0);
  const rms = Math.sqrt(sqSum / wSum);

  const sameSuper = Boolean(a.superfamily && a.superfamily === b.superfamily);
  const superBonus = f.toneLineage && sameSuper ? 10 : 0;
  // Moderate bias toward variable fonts (+3 VF, +1.5 opsz), toggleable via VF Bias checkbox.
  const vfBonus = f.vfBias ? (b.vf ? 3 : 0) + (b.hasOpsz ? 1.5 : 0) : 0;
  const appliedItalicPen = f.slant ? italicPen : 0;
  const score = Math.max(
    18,
    Math.min(99, Math.round((1 - rms * 0.55) * 100 + superBonus + vfBonus - appliedItalicPen)),
  );

  const reasons = [];
  if (sameSuper) {
    reasons.push(`same superfamily (${a.superfamily})`);
  }
  if (fauxSerif) {
    reasons.push("faux italic only");
  }
  if (f.slant && a.hasItalic && b.hasItalic && slantDelta <= 1.5 && reasons.length < 3) {
    reasons.push(`matched slant (${b.italicAngle.toFixed(1)}°)`);
  }
  if (f.vfBias && b.vf && b.hasOpsz && reasons.length < 3) {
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
  if (fauxSerif) {
    tip = "Ships no true italic — italic H2s and emphasis will use faux oblique (~14°)";
  } else if (isSansSerif && a.hasItalic && b.hasItalic && slantDelta >= 5.0) {
    tip = `Slant gap ${slantDelta.toFixed(1)}° (${a.italicAngle.toFixed(1)}° vs ${b.italicAngle.toFixed(1)}°) — italic H2 and H4 lean at noticeably different angles`;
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

  return { score, reasons: reasons.slice(0, 3), tip, sameSuper, breakdown, slantDelta };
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

function computeSimilarityMap(pool, refRow, factors = DEFAULT_FACTORS) {
  const map = new Map();
  if (!refRow || pool.length === 0) {
    return map;
  }
  const f = { ...DEFAULT_FACTORS, ...factors };
  let activeDims = SIM_DIMS.filter((d) => f[d.factor]);
  if (activeDims.length === 0) {
    activeDims = SIM_DIMS;
  }
  const bounds = {};
  for (const d of activeDims) {
    const vals = pool.map((r) => Number(r[d.key]));
    const lo = Math.min(...vals);
    const hi = Math.max(...vals);
    bounds[d.key] = { lo, span: Math.max(hi - lo, 1e-6) };
  }
  const totalWeight = activeDims.reduce((acc, d) => acc + d.weight, 0);
  for (const r of pool) {
    if (r.id === refRow.id) {
      map.set(r.id, 100);
      continue;
    }
    let sumSq = 0;
    for (const d of activeDims) {
      const b = bounds[d.key];
      const delta = (Number(r[d.key]) - Number(refRow[d.key])) / b.span;
      sumSq += d.weight * delta * delta;
    }
    const rms = Math.sqrt(sumSq / totalWeight);
    const lineageBonus = f.toneLineage && r.lineage === refRow.lineage ? 4 : 0;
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
  const roleTag = { sans: "Sans", serif: "Serif", mono: "Mono" };
  const fmtSlant = (row) =>
    row.hasItalic && row.italicAngle > 0 ? `${row.italicAngle.toFixed(1)}°` : "faux ~14°";

  let refId = tuner.state.sans || allRows[0]?.id || "";
  let roleFilter = "all";
  let selectedLineages = [];
  let search = "";
  let onlyVF = false;
  let onlyOpsz = false;
  let onlyLight = false;
  let onlyItalic = false;
  let onlyCalm = false;
  let onlyCleanTnum = false;
  let onlyZeroBold = false;
  let liveSpecimens = true;
  let xAxis = "warmth";
  let yAxis = "personality";
  let sortKey = "match";
  let sortDir = "desc";
  const scoringFactors = { ...DEFAULT_FACTORS };

  panel.innerHTML =
    `<div class="pg-card">` +
    `  <div class="pg-toolbar-strip pg-matrix-bar">` +
    `    <span class="pg-font-role">Compare to</span>` +
    `    <div class="pg-menu-slot pg-mx-ref-slot" id="pg-mx-ref"></div>` +
    `    <span class="pg-font-role">Show</span>` +
    `    <div id="pg-mx-role"></div>` +
    `    <input type="search" class="field pg-mx-search" id="pg-mx-search" placeholder="Filter by font, lineage, or foundry…">` +
    `  </div>` +
    `  <div class="pg-widget-row" id="pg-mx-filters"></div>` +
    `  <div class="pg-widget-row" id="pg-mx-lineages"></div>` +
    `  <div class="pg-factor-bar" id="pg-mx-factors" role="group" aria-label="Scoring factors"></div>` +
    `</div>` +
    `<div class="pg-card" id="pg-mx-trio"></div>` +
    `<div class="pg-card">` +
    `  <div class="pg-card-head">` +
    `    <h3 class="pg-card-title" id="pg-mx-table-title">Matches &amp; Scorecard <span class="file-header-badge file-header-badge-compact" id="pg-mx-count"></span></h3>` +
    `    <span class="pg-muted-note">Cross-role rows use holistic Harmony · Same-role rows use design Similarity · Click any header to sort</span>` +
    `  </div>` +
    `  <div class="pg-matrix-table-wrap" id="pg-mx-table"></div>` +
    `</div>` +
    `<div class="pg-matrix-top">` +
    `  <div class="pg-card pg-matrix-map-card">` +
    `    <div class="pg-card-head">` +
    `      <h3 class="pg-card-title">Design-Space Map</h3>` +
    `      <div class="pg-matrix-axis-controls">` +
    `        <div id="pg-mx-preset"></div>` +
    `        <div class="pg-menu-slot" id="pg-mx-x"></div>` +
    `        <span class="pg-muted-note">×</span>` +
    `        <div class="pg-menu-slot" id="pg-mx-y"></div>` +
    `      </div>` +
    `    </div>` +
    `    <div id="pg-mx-legend" class="pg-matrix-legend"></div>` +
    `    <div id="pg-mx-plot" class="pg-matrix-plot"></div>` +
    `    <p class="pg-muted-note" style="margin:6px 0 0">Click any font dot to set it as the Compare-to reference; dashed lines connect to its 3 top matches in view.</p>` +
    `  </div>` +
    `  <div class="pg-card pg-matrix-sim-card" id="pg-mx-inspector"></div>` +
    `</div>`;

  const roleHost = panel.querySelector("#pg-mx-role");
  const refHost = panel.querySelector("#pg-mx-ref");
  const searchInput = panel.querySelector("#pg-mx-search");
  const filtersHost = panel.querySelector("#pg-mx-filters");
  const lineagesHost = panel.querySelector("#pg-mx-lineages");
  const factorsHost = panel.querySelector("#pg-mx-factors");
  const trioHost = panel.querySelector("#pg-mx-trio");
  const tableTitleEl = panel.querySelector("#pg-mx-table-title");
  const presetHost = panel.querySelector("#pg-mx-preset");
  const xHost = panel.querySelector("#pg-mx-x");
  const yHost = panel.querySelector("#pg-mx-y");
  const legendHost = panel.querySelector("#pg-mx-legend");
  const plotHost = panel.querySelector("#pg-mx-plot");
  const inspectorHost = panel.querySelector("#pg-mx-inspector");
  const tableHost = panel.querySelector("#pg-mx-table");

  const getRolePool = () =>
    roleFilter === "all" ? allRows : allRows.filter((r) => r.role === roleFilter);

  const getRefRow = () =>
    allRows.find((r) => r.id === refId) || allRows[0] || null;

  let paintRefMenu = () => {};
  if (refHost instanceof HTMLElement) {
    paintRefMenu = tuner.mountSingleMenu(
      refHost,
      {
        key: "pg-mx-ref-font",
        label: "Reference font",
        menuId: "pg-mx-ref-menu",
        getOptions: () =>
          allRows.map((r) => ({
            value: r.id,
            label: `${roleTag[r.role]} · ${r.label}`,
            tip: `${r.lineage} · ${r.foundry}`,
          })),
      },
      () => getRefRow()?.id || "",
      (picked) => {
        refId = picked;
        paintRefMenu();
        renderBody();
      },
    );
  }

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
      label: "Show role",
      layout: "joined",
      select: "one",
      value: roleFilter,
      options: [
        { value: "all", label: `All (${allRows.length})` },
        { value: "serif", label: `Serif (${counts.serif})` },
        { value: "sans", label: `Sans (${counts.sans})` },
        { value: "mono", label: `Mono (${counts.mono})` },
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
          paintRole();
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

  const paintFactors = () => {
    if (!factorsHost) {
      return;
    }
    factorsHost.innerHTML =
      `<span class="pg-font-role">Scoring factors</span>` +
      SCORING_FACTORS.map(
        (fac) =>
          `<label class="pg-factor-check" title="${esc(fac.tip)}">` +
          `  <input type="checkbox" data-pg-factor="${esc(fac.id)}"${scoringFactors[fac.id] ? " checked" : ""}>` +
          `  <span>${esc(fac.label)}</span>` +
          `</label>`,
      ).join("");
  };
  paintFactors();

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
        { value: "italics", label: "Italics" },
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
        refId = id;
        paintRefMenu();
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
          sortDir =
            key === "label" || key === "role" || key === "lineage" || key === "charWidth" || key === "num21353"
              ? "asc"
              : "desc";
        }
        renderBody();
      }
    }
  });

  panel.addEventListener("change", (event) => {
    const input = event.target instanceof HTMLInputElement ? event.target : null;
    if (!input) {
      return;
    }
    const factorId = input.getAttribute("data-pg-factor");
    if (factorId && Object.hasOwn(scoringFactors, factorId)) {
      scoringFactors[factorId] = input.checked;
      renderBody();
    }
  });

  const renderTrio = () => {
    if (!trioHost) {
      return;
    }
    const activeSans = allRows.find((r) => r.id === tuner.state.sans);
    const activeSerif = allRows.find((r) => r.id === tuner.state.serif);
    const activeMono = allRows.find((r) => r.id === tuner.state.mono);
    if (!activeSans || !activeSerif || !activeMono) {
      trioHost.innerHTML = "";
      return;
    }
    const ss = computePairingScore(activeSans, activeSerif, scoringFactors);
    const sm = computePairingScore(activeSans, activeMono, scoringFactors);
    const rm = computePairingScore(activeSerif, activeMono, scoringFactors);
    const avg = Math.round((ss.score + sm.score + rm.score) / 3);
    const tone = avg >= 85 ? "info" : avg >= 70 ? "" : "warning";
    const tips = [rm.tip, sm.tip, ss.tip].filter(Boolean);
    const monoStyle = `font-family:${esc(activeMono.stack)};font-stretch:${esc(activeMono.option.stretch || "100%")};font-variation-settings:${esc(activeMono.option.variation || "normal")};font-feature-settings:var(--font-mono-features, normal)`;
    trioHost.innerHTML =
      `<div class="pg-harmony-trio pg-harmony-trio-inline">` +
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
      `      <span class="file-header-badge file-header-badge-compact">Slant ${fmtSlant(activeSans)} / ${fmtSlant(activeSerif)} (Δ${ss.slantDelta.toFixed(1)}°)</span>` +
      `    </div>` +
      (tips.length > 0 ? `<div class="pg-muted-note">${esc(tips[0])}</div>` : "") +
      `  </div>` +
      `  <div class="pg-harmony-trio-specimen">` +
      `    <div class="pg-harmony-spec-h3" style="font-family:${esc(activeSans.stack)}">H3 Sans · <em style="font-family:${esc(activeSerif.stack)};font-weight:400">H2 Italic Serif (${fmtSlant(activeSerif)})</em> · <em>H4 Italic Sans (${fmtSlant(activeSans)})</em></div>` +
      `    <div class="pg-harmony-spec-prose" style="font-family:${esc(activeSerif.stack)}">Prose sets <em>agceos</em> beside inline <code style="${monoStyle}">resolve_fontset(id)</code> and <code style="${monoStyle}">0O1lI =&gt; 21,353</code>.</div>` +
      `    <div class="pg-harmony-spec-code" style="${monoStyle}">const harmony = scoreGlyphGeometry("aegco", sans, serif, mono);</div>` +
      `  </div>` +
      `</div>`;
  };

  const renderInspector = (refRow, activeIds) => {
    if (!inspectorHost) {
      return;
    }
    if (!refRow) {
      inspectorHost.innerHTML = `<div class="notice">Select a reference font to inspect its measured profile.</div>`;
      return;
    }
    const rolePool = allRows.filter((r) => r.role === refRow.role);
    const barDims = [
      { key: "charWidth", label: "Set Width", fmt: (v) => `${v.toFixed(3)}em` },
      { key: "xHeight", label: "x-Height", fmt: (v) => v.toFixed(3) },
      { key: "color", label: "Page Color", fmt: (v) => v.toFixed(3) },
      { key: "italicAngle", label: "Italic Slant", fmt: (v) => (v > 0 ? `${v.toFixed(1)}°` : "faux") },
      { key: "num21353", label: 'tnum "21,353"', fmt: (v) => `${v.toFixed(2)}em` },
      { key: "contrast", label: "Contrast", fmt: (v) => `${v.toFixed(1)}/5` },
      { key: "warmth", label: "Warmth", fmt: (v) => `${v.toFixed(1)}/5` },
      { key: "personality", label: "Character", fmt: (v) => `${v.toFixed(1)}/5` },
      { key: "clarity", label: "I/l/1 Clarity", fmt: (v) => `${v}` },
    ];
    const barsHtml = barDims
      .map((d) => {
        const vals = rolePool.map((r) => Number(r[d.key]));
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

    const tnumFlag =
      refRow.option.overrides?.length > 0
        ? `<span class="file-header-badge file-header-badge-compact" data-tone="info" title="${esc(refRow.option.overrides.map((o) => `${o.family} (${o.unicode_range}${o.size_adjust ? ` @ ${o.size_adjust}` : ""})`).join("; "))}">0–9: ${esc(refRow.option.overrides.map((o) => `${o.family}${o.size_adjust ? ` ${o.size_adjust}` : ""}`).join(", "))}</span>`
        : refRow.tnumWidePunct
          ? `<span class="file-header-badge file-header-badge-compact" data-tone="warning">wide tnum , .</span>`
          : !refRow.tnumUniform
            ? `<span class="file-header-badge file-header-badge-compact" data-tone="warning">uneven tnum</span>`
            : `<span class="file-header-badge file-header-badge-compact" data-tone="info">clean tnum</span>`;

    inspectorHost.innerHTML =
      `<div class="pg-card-head">` +
      `  <div>` +
      `    <h3 class="pg-card-title">${esc(refRow.label)} <span class="file-header-badge file-header-badge-compact">${roleTag[refRow.role]}</span></h3>` +
      `    <div class="pg-muted-note">${esc(refRow.lineage)} · ${esc(refRow.foundry)}</div>` +
      `  </div>` +
      `  <button type="button" class="btn" data-pg-matrix-use="${esc(refRow.id)}">${activeIds.has(refRow.id) ? "Active" : "Apply"}</button>` +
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
      `  <span class="file-header-badge file-header-badge-compact">slant ${fmtSlant(refRow)}</span>` +
      `  <span class="file-header-badge file-header-badge-compact">e-eye ${(refRow.eEyeY ?? 0.59).toFixed(2)} (${(refRow.eEyeRatio ?? 0.28).toFixed(2)})</span>` +
      `  <span class="file-header-badge file-header-badge-compact">c-open ${(refRow.cAperture ?? 0.42).toFixed(2)}</span>` +
      `  <span class="file-header-badge file-header-badge-compact">o-sq ${(refRow.oSquareness ?? 0.81).toFixed(3)}</span>` +
      `</div>` +
      `<div class="pg-sim-bars">${barsHtml}</div>` +
      `<p class="pg-muted-note" style="margin:10px 0 0">${esc(refRow.note)}</p>`;
  };

  const effectiveStack = (row) => {
    if (row.option.overrides?.length > 0 && typeof tuner.roleStackWithOverrides === "function") {
      void tuner.ensureRoleOverridesLoaded?.(row.role, row.option);
      return tuner.roleStackWithOverrides(row.role, row.option);
    }
    return row.stack;
  };

  const renderPairedSpecimen = (refRow, row) => {
    const cStack = effectiveStack(row);
    const rStack = refRow ? effectiveStack(refRow) : "";
    const cStretch = row.option.stretch || "100%";
    const cFvs = row.option.variation || "normal";
    const cFeats =
      row.id === tuner.state.mono
        ? "var(--font-mono-features, normal)"
        : row.option.feature_settings || "normal";
    if (!refRow || row.role === refRow.role) {
      const style =
        row.role === "mono"
          ? `font-family:${esc(cStack)};font-stretch:${esc(cStretch)};font-variation-settings:${esc(cFvs)};font-feature-settings:${esc(cFeats)}`
          : `font-family:${esc(cStack)}`;
      return (
        `<div class="pg-mx-specimen" style="${style}">Hamburgefonstiv · <em>italic (${fmtSlant(row)})</em> · 21,353 · Il1| O0</div>`
      );
    }
    const rStretch = refRow.option.stretch || "100%";
    const rFvs = refRow.option.variation || "normal";
    const rFeats =
      refRow.id === tuner.state.mono
        ? "var(--font-mono-features, normal)"
        : refRow.option.feature_settings || "normal";
    if (refRow.role === "serif" && row.role === "mono") {
      return `<div class="pg-mx-specimen"><span style="font-family:${esc(rStack)}">agceos prose </span><code style="font-family:${esc(cStack)};font-stretch:${esc(cStretch)};font-variation-settings:${esc(cFvs)};font-feature-settings:${esc(cFeats)}">agceos 0O1lI {}</code></div>`;
    }
    if (refRow.role === "mono" && row.role === "serif") {
      return `<div class="pg-mx-specimen"><span style="font-family:${esc(cStack)}">agceos <em>italic H2</em> </span><code style="font-family:${esc(rStack)};font-stretch:${esc(rStretch)};font-variation-settings:${esc(rFvs)};font-feature-settings:${esc(rFeats)}">agceos 0O1lI {}</code></div>`;
    }
    if (refRow.role === "sans" && row.role === "mono") {
      return `<div class="pg-mx-specimen"><span style="font-family:${esc(rStack)};font-weight:var(--weight-medium)">UI Heading </span><code style="font-family:${esc(cStack)};font-stretch:${esc(cStretch)};font-variation-settings:${esc(cFvs)};font-feature-settings:${esc(cFeats)}">agceos 0O1lI {}</code></div>`;
    }
    if (refRow.role === "mono" && row.role === "sans") {
      return `<div class="pg-mx-specimen"><span style="font-family:${esc(cStack)};font-weight:var(--weight-medium)">UI Heading </span><code style="font-family:${esc(rStack)};font-stretch:${esc(rStretch)};font-variation-settings:${esc(rFvs)};font-feature-settings:${esc(rFeats)}">agceos 0O1lI {}</code></div>`;
    }
    const sansR = refRow.role === "sans" ? refRow : row;
    const serifR = refRow.role === "serif" ? refRow : row;
    const sansStack = effectiveStack(sansR);
    const serifStack = effectiveStack(serifR);
    return (
      `<div class="pg-mx-specimen"><span style="font-family:${esc(sansStack)};font-weight:var(--weight-medium)">H3 Sans · </span><span style="font-family:${esc(serifStack)}">The quick agceos prose</span></div>` +
      `<div class="pg-harmony-item-slant">` +
      `  <em style="font-family:${esc(serifStack)}">H2 Serif (${fmtSlant(serifR)})</em>` +
      `  <span class="pg-muted-note">·</span>` +
      `  <em style="font-family:${esc(sansStack)}">H4 Sans (${fmtSlant(sansR)})</em>` +
      `</div>`
    );
  };

  const renderBody = () => {
    const pool = getRolePool();
    const refRow = getRefRow();
    const activeIds = new Set([tuner.state.sans, tuner.state.serif, tuner.state.mono]);
    if (refRow) {
      void tuner.loadOptionFont(refRow.option);
    }

    // Unified match map for every font against refRow:
    // - Same role -> design-space similarity (governed by checked scoringFactors)
    // - Different role -> holistic cross-role pairing harmony (governed by checked scoringFactors)
    const sameRolePool = refRow ? allRows.filter((r) => r.role === refRow.role) : [];
    const sameRoleSimMap = refRow
      ? computeSimilarityMap(sameRolePool, refRow, scoringFactors)
      : new Map();
    const matchInfoMap = new Map();
    const matchScoreMap = new Map();
    for (const r of allRows) {
      if (!refRow) {
        matchInfoMap.set(r.id, { score: 0, note: "", breakdownHtml: "" });
        matchScoreMap.set(r.id, 0);
      } else if (r.id === refRow.id) {
        matchInfoMap.set(r.id, { score: 100, note: "Reference font", breakdownHtml: "" });
        matchScoreMap.set(r.id, 100);
      } else if (r.role === refRow.role) {
        const sim = sameRoleSimMap.get(r.id) ?? 0;
        const deltas = describeDeltas(r, refRow);
        matchInfoMap.set(r.id, {
          score: sim,
          note: deltas.join(" · ") || "close same-role neighbor",
          breakdownHtml: "",
        });
        matchScoreMap.set(r.id, sim);
      } else {
        const paired = computePairingScore(refRow, r, scoringFactors);
        const parts = [
          scoringFactors.proportions ? `Prop ${paired.breakdown.proportions}` : "",
          scoringFactors.anatomy ? `Anat ${paired.breakdown.anatomy}` : "",
          scoringFactors.slant ? `Slant ${paired.breakdown.slant} (Δ${paired.slantDelta.toFixed(1)}°)` : "",
          scoringFactors.colorWidth ? `Ink ${paired.breakdown.colorWidth}` : "",
          scoringFactors.toneLineage ? `Tone ${paired.breakdown.toneLineage}` : "",
        ].filter(Boolean);
        matchInfoMap.set(r.id, {
          score: paired.score,
          note: `${paired.reasons.join(" · ") || "balanced geometry"}${paired.tip ? ` · ${paired.tip}` : ""}`,
          breakdownHtml: parts.join(" · "),
        });
        matchScoreMap.set(r.id, paired.score);
      }
    }

    const filtered = pool.filter((r) => {
      if (selectedLineages.length > 0 && !selectedLineages.includes(r.lineage)) return false;
      if (onlyVF && !r.vf) return false;
      if (onlyOpsz && !r.hasOpsz) return false;
      if (onlyLight && !r.hasLight) return false;
      if (onlyItalic && !r.hasItalic) return false;
      if (onlyCalm && r.personality > 2.6) return false;
      if (onlyCleanTnum && r.role !== "serif" && !r.cleanTnum && !(r.option.overrides?.length > 0)) {
        return false;
      }
      if (onlyZeroBold && r.role !== "serif" && !r.zeroBoldShift) return false;
      if (search) {
        const hay = `${r.label} ${r.role} ${r.lineage} ${r.foundry} ${r.note}`.toLowerCase();
        if (!hay.includes(search)) return false;
      }
      return true;
    });

    const lineages = [...new Set(pool.map((r) => r.lineage))];
    const palette = getLineagePalette();
    const lineageColors = new Map(
      lineages.map((l, i) => [l, palette[i % palette.length]]),
    );

    renderTrio();

    if (tableTitleEl) {
      const refLabel = refRow ? `${refRow.label} (${roleTag[refRow.role]})` : "All Fonts";
      const showLabel = roleFilter === "all" ? "All Roles" : roleTag[roleFilter];
      tableTitleEl.innerHTML =
        `Matches for ${esc(refLabel)} — ${esc(showLabel)} ` +
        `<span class="file-header-badge file-header-badge-compact" id="pg-mx-count">${filtered.length} / ${pool.length}</span>`;
    }

    const sorted = [...filtered].sort((a, b) => {
      const av = sortKey === "match" ? (matchScoreMap.get(a.id) ?? 0) : a[sortKey];
      const bv = sortKey === "match" ? (matchScoreMap.get(b.id) ?? 0) : b[sortKey];
      let cmp = 0;
      if (typeof av === "string" || typeof bv === "string") {
        cmp = String(av).localeCompare(String(bv));
      } else {
        cmp = Number(av) - Number(bv);
      }
      return sortDir === "asc" ? cmp : -cmp;
    });

    if (liveSpecimens) {
      for (const r of sorted.slice(0, 24)) {
        void tuner.loadOptionFont(r.option);
      }
    }

    const cols = [
      ["label", "Font & Preview"],
      ["role", "Role"],
      ["match", "Match"],
      ["lineage", "Lineage"],
      ["wMin", "Weights"],
      ["charWidth", "Width"],
      ["xHeight", "x-H"],
      ["color", "Color"],
      ["italicAngle", "Slant"],
      ["num21353", 'tnum "21k"'],
      ["cleanTnum", "Flags"],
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
          const numCls = ["match", "charWidth", "xHeight", "color", "italicAngle", "num21353", "clarity", "contrast", "warmth", "personality"].includes(key)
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
          const info = matchInfoMap.get(r.id) || { score: 0, note: "", breakdownHtml: "" };
          const isAct = activeIds.has(r.id);
          const isRef = refRow && r.id === refRow.id;
          const flags = [];
          if (r.hasOpsz) flags.push(`<span class="file-header-badge file-header-badge-compact" data-tone="info">opsz</span>`);
          if (r.option.overrides?.length > 0) {
            const ovNames = r.option.overrides.map((o) => o.family).join(", ");
            const ovTip = r.option.overrides
              .map((o) => `${o.family} (${o.unicode_range}${o.size_adjust ? ` @ ${o.size_adjust}` : ""})`)
              .join("; ");
            flags.push(
              `<span class="file-header-badge file-header-badge-compact" data-tone="info" title="${esc(ovTip)}">0–9: ${esc(ovNames)} ✓</span>`,
            );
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
          const specimen = liveSpecimens ? renderPairedSpecimen(refRow, r) : "";
          const breakdownLine = info.breakdownHtml
            ? `<div class="pg-harmony-breakdown">${esc(info.breakdownHtml)}</div>`
            : "";
          const noteLine = info.note
            ? `<div class="pg-muted-note pg-mx-match-note">${esc(info.note)}</div>`
            : "";
          const scoreTone =
            info.score >= 86 ? ' data-tone="info"' : info.score < 68 ? ' data-tone="warning"' : "";
          return (
            `<tr class="${isRef ? "pg-mx-row-ref" : ""}${isAct ? " pg-mx-row-active" : ""}">` +
            `  <td class="pg-mx-font-cell"><div class="pg-mx-name">${esc(r.label)} <span class="pg-muted-note" style="font-weight:400">· ${esc(r.foundry)}</span></div>${specimen}${breakdownLine}${noteLine}</td>` +
            `  <td><span class="file-header-badge file-header-badge-compact">${roleTag[r.role]}</span></td>` +
            `  <td class="num"><span class="file-header-badge file-header-badge-compact"${scoreTone}>${info.score}%</span></td>` +
            `  <td><span class="pg-legend-dot" style="background:${lineageColors.get(r.lineage) || "var(--link)"}"></span> ${esc(r.lineage)}</td>` +
            `  <td>${r.vf ? `VF ${r.wMin}–${r.wMax}` : `fix ${r.wMin}–${r.wMax}`}</td>` +
            `  <td class="num">${r.charWidth.toFixed(3)}</td>` +
            `  <td class="num">${r.xHeight.toFixed(3)}</td>` +
            `  <td class="num">${r.color.toFixed(3)}</td>` +
            `  <td class="num">${r.hasItalic && r.italicAngle > 0 ? `${r.italicAngle.toFixed(1)}°` : "faux"}</td>` +
            `  <td class="num">${r.num21353.toFixed(2)}em</td>` +
            `  <td><div class="pg-mx-flags">${flags.join("")}</div></td>` +
            `  <td class="num">${r.clarity}</td>` +
            `  <td class="num">${r.contrast.toFixed(1)}</td>` +
            `  <td class="num">${r.warmth.toFixed(1)}</td>` +
            `  <td class="num">${r.personality.toFixed(1)}</td>` +
            `  <td class="pg-mx-actions">` +
            `    <button type="button" class="btn pg-mx-mini-btn" data-pg-matrix-use="${esc(r.id)}">${isAct ? "Active" : "Apply"}</button>` +
            `    <button type="button" class="btn pg-mx-mini-btn" data-pg-matrix-ref="${esc(r.id)}">${isRef ? "Ref" : "Compare"}</button>` +
            `  </td>` +
            `</tr>`
          );
        })
        .join("") +
      `</tbody>`;

    if (tableHost) {
      tableHost.innerHTML =
        sorted.length > 0
          ? `<table class="data-table pg-matrix-table">${thead}${tbody}</table>`
          : `<div class="notice">No fonts match the active filters.</div>`;
    }

    if (legendHost) {
      legendHost.innerHTML = lineages
        .map(
          (l) =>
            `<span class="pg-legend-item"><span class="pg-legend-dot" style="background:${lineageColors.get(l)}"></span>${esc(l)}</span>`,
        )
        .join("");
    }
    if (plotHost) {
      const plotRows =
        refRow && !filtered.some((r) => r.id === refRow.id)
          ? [refRow, ...filtered]
          : filtered;
      plotHost.innerHTML =
        plotRows.length > 0
          ? renderScatterSvg(plotRows, refRow, activeIds, matchScoreMap, xAxis, yAxis, lineageColors, esc)
          : `<div class="notice">No fonts match the active filters.</div>`;
    }

    renderInspector(refRow, activeIds);
  };

  window.addEventListener("playground:state", () => {
    if (tuner.state.tab === "matrix") {
      renderBody();
    }
  });

  renderBody();
}
