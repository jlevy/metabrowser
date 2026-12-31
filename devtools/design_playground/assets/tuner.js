// Font shortlists, on-demand Google Fonts loader, numeric variable-weight sliders,
// token tuners, live 1ex/1em optical metrics probe, URL hash sync, and CSS export.
// Dogfoods Metabrowser's filterControls (groupHtml, menuGroupHtml), disclosure toggles,
// and .file-header-badge primitives throughout.
(() => {
  const config = window.PLAYGROUND_CONFIG;
  const controls = window.metabrowser?.filterControls;
  const icons = window.MetabrowserIcons;
  if (!config || !controls || !icons) {
    return;
  }
  const { catalog } = config;
  const root = document.documentElement;

  const findFont = (role, id) =>
    catalog[role].find((item) => item.id === id) || catalog[role][0];

  const headings = Array.isArray(catalog.headings) ? catalog.headings : [];
  const CAPS_MODES = {
    normal: { transform: "none", caps: "normal", features: "normal", spacing: null },
    "small-caps": {
      transform: "none",
      caps: "small-caps",
      features: '"smcp" 1',
      spacing: "0.025em",
    },
    "all-small-caps": {
      transform: "none",
      caps: "all-small-caps",
      features: '"c2sc" 1, "smcp" 1',
      spacing: "0.03em",
    },
    uppercase: {
      transform: "uppercase",
      caps: "normal",
      features: "normal",
      spacing: "var(--kpress-caps-spacing, 0.021em)",
    },
  };

  const defaultState = () => {
    const state = {
      tab: "overview",
      theme: "light",
      readingFont: "serif",
      sans: "source-sans-3",
      serif: "pt-serif",
      mono: "platform-mono",
      monoFeatures: "",
      numerals: "tabular",
      ligatures: "off",
      checks: "on",
      guides: "off",
    };
    for (const w of catalog.weights) {
      state[w.id] = w.default;
    }
    for (const h of headings) {
      state[`${h.level}Face`] = h.default_face;
      state[`${h.level}Size`] = h.default_size;
      state[`${h.level}Weight`] = null;
      state[`${h.level}Style`] = h.default_style;
      state[`${h.level}Caps`] = h.default_caps;
      state[`${h.level}Tracking`] = null;
    }
    for (const s of catalog.scales) {
      state[s.id] = s.default;
    }
    return state;
  };

  function readHashState() {
    const state = defaultState();
    const raw = window.location.hash.replace(/^#/, "");
    if (!raw) {
      return state;
    }
    const params = new URLSearchParams(raw);
    for (const key of [
      "tab",
      "theme",
      "readingFont",
      "sans",
      "serif",
      "mono",
      "monoFeatures",
      "numerals",
      "ligatures",
      "checks",
      "guides",
    ]) {
      const val = params.get(key);
      if (val) {
        state[key] = val;
      }
    }
    for (const w of catalog.weights) {
      const rawWeight = params.get(w.id);
      if (rawWeight !== null && rawWeight !== "") {
        const num = Number(rawWeight);
        if (Number.isFinite(num) && num >= 100 && num <= 900) {
          state[w.id] = Math.round(num);
        }
      }
    }
    for (const h of headings) {
      const face = params.get(`${h.level}Face`);
      if (face === "prose" || face === "sans") {
        state[`${h.level}Face`] = face;
      }
      const szRaw = params.get(`${h.level}Size`);
      if (szRaw !== null && szRaw !== "") {
        const szNum = Number(szRaw);
        if (Number.isFinite(szNum) && szNum >= 0.8 && szNum <= 2.6) {
          state[`${h.level}Size`] = szNum;
        }
      }
      const wRaw = params.get(`${h.level}Weight`);
      if (wRaw !== null && wRaw !== "") {
        const wNum = Number(wRaw);
        if (Number.isFinite(wNum) && wNum >= 100 && wNum <= 900) {
          state[`${h.level}Weight`] = Math.round(wNum);
        }
      }
      const style = params.get(`${h.level}Style`);
      if (style === "auto" || style === "normal" || style === "italic") {
        state[`${h.level}Style`] = style;
      }
      const caps = params.get(`${h.level}Caps`);
      if (caps && Object.hasOwn(CAPS_MODES, caps)) {
        state[`${h.level}Caps`] = caps;
      }
      const trRaw = params.get(`${h.level}Tracking`);
      if (trRaw !== null && trRaw !== "") {
        const trNum = Number(trRaw);
        if (Number.isFinite(trNum) && trNum >= -0.05 && trNum <= 0.15) {
          state[`${h.level}Tracking`] = trNum;
        }
      }
    }
    for (const s of catalog.scales) {
      const num = Number(params.get(s.id));
      if (Number.isFinite(num) && num >= s.min && num <= s.max) {
        state[s.id] = num;
      }
    }
    return state;
  }

  function writeHashState(state) {
    const defaults = defaultState();
    const params = new URLSearchParams();
    for (const [key, val] of Object.entries(state)) {
      if (val !== null && String(val) !== String(defaults[key])) {
        params.set(key, String(val));
      }
    }
    const encoded = params.toString();
    const next = encoded ? `#${encoded}` : window.location.pathname;
    window.history.replaceState(null, "", next);
  }

  function presetBaselineState(preset) {
    const base = defaultState();
    if (!preset) {
      return base;
    }
    base.sans = preset.sans;
    base.serif = preset.serif;
    base.mono = preset.mono;
    if (preset.weights) {
      for (const [k, v] of Object.entries(preset.weights)) {
        if (k in base) {
          base[k] = v;
        }
      }
    }
    if (preset.scales) {
      for (const [k, v] of Object.entries(preset.scales)) {
        if (k in base) {
          base[k] = v;
        }
      }
    }
    if (preset.headings) {
      for (const [lv, spec] of Object.entries(preset.headings)) {
        if (spec.face !== undefined) {
          base[`${lv}Face`] = spec.face;
        }
        if (spec.size !== undefined) {
          base[`${lv}Size`] = spec.size;
        }
        if (spec.weight !== undefined) {
          base[`${lv}Weight`] = spec.weight;
        }
        if (spec.style !== undefined) {
          base[`${lv}Style`] = spec.style;
        }
        if (spec.caps !== undefined) {
          base[`${lv}Caps`] = spec.caps;
        }
        if (spec.tracking !== undefined) {
          base[`${lv}Tracking`] = spec.tracking;
        }
      }
    }
    if (preset.numerals) {
      base.numerals = preset.numerals;
    }
    if (preset.ligatures) {
      base.ligatures = preset.ligatures;
    }
    base.monoFeatures =
      preset.monoFeatures !== undefined
        ? preset.monoFeatures
        : defaultMonoFeaturesFor(preset.mono, preset.sans);
    return base;
  }

  function defaultMonoFeaturesFor(monoId, sansId) {
    const mono = findFont("mono", monoId);
    if (!mono) {
      return "";
    }
    if (mono.story_features && typeof mono.story_features === "object") {
      const gStory = catalog.profiles?.[sansId]?.gStory;
      const key = gStory === 1 ? "g1" : gStory === 2 ? "g2" : "";
      if (key && Object.hasOwn(mono.story_features, key)) {
        return mono.story_features[key] || "";
      }
    }
    return mono.feature_settings || "";
  }

  const EXPLORE_PREFIX = "explore:";
  const WEIGHT_FIELD_MAP = [
    ["sans_light", "sansLight"],
    ["sans_regular", "uiNormal"],
    ["sans_medium", "uiMedium"],
    ["sans_bold", "uiBold"],
    ["prose_regular", "proseBody"],
    ["prose_headings", "proseHeading"],
    ["prose_bold", "proseBold"],
    ["mono_regular", "monoBody"],
    ["mono_bold", "monoBold"],
  ];
  const SYSTEM_ROLE_DEFAULTS = {
    sans: "system-sans",
    serif: "system-serif",
    mono: "platform-mono",
  };
  const GENERIC_SYSTEM_FAMILIES = {
    sans: new Set(["system-ui", "-apple-system", "blinkmacsystemfont", "sans-serif"]),
    serif: new Set(["ui-serif", "new york", "georgia", "serif"]),
    mono: new Set(["ui-monospace", "sf mono", "sfmono-regular", "monospace"]),
  };

  let registryFontsets = Array.isArray(config.fontsets) ? [...config.fontsets] : [];

  function emptyPreservedMeta() {
    return {
      id: null,
      label: "",
      description: "",
      hadExplicitHeadings: false,
      explicitHeadingLevels: new Set(),
      metrics: null,
      metricsRoles: { sans: null, serif: null },
      sizes: {
        body_px: 14,
        nav_px: 13,
        ui_small_px: 12,
        page_title_px: null,
      },
      roleExtras: { sans: null, serif: null, mono: null },
      headingLineHeights: {},
      headingRawSpacing: {},
      headingHydratedCaps: {},
    };
  }

  let preservedMeta = emptyPreservedMeta();
  let loadedBaselineState = null;

  function cleanFamilyName(name) {
    return String(name || "")
      .replace(/^["']|["']$/g, "")
      .replace(/\s+PG$/, "")
      .replace(/\s+Variable$/, "")
      .trim()
      .toLowerCase();
  }

  function cleanOptionFamily(opt) {
    return String(opt?.probe || "")
      .replace(/\s+PG$/, "")
      .replace(/\s+Variable$/, "")
      .trim();
  }

  function slugifyId(text) {
    const cleaned = String(text || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 32)
      .replace(/-+$/, "");
    return /^[a-z0-9]/.test(cleaned) ? cleaned : "custom-fontset";
  }

  function stripControlChars(text) {
    let out = "";
    for (const ch of String(text || "")) {
      const code = ch.charCodeAt(0);
      if (code >= 0x20 && code !== 0x7f) {
        out += ch;
      }
    }
    return out.trim();
  }

  function formatEm(num) {
    const val = Number(num);
    if (!Number.isFinite(val) || Math.abs(val) < 0.0005) {
      return "0em";
    }
    return `${val.toFixed(3).replace(/\.?0+$/, "")}em`;
  }

  function autoHeadingTracking(h, capsMode) {
    const capSpec = CAPS_MODES[capsMode] || CAPS_MODES.normal;
    if (capSpec.spacing === "var(--kpress-caps-spacing, 0.021em)") {
      return 0.021;
    }
    if (capSpec.spacing) {
      return parseFloat(capSpec.spacing);
    }
    return Number(h.default_tracking || 0);
  }

  function getRenderableFontsets() {
    return registryFontsets.filter((entry) => entry && entry.fontset != null);
  }

  function findRegistryEntry(id) {
    return getRenderableFontsets().find((entry) => entry.id === id) || null;
  }

  function findExplorePreset(id) {
    const raw = String(id || "");
    const stripped = raw.startsWith(EXPLORE_PREFIX) ? raw.slice(EXPLORE_PREFIX.length) : raw;
    return catalog.presets.find((p) => p.id === stripped) || null;
  }

  function defaultPresetId() {
    const renderable = getRenderableFontsets();
    const preferred =
      renderable.find((e) => e.id === "public") || renderable.find((e) => e.id === "kpress");
    if (preferred) {
      return preferred.id;
    }
    if (renderable[0]) {
      return renderable[0].id;
    }
    if (catalog.presets[0]) {
      return `${EXPLORE_PREFIX}${catalog.presets[0].id}`;
    }
    return "public";
  }

  function getPresetOptions() {
    const registryOpts = getRenderableFontsets().map((entry) => {
      const prefix = entry.builtin ? (entry.edited ? "edited · " : "") : "custom · ";
      return {
        value: entry.id,
        label: `${entry.label} [${prefix}${entry.status}]`,
        tip: entry.description || `${entry.id} (${entry.delivery})`,
      };
    });
    const exploreOpts = catalog.presets.map((p) => ({
      value: `${EXPLORE_PREFIX}${p.id}`,
      label: `Explore: ${p.label}`,
      tip: `Quick exploration pairing (${p.sans} / ${p.serif} / ${p.mono})`,
    }));
    return [...registryOpts, ...exploreOpts];
  }

  function loadedPresetLabel() {
    const reg = findRegistryEntry(loadedPresetId);
    if (reg) {
      return reg.label;
    }
    const exp = findExplorePreset(loadedPresetId);
    if (exp) {
      return exp.label;
    }
    return preservedMeta.label || loadedPresetId;
  }

  function cloneFontsetState(src) {
    const snap = {
      sans: src.sans,
      serif: src.serif,
      mono: src.mono,
      monoFeatures: src.monoFeatures,
      numerals: src.numerals,
      ligatures: src.ligatures,
    };
    for (const w of catalog.weights) {
      snap[w.id] = src[w.id];
    }
    for (const h of headings) {
      snap[`${h.level}Face`] = src[`${h.level}Face`];
      snap[`${h.level}Size`] = src[`${h.level}Size`];
      snap[`${h.level}Weight`] = src[`${h.level}Weight`];
      snap[`${h.level}Style`] = src[`${h.level}Style`];
      snap[`${h.level}Caps`] = src[`${h.level}Caps`];
      snap[`${h.level}Tracking`] = src[`${h.level}Tracking`];
    }
    for (const s of catalog.scales) {
      if (s.id !== "scrollbarWidth") {
        snap[s.id] = src[s.id];
      }
    }
    return snap;
  }

  function fontsetDiffersFrom(a, b) {
    const keys = ["sans", "serif", "mono", "monoFeatures", "numerals", "ligatures"];
    for (const w of catalog.weights) {
      keys.push(w.id);
    }
    for (const h of headings) {
      keys.push(
        `${h.level}Face`,
        `${h.level}Size`,
        `${h.level}Weight`,
        `${h.level}Style`,
        `${h.level}Caps`,
        `${h.level}Tracking`,
      );
    }
    for (const s of catalog.scales) {
      if (s.id !== "scrollbarWidth") {
        keys.push(s.id);
      }
    }
    return keys.some((k) => String(a[k] ?? "") !== String(b[k] ?? ""));
  }

  function matchOrRegisterRoleOption(role, roleSpec, delivery) {
    const list = catalog[role];
    if (!Array.isArray(list) || !roleSpec) {
      return catalog[role][0];
    }
    const specGoogle = roleSpec.google_css || null;
    const specFaces = Array.isArray(roleSpec.faces) ? roleSpec.faces : [];
    const hasFaces = specFaces.length > 0;
    const targetFam = cleanFamilyName(roleSpec.family);

    if (specGoogle) {
      const cssMatches = list.filter(
        (opt) => opt.google_css === specGoogle || opt.export_google_css === specGoogle,
      );
      if (cssMatches.length > 0) {
        const stretchMatch = roleSpec.stretch
          ? cssMatches.find((opt) => opt.stretch === roleSpec.stretch)
          : null;
        return stretchMatch || cssMatches[0];
      }
    } else if (hasFaces) {
      const specKey = specFaces
        .map((f) => f.url)
        .sort()
        .join("|");
      const faceMatch = list.find(
        (opt) =>
          Array.isArray(opt.faces) &&
          opt.faces.length > 0 &&
          opt.faces
            .map((f) => f.url)
            .sort()
            .join("|") === specKey,
      );
      if (faceMatch) {
        return faceMatch;
      }
    } else {
      const localMatch = list.find(
        (opt) =>
          !opt.google_css &&
          !opt.export_google_css &&
          (!Array.isArray(opt.faces) || opt.faces.length === 0) &&
          cleanFamilyName(opt.probe) === targetFam,
      );
      if (localMatch) {
        return localMatch;
      }
      if (
        delivery === "system" ||
        GENERIC_SYSTEM_FAMILIES[role]?.has(targetFam)
      ) {
        const sysDefault = list.find((opt) => opt.id === SYSTEM_ROLE_DEFAULTS[role]);
        if (
          sysDefault &&
          (GENERIC_SYSTEM_FAMILIES[role]?.has(targetFam) ||
            cleanFamilyName(sysDefault.probe) === targetFam)
        ) {
          return sysDefault;
        }
      }
    }

    const baseSlug = slugifyId(roleSpec.family).slice(0, 20);
    const baseId = `custom-${role}-${baseSlug}`;
    let id = baseId;
    let suffix = 2;
    while (list.some((opt) => opt.id === id)) {
      id = `${baseId}-${suffix++}`;
    }
    const cleanQuotedFam = String(roleSpec.family || "").replace(/^["']|["']$/g, "");
    const synthesized = {
      id,
      label: `${roleSpec.family} (imported)`,
      stack: `"${cleanQuotedFam}", ${roleSpec.fallback}`,
      fallback: roleSpec.fallback,
      source: specGoogle ? "google" : hasFaces ? "cdn" : "system",
      probe: roleSpec.family,
      google_css: specGoogle,
      faces: hasFaces
        ? specFaces.map((f) => ({
            url: f.url,
            weight: String(f.weight ?? "400"),
            style: f.style === "italic" ? "italic" : "normal",
            format: "woff2",
            ...(f.unicode_range ? { unicode_range: f.unicode_range } : {}),
            ...(f.license ? { license: f.license } : {}),
          }))
        : undefined,
      variable_weight: Boolean(roleSpec.variable_weight),
      stretch: roleSpec.stretch || undefined,
      feature_settings: roleSpec.feature_settings || undefined,
      note: "Imported from Fontset/v1",
    };
    list.push(synthesized);
    fontMenuPainters[role]?.();
    return synthesized;
  }

  function hydrateFromFontset(fontset, presetId) {
    if (!fontset || typeof fontset !== "object" || !fontset.roles) {
      return;
    }
    const base = defaultState();
    const keep = {
      tab: state.tab,
      theme: state.theme,
      readingFont: state.readingFont,
      checks: state.checks,
      guides: state.guides,
      scrollbarWidth: state.scrollbarWidth,
    };

    const meta = emptyPreservedMeta();
    meta.id = fontset.id || null;
    meta.label = fontset.label || "";
    meta.description = fontset.description || "";

    for (const role of ["sans", "serif", "mono"]) {
      const roleSpec = fontset.roles[role];
      const matched = matchOrRegisterRoleOption(role, roleSpec, fontset.delivery);
      base[role] = matched.id;
      meta.roleExtras[role] = roleSpec
        ? {
            optionId: matched.id,
            family: roleSpec.family,
            fallback: roleSpec.fallback,
            subsets: Array.isArray(roleSpec.subsets) ? [...roleSpec.subsets] : null,
            size_adjust: roleSpec.size_adjust ?? null,
            stretch: roleSpec.stretch ?? null,
            feature_settings: roleSpec.feature_settings ?? null,
            faceExtras: Array.isArray(roleSpec.faces)
              ? roleSpec.faces.map((f) => ({
                  url: f.url,
                  unicode_range: f.unicode_range ?? null,
                  license: f.license ?? null,
                }))
              : null,
            overrides:
              Array.isArray(roleSpec.overrides)
                ? roleSpec.overrides.map((ov) => ({
                    family: ov.family,
                    unicode_range: ov.unicode_range,
                    ...(ov.size_adjust ? { size_adjust: ov.size_adjust } : {}),
                    ...(ov.stretch ? { stretch: ov.stretch } : {}),
                    ...(ov.feature_settings ? { feature_settings: ov.feature_settings } : {}),
                    ...(ov.google_css ? { google_css: ov.google_css } : {}),
                    ...(Array.isArray(ov.subsets) && ov.subsets.length > 0
                      ? { subsets: [...ov.subsets] }
                      : {}),
                    ...(Array.isArray(ov.faces) && ov.faces.length > 0
                      ? { faces: ov.faces.map((f) => ({ ...f })) }
                      : {}),
                  }))
                : [],
            hasExplicitOverrides: true,
          }
        : null;
    }

    base.monoFeatures = fontset.roles.mono?.feature_settings || "";
    const parsedSerifSa = Number.parseFloat(String(fontset.roles.serif?.size_adjust || ""));
    if (Number.isFinite(parsedSerifSa) && parsedSerifSa >= 50 && parsedSerifSa <= 200) {
      base.serifSizeAdjust = parsedSerifSa;
    }
    const parsedMonoSa = Number.parseFloat(String(fontset.roles.mono?.size_adjust || ""));
    if (Number.isFinite(parsedMonoSa) && parsedMonoSa >= 50 && parsedMonoSa <= 200) {
      base.monoSizeAdjust = parsedMonoSa;
    }

    if (fontset.metrics && typeof fontset.metrics === "object") {
      meta.metrics = {
        sans_ex_height: Number(fontset.metrics.sans_ex_height),
        sans_char_advance: Number(fontset.metrics.sans_char_advance),
        serif_char_advance: Number(fontset.metrics.serif_char_advance),
      };
      meta.metricsRoles = { sans: base.sans, serif: base.serif };
    }

    if (fontset.sizes && typeof fontset.sizes === "object") {
      if (Number.isFinite(Number(fontset.sizes.body_px))) {
        meta.sizes.body_px = Number(fontset.sizes.body_px);
      }
      if (Number.isFinite(Number(fontset.sizes.nav_px))) {
        meta.sizes.nav_px = Number(fontset.sizes.nav_px);
      }
      if (Number.isFinite(Number(fontset.sizes.ui_small_px))) {
        meta.sizes.ui_small_px = Number(fontset.sizes.ui_small_px);
      }
      if (
        fontset.sizes.page_title_px !== null &&
        fontset.sizes.page_title_px !== undefined &&
        Number.isFinite(Number(fontset.sizes.page_title_px))
      ) {
        meta.sizes.page_title_px = Number(fontset.sizes.page_title_px);
      }
      if (Number.isFinite(Number(fontset.sizes.doc_body_px))) {
        base.docBodyPx = Number(fontset.sizes.doc_body_px);
      }
      if (Number.isFinite(Number(fontset.sizes.prose_line_height))) {
        base.proseLineHeight = Number(fontset.sizes.prose_line_height);
      }
      if (Number.isFinite(Number(fontset.sizes.label_caps_scale))) {
        base.labelCapsScale = Number(fontset.sizes.label_caps_scale);
      }
      if (Number.isFinite(Number(fontset.sizes.mono_block_px))) {
        base.monoBlockPx = Number(fontset.sizes.mono_block_px);
      }
      if (Number.isFinite(Number(fontset.sizes.inline_code_scale))) {
        base.inlineCodeScale = Number(fontset.sizes.inline_code_scale);
      }
      if (Number.isFinite(Number(fontset.sizes.code_block_scale))) {
        base.codeBlockScale = Number(fontset.sizes.code_block_scale);
      }
    }

    if (fontset.weights && typeof fontset.weights === "object") {
      for (const [schemaKey, stateKey] of WEIGHT_FIELD_MAP) {
        const raw = fontset.weights[schemaKey];
        if (raw !== null && raw !== undefined) {
          const num = Number(raw);
          if (Number.isFinite(num) && num >= 100 && num <= 900) {
            base[stateKey] = Math.round(num);
          }
        }
      }
    }

    const headingEntries =
      fontset.headings && typeof fontset.headings === "object" ? fontset.headings : {};
    for (const h of headings) {
      const lv = h.level;
      const spec = headingEntries[lv];
      if (!spec || typeof spec !== "object") {
        continue;
      }
      meta.explicitHeadingLevels.add(lv);
      if (spec.face === "prose" || spec.face === "sans") {
        base[`${lv}Face`] = spec.face;
      }
      if (spec.size !== null && spec.size !== undefined && Number.isFinite(Number(spec.size))) {
        base[`${lv}Size`] = Number(spec.size);
      }
      if (spec.weight !== null && spec.weight !== undefined) {
        const wNum = Number(spec.weight);
        if (Number.isFinite(wNum) && wNum >= 100 && wNum <= 900) {
          base[`${lv}Weight`] = Math.round(wNum);
        }
      } else {
        base[`${lv}Weight`] = null;
      }
      if (spec.style === "auto" || spec.style === "normal" || spec.style === "italic") {
        base[`${lv}Style`] = spec.style;
      }
      if (spec.caps && Object.hasOwn(CAPS_MODES, spec.caps)) {
        base[`${lv}Caps`] = spec.caps;
      }
      meta.headingHydratedCaps[lv] = base[`${lv}Caps`];
      if (spec.letter_spacing !== null && spec.letter_spacing !== undefined) {
        meta.headingRawSpacing[lv] = String(spec.letter_spacing);
        const emMatch = /^(-?(?:0|[0-9]+(?:\.[0-9]+)?))em$/.exec(
          String(spec.letter_spacing).trim(),
        );
        if (emMatch) {
          const parsedEm = Number(emMatch[1]);
          const autoTr = autoHeadingTracking(h, base[`${lv}Caps`]);
          base[`${lv}Tracking`] = Math.abs(parsedEm - autoTr) < 0.0005 ? null : parsedEm;
        } else {
          base[`${lv}Tracking`] = null;
        }
      } else {
        meta.headingRawSpacing[lv] = null;
        base[`${lv}Tracking`] = null;
      }
      if (
        spec.line_height !== null &&
        spec.line_height !== undefined &&
        Number.isFinite(Number(spec.line_height))
      ) {
        meta.headingLineHeights[lv] = Number(spec.line_height);
      }
    }
    meta.hadExplicitHeadings = meta.explicitHeadingLevels.size > 0;

    if (fontset.features && typeof fontset.features === "object") {
      if (
        fontset.features.numerals === "tabular" ||
        fontset.features.numerals === "proportional"
      ) {
        base.numerals = fontset.features.numerals;
      }
      if (typeof fontset.features.mono_ligatures === "boolean") {
        base.ligatures = fontset.features.mono_ligatures ? "on" : "off";
      }
    }

    preservedMeta = meta;
    Object.assign(state, base, keep);
    if (presetId !== undefined) {
      loadedPresetId = presetId;
    } else if (fontset.id) {
      loadedPresetId = fontset.id;
    }
    loadedBaselineState = cloneFontsetState(state);
  }

  function resolveCurrentMetrics(sans, serif) {
    const profiles = catalog.profiles || {};
    const pSans = profiles[sans.id] || {};
    const pSerif = profiles[serif.id] || {};
    const clamp = (val, lo, hi, fallback) => {
      const n = Number(val);
      if (!Number.isFinite(n)) {
        return fallback;
      }
      return Math.min(hi, Math.max(lo, n));
    };
    const usePreservedSans =
      preservedMeta.metrics !== null && preservedMeta.metricsRoles?.sans === sans.id;
    const usePreservedSerif =
      preservedMeta.metrics !== null && preservedMeta.metricsRoles?.serif === serif.id;
    return {
      sans_ex_height: clamp(
        usePreservedSans ? preservedMeta.metrics.sans_ex_height : pSans.xHeight,
        0.3,
        0.75,
        0.486,
      ),
      sans_char_advance: clamp(
        usePreservedSans ? preservedMeta.metrics.sans_char_advance : pSans.charWidth,
        0.3,
        0.7,
        0.43,
      ),
      serif_char_advance: clamp(
        usePreservedSerif ? preservedMeta.metrics.serif_char_advance : pSerif.charWidth,
        0.3,
        0.75,
        0.459,
      ),
    };
  }

  function activePresetId(current) {
    const match = catalog.presets.find(
      (p) => p.sans === current.sans && p.serif === current.serif && p.mono === current.mono,
    );
    return match ? `${EXPLORE_PREFIX}${match.id}` : null;
  }

  const loadedLinks = new Map();
  const installedFaceIds = new Set();
  const overrideStyleCache = new Map();
  const googleCssTextCache = new Map();
  const scaledFaceKeys = new Set();
  const statusEls = {};
  const roleWeightBadgeEls = {};
  const fontMenuPainters = {};
  const topControlPainters = [];
  let paintPresets = () => {};
  let syncHeadingControls = () => {};
  let syncMonoFeatureControls = () => {};
  const syncTopControls = () => {
    for (const paint of topControlPainters) {
      paint();
    }
  };

  const rawInitialHash = window.location.hash.replace(/^#/, "");
  const state = defaultState();
  let loadedPresetId = defaultPresetId();

  const initialEntry = findRegistryEntry(loadedPresetId);
  if (initialEntry?.fontset) {
    hydrateFromFontset(initialEntry.fontset, initialEntry.id);
  } else {
    const initialExplore = findExplorePreset(loadedPresetId);
    if (initialExplore) {
      Object.assign(state, presetBaselineState(initialExplore));
      loadedBaselineState = cloneFontsetState(state);
    }
  }
  if (rawInitialHash) {
    const hashed = readHashState();
    const defaults = defaultState();
    const params = new URLSearchParams(rawInitialHash);
    for (const key of Object.keys(hashed)) {
      if (params.has(key) || String(hashed[key] ?? "") !== String(defaults[key] ?? "")) {
        state[key] = hashed[key];
      }
    }
    const matchedExplore = activePresetId(state);
    if (
      matchedExplore &&
      loadedBaselineState &&
      (state.sans !== loadedBaselineState.sans ||
        state.serif !== loadedBaselineState.serif ||
        state.mono !== loadedBaselineState.mono)
    ) {
      const exp = findExplorePreset(matchedExplore);
      if (exp) {
        loadedPresetId = matchedExplore;
        loadedBaselineState = cloneFontsetState(presetBaselineState(exp));
      }
    }
  }

  function isPresetModified() {
    if (loadedBaselineState) {
      return fontsetDiffersFrom(state, loadedBaselineState);
    }
    const basePreset = findExplorePreset(loadedPresetId);
    if (!basePreset) {
      return true;
    }
    return fontsetDiffersFrom(state, presetBaselineState(basePreset));
  }

  function loadPreset(presetId) {
    if (!presetId || presetId === "__custom__") {
      return;
    }
    const isExploreExplicit = String(presetId).startsWith(EXPLORE_PREFIX);
    if (!isExploreExplicit) {
      const regEntry = findRegistryEntry(presetId);
      if (regEntry?.fontset) {
        hydrateFromFontset(regEntry.fontset, regEntry.id);
        syncTopControls();
        syncDrawerInputs();
        applyState();
        return;
      }
    }
    const preset = findExplorePreset(presetId);
    if (!preset) {
      return;
    }
    loadedPresetId = `${EXPLORE_PREFIX}${preset.id}`;
    preservedMeta = emptyPreservedMeta();
    const base = presetBaselineState(preset);
    const keep = {
      tab: state.tab,
      theme: state.theme,
      readingFont: state.readingFont,
      checks: state.checks,
      guides: state.guides,
      scrollbarWidth: state.scrollbarWidth,
    };
    Object.assign(state, base, keep);
    loadedBaselineState = cloneFontsetState(state);
    syncTopControls();
    syncDrawerInputs();
    applyState();
  }

  function cssStr(value) {
    return String(value).replace(/\\/g, "\\\\").replace(/"/g, '\\"');
  }

  function installFontFaces(option) {
    if (!Array.isArray(option.faces) || option.faces.length === 0) {
      return;
    }
    const rules = [];
    for (const face of option.faces) {
      const key = `${option.id}|${face.style || "normal"}|${face.weight}|${face.url}`;
      if (installedFaceIds.has(key)) {
        continue;
      }
      installedFaceIds.add(key);
      const fmt = face.format || "woff2";
      const unicodeLine = face.unicode_range
        ? `  unicode-range: ${face.unicode_range};\n`
        : "";
      rules.push(
        `@font-face {\n` +
          `  font-family: "${cssStr(option.probe)}";\n` +
          `  font-style: ${face.style || "normal"};\n` +
          `  font-display: swap;\n` +
          `  font-weight: ${face.weight};\n` +
          `  src: url("${cssStr(face.url)}") format("${cssStr(fmt)}");\n` +
          unicodeLine +
          `}`,
      );
    }
    if (rules.length === 0) {
      return;
    }
    let style = document.getElementById("pg-font-faces");
    if (!style) {
      style = document.createElement("style");
      style.id = "pg-font-faces";
      document.head.append(style);
    }
    style.append(document.createTextNode(`\n${rules.join("\n")}\n`));
  }

  function setStatus(role, text, tone) {
    const el = statusEls[role];
    if (!el) {
      return;
    }
    el.textContent = text;
    if (tone) {
      el.dataset.tone = tone;
    } else {
      delete el.dataset.tone;
    }
  }

  function hasLoadedFace(probe) {
    if (!document.fonts) {
      return false;
    }
    const probeLower = probe.toLowerCase();
    for (const face of document.fonts) {
      const fam = String(face.family || "")
        .replace(/^["']|["']$/g, "")
        .toLowerCase();
      if (fam === probeLower && face.status === "loaded") {
        return true;
      }
    }
    return false;
  }

  function describeFontWeights(option) {
    if (option.source === "system") {
      return option.variable_weight ? "system · var" : "system · fixed";
    }
    const probeLower = option.probe.toLowerCase();
    const matched = [];
    if (document.fonts) {
      for (const face of document.fonts) {
        const fam = String(face.family || "")
          .replace(/^["']|["']$/g, "")
          .toLowerCase();
        if (fam === probeLower) {
          matched.push(face);
        }
      }
    }
    const normalFaces = matched.filter((f) => (f.style || "normal") === "normal");
    const sourceFaces = normalFaces.length > 0 ? normalFaces : matched;
    const rangeFaces = sourceFaces.filter((f) => /^\d+\s+\d+$/.test(String(f.weight).trim()));
    if (rangeFaces.length > 0) {
      let minLo = Infinity;
      let maxHi = -Infinity;
      for (const rf of rangeFaces) {
        const [lo, hi] = String(rf.weight).trim().split(/\s+/).map(Number);
        if (lo < minLo) {
          minLo = lo;
        }
        if (hi > maxHi) {
          maxHi = hi;
        }
      }
      const prefix = option.source === "bundled" ? "bundled · " : "";
      return `${prefix}var ${minLo}–${maxHi}`;
    }
    const fixedSet = new Set();
    for (const f of sourceFaces) {
      const w = String(f.weight || "").trim();
      if (/^\d+$/.test(w)) {
        fixedSet.add(Number(w));
      } else if (w === "normal") {
        fixedSet.add(400);
      } else if (w === "bold") {
        fixedSet.add(700);
      }
    }
    if (fixedSet.size === 0 && Array.isArray(option.faces)) {
      for (const f of option.faces) {
        const w = String(f.weight).trim();
        if (/^\d+\s+\d+$/.test(w)) {
          const [lo, hi] = w.split(/\s+/);
          return `var ${lo}–${hi}`;
        }
        const n = Number(w);
        if (Number.isFinite(n)) {
          fixedSet.add(n);
        }
      }
    }
    if (fixedSet.size > 0) {
      const sorted = [...fixedSet].sort((a, b) => a - b);
      const prefix = option.source === "bundled" ? "bundled · " : "";
      return `${prefix}fixed ${sorted.join(",")}`;
    }
    if (option.source === "bundled") {
      return option.variable_weight ? "bundled · var" : "bundled · fixed";
    }
    return option.variable_weight ? "var" : "fixed";
  }

  function isLimitedWeightFace(option) {
    const desc = describeFontWeights(option);
    if (desc.includes("var")) {
      return false;
    }
    const nums = desc.match(/\d{3}/g);
    return !nums || nums.length <= 2;
  }

  function refreshWeightCapabilities() {
    const activeByGroup = {
      sans: findFont("sans", state.sans),
      serif:
        state.readingFont === "sans"
          ? findFont("sans", state.sans)
          : findFont("serif", state.serif),
      mono: findFont("mono", state.mono),
    };
    for (const [group, opt] of Object.entries(activeByGroup)) {
      const desc = describeFontWeights(opt);
      const badgeEl = roleWeightBadgeEls[group];
      const limited = isLimitedWeightFace(opt);
      if (badgeEl) {
        badgeEl.textContent = desc;
        badgeEl.dataset.tone = limited ? "warning" : "info";
        badgeEl.title = limited
          ? `${opt.label} only ships fixed weights (${desc}); intermediate slider values snap to the nearest shipped weight.`
          : `${opt.label} supports ${desc}.`;
      }
      for (const row of document.querySelectorAll(`[data-pg-weight-group="${group}"] .pg-slider-row`)) {
        row.setAttribute("data-fixed-hint", String(limited));
        if (limited) {
          row.setAttribute(
            "title",
            `Active face (${opt.label}) has ${desc} — pick a Variable Font (VF) to tune intermediate weights smoothly.`,
          );
        } else {
          row.removeAttribute("title");
        }
      }
    }
  }

  async function loadOptionFont(option) {
    if (option.source === "bundled") {
      try {
        await document.fonts.ready;
      } catch (_err) {
        // ignore
      }
      return true;
    }
    if (option.source === "system") {
      return true;
    }
    const sample = "Hamburgefonstiv 0123456789";
    if (option.source === "cdn" && Array.isArray(option.faces) && option.faces.length > 0) {
      installFontFaces(option);
      const weights = [
        ...new Set(
          option.faces.map((f) => {
            const w = String(f.weight).trim();
            return /^\d+$/.test(w) ? w : "400";
          }),
        ),
      ];
      const primary = weights.includes("400") ? "400" : weights[0];
      try {
        await Promise.race([
          document.fonts.load(`${primary} 16px "${option.probe}"`, sample),
          new Promise((resolve) => setTimeout(resolve, 4500)),
        ]);
        for (const w of weights) {
          if (w !== primary) {
            void document.fonts.load(`${w} 16px "${option.probe}"`, sample).catch(() => {});
          }
        }
        return hasLoadedFace(option.probe) || document.fonts.check(`16px "${option.probe}"`, sample);
      } catch (_err) {
        return false;
      }
    }
    if (!option.google_css) {
      return true;
    }
    let promise = loadedLinks.get(option.google_css);
    if (!promise) {
      promise = new Promise((resolve) => {
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.href = option.google_css;
        link.onload = () => resolve(true);
        link.onerror = () => resolve(false);
        document.head.append(link);
      });
      loadedLinks.set(option.google_css, promise);
    }
    const ok = await promise;
    if (!ok) {
      return false;
    }
    try {
      await Promise.race([
        Promise.all([
          document.fonts.load(`400 16px "${option.probe}"`, sample),
          document.fonts.load(`700 16px "${option.probe}"`, sample),
        ]),
        new Promise((resolve) => setTimeout(resolve, 4500)),
      ]);
      if (!option.variable_weight) {
        for (const w of [300, 500, 600]) {
          void document.fonts.load(`${w} 16px "${option.probe}"`, sample).catch(() => {});
        }
      }
      return hasLoadedFace(option.probe) || document.fonts.check(`16px "${option.probe}"`, sample);
    } catch (_err) {
      return false;
    }
  }

  async function ensureFontLoaded(role, option) {
    const ovs = activeRoleOverrides(role, option);
    const ovSuffix =
      ovs.length > 0
        ? ` · ${ovs.map((o) => `0–9: ${o.family}${o.size_adjust ? ` ${o.size_adjust}` : ""}`).join("; ")}`
        : "";
    const statusEl = statusEls[role];
    if (statusEl) {
      statusEl.title =
        ovs.length > 0
          ? `Active glyph override: ${ovs.map((o) => `${o.family} (${o.unicode_range}${o.size_adjust ? ` @ ${o.size_adjust}` : ""})`).join("; ")}`
          : "";
    }
    if (option.source === "system") {
      setStatus(role, `${describeFontWeights(option)}${ovSuffix}`, ovs.length > 0 ? "info" : "");
      refreshWeightCapabilities();
      return;
    }
    if (option.source === "bundled") {
      await loadOptionFont(option);
      setStatus(role, `${describeFontWeights(option)}${ovSuffix}`, "info");
      refreshWeightCapabilities();
      return;
    }
    setStatus(role, "loading…", "warning");
    const ready = await loadOptionFont(option);
    if (ready) {
      setStatus(role, `${describeFontWeights(option)}${ovSuffix}`, "info");
    } else {
      setStatus(role, "fallback", "danger");
    }
    refreshWeightCapabilities();
    measureMetrics();
  }

  function setFont(role, id) {
    const opt = findFont(role, id);
    if (!opt) {
      return;
    }
    const prevSans = state.sans;
    state[role] = opt.id;
    if (role === "mono") {
      state.monoFeatures = defaultMonoFeaturesFor(opt.id, state.sans);
    } else if (role === "sans") {
      const curMono = findFont("mono", state.mono);
      if (
        curMono?.story_features &&
        String(state.monoFeatures || "").trim() === defaultMonoFeaturesFor(state.mono, prevSans)
      ) {
        state.monoFeatures = defaultMonoFeaturesFor(state.mono, opt.id);
      }
    }
    fontMenuPainters[role]?.();
    syncDrawerInputs();
    applyState();
  }

  function stepFont(role, delta) {
    const list = catalog[role];
    if (!Array.isArray(list) || list.length === 0) {
      return;
    }
    const idx = Math.max(
      0,
      list.findIndex((item) => item.id === state[role]),
    );
    const next = list[(idx + delta + list.length) % list.length];
    setFont(role, next.id);
  }

  function scheduleIdleMonoPreload() {
    const popular = catalog.mono.filter((o) => o.popular && o.source === "cdn");
    let i = 0;
    const idle = (fn) =>
      "requestIdleCallback" in window ? window.requestIdleCallback(fn, { timeout: 2500 }) : setTimeout(fn, 900);
    const next = () => {
      const opt = popular[i++];
      if (!opt) {
        return;
      }
      void loadOptionFont(opt).then(() => idle(next));
    };
    idle(next);
  }

  function activeRoleOverrides(role, opt) {
    const extra =
      preservedMeta.roleExtras[role]?.optionId === opt.id
        ? preservedMeta.roleExtras[role]
        : null;
    if (extra?.hasExplicitOverrides) {
      return Array.isArray(extra.overrides) ? extra.overrides : [];
    }
    return Array.isArray(opt?.overrides) && opt.overrides.length > 0
      ? opt.overrides
      : [];
  }

  function fnv1aHex(text) {
    let h = 0x811c9dc5;
    for (let i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h.toString(16).padStart(8, "0");
  }

  function overrideFamilyName(role, idx, ov) {
    // Include a deterministic hash over the complete override descriptor so edits to
    // stretch, feature_settings, subsets, URL, or faces never collide with cached styles.
    const digest = fnv1aHex(JSON.stringify(ov));
    const tag = slugifyId(ov.family || "override").slice(0, 18);
    return `PG Override ${role} ${idx} ${tag} ${digest}`;
  }

  function formatPercentStr(num) {
    const val = Number(num);
    if (!Number.isFinite(val)) {
      return "100%";
    }
    return `${val.toFixed(1).replace(/\.0$/, "")}%`;
  }

  function formatScaleVal(spec, val) {
    const n = Number(val);
    if (spec.id === "proseLineHeight") {
      return n.toFixed(2);
    }
    if (spec.id === "inlineCodeScale" || spec.id === "codeBlockScale") {
      return `${n.toFixed(3).replace(/0$/, "")}×`;
    }
    if (spec.unit === "%") {
      return formatPercentStr(n);
    }
    return spec.unit === "" ? `${n.toFixed(2)}×` : `${n}${spec.unit}`;
  }

  function roleScalePct(role) {
    if (role === "serif") {
      return Number(state.serifSizeAdjust ?? 100);
    }
    if (role === "mono") {
      return Number(state.monoSizeAdjust ?? 100);
    }
    return 100;
  }

  function parseUnicodeRanges(rangeStr) {
    if (!rangeStr || !String(rangeStr).trim()) {
      return [[0x0, 0x10ffff]];
    }
    const raw = [];
    for (const part of String(rangeStr).split(",")) {
      const tok = part.trim().toUpperCase();
      if (!tok.startsWith("U+")) {
        continue;
      }
      const body = tok.slice(2);
      if (body.includes("?")) {
        const lo = Number.parseInt(body.replaceAll("?", "0"), 16);
        const hi = Number.parseInt(body.replaceAll("?", "F"), 16);
        if (Number.isFinite(lo) && Number.isFinite(hi)) {
          raw.push([lo, hi]);
        }
      } else if (body.includes("-")) {
        const [a, b] = body.split("-", 2);
        const lo = Number.parseInt(a, 16);
        const hi = Number.parseInt(b, 16);
        if (Number.isFinite(lo) && Number.isFinite(hi)) {
          raw.push([Math.min(lo, hi), Math.max(lo, hi)]);
        }
      } else {
        const cp = Number.parseInt(body, 16);
        if (Number.isFinite(cp)) {
          raw.push([cp, cp]);
        }
      }
    }
    if (raw.length === 0) {
      return [[0x0, 0x10ffff]];
    }
    raw.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const merged = [raw[0].slice()];
    for (let i = 1; i < raw.length; i++) {
      const [lo, hi] = raw[i];
      const prev = merged[merged.length - 1];
      if (lo <= prev[1] + 1) {
        prev[1] = Math.max(prev[1], hi);
      } else {
        merged.push([lo, hi]);
      }
    }
    return merged;
  }

  function subtractUnicodeRanges(base, excluded) {
    if (!excluded || excluded.length === 0) {
      return base;
    }
    const out = [];
    for (const [bLo, bHi] of base) {
      let cur = bLo;
      for (const [eLo, eHi] of excluded) {
        if (eHi < cur) {
          continue;
        }
        if (eLo > bHi) {
          break;
        }
        if (eLo > cur) {
          out.push([cur, eLo - 1]);
        }
        cur = Math.max(cur, eHi + 1);
        if (cur > bHi) {
          break;
        }
      }
      if (cur <= bHi) {
        out.push([cur, bHi]);
      }
    }
    return out;
  }

  function formatUnicodeRanges(intervals) {
    return intervals
      .map(([lo, hi]) => {
        const a = lo.toString(16).toUpperCase().padStart(4, "0");
        const b = hi.toString(16).toUpperCase().padStart(4, "0");
        return lo === hi ? `U+${a}` : `U+${a}-${b}`;
      })
      .join(", ");
  }

  function overrideExcludeKey(overrides) {
    const joined = overrides
      .map((ov) => String(ov.unicode_range || "").trim())
      .filter(Boolean)
      .join(", ");
    return joined ? formatUnicodeRanges(parseUnicodeRanges(joined)) : "";
  }

  function scaledRoleFamilyName(role, opt, pct, excludeKey = "") {
    const suffix = excludeKey ? ` ex ${excludeKey}` : "";
    return `PG Scaled ${role} ${opt.id} ${formatPercentStr(pct)}${suffix}`;
  }

  function canLoadPrimaryAlias(opt) {
    return Boolean(
      opt.google_css || opt.export_google_css || (Array.isArray(opt.faces) && opt.faces.length > 0),
    );
  }

  function roleStackWithOverrides(role, opt) {
    const overrides = activeRoleOverrides(role, opt);
    const overrideParts = overrides.map((ov, idx) => `"${cssStr(overrideFamilyName(role, idx, ov))}"`);
    const pct = roleScalePct(role);
    const needsScale = Math.abs(pct - 100) >= 0.05;
    const excludeKey = overrideExcludeKey(overrides);
    const canAlias = canLoadPrimaryAlias(opt);
    // Put the primary face FIRST (with override codepoints subtracted from its unicode-range)
    // so WebKit resolves 1ex/1cap/line-box metrics from the primary face rather than an
    // override (mirrors src/metabrowser/fonts/css.py).
    if (canAlias && (needsScale || excludeKey)) {
      const primaryFam = `"${cssStr(scaledRoleFamilyName(role, opt, pct, excludeKey))}"`;
      const parts = [primaryFam, ...overrideParts];
      return `${parts.join(", ")}, ${opt.stack}`;
    }
    if (overrideParts.length === 0) {
      return opt.stack;
    }
    return `${overrideParts.join(", ")}, ${opt.stack}`;
  }

  function fetchGoogleCssText(url) {
    if (!googleCssTextCache.has(url)) {
      googleCssTextCache.set(
        url,
        fetch(url)
          .then((r) => (r.ok ? r.text() : null))
          .catch(() => null),
      );
    }
    return googleCssTextCache.get(url);
  }

  async function ensureRoleSizeAdjustLoaded(role, opt, pct) {
    const overrides = activeRoleOverrides(role, opt);
    const excludeKey = overrideExcludeKey(overrides);
    const needsScale = Math.abs(pct - 100) >= 0.05;
    if (!needsScale && !excludeKey) {
      return;
    }
    const fam = scaledRoleFamilyName(role, opt, pct, excludeKey);
    if (scaledFaceKeys.has(fam)) {
      return;
    }
    const excluded = excludeKey ? parseUnicodeRanges(excludeKey) : [];
    const pctStr = formatPercentStr(pct);
    const sizeAdjustDecl = needsScale ? `  size-adjust: ${pctStr};\n` : "";
    const rules = [];
    const cssUrl = opt.google_css || opt.export_google_css || null;
    if (Array.isArray(opt.faces) && opt.faces.length > 0) {
      for (const face of opt.faces) {
        let ur = face.unicode_range || "";
        if (excluded.length > 0) {
          const remaining = subtractUnicodeRanges(parseUnicodeRanges(ur), excluded);
          if (remaining.length === 0) {
            continue;
          }
          ur = formatUnicodeRanges(remaining);
        }
        rules.push(
          `@font-face {\n` +
            `  font-family: "${cssStr(fam)}";\n` +
            `  font-style: ${face.style || "normal"};\n` +
            `  font-display: swap;\n` +
            `  font-weight: ${face.weight || "400"};\n` +
            sizeAdjustDecl +
            `  src: url("${cssStr(face.url)}") format("${cssStr(face.format || "woff2")}");\n` +
            (ur ? `  unicode-range: ${ur};\n` : "") +
            `}`,
        );
      }
    } else if (cssUrl) {
      const cssText = await fetchGoogleCssText(cssUrl);
      if (!cssText) {
        return;
      }
      const re = /(?:\/\*\s*([a-z0-9-]+)\s*\*\/\s*)?@font-face\s*\{([^}]+)\}/gi;
      let match;
      while ((match = re.exec(cssText)) !== null) {
        const subset = match[1] ? match[1].toLowerCase() : null;
        if (subset && subset !== "latin") {
          continue;
        }
        const urMatch = match[2].match(/unicode-range\s*:\s*([^;]+);?/i);
        let urDecl = "";
        let body = match[2]
          .replace(/font-family\s*:[^;]+;?/gi, "")
          .replace(/size-adjust\s*:[^;]+;?/gi, "");
        if (excluded.length > 0) {
          const remaining = subtractUnicodeRanges(
            parseUnicodeRanges(urMatch ? urMatch[1] : ""),
            excluded,
          );
          if (remaining.length === 0) {
            continue;
          }
          body = body.replace(/unicode-range\s*:[^;]+;?/gi, "");
          urDecl = `\n  unicode-range: ${formatUnicodeRanges(remaining)};`;
        }
        body = body.trim();
        const normalizedBody = body.endsWith(";") ? body : `${body};`;
        rules.push(
          `@font-face {\n` +
            `  font-family: "${cssStr(fam)}";\n` +
            sizeAdjustDecl +
            `  ${normalizedBody}${urDecl}\n` +
            `}`,
        );
      }
    }
    if (rules.length === 0) {
      return;
    }
    scaledFaceKeys.add(fam);
    let style = document.getElementById("pg-role-scale-faces");
    if (!style) {
      style = document.createElement("style");
      style.id = "pg-role-scale-faces";
      document.head.append(style);
    }
    style.append(document.createTextNode(`\n${rules.join("\n")}\n`));
    void document.fonts
      ?.load(`400 16px "${fam}"`, "Hamburgefonstiv")
      .then(() => measureMetrics())
      .catch(() => {});
  }

  async function ensureRoleOverridesLoaded(role, opt) {
    const overrides = activeRoleOverrides(role, opt);
    if (overrides.length === 0) {
      return;
    }
    let style = document.getElementById("pg-override-faces");
    if (!style) {
      style = document.createElement("style");
      style.id = "pg-override-faces";
      document.head.append(style);
    }
    for (let idx = 0; idx < overrides.length; idx++) {
      const ov = overrides[idx];
      const fam = overrideFamilyName(role, idx, ov);
      if (overrideStyleCache.has(fam)) {
        continue;
      }
      const task = (async () => {
        const extraDecls = [
          `  unicode-range: ${ov.unicode_range};`,
          ov.size_adjust ? `  size-adjust: ${ov.size_adjust};` : "",
          ov.stretch ? `  font-stretch: ${ov.stretch};` : "",
          ov.feature_settings ? `  font-feature-settings: ${ov.feature_settings};` : "",
        ]
          .filter(Boolean)
          .join("\n");
        const rules = [];
        if (Array.isArray(ov.faces) && ov.faces.length > 0) {
          for (const face of ov.faces) {
            rules.push(
              `@font-face {\n` +
                `  font-family: "${cssStr(fam)}";\n` +
                `  font-style: ${face.style || "normal"};\n` +
                `  font-display: swap;\n` +
                `  font-weight: ${face.weight || "400"};\n` +
                `  src: url("${cssStr(face.url)}") format("woff2");\n` +
                `${extraDecls}\n` +
                `}`,
            );
          }
        } else if (ov.google_css) {
          try {
            const resp = await fetch(ov.google_css);
            if (!resp.ok) {
              overrideStyleCache.delete(fam);
              return;
            }
            const cssText = await resp.text();
            const subsets = new Set(
              Array.isArray(ov.subsets) && ov.subsets.length > 0 ? ov.subsets : ["latin"],
            );
            const re = /(?:\/\*\s*([a-z0-9-]+)\s*\*\/\s*)?@font-face\s*\{([^}]+)\}/gi;
            let match;
            while ((match = re.exec(cssText)) !== null) {
              const subset = match[1] ? match[1].toLowerCase() : null;
              if (subset && !subsets.has(subset)) {
                continue;
              }
              const body = match[2]
                .replace(/font-family\s*:[^;]+;?/gi, "")
                .replace(/unicode-range\s*:[^;]+;?/gi, "")
                .replace(/size-adjust\s*:[^;]+;?/gi, "")
                .trim();
              const normalizedBody = body.endsWith(";") ? body : `${body};`;
              rules.push(
                `@font-face {\n` +
                  `  font-family: "${cssStr(fam)}";\n` +
                  `  ${normalizedBody}\n` +
                  `${extraDecls}\n` +
                  `}`,
              );
            }
          } catch (_err) {
            overrideStyleCache.delete(fam);
            return;
          }
        }
        if (rules.length > 0) {
          style.append(document.createTextNode(`\n${rules.join("\n")}\n`));
          void document.fonts?.load(`400 16px "${fam}"`, "0123456789").catch(() => {});
        } else {
          overrideStyleCache.delete(fam);
        }
      })();
      overrideStyleCache.set(fam, task);
    }
  }

  function applyState() {
    root.dataset.theme = state.theme;
    // Match production Metabrowser `html[data-prose-font="sans"]` so toggling
    // Serif | Sans exercises the exact real app reading-font rules (upright h2, measure, prose).
    root.dataset.proseFont = state.readingFont;
    root.dataset.pgLigatures = state.ligatures;
    root.dataset.pgChecks = state.checks;
    root.dataset.pgGuides = state.guides;

    const sans = findFont("sans", state.sans);
    const serif = findFont("serif", state.serif);
    const mono = findFont("mono", state.mono);
    const sansStack = roleStackWithOverrides("sans", sans);
    const serifStack = roleStackWithOverrides("serif", serif);
    const monoStack = roleStackWithOverrides("mono", mono);
    const proseStack = state.readingFont === "sans" ? sansStack : serifStack;

    // Update every production chrome + KPress host font token so changing UI Sans,
    // Doc Serif, or Monospace reaches chrome, headings, tables, metadata, and prose alike.
    root.style.setProperty("--app-sans", sansStack);
    root.style.setProperty("--app-sans-kpress", sansStack);
    root.style.setProperty("--app-sans-system", sansStack);
    root.style.setProperty("--font-sans", sansStack);
    root.style.setProperty("--prose-sans-font", sansStack);
    root.style.setProperty("--kpress-host-font-sans", sansStack);
    root.style.setProperty("--kpress-host-font-body", sansStack);
    root.style.setProperty("--kpress-host-font-serif", serifStack);
    root.style.setProperty("--kpress-host-font-prose", proseStack);
    root.style.setProperty("--app-mono", monoStack);
    root.style.setProperty("--font-mono", monoStack);
    root.style.setProperty("--kpress-host-font-mono", monoStack);
    root.style.setProperty("--font-mono-stretch", mono.stretch || "100%");
    root.style.setProperty("--pg-mono-fvs", mono.variation || "normal");
    const featParts = [
      state.ligatures === "on"
        ? '"liga" 1, "clig" 1, "calt" 1, "dlig" 1'
        : '"liga" 0, "calt" 0',
    ];
    const customMonoFeats = String(state.monoFeatures || "").trim();
    if (customMonoFeats && customMonoFeats !== "normal") {
      featParts.push(customMonoFeats);
    }
    root.style.setProperty("--font-mono-features", featParts.join(", "));
    const metrics = resolveCurrentMetrics(sans, serif);
    root.style.setProperty("--font-sans-ex-height", String(metrics.sans_ex_height));
    root.style.setProperty("--sans-char-advance", String(metrics.sans_char_advance));
    root.style.setProperty(
      "--doc-char-advance",
      String(
        state.readingFont === "sans"
          ? metrics.sans_char_advance
          : metrics.serif_char_advance,
      ),
    );
    syncMonoFeatureControls();

    root.style.setProperty(
      "--tabular-numerals",
      state.numerals === "proportional" ? "proportional-nums" : "tabular-nums",
    );

    for (const w of catalog.weights) {
      root.style.setProperty(w.css_var, String(state[w.id]));
    }

    let headingsCustomized = false;
    const defaults = defaultState();
    for (const h of headings) {
      const lv = h.level;
      const face = state[`${lv}Face`];
      const size = Number(state[`${lv}Size`]);
      const explicitWeight = state[`${lv}Weight`];
      const styleMode = state[`${lv}Style`];
      const capsMode = state[`${lv}Caps`];
      const explicitTracking = state[`${lv}Tracking`];
      if (
        face !== defaults[`${lv}Face`] ||
        Math.abs(size - defaults[`${lv}Size`]) > 0.001 ||
        explicitWeight !== null ||
        styleMode !== defaults[`${lv}Style`] ||
        capsMode !== defaults[`${lv}Caps`] ||
        explicitTracking !== null
      ) {
        headingsCustomized = true;
      }
      root.style.setProperty(
        `--pg-${lv}-family`,
        face === "sans" ? "var(--kpress-font-sans)" : "var(--kpress-font-prose)",
      );
      root.style.setProperty(`--pg-${lv}-size`, size.toFixed(2));
      if (explicitWeight !== null) {
        root.style.setProperty(`--pg-${lv}-weight`, String(explicitWeight));
      } else {
        root.style.removeProperty(`--pg-${lv}-weight`);
      }
      const resolvedStyle =
        styleMode === "auto"
          ? state.readingFont === "sans" || face === "sans"
            ? "normal"
            : "italic"
          : styleMode;
      root.style.setProperty(`--pg-${lv}-style`, resolvedStyle);
      const capSpec = CAPS_MODES[capsMode] || CAPS_MODES.normal;
      root.style.setProperty(`--pg-${lv}-transform`, capSpec.transform);
      root.style.setProperty(`--pg-${lv}-caps`, capSpec.caps);
      root.style.setProperty(`--pg-${lv}-features`, capSpec.features);
      const effectiveTracking =
        explicitTracking !== null
          ? `${Number(explicitTracking).toFixed(3)}em`
          : capSpec.spacing ?? `${Number(h.default_tracking || 0).toFixed(3)}em`;
      root.style.setProperty(`--pg-${lv}-spacing`, effectiveTracking);
    }
    const headingsBadge = document.getElementById("pg-headings-badge");
    if (headingsBadge) {
      headingsBadge.hidden = !headingsCustomized;
    }
    syncHeadingControls();

    for (const s of catalog.scales) {
      const val =
        s.id === "inlineCodeScale"
          ? Number(state[s.id]).toFixed(3).replace(/0$/, "")
          : s.unit === "%"
            ? Number(state[s.id]).toFixed(1).replace(/\.0$/, "")
            : s.unit === ""
              ? Number(state[s.id]).toFixed(2)
              : String(state[s.id]);
      root.style.setProperty(s.css_var, `${val}${s.unit}`);
    }
    root.style.setProperty("--kpress-host-font-size-base", `${state.docBodyPx}px`);

    paintPresets();
    updateRemoveButton();
    const modified = isPresetModified();
    const modBadge = document.getElementById("pg-preset-modified");
    const revBtn = document.getElementById("pg-preset-revert");
    if (modBadge) {
      modBadge.hidden = !modified;
    }
    if (revBtn) {
      revBtn.hidden = !modified;
      revBtn.title = `Revert edits back to ${loadedPresetLabel()}`;
    }
    refreshWeightCapabilities();
    void ensureFontLoaded("sans", sans);
    void ensureFontLoaded("serif", serif);
    void ensureFontLoaded("mono", mono);
    void ensureRoleOverridesLoaded("sans", sans);
    void ensureRoleOverridesLoaded("serif", serif);
    void ensureRoleOverridesLoaded("mono", mono);
    void ensureRoleSizeAdjustLoaded("sans", sans, 100);
    void ensureRoleSizeAdjustLoaded("serif", serif, Number(state.serifSizeAdjust ?? 100));
    void ensureRoleSizeAdjustLoaded("mono", mono, Number(state.monoSizeAdjust ?? 100));
    writeHashState(state);
    measureMetrics();
    window.dispatchEvent(new CustomEvent("playground:state", { detail: { ...state } }));
  }

  function measureProbe(outerStyle, innerStyle) {
    const host = document.getElementById("pg-probe-host");
    if (!host) {
      return { ex: 0, em: 0 };
    }
    const probes =
      `<span style="display:inline-block;height:1ex;width:1px"></span>` +
      `<span style="display:inline-block;height:1em;width:1px"></span>`;
    host.innerHTML = innerStyle
      ? `<div style="${outerStyle}"><span style="${innerStyle}">${probes}</span></div>`
      : `<div style="${outerStyle}">${probes}</div>`;
    const spans = host.querySelectorAll("span > span, div > span");
    const target = innerStyle ? host.querySelector("div > span") : host.querySelector("div");
    const measured = target ? target.querySelectorAll(":scope > span") : spans;
    const ex = measured[0]?.getBoundingClientRect().height || 0;
    const em = measured[1]?.getBoundingClientRect().height || 0;
    return { ex, em };
  }

  function measureMetrics() {
    const bar = document.getElementById("pg-metrics-bar");
    if (!bar) {
      return;
    }
    const proseFamily =
      state.readingFont === "sans" ? "var(--font-sans)" : "var(--kpress-host-font-serif)";
    const samples = [
      ["UI Sans", "font-family:var(--font-sans);font-size:var(--nav-font-size)"],
      ["Doc Prose", `font-family:${proseFamily};font-size:var(--document-body-font-size)`],
      [
        "Inline Code",
        `font-family:${proseFamily};font-size:var(--document-body-font-size)`,
        "font-family:var(--font-mono);font-size:var(--inline-code-font-size);font-size-adjust:var(--inline-code-x-height-ratio,none)",
      ],
      [
        "Prose Block",
        `font-family:${proseFamily};font-size:var(--document-body-font-size)`,
        "font-family:var(--font-mono);font-size:var(--code-block-font-size);font-size-adjust:var(--inline-code-x-height-ratio,none)",
      ],
      [
        "Mono Block",
        "font-family:var(--font-mono);font-size:var(--mono-block-font-size);font-size-adjust:var(--mono-block-font-size-adjust,none)",
      ],
    ];
    bar.innerHTML = samples
      .map(([name, outerCss, innerCss]) => {
        const m = measureProbe(outerCss, innerCss);
        const ratio = m.em > 0 ? (m.ex / m.em).toFixed(3) : "—";
        return `<span class="pg-metric-item"><strong>${name}</strong> ${m.em.toFixed(1)}px · 1ex ${m.ex.toFixed(2)}px (${ratio})</span>`;
      })
      .join("");
    measureWrappedCodeGaps();
  }

  function measureWrappedCodeGaps() {
    for (const [boxId, badgeId] of [
      ["pg-wrap-stress-chrome", "pg-wrap-gap-chrome"],
      ["pg-wrap-stress-doc", "pg-wrap-gap-doc"],
    ]) {
      const box = document.getElementById(boxId);
      const badge = document.getElementById(badgeId);
      if (!box || !badge) {
        continue;
      }
      const rects = Array.from(box.querySelectorAll("code"))
        .flatMap((el) => Array.from(el.getClientRects()))
        .filter((r) => r.width > 0 && r.height > 0);
      const rows = [];
      for (const r of rects) {
        const mid = (r.top + r.bottom) / 2;
        const row = rows.find((g) => Math.abs(g.mid - mid) < 6);
        if (!row) {
          rows.push({ top: r.top, bottom: r.bottom, mid });
        } else {
          row.top = Math.min(row.top, r.top);
          row.bottom = Math.max(row.bottom, r.bottom);
        }
      }
      rows.sort((a, b) => a.top - b.top);
      if (rows.length < 2) {
        badge.textContent = "gap —";
        delete badge.dataset.tone;
        continue;
      }
      let minGap = Infinity;
      for (let i = 1; i < rows.length; i++) {
        minGap = Math.min(minGap, rows[i].top - rows[i - 1].bottom);
      }
      badge.textContent = `Wrapped gap: ${minGap.toFixed(2)}px (${rows.length} lines)`;
      badge.dataset.tone = minGap >= 2.5 ? "info" : minGap >= 1.5 ? "warning" : "danger";
    }
  }

  function applyOpticalCalibration() {
    const profiles = catalog.profiles || {};
    const pSans = profiles[state.sans] || {};
    const pSerif = profiles[state.serif] || {};
    const pMono = profiles[state.mono] || {};

    const capA = (p) => Number(p.capA || p.capHeight || 0.7);
    const lowerS = (p) => Number(p.lowerS || p.xHeight || 0.52);
    const xH = (p) => Number(p.xHeight || 0.5);
    const stemAt400 = (p) => Number(p.nStem || (p.color ? p.color * 0.39 : 0.088));
    const slopePer100 = (p) => Number(p.nStemSlope || 0.02);

    const sansA = capA(pSans);
    const sansS = lowerS(pSans);
    const sansX = xH(pSans);
    const sansStem = stemAt400(pSans);

    // 1. Balance uppercase A and lowercase s via geometric-mean size_adjust (anchor Sans = 100%).
    let serifSa = Math.sqrt((sansA / capA(pSerif)) * (sansS / lowerS(pSerif))) * 100;
    if (Math.abs(serifSa - 100) < 0.5) {
      serifSa = 100;
    }
    serifSa = Math.min(112, Math.max(88, Math.round(serifSa * 10) / 10));

    let monoSa = Math.sqrt((sansA / capA(pMono)) * (sansS / lowerS(pMono))) * 100;
    if (Math.abs(monoSa - 100) < 0.5) {
      monoSa = 100;
    }
    monoSa = Math.min(112, Math.max(88, Math.round(monoSa * 10) / 10));

    // 2. Uniform Step 2 geometric-mean monospace heights (0.96x inline code, 0.90x document
    // code blocks) & KPress-normalized all-caps label scale.
    const monoRatio = (monoSa / 100) * (xH(pMono) / sansX);
    const inlineScale = Math.min(1.15, Math.max(0.75, Math.round(0.96 * monoRatio * 200) / 200));
    const codeBlockScale = Math.min(1.1, Math.max(0.75, Math.round(0.9 * monoRatio * 200) / 200));
    const labelCapsRaw = 0.66 / Number(pSans.capHeight || sansA);
    const labelCaps = Math.min(1.1, Math.max(0.85, Math.round(labelCapsRaw * 100) / 100));

    // 3. Solve regular + uniform emboldening weights (0.90x / 1.00x / 1.22x / 1.58x).
    // Match mono in em-relative stem proportion (not divided by inlineScale) so scaled-down
    // inline code pills keep balanced optical grayness beside surrounding sans prose.
    const solveVarW = (prof, targetEmStem) => {
      const lo = Math.max(200, Number(prof.wMin || 400));
      const hi = Math.min(900, Number(prof.wMax || 700));
      if (!prof.vf) {
        return targetEmStem >= stemAt400(prof) * 1.25
          ? hi >= 700 && lo <= 400 && prof.superfamily === "ibm-plex"
            ? 600
            : Math.min(hi, 700)
          : 400;
      }
      const w = 400 + ((targetEmStem - stemAt400(prof)) / slopePer100(prof)) * 100;
      return Math.min(hi, Math.max(lo, Math.round(w / 10) * 10));
    };

    state.serifSizeAdjust = serifSa;
    state.monoSizeAdjust = monoSa;
    state.inlineCodeScale = inlineScale;
    state.codeBlockScale = codeBlockScale;
    state.labelCapsScale = labelCaps;
    state.sansLight = solveVarW(pSans, sansStem * 0.9);
    state.uiNormal = 400;
    state.uiMedium = solveVarW(pSans, sansStem * 1.22);
    state.uiBold = solveVarW(pSans, sansStem * 1.58);
    state.proseBody = pSerif.vf ? solveVarW(pSerif, sansStem / (serifSa / 100)) : 400;
    state.proseHeading = state.proseBody;
    state.proseBold = solveVarW(pSerif, (sansStem * 1.58) / (serifSa / 100));
    state.monoBody = pMono.vf ? solveVarW(pMono, sansStem) : 400;
    state.monoBold = solveVarW(pMono, sansStem * 1.58);

    syncDrawerInputs();
    applyState();
    showToast(
      `Calibrated against ${findFont("sans", state.sans).label}: Serif ${formatPercentStr(serifSa)}, Mono ${formatPercentStr(monoSa)} (w${state.monoBody}/${state.monoBold}), Caps ${labelCaps.toFixed(2)}×.`,
      "ok",
    );
  }

  function suggestFontsetMetadata() {
    const sans = findFont("sans", state.sans);
    const serif = findFont("serif", state.serif);
    const mono = findFont("mono", state.mono);
    const fallbackDesc = `${cleanOptionFamily(sans)} + ${cleanOptionFamily(serif)} + ${cleanOptionFamily(mono)}`;
    const regEntry = findRegistryEntry(loadedPresetId);
    const expPreset = findExplorePreset(loadedPresetId);
    const modified = isPresetModified();

    let id = "";
    let label = "";
    let description = fallbackDesc;

    if (regEntry) {
      if (!regEntry.builtin || regEntry.edited || !modified) {
        id = regEntry.id;
        label = regEntry.label;
        description = preservedMeta.description || regEntry.description || fallbackDesc;
      } else {
        id = slugifyId(`${regEntry.id}-custom`);
        label = `${regEntry.label} Custom`;
        description = fallbackDesc;
      }
    } else if (expPreset) {
      const cleanLabel = expPreset.label.replace(/\s*\([^)]*\)\s*$/, "").trim();
      id = slugifyId(modified ? `${expPreset.id}-custom` : expPreset.id);
      label = modified ? `${cleanLabel} Custom` : cleanLabel;
      description = fallbackDesc;
    } else if (preservedMeta.id) {
      id = slugifyId(preservedMeta.id);
      label = preservedMeta.label || id;
      description = preservedMeta.description || fallbackDesc;
    } else {
      id = slugifyId(`${sans.id.split("-")[0]}-${mono.id.split("-")[0]}`);
      label = `${cleanOptionFamily(sans)} + ${cleanOptionFamily(mono)}`;
      description = fallbackDesc;
    }

    return {
      id: slugifyId(id),
      label: stripControlChars(label).slice(0, 64) || "Custom Fontset",
      description: stripControlChars(description).slice(0, 240),
    };
  }

  function buildFontsetPayload(overrides = {}) {
    const sans = findFont("sans", state.sans);
    const serif = findFont("serif", state.serif);
    const mono = findFont("mono", state.mono);
    const suggested = suggestFontsetMetadata();
    const id = slugifyId(overrides.id !== undefined ? overrides.id : suggested.id);
    const label =
      stripControlChars(overrides.label !== undefined ? overrides.label : suggested.label).slice(
        0,
        64,
      ) || "Custom Fontset";
    const description = stripControlChars(
      overrides.description !== undefined ? overrides.description : suggested.description,
    ).slice(0, 240);

    const buildRole = (name, opt) => {
      const extra =
        preservedMeta.roleExtras[name]?.optionId === opt.id
          ? preservedMeta.roleExtras[name]
          : null;
      const roleObj = {
        family: extra?.family || cleanOptionFamily(opt),
        fallback: extra?.fallback || opt.fallback,
        variable_weight: Boolean(opt.variable_weight),
      };
      if (name === "serif" && Math.abs(Number(state.serifSizeAdjust ?? 100) - 100) >= 0.05) {
        roleObj.size_adjust = formatPercentStr(state.serifSizeAdjust);
      } else if (name === "mono" && Math.abs(Number(state.monoSizeAdjust ?? 100) - 100) >= 0.05) {
        roleObj.size_adjust = formatPercentStr(state.monoSizeAdjust);
      } else if (name === "sans" && extra?.size_adjust) {
        roleObj.size_adjust = extra.size_adjust;
      }
      const stretch = extra?.stretch || opt.stretch || null;
      if (stretch) {
        roleObj.stretch = stretch;
      }
      if (name === "mono") {
        const feats = String(state.monoFeatures || "").trim();
        if (feats && feats !== "normal") {
          roleObj.feature_settings = feats;
        }
      } else {
        const feats = extra?.feature_settings || opt.feature_settings || null;
        if (feats && feats !== "normal") {
          roleObj.feature_settings = feats;
        }
      }
      const googleCss = opt.export_google_css || opt.google_css || null;
      if (googleCss) {
        roleObj.google_css = googleCss;
        roleObj.subsets =
          Array.isArray(extra?.subsets) && extra.subsets.length > 0
            ? [...extra.subsets]
            : ["latin"];
      } else if (Array.isArray(opt.faces) && opt.faces.length > 0) {
        const extrasByUrl = new Map(
          (extra?.faceExtras || []).map((item) => [item.url, item]),
        );
        roleObj.faces = opt.faces.map((f) => {
          const faceExtra = extrasByUrl.get(f.url);
          const faceObj = {
            url: f.url,
            weight: String(f.weight ?? "400"),
            style: f.style === "italic" ? "italic" : "normal",
          };
          const unicodeRange = f.unicode_range || faceExtra?.unicode_range || null;
          if (unicodeRange) {
            faceObj.unicode_range = unicodeRange;
          }
          const license = f.license || faceExtra?.license || opt.license || null;
          if (license) {
            faceObj.license = String(license).slice(0, 64);
          }
          return faceObj;
        });
      }
      const roleOverrides = activeRoleOverrides(name, opt);
      if (roleOverrides.length > 0) {
        roleObj.overrides = roleOverrides.map((ov) => ({
          ...ov,
          ...(Array.isArray(ov.subsets) ? { subsets: [...ov.subsets] } : {}),
          ...(Array.isArray(ov.faces) ? { faces: ov.faces.map((f) => ({ ...f })) } : {}),
        }));
      }
      return roleObj;
    };

    const roles = {
      sans: buildRole("sans", sans),
      serif: buildRole("serif", serif),
      mono: buildRole("mono", mono),
    };
    const hasRemote = ["sans", "serif", "mono"].some(
      (roleName) =>
        Boolean(roles[roleName].google_css) ||
        (Array.isArray(roles[roleName].faces) && roles[roleName].faces.length > 0) ||
        (Array.isArray(roles[roleName].overrides) && roles[roleName].overrides.length > 0),
    );
    const delivery = hasRemote ? "cached" : "system";
    const metrics = resolveCurrentMetrics(sans, serif);

    const sizes = {
      body_px: preservedMeta.sizes.body_px ?? 14,
      nav_px: preservedMeta.sizes.nav_px ?? 13,
      ui_small_px: preservedMeta.sizes.ui_small_px ?? 12,
      label_caps_scale: Number(Number(state.labelCapsScale ?? 1).toFixed(3)),
      ...(preservedMeta.sizes.page_title_px != null
        ? { page_title_px: preservedMeta.sizes.page_title_px }
        : {}),
      doc_body_px: Number(state.docBodyPx),
      prose_line_height: Number(Number(state.proseLineHeight ?? 1.5).toFixed(3)),
      mono_block_px: Number(state.monoBlockPx),
      inline_code_scale: Number(Number(state.inlineCodeScale).toFixed(3)),
      code_block_scale: Number(Number(state.codeBlockScale).toFixed(3)),
    };

    const weights = {};
    for (const [schemaKey, stateKey] of WEIGHT_FIELD_MAP) {
      weights[schemaKey] = Math.round(Number(state[stateKey]));
    }

    const defaults = defaultState();
    const isLevelCustomized = (h) => {
      const lv = h.level;
      return (
        state[`${lv}Face`] !== defaults[`${lv}Face`] ||
        Math.abs(Number(state[`${lv}Size`]) - defaults[`${lv}Size`]) > 0.001 ||
        state[`${lv}Weight`] !== null ||
        state[`${lv}Style`] !== defaults[`${lv}Style`] ||
        state[`${lv}Caps`] !== defaults[`${lv}Caps`] ||
        state[`${lv}Tracking`] !== null ||
        preservedMeta.headingLineHeights[lv] != null
      );
    };
    const anyHeadingCustomized = headings.some(isLevelCustomized);

    const headingsPayload = {};
    if (anyHeadingCustomized || preservedMeta.hadExplicitHeadings) {
      const emitExplicitSubset =
        preservedMeta.hadExplicitHeadings &&
        preservedMeta.explicitHeadingLevels.size > 0;
      for (const h of headings) {
        const lv = h.level;
        if (
          emitExplicitSubset &&
          !preservedMeta.explicitHeadingLevels.has(lv) &&
          !isLevelCustomized(h)
        ) {
          continue;
        }
        const caps = state[`${lv}Caps`];
        const capSpec = CAPS_MODES[caps] || CAPS_MODES.normal;
        const explicitTr = state[`${lv}Tracking`];
        let letterSpacing;
        if (explicitTr !== null) {
          letterSpacing = formatEm(explicitTr);
        } else if (
          Object.hasOwn(preservedMeta.headingRawSpacing, lv) &&
          preservedMeta.headingHydratedCaps[lv] === caps
        ) {
          letterSpacing = preservedMeta.headingRawSpacing[lv];
        } else {
          letterSpacing =
            capSpec.spacing === "var(--kpress-caps-spacing, 0.021em)"
              ? "0.021em"
              : capSpec.spacing ?? formatEm(h.default_tracking || 0);
        }
        const layer = {
          face: state[`${lv}Face`],
          size: Number(Number(state[`${lv}Size`]).toFixed(2)),
          weight:
            state[`${lv}Weight`] === null
              ? null
              : Math.round(Number(state[`${lv}Weight`])),
          style: state[`${lv}Style`],
          caps,
          ...(letterSpacing !== null && letterSpacing !== undefined
            ? { letter_spacing: letterSpacing }
            : {}),
          ...(preservedMeta.headingLineHeights[lv] != null
            ? { line_height: preservedMeta.headingLineHeights[lv] }
            : {}),
        };
        headingsPayload[lv] = layer;
      }
    }

    return {
      softschema: { contract: "metabrowser.fonts:Fontset/v1" },
      id,
      label,
      description,
      delivery,
      roles,
      metrics,
      sizes,
      weights,
      headings: headingsPayload,
      features: {
        numerals: state.numerals === "proportional" ? "proportional" : "tabular",
        mono_ligatures: state.ligatures === "on",
      },
    };
  }

  let toastTimer = null;
  function showToast(message, tone = "ok") {
    const el = document.getElementById("pg-toast");
    if (!el) {
      return;
    }
    el.textContent = String(message || "");
    el.dataset.tone = tone;
    el.hidden = false;
    if (toastTimer !== null) {
      clearTimeout(toastTimer);
    }
    toastTimer = setTimeout(() => {
      el.hidden = true;
      toastTimer = null;
    }, 4500);
  }

  function updateRemoveButton() {
    const btn = document.getElementById("pg-remove-fontset");
    if (!(btn instanceof HTMLButtonElement)) {
      return;
    }
    const entry = registryFontsets.find((e) => e.id === loadedPresetId);
    if (entry && !entry.builtin) {
      btn.textContent = "Remove";
      btn.title = `Remove custom fontset "${entry.label}" from Metabrowser cache`;
      btn.hidden = false;
    } else if (entry && entry.builtin && entry.edited) {
      btn.textContent = "Reset Override";
      btn.title = `Delete cached override for "${entry.label}" and restore stock built-in`;
      btn.hidden = false;
    } else {
      btn.hidden = true;
    }
  }

  async function apiJson(url, options = {}) {
    const res = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
    });
    let data = null;
    try {
      data = await res.json();
    } catch (_err) {
      data = null;
    }
    if (!res.ok) {
      const errList = Array.isArray(data?.errors) ? data.errors : [];
      const parts = [];
      if (data?.error) {
        parts.push(String(data.error));
      }
      if (data?.detail) {
        parts.push(String(data.detail));
      }
      if (errList.length > 1) {
        parts.push(errList.slice(1).join("; "));
      }
      const err = new Error(parts.join(" — ") || `Request failed (HTTP ${res.status})`);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  async function refreshFontsets() {
    const data = await apiJson("/playground/api/fontsets", { method: "GET" });
    if (Array.isArray(data?.fontsets)) {
      registryFontsets = data.fontsets;
      paintPresets();
      updateRemoveButton();
    }
    return registryFontsets;
  }

  function buildCssExport() {
    const sans = findFont("sans", state.sans);
    const serif = findFont("serif", state.serif);
    const mono = findFont("mono", state.mono);
    const metrics = resolveCurrentMetrics(sans, serif);
    const lines = [
      ":root {",
      `  --font-sans: ${sans.stack};`,
      `  --font-sans-ex-height: ${metrics.sans_ex_height};`,
      `  --sans-char-advance: ${metrics.sans_char_advance};`,
      `  --doc-char-advance: ${state.readingFont === "sans" ? metrics.sans_char_advance : metrics.serif_char_advance};`,
      `  --kpress-host-font-serif: ${serif.stack};`,
      `  --font-mono: ${mono.stack};`,
      `  --kpress-host-font-mono: ${mono.stack};`,
      ...(mono.stretch ? [`  --font-mono-stretch: ${mono.stretch};`] : []),
      ...(String(state.monoFeatures || "").trim()
        ? [`  --font-mono-features: ${String(state.monoFeatures).trim()};`]
        : []),
      `  --tabular-numerals: ${state.numerals === "proportional" ? "proportional-nums" : "tabular-nums"};`,
    ];
    for (const w of catalog.weights) {
      lines.push(`  ${w.css_var}: ${state[w.id]};`);
    }
    for (const s of catalog.scales) {
      const val = s.unit === "" ? Number(state[s.id]).toFixed(2) : String(state[s.id]);
      lines.push(`  ${s.css_var}: ${val}${s.unit};`);
    }
    lines.push("}");
    lines.push("", ".kpress {");
    lines.push(`  --kpress-font-weight-sans-light: ${state.sansLight};`);
    lines.push(`  --kpress-font-weight-sans-regular: ${state.uiNormal};`);
    lines.push(`  --kpress-font-weight-sans-medium: ${state.uiMedium};`);
    lines.push(`  --kpress-font-weight-sans-bold: ${state.uiBold};`);
    lines.push(`  --_kpress-font-weight-prose: ${state.proseBody};`);
    lines.push("}");
    const defaults = defaultState();
    for (const h of headings) {
      const lv = h.level;
      const face = state[`${lv}Face`];
      const size = Number(state[`${lv}Size`]);
      const w = state[`${lv}Weight`] ?? state[h.linked_weight];
      const st = state[`${lv}Style`];
      const cp = state[`${lv}Caps`];
      const tr = state[`${lv}Tracking`];
      if (
        face !== defaults[`${lv}Face`] ||
        Math.abs(size - defaults[`${lv}Size`]) > 0.001 ||
        state[`${lv}Weight`] !== null ||
        st !== defaults[`${lv}Style`] ||
        cp !== defaults[`${lv}Caps`] ||
        tr !== null
      ) {
        const capSpec = CAPS_MODES[cp] || CAPS_MODES.normal;
        lines.push("", `.kpress-prose ${lv} {`);
        lines.push(
          `  font-family: ${face === "sans" ? "var(--kpress-font-sans)" : "var(--kpress-font-prose)"};`,
        );
        lines.push(`  font-size: calc(var(--kpress-font-size-base) * ${size.toFixed(2)});`);
        lines.push(`  font-weight: ${w};`);
        if (st !== "auto") {
          lines.push(`  font-style: ${st};`);
        }
        if (capSpec.transform !== "none") {
          lines.push(`  text-transform: ${capSpec.transform};`);
        }
        if (capSpec.caps !== "normal") {
          lines.push(`  font-variant-caps: ${capSpec.caps};`);
          lines.push(`  font-feature-settings: ${capSpec.features};`);
        }
        const effectiveTr =
          tr !== null
            ? `${Number(tr).toFixed(3)}em`
            : capSpec.spacing ?? (h.default_tracking ? `${Number(h.default_tracking).toFixed(3)}em` : null);
        if (effectiveTr) {
          lines.push(`  letter-spacing: ${effectiveTr};`);
        }
        lines.push("}");
      }
    }
    return lines.join("\n");
  }

  function mountSingleMenu(host, spec, getValue, onPick) {
    let open = false;
    const resolveOptions = () =>
      typeof spec.getOptions === "function"
        ? spec.getOptions()
        : typeof spec.options === "function"
          ? spec.options()
          : spec.options || [];
    const paint = () => {
      const allOptions = resolveOptions();
      const anyLabel = spec.anyLabel ?? allOptions[0]?.label ?? "";
      const anyValue = spec.anyValue ?? allOptions[0]?.value ?? "";
      const menuOptions =
        spec.anyLabel !== undefined ? allOptions : allOptions.slice(1);
      const current = getValue();
      host.innerHTML = controls.menuGroupHtml({
        key: spec.key,
        label: spec.label,
        select: "one",
        menuId: spec.menuId,
        anyLabel,
        anyValue,
        value: current,
        open,
        options: menuOptions.map((o) => ({
          value: o.value,
          label: o.label,
          tip: o.tip,
        })),
      });
      if (open) {
        controls.fitOpenMenus?.(host);
      }
    };
    paint();
    controls.bind(host, {
      onMenuPick(_key, value) {
        open = false;
        const allOptions = resolveOptions();
        const fallbackValue = spec.anyValue ?? allOptions[0]?.value ?? "";
        const picked = value === null ? fallbackValue : value;
        onPick(picked);
        paint();
      },
      onMenuToggle(_key, nextOpen) {
        open = Boolean(nextOpen);
        paint();
      },
    });
    return paint;
  }

  function renderTopControls() {
    const chevronEl = document.getElementById("pg-drawer-chevron");
    if (chevronEl) {
      chevronEl.innerHTML = icons.toggle;
    }
    const copyIconEl = document.getElementById("pg-copy-icon");
    if (copyIconEl) {
      copyIconEl.innerHTML = icons.copy;
    }
    const copyYamlIconEl = document.getElementById("pg-copy-yaml-icon");
    if (copyYamlIconEl) {
      copyYamlIconEl.innerHTML = icons.copy;
    }

    const mountGroup = (id, stateKey, spec, onPick) => {
      const host = document.getElementById(id);
      if (!host) {
        return;
      }
      const paint = () => {
        host.innerHTML = controls.groupHtml({
          ...spec,
          value: state[stateKey],
          layout: "joined",
          select: "one",
        });
      };
      paint();
      topControlPainters.push(paint);
      controls.bind(host, {
        onChange(_key, value) {
          if (typeof value === "string") {
            onPick(value);
            paint();
          }
        },
      });
    };

    mountGroup(
      "pg-theme-control",
      "theme",
      {
        key: "pg-theme",
        label: "Theme",
        options: [
          { value: "light", label: "Light" },
          { value: "dark", label: "Dark" },
        ],
      },
      (v) => {
        state.theme = v;
        applyState();
      },
    );

    mountGroup(
      "pg-reading-control",
      "readingFont",
      {
        key: "pg-reading",
        label: "Prose reading font",
        options: [
          { value: "serif", label: "Prose: Serif" },
          { value: "sans", label: "Prose: Sans" },
        ],
      },
      (v) => {
        state.readingFont = v;
        applyState();
      },
    );

    mountGroup(
      "pg-numerals-control",
      "numerals",
      {
        key: "pg-numerals",
        label: "Table numeral spacing",
        options: [
          { value: "tabular", label: "Tabular 0-9" },
          { value: "proportional", label: "Proportional" },
        ],
      },
      (v) => {
        state.numerals = v;
        applyState();
      },
    );

    mountGroup(
      "pg-ligatures-control",
      "ligatures",
      {
        key: "pg-ligatures",
        label: "Monospace ligatures",
        options: [
          { value: "off", label: "Ligatures Off" },
          { value: "on", label: "On" },
        ],
      },
      (v) => {
        state.ligatures = v;
        applyState();
      },
    );

    mountGroup(
      "pg-checks-control",
      "checks",
      {
        key: "pg-checks",
        label: "Selection check marks",
        options: [
          { value: "on", label: "Checks On" },
          { value: "off", label: "Off" },
        ],
      },
      (v) => {
        state.checks = v;
        applyState();
      },
    );

    mountGroup(
      "pg-guides-control",
      "guides",
      {
        key: "pg-guides",
        label: "Optical centerline guides",
        options: [
          { value: "off", label: "Guides Off" },
          { value: "on", label: "Centerlines" },
        ],
      },
      (v) => {
        state.guides = v;
        applyState();
      },
    );
  }

  function renderDrawerBody() {
    const repoEl = document.getElementById("pg-repo-name");
    if (repoEl) {
      repoEl.textContent = config.repo_name;
    }

    const presetsEl = document.getElementById("pg-presets");
    if (presetsEl instanceof HTMLElement) {
      paintPresets = mountSingleMenu(
        presetsEl,
        {
          key: "pg-preset",
          label: "Fontset",
          menuId: "pg-menu-preset",
          anyLabel: "Custom (ad-hoc)",
          anyValue: "__custom__",
          getOptions: getPresetOptions,
        },
        () => {
          const validValues = new Set(getPresetOptions().map((o) => o.value));
          if (validValues.has(loadedPresetId)) {
            return loadedPresetId;
          }
          const matched = activePresetId(state);
          return matched && validValues.has(matched) ? matched : "__custom__";
        },
        (value) => {
          loadPreset(value);
        },
      );
    }

    document.getElementById("pg-optical-calibrate")?.addEventListener("click", () => {
      applyOpticalCalibration();
    });

    document.getElementById("pg-preset-revert")?.addEventListener("click", () => {
      if (findRegistryEntry(loadedPresetId) || findExplorePreset(loadedPresetId)) {
        loadPreset(loadedPresetId);
      } else if (loadedBaselineState) {
        Object.assign(state, loadedBaselineState);
        syncTopControls();
        syncDrawerInputs();
        applyState();
      }
    });

    const fontsEl = document.getElementById("pg-font-rows");
    if (fontsEl) {
      const roles = [
        ["sans", "UI Sans"],
        ["serif", "Doc Serif"],
        ["mono", "Monospace"],
      ];
      fontsEl.innerHTML = roles
        .map(
          ([role, label]) =>
            `<div class="pg-font-row">` +
            `<span class="pg-font-role">${label}</span>` +
            `<div class="pg-menu-slot" data-pg-font-menu="${role}"></div>` +
            `<span class="pg-step-pair">` +
            `<button type="button" class="icon-btn pg-step-btn" data-pg-step-role="${role}" data-pg-step="-1" title="Previous ${label} (←)" aria-label="Previous ${label}">‹</button>` +
            `<button type="button" class="icon-btn pg-step-btn" data-pg-step-role="${role}" data-pg-step="1" title="Next ${label} (→)" aria-label="Next ${label}">›</button>` +
            `</span>` +
            `<span class="file-header-badge file-header-badge-compact" data-pg-status="${role}">bundled</span>` +
            `</div>`,
        )
        .join("") +
        `<div class="pg-mono-feat-row">` +
        `<span class="pg-font-role">OpenType</span>` +
        `<div id="pg-mono-ss01-slot"></div>` +
        `<input type="text" class="field pg-mono-feat-input" id="pg-mono-feat-input" placeholder='OpenType e.g. "ss01" 1' aria-label="Monospace OpenType font-feature-settings" spellcheck="false">` +
        `</div>`;

      const ss01Slot = fontsEl.querySelector("#pg-mono-ss01-slot");
      const featInput = fontsEl.querySelector("#pg-mono-feat-input");
      const hasSs01 = () => /"ss01"\s*1\b/.test(String(state.monoFeatures || ""));
      const paintSs01 = () => {
        if (!ss01Slot) {
          return;
        }
        ss01Slot.innerHTML = controls.toggleHtml({
          key: "pg-mono-ss01",
          label: "ss01 (1-story g)",
          pressed: hasSs01(),
        });
      };
      syncMonoFeatureControls = () => {
        paintSs01();
        if (featInput instanceof HTMLInputElement && document.activeElement !== featInput) {
          featInput.value = String(state.monoFeatures || "");
        }
      };
      syncMonoFeatureControls();
      if (ss01Slot) {
        controls.bind(ss01Slot, {
          onToggle(_k, pressed) {
            const cur = String(state.monoFeatures || "")
              .split(",")
              .map((s) => s.trim())
              .filter((s) => s && !/^"ss01"\s*\d+$/.test(s));
            if (pressed) {
              cur.push('"ss01" 1');
            }
            state.monoFeatures = cur.join(", ");
            if (featInput instanceof HTMLInputElement) {
              featInput.value = state.monoFeatures;
            }
            applyState();
          },
        });
      }
      featInput?.addEventListener("input", () => {
        if (featInput instanceof HTMLInputElement) {
          state.monoFeatures = featInput.value.trim();
          applyState();
        }
      });

      fontsEl.addEventListener("click", (event) => {
        const btn =
          event.target instanceof Element ? event.target.closest("[data-pg-step-role]") : null;
        if (!btn) {
          return;
        }
        const role = btn.getAttribute("data-pg-step-role");
        const delta = Number(btn.getAttribute("data-pg-step") || 0);
        if (role && delta) {
          stepFont(role, delta);
        }
      });

      fontsEl.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
          return;
        }
        const slot =
          event.target instanceof Element ? event.target.closest("[data-pg-font-menu]") : null;
        const role = slot?.getAttribute("data-pg-font-menu");
        if (!role || slot?.querySelector('.chip-menu[aria-expanded="true"]')) {
          return;
        }
        event.preventDefault();
        stepFont(role, event.key === "ArrowRight" ? 1 : -1);
      });

      for (const [role, label] of roles) {
        statusEls[role] = fontsEl.querySelector(`[data-pg-status="${role}"]`);
        const slot = fontsEl.querySelector(`[data-pg-font-menu="${role}"]`);
        if (slot instanceof HTMLElement) {
          fontMenuPainters[role] = mountSingleMenu(
            slot,
            {
              key: `pg-font-${role}`,
              label,
              menuId: `pg-menu-font-${role}`,
              getOptions: () =>
                catalog[role].map((o) => ({ value: o.id, label: o.label, tip: o.note })),
            },
            () => state[role],
            (picked) => {
              setFont(role, picked);
            },
          );
        }
      }
    }

    const mountWeightSliders = () => {
      const host = document.getElementById("pg-weight-sliders");
      if (!host) {
        return;
      }
      const groups = [
        ["sans", "Sans (UI · PR · KPress TOC/Tables/H3–H4)"],
        ["serif", "Doc Prose (Reading Serif / Sans)"],
        ["mono", "Monospace (Code · Diffs · KPress Syntax)"],
      ];
      host.innerHTML = groups
        .map(([role, title]) => {
          const items = catalog.weights.filter((w) => w.role === role);
          const rows = items
            .map(
              (spec) =>
                `<label class="pg-slider-row">` +
                `<span>${spec.label}</span>` +
                `<input type="range" data-pg-slider="${spec.id}" min="${spec.min}" max="${spec.max}" step="${spec.step}" value="${state[spec.id]}">` +
                `<span class="pg-slider-val" data-pg-val="${spec.id}">${state[spec.id]}</span>` +
                `</label>`,
            )
            .join("");
          return (
            `<div class="pg-weight-subgroup" data-pg-weight-group="${role}">` +
            `<div class="pg-weight-subhead">` +
            `<span>${title}</span>` +
            `<span class="file-header-badge file-header-badge-compact" data-pg-weight-cap="${role}"></span>` +
            `</div>` +
            rows +
            `</div>`
          );
        })
        .join("");

      for (const [role] of groups) {
        roleWeightBadgeEls[role] = host.querySelector(`[data-pg-weight-cap="${role}"]`);
      }

      host.addEventListener("input", (event) => {
        const input = event.target;
        if (!(input instanceof HTMLInputElement)) {
          return;
        }
        const id = input.dataset.pgSlider;
        const spec = catalog.weights.find((s) => s.id === id);
        if (!spec || !id) {
          return;
        }
        state[id] = Number(input.value);
        const valEl = host.querySelector(`[data-pg-val="${id}"]`);
        if (valEl) {
          valEl.textContent = String(state[id]);
        }
        applyState();
      });
    };

    const mountScaleSliders = () => {
      const host = document.getElementById("pg-scale-sliders");
      if (!host) {
        return;
      }
      const fmt = (s, v) => formatScaleVal(s, v);
      host.innerHTML = catalog.scales
        .map(
          (spec) =>
            `<label class="pg-slider-row">` +
            `<span>${spec.label}</span>` +
            `<input type="range" data-pg-slider="${spec.id}" min="${spec.min}" max="${spec.max}" step="${spec.step}" value="${state[spec.id]}">` +
            `<span class="pg-slider-val" data-pg-val="${spec.id}">${fmt(spec, state[spec.id])}</span>` +
            `</label>`,
        )
        .join("");
      host.addEventListener("input", (event) => {
        const input = event.target;
        if (!(input instanceof HTMLInputElement)) {
          return;
        }
        const id = input.dataset.pgSlider;
        const spec = catalog.scales.find((s) => s.id === id);
        if (!spec || !id) {
          return;
        }
        state[id] = Number(input.value);
        const valEl = host.querySelector(`[data-pg-val="${id}"]`);
        if (valEl) {
          valEl.textContent = fmt(spec, state[id]);
        }
        applyState();
      });
    };

    const mountHeadingLayers = () => {
      const chevronEl = document.getElementById("pg-headings-chevron");
      if (chevronEl) {
        chevronEl.innerHTML = icons.toggle;
      }
      const toggle = document.getElementById("pg-headings-toggle");
      const panel = document.getElementById("pg-headings-panel");
      toggle?.addEventListener("click", () => {
        if (!panel) {
          return;
        }
        const nextHidden = !panel.hidden;
        panel.hidden = nextHidden;
        toggle.classList.toggle("expanded", !nextHidden);
        toggle.setAttribute("aria-expanded", String(!nextHidden));
      });
      if (!panel || headings.length === 0) {
        return;
      }

      panel.innerHTML = headings
        .map(
          (h) =>
            `<div class="pg-heading-row" data-pg-heading="${h.level}">` +
            `<span class="pg-heading-tag">${h.label}</span>` +
            `<div data-pg-h-face="${h.level}"></div>` +
            `<label class="pg-heading-size">` +
            `<span>Size</span>` +
            `<input type="range" data-pg-h-size="${h.level}" min="0.85" max="2.40" step="0.02" value="${state[`${h.level}Size`]}">` +
            `<span class="pg-heading-weight-val" data-pg-h-sval="${h.level}"></span>` +
            `<button type="button" class="icon-btn pg-heading-unlink" data-pg-h-resetsize="${h.level}" title="Reset ${h.label} size to ${h.default_size.toFixed(2)}×" aria-label="Reset ${h.label} size" hidden>↺</button>` +
            `</label>` +
            `<label class="pg-heading-weight">` +
            `<span>Weight</span>` +
            `<input type="range" data-pg-h-weight="${h.level}" min="100" max="900" step="10" value="${state[h.linked_weight]}">` +
            `<span class="pg-heading-weight-val" data-pg-h-wval="${h.level}"></span>` +
            `<button type="button" class="icon-btn pg-heading-unlink" data-pg-h-relink="${h.level}" title="Re-link weight to ${h.linked_weight}" aria-label="Re-link ${h.label} weight" hidden>↺</button>` +
            `</label>` +
            `<div data-pg-h-style="${h.level}"></div>` +
            `<div data-pg-h-caps="${h.level}"></div>` +
            `<label class="pg-heading-track">` +
            `<span>Track</span>` +
            `<input type="range" data-pg-h-track="${h.level}" min="-0.03" max="0.10" step="0.005" value="${h.default_tracking || 0}">` +
            `<span class="pg-heading-weight-val" data-pg-h-tval="${h.level}"></span>` +
            `<button type="button" class="icon-btn pg-heading-unlink" data-pg-h-resettrack="${h.level}" title="Reset ${h.label} letter-spacing" aria-label="Reset ${h.label} tracking" hidden>↺</button>` +
            `</label>` +
            `</div>`,
        )
        .join("");

      const groupPainters = [];
      for (const h of headings) {
        const lv = h.level;
        const wireSeg = (attr, stateKey, label, options) => {
          const host = panel.querySelector(`[${attr}="${lv}"]`);
          if (!host) {
            return;
          }
          const paint = () => {
            const val = state[stateKey];
            host.innerHTML = controls.groupHtml({
              key: `pg-${lv}-${stateKey}`,
              label: `${h.label} ${label}`,
              layout: "joined",
              select: "one",
              showCheck: false,
              value: val,
              options,
            });
          };
          paint();
          groupPainters.push(paint);
          controls.bind(host, {
            onChange(_key, val) {
              if (typeof val === "string") {
                state[stateKey] = val;
                applyState();
              }
            },
          });
        };

        wireSeg("data-pg-h-face", `${lv}Face`, "face", [
          { value: "prose", label: "Prose" },
          { value: "sans", label: "Sans" },
        ]);
        wireSeg("data-pg-h-style", `${lv}Style`, "style", [
          { value: "auto", label: "Auto" },
          { value: "normal", label: "Upright" },
          { value: "italic", label: "Italic" },
        ]);
        wireSeg("data-pg-h-caps", `${lv}Caps`, "caps", [
          { value: "normal", label: "Normal" },
          { value: "small-caps", label: "Small Caps" },
          { value: "all-small-caps", label: "All Small" },
          { value: "uppercase", label: "Upper" },
        ]);
      }

      panel.addEventListener("input", (event) => {
        const input = event.target;
        if (!(input instanceof HTMLInputElement)) {
          return;
        }
        if (input.dataset.pgHWeight) {
          state[`${input.dataset.pgHWeight}Weight`] = Number(input.value);
          applyState();
        } else if (input.dataset.pgHSize) {
          state[`${input.dataset.pgHSize}Size`] = Number(input.value);
          applyState();
        } else if (input.dataset.pgHTrack) {
          state[`${input.dataset.pgHTrack}Tracking`] = Number(input.value);
          applyState();
        }
      });

      panel.addEventListener("click", (event) => {
        const target = event.target instanceof Element ? event.target : null;
        const relinkBtn = target?.closest("[data-pg-h-relink]");
        if (relinkBtn) {
          const lv = relinkBtn.getAttribute("data-pg-h-relink");
          if (lv) {
            state[`${lv}Weight`] = null;
            applyState();
          }
          return;
        }
        const resetSizeBtn = target?.closest("[data-pg-h-resetsize]");
        if (resetSizeBtn) {
          const lv = resetSizeBtn.getAttribute("data-pg-h-resetsize");
          const spec = headings.find((h) => h.level === lv);
          if (lv && spec) {
            state[`${lv}Size`] = spec.default_size;
            applyState();
          }
          return;
        }
        const resetTrackBtn = target?.closest("[data-pg-h-resettrack]");
        if (resetTrackBtn) {
          const lv = resetTrackBtn.getAttribute("data-pg-h-resettrack");
          if (lv) {
            state[`${lv}Tracking`] = null;
            applyState();
          }
        }
      });

      syncHeadingControls = () => {
        for (const paint of groupPainters) {
          paint();
        }
        for (const h of headings) {
          const lv = h.level;
          const sz = Number(state[`${lv}Size`]);
          const szModified = Math.abs(sz - h.default_size) > 0.001;
          const szSlider = panel.querySelector(`[data-pg-h-size="${lv}"]`);
          const szValEl = panel.querySelector(`[data-pg-h-sval="${lv}"]`);
          const szResetBtn = panel.querySelector(`[data-pg-h-resetsize="${lv}"]`);
          if (szSlider instanceof HTMLInputElement) {
            szSlider.value = String(sz);
          }
          if (szValEl) {
            szValEl.textContent = `${sz.toFixed(2)}×`;
          }
          if (szResetBtn instanceof HTMLElement) {
            szResetBtn.hidden = !szModified;
          }

          const explicit = state[`${lv}Weight`];
          const effective = explicit !== null ? explicit : state[h.linked_weight];
          const slider = panel.querySelector(`[data-pg-h-weight="${lv}"]`);
          const valEl = panel.querySelector(`[data-pg-h-wval="${lv}"]`);
          const relinkBtn = panel.querySelector(`[data-pg-h-relink="${lv}"]`);
          if (slider instanceof HTMLInputElement) {
            slider.value = String(effective);
          }
          if (valEl) {
            valEl.textContent = explicit !== null ? String(effective) : `${effective}·`;
            valEl.title =
              explicit !== null
                ? `Custom ${h.label} weight (${effective})`
                : `Linked to ${h.linked_weight} (${effective})`;
          }
          if (relinkBtn instanceof HTMLElement) {
            relinkBtn.hidden = explicit === null;
          }

          const explicitTr = state[`${lv}Tracking`];
          const capSpec = CAPS_MODES[state[`${lv}Caps`]] || CAPS_MODES.normal;
          const autoTr =
            capSpec.spacing === "var(--kpress-caps-spacing, 0.021em)"
              ? 0.021
              : capSpec.spacing
                ? parseFloat(capSpec.spacing)
                : Number(h.default_tracking || 0);
          const effectiveTr = explicitTr !== null ? Number(explicitTr) : autoTr;
          const trSlider = panel.querySelector(`[data-pg-h-track="${lv}"]`);
          const trValEl = panel.querySelector(`[data-pg-h-tval="${lv}"]`);
          const trResetBtn = panel.querySelector(`[data-pg-h-resettrack="${lv}"]`);
          if (trSlider instanceof HTMLInputElement) {
            trSlider.value = String(effectiveTr);
          }
          if (trValEl) {
            const formatted = `${effectiveTr === 0 ? "0" : effectiveTr.toFixed(3).replace(/0+$/, "")}em`;
            trValEl.textContent = explicitTr !== null ? formatted : `${formatted}·`;
          }
          if (trResetBtn instanceof HTMLElement) {
            trResetBtn.hidden = explicitTr === null;
          }
        }
      };
      syncHeadingControls();
    };

    mountWeightSliders();
    mountScaleSliders();
    mountHeadingLayers();

    const drawer = document.getElementById("pg-drawer");
    const toggle = document.getElementById("pg-drawer-toggle");
    toggle?.addEventListener("click", () => {
      if (!drawer) {
        return;
      }
      const nextHidden = !drawer.hidden;
      drawer.hidden = nextHidden;
      toggle.classList.toggle("expanded", !nextHidden);
      toggle.setAttribute("aria-expanded", String(!nextHidden));
    });

    const copyYamlBtn = document.getElementById("pg-copy-yaml");
    copyYamlBtn?.addEventListener("click", async () => {
      const labelSpan = copyYamlBtn.querySelector("span:last-child");
      if (copyYamlBtn instanceof HTMLButtonElement) {
        copyYamlBtn.disabled = true;
      }
      try {
        const data = await apiJson("/playground/api/fontset-yaml", {
          method: "POST",
          body: JSON.stringify({ fontset: buildFontsetPayload() }),
        });
        const text = String(data?.yaml || "");
        try {
          await navigator.clipboard.writeText(text);
          if (labelSpan) {
            labelSpan.textContent = "Copied YAML!";
            setTimeout(() => {
              labelSpan.textContent = "Copy .fontset.yml";
            }, 1200);
          }
          showToast("Copied validated .fontset.yml to clipboard.", "ok");
        } catch (_clipErr) {
          window.prompt(".fontset.yml:", text);
        }
      } catch (err) {
        showToast(err?.message || "Could not serialize .fontset.yml.", "error");
      } finally {
        if (copyYamlBtn instanceof HTMLButtonElement) {
          copyYamlBtn.disabled = false;
        }
      }
    });

    const importBtn = document.getElementById("pg-import-yaml");
    const importDialog = document.getElementById("pg-import-dialog");
    const importForm = document.getElementById("pg-import-form");
    const importText = document.getElementById("pg-import-text");
    const importError = document.getElementById("pg-import-error");
    const importCancel = document.getElementById("pg-import-cancel");
    const importSubmit = document.getElementById("pg-import-submit");

    importBtn?.addEventListener("click", () => {
      if (importError) {
        importError.textContent = "";
        importError.hidden = true;
      }
      if (importDialog instanceof HTMLDialogElement) {
        importDialog.showModal();
        if (importText instanceof HTMLTextAreaElement) {
          importText.focus();
        }
      }
    });
    importCancel?.addEventListener("click", () => {
      if (importDialog instanceof HTMLDialogElement) {
        importDialog.close();
      }
    });
    importForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!(importText instanceof HTMLTextAreaElement)) {
        return;
      }
      const raw = importText.value.trim();
      if (!raw) {
        if (importError) {
          importError.textContent = "Paste a Fontset/v1 YAML or JSON document first.";
          importError.hidden = false;
        }
        return;
      }
      if (importError) {
        importError.textContent = "";
        importError.hidden = true;
      }
      if (importSubmit instanceof HTMLButtonElement) {
        importSubmit.disabled = true;
        importSubmit.textContent = "Validating…";
      }
      try {
        const data = await apiJson("/playground/api/fontset-import", {
          method: "POST",
          body: JSON.stringify({ text: raw }),
        });
        if (data?.fontset) {
          hydrateFromFontset(data.fontset, data.fontset.id);
          syncTopControls();
          syncDrawerInputs();
          applyState();
          importText.value = "";
          if (importDialog instanceof HTMLDialogElement) {
            importDialog.close();
          }
          showToast(
            `Loaded "${data.fontset.label}" (${data.fontset.id}) — click "Save to App…" to install.`,
            "ok",
          );
        }
      } catch (err) {
        if (importError) {
          importError.textContent = err?.message || "Invalid Fontset/v1 document.";
          importError.hidden = false;
        }
      } finally {
        if (importSubmit instanceof HTMLButtonElement) {
          importSubmit.disabled = false;
          importSubmit.textContent = "Load Fontset";
        }
      }
    });

    const saveBtn = document.getElementById("pg-save-fontset");
    const saveDialog = document.getElementById("pg-save-dialog");
    const saveForm = document.getElementById("pg-save-form");
    const saveIdInput = document.getElementById("pg-save-id");
    const saveLabelInput = document.getElementById("pg-save-label");
    const saveDescInput = document.getElementById("pg-save-desc");
    const savePullRow = document.getElementById("pg-save-pull-row");
    const savePullInput = document.getElementById("pg-save-pull");
    const saveNote = document.getElementById("pg-save-note");
    const saveError = document.getElementById("pg-save-error");
    const saveCancel = document.getElementById("pg-save-cancel");
    const saveSubmit = document.getElementById("pg-save-submit");

    let savePreviewDelivery = "cached";
    const updateSaveDialogMeta = () => {
      const candidateId =
        saveIdInput instanceof HTMLInputElement ? saveIdInput.value.trim() : "";
      const existing = registryFontsets.find((e) => e.id === candidateId);
      if (saveNote) {
        if (existing?.builtin) {
          saveNote.textContent = `Overrides built-in "${existing.label}" in Metabrowser's local font cache (reversible via Reset Override).`;
        } else if (existing) {
          saveNote.textContent = `Updates existing custom fontset "${existing.label}" in Metabrowser's local font cache.`;
        } else if (savePreviewDelivery === "system") {
          saveNote.textContent =
            "Saves a zero-network system fontset definition to Metabrowser's local font cache.";
        } else {
          saveNote.textContent =
            "Saves a new custom fontset to Metabrowser's local font cache.";
        }
      }
      if (saveSubmit instanceof HTMLButtonElement && !saveSubmit.disabled) {
        const willPull =
          savePreviewDelivery === "cached" &&
          savePullInput instanceof HTMLInputElement &&
          savePullInput.checked;
        saveSubmit.textContent = willPull ? "Save & Cache" : "Save Fontset";
      }
    };

    saveIdInput?.addEventListener("input", updateSaveDialogMeta);
    savePullInput?.addEventListener("change", updateSaveDialogMeta);

    saveBtn?.addEventListener("click", () => {
      const suggested = suggestFontsetMetadata();
      const preview = buildFontsetPayload(suggested);
      savePreviewDelivery = preview.delivery;
      if (saveIdInput instanceof HTMLInputElement) {
        saveIdInput.value = suggested.id;
      }
      if (saveLabelInput instanceof HTMLInputElement) {
        saveLabelInput.value = suggested.label;
      }
      if (saveDescInput instanceof HTMLInputElement) {
        saveDescInput.value = suggested.description;
      }
      if (savePullRow instanceof HTMLElement) {
        savePullRow.hidden = preview.delivery === "system";
      }
      if (savePullInput instanceof HTMLInputElement) {
        savePullInput.checked = true;
      }
      if (saveError) {
        saveError.textContent = "";
        saveError.hidden = true;
      }
      updateSaveDialogMeta();
      if (saveDialog instanceof HTMLDialogElement) {
        saveDialog.showModal();
        if (saveIdInput instanceof HTMLInputElement) {
          saveIdInput.focus();
          saveIdInput.select();
        }
      }
    });
    saveCancel?.addEventListener("click", () => {
      if (saveDialog instanceof HTMLDialogElement) {
        saveDialog.close();
      }
    });
    saveForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (
        !(saveIdInput instanceof HTMLInputElement) ||
        !(saveLabelInput instanceof HTMLInputElement)
      ) {
        return;
      }
      const id = saveIdInput.value.trim();
      const label = saveLabelInput.value.trim();
      const description =
        saveDescInput instanceof HTMLInputElement ? saveDescInput.value.trim() : "";
      if (!/^[a-z0-9][a-z0-9-]{0,31}$/.test(id)) {
        if (saveError) {
          saveError.textContent =
            "ID must be 1–32 lowercase letters, digits, or hyphens starting with a letter or digit.";
          saveError.hidden = false;
        }
        return;
      }
      if (!label) {
        if (saveError) {
          saveError.textContent = "Label is required.";
          saveError.hidden = false;
        }
        return;
      }
      const fontset = buildFontsetPayload({ id, label, description });
      const pull =
        fontset.delivery === "system"
          ? true
          : savePullInput instanceof HTMLInputElement
            ? savePullInput.checked
            : true;
      if (saveError) {
        saveError.textContent = "";
        saveError.hidden = true;
      }
      if (saveSubmit instanceof HTMLButtonElement) {
        saveSubmit.disabled = true;
        saveSubmit.textContent =
          pull && fontset.delivery === "cached" ? "Saving & caching…" : "Saving…";
      }
      try {
        const data = await apiJson(`/playground/api/fontsets/${encodeURIComponent(id)}`, {
          method: "POST",
          body: JSON.stringify({ fontset, pull }),
        });
        if (Array.isArray(data?.fontsets)) {
          registryFontsets = data.fontsets;
        }
        const savedEntry = data?.entry || findRegistryEntry(id);
        const savedId = savedEntry?.id || id;
        loadedPresetId = savedId;
        if (savedEntry?.fontset) {
          hydrateFromFontset(savedEntry.fontset, savedId);
        } else {
          preservedMeta.id = savedId;
          preservedMeta.label = label;
          preservedMeta.description = description;
          loadedBaselineState = cloneFontsetState(state);
        }
        syncTopControls();
        syncDrawerInputs();
        applyState();
        if (saveDialog instanceof HTMLDialogElement) {
          saveDialog.close();
        }
        const savedLabel = savedEntry?.label || label;
        const verb =
          savedEntry?.status === "cached"
            ? "Saved & cached"
            : savedEntry?.status === "not_cached"
              ? "Saved (not yet cached)"
              : "Saved";
        showToast(
          `${verb} "${savedLabel}" — reload Metabrowser to select it in Settings.`,
          "ok",
        );
      } catch (err) {
        if (saveError) {
          saveError.textContent = err?.message || "Could not save fontset.";
          saveError.hidden = false;
        }
      } finally {
        if (saveSubmit instanceof HTMLButtonElement) {
          saveSubmit.disabled = false;
        }
        updateSaveDialogMeta();
      }
    });

    const removeBtn = document.getElementById("pg-remove-fontset");
    removeBtn?.addEventListener("click", async () => {
      const entry = registryFontsets.find((e) => e.id === loadedPresetId);
      if (!entry || (entry.builtin && !entry.edited)) {
        return;
      }
      const promptMsg = entry.builtin
        ? `Reset built-in fontset "${entry.label}" back to its packaged default? This deletes your cached override.`
        : `Remove custom fontset "${entry.label}" (${entry.id}) and sweep its unused cached font blobs?`;
      if (!window.confirm(promptMsg)) {
        return;
      }
      if (removeBtn instanceof HTMLButtonElement) {
        removeBtn.disabled = true;
      }
      try {
        const data = await apiJson(
          `/playground/api/fontsets/${encodeURIComponent(entry.id)}`,
          { method: "DELETE" },
        );
        if (Array.isArray(data?.fontsets)) {
          registryFontsets = data.fontsets;
        }
        const targetId = entry.builtin ? entry.id : defaultPresetId();
        loadPreset(targetId);
        showToast(
          entry.builtin
            ? `Reset "${entry.label}" back to its stock built-in definition.`
            : `Removed custom fontset "${entry.label}".`,
          "ok",
        );
      } catch (err) {
        showToast(err?.message || "Could not remove fontset.", "error");
      } finally {
        if (removeBtn instanceof HTMLButtonElement) {
          removeBtn.disabled = false;
        }
        updateRemoveButton();
      }
    });

    const copyBtn = document.getElementById("pg-copy-css");
    copyBtn?.addEventListener("click", async () => {
      const labelSpan = copyBtn.querySelector("span:last-child");
      try {
        await navigator.clipboard.writeText(buildCssExport());
        if (labelSpan) {
          labelSpan.textContent = "Copied!";
          setTimeout(() => {
            labelSpan.textContent = "Copy CSS";
          }, 1200);
        }
      } catch (_err) {
        window.prompt("CSS overrides:", buildCssExport());
      }
    });

    document.getElementById("pg-reset-all")?.addEventListener("click", () => {
      const fresh = defaultState();
      fresh.tab = state.tab;
      Object.assign(state, fresh);
      const targetId = defaultPresetId();
      const targetEntry = findRegistryEntry(targetId);
      if (targetEntry?.fontset) {
        hydrateFromFontset(targetEntry.fontset, targetEntry.id);
      } else {
        preservedMeta = emptyPreservedMeta();
        loadedPresetId = targetId;
        loadedBaselineState = cloneFontsetState(state);
      }
      syncTopControls();
      syncDrawerInputs();
      applyState();
    });
  }

  function syncDrawerInputs() {
    for (const role of ["sans", "serif", "mono"]) {
      fontMenuPainters[role]?.();
    }
    for (const w of catalog.weights) {
      const input = document.querySelector(`[data-pg-slider="${w.id}"]`);
      const valEl = document.querySelector(`[data-pg-val="${w.id}"]`);
      if (input instanceof HTMLInputElement) {
        const val = Number(state[w.id]);
        input.min = String(Math.min(w.min, val));
        input.max = String(Math.max(w.max, val));
        input.value = String(val);
      }
      if (valEl) {
        valEl.textContent = String(state[w.id]);
      }
    }
    for (const s of catalog.scales) {
      const input = document.querySelector(`[data-pg-slider="${s.id}"]`);
      const valEl = document.querySelector(`[data-pg-val="${s.id}"]`);
      if (input instanceof HTMLInputElement) {
        input.value = String(state[s.id]);
      }
      if (valEl) {
        valEl.textContent = formatScaleVal(s, state[s.id]);
      }
    }
  }

  window.PlaygroundTuner = {
    state,
    applyState,
    loadPreset,
    isPresetModified,
    measureMetrics,
    buildCssExport,
    buildFontsetPayload,
    hydrateFromFontset,
    refreshFontsets,
    mountSingleMenu,
    loadOptionFont,
    roleStackWithOverrides,
    ensureRoleOverridesLoaded,
    describeFontWeights,
    syncDrawerInputs,
    setFont,
    stepFont,
  };
  renderTopControls();
  renderDrawerBody();
  applyState();
  scheduleIdleMonoPreload();
})();
