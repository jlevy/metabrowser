import { enhanceRenderedLinks } from "./link-enhancer.js";
import { acquireMarkdownWorkerClient } from "./markdown-worker-client.js";
import { drawDiagrams, isFrontmatterError, placeRendered } from "./place-rendered.js";
import { holdLightPrintTheme, mountPrintIndicator } from "./print-indicator.js";
import { kpressTocConfig } from "./toc-toggle.js";
import { transclusionKey } from "./transclusion.js";

let mountSequence = 0;

/** Same ceiling as `MAX_WIKI_SOURCE_CHARACTERS` in wiki-parser.js. */
const MAX_WIKI_SOURCE_CHARACTERS = 2_000_000;
/** Maximum cached Markdown KPress render payloads per SDK instance. */
export const MAX_RENDER_CACHE_ENTRIES = 32;
/** Maximum aggregate cached render payload size (HTML + transformed source code units). */
export const MAX_RENDER_CACHE_BYTES = 8 * 1024 * 1024;
/** Maximum concurrent background hover-prefetch renders. */
const MAX_CONCURRENT_PREFETCHES = 2;

/**
 * @typedef {{changed: boolean, complete: boolean, diagnostics: Array<unknown>, source: string | null}} PrimaryPreparation
 * @typedef {Awaited<ReturnType<MetabrowserPublicSdk["fetchKpressRender"]>>} RenderedKpressPayload
 * @typedef {{rendered: RenderedKpressPayload, wiki: PrimaryPreparation | null, preparationDiagnostics: Array<unknown>}} ResolvedRenderPayload
 * @typedef {{bytes: number, path: string, value: ResolvedRenderPayload}} RenderCacheEntry
 * @typedef {{controller: AbortController, consumers: number, generation: number, path: string, promise: Promise<ResolvedRenderPayload>}} InFlightRender
 * @typedef {{activePrefetches: number, entries: Map<string, RenderCacheEntry>, generation: number, inFlight: Map<string, InFlightRender>, totalBytes: number}} RenderCacheState
 */

/** @type {WeakMap<object, RenderCacheState>} */
const renderCaches = new WeakMap();
/** @type {WeakMap<Function, number>} */
const wrapSourceIds = new WeakMap();
let nextWrapSourceId = 0;

/** @param {MetabrowserPublicSdk} mb @returns {RenderCacheState} */
function renderCacheFor(mb) {
  let state = renderCaches.get(mb);
  if (!state) {
    state = {
      activePrefetches: 0,
      entries: new Map(),
      generation: 0,
      inFlight: new Map(),
      totalBytes: 0,
    };
    renderCaches.set(mb, state);
  }
  return state;
}

/** @param {string} target @param {Set<string>} changed */
function pathMatchesChanged(target, changed) {
  let ancestor = target;
  while (true) {
    if (changed.has(ancestor)) {
      return true;
    }
    if (!ancestor) {
      return false;
    }
    ancestor = ancestor.includes("/") ? ancestor.slice(0, ancestor.lastIndexOf("/")) : "";
  }
}

/** @param {RenderCacheEntry} entry @param {Set<string>} changed */
function renderEntryAffectedBy(entry, changed) {
  if (pathMatchesChanged(entry.path, changed)) {
    return true;
  }
  const rawVersions = entry.value.rendered.raw_versions;
  if (rawVersions && typeof rawVersions === "object") {
    for (const embeddedPath of Object.keys(rawVersions)) {
      if (pathMatchesChanged(embeddedPath, changed)) {
        return true;
      }
    }
  }
  return false;
}

/**
 * Clear cached KPress render payloads for *mb*, for one *path*, a list of *paths*, or all paths.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {string | readonly string[]} [pathOrPaths]
 */
export function clearMarkdownRenderCache(mb, pathOrPaths) {
  const state = renderCaches.get(mb);
  if (!state) {
    return;
  }
  if (Array.isArray(pathOrPaths)) {
    const changed = new Set(pathOrPaths.filter((p) => typeof p === "string"));
    if (changed.size === 0) {
      return;
    }
    for (const [key, entry] of state.entries) {
      if (renderEntryAffectedBy(entry, changed)) {
        state.entries.delete(key);
        state.totalBytes -= entry.bytes;
      }
    }
    // In-flight renders do not yet have their extracted `raw_versions`, so retire
    // in-flight entries on any filesystem change so post-change mounts never join
    // a pre-change request that could carry stale embedded image versions.
    for (const [key, entry] of state.inFlight) {
      entry.generation = -1;
      state.inFlight.delete(key);
    }
    return;
  }
  if (typeof pathOrPaths === "string" && pathOrPaths) {
    const changed = new Set([pathOrPaths]);
    for (const [key, entry] of state.entries) {
      if (renderEntryAffectedBy(entry, changed)) {
        state.entries.delete(key);
        state.totalBytes -= entry.bytes;
      }
    }
    for (const [key, entry] of state.inFlight) {
      if (entry.path === pathOrPaths) {
        entry.generation = -1;
        state.inFlight.delete(key);
      }
    }
    return;
  }
  state.entries.clear();
  state.totalBytes = 0;
  state.generation += 1;
  for (const entry of state.inFlight.values()) {
    entry.generation = -1;
  }
  state.inFlight.clear();
}

