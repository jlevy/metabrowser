// Classic Web Worker for off-main-thread Highlight.js syntax highlighting.
//
// Constructed lazily by plugin-sdk-views.js (MetabrowserSyntaxWorker) on the
// first large block (>= SYNTAX_WORKER_MIN_BYTES). Loads the same stamped
// vendored Highlight.js runtime and grammar scripts via importScripts, applies
// the identical YAML key grammar extension, and validates every highlighted
// markup payload off the main thread before returning tokens or HTML.

/**
 * @typedef {{
 *   className?: string,
 *   scope?: string,
 *   variants?: Array<{ begin: string }>,
 *   contains?: YamlMode[],
 * }} YamlMode
 * @typedef {Record<string, unknown> & { contains: YamlMode[] }} YamlGrammar
 * @typedef {{
 *   getLanguage?: (name: string) => ({ rawDefinition?: () => YamlGrammar } | undefined),
 *   registerLanguage?: (name: string, fn: () => YamlGrammar) => void,
 *   highlight?: (
 *     code: string,
 *     options: { language: string, ignoreIllegals?: boolean },
 *   ) => { value?: string, language?: string },
 *   highlightAuto?: (code: string) => { value?: string, language?: string },
 * }} WorkerHljs
 * @typedef {{
 *   importScripts?: (...urls: string[]) => void,
 *   hljs?: WorkerHljs,
 *   location?: { origin?: string, href?: string },
 *   onmessage: ((event: MessageEvent) => void) | null,
 *   postMessage: (message: unknown) => void,
 * }} SyntaxWorkerScope
 * @typedef {{ classes: string[], text: string }} SyntaxTokenRun
 * @typedef {SyntaxTokenRun[][]} SyntaxTokenLines
 */

