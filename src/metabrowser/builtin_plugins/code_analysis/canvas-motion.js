// Dual-buffer 60fps Canvas2D cross-dissolve compositor aligned with Metabrowser's
// --viz-hover-duration (120ms), --viz-layout-duration (180ms), and prefers-reduced-motion.
// Adapted from vizz/typescript/src/canvas_motion.js with explicit surface-retention suspend().

export const DEFAULT_HOVER_MS = 120;
export const DEFAULT_LAYOUT_MS = 180;

/** @param {unknown} raw @param {number} fallbackMs */
export function parseCssMs(raw, fallbackMs) {
  if (typeof raw === "number" && Number.isFinite(raw) && raw >= 0) {
    return raw;
  }
  const s = String(raw ?? "").trim();
  if (!s) {
    return fallbackMs;
  }
  const m = /^([0-9]+(?:\.[0-9]+)?)\s*(ms|s)?$/i.exec(s);
  if (!m) {
    return fallbackMs;
  }
  const val = Number.parseFloat(m[1]);
  if (!Number.isFinite(val)) {
    return fallbackMs;
  }
  return m[2] && m[2].toLowerCase() === "s" ? val * 1000 : val;
}

/** @param {Element | null} [rootEl] */
export function readMotionTokens(rootEl = null) {
  let hoverMs = DEFAULT_HOVER_MS;
  let layoutMs = DEFAULT_LAYOUT_MS;
  const el = rootEl ?? (typeof document !== "undefined" ? document.documentElement : null);
  if (el && typeof getComputedStyle === "function") {
    try {
      const cs = getComputedStyle(el);
      hoverMs = parseCssMs(cs.getPropertyValue("--viz-hover-duration"), DEFAULT_HOVER_MS);
      layoutMs = parseCssMs(cs.getPropertyValue("--viz-layout-duration"), DEFAULT_LAYOUT_MS);
    } catch {
      // Keep defaults when computed styles are unavailable.
    }
  }
  return { hoverMs, layoutMs };
}

export function prefersReducedMotion() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return Boolean(window.matchMedia("(prefers-reduced-motion: reduce)")?.matches);
}

/**
 * Analytical cubic-bezier evaluator matching CSS `--motion-reveal` `(0.2, 0, 0, 1)`.
 * @param {number} x1
 * @param {number} y1
 * @param {number} x2
 * @param {number} y2
 */
export function createCubicBezier(x1, y1, x2, y2) {
  const cx = 3 * x1;
  const bx = 3 * (x2 - x1) - cx;
  const ax = 1 - cx - bx;
  const cy = 3 * y1;
  const by = 3 * (y2 - y1) - cy;
  const ay = 1 - cy - by;

  /** @param {number} t */
  const sampleX = (t) => ((ax * t + bx) * t + cx) * t;
  /** @param {number} t */
  const sampleY = (t) => ((ay * t + by) * t + cy) * t;
  /** @param {number} t */
  const sampleDX = (t) => (3 * ax * t + 2 * bx) * t + cx;

  /** @param {number} x */
  return function ease(x) {
    if (!Number.isFinite(x) || x <= 0) {
      return 0;
    }
    if (x >= 1) {
      return 1;
    }
    let t = x;
    let converged = false;
    for (let i = 0; i < 8; i += 1) {
      const dx = sampleX(t) - x;
      if (Math.abs(dx) < 1e-9) {
        converged = true;
        break;
      }
      const d = sampleDX(t);
      if (Math.abs(d) < 1e-6) {
        break;
      }
      t -= dx / d;
      if (t < 0 || t > 1) {
        break;
      }
    }
    if (!converged) {
      let lo = 0;
      let hi = 1;
      t = 0.5;
      for (let i = 0; i < 28; i += 1) {
        const sx = sampleX(t);
        if (hi - lo < 1e-7) {
          break;
        }
        if (sx < x) {
          lo = t;
        } else {
          hi = t;
        }
        t = (lo + hi) * 0.5;
      }
    }
    return Math.max(0, Math.min(1, sampleY(t)));
  };
}

export const easeReveal = createCubicBezier(0.2, 0, 0, 1);

/**
 * Create a dual-buffer cross-dissolve compositor for a Canvas2D stage.
 * Call `suspend()` when the tab moves off-screen to drop all backing stores to `0x0`.
 *
 * @param {HTMLCanvasElement | null | undefined} canvas
 * @param {{
 *   doc?: Document | null,
 *   raf?: (cb: (now: number) => void) => number,
 *   cancelRaf?: (id: number) => void,
 *   reducedMotionFn?: () => boolean,
 *   tokensFn?: () => { hoverMs: number, layoutMs: number },
 * }} [opts]
 */