/**
 * Whether primary Markdown preprocessing can transform *source* or emit a diagnostic.
 *
 * Heading anchors attach post-render (`place-rendered.js`), so primary preprocessing
 * only rewrites Obsidian wiki links/embeds (`[[...]]`, `![[...]]`) and named blocks
 * (`^block-id`), or reports `source-too-large` past `MAX_WIKI_SOURCE_CHARACTERS`.
 * Ordinary Markdown skips the Worker completely and renders via GET `/api/kpress/render`.
 *
 * @param {string} source
 */
export function needsPrimaryWikiPreprocessing(source) {
  return (
    source.length > MAX_WIKI_SOURCE_CHARACTERS || source.includes("[[") || source.includes("^")
  );
}

/** @param {string} text */
function hashText(text) {
  let h1 = 0x811c9dc5;
  let h2 = 0x811c9dc5 ^ text.length;
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index);
    h1 = Math.imul(h1 ^ code, 0x01000193);
    h2 = Math.imul(h2 ^ ((code << 5) ^ (index & 0xff)), 0x01000193);
  }
  return `${(h1 >>> 0).toString(36)}-${(h2 >>> 0).toString(36)}`;
}

/** @param {((text: string) => string) | undefined} wrapSource */
function wrapSourceKey(wrapSource) {
  if (typeof wrapSource !== "function") {
    return "";
  }
  let id = wrapSourceIds.get(wrapSource);
  if (id === undefined) {
    id = ++nextWrapSourceId;
    wrapSourceIds.set(wrapSource, id);
  }
  return `wrap:${id}`;
}

/**
 * Whether the active SDK/page trust mode requires inert rendering.
 *
 * @param {MetabrowserPublicSdk} mb
 */
export function requiresInertRender(mb) {
  if (typeof mb?.sourceKind === "function" && mb.sourceKind() === "git_revision") {
    return true;
  }
  if (typeof mb?.capabilities === "function") {
    const caps = mb.capabilities();
    if (caps && typeof caps.activeContent === "boolean") {
      return !caps.activeContent;
    }
  }
  const globals =
    /** @type {{METABROWSER_SETTINGS?: {CAPABILITIES?: {active_content?: boolean}}}} */ (
      globalThis
    );
  return globals.METABROWSER_SETTINGS?.CAPABILITIES?.active_content === false;
}

/** @param {Record<string, unknown>} raw @param {MetabrowserPublicSdk} mb */
function sourcePinKey(raw, mb) {
  const kind = typeof mb.sourceKind === "function" ? mb.sourceKind() : "";
  const subject = typeof raw.subject === "string" ? raw.subject : "";
  const repo =
    mb.repository && typeof mb.repository === "object"
      ? /** @type {Record<string, unknown>} */ (mb.repository)
      : null;
  const repoRevision = repo && typeof repo.revision === "string" ? repo.revision : "";
  const globals =
    /** @type {{METABROWSER_TREE_SOURCE?: {href?: unknown, oid?: unknown}, METABROWSER_SOURCE_PIN?: unknown}} */ (
      globalThis
    );
  const treeSource = globals.METABROWSER_TREE_SOURCE;
  const treeHref = typeof treeSource?.href === "string" ? treeSource.href : "";
  const treeOid = typeof treeSource?.oid === "string" ? treeSource.oid : "";
  const sourcePin = globals.METABROWSER_SOURCE_PIN;
  const pinToken =
    typeof sourcePin === "string"
      ? sourcePin
      : sourcePin && typeof sourcePin === "object"
        ? JSON.stringify(sourcePin)
        : "";
  const trustMode = requiresInertRender(mb) ? "inert" : "trusted";
  return `${kind}:${trustMode}:${subject}:${repoRevision}:${treeHref}:${treeOid}:${pinToken}`;
}

