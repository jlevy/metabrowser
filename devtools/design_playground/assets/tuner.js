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
  const statusEls = {};
  const fontMenuPainters = {};
  let paintPresets = () => {};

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

  async function ensureFontLoaded(role, option) {
    if (option.source === "bundled") {
      setStatus(role, "bundled", "info");
      return;
    }
    if (option.source === "system") {
      setStatus(role, "system", "");
      return;
    }
    if (!option.google_css) {
      setStatus(role, "local", "");
      return;
    }
    setStatus(role, "loading…", "warning");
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
      setStatus(role, "fallback", "danger");
      return;
    }
    try {
      await Promise.race([
        document.fonts.load(`400 16px "${option.probe}"`),
        new Promise((resolve) => setTimeout(resolve, 4000)),
      ]);
      const ready = document.fonts.check(`16px "${option.probe}"`);
      setStatus(role, ready ? "loaded" : "fallback", ready ? "info" : "danger");
    } catch (_err) {
      setStatus(role, "fallback", "danger");
    }
    measureMetrics();
  }

  function applyState() {
    root.dataset.theme = state.theme;
    root.dataset.readingFont = state.readingFont;
    root.dataset.pgLigatures = state.ligatures;
    root.dataset.pgChecks = state.checks;
    root.dataset.pgGuides = state.guides;

    const sans = findFont("sans", state.sans);
    const serif = findFont("serif", state.serif);
    const mono = findFont("mono", state.mono);

    root.style.setProperty("--app-sans", sans.stack);
    root.style.setProperty("--kpress-host-font-sans", sans.stack);
    root.style.setProperty("--kpress-font-sans", sans.stack);
    root.style.setProperty("--kpress-host-font-serif", serif.stack);
    root.style.setProperty("--kpress-font-serif", serif.stack);
    root.style.setProperty("--app-mono", mono.stack);
    root.style.setProperty("--kpress-host-font-mono", mono.stack);
    root.style.setProperty("--kpress-font-mono", mono.stack);

    for (const w of catalog.weights) {
      root.style.setProperty(w.css_var, String(state[w.id]));
    }
    for (const s of catalog.scales) {
      const val = s.unit === "em" ? Number(state[s.id]).toFixed(2) : String(state[s.id]);
      root.style.setProperty(s.css_var, `${val}${s.unit}`);
    }

    paintPresets();
    void ensureFontLoaded("sans", sans);
    void ensureFontLoaded("serif", serif);
    void ensureFontLoaded("mono", mono);
    writeHashState(state);
    measureMetrics();
    window.dispatchEvent(new CustomEvent("playground:state", { detail: { ...state } }));
  }

  function measureProbe(styleText) {
    const host = document.getElementById("pg-probe-host");
    if (!host) {
      return { ex: 0, em: 0 };
    }
    host.innerHTML =
      `<div style="${styleText}"><span style="display:inline-block;height:1ex;width:1px"></span>` +
      `<span style="display:inline-block;height:1em;width:1px"></span></div>`;
    const spans = host.querySelectorAll("span");
    const ex = spans[0]?.getBoundingClientRect().height || 0;
    const em = spans[1]?.getBoundingClientRect().height || 0;
    return { ex, em };
  }

  function measureMetrics() {
    const bar = document.getElementById("pg-metrics-bar");
    if (!bar) {
      return;
    }
    const proseFamily =
      state.readingFont === "sans" ? "var(--app-sans)" : "var(--kpress-host-font-serif)";
    const samples = [
      ["UI Sans", "font-family:var(--app-sans);font-size:13px"],
      ["Doc Prose", `font-family:${proseFamily};font-size:var(--pg-doc-body-size)`],
      [
        "Inline Code",
        "font-family:var(--app-mono);font-size:calc(var(--pg-doc-body-size) * var(--pg-inline-code-scale) / 1em)",
      ],
      [
        "Code Block",
        "font-family:var(--app-mono);font-size:calc(var(--pg-doc-body-size) * var(--pg-code-block-scale) / 1em)",
      ],
      ["Mono Block", "font-family:var(--app-mono);font-size:var(--mono-block-font-size)"],
    ];
    bar.innerHTML = samples
      .map(([name, css]) => {
        const m = measureProbe(css);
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
      `  --app-sans: ${sans.stack};`,
      `  --kpress-host-font-serif: ${serif.stack};`,
      `  --app-mono: ${mono.stack};`,
      `  --kpress-host-font-mono: ${mono.stack};`,
    ];
    for (const w of catalog.weights) {
      lines.push(`  ${w.css_var}: ${state[w.id]};`);
    }
    for (const s of catalog.scales) {
      const val = s.unit === "em" ? Number(state[s.id]).toFixed(2) : String(state[s.id]);
      lines.push(`  ${s.css_var}: ${val}${s.unit};`);
    }
    lines.push("}");
    return lines.join("\n");
  }

  function mountSingleMenu(host, spec, getValue, onPick) {
    let open = false;
    const paint = () => {
      const current = getValue();
      const first = spec.options[0];
      host.innerHTML = controls.menuGroupHtml({
        key: spec.key,
        label: spec.label,
        select: "one",
        menuId: spec.menuId,
        anyLabel: first.label,
        anyValue: first.value,
        value: current,
        open,
        options: spec.options.slice(1).map((o) => ({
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
      onChange(_key, value) {
        open = false;
        const picked = typeof value === "string" ? value : spec.options[0].value;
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
        label: "Reading font",
        value: state.readingFont,
        options: [
          { value: "serif", label: "Serif" },
          { value: "sans", label: "Sans" },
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
    if (presetsEl) {
      paintPresets = () => {
        presetsEl.innerHTML = controls.groupHtml({
          key: "pg-preset",
          label: "Font presets",
          layout: "wrap",
          select: "one",
          value: activePresetId(state),
          options: catalog.presets.map((p) => ({ value: p.id, label: p.label })),
        });
      };
      paintPresets();
      controls.bind(presetsEl, {
        onChange(_key, value) {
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
      });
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
            `<span class="file-header-badge file-header-badge-compact" data-pg-status="${role}">bundled</span>` +
            `</div>`,
        )
        .join("");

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
      s.unit === "em" ? `${Number(v).toFixed(2)}em` : `${v}${s.unit}`,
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
          s.unit === "em" ? `${Number(state[s.id]).toFixed(2)}em` : `${state[s.id]}${s.unit}`;
      }
    }
  }

  window.PlaygroundTuner = { state, applyState, measureMetrics, buildCssExport, mountSingleMenu };
  renderTopControls();
  renderDrawerBody();
  applyState();
})();