(() => {
  const workerSelf = /** @type {SyntaxWorkerScope} */ (/** @type {unknown} */ (self));

  const HIGHLIGHT_TOKEN_CLASS_RE = /^[A-Za-z_][A-Za-z0-9_-]*$/;
  const HIGHLIGHT_LANGUAGE_RE = /^[A-Za-z0-9_+-]+$/;
  const ENCODED_TRAVERSAL_RE = /%2e|%2f|%5c/i;
  const NO_HIGHLIGHT_RE = /^(no-?highlight)$/i;
  const LANGUAGE_DETECT_RE = /\blang(?:uage)?-([\w-]+)\b/i;
  /** @type {Readonly<Record<string, string>>} */
  const HIGHLIGHT_ENTITIES = Object.freeze({
    "&amp;": "&",
    "&lt;": "<",
    "&gt;": ">",
    "&quot;": '"',
    "&#x27;": "'",
  });

  let initialized = false;
  let initFailed = false;

  /** @param {boolean} flow */
  function yamlKeyVariants(flow) {
    const flowPunctuation = flow ? String.raw`,\[\]{}` : "";
    const separation = String.raw`[ \t${flowPunctuation}]|$`;
    const nonSeparator = String.raw`[^\s${flowPunctuation}]`;
    const plainFirst = String.raw`[^\s,\[\]{}#&*!|>'"%@\x60?:-]`;
    const plainPart = String.raw`[^\s:#${flowPunctuation}]`;
    const plainStart = `(?:${plainFirst}|[?:-](?=${nonSeparator}))`;
    const plain = String.raw`${plainStart}(?:[ \t]*(?:${plainPart}|:(?=${nonSeparator}))|(?<![ \t])#)*`;

    const flowGap = String.raw`(?:\s|#[^\r\n]*[\r\n])*`;
    const flowProperty = String.raw`(?:!<[^>\r\n]+>|!(?!<)[^\s${flowPunctuation}]*|&[^\s${flowPunctuation}]+)(?=\s)`;
    const entry = flow
      ? String.raw`(?<=[{[,]${flowGap}(?:\?(?=\s)${flowGap})?(?:${flowProperty}${flowGap}){0,2})`
      : String.raw`(?<=^\uFEFF?[ \t]*(?:(?:[?-]|[!&]\S+)[ \t]+)*)`;

    const quotedSeparator = flow ? "" : `(?=${separation})`;
    return [
      { begin: String.raw`(?=${plainStart})${entry}${plain}[ \t]*:(?=${separation})` },
      { begin: String.raw`(?=")${entry}"(?:\\[^\r\n]|[^"\\\r\n])*"[ \t]*:${quotedSeparator}` },
      { begin: String.raw`(?=')${entry}'(?:''|[^'\r\n])*'[ \t]*:${quotedSeparator}` },
    ];
  }

  // Keep YAML key highlighting 100% identical to plugin-sdk-views.js.
  function registerYamlKeys() {
    const highlighter = workerSelf.hljs;
    if (
      typeof highlighter?.getLanguage !== "function" ||
      typeof highlighter.registerLanguage !== "function"
    ) {
      return;
    }
    const yaml = highlighter.getLanguage("yaml");
    if (typeof yaml?.rawDefinition !== "function") {
      return;
    }
    const yamlDefinition = yaml.rawDefinition;
    highlighter.registerLanguage("yaml", () => {
      const grammar = yamlDefinition();
      const block = grammar.contains.find(
        (mode) => mode.className === "attr" || mode.scope === "attr",
      );
      if (block) {
        const flow = { ...block, variants: yamlKeyVariants(true) };
        for (const collection of grammar.contains) {
          for (const entry of collection.contains ?? []) {
            const index = entry.contains?.indexOf(block) ?? -1;
            if (entry.contains && index >= 0) {
              entry.contains[index] = flow;
            }
          }
        }
        block.variants = yamlKeyVariants(false);
      }
      return grammar;
    });
  }

  /**
   * Validate that every script URL stays same-origin under `/static/*.js`,
   * rejecting opaque origins, protocol-relative URLs, and path traversal.
   * @param {unknown} rawScripts
   * @returns {string[] | null}
   */
  function validateScriptUrls(rawScripts) {
    if (!Array.isArray(rawScripts) || rawScripts.length === 0) {
      return null;
    }
    const rawOrigin = workerSelf.location?.origin;
    if (rawOrigin === "null") {
      return null;
    }
    const origin = typeof rawOrigin === "string" && rawOrigin ? rawOrigin : "";
    const base = origin ? `${origin}/` : "http://localhost/";
    /** @type {string[]} */
    const validated = [];
    for (const entry of rawScripts) {
      if (
        typeof entry !== "string" ||
        !entry ||
        entry.startsWith("//") ||
        ENCODED_TRAVERSAL_RE.test(entry)
      ) {
        return null;
      }
      if (!origin && !entry.startsWith("/static/")) {
        return null;
      }
      let parsed;
      try {
        parsed = new URL(entry, base);
      } catch {
        return null;
      }
      if (origin && parsed.origin !== origin) {
        return null;
      }
      if (
        !parsed.pathname.startsWith("/static/") ||
        !parsed.pathname.endsWith(".js") ||
        parsed.pathname.includes("..")
      ) {
        return null;
      }
      validated.push(origin ? parsed.href : `${parsed.pathname}${parsed.search}`);
    }
    return validated;
  }

  /**
   * Highlight.js 11 emits `<span class="hljs-*">` for tokens and
   * `<span class="language-*">` for embedded sub-languages (e.g. `<script>`/`<style>` in HTML).
   * @param {string[]} classes
   * @returns {boolean}
   */
  function isValidHighlightClasses(classes) {
    return (
      classes.length > 0 &&
      classes.some((name) => name.startsWith("hljs-") || name.startsWith("language-")) &&
      classes.every((name) => HIGHLIGHT_TOKEN_CLASS_RE.test(name))
    );
  }

  /**
   * Convert Highlight.js's constrained markup to token data without an HTML parser.
   * @param {string} markup
   * @returns {SyntaxTokenLines | null}
   */
  function scanHighlightMarkup(markup) {
    /** @type {SyntaxTokenLines} */
    const lines = [[]];
    /** @type {string[][]} */
    const classStack = [];
    let offset = 0;

    /** @param {string} text */
    function appendText(text) {
      if (text.length === 0) {
        return;
      }
      const classes = classStack.flat();
      const line = lines[lines.length - 1];
      const previous = line[line.length - 1];
      if (
        previous &&
        previous.classes.length === classes.length &&
        previous.classes.every((name, index) => name === classes[index])
      ) {
        previous.text += text;
      } else {
        line.push({ classes, text });
      }
    }

    while (offset < markup.length) {
      if (markup.startsWith("</span>", offset)) {
        if (classStack.length === 0) {
          return null;
        }
        classStack.pop();
        offset += "</span>".length;
        continue;
      }
      if (markup.startsWith('<span class="', offset)) {
        const end = markup.indexOf('">', offset);
        if (end < 0) {
          return null;
        }
        const opening = markup.slice(offset, end + 2);
        const match = /^<span class="([^"]+)">$/.exec(opening);
        const classes = match?.[1].split(" ") ?? [];
        if (!isValidHighlightClasses(classes)) {
          return null;
        }
        classStack.push(classes);
        offset = end + 2;
        continue;
      }
      const character = markup[offset];
      if (character === "<") {
        return null;
      }
      if (character === "&") {
        const end = markup.indexOf(";", offset);
        if (end < 0) {
          return null;
        }
        const entity = markup.slice(offset, end + 1);
        const decoded = HIGHLIGHT_ENTITIES[entity];
        if (decoded === undefined) {
          return null;
        }
        appendText(decoded);
        offset = end + 1;
        continue;
      }
      if (character === "\n") {
        lines.push([]);
        offset += 1;
        continue;
      }
      let end = offset + 1;
      while (end < markup.length && !"<&\n".includes(markup[end])) {
        end += 1;
      }
      appendText(markup.slice(offset, end));
      offset = end;
    }
    return classStack.length === 0 ? lines : null;
  }

  /**
   * Verify that Highlight.js markup matches the exact token-span grammar and
   * decodes character-for-character back to *source* without allocating token arrays.
   * @param {string} markup
   * @param {string} source
   * @returns {boolean}
   */
  function validateHighlightMarkup(markup, source) {
    let depth = 0;
    let offset = 0;
    let sourceOffset = 0;

    while (offset < markup.length) {
      if (markup.startsWith("</span>", offset)) {
        if (depth === 0) {
          return false;
        }
        depth -= 1;
        offset += "</span>".length;
        continue;
      }
      if (markup.startsWith('<span class="', offset)) {
        const end = markup.indexOf('">', offset);
        if (end < 0) {
          return false;
        }
        const opening = markup.slice(offset, end + 2);
        const match = /^<span class="([^"]+)">$/.exec(opening);
        const classes = match?.[1].split(" ") ?? [];
        if (!isValidHighlightClasses(classes)) {
          return false;
        }
        depth += 1;
        offset = end + 2;
        continue;
      }
      const character = markup[offset];
      if (character === "<") {
        return false;
      }
      if (character === "&") {
        const end = markup.indexOf(";", offset);
        if (end < 0) {
          return false;
        }
        const decoded = HIGHLIGHT_ENTITIES[markup.slice(offset, end + 1)];
        if (decoded === undefined || source[sourceOffset] !== decoded) {
          return false;
        }
        sourceOffset += 1;
        offset = end + 1;
        continue;
      }
      let end = offset + 1;
      while (end < markup.length && markup[end] !== "<" && markup[end] !== "&") {
        end += 1;
      }
      const chunkLen = end - offset;
      if (!source.startsWith(markup.slice(offset, end), sourceOffset)) {
        return false;
      }
      sourceOffset += chunkLen;
      offset = end;
    }
    return depth === 0 && sourceOffset === source.length;
  }

  /**
   * @param {string} source
   * @param {string} language
   */
  function runHighlightTokens(source, language) {
    const highlighter = workerSelf.hljs;
    if (
      typeof highlighter?.highlight !== "function" ||
      typeof highlighter?.getLanguage !== "function" ||
      !highlighter.getLanguage(language)
    ) {
      return { ok: false, reason: "no_grammar" };
    }
    try {
      const result = highlighter.highlight(source, { language, ignoreIllegals: true });
      if (!result || typeof result.value !== "string") {
        return { ok: false, reason: "markup_rejected" };
      }
      const lines = scanHighlightMarkup(result.value);
      const sourceLines = source.split("\n");
      if (
        lines === null ||
        lines.length !== sourceLines.length ||
        lines.some((runs, index) => runs.map((run) => run.text).join("") !== sourceLines[index])
      ) {
        return { ok: false, reason: "markup_rejected" };
      }
      return { ok: true, lines };
    } catch {
      return { ok: false, reason: "lexer_threw" };
    }
  }

  /**
   * Resolve element language from class names identically to `hljs.highlightElement`.
   * @param {string} source
   * @param {string} classNames
   */
  function runHighlightHtml(source, classNames) {
    const highlighter = workerSelf.hljs;
    if (
      typeof highlighter?.highlight !== "function" ||
      typeof highlighter?.getLanguage !== "function"
    ) {
      return { ok: false, reason: "no_grammar" };
    }
    let detected = "";
    const explicit = LANGUAGE_DETECT_RE.exec(classNames);
    if (explicit) {
      const candidate = explicit[1];
      if (NO_HIGHLIGHT_RE.test(candidate) || !highlighter.getLanguage(candidate)) {
        return { ok: false, reason: "no_grammar" };
      }
      detected = candidate;
    } else {
      const bare = classNames
        .split(/\s+/)
        .find(
          (token) => token && (NO_HIGHLIGHT_RE.test(token) || highlighter.getLanguage?.(token)),
        );
      if (bare) {
        if (NO_HIGHLIGHT_RE.test(bare)) {
          return { ok: false, reason: "no_grammar" };
        }
        detected = bare;
      }
    }
    try {
      const result = detected
        ? highlighter.highlight(source, { language: detected, ignoreIllegals: true })
        : typeof highlighter.highlightAuto === "function"
          ? highlighter.highlightAuto(source)
          : null;
      if (!result || typeof result.value !== "string") {
        return { ok: false, reason: "markup_rejected" };
      }
      if (!validateHighlightMarkup(result.value, source)) {
        return { ok: false, reason: "markup_rejected" };
      }
      const rawLanguage =
        typeof result.language === "string" && result.language ? result.language : detected;
      return {
        ok: true,
        html: result.value,
        language: HIGHLIGHT_LANGUAGE_RE.test(rawLanguage) ? rawLanguage : "",
      };
    } catch {
      return { ok: false, reason: "lexer_threw" };
    }
  }

  workerSelf.onmessage = (event) => {
    const message = event.data;
    if (
      !message ||
      typeof message !== "object" ||
      typeof message.id !== "number" ||
      !Number.isSafeInteger(message.id)
    ) {
      return;
    }
    if (message.op === "init") {
      if (initialized) {
        return;
      }
      const urls = validateScriptUrls(message.payload?.scripts);
      if (!urls || typeof workerSelf.importScripts !== "function") {
        initFailed = true;
        workerSelf.postMessage({ id: message.id, fatal: true });
        return;
      }
      try {
        workerSelf.importScripts(...urls);
        registerYamlKeys();
        if (typeof workerSelf.hljs?.highlight !== "function") {
          initFailed = true;
          workerSelf.postMessage({ id: message.id, fatal: true });
          return;
        }
        initialized = true;
      } catch {
        initFailed = true;
        workerSelf.postMessage({ id: message.id, fatal: true });
      }
      return;
    }
    if (!initialized || initFailed) {
      workerSelf.postMessage({ id: message.id, fatal: true });
      return;
    }
    const payload = message.payload && typeof message.payload === "object" ? message.payload : null;
    if (message.op === "highlight-tokens") {
      if (!payload || typeof payload.source !== "string" || typeof payload.language !== "string") {
        workerSelf.postMessage({ id: message.id, fatal: true });
        return;
      }
      const result = runHighlightTokens(payload.source, payload.language);
      workerSelf.postMessage({ id: message.id, result });
      return;
    }
    if (message.op === "highlight-html") {
      if (!payload || typeof payload.source !== "string") {
        workerSelf.postMessage({ id: message.id, fatal: true });
        return;
      }
      const classNames = typeof payload.classNames === "string" ? payload.classNames : "";
      const result = runHighlightHtml(payload.source, classNames);
      workerSelf.postMessage({ id: message.id, result });
      return;
    }
    workerSelf.postMessage({ id: message.id, fatal: true });
  };
})();