/** @param {Record<string, unknown>} raw */
function contentIdentity(raw) {
  const parts = [];
  let hasStrongValidator = false;
  if (typeof raw.etag === "string" && raw.etag) {
    parts.push(`etag:${raw.etag}`);
    hasStrongValidator = true;
  }
  if (typeof raw.oid === "string" && raw.oid) {
    parts.push(`oid:${raw.oid}`);
    hasStrongValidator = true;
  }
  if (typeof raw.blob_oid === "string" && raw.blob_oid) {
    parts.push(`boid:${raw.blob_oid}`);
    hasStrongValidator = true;
  }
  if (typeof raw.sha256 === "string" && raw.sha256) {
    parts.push(`sha256:${raw.sha256}`);
    hasStrongValidator = true;
  }
  if (typeof raw.mtime_hash === "string" && raw.mtime_hash) {
    parts.push(`mh:${raw.mtime_hash}`);
    hasStrongValidator = true;
  }
  if (typeof raw.mtime === "number" && Number.isFinite(raw.mtime)) {
    parts.push(`m:${raw.mtime}`);
  }
  if (typeof raw.size === "number" && Number.isFinite(raw.size)) {
    parts.push(`s:${raw.size}`);
  }
  if (raw.content_truncated === true) {
    parts.push("trunc:1");
  }
  if (!hasStrongValidator && typeof raw.content === "string" && raw.content_truncated !== true) {
    parts.push(`txt:${raw.content.length}:${hashText(raw.content)}`);
  }
  return parts.length > 0 ? parts.join("|") : null;
}

/**
 * @param {{path?: string, raw?: unknown}} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{includeToc?: "auto" | "on" | "off", wrapSource?: (text: string) => string}} options
 */
function buildRenderCacheKey(ctx, mb, options) {
  if (!ctx || typeof ctx.path !== "string" || !ctx.path) {
    return null;
  }
  const raw =
    ctx.raw && typeof ctx.raw === "object"
      ? /** @type {Record<string, unknown>} */ (ctx.raw)
      : null;
  if (!raw) {
    return null;
  }
  const identity = contentIdentity(raw);
  if (!identity) {
    return null;
  }
  const includeToc = options.includeToc ?? "auto";
  const wrap = wrapSourceKey(options.wrapSource);
  const pin = sourcePinKey(raw, mb);
  return JSON.stringify([ctx.path, identity, "rendered", "document", includeToc, wrap, pin]);
}

/** @param {ResolvedRenderPayload} value */
function payloadBytes(value) {
  const htmlBytes = typeof value.rendered.html === "string" ? value.rendered.html.length : 0;
  const wikiBytes = typeof value.wiki?.source === "string" ? value.wiki.source.length : 0;
  return htmlBytes + wikiBytes;
}

/** @param {RenderCacheState} cache @param {string} key */
function getCachedRender(cache, key) {
  const entry = cache.entries.get(key);
  if (!entry) {
    return null;
  }
  cache.entries.delete(key);
  cache.entries.set(key, entry);
  return entry.value;
}

/** @param {RenderCacheState} cache @param {string} key @param {string} path @param {ResolvedRenderPayload} value */
function setCachedRender(cache, key, path, value) {
  const bytes = payloadBytes(value);
  if (bytes > MAX_RENDER_CACHE_BYTES) {
    return;
  }
  const previous = cache.entries.get(key);
  if (previous) {
    cache.totalBytes -= previous.bytes;
    cache.entries.delete(key);
  }
  cache.entries.set(key, { bytes, path, value });
  cache.totalBytes += bytes;
  while (
    cache.entries.size > MAX_RENDER_CACHE_ENTRIES ||
    cache.totalBytes > MAX_RENDER_CACHE_BYTES
  ) {
    const oldest = cache.entries.entries().next();
    if (oldest.done) {
      break;
    }
    cache.entries.delete(oldest.value[0]);
    cache.totalBytes -= oldest.value[1].bytes;
  }
}

/** @param {AbortSignal | undefined} signal */
function abortErrorFor(signal) {
  return signal?.reason ?? new DOMException("The operation was aborted", "AbortError");
}

/**
 * Await *entry.promise* while respecting *signal*. Aborting *signal* detaches this
 * consumer and aborts *entry.controller* only once no consumer remains.
 *
 * @param {RenderCacheState} cache
 * @param {string} cacheKey
 * @param {InFlightRender} entry
 * @param {AbortSignal | undefined} signal
 * @returns {Promise<ResolvedRenderPayload>}
 */
function joinInFlightRender(cache, cacheKey, entry, signal) {
  if (signal?.aborted) {
    return Promise.reject(abortErrorFor(signal));
  }
  entry.consumers += 1;
  let released = false;
  /** @param {boolean} aborted */
  const release = (aborted) => {
    if (released) {
      return;
    }
    released = true;
    signal?.removeEventListener("abort", onAbort);
    entry.consumers -= 1;
    if (aborted && entry.consumers <= 0) {
      if (cache.inFlight.get(cacheKey) === entry) {
        cache.inFlight.delete(cacheKey);
      }
      entry.controller.abort(abortErrorFor(signal));
    }
  };
  /** @type {(reason: unknown) => void} */
  let rejectSignal = () => {};
  const onAbort = () => {
    release(true);
    rejectSignal(abortErrorFor(signal));
  };
  signal?.addEventListener("abort", onAbort, { once: true });
  return new Promise((resolve, reject) => {
    rejectSignal = reject;
    entry.promise.then(
      (value) => {
        release(false);
        resolve(value);
      },
      (error) => {
        release(false);
        reject(error);
      },
    );
  });
}