export function createStageCompositor(canvas, opts = {}) {
  const doc =
    opts.doc ?? canvas?.ownerDocument ?? (typeof document !== "undefined" ? document : null);
  const raf =
    opts.raf ??
    ((cb) => (typeof requestAnimationFrame === "function" ? requestAnimationFrame(cb) : 0));
  const cancelRaf =
    opts.cancelRaf ??
    ((id) => {
      if (typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(id);
      }
    });
  const reducedFn = opts.reducedMotionFn ?? prefersReducedMotion;
  const tokensFn = opts.tokensFn ?? (() => readMotionTokens(doc?.documentElement ?? null));

  const ctx = canvas && typeof canvas.getContext === "function" ? canvas.getContext("2d") : null;
  /** @type {HTMLCanvasElement | null} */
  let prevBuf = null;
  /** @type {HTMLCanvasElement | null} */
  let nextBuf = null;
  /** @type {CanvasRenderingContext2D | null} */
  let prevCtx = null;
  /** @type {CanvasRenderingContext2D | null} */
  let nextCtx = null;

  if (ctx && doc && typeof doc.createElement === "function") {
    prevBuf = doc.createElement("canvas");
    nextBuf = doc.createElement("canvas");
    prevCtx = typeof prevBuf.getContext === "function" ? prevBuf.getContext("2d") : null;
    nextCtx = typeof nextBuf.getContext === "function" ? nextBuf.getContext("2d") : null;
    if (!prevCtx || !nextCtx) {
      prevBuf.width = 0;
      prevBuf.height = 0;
      nextBuf.width = 0;
      nextBuf.height = 0;
      prevBuf = null;
      nextBuf = null;
      prevCtx = null;
      nextCtx = null;
    }
  }

  let hasPainted = false;
  /** @type {number | null} */
  let animRaf = null;
  let destroyed = false;

  function cancel() {
    if (animRaf !== null) {
      cancelRaf(animRaf);
      animRaf = null;
    }
  }

  /**
   * @template T
   * @param {{
   *   tw: number,
   *   th: number,
   *   resized?: boolean,
   *   transition?: "hover" | "layout" | "none",
   *   duration?: number,
   *   paint: (targetCtx: CanvasRenderingContext2D) => T,
   * }} cfg
   * @returns {T | null}
   */
  function render(cfg) {
    if (destroyed || !ctx || !canvas) {
      return null;
    }
    const tw = Math.max(1, Math.round(cfg.tw || canvas.width || 1));
    const th = Math.max(1, Math.round(cfg.th || canvas.height || 1));
    const mode = cfg.transition ?? "none";
    const resized = Boolean(cfg.resized) || canvas.width !== tw || canvas.height !== th;
    if (canvas.width !== tw || canvas.height !== th) {
      canvas.width = tw;
      canvas.height = th;
    }

    const tokens = tokensFn();
    const duration =
      cfg.duration !== undefined
        ? cfg.duration
        : mode === "hover"
          ? tokens.hoverMs
          : mode === "layout"
            ? tokens.layoutMs
            : 0;
    const canAnimate = Boolean(prevBuf && nextBuf && prevCtx && nextCtx);
    const shouldAnimate =
      canAnimate && mode !== "none" && duration > 0 && hasPainted && !resized && !reducedFn();

    if (shouldAnimate && prevBuf && nextBuf && prevCtx && nextCtx) {
      if (prevBuf.width !== tw || prevBuf.height !== th) {
        prevBuf.width = tw;
        prevBuf.height = th;
      }
      if (nextBuf.width !== tw || nextBuf.height !== th) {
        nextBuf.width = tw;
        nextBuf.height = th;
      }
      prevCtx.setTransform(1, 0, 0, 1, 0, 0);
      prevCtx.clearRect(0, 0, tw, th);
      prevCtx.drawImage(canvas, 0, 0);
    }

    cancel();

    if (!shouldAnimate || !prevBuf || !nextBuf || !nextCtx) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, tw, th);
      const result = cfg.paint(ctx);
      hasPainted = true;
      return result;
    }

    nextCtx.setTransform(1, 0, 0, 1, 0, 0);
    nextCtx.clearRect(0, 0, tw, th);
    const result = cfg.paint(nextCtx);
    hasPainted = true;

    const stepSeed = Math.min(16, duration * 0.25);
    /** @param {number} alpha */
    const drawBlend = (alpha) => {
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, tw, th);
      if (alpha < 1 && prevBuf && nextBuf) {
        ctx.globalAlpha = 1;
        ctx.drawImage(prevBuf, 0, 0);
        ctx.globalAlpha = alpha;
        ctx.drawImage(nextBuf, 0, 0);
        ctx.globalAlpha = 1;
      } else if (nextBuf) {
        ctx.globalAlpha = 1;
        ctx.drawImage(nextBuf, 0, 0);
      }
      ctx.restore();
    };

    drawBlend(easeReveal(Math.min(0.99, stepSeed / duration)));

    /** @type {number | null} */
    let t0 = null;
    /** @param {number} now */
    const step = (now) => {
      if (destroyed) {
        animRaf = null;
        return;
      }
      if (t0 === null) {
        t0 = now - stepSeed * 2;
      }
      const elapsed = Math.max(stepSeed * 2, now - t0);
      const p = Math.min(1, elapsed / duration);
      drawBlend(p < 1 ? easeReveal(p) : 1);
      if (p < 1) {
        animRaf = raf(step);
      } else {
        animRaf = null;
      }
    };
    animRaf = raf(step);
    return result;
  }

  /** Release backing stores while off-screen without permanently destroying the compositor. */
  function suspend() {
    cancel();
    hasPainted = false;
    if (canvas) {
      canvas.width = 0;
      canvas.height = 0;
    }
    if (prevBuf) {
      prevBuf.width = 0;
      prevBuf.height = 0;
    }
    if (nextBuf) {
      nextBuf.width = 0;
      nextBuf.height = 0;
    }
  }

  function destroy() {
    destroyed = true;
    suspend();
  }

  return Object.freeze({
    render,
    cancel,
    suspend,
    destroy,
    isAnimating: () => animRaf !== null,
  });
}
