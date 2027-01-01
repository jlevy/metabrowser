// Locale-aware numeric formatting, the conventional-commit split of a commit's or a pull
// request's title, a count summary's parts and their one painter, and the words a change
// set's summary says, shared by the shell and plugins.

(() => {
  const integerFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
  const byteUnits = ["B", "KB", "MB", "GB", "TB", "PB"];
  /** Byte counts above this boundary receive the shared stronger emphasis. */
  const SIZE_LARGE_THRESHOLD_BYTES = 1024 * 1024;
  /** File counts at or above this boundary receive the shared stronger emphasis. */
  const COUNT_LARGE_THRESHOLD = 1000;

  /** @param {number} value */
  function formatBytes(value) {
    let amount = Number.isFinite(value) && value > 0 ? value : 0;
    let unit = 0;
    while (amount >= 1024 && unit < byteUnits.length - 1) {
      amount /= 1024;
      unit += 1;
    }
    if (unit === 0) {
      return `${Math.round(amount)} B`;
    }
    return `${amount.toFixed(1)} ${byteUnits[unit]}`;
  }

  /** @param {number} value */
  function formatInteger(value) {
    return integerFormatter.format(Math.max(0, Math.trunc(Number(value) || 0)));
  }

  /** @param {number} value */
  function formatFileCount(value) {
    const count = Math.max(0, Math.trunc(Number(value) || 0));
    return `${formatInteger(count)} ${count === 1 ? "file" : "files"}`;
  }

  /** @param {number} value */
  function sizeClass(value) {
    return (Number(value) || 0) > SIZE_LARGE_THRESHOLD_BYTES ? "size-large" : "";
  }

  /** @param {number} value */
  function countClass(value) {
    return (Number(value) || 0) >= COUNT_LARGE_THRESHOLD ? "count-large" : "";
  }

  // Age tiers, coarsest first, as [suffix, milliseconds, class]: one table, so every age
  // abbreviates and colours the same.
  /** @type {ReadonlyArray<readonly [string, number, string]>} */
  const AGE_TIERS = Object.freeze([
    ["y", 365 * 24 * 60 * 60 * 1000, "age-old"],
    ["mo", 30 * 24 * 60 * 60 * 1000, "age-old"],
    ["w", 7 * 24 * 60 * 60 * 1000, "age-wk"],
    ["d", 24 * 60 * 60 * 1000, "age-day"],
    ["h", 60 * 60 * 1000, "age-hr"],
    ["m", 60 * 1000, "age-min"],
  ]);

  /** @param {number} epochSeconds @param {MetabrowserAgeOptions} [options] @returns {MetabrowserAgeParts} */
  function ageParts(epochSeconds, options = {}) {
    const value = Number(epochSeconds);
    if (!Number.isFinite(value) || value <= 0) {
      return { label: "", className: "", amount: "", prefix: "", suffix: "" };
    }
    const now = options.now === undefined ? Date.now() : options.now * 1000;
    const delta = now - value * 1000;
    const elapsed = Math.abs(delta);
    const relative = options.style === "relative";
    for (const [unit, span, className] of AGE_TIERS) {
      if (elapsed >= span) {
        const amount = `${Math.round(elapsed / span)}${unit}`;
        const prefix = relative && delta < 0 ? "in " : "";
        const suffix = relative && delta >= 0 ? " ago" : "";
        return {
          label: `${prefix}${amount}${suffix}`,
          className,
          amount,
          prefix,
          suffix,
        };
      }
    }
    const amount = relative ? "just now" : "<1m";
    return { label: amount, className: "age-sec", amount, prefix: "", suffix: "" };
  }

  /** @param {number} epochSeconds @param {MetabrowserAgeOptions} [options] @returns {{label: string, className: string}} */
  function age(epochSeconds, options = {}) {
    const { label, className } = ageParts(epochSeconds, options);
    return { label, className };
  }

  /**
   * Populate a drawn age element so only the numeric duration inside `[data-age-value]`
   * carries freshness styling when a relative affix (` ago`, `in `) is present
   * (docs/design-system.md, "Age").
   * @param {Element} element
   * @param {MetabrowserAgeParts} parts
   * @param {Document} [doc]
   */
  function setAgeContent(element, parts, doc) {
    if (!parts.prefix && !parts.suffix) {
      if (element.firstElementChild || element.textContent !== parts.label) {
        element.textContent = parts.label;
      }
      return;
    }
    // An age retold unchanged keeps its nodes, so a poll neither drops a reader's text
    // selection nor wakes an observer.
    const shown = element.firstElementChild;
    if (
      shown?.getAttribute("data-age-value") === "" &&
      shown.textContent === parts.amount &&
      element.textContent === parts.label
    ) {
      return;
    }
    const owner = doc || element.ownerDocument;
    const valueEl = owner.createElement("span");
    valueEl.setAttribute("data-age-value", "");
    valueEl.textContent = parts.amount;
    /** @type {Node[]} */
    const nodes = [];
    if (parts.prefix) {
      nodes.push(owner.createTextNode(parts.prefix));
    }
    nodes.push(valueEl);
    if (parts.suffix) {
      nodes.push(owner.createTextNode(parts.suffix));
    }
    element.replaceChildren(...nodes);
  }

  /** @param {Document} doc @param {number | null | undefined} epochSeconds @param {MetabrowserAgeLabelOptions} [options] */
  function ageLabel(doc, epochSeconds, options = {}) {
    const parts = ageParts(Number(epochSeconds) || 0, options);
    const element = doc.createElement("span");
    const classes = [options.className, parts.className].filter(Boolean).join(" ");
    if (classes) {
      element.setAttribute("class", classes);
    }
    if (options.tip) {
      element.setAttribute("data-tip-text", options.tip);
    }
    setAgeContent(element, parts, doc);
    return element;
  }

  /** @param {number | null | undefined} epochSeconds @param {MetabrowserAgeLabelOptions} [options] */
  function ageLabelHtml(epochSeconds, options = {}) {
    const parts = ageParts(Number(epochSeconds) || 0, options);
    if (!parts.label) {
      return "";
    }
    const classes = [options.className, parts.className].filter(Boolean).join(" ");
    const attrs =
      (classes ? ` class="${escaped(classes)}"` : "") +
      (options.tip ? ` data-tip-text="${escaped(options.tip)}"` : "");
    const inner =
      parts.prefix || parts.suffix
        ? `${escaped(parts.prefix)}<span data-age-value>${escaped(parts.amount)}</span>${escaped(parts.suffix)}`
        : escaped(parts.label);
    return `<span${attrs}>${inner}</span>`;
  }

  // How much of a commit ID a line shows, as many characters as GitHub shows
  // (docs/design-system.md, "Short Commit IDs"). The server's copy is `SHORT_COMMIT_CHARS`
  // in commit_ids.py; tests/test_short_commit.py holds them equal.
  const SHORT_COMMIT_CHARS = 7;

  /** A commit ID as a line names it. @param {string} commit @returns {string} */
  function shortCommit(commit) {
    return String(commit).slice(0, SHORT_COMMIT_CHARS);
  }

  // A title's conventional-commit prefix, "feat(ledger):", at most 32 code points (mb-htmy;
  // docs/design-system.md, "Titles"). The match is linear: each part is a run of one class,
  // which the first character outside it ends.
  const TITLE_PREFIX = /^[a-z]+(?:\([^()]+\))?!?:(?=\s+\S)/u;
  const TITLE_PREFIX_MAX_CHARS = 32;
  /** The one class that sets a prefix's weight (static/styles.css). */
  const TITLE_PREFIX_CLASS = "title-prefix";
  /** @type {Record<string, string>} */
  const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  /** @param {string} text */
  const escaped = (text) => text.replace(/[&<>"']/g, (character) => ESCAPES[character]);

  /**
   * A title's prefix and the rest after it, which together are the title, or null.
   * @param {string} title
   * @returns {{prefix: string, rest: string} | null}
   */
  function titlePrefix(title) {
    const match = typeof title === "string" ? TITLE_PREFIX.exec(title) : null;
    if (match === null || Array.from(match[0]).length > TITLE_PREFIX_MAX_CHARS) {
      return null;
    }
    return { prefix: match[0], rest: title.slice(match[0].length) };
  }

  /**
   * A title element's nodes: the prefix in a `span.title-prefix`, then the rest; with no
   * prefix, the title alone. `part(text, start)` makes a part's nodes, so a caller can mark
   * matches in it; by default a part is its text.
   * @param {Document} doc
   * @param {string} title
   * @param {(text: string, start: number) => Array<Node | string>} [part]
   * @returns {Array<Node | string>}
   */
  function titleNodes(doc, title, part = (text) => [text]) {
    const split = titlePrefix(title);
    if (split === null) {
      return part(title, 0);
    }
    const prefix = doc.createElement("span");
    prefix.className = TITLE_PREFIX_CLASS;
    prefix.append(...part(split.prefix, 0));
    return [prefix, ...part(split.rest, split.prefix.length)];
  }

  /**
   * `titleNodes` as escaped markup; with no prefix, the escaped title alone.
   * @param {string} title
   * @returns {string}
   */
  function titleHtml(title) {
    const split = titlePrefix(title);
    if (split === null) {
      return escaped(String(title));
    }
    return `<span class="${TITLE_PREFIX_CLASS}">${escaped(split.prefix)}</span>${escaped(split.rest)}`;
  }

  // A count summary's parts (`MetabrowserCountPart`) and their one painter, for the shell and,
  // through the SDK, plugins (docs/design-system.md, "Count Summaries Bold Their Numbers").
  // "12,797 files" is `[{number: "12,797"}, " files"]`, and its text is the parts joined.
  const SUMMARY_NUMBER_CLASS = "summary-number";
  const SUMMARY_PUNCTUATION_CLASS = "summary-punctuation";
  const SUMMARY_STATUS_COUNT_CLASS = "summary-status-count";
  const FILE_CHANGE_STATUS_CLASS = "file-change-status";
  const VISUALLY_HIDDEN_CLASS = "visually-hidden";

  /**
   * Words as their text, or a span's class, attributes, and text or children.
   * @typedef {string | {className: string, attributes?: Array<[string, string]>, text?: string, children?: Paint[]}} Paint
   */

  /**
   * A part's paint. A separator is hidden from assistive technology, and its `spoken`
   * follows it in a span for a screen reader alone.
   * @param {MetabrowserCountPart} part
   * @returns {Paint[]}
   */
  function countPartPaints(part) {
    if (typeof part === "string") {
      return [part];
    }
    if ("number" in part) {
      return [{ className: part.sizeStyle ?? SUMMARY_NUMBER_CLASS, text: part.number }];
    }
    if ("status" in part) {
      // A status count, "21 A": its number and its letter one span, bold, in the status's
      // ink, which the status primitive sets by the status it carries.
      return [
        {
          className: `${SUMMARY_STATUS_COUNT_CLASS} ${FILE_CHANGE_STATUS_CLASS}`,
          attributes: [["data-file-status", part.status]],
          children: [{ className: SUMMARY_NUMBER_CLASS, text: part.count }, ` ${part.letter}`],
        },
      ];
    }
    if ("separator" in part) {
      /** @type {Paint} */
      const dot = {
        className: SUMMARY_PUNCTUATION_CLASS,
        text: part.separator,
        attributes: [["aria-hidden", "true"]],
      };
      return part.spoken === undefined
        ? [dot]
        : [dot, { className: VISUALLY_HIDDEN_CLASS, text: part.spoken }];
    }
    return [{ className: SUMMARY_PUNCTUATION_CLASS, text: part.punctuation }];
  }

  /**
   * @param {Document} doc
   * @param {Paint} paint
   * @returns {Node | string}
   */
  function paintNode(doc, paint) {
    if (typeof paint === "string") {
      return paint;
    }
    const span = doc.createElement("span");
    span.className = paint.className;
    for (const [name, value] of paint.attributes ?? []) {
      span.setAttribute(name, value);
    }
    if (paint.children === undefined) {
      span.textContent = paint.text ?? "";
    } else {
      span.append(...paint.children.map((child) => paintNode(doc, child)));
    }
    return span;
  }

  /**
   * @param {Paint} paint
   * @returns {string}
   */
  function paintHtml(paint) {
    if (typeof paint === "string") {
      return escaped(paint);
    }
    const attributes = (paint.attributes ?? [])
      .map(([name, value]) => ` ${name}="${escaped(value)}"`)
      .join("");
    const content =
      paint.children === undefined
        ? escaped(paint.text ?? "")
        : paint.children.map(paintHtml).join("");
    return `<span class="${escaped(paint.className)}"${attributes}>${content}</span>`;
  }

  /**
   * A count summary's nodes. A caller puts one phrase's nodes in one inline element: in a
   * flex line, each would be an item of its own.
   * @param {Document} doc
   * @param {MetabrowserCountParts} parts
   * @returns {Array<Node | string>}
   */
  function countPartsNodes(doc, parts) {
    return parts.flatMap(countPartPaints).map((paint) => paintNode(doc, paint));
  }

  /**
   * `countPartsNodes` as escaped markup.
   * @param {MetabrowserCountParts} parts
   * @returns {string}
   */
  function countPartsHtml(parts) {
    return parts.flatMap(countPartPaints).map(paintHtml).join("");
  }

  /**
   * The text the parts read, without a separator's `spoken`.
   * @param {MetabrowserCountParts} parts
   * @returns {string}
   */
  function countText(parts) {
    return parts
      .map((part) =>
        typeof part === "string"
          ? part
          : "number" in part
            ? part.number
            : "status" in part
              ? `${part.count} ${part.letter}`
              : "separator" in part
                ? part.separator
                : part.punctuation,
      )
      .join("");
  }

  const MINUS = "−";

  // A brief change line, "10 A, 5 D, 4 M · +1,234 −567", the one component for a change set
  // said in brief (docs/design-system.md, "Brief Change Line"; the SDK's `changeLine` and
  // `changeLineNodes`).
  const CHANGE_LINE_CLASS = "change-line";
  const CHANGE_LINE_GROUP_CLASS = "change-line-group";
  const CHANGE_LINE_STATUSES_CLASS = "change-line-statuses";
  const CHANGE_LINE_STATS_CLASS = "change-line-stats";
  const CHANGE_LINE_NONE_CLASS = "change-line-none";
  const NO_LINES = "0 lines";

  /**
   * @param {MetabrowserChangeLineInput} change
   * @param {(count: number) => string} formatCount
   * @returns {MetabrowserChangeLine}
   */
  function changeLine(change, formatCount) {
    /** @param {number | null} count */
    const written = (count) => (count === null ? "?" : formatCount(count));
    /** @type {MetabrowserCountParts} */
    const statusParts = change.statuses.flatMap((entry, at) => [
      ...(at === 0 ? [] : [{ punctuation: "," }, " "]),
      { status: entry.status, letter: entry.letter, count: written(entry.count) },
    ]);
    const statuses = countText(statusParts);
    const added = written(change.additions);
    const deleted = written(change.deletions);
    const additions = `+${added}`;
    const deletions = `${MINUS}${deleted}`;
    const shownTotals = /** @type {const} */ (["additions", "deletions"]).filter(
      (side) => change[side] !== 0,
    );
    const shown = { additions, deletions };
    const totals = shownTotals.map((side) => shown[side]).join(" ") || NO_LINES;
    const text = statuses === "" ? totals : `${statuses} · ${totals}`;
    const lines =
      change.additions === null && change.deletions === null
        ? "line counts unknown"
        : shownTotals
            .map(
              (side, at) =>
                `${written(change[side])}${at ? "" : change[side] === 1 ? " line" : " lines"} ${side === "additions" ? "added" : "deleted"}`,
            )
            .join(", ") || "no lines changed";
    const words = change.statuses
      .map((entry) => `${written(entry.count)} ${entry.word}`)
      .join(", ");
    const label = words === "" ? lines : `${words}; ${lines}`;
    return { statusParts, additions, deletions, shownTotals, text, label };
  }

  /**
   * One `span.change-line`: its statuses and the dot after them as one item, so a wrap
   * breaks after the dot, then its line totals. *options.spoken* is said in the dot's place.
   * @param {MetabrowserChangeLine} line
   * @param {MetabrowserChangeLineOptions} [options]
   * @returns {Paint}
   */
  function changeLinePaint(line, options = {}) {
    /** @type {Paint[]} */
    const children = [];
    if (line.statusParts.length > 0) {
      children.push({
        className: CHANGE_LINE_GROUP_CLASS,
        children: [
          {
            className: CHANGE_LINE_STATUSES_CLASS,
            children: line.statusParts.flatMap(countPartPaints),
          },
          ...countPartPaints(
            options.spoken === undefined
              ? { separator: "·" }
              : { separator: "·", spoken: options.spoken },
          ),
        ],
      });
    }
    children.push({
      className: CHANGE_LINE_STATS_CLASS,
      children: line.shownTotals.length
        ? line.shownTotals.map((side) => ({
            className: side === "additions" ? "diff-stat-add" : "diff-stat-del",
            text: line[side],
          }))
        : [{ className: CHANGE_LINE_NONE_CLASS, text: NO_LINES }],
    });
    return { className: CHANGE_LINE_CLASS, children };
  }

  /**
   * @param {Document} doc
   * @param {MetabrowserChangeLine} line
   * @param {MetabrowserChangeLineOptions} [options]
   * @returns {Array<Node | string>}
   */
  function changeLineNodes(doc, line, options) {
    return [paintNode(doc, changeLinePaint(line, options))];
  }

  /**
   * @param {MetabrowserChangeLine} line
   * @param {MetabrowserChangeLineOptions} [options]
   * @returns {string}
   */
  function changeLineHtml(line, options) {
    return paintHtml(changeLinePaint(line, options));
  }

  /**
   * @param {{files: number | null, additions: number | null, deletions: number | null, exact: boolean}} totals
   * @param {MetabrowserChangeLineInput["statuses"]} entries
   * @param {(count: number) => string} formatCount
   * @returns {MetabrowserChangedFilesSummary}
   */
  function changeSummary(totals, entries, formatCount) {
    /** @type {MetabrowserCountParts} */
    const filesParts = [
      { number: totals.files === null ? "?" : formatCount(totals.files) },
      ` ${totals.files === 1 ? "file" : "files"} changed`,
    ];
    const line = changeLine(
      { statuses: entries, additions: totals.additions, deletions: totals.deletions },
      formatCount,
    );
    const files = countText(filesParts);
    const estimated = !totals.exact;
    const text = `${files} · ${line.text}${estimated ? " (estimated)" : ""}`;
    const label = `${files}${entries.length === 0 ? ";" : ":"} ${line.label}${estimated ? ", estimated" : ""}`;
    return { filesParts, line, estimated, text, label };
  }

  /**
   * Split a URL, filesystem path, or slashed ref into wrap-friendly segments for `<wbr>`
   * insertion (docs/design-system.md, "URLs in Menus and Narrow Surfaces").
   * Breaks cleanly after `/` or `\` (keeping consecutive slashes such as `://` together
   * and never orphaning a leading or trailing slash) and before `?`, `&`, or `#`, while
   * preserving exact characters when concatenated (`breakableUrlParts(text).join("") === text`).
   *
   * @param {string} text
   * @returns {string[]}
   */
  function breakableUrlParts(text) {
    const raw = String(text ?? "");
    if (!raw) {
      return [];
    }
    /** @type {string[]} */
    const parts = [];
    let start = 0;
    let seenNonSlash = false;
    for (let i = 0; i < raw.length; i += 1) {
      const ch = raw[i];
      if ((ch === "?" || ch === "&" || ch === "#") && i > start && i + 1 < raw.length) {
        parts.push(raw.slice(start, i));
        start = i;
        seenNonSlash = true;
        continue;
      }
      if (ch === "/" || ch === "\\") {
        const next = raw[i + 1];
        if (!seenNonSlash || next === "/" || next === "\\" || i + 1 >= raw.length) {
          continue;
        }
        parts.push(raw.slice(start, i + 1));
        start = i + 1;
        continue;
      }
      seenNonSlash = true;
    }
    if (start < raw.length) {
      parts.push(raw.slice(start));
    }
    return parts;
  }

  /**
   * A URL, path, or slashed ref as nodes with zero-width `<wbr>` wrap opportunities so
   * narrow menus and popovers break cleanly at natural URL delimiters while preserving
   * exact `textContent` and clipboard copy text.
   *
   * @param {Document} doc
   * @param {string} text
   * @returns {Array<Node | string>}
   */
  function breakableUrlNodes(doc, text) {
    const parts = breakableUrlParts(text);
    if (parts.length <= 1) {
      return parts;
    }
    /** @type {Array<Node | string>} */
    const nodes = [];
    for (let i = 0; i < parts.length; i += 1) {
      if (i > 0) {
        nodes.push(doc.createElement("wbr"));
      }
      nodes.push(parts[i]);
    }
    return nodes;
  }

  /**
   * `breakableUrlNodes` as escaped HTML with `<wbr>` between segments.
   *
   * @param {string} text
   * @returns {string}
   */
  function breakableUrlHtml(text) {
    const parts = breakableUrlParts(text);
    if (parts.length === 0) {
      return "";
    }
    return parts.map(escaped).join("<wbr>");
  }

  /**
   * Populate *element* with *text* and clean `<wbr>` break opportunities for URLs, paths,
   * and slashed refs. Preserves exact `textContent` with zero added characters.
   *
   * @param {Element} element
   * @param {string} text
   * @param {Document} [doc]
   */
  function setBreakableUrlContent(element, text, doc) {
    const owner = doc || element.ownerDocument;
    element.replaceChildren(...breakableUrlNodes(owner, text));
  }

  window.MetabrowserFormatters = Object.freeze({
    age,
    ageLabel,
    ageLabelHtml,
    ageParts,
    setAgeContent,
    breakableUrlHtml,
    breakableUrlNodes,
    breakableUrlParts,
    setBreakableUrlContent,
    changeLine,
    changeLineHtml,
    changeLineNodes,
    changeSummary,
    countClass,
    countPartsHtml,
    countPartsNodes,
    formatBytes,
    formatFileCount,
    formatInteger,
    shortCommit,
    sizeClass,
    titleHtml,
    titleNodes,
    titlePrefix,
  });
})();