/**
 * Run primary wiki preprocessing (when triggered) and fetch the KPress render payload.
 *
 * @param {{path?: string, raw?: unknown}} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{includeToc?: "auto" | "on" | "off", wrapSource?: (text: string) => string}} options
 * @param {AbortSignal} signal
 * @param {import("./markdown-worker-client.js").MarkdownWorkerRunner | null} explicitWorkerClient
 * @returns {Promise<ResolvedRenderPayload>}
 */
async function executeRenderRequest(ctx, mb, options, signal, explicitWorkerClient) {
  const raw =
    ctx.raw && typeof ctx.raw === "object" ? /** @type {Record<string, unknown>} */ (ctx.raw) : {};
  let content = typeof raw.content === "string" ? raw.content : null;
  if (raw.content_truncated === true || (options.wrapSource && content === null)) {
    content = await mb.fetchCompleteText(ctx, { signal });
  }
  /** @type {Array<unknown>} */
  const preparationDiagnostics = [];
  /** @type {PrimaryPreparation | null} */
  let wiki = null;
  if (content !== null && !options.wrapSource && needsPrimaryWikiPreprocessing(content)) {
    // Wiki preprocessing is an enhancement. If the worker cannot load or
    // fails, render the authored Markdown and say what is missing rather
    // than replacing the whole document with an error.
    const ownedWorker = explicitWorkerClient ? null : acquireMarkdownWorkerClient();
    const runner = explicitWorkerClient ?? ownedWorker;
    try {
      const prepared = await runner?.run("prepare-primary", Object.freeze({ source: content }), {
        signal,
      });
      if (!isPrimaryPreparation(prepared)) {
        throw new TypeError("Markdown worker returned an invalid primary preparation");
      }
      wiki = prepared;
    } catch (error) {
      if (mb.errors.isAbortError(error) || signal.aborted) {
        throw error;
      }
      preparationDiagnostics.push(MARKDOWN_PREPROCESSING_UNAVAILABLE_DIAGNOSTIC);
    } finally {
      ownedWorker?.dispose();
    }
  }
  const rendered = await mb.fetchKpressRender(ctx, "rendered", {
    dedupKey: `markdown-mount-${++mountSequence}`,
    profile: "document",
    includeToc: options.includeToc,
    signal,
    sourceText:
      options.wrapSource && content !== null
        ? options.wrapSource(content)
        : wiki?.changed
          ? wiki.source
          : undefined,
  });
  return { preparationDiagnostics, rendered, wiki };
}

/**
 * Resolve the KPress render payload through the per-SDK bounded LRU cache and in-flight
 * coalescing table when *ctx* carries a stable cache key, or run directly otherwise.
 *
 * @param {{path?: string, raw?: unknown}} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{includeToc?: "auto" | "on" | "off", workerClient?: import("./markdown-worker-client.js").MarkdownWorkerRunner, wrapSource?: (text: string) => string}} options
 * @param {{cache?: RenderCacheState, cacheKey?: string | null, signal?: AbortSignal, ensureAssets?: boolean}} request
 * @returns {Promise<ResolvedRenderPayload>}
 */
async function resolveRenderPayload(ctx, mb, options, request) {
  const signal = request.signal;
  if (signal?.aborted) {
    throw abortErrorFor(signal);
  }
  const cacheKey =
    request.cacheKey !== undefined ? request.cacheKey : buildRenderCacheKey(ctx, mb, options);
  if (!cacheKey) {
    const controller = new AbortController();
    const onAbort = () => controller.abort(abortErrorFor(signal));
    signal?.addEventListener("abort", onAbort, { once: true });
    try {
      return await executeRenderRequest(
        ctx,
        mb,
        options,
        controller.signal,
        options.workerClient ?? null,
      );
    } finally {
      signal?.removeEventListener("abort", onAbort);
    }
  }
  const cache = request.cache ?? renderCacheFor(mb);
  const cached = getCachedRender(cache, cacheKey);
  const cachedIsInert =
    cached !== null && /** @type {{inert?: unknown}} */ (cached.rendered).inert === true;
  if (cached && (!requiresInertRender(mb) || cachedIsInert)) {
    if (
      request.ensureAssets !== false &&
      cached.rendered.assets &&
      typeof mb.loadKpressAssets === "function"
    ) {
      try {
        await mb.loadKpressAssets(cached.rendered.assets);
      } catch (err) {
        console.warn(
          "metabrowser: KPress document rendered with one or more unavailable assets",
          err,
        );
      }
    }
    return cached;
  }
  if (cached) {
    // Fail closed: evict any non-inert entry when the active trust mode requires inert rendering.
    const evicted = cache.entries.get(cacheKey);
    if (evicted) {
      cache.entries.delete(cacheKey);
      cache.totalBytes -= evicted.bytes;
    }
  }
  let entry = cache.inFlight.get(cacheKey);
  if (!entry) {
    const sharedController = new AbortController();
    const generation = cache.generation;
    const path = /** @type {string} */ (ctx.path);
    const promise = executeRenderRequest(
      ctx,
      mb,
      options,
      sharedController.signal,
      options.workerClient ?? null,
    )
      .then((value) => {
        if (entry && entry.generation === cache.generation && !sharedController.signal.aborted) {
          setCachedRender(cache, cacheKey, path, value);
        }
        return value;
      })
      .finally(() => {
        if (cache.inFlight.get(cacheKey) === entry) {
          cache.inFlight.delete(cacheKey);
        }
      });
    entry = {
      consumers: 0,
      controller: sharedController,
      generation,
      path,
      promise,
    };
    cache.inFlight.set(cacheKey, entry);
  }
  return joinInFlightRender(cache, cacheKey, entry, signal);
}

