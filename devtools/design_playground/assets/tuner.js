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

  const defaultState = () => {
    const state = {
      tab: "overview",
      theme: "light",
      readingFont: "serif",
      sans: "source-sans-3",
      serif: "pt-serif",
      mono: "platform-mono",
      ligatures: "off",
      checks: "on",
      guides: "off",
    };
    for (const w of catalog.weights) {
      state[w.id] = w.default;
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
      const num = Number(params.get(w.id));
      if (Number.isFinite(num) && num >= w.min && num <= w.max) {
        state[w.id] = num;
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
      if (String(val) !== String(defaults[key])) {
        params.set(key, String(val));
      }
    }
    const encoded = params.toString();
    const next = encoded ? `#${encoded}` : window.location.pathname;
    window.history.replaceState(null, "", next);
  }

  function activePresetId(state) {
    const match = catalog.presets.find(
      (p) => p.sans === state.sans && p.serif === state.serif && p.mono === state.mono,
    );
    return match ? match.id : null;
  }

  const state = readHashState();
  const loadedLinks = new Map();
  const installedFaceIds = new Set();
  const statusEls = {};
  const fontMenuPainters = {};
  let paintPresets = () => {};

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
      rules.push(
        `@font-face {\n` +
          `  font-family: "${cssStr(option.probe)}";\n` +
          `  font-style: ${face.style || "normal"};\n` +
          `  font-display: swap;\n` +
          `  font-weight: ${face.weight};\n` +
          `  src: url("${cssStr(face.url)}") format("${cssStr(fmt)}");\n` +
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
    const loaded = matched.filter((f) => f.status === "loaded");
    const sourceFaces = matched.length > 0 ? matched : loaded;
    const rangeFace = sourceFaces.find((f) => /^\d+\s+\d+$/.test(String(f.weight).trim()));
    if (rangeFace) {
      const [lo, hi] = String(rangeFace.weight).trim().split(/\s+/);
      const prefix = option.source === "bundled" ? "bundled · " : "";
      return `${prefix}var ${lo}–${hi}`;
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
          document.fonts.load(`${primary} 16px "${option.probe}"`),
          new Promise((resolve) => setTimeout(resolve, 4500)),
        ]);
        // Warm remaining static weights in the background without blocking first paint.
        for (const w of weights) {
          if (w !== primary) {
            void document.fonts.load(`${w} 16px "${option.probe}"`).catch(() => {});
          }
        }
        return document.fonts.check(`16px "${option.probe}"`);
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
          document.fonts.load(`400 16px "${option.probe}"`),
          document.fonts.load(`600 16px "${option.probe}"`),
        ]),
        new Promise((resolve) => setTimeout(resolve, 4000)),
      ]);
      return document.fonts.check(`16px "${option.probe}"`);
    } catch (_err) {
      return false;
    }
  }

  async function ensureFontLoaded(role, option) {
    if (option.source === "system") {
      setStatus(role, describeFontWeights(option), "");
      return;
    }
    if (option.source === "bundled") {
      await loadOptionFont(option);
      setStatus(role, describeFontWeights(option), "info");
      return;
    }
    setStatus(role, "loading…", "warning");
    const ready = await loadOptionFont(option);
    if (ready) {
      setStatus(role, describeFontWeights(option), "info");
    } else {
      setStatus(role, "fallback", "danger");
    }
    measureMetrics();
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
    state[role] = next.id;
    fontMenuPainters[role]?.();
    applyState();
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
    const proseStack = state.readingFont === "sans" ? sans.stack : serif.stack;

    // Update every production chrome + KPress host font token so changing UI Sans,
    // Doc Serif, or Monospace reaches chrome, headings, tables, metadata, and prose alike.
    root.style.setProperty("--app-sans", sans.stack);
    root.style.setProperty("--app-sans-clean", sans.stack);
    root.style.setProperty("--app-sans-system", sans.stack);
    root.style.setProperty("--font-sans", sans.stack);
    root.style.setProperty("--prose-sans-font", sans.stack);
    root.style.setProperty("--kpress-host-font-sans", sans.stack);
    root.style.setProperty("--kpress-host-font-body", sans.stack);
    root.style.setProperty("--kpress-host-font-serif", serif.stack);
    root.style.setProperty("--kpress-host-font-prose", proseStack);
    root.style.setProperty("--app-mono", mono.stack);
    root.style.setProperty("--font-mono", mono.stack);
    root.style.setProperty("--kpress-host-font-mono", mono.stack);

    const defaults = defaultState();
    for (const w of catalog.weights) {
      root.style.setProperty(w.css_var, String(state[w.id]));
    }
    root.dataset.pgOverrideProseBody = state.proseBody !== defaults.proseBody ? "on" : "off";
    root.dataset.pgOverrideProseHeading =
      state.proseHeading !== defaults.proseHeading ? "on" : "off";
    root.dataset.pgOverrideMonoBody = state.monoBody !== defaults.monoBody ? "on" : "off";
    root.dataset.pgOverrideMonoBold = state.monoBold !== defaults.monoBold ? "on" : "off";

    for (const s of catalog.scales) {
      const val = s.unit === "" ? Number(state[s.id]).toFixed(2) : String(state[s.id]);
      root.style.setProperty(s.css_var, `${val}${s.unit}`);
    }
    root.style.setProperty("--kpress-host-font-size-base", `${state.docBodyPx}px`);

    paintPresets();
    void ensureFontLoaded("sans", sans);
    void ensureFontLoaded("serif", serif);
    void ensureFontLoaded("mono", mono);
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
  }

  function buildCssExport() {
    const sans = findFont("sans", state.sans);
    const serif = findFont("serif", state.serif);
    const mono = findFont("mono", state.mono);
    const lines = [
      ":root {",
      `  --font-sans: ${sans.stack};`,
      `  --kpress-host-font-serif: ${serif.stack};`,
      `  --font-mono: ${mono.stack};`,
      `  --kpress-host-font-mono: ${mono.stack};`,
    ];
    for (const w of catalog.weights) {
      lines.push(`  ${w.css_var}: ${state[w.id]};`);
    }
    for (const s of catalog.scales) {
      const val = s.unit === "" ? Number(state[s.id]).toFixed(2) : String(state[s.id]);
      lines.push(`  ${s.css_var}: ${val}${s.unit};`);
    }
    lines.push("}");
    return lines.join("\n");
  }

  function mountSingleMenu(host, spec, getValue, onPick) {
    let open = false;
    const anyLabel = spec.anyLabel ?? spec.options[0]?.label ?? "";
    const anyValue = spec.anyValue ?? spec.options[0]?.value ?? "";
    const menuOptions =
      spec.anyLabel !== undefined
        ? spec.options
        : spec.options.slice(1);
    const paint = () => {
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
        const picked = value === null ? anyValue : value;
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

    const mountGroup = (id, spec, onPick) => {
      const host = document.getElementById(id);
      if (!host) {
        return;
      }
      const paint = (value) => {
        host.innerHTML = controls.groupHtml({ ...spec, value, layout: "joined", select: "one" });
      };
      paint(spec.value);
      controls.bind(host, {
        onChange(_key, value) {
          if (typeof value === "string") {
            paint(value);
            onPick(value);
          }
        },
      });
    };

    mountGroup(
      "pg-theme-control",
      {
        key: "pg-theme",
        label: "Theme",
        value: state.theme,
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
      {
        key: "pg-reading",
        label: "Prose reading font",
        value: state.readingFont,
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
      "pg-ligatures-control",
      {
        key: "pg-ligatures",
        label: "Monospace ligatures",
        value: state.ligatures,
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
      {
        key: "pg-checks",
        label: "Selection check marks",
        value: state.checks,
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
      {
        key: "pg-guides",
        label: "Optical centerline guides",
        value: state.guides,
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
          label: "Preset",
          menuId: "pg-menu-preset",
          anyLabel: "Custom (ad-hoc)",
          anyValue: "__custom__",
          options: catalog.presets.map((p) => ({ value: p.id, label: p.label })),
        },
        () => activePresetId(state) ?? "__custom__",
        (value) => {
          const preset = catalog.presets.find((p) => p.id === value);
          if (!preset) {
            return;
          }
          state.sans = preset.sans;
          state.serif = preset.serif;
          state.mono = preset.mono;
          syncDrawerInputs();
          applyState();
        },
      );
    }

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
        .join("");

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
              options: catalog[role].map((o) => ({ value: o.id, label: o.label, tip: o.note })),
            },
            () => state[role],
            (picked) => {
              state[role] = picked;
              applyState();
            },
          );
        }
      }
    }

    const mountSliders = (containerId, specs, fmt) => {
      const host = document.getElementById(containerId);
      if (!host) {
        return;
      }
      host.innerHTML = specs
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
        const spec = specs.find((s) => s.id === id);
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

    mountSliders("pg-weight-sliders", catalog.weights, (_s, v) => String(v));
    mountSliders("pg-scale-sliders", catalog.scales, (s, v) =>
      s.unit === "" ? `${Number(v).toFixed(2)}×` : `${v}${s.unit}`,
    );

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
      renderTopControls();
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
        input.value = String(state[w.id]);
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
        valEl.textContent =
          s.unit === "" ? `${Number(state[s.id]).toFixed(2)}×` : `${state[s.id]}${s.unit}`;
      }
    }
  }

  window.PlaygroundTuner = {
    state,
    applyState,
    measureMetrics,
    buildCssExport,
    mountSingleMenu,
    loadOptionFont,
    describeFontWeights,
    syncDrawerInputs,
    stepFont,
  };
  renderTopControls();
  renderDrawerBody();
  applyState();
  scheduleIdleMonoPreload();
})();
