// @ts-check
(() => {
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

  const copy = get("#copy", HTMLButtonElement);
  const feedback = get("#copy span", HTMLElement);
  const copyLabel = feedback.textContent;
  const command = get(".command code", HTMLElement);
  const examples = get(".examples div", HTMLElement);
  const hint = get(".hint", HTMLElement);
  get("#download", HTMLAnchorElement).onclick = () => {
    get(".mac-guide", HTMLElement).hidden = false;
  };
  examples.hidden = false;
  copy.hidden = false;
  let generation = 0;
  for (const button of examples.querySelectorAll("button")) {
    button.onclick = () => {
      generation++;
      feedback.textContent = copyLabel;
      for (const other of examples.querySelectorAll("button")) {
        other.classList.toggle("active", other === button);
        other.setAttribute("aria-pressed", String(other === button));
      }
      get("#target", HTMLElement).textContent = button.dataset.target ?? ".";
      get(".hint code", HTMLElement).textContent = button.dataset.search ?? "";
      hint.hidden = !button.dataset.search;
    };
  }
  copy.onclick = async () => {
    const current = ++generation;
    try {
      await navigator.clipboard.writeText(command.textContent ?? "");
      if (generation === current) {
        feedback.textContent = "Copied";
      }
    } catch {
      if (generation !== current) {
        return;
      }
      window.getSelection()?.selectAllChildren(command);
      feedback.textContent = "Selected";
    }
    setTimeout(() => {
      if (generation === current) {
        feedback.textContent = copyLabel;
      }
    }, 1500);
  };

  const screen = get("#screen", HTMLElement);
  const still = get("#still", HTMLAnchorElement);
  const image = get("#still img", HTMLImageElement);
  const screenshot = get("#screenshot", HTMLAnchorElement);
  const play = get("#play", HTMLButtonElement);
  const dialog = get("dialog", HTMLDialogElement);
  const tour = get("#tour", HTMLAnchorElement);
  const full = get("dialog video", HTMLVideoElement);
  const list = get(".tabs", HTMLElement);
  const tabs = [...list.querySelectorAll("a")];
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const connection = /** @type {Navigator & {connection?: {saveData?: boolean}}} */ (navigator)
    .connection;
  let visible = false;
  let paused = false;
  /** @type {HTMLVideoElement | undefined} */
  let clip;

  function sync() {
    const video = clip;
    if (!video) {
      return;
    }
    if (paused || !visible || document.hidden || dialog.open) {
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
      play.textContent = "Play";
    });
  }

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
      play.textContent = "Pause";
    };
    video.onpause = () => {
      if (clip === video) {
        play.textContent = "Play";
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
    play.textContent = "Play";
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
  function markLocation() {
    for (const link of document.querySelectorAll(".site-bar nav a")) {
      const current = link.getAttribute("href") === (location.hash || "#get-started");
      link.classList.toggle("active", current);
      if (current) {
        link.setAttribute("aria-current", "location");
      } else {
        link.removeAttribute("aria-current");
      }
    }
  }
  window.addEventListener("hashchange", markLocation);
  markLocation();
})();