/**
 * Warm the KPress render payload for *ctx* into the bounded render cache without
 * mounting DOM. A click arriving while this request is in flight joins the same request.
 *
 * @param {{path?: string, raw?: unknown}} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{signal?: AbortSignal, includeToc?: "auto" | "on" | "off", workerClient?: import("./markdown-worker-client.js").MarkdownWorkerRunner, wrapSource?: (text: string) => string}} [options]
 * @returns {Promise<void>}
 */
export async function prefetchMarkdownRender(ctx, mb, options = {}) {
  const signal = options.signal;
  if (signal?.aborted) {
    return;
  }
  const cacheKey = buildRenderCacheKey(ctx, mb, options);
  if (!cacheKey) {
    return;
  }
  const cache = renderCacheFor(mb);
  if (getCachedRender(cache, cacheKey) || cache.inFlight.has(cacheKey)) {
    return;
  }
  if (cache.activePrefetches >= MAX_CONCURRENT_PREFETCHES) {
    return;
  }
  cache.activePrefetches += 1;
  try {
    await resolveRenderPayload(ctx, mb, options, {
      cache,
      cacheKey,
      ensureAssets: false,
      signal,
    });
  } catch (error) {
    if (!mb.errors.isAbortError(error) && !signal?.aborted) {
      // Best-effort hover prefetch: a real click will render and surface any error.
    }
  } finally {
    cache.activePrefetches -= 1;
  }
}

/** Shown when the optional wiki preprocessing step could not run. */
const MARKDOWN_PREPROCESSING_UNAVAILABLE_DIAGNOSTIC = Object.freeze({
  code: "markdown-preprocessing-unavailable",
  message:
    "Wiki links, block references, and heading anchors were not processed for this document.",
  severity: "warning",
});

/** Shown when a document has more links, media, or wiki targets than one mount enhances. */
const MARKDOWN_LINK_LIMIT_DIAGNOSTIC = Object.freeze({
  code: "markdown-link-limit",
  message:
    "This document has more links, media, and wiki references than Metabrowser enhances at once; the rest keep their authored targets.",
  severity: "warning",
});

/** @param {Document} doc @param {Array<unknown>} diagnostics */
function buildDiagnosticsNode(doc, diagnostics) {
  if (!diagnostics.length) {
    return null;
  }
  const table = doc.createElement("table");
  table.className = "data-grid structured-node-grid";
  const head = doc.createElement("thead");
  const header = doc.createElement("tr");
  for (const label of ["Field", "Value"]) {
    const cell = doc.createElement("th");
    cell.setAttribute("scope", "col");
    cell.textContent = label;
    header.append(cell);
  }
  head.append(header);
  const body = doc.createElement("tbody");
  /** @param {string} name @param {string} value */
  function addRow(name, value) {
    const row = doc.createElement("tr");
    const field = doc.createElement("th");
    field.setAttribute("scope", "row");
    const key = doc.createElement("div");
    key.className = "structured-row-content tok-key";
    key.textContent = name;
    field.append(key);
    const cell = doc.createElement("td");
    const text = doc.createElement("div");
    text.className = "structured-row-content tok-string";
    text.textContent = value;
    cell.append(text);
    row.append(field, cell);
    body.append(row);
  }
  for (const diagnostic of diagnostics) {
    if (typeof diagnostic === "string") {
      addRow("message", diagnostic);
    } else if (diagnostic && typeof diagnostic === "object") {
      const fields = /** @type {Record<string, unknown>} */ (diagnostic);
      for (const name of ["code", "type", "message", "severity"]) {
        if (fields[name]) {
          addRow(name, String(fields[name]));
        }
      }
    }
  }
  table.append(head, body);
  const details = doc.createElement("details");
  details.className =
    "kpress-frontmatter metabrowser-kpress-diagnostics kpress-no-print disclosure-native";
  const summary = doc.createElement("summary");
  summary.className = "section-disclosure-trigger disclosure-toggle";
  summary.textContent = "Diagnostics";
  const content = doc.createElement("div");
  content.append(table);
  details.append(summary, content);
  return details;
}

