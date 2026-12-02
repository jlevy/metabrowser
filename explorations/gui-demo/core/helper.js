// The page helper: injected at document start by a backend's driver, in no product build.
// It turns a named target into a rectangle and a point to press, answers waits from the
// readiness signals the page already has, and logs what the page saw (input events and
// per-frame state), all on the page's own clock.
//
// The driver sets `window.__guiDemoConfig` in the same injected script, before this file:
// `{ targets, waits, regions, busy, stillFrames }`, the target map as loaded
// (core/scenario.mjs) and the take's settings.
//
// Every time is in milliseconds since the Unix epoch, `performance.timeOrigin +
// performance.now()`, so a driver in another process can put its own events and a camera's
// frames on the same clock. An input event's time is its `timeStamp`, when the browser
// made the event, not when a handler ran.
//
// Each frame is read once, after that frame's style and layout and before it paints, by
// the transitions recorder's method (explorations/performance-loop/transitions-recorder.mjs,
// `recorderMain`): the frame's `requestAnimationFrame` callback creates a ResizeObserver on
// the document element, whose first observation is delivered in the same frame's rendering
// steps, after layout. The reads force no layout, and what they see is what the frame
// paints.
(() => {
  if (window.__guiDemo) {
    return;
  }
  const config = window.__guiDemoConfig;
  const NativeResizeObserver = window.ResizeObserver;
  const epoch = () => performance.timeOrigin + performance.now();
  /** @param {number} timeStamp a time on the page's timeline */
  const toEpoch = (timeStamp) => performance.timeOrigin + timeStamp;

  // --------------------------------------------------------------------------- targets

  /** @param {string} value an argument going inside a quoted attribute value */
  const quoted = (value) => value.replace(/["\\]/g, "\\$&");
  /** @param {string} text @param {string[]} args @param {(value: string) => string} how */
  const fill = (text, args, how) => text.replace(/\$(\d)/g, (_whole, n) => how(args[n - 1] ?? ""));

  /** @param {string} name @param {string[]} args */
  function find(name, args) {
    const spec = config.targets[name];
    if (typeof spec === "string") {
      return document.querySelector(fill(spec, args, quoted));
    }
    if (spec.selector !== undefined) {
      const text = spec.text === undefined ? null : fill(spec.text, args, String).toLowerCase();
      const all = [...document.querySelectorAll(fill(spec.selector, args, quoted))].filter(
        (element) => text === null || (element.textContent ?? "").trim().toLowerCase() === text,
      );
      const nth = spec.nth === undefined ? 1 : Number(fill(spec.nth, args, String));
      return all[nth - 1] ?? null;
    }
    const scope = document.querySelector(spec.within);
    const wanted = fill(spec.name, args, String).toLowerCase();
    for (const element of scope?.querySelectorAll(`[role="${spec.role}"]`) ?? []) {
      const label = (element.getAttribute("aria-label") ?? element.textContent ?? "").trim();
      if (label.toLowerCase() === wanted) {
        return element;
      }
    }
    return null;
  }

  /**
   * The pointer a person would see at a point: the computed `cursor`, with `auto` read as
   * a browser reads it, an I-beam over a text field or selectable text and an arrow
   * elsewhere.
   * @param {number} x @param {number} y @param {EventTarget | null} target
   */
  function cursorAt(x, y, target) {
    if (!(target instanceof Element)) {
      return "default";
    }
    const style = getComputedStyle(target);
    if (style.cursor !== "auto") {
      return style.cursor;
    }
    if (target.matches("textarea, input:not([type]), input[type=text], input[type=search]")) {
      return "text";
    }
    if (style.userSelect !== "none") {
      const caret = document.caretPositionFromPoint?.(x, y);
      const node = caret?.offsetNode;
      if (node?.nodeType === Node.TEXT_NODE) {
        const range = document.createRange();
        range.selectNodeContents(node);
        for (const box of range.getClientRects()) {
          if (x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) {
            return "text";
          }
        }
      }
    }
    return "default";
  }

  /**
   * A target's rectangle and the point to press, after scrolling it into view. `hit` says
   * whether a press at the point would reach the target and not something over it.
   * @param {string} name @param {string[]} args
   */
  function locate(name, args) {
    const element = find(name, args);
    if (element === null) {
      return { found: false };
    }
    const before = element.getBoundingClientRect();
    element.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
    const box = element.getBoundingClientRect();
    // Where in the rectangle to press: its middle, unless the map says. A selector given
    // as a bare string has no `at` of its own to read (a string's `at` is a method).
    const spec = config.targets[name];
    const at = (typeof spec === "object" ? spec.at : undefined) ?? [0.5, 0.5];
    const x = Math.round(box.left + box.width * at[0]);
    const y = Math.round(box.top + box.height * at[1]);
    const top = document.elementFromPoint(x, y);
    // A layer that takes the target's input (`under` in the map) counts as the target.
    const under = typeof spec === "object" ? spec.under : undefined;
    const reaches =
      top !== null &&
      (top === element ||
        element.contains(top) ||
        (under !== undefined && top.closest(under)?.contains(element) === true));
    return {
      found: true,
      rect: { x: box.left, y: box.top, w: box.width, h: box.height },
      point: { x, y },
      hit: reaches,
      scrolled: before.top !== box.top || before.left !== box.left,
      cursor: cursorAt(x, y, top),
    };
  }

  // ------------------------------------------------------------------------ input seen

  /** @type {object[]} */
  let inputs = [];
  // Presses, releases, and wheel turns, numbered as they are seen: what a wait is counted
  // from. `mark` gives the number so far, and a wait names the first one after its mark.
  /** @type {{t: number, seen: number}[]} */
  const discrete = [];
  for (const type of ["mousemove", "mousedown", "mouseup", "click", "wheel", "keydown", "keyup"]) {
    window.addEventListener(
      type,
      (event) => {
        const entry = {
          type,
          t: toEpoch(event.timeStamp),
          seen: epoch(),
          trusted: event.isTrusted,
        };
        if (event instanceof MouseEvent) {
          entry.x = event.clientX;
          entry.y = event.clientY;
          entry.cursor = cursorAt(event.clientX, event.clientY, event.target);
        } else if (event instanceof KeyboardEvent) {
          entry.key = event.key;
        }
        inputs.push(entry);
        if (type !== "mousemove") {
          discrete.push({ t: entry.t, seen: entry.seen });
        }
      },
      { capture: true, passive: true },
    );
  }

  // ----------------------------------------------------------------------- frame state

  let mutations = 0;
  new MutationObserver((records) => {
    mutations += records.length;
  }).observe(document, { subtree: true, childList: true, attributes: true, characterData: true });

  /**
   * Whether any of an element could be seen: it is rendered, not transparent or hidden,
   * and some of its box is left inside the window and inside every ancestor that clips
   * its overflow. A collapsed folder keeps its loading placeholder laid out, with a height,
   * inside a group of no height that clips it.
   * @param {Element} element
   */
  const shown = (element) => {
    if (!element.checkVisibility({ opacityProperty: true, visibilityProperty: true })) {
      return false;
    }
    const box = element.getBoundingClientRect();
    let left = Math.max(box.left, 0);
    let top = Math.max(box.top, 0);
    let right = Math.min(box.right, innerWidth);
    let bottom = Math.min(box.bottom, innerHeight);
    for (let up = element.parentElement; up !== null; up = up.parentElement) {
      if (right - left < 1 || bottom - top < 1) {
        return false;
      }
      const style = getComputedStyle(up);
      if (style.overflowX !== "visible" || style.overflowY !== "visible") {
        const clip = up.getBoundingClientRect();
        left = Math.max(left, clip.left);
        top = Math.max(top, clip.top);
        right = Math.min(right, clip.right);
        bottom = Math.min(bottom, clip.bottom);
      }
    }
    return right - left >= 1 && bottom - top >= 1;
  };
  /** @param {string} selector */
  const anyShown = (selector) => {
    for (const element of document.querySelectorAll(selector)) {
      if (shown(element)) {
        return true;
      }
    }
    return false;
  };
  /** The busy selectors that match something a person could see now. */
  const busyNow = () => config.busy.filter(anyShown);
  /** The reading selectors that match now: states that paint nothing but say a read runs. */
  const readingNow = () => (config.reading ?? []).filter(anyShown);
  // The busy elements a record names, at most this many: enough to tell a row's title from
  // the connection line's age, and few enough that a list of breathing rows stays one line.
  const BUSY_WHERE = 6;
  /**
   * What each shown busy element is, so an audit can say which: its selector, the pull
   * request or path the nearest row names, and the start of its text.
   */
  const busyWhere = () => {
    const out = [];
    for (const selector of config.busy) {
      for (const element of document.querySelectorAll(selector)) {
        if (out.length >= BUSY_WHERE) {
          return out;
        }
        if (!shown(element)) {
          continue;
        }
        const row = element.closest("[data-number], [data-path], [aria-label], [id]");
        const name =
          row?.getAttribute("data-number") ??
          row?.getAttribute("data-path") ??
          row?.getAttribute("aria-label") ??
          row?.id ??
          "";
        const text = (element.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 40);
        out.push(`${selector} ${element.className} [${name}] ${text}`.trim());
      }
    }
    return out;
  };

  /** A finite animation or transition in progress; a spinner's endless turn is not one. */
  const animating = () => {
    let running = 0;
    for (const animation of document.getAnimations()) {
      const end = animation.effect?.getComputedTiming().endTime;
      if (animation.playState === "running" && Number.isFinite(Number(end))) {
        running += 1;
      }
    }
    return running;
  };

  /** @type {Record<string, string>} */
  const lastBox = {};
  /** @type {object[]} */
  let regionLog = [];
  /** Read every named region's box; true if any differs from the frame before. */
  const readRegions = (/** @type {number} */ t) => {
    let moved = false;
    for (const [name, selector] of Object.entries(config.regions)) {
      const box = document.querySelector(selector)?.getBoundingClientRect();
      const key = box ? `${box.left},${box.top},${box.width},${box.height}` : "";
      if (lastBox[name] === key) {
        continue;
      }
      moved = moved || lastBox[name] !== undefined;
      lastBox[name] = key;
      regionLog.push({
        t,
        name,
        box: box ? { x: box.left, y: box.top, w: box.width, h: box.height } : null,
      });
    }
    return moved;
  };

  // ----------------------------------------------------------------------------- waits

  /** @param {string} name @param {string[]} args @returns {string[]} what does not hold */
  function unmet(name, args) {
    const spec = config.waits[name];
    /** @type {string[]} */
    const failing = [];
    for (const selector of spec.present ?? []) {
      const filled = fill(selector, args, quoted);
      if (document.querySelector(filled) === null) {
        failing.push(`not present: ${filled}`);
      }
    }
    for (const selector of spec.absent ?? []) {
      const filled = fill(selector, args, quoted);
      if (document.querySelector(filled) !== null) {
        failing.push(`still present: ${filled}`);
      }
    }
    for (const selector of spec.absent_visible ?? []) {
      const filled = fill(selector, args, quoted);
      if (anyShown(filled)) {
        failing.push(`still shown: ${filled}`);
      }
    }
    for (const [selector, text] of spec.text ?? []) {
      const wanted = fill(text, args, String).toLowerCase();
      const found = document.querySelector(fill(selector, args, quoted))?.textContent ?? "";
      if (!found.toLowerCase().includes(wanted)) {
        failing.push(`no "${wanted}" in: ${selector}`);
      }
    }
    return failing;
  }

  /** @type {Set<any>} */
  const waiting = new Set();
  /** @type {object[]} */
  let frames = [];
  /** @type {object[]} */
  let busyLog = [];
  let lastBusy = "";
  // The page's own requests, as it makes them: the audit's repeated reads (audit.mjs). Each
  // is logged with its method, its address, and its body's hash, so a POST that asks for
  // something new is not a repeat of the last; and when it ends, its status and how long it
  // took. The helper runs before the page's scripts, so it sees every `fetch` they make.
  /** @type {object[]} */
  let fetchLog = [];
  /** FNV-1a of a string, enough to tell two bodies apart. @param {string} value */
  const hash = (value) => {
    let h = 0x811c9dc5;
    for (let i = 0; i < value.length; i += 1) {
      h = Math.imul(h ^ value.charCodeAt(i), 0x01000193) >>> 0;
    }
    return h.toString(16);
  };
  const pageFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const t = epoch();
    const request = input instanceof Request ? input : null;
    const raw = request?.url ?? String(input);
    const url = raw.startsWith(location.origin) ? raw.slice(location.origin.length) : raw;
    const method = (init?.method ?? request?.method ?? "GET").toUpperCase();
    const body = typeof init?.body === "string" ? hash(init.body) : init?.body ? "binary" : "";
    const entry = { t, method, url, body, status: 0, ms: 0 };
    fetchLog.push(entry);
    const answer = pageFetch(input, init);
    answer.then(
      (response) => {
        entry.status = response.status;
        entry.ms = Math.round((epoch() - t) * 10) / 10;
      },
      () => {
        entry.status = -1;
        entry.ms = Math.round((epoch() - t) * 10) / 10;
      },
    );
    return answer;
  };
  /** The requests that ended since the last drain; one still on its way waits for the next. */
  const fetchesSince = () => {
    const out = fetchLog.filter((entry) => entry.status !== 0);
    fetchLog = fetchLog.filter((entry) => entry.status === 0);
    return out;
  };
  let frameCount = 0;
  // When recent frames that changed were read, oldest first, so a wait that starts after its
  // input counts a change the page made before it started: a take registers its wait once it
  // has sent the input, and a short scroll at a high load average ended before that.
  /** @type {number[]} */
  let changedAt = [];
  const CHANGED_KEPT = 600;

  /**
   * One wait's turn at a frame. `still` always holds; `settled` holds once something has
   * changed since the input; a named wait holds while its conditions do. Each resolves
   * after `stillFrames` quiet frames in a row while it holds, and `ready` is when that
   * last held run began (for `still` and `settled`, when the stillness began).
   * @param {any} wait @param {number} now @param {boolean} quiet
   */
  function advance(wait, now, quiet) {
    if (!quiet && wait.firstChange === null) {
      wait.firstChange = now;
    }
    const builtIn = wait.name === "settled" || wait.name === "still";
    if (!builtIn) {
      wait.failing = unmet(wait.name, wait.args);
    } else if (wait.name === "settled" && wait.firstChange === null) {
      wait.failing = ["nothing has changed since the input"];
    } else {
      wait.failing = [];
    }
    if (wait.failing.length > 0 || (builtIn && !quiet)) {
      wait.ready = null;
      wait.still = 0;
    } else {
      wait.ready ??= now;
      wait.still = quiet ? wait.still + 1 : 0;
    }
    const base = {
      first_change: wait.firstChange,
      frames: frameCount - wait.fromFrame,
      input: wait.input,
    };
    if (wait.still >= config.stillFrames) {
      waiting.delete(wait);
      wait.resolve({ ok: true, ready: wait.ready, resolved: now, ...base });
    } else if (now > wait.deadline) {
      waiting.delete(wait);
      const failing = wait.failing.length > 0 ? wait.failing : ["the page did not stay still"];
      wait.resolve({ ok: false, failing, resolved: now, ...base });
    }
  }

  /** One frame's state, read after its layout. @param {number} rafTime */
  function read(rafTime) {
    const t = toEpoch(rafTime);
    const now = epoch();
    frameCount += 1;
    const changes = mutations;
    mutations = 0;
    const moved = readRegions(t);
    const running = animating();
    const busy = busyNow();
    const busyKey = busy.join("\n");
    if (busyKey !== lastBusy) {
      lastBusy = busyKey;
      busyLog.push({ t, busy, where: busy.length > 0 ? busyWhere() : [] });
    }
    frames.push({ t, read: now, mutations: changes, moved, animating: running, busy: busy.length });
    const quiet = changes === 0 && !moved && running === 0;
    if (!quiet) {
      changedAt.push(now);
      if (changedAt.length > CHANGED_KEPT) {
        changedAt = changedAt.slice(-CHANGED_KEPT / 2);
      }
    }
    for (const wait of waiting) {
      // A frame is after an input when it is read after the page saw the input. Its own
      // start can be earlier: an input made between a frame's start and its callbacks is
      // handled first, and that frame already shows what it did.
      // A backend may answer a press before the page has dispatched it, as WebKit does:
      // the wait then counts from the press once the page sees it.
      const pressed = wait.input === null && wait.mark >= 0 ? discrete[wait.mark] : undefined;
      if (pressed !== undefined) {
        wait.input = pressed.t;
        wait.since = pressed.seen;
      }
      if (now > wait.since) {
        advance(wait, now, quiet);
      } else if (now > wait.deadline) {
        waiting.delete(wait);
        wait.resolve({
          ok: false,
          failing: ["the page never saw the input"],
          resolved: now,
          first_change: null,
          frames: frameCount - wait.fromFrame,
          input: null,
        });
      }
    }
  }

  const tick = (/** @type {number} */ rafTime) => {
    const root = document.documentElement;
    if (root && NativeResizeObserver) {
      const observer = new NativeResizeObserver(() => {
        observer.disconnect();
        read(rafTime);
      });
      observer.observe(root);
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);

  /**
   * Resolve when the named condition has held, on frames read after the input, while the
   * page stayed still for `config.stillFrames` frames in a row: no DOM change, no named
   * region moving, and no finite animation running. The input is the first press, release,
   * or wheel turn the page saw after `mark`; with none, the wait counts from now. The
   * promise always resolves: `ok` is false when the bound passes, with what did not hold.
   * @param {string} name `still`, `settled`, or a name in the target map's waits
   * @param {string[]} args @param {number} mark @param {number} boundMs
   */
  function wait(name, args, mark, boundMs) {
    const input = discrete[mark] ?? null;
    const seen = input?.seen ?? null;
    const before = seen === null ? undefined : changedAt.find((at) => at > seen);
    return new Promise((resolve) => {
      waiting.add({
        name,
        args,
        mark,
        input: input?.t ?? null,
        // With a mark the page has not yet seen pressed past, nothing counts until it has.
        since: input?.seen ?? (mark >= 0 ? Number.POSITIVE_INFINITY : epoch()),
        deadline: epoch() + boundMs,
        fromFrame: frameCount,
        firstChange: before ?? null,
        ready: null,
        still: 0,
        failing: [],
        resolve,
      });
    });
  }

  // The input types whose value no frame shows as text: never drawn, drawn as dots, or
  // drawn as a box or a file name.
  const UNDRAWN_INPUTS = new Set(["hidden", "password", "checkbox", "radio", "file"]);

  /**
   * How far the wall clock (`Date.now`, which a camera's frame times are on) is ahead of
   * this clock, in milliseconds: read at the instant `Date.now` ticks, so it is good to
   * well under its 1 ms step.
   */
  function wallAhead() {
    const start = Date.now();
    let now = start;
    while (now === start) {
      now = Date.now();
    }
    return now - epoch();
  }

  window.__guiDemo = {
    epoch,
    locate,
    wait,
    wallAhead,
    /** The number of presses, releases, and wheel turns seen so far. */
    mark: () => discrete.length,
    /** Everything logged since the last drain. */
    drain() {
      const out = { inputs, frames, regions: regionLog, busy: busyLog, fetches: fetchesSince() };
      inputs = [];
      frames = [];
      regionLog = [];
      busyLog = [];
      return out;
    },
    /**
     * What a viewer could read now: for the hygiene scan. `innerText` leaves out what a
     * form field holds, which a frame shows as surely, so each field's value follows it.
     */
    visibleText() {
      /** @type {NodeListOf<HTMLInputElement | HTMLTextAreaElement>} */
      const fields = document.querySelectorAll("input, textarea");
      const values = [...fields]
        .filter((field) => field.tagName !== "INPUT" || !UNDRAWN_INPUTS.has(field.type))
        .map((field) => field.value)
        .filter((value) => value !== "");
      return {
        title: document.title,
        text: [document.body?.innerText ?? "", ...values].join("\n"),
      };
    },
    state() {
      return {
        // Setup waits for both: a page still reading is not done filling the cache.
        busy: [...busyNow(), ...readingNow()],
        animating: animating(),
        frames: frameCount,
        online: navigator.onLine,
      };
    },
  };
})();
