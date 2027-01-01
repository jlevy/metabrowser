// Hover-expanding narrow scrollbars — smoothly expands native `::-webkit-scrollbar`
// thumbs from their quiet resting width (`--scrollbar-thumb-rest-width`, 3 px) to a
// comfortable grab width (`--scrollbar-width - 2 * border`, 8 px) whenever a mouse
// pointer enters any scrollable container's fixed 12 px scrollbar track or its 6 px
// inward approach zone, and animates closed on mouse-away with zero layout shift
// (docs/design-system.md, "Scrollbars").
//
// Loaded inside the deferred `shell-tools` bundle (0 eager startup bytes); pre-load
// thumb hover falls back cleanly to `:root:not([data-sb-js]) *::-webkit-scrollbar-thumb:hover`.

(() => {
  const ANIMATION_MS = 150;
  const EASING = "cubic-bezier(0.2, 0, 0, 1)";
  const HOVER_SLOP_PX = 6;
  const ROOT_ATTR = "data-sb-js";

  /** @typedef {"v" | "h"} ScrollbarAxis */
  /** @typedef {{ v: HTMLElement | null, h: HTMLElement | null }} ScrollbarHit */

  /**
   * @param {ScrollbarAxis} axis
   */
  function axisTokens(axis) {
    return axis === "v"
      ? { prop: "--sb-v-open", attr: "data-sb-v" }
      : { prop: "--sb-h-open", attr: "data-sb-h" };
  }

  /**
   * Walk ancestors from `start` to find the innermost overflowing scrollable element
   * whose native vertical or horizontal scrollbar track (plus optional inward hover
   * approach margin `slopPx`) contains `(clientX, clientY)`.
   *
   * @param {EventTarget | null} start
   * @param {number} clientX
   * @param {number} clientY
   * @param {(el: Element) => CSSStyleDeclaration} getStyle
   * @param {number} [slopPx=0]
   * @returns {ScrollbarHit}
   */
  function hitTest(start, clientX, clientY, getStyle, slopPx = 0) {
    /** @type {ScrollbarHit} */
    const hit = { v: null, h: null };
    if (!start || typeof start !== "object") {
      return hit;
    }
    /** @type {HTMLElement | null} */
    let el =
      "nodeType" in start && start.nodeType === 1
        ? /** @type {HTMLElement} */ (start)
        : "parentElement" in start
          ? /** @type {HTMLElement | null} */ (/** @type {Node} */ (start).parentElement)
          : null;

    while (el && el.tagName !== "HTML") {
      if (hit.v && hit.h) {
        break;
      }
      const overflowsV = !hit.v && el.scrollHeight > el.clientHeight;
      const overflowsH = !hit.h && el.scrollWidth > el.clientWidth;
      if (overflowsV || overflowsH) {
        const cs = getStyle(el);
        if (cs.scrollbarWidth !== "none") {
          const bL = Number.parseFloat(cs.borderLeftWidth) || 0;
          const bR = Number.parseFloat(cs.borderRightWidth) || 0;
          const bT = Number.parseFloat(cs.borderTopWidth) || 0;
          const bB = Number.parseFloat(cs.borderBottomWidth) || 0;
          const rect = el.getBoundingClientRect();

          if (overflowsV) {
            const gutterX = el.offsetWidth - el.clientWidth - bL - bR;
            const slopX = slopPx > 0 ? Math.min(slopPx, Math.floor(el.clientWidth * 0.15)) : 0;
            if (gutterX > 0 && clientY >= rect.top + bT && clientY <= rect.bottom - bB) {
              const inTrack =
                cs.direction === "rtl"
                  ? clientX >= rect.left + bL && clientX <= rect.left + bL + gutterX + slopX
                  : clientX >= rect.right - bR - gutterX - slopX && clientX <= rect.right - bR;
              if (inTrack) {
                hit.v = el;
              }
            }
          }
          if (overflowsH) {
            const gutterY = el.offsetHeight - el.clientHeight - bT - bB;
            const slopY = slopPx > 0 ? Math.min(slopPx, Math.floor(el.clientHeight * 0.15)) : 0;
            if (
              gutterY > 0 &&
              clientX >= rect.left + bL &&
              clientX <= rect.right - bR &&
              clientY >= rect.bottom - bB - gutterY - slopY &&
              clientY <= rect.bottom - bB
            ) {
              hit.h = el;
            }
          }
        }
      }
      el = el.parentElement;
    }
    return hit;
  }

  /**
   * @param {{
   *   document?: Document,
   *   window?: Window,
   *   root?: HTMLElement,
   *   getStyle?: (el: Element) => CSSStyleDeclaration,
   *   prefersReducedMotion?: () => boolean,
   *   durationMs?: number,
   *   easing?: string,
   * }} [options]
   */
  function createController(options) {
    const opts = options || {};
    const doc = opts.document || window.document;
    const win = opts.window || doc.defaultView || window;
    const root = opts.root || doc.documentElement;
    const getStyle = opts.getStyle || ((/** @type {Element} */ el) => win.getComputedStyle(el));
    const prefersReducedMotion =
      opts.prefersReducedMotion ||
      (() =>
        typeof win.matchMedia === "function" &&
        win.matchMedia("(prefers-reduced-motion: reduce)").matches);
    const durationMs = opts.durationMs ?? ANIMATION_MS;
    const easing = opts.easing ?? EASING;

    /** @type {{ v: HTMLElement | null, h: HTMLElement | null }} */
    const active = { v: null, h: null };
    /** @type {{ v: HTMLElement | null, h: HTMLElement | null }} */
    const dragging = { v: null, h: null };
    /** @type {{ v: WeakMap<HTMLElement, Animation>, h: WeakMap<HTMLElement, Animation> }} */
    const anims = { v: new WeakMap(), h: new WeakMap() };
    let disposed = false;

    /**
     * @param {HTMLElement} el
     * @param {ScrollbarAxis} axis
     */
    function readProgress(el, axis) {
      const { prop } = axisTokens(axis);
      const raw = Number.parseFloat(getStyle(el).getPropertyValue(prop));
      if (!Number.isFinite(raw)) {
        return 0;
      }
      return Math.min(1, Math.max(0, raw));
    }

    /**
     * @param {HTMLElement} el
     * @param {ScrollbarAxis} axis
     * @param {0 | 1} target
     */
    function transitionAxis(el, axis, target) {
      const { prop, attr } = axisTokens(axis);
      const prev = anims[axis].get(el);
      const from = readProgress(el, axis);
      if (prev) {
        prev.onfinish = null;
        prev.cancel();
        anims[axis].delete(el);
      }

      const reduced = prefersReducedMotion() || durationMs <= 0;
      const dist = Math.abs(target - from);
      if (target === 1) {
        el.setAttribute(attr, "open");
      } else {
        el.setAttribute(attr, "closing");
      }

      if (reduced || dist < 0.001 || typeof el.animate !== "function") {
        if (target === 1) {
          el.style.setProperty(prop, "1");
        } else {
          el.style.removeProperty(prop);
          el.removeAttribute(attr);
        }
        return;
      }

      // Pin start value before launching WAAPI so there is no 1-frame snap.
      el.style.setProperty(prop, String(from));
      const anim = el.animate([{ [prop]: String(from) }, { [prop]: String(target) }], {
        duration: Math.max(1, Math.round(durationMs * dist)),
        easing,
        fill: "forwards",
      });
      anims[axis].set(el, anim);
      anim.onfinish = () => {
        if (anims[axis].get(el) !== anim) {
          return;
        }
        anims[axis].delete(el);
        if (target === 1) {
          el.style.setProperty(prop, "1");
        } else {
          el.style.removeProperty(prop);
          el.removeAttribute(attr);
        }
        anim.cancel();
      };
    }

    /**
     * @param {ScrollbarAxis} axis
     * @param {HTMLElement | null} nextEl
     */
    function setAxis(axis, nextEl) {
      const prevEl = active[axis];
      if (prevEl === nextEl) {
        return;
      }
      if (prevEl) {
        transitionAxis(prevEl, axis, 0);
      }
      active[axis] = nextEl;
      if (nextEl) {
        transitionAxis(nextEl, axis, 1);
      }
    }

    /** @param {PointerEvent} e */
    function onPointerMove(e) {
      if (disposed || (e.pointerType && e.pointerType !== "mouse")) {
        return;
      }
      const hit = hitTest(e.target, e.clientX, e.clientY, getStyle, HOVER_SLOP_PX);
      if (!dragging.v) {
        setAxis("v", hit.v);
      }
      if (!dragging.h) {
        setAxis("h", hit.h);
      }
    }

    /** @param {PointerEvent} e */
    function onPointerDown(e) {
      if (disposed || (e.pointerType && e.pointerType !== "mouse") || e.button !== 0) {
        return;
      }
      // Lock drag only when pointerdown lands inside the native track itself
      // (zero approach slop), so clicking content near the edge never locks open.
      const hit = hitTest(e.target, e.clientX, e.clientY, getStyle, 0);
      if (hit.v) {
        dragging.v = hit.v;
        setAxis("v", hit.v);
      }
      if (hit.h) {
        dragging.h = hit.h;
        setAxis("h", hit.h);
      }
    }

    /** @param {PointerEvent} e */
    function onPointerUp(e) {
      if (disposed) {
        return;
      }
      if (!dragging.v && !dragging.h) {
        return;
      }
      dragging.v = null;
      dragging.h = null;
      const target =
        typeof doc.elementFromPoint === "function"
          ? doc.elementFromPoint(e.clientX, e.clientY)
          : e.target;
      const hit = hitTest(target || e.target, e.clientX, e.clientY, getStyle, HOVER_SLOP_PX);
      setAxis("v", hit.v);
      setAxis("h", hit.h);
    }

    function onRootLeave() {
      if (disposed) {
        return;
      }
      if (!dragging.v) {
        setAxis("v", null);
      }
      if (!dragging.h) {
        setAxis("h", null);
      }
    }

    function clearAll() {
      if (disposed) {
        return;
      }
      dragging.v = null;
      dragging.h = null;
      setAxis("v", null);
      setAxis("h", null);
    }

    root.setAttribute(ROOT_ATTR, "");
    win.addEventListener("pointermove", onPointerMove, { passive: true });
    win.addEventListener("pointerdown", onPointerDown, { passive: true });
    win.addEventListener("pointerup", onPointerUp, { passive: true });
    win.addEventListener("pointercancel", clearAll, { passive: true });
    win.addEventListener("blur", clearAll);
    root.addEventListener("pointerleave", onRootLeave);

    return {
      active,
      dragging,
      clearAll,
      dispose() {
        if (disposed) {
          return;
        }
        clearAll();
        disposed = true;
        root.removeAttribute(ROOT_ATTR);
        win.removeEventListener("pointermove", onPointerMove);
        win.removeEventListener("pointerdown", onPointerDown);
        win.removeEventListener("pointerup", onPointerUp);
        win.removeEventListener("pointercancel", clearAll);
        win.removeEventListener("blur", clearAll);
        root.removeEventListener("pointerleave", onRootLeave);
      },
    };
  }

  const runtime = Object.freeze({
    ANIMATION_MS,
    EASING,
    HOVER_SLOP_PX,
    hitTest,
    createController,
  });

  window.MetabrowserScrollbarHover = runtime;

  if (
    typeof document !== "undefined" &&
    typeof CSS !== "undefined" &&
    typeof CSS.supports === "function" &&
    CSS.supports("selector(::-webkit-scrollbar)")
  ) {
    createController();
  }
})();