/**
 * Gather a placed document's preamble -- KPress's Frontmatter error notice and
 * Frontmatter disclosure -- with a Diagnostics disclosure of *diagnostics* at the top of
 * its prose. A front-matter error is left out of the disclosure: the document shows it
 * as its notice (`isFrontmatterError`).
 *
 * @param {HTMLElement} container @param {Array<unknown>} diagnostics
 */
export function injectDiagnostics(container, diagnostics) {
  const node = buildDiagnosticsNode(
    container.ownerDocument,
    diagnostics.filter((diagnostic) => !isFrontmatterError(diagnostic)),
  );
  const article = container.querySelector("article.kpress");
  const layout = article?.querySelector(":scope > .kpress-doc-layout");
  const prose = layout?.querySelector(":scope > .kpress-prose");
  if (!article || !prose) {
    if (node) {
      (article || container).prepend(node);
    }
    return;
  }
  const meta = document.createElement("div");
  meta.className = "metabrowser-doc-meta";
  while (article.firstElementChild && article.firstElementChild !== layout) {
    meta.append(article.firstElementChild);
  }
  if (node) {
    meta.append(node);
  }
  if (meta.childElementCount) {
    prose.prepend(meta);
  }
}

/**
 * A failed render's notice: the answer's reader sentence, or the fixed one, and the one
 * remedy. The answer's `detail`, `diagnostics`, and status, and any exception, go to the
 * console (docs/design-system-messages.md, "Where the Detail Goes").
 *
 * @param {unknown} error @param {MetabrowserPublicSdk} mb
 */
export function renderKpressError(error, mb) {
  const value =
    error && typeof error === "object" ? /** @type {Record<string, unknown>} */ (error) : {};
  const payload =
    value.payload && typeof value.payload === "object"
      ? /** @type {Record<string, unknown>} */ (value.payload)
      : {};
  console.error("metabrowser: the document could not be rendered", error);
  const said =
    typeof payload.error === "string" && payload.error.trim()
      ? payload.error.trim()
      : "Could not render this document.";
  return `<div class="notice metabrowser-kpress-render-error" data-severity="error" role="alert"><strong>${mb.escapeHtml(said)}</strong> The Source tab shows its text.</div>`;
}

/**
 * Whether *error*, a rejection of `fetchKpressRender`, carries the server's refusal of an
 * untrusted document's render (`render-refusal.js` reads it), checked before that module
 * is loaded for it.
 *
 * @param {unknown} error
 */
function isRefusal(error) {
  const payload =
    error && typeof error === "object"
      ? /** @type {{payload?: unknown}} */ (error).payload
      : undefined;
  return (
    !!payload &&
    typeof payload === "object" &&
    /** @type {Record<string, unknown>} */ (payload).type === "kpress_render_refused"
  );
}

const DIAGRAMS_LIFECYCLE = Symbol.for("metabrowser.diagramsLifecycle");
const DIAGRAMS_SUSPENDED = Symbol.for("metabrowser.diagramsSuspended");

/** @param {HTMLElement} container */
function diagramsLifecycleOf(container) {
  const record = /** @type {Record<symbol, unknown>} */ (/** @type {unknown} */ (container));
  const hook = record[DIAGRAMS_LIFECYCLE];
  return hook && typeof hook === "object"
    ? /** @type {{suspend?: () => void, resume?: () => void}} */ (hook)
    : null;
}

/**
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown}} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {{signal?: AbortSignal, includeToc?: "auto" | "on" | "off", pagePath?: string, printIndicator?: boolean, workerClient?: import("./markdown-worker-client.js").MarkdownWorkerRunner, wrapSource?: (text: string) => string}} [options]
 *   `pagePath` is the path of the page that shows this document as its own, when that is
 *   not the document's: the folder whose Overview shows its README. Its fragments are the
 *   document's headings, so a table-of-contents entry or a link to one of them moves within
 *   that page (link-enhancer.js). `printIndicator: true` puts a print button in the corner
 *   of the document's card (print-indicator.js), for a host whose view prints the document
 *   itself; it is off unless the host asks. `wrapSource` renders the file's text as the
 *   Markdown it returns, with no wiki preprocessing: a `.mmd` file is one Mermaid fence
 *   (mermaid-view.js).
 */
