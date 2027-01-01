// @ts-check
(() => {
  const root = document.documentElement;
  const darkQuery = matchMedia("(prefers-color-scheme: dark)");

  /** @param {string} key @param {string} value */
  function savePref(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {
      // Storage can be blocked in private contexts.
    }
  }

  /** @param {string} mode */
  function applyTheme(mode) {
    const valid = mode === "light" || mode === "dark" ? mode : "system";
    const resolved = valid === "system" ? (darkQuery.matches ? "dark" : "light") : valid;
    root.dataset.kpressTheme = valid;
    root.dataset.kpressResolvedTheme = resolved;
    for (const seg of document.querySelectorAll("#settings-menu [data-theme-choice]")) {
      if (seg instanceof HTMLButtonElement) {
        seg.setAttribute("aria-checked", String(seg.dataset.themeChoice === valid));
      }
    }
  }

  /** @param {string} face */
  function applyProseFont(face) {
    const next = face === "serif" ? "serif" : "sans";
    root.dataset.kpressProseFont = next;
    for (const seg of document.querySelectorAll("#settings-menu [data-font-choice]")) {
      if (seg instanceof HTMLButtonElement) {
        seg.setAttribute("aria-checked", String(seg.dataset.fontChoice === next));
      }
    }
  }

  // Metabrowser's exact gear -> #settings-menu popover (click-to-open-then-pick).
  const settingsControl = document.getElementById("settings-control");
  const settingsBtn = document.getElementById("settings-btn");
  const settingsMenu = document.getElementById("settings-menu");
  if (
    settingsControl instanceof HTMLElement &&
    settingsBtn instanceof HTMLButtonElement &&
    settingsMenu instanceof HTMLElement
  ) {
    applyTheme(root.dataset.kpressTheme || "system");
    if (settingsMenu.querySelector("[data-font-choice]")) {
      applyProseFont(root.dataset.kpressProseFont || "sans");
    }

    const positionMenu = () => {
      const rect = settingsBtn.getBoundingClientRect();
      const width = settingsMenu.offsetWidth || 190;
      const left = Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8));
      settingsMenu.style.top = `${Math.round(rect.bottom + 4)}px`;
      settingsMenu.style.left = `${Math.round(left)}px`;
    };

    /** @param {boolean} open */
    const setMenuOpen = (open) => {
      settingsControl.setAttribute("aria-expanded", String(open));
      settingsBtn.setAttribute("aria-expanded", String(open));
      settingsMenu.hidden = !open;
      if (open) {
        positionMenu();
      }
    };

    settingsBtn.onclick = (event) => {
      event.stopPropagation();
      setMenuOpen(Boolean(settingsMenu.hidden));
    };

    for (const seg of settingsMenu.querySelectorAll("[data-theme-choice]")) {
      if (seg instanceof HTMLButtonElement) {
        seg.onclick = () => {
          const choice = seg.dataset.themeChoice || "system";
          savePref("kpress.theme", choice);
          applyTheme(choice);
        };
      }
    }

    for (const seg of settingsMenu.querySelectorAll("[data-font-choice]")) {
      if (seg instanceof HTMLButtonElement) {
        seg.onclick = () => {
          const choice = seg.dataset.fontChoice || "sans";
          savePref("kpress.proseFont", choice);
          applyProseFont(choice);
        };
      }
    }

    document.addEventListener("click", (event) => {
      if (
        !settingsMenu.hidden &&
        event.target instanceof Node &&
        !settingsMenu.contains(event.target) &&
        !settingsControl.contains(event.target)
      ) {
        setMenuOpen(false);
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !settingsMenu.hidden) {
        setMenuOpen(false);
        settingsBtn.focus();
      }
    });
    window.addEventListener("resize", () => {
      if (!settingsMenu.hidden) {
        positionMenu();
      }
    });
    darkQuery.addEventListener("change", () => {
      if ((root.dataset.kpressTheme || "system") === "system") {
        applyTheme("system");
      }
    });
  }

  // Mobile manual-rail drawer on /docs/ pages.
  const drawerToggle = document.getElementById("doc-drawer-toggle");
  const drawerBackdrop = document.getElementById("doc-backdrop");
  if (drawerToggle instanceof HTMLButtonElement && drawerBackdrop instanceof HTMLElement) {
    /** @param {boolean} open */
    const setDrawer = (open) => {
      document.body.classList.toggle("mb-docs-nav-open", open);
      drawerToggle.setAttribute("aria-expanded", String(open));
      drawerBackdrop.hidden = !open;
    };
    drawerToggle.onclick = () => setDrawer(!document.body.classList.contains("mb-docs-nav-open"));
    drawerBackdrop.onclick = () => setDrawer(false);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && document.body.classList.contains("mb-docs-nav-open")) {
        setDrawer(false);
        drawerToggle.focus();
      }
    });
  }

  // Homepage-only interactive start strip and quiet feature showcase.
  const screenEl = document.getElementById("screen");
  if (!(screenEl instanceof HTMLElement)) {
    return;
  }

  /** @template {Element} T
   * @param {string} selector
   * @param {new () => T} kind
   * @returns {T} */
  function get(selector, kind) {
    const element = document.querySelector(selector);
    if (!(element instanceof kind)) {
      throw new Error(`Missing ${selector}`);
    }
    return element;
  }

  /** @param {HTMLDialogElement} modal */
  function wireBackdropClose(modal) {
    let backdropDown = false;
    modal.addEventListener("pointerdown", (event) => {
      backdropDown = event.target === modal;
    });
    modal.addEventListener("click", (event) => {
      const startedOnBackdrop = backdropDown;
      backdropDown = false;
      if (!startedOnBackdrop || event.target !== modal) {
        return;
      }
      const rect = modal.getBoundingClientRect();
      const inside =
        event.clientX >= rect.left &&
        event.clientX <= rect.right &&
        event.clientY >= rect.top &&
        event.clientY <= rect.bottom;
      if (!inside) {
        modal.close();
      }
    });
  }

  const macDialog = get("#mac-install-dialog", HTMLDialogElement);
  const downloadLink = get("#download", HTMLAnchorElement);
  const macTrigger = get("#mac-install-trigger", HTMLButtonElement);
  /** @type {HTMLElement | null} */
  let macDialogOpener = null;
  wireBackdropClose(macDialog);
  for (const button of document.querySelectorAll("button[data-copy-command]")) {
    if (!(button instanceof HTMLButtonElement)) {
      continue;
    }
    const bar = button.closest(".mb-command-bar");
    const code = bar?.querySelector("code");
    const feedback = button.querySelector("span");
    if (!(code instanceof HTMLElement) || !(feedback instanceof HTMLElement)) {
      continue;
    }
    const copyLabel = feedback.textContent;
    button.hidden = false;
    let generation = 0;
    button.onclick = async () => {
      const current = ++generation;
      try {
        await navigator.clipboard.writeText(code.textContent ?? "");
        if (generation === current) {
          feedback.textContent = "Copied";
        }
      } catch {
        if (generation !== current) {
          return;
        }
        window.getSelection()?.selectAllChildren(code);
        feedback.textContent = "Selected";
      }
      setTimeout(() => {
        if (generation === current) {
          feedback.textContent = copyLabel;
        }
      }, 1500);
    };
  }

  const screen = screenEl;
  const still = get("#still", HTMLAnchorElement);
  const image = get("#still img", HTMLImageElement);
  const screenshot = get("#screenshot", HTMLAnchorElement);
  const play = get("#play", HTMLButtonElement);
  const playLabel = get("#play .mb-btn-label", HTMLElement);
  const dialog = get("#walkthrough-dialog", HTMLDialogElement);
  const tour = get("#tour", HTMLAnchorElement);
  const full = get("#walkthrough-dialog video", HTMLVideoElement);
  const list = get(".tabs", HTMLElement);
  const tabs = [...list.querySelectorAll("a")];
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const connection = /** @type {Navigator & {connection?: {saveData?: boolean}}} */ (navigator)
    .connection;
  let visible = false;
  let paused = false;
  /** @type {HTMLVideoElement | undefined} */
  let clip;

  wireBackdropClose(dialog);

  /** @param {boolean} playing */
  function setPlayState(playing) {
    play.dataset.state = playing ? "playing" : "paused";
    play.setAttribute("aria-label", playing ? "Pause clip" : "Play clip");
    playLabel.textContent = playing ? "Pause" : "Play";
  }

  function sync() {
    const video = clip;
    if (!video) {
      return;
    }
    if (paused || !visible || document.hidden || dialog.open || macDialog.open) {
      video.pause();
      return;
    }
    if (!video.src) {
      video.src = video.dataset.src ?? "";
    }
    video.play().catch((error) => {
      if (video !== clip || error.name === "AbortError") {
        return;
      }
      paused = true;
      setPlayState(false);
    });
  }

  /** @param {HTMLElement} opener */
  function openMacDialog(opener) {
    macDialogOpener = opener;
    if (!macDialog.open) {
      macDialog.showModal();
      sync();
    }
  }

  downloadLink.onclick = (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
      return;
    }
    openMacDialog(downloadLink);
  };
  macTrigger.onclick = () => {
    openMacDialog(macTrigger);
  };
  macDialog.onclose = () => {
    sync();
    const opener = macDialogOpener;
    macDialogOpener = null;
    opener?.focus();
  };

  /** @param {HTMLAnchorElement} active */
  function select(active) {
    for (const tab of tabs) {
      tab.classList.toggle("active", tab === active);
      tab.setAttribute("aria-selected", String(tab === active));
      tab.tabIndex = tab === active ? 0 : -1;
    }
    screen.setAttribute("aria-labelledby", active.id);
    const caption = active.dataset.caption ?? "";
    get(".caption", HTMLElement).textContent = caption;
    still.href = screenshot.href = image.src = active.href;
    image.alt = caption;
    still.hidden = false;
    if (clip) {
      clip.pause();
      clip.removeAttribute("src");
      clip.load();
      clip.remove();
      clip = undefined;
    }
    play.hidden = !active.dataset.video;
    if (!active.dataset.video) {
      return;
    }
    const video = document.createElement("video");
    clip = video;
    video.dataset.src = active.dataset.video;
    video.muted = video.loop = video.playsInline = true;
    video.preload = "none";
    video.poster = active.href;
    video.setAttribute("aria-label", caption);
    video.onplaying = () => {
      if (clip !== video) {
        return;
      }
      still.hidden = true;
      setPlayState(true);
    };
    video.onpause = () => {
      if (clip === video) {
        setPlayState(false);
      }
    };
    video.onerror = () => {
      if (clip !== video) {
        return;
      }
      video.remove();
      clip = undefined;
      still.hidden = false;
      play.hidden = true;
    };
    screen.append(video);
    setPlayState(false);
    paused = motion.matches || Boolean(connection?.saveData);
    sync();
  }

  list.setAttribute("role", "tablist");
  screen.setAttribute("role", "tabpanel");
  for (const [index, tab] of tabs.entries()) {
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", screen.id);
    tab.onclick = (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
        return;
      }
      event.preventDefault();
      select(tab);
    };
    tab.onkeydown = (event) => {
      const positions = {
        ArrowLeft: (index + tabs.length - 1) % tabs.length,
        ArrowRight: (index + 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
        " ": index,
      };
      const key = /** @type {keyof typeof positions} */ (event.key);
      if (!Object.hasOwn(positions, key)) {
        return;
      }
      event.preventDefault();
      const next = tabs[positions[key]];
      next.focus();
      select(next);
    };
  }
  select(tabs[0]);
  play.onclick = () => {
    paused = !clip?.paused;
    sync();
  };
  new IntersectionObserver((entries) => {
    // The screen can cross both edges before a queued callback runs.
    visible = entries[entries.length - 1].isIntersecting;
    sync();
  }).observe(screen);
  document.addEventListener("visibilitychange", sync);
  motion.onchange = () => {
    if (motion.matches) {
      paused = true;
    }
    sync();
  };

  tour.onclick = (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    dialog.showModal();
    sync();
    full.src = tour.href;
    // Browser playback policy can still require the viewer to press Play.
    full.play().catch(() => {
      if (dialog.open) {
        full.focus();
      }
    });
  };
  dialog.onclose = () => {
    full.pause();
    full.removeAttribute("src");
    full.load();
    sync();
  };
})();