export function mountRenderedMarkdown(container, ctx, mb, options = {}) {
  const controller = new AbortController();
  const ownsWorkerClient = !options.workerClient;
  const workerClient = options.workerClient || acquireMarkdownWorkerClient();
  const abort = () => controller.abort();
  if (options.signal?.aborted) {
    controller.abort();
    if (ownsWorkerClient) {
      workerClient.dispose();
    }
  } else {
    options.signal?.addEventListener("abort", abort, { once: true });
  }
  let disposed = false;
  let suspended = false;
  /** @type {"none" | "inert" | "kpress"} */
  let tocKind = "none";
  /** @type {Set<string>} */
  const dependentPaths = new Set();
  /** @param {unknown} dep */
  const addDependentPath = (dep) => {
    if (typeof dep === "string" && dep) {
      dependentPaths.add(dep.endsWith("/") ? dep.slice(0, -1) : dep);
    }
  };
  /** @type {((() => void) & {suspend?: () => void, resume?: () => void}) | null} */
  let disposeToc = null;
  /** @type {number | null} */
  let resumeTocFrame = null;
  const cancelResumeTocFrame = () => {
    if (resumeTocFrame !== null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(resumeTocFrame);
    }
    resumeTocFrame = null;
  };
  /** @type {(() => void) | null} */
  let disposeLinks = null;
  /** @type {((() => void) & {suspend?: () => void, resume?: () => void}) | null} */
  let disposePrintIndicator = null;
  /** @type {{dispose(): void, suspend?: () => void, resume?: () => void, ready: Promise<void>} | null} */
  let diagrams = null;
  const containerRecord = /** @type {Record<symbol, unknown>} */ (
    /** @type {unknown} */ (container)
  );
  // A rendered document prints on light paper, whatever the app's theme.
  const releasePrintTheme = holdLightPrintTheme();
  const suspend = () => {
    if (disposed || suspended) {
      return;
    }
    suspended = true;
    cancelResumeTocFrame();
    releasePrintTheme.suspend();
    disposePrintIndicator?.suspend?.();
    if (tocKind === "inert") {
      disposeToc?.suspend?.();
    } else if (tocKind === "kpress") {
      disposeToc?.();
      disposeToc = null;
    }
    containerRecord[DIAGRAMS_SUSPENDED] = true;
    if (diagrams?.suspend) {
      diagrams.suspend();
    } else {
      diagramsLifecycleOf(container)?.suspend?.();
    }
  };
  const resume = () => {
    if (disposed || !suspended) {
      return;
    }
    suspended = false;
    releasePrintTheme.resume();
    disposePrintIndicator?.resume?.();
    if (tocKind === "inert") {
      disposeToc?.resume?.();
    } else if (tocKind === "kpress" && !disposeToc) {
      cancelResumeTocFrame();
      const initKpressToc = () => {
        resumeTocFrame = null;
        if (disposed || suspended || tocKind !== "kpress" || disposeToc) {
          return;
        }
        disposeToc = mb.kpressInitToc(container, kpressTocConfig(container));
      };
      if (typeof requestAnimationFrame === "function") {
        resumeTocFrame = requestAnimationFrame(initKpressToc);
      } else {
        initKpressToc();
      }
    }
    delete containerRecord[DIAGRAMS_SUSPENDED];
    if (diagrams?.resume) {
      diagrams.resume();
    } else {
      diagramsLifecycleOf(container)?.resume?.();
    }
  };
  const dispose = () => {
    if (disposed) {
      return;
    }
    disposed = true;
    suspended = false;
    tocKind = "none";
    cancelResumeTocFrame();
    delete containerRecord[DIAGRAMS_SUSPENDED];
    releasePrintTheme();
    options.signal?.removeEventListener("abort", abort);
    controller.abort();
    if (ownsWorkerClient) {
      workerClient.dispose();
    }
    disposeLinks?.();
    disposeLinks = null;
    disposeToc?.();
    disposeToc = null;
    disposePrintIndicator?.();
    disposePrintIndicator = null;
    diagrams?.dispose();
    diagrams = null;
  };

  container.classList.add("metabrowser-kpress-host", "metabrowser-markdown-document");
  container.innerHTML =
    '<div class="loading mb-delayed-loading"><div class="spinner"></div>' +
    '<span class="sr-only">Loading document…</span></div>';
  async function render() {
    // Start the optional resolver beside the render. The shared loader limits the wait.
    const repositoryLinks = mb.loadRepositoryLinks?.() ?? null;
    try {
      const raw =
        ctx.raw && typeof ctx.raw === "object"
          ? /** @type {Record<string, unknown>} */ (ctx.raw)
          : {};
      const { preparationDiagnostics, rendered, wiki } = await resolveRenderPayload(
        ctx,
        mb,
        options,
        {
          ensureAssets: true,
          signal: controller.signal,
        },
      );
      if (disposed || controller.signal.aborted) {
        return;
      }
      const linkRuntime = await repositoryLinks;
      if (disposed || controller.signal.aborted) {
        return;
      }
      const path = ctx.path;
      const pagePath = options.pagePath ?? path;
      if (rendered.raw_versions && typeof rendered.raw_versions === "object") {
        for (const embeddedPath of Object.keys(rendered.raw_versions)) {
          addDependentPath(embeddedPath);
        }
      }
      const fences = rendered.structured_fences;
      const fenceRevision = rendered.fence_revision;
      const fencedViews =
        path && !options.wrapSource && fences?.length && fenceRevision
          ? await import("./fenced-views.js").catch((error) => {
              console.warn("Could not enhance structured code fences", error);
              return null;
            })
          : null;
      if (controller.signal.aborted) {
        return;
      }
      const { enhanced: links, inert: inertRender } = await placeRendered(
        container,
        rendered,
        mb,
        path
          ? (root) =>
              enhanceRenderedLinks(root, path, mb, {
                onDependency: addDependentPath,
                pagePath,
                repositoryLinks: linkRuntime,
                rawVersions: rendered.raw_versions,
                signal: controller.signal,
                workerClient,
                // The rendered document is its own ancestor, so a note that embeds
                // itself is a cycle at the first embed rather than the second.
                transclusionChain: Object.freeze([transclusionKey(path)]),
              })
          : null,
        path && fencedViews && fences && fenceRevision
          ? (root) =>
              fencedViews.attachFencedViews(
                root,
                path,
                fenceRevision,
                fences,
                mb,
                controller.signal,
              )
          : null,
      );
      if (disposed || controller.signal.aborted) {
        links?.dispose?.();
        return;
      }
      const diagnostics = [
        ...preparationDiagnostics,
        ...(wiki?.diagnostics || []),
        ...(rendered.diagnostics || []),
      ];
      if (links) {
        disposeLinks = links.dispose;
        if (links.admissionTruncated) {
          diagnostics.push(MARKDOWN_LINK_LIMIT_DIAGNOSTIC);
        }
      }
      if (
        path &&
        !options.wrapSource &&
        raw.frontmatter &&
        typeof raw.frontmatter === "object" &&
        !diagnostics.some(isFrontmatterError)
      ) {
        await import("./frontmatter-view.js")
          .then(({ attachFrontmatter }) => {
            attachFrontmatter(container, path, raw, mb, controller.signal);
          })
          .catch((error) => console.warn("Could not enhance frontmatter", error));
        if (controller.signal.aborted) {
          return;
        }
      }
      injectDiagnostics(container, diagnostics);

      // An inert render's table of contents is the page's own; a trusted one's is KPress's.
      const inert = inertRender?.inertArticle(container);
      if (inertRender && inert) {
        tocKind = "inert";
        disposeToc = inertRender.wireInertToc(inert, {
          open: (fragment) => {
            if (path && pagePath !== undefined) {
              void mb.navigation.open({ path: pagePath, fragment }).catch((error) => {
                console.warn("Could not open the table of contents entry", error);
              });
            }
          },
        });
        if (suspended) {
          disposeToc?.suspend?.();
        }
      } else {
        tocKind = "kpress";
        disposeToc = suspended ? null : mb.kpressInitToc(container, kpressTocConfig(container));
      }
      if (options.printIndicator === true) {
        // The button waits for the diagrams before it prints (print-ready.js).
        disposePrintIndicator = mountPrintIndicator(container, mb, {
          diagrams: () => diagrams?.ready,
        });
        if (suspended) {
          disposePrintIndicator?.suspend?.();
        }
      }
      // Not awaited: the view's `ready`, which the shell's stage commit and the folder
      // Overview await, settles with the prose. Fetching Mermaid and laying out every
      // diagram follows, each drawing over the source block that already holds its place.
      // The print button waits for them; Command-P waits on nothing, so a diagram not yet
      // drawn prints as its source.
      diagrams = drawDiagrams(container, mb, inertRender ? "image" : "document");
    } catch (error) {
      if (disposed || mb.errors.isAbortError(error)) {
        return;
      }
      // A render the server refused is a readable document: its source, and why. What
      // draws it loads only for a refusal, which only an untrusted document's render can
      // be: 6,729 bytes, 2,548 gzipped (2026-11-17). Any other failure keeps the error box.
      if (isRefusal(error)) {
        try {
          const { mountRefusedSource, renderRefusal } = await import("./render-refusal.js");
          const refusal = renderRefusal(error);
          if (refusal !== null) {
            await mountRefusedSource(container, ctx, refusal, mb, { signal: controller.signal });
            return;
          }
        } catch (sourceError) {
          if (disposed || mb.errors.isAbortError(sourceError)) {
            return;
          }
          // The refusal's own error box follows; say why its source is not shown instead.
          console.warn(
            "metabrowser markdown: the refused document's source could not be read",
            sourceError,
          );
        }
      }
      if (!disposed) {
        container.innerHTML = renderKpressError(error, mb);
      }
    }
  }
  const ready = render();
  return Object.freeze({
    dependentPaths,
    dispose,
    preferDetached: true,
    ready,
    resume,
    suspend,
  });
}

/** @param {unknown} value @returns {value is PrimaryPreparation} */
function isPrimaryPreparation(value) {
  if (!value || typeof value !== "object") {
    return false;
  }
  const result = /** @type {Record<string, unknown>} */ (value);
  return (
    typeof result.changed === "boolean" &&
    typeof result.complete === "boolean" &&
    Array.isArray(result.diagnostics) &&
    (result.source === null || typeof result.source === "string") &&
    (!result.changed || typeof result.source === "string")
  );
}
