// A file's and a folder's view header (docs/design-system.md, "View Headers"): the rows
// renderFile in app.js draws above a view, and the folder line its live refresh rewrites.
//
// On demand, as the `view-header` bundle in server.py, not a startup script: a header is
// drawn only once loadViewComposition in app.js has fetched this beside the compositor
// and the SDK's view helpers, so a folder's first tree never waits for it. The builders
// work through the shell's own helpers, which app.js passes to `create`, so a size, a
// count, an age, and an icon here are the tree rows' own.

(() => {
  if (window.MetabrowserViewHeader) {
    return;
  }

  // Every label a run's status badge shows, Running, Live, Done, Failed, and Run ended,
  // each a badge's box of no height beside the badge in its slot: the slot is the widest
  // label's width, so a label that changes in place moves nothing (styles.css,
  // `.file-header-badge-slot`). flagRunEndedBadge in app.js changes the label.
  const RUN_STATUS_SIZERS = ["Running", "Live", "Done", "Failed", "Run ended"]
    .map(
      (label) =>
        `<span class="file-header-badge file-header-badge-sizer" aria-hidden="true">${label}</span>`,
    )
    .join("");

  /**
   * The view header's builders over the shell's helpers.
   * @param {MetabrowserViewHeaderShell} shell
   * @returns {Readonly<MetabrowserViewHeaderBuilders>}
   */
  function create(shell) {
    const {
      esc,
      servedRoot,
      servedRootName,
      ownedControlAttr,
      mirrorHeading,
      getFileIcon,
      getLogicalName,
      sizeHtml,
      countHtml,
      formatAge,
      activeFiles,
    } = shell;

    /**
     * A view header's eyebrow address: the served root's whole address, one crumb to the
     * root, then a crumb per folder above the item, whose name is the title, each crumb
     * followed by a separator that is text; at the root, the directory that holds it,
     * dimmed. The folders above the served root are not open, so the address is the root's
     * one crumb rather than a crumb each. A crumb's tip is its own text, shown only while it
     * is cut short (`tipAddsInformation` in app.js).
     * @param {string} path served-root-relative path; "" is the root itself
     */
    function headerEyebrowAddressHtml(path) {
      const root = servedRoot();
      const segments = path ? path.split("/") : [];
      // <bdi> isolates the path from the start-truncation direction of .file-header-root
      // and .folder-crumb-root.
      if (segments.length === 0) {
        const parent = esc(servedRootParent(root));
        return (
          (parent ? `<span class="file-header-root"><bdi>${parent}</bdi></span>` : "") +
          mirrorHeading("note")
        );
      }
      const separator = '<span class="folder-crumb-sep">/</span>';
      const address = esc(root);
      let html = `<button type="button" class="folder-crumb folder-crumb-root" data-nav-dir=""${ownedControlAttr()} data-tip-text="${address}"><bdi>${address}</bdi></button>${separator}`;
      let walked = "";
      for (let i = 0; i < segments.length - 1; i++) {
        walked = walked ? `${walked}/${segments[i]}` : segments[i];
        const name = esc(window.MetabrowserNavigationRoute.displayPath(segments[i]));
        html += `<button type="button" class="folder-crumb" data-nav-dir="${esc(walked)}"${ownedControlAttr()} data-tip-text="${name}">${name}</button>${separator}`;
      }
      return html + mirrorHeading("note");
    }

    /**
     * The directory holding the served root, "~/a" for "~/a/b"; none for a mirror's name.
     * @param {string} root
     */
    function servedRootParent(root) {
      const trimmed = root.replace(/\/+$/, "");
      const cut = trimmed.lastIndexOf("/");
      return cut > 0 ? trimmed.slice(0, cut) : cut === 0 ? "/" : "";
    }

    /**
     * A view header's title: the item's name, or the served root's, as a link card names
     * the root (`rootName` in static/link-previews.js), or `/` where it has none.
     * @param {string} path
     */
    function viewHeaderName(path) {
      if (path) {
        const segments = path.split("/");
        return window.MetabrowserNavigationRoute.displayPath(segments[segments.length - 1]);
      }
      return servedRootName() || "/";
    }

    /** The eyebrow's Up: the item's folder, or disabled in place at the root. @param {string} path */
    function viewHeaderUpHtml(path) {
      const segments = path ? path.split("/") : [];
      const parent = segments.slice(0, -1).join("/");
      const label = parent
        ? `${window.MetabrowserNavigationRoute.displayPath(segments[segments.length - 2])}/`
        : "/";
      const attrs = path
        ? `data-tip-text="Open ${esc(label)}" aria-label="Open parent folder ${esc(label)}" data-nav-dir="${esc(parent)}"${ownedControlAttr()}`
        : 'data-tip-text="No parent folder" aria-label="No parent folder" disabled';
      return `<button type="button" class="icon-btn folder-up" ${attrs}><span class="parent-nav-arrow" aria-hidden="true">↑</span></button>`;
    }

    /**
     * A metadata line's items, each after a muted dot but the first and one box with it, so
     * a line too wide for its row wraps both whole (`.view-header-line`); an empty item is
     * left out.
     * @param {string[]} items
     */
    function viewHeaderItemsHtml(items) {
      return items
        .filter(Boolean)
        .map(
          (item, index) =>
            '<span class="view-header-item">' +
            (index === 0
              ? ""
              : '<span class="summary-punctuation view-header-sep" aria-hidden="true">·</span>') +
            item +
            "</span>",
        )
        .join("");
    }

    /**
     * One view header (docs/design-system.md, "View Headers"): the eyebrow, which an empty
     * one leaves out; and the heading row: the icon, the title, its button's slot, and the
     * metadata line. The name is whole, never cut, so it has no tooltip: a name too long for
     * the row wraps, and what follows it with it. On a page whose repository is on
     * github.com the slot is marked `data-counterpart`, so it holds its width for the View
     * on GitHub button the shell then asks for (`mountCounterpart`, plugin-sdk-views.js).
     * @param {MetabrowserViewHeaderParts} parts
     */
    function viewHeaderHtml(parts) {
      const counterpart = window.METABROWSER_REPOSITORY_CONTEXT ? " data-counterpart" : "";
      const standing = parts.hasStanding
        ? `<div class="view-header-standing page-header-line" data-repo-standing>${parts.standingHtml ?? ""}</div>`
        : "";
      const description = parts.hasStanding
        ? `<div class="view-header-description" data-repo-description${parts.descriptionHidden === false ? "" : " hidden"}>${parts.descriptionHtml ?? ""}</div>`
        : "";
      const homepage = parts.hasStanding
        ? `<div class="view-header-homepage" data-repo-homepage${parts.homepageHidden === false ? "" : " hidden"}>${parts.homepageHtml ?? ""}</div>`
        : "";
      const iconId = parts.iconId ? ` data-page-icon="${esc(parts.iconId)}"` : "";
      return (
        `<div class="file-header view-header${parts.className ? ` ${parts.className}` : ""}" data-path="${esc(parts.path)}" data-kbd-badge-anchor>` +
        `<div class="view-header-eyebrow">${parts.eyebrow}</div>` +
        '<div class="view-header-heading">' +
        `<span class="view-header-icon file-identity-icon${parts.iconClass ? ` ${parts.iconClass}` : ""}"${parts.iconStyle ? ` style="${esc(parts.iconStyle)}"` : ""}${iconId} aria-hidden="true">${parts.iconHtml}</span>` +
        '<div class="view-header-title-group">' +
        `<h1 class="view-header-title page-heading">${esc(parts.title)}</h1>` +
        `<span class="view-header-end"${counterpart}></span>` +
        `<div class="view-header-line page-header-line">${parts.line}</div>` +
        "</div>" +
        "</div>" +
        standing +
        description +
        homepage +
        "</div>"
      );
    }

    /** A file's or a folder's eyebrow: Up, then the address of the item's folder. @param {string} path */
    function viewHeaderEyebrowHtml(path) {
      return (
        viewHeaderUpHtml(path) +
        `<span class="file-header-path folder-breadcrumb">${headerEyebrowAddressHtml(path)}</span>`
      );
    }

    /**
     * The glyph a folder's header leads with: for the root, the kind mark the navigation's
     * heading already holds (the server wrote it, `.header-root-kind`), so the root is drawn
     * as the kind of root it is wherever its name is, and for any other folder the ordinary
     * folder's. A page with no such mark draws the ordinary folder.
     * @param {string} path served-root-relative path; "" is the root itself
     */
    function folderGlyphHtml(path) {
      const ordinary = window.MetabrowserIcons?.folder || "";
      if (path !== "" || typeof document === "undefined") {
        return ordinary;
      }
      return document.querySelector("#header-root-kind > svg")?.outerHTML ?? ordinary;
    }

    /**
     * A folder's view header: eyebrow, folder icon and name, and its aggregate line.
     * @param {Parameters<MetabrowserViewHeaderBuilders["renderFolderHeader"]>[0]} data the folder's envelope
     */
    function renderFolderHeader(data) {
      const path = typeof data.path === "string" ? data.path : "";
      const dir = data.dir && typeof data.dir === "object" ? data.dir : null;
      const hasStanding = path === "" && isGithubRepoRoot(window.METABROWSER_REPOSITORY_CONTEXT);
      let standingHtml = "";
      let descriptionHtml = "";
      let descriptionHidden = true;
      let homepageHtml = "";
      let homepageHidden = true;
      if (hasStanding) {
        const cachedRepo = window.metabrowser?.objects?.get({ type: "repository", id: "root" });
        if (cachedRepo) {
          const desc = describeRepoStanding(cachedRepo, window.METABROWSER_REPOSITORY_CONTEXT, {
            formatInteger: window.metabrowser?.formatInteger,
          });
          standingHtml = renderRepoStandingHtml(desc, {
            pulseGlyph: window.metabrowser?.pulseGlyph,
            ageLabelHtml: window.metabrowser?.ageLabelHtml,
            countPartsHtml: window.MetabrowserFormatters?.countPartsHtml,
          });
          if (desc.mode === "ready" && (desc.description || desc.topics.length > 0)) {
            descriptionHtml = renderRepoDescriptionHtml(desc, {
              formatInteger: window.metabrowser?.formatInteger,
            });
            descriptionHidden = false;
          }
          if (desc.mode === "ready" && desc.homepage) {
            homepageHtml = renderRepoHomepageHtml(desc, {
              pulseGlyph: window.metabrowser?.pulseGlyph,
            });
            homepageHidden = false;
          }
        }
      }
      return viewHeaderHtml({
        className: "folder-header",
        path: path,
        eyebrow: viewHeaderEyebrowHtml(path),
        iconHtml: folderGlyphHtml(path),
        title: viewHeaderName(path),
        line: `<span class="folder-header-summary">${dir ? folderHeaderSummaryHtml(dir) : ""}</span>`,
        hasStanding,
        standingHtml,
        descriptionHtml,
        descriptionHidden,
        homepageHtml,
        homepageHidden,
      });
    }

    /**
     * Metadata line for a file's view header. Split out so incremental Load more
     * appends can refresh newly discovered `size_uncompressed` in place on EOF.
     * @param {MetabrowserViewHeaderFile} data the file's envelope
     */
    function renderFileHeaderLine(data) {
      const path = data.path || "";
      const name = viewHeaderName(path);
      const containerData =
        /** @type {MetabrowserViewHeaderFile & { container?: string, container_inner?: string }} */ (
          data
        );
      const isContainerChild =
        typeof containerData.container_inner === "string" &&
        containerData.container_inner.length > 0;
      const showSize = !(isContainerChild && !(typeof data.size === "number" && data.size > 0));
      const uncompressedHtml =
        showSize &&
        data.compressed &&
        typeof data.size_uncompressed === "number" &&
        Number.isFinite(data.size_uncompressed)
          ? `<span class="file-header-uncompressed" data-tip-text="Decompressed size">${sizeHtml(data.size_uncompressed, "file-header-size")} uncompressed</span>`
          : "";
      const rawDownloadPath =
        data.compressed && path && !isContainerChild
          ? `/raw?path=${encodeURIComponent(path)}&raw=1&download=1`
          : "";
      const rawDownloadHref = rawDownloadPath
        ? (window.MetabrowserSourceRoutes?.rawHref(rawDownloadPath) ?? rawDownloadPath)
        : "";
      const rawDownloadHtml = rawDownloadHref
        ? `<a class="file-header-raw-download" href="${esc(rawDownloadHref)}" download="${esc(name)}" data-tip-text="Download unmodified on-disk compressed file">Raw</a>`
        : "";
      return (
        renderBadges(data) +
        viewHeaderItemsHtml([
          showSize ? sizeHtml(data.size, "file-header-size") : "",
          uncompressedHtml,
          viewHeaderAgeHtml(data.mtime),
          rawDownloadHtml,
        ])
      );
    }

    /**
     * A file's view header: eyebrow, the tree row's icon and its name, and its line.
     * @param {MetabrowserViewHeaderFile} data the file's envelope
     */
    function renderFileHeader(data) {
      const path = data.path || "";
      const name = viewHeaderName(path);
      const containerData =
        /** @type {MetabrowserViewHeaderFile & { container?: string, container_inner?: string }} */ (
          data
        );
      const isContainerChild =
        typeof containerData.container_inner === "string" &&
        containerData.container_inner.length > 0;
      const isTableChild = isContainerChild && data.kind === "sqlite";
      // Keyed off the logical name, as a tree row's icon is; container-child tables use the
      // shared table/grid icon in their parent container's file-type color.
      const logicalName = getLogicalName({
        name: name,
        compressed: data.compressed,
        compression: data.compression,
      });
      const baseIcon = getFileIcon(logicalName);
      const parentIcon =
        isTableChild && typeof containerData.container === "string" && containerData.container
          ? getFileIcon(containerData.container)
          : null;
      const iconHtml = isTableChild ? window.MetabrowserIcons?.grid || baseIcon.svg : baseIcon.svg;
      const iconClass = isTableChild ? (parentIcon?.cls ?? "") : baseIcon.cls;
      const iconStyle = isTableChild ? (parentIcon?.style ?? "") : baseIcon.style;
      const family = window.MetabrowserFileTypes?.familyFor?.(logicalName);
      const iconId = isTableChild
        ? "grid"
        : (family ? window.MetabrowserFileTypeTaxonomy?.iconForFamily?.(family) : null) || "file";
      return viewHeaderHtml({
        path: path,
        // Copy path at the eyebrow's end, so the title keeps the heading row's width.
        eyebrow:
          viewHeaderEyebrowHtml(path) +
          `<button class="icon-btn icon-btn-reveal file-header-copy" type="button" data-mb-copy="text" data-mb-copy-text="${esc(window.MetabrowserNavigationRoute.displayPath(path))}"${ownedControlAttr()} data-mb-copy-label="Copy path" data-tip-text="Copy path" aria-label="Copy path">` +
          (window.MetabrowserIcons?.copy || "") +
          "</button>",
        iconHtml,
        iconId,
        iconClass,
        iconStyle,
        title: name,
        line: renderFileHeaderLine(data),
      });
    }

    /**
     * A line's age, "11m ago": a skeleton while pending, nothing where there is no time.
     * @param {number | null | undefined} mtime epoch seconds
     */
    function viewHeaderAgeHtml(mtime) {
      if (mtime === undefined) {
        return "";
      }
      const age = formatAge(mtime, { style: "relative" });
      return age ? `<span class="view-header-age">${age}</span>` : "";
    }

    /**
     * Aggregate items of the folder header's line. Split out so the live refresher in
     * app.js can patch them in place when the inventory changes.
     * @param {MetabrowserViewHeaderFolderTotals} dirInfo the folder envelope's `dir`
     */
    function folderHeaderSummaryHtml(dirInfo) {
      // A still-finalizing directory reports null aggregates; sizeHtml,
      // countHtml, and formatAge(null) all render the tally-pending
      // skeleton the tree rows use, so the header paints with shape
      // instead of blanks until the live refresher patches it.
      // Omitted aggregates are not pending: a Git tree envelope has no dir.
      // Nor are a folder's the inventory leaves out: they will never arrive.
      if (dirInfo.not_indexed) {
        return "";
      }
      // The age is last, so its label changing width moves nothing.
      return viewHeaderItemsHtml([
        sizeHtml(dirInfo.total_size, "file-header-size"),
        countHtml(dirInfo.total_files, "folder-header-count"),
        viewHeaderAgeHtml(dirInfo.mtime),
      ]);
    }

    /**
     * A file's badges, from its kind (data-driven).
     * @param {MetabrowserViewHeaderFile} data the file's envelope
     */
    function renderBadges(data) {
      let badges = "";
      // Compression status — surfaced first so it's adjacent to the path.
      // Mirrors the .compression-badge overlay on the tree icon, with
      // text rather than a glyph since file-header badges are larger.
      if (data?.compressed) {
        const codecs = window.METABROWSER_SETTINGS?.COMPRESSION_CODECS;
        const codecInfo =
          data.compression && codecs && Object.hasOwn(codecs, data.compression)
            ? codecs[data.compression]
            : null;
        const label =
          codecInfo?.label ||
          (data.compression
            ? data.compression.charAt(0).toUpperCase() + data.compression.slice(1)
            : "Compressed");
        badges +=
          '<span class="file-header-badge badge-compressed" data-tip-text="On-disk file is ' +
          esc(label.toLowerCase()) +
          '-compressed">' +
          esc(label) +
          "</span>";
      }
      if (data.summary?.adapter && data.summary.adapter !== "unknown") {
        const adapterLabel = String(data.summary.adapter)
          .replace(/[-_]+/g, " ")
          .replace(/\b\w/g, (letter) => letter.toUpperCase());
        badges += `<span class="file-header-badge badge-adapter">${esc(adapterLabel)}</span>`;
      }
      // Status badge for JSONL kinds. It changes its label in place, Running to Live and Live
      // to Run ended, so it sits in a slot as wide as the widest label from first paint.
      // Deferred `agent-log` envelopes omit parsed event status (the Session view shows it).
      if (data.type === "jsonl" && data.summary && !data.jsonl_deferred) {
        const statusSummary = data.summary;
        const statusBadge = statusSummary.is_done
          ? statusSummary.is_error
            ? '<span class="file-header-badge badge-failed">Failed</span>'
            : '<span class="file-header-badge badge-completed">Done</span>'
          : activeFiles.has(data.path)
            ? '<span class="file-header-badge badge-live">Live</span>'
            : '<span class="file-header-badge badge-running">Running</span>';
        badges += `<span class="file-header-badge-slot">${statusBadge}${RUN_STATUS_SIZERS}</span>`;
      }
      // Frontmatter parse error — surfaced as a red warning badge with the
      // YAML parser's message in the tooltip. /api/file populates this on
      // .md files where the leading --- ... --- block is present but
      // unparsable; absent frontmatter does NOT trigger this. The warning
      // hides a producer bug (e.g. tab characters, unmatched quotes); the
      // file still renders because classification falls back to generic
      // markdown, but the operator now sees that the frontmatter was
      // ignored rather than silently using an unparsable value.
      if (data.frontmatter_error) {
        badges +=
          '<span class="file-header-badge badge-frontmatter-error" data-tip-text="' +
          esc(data.frontmatter_error) +
          '">Frontmatter error</span>';
      }
      return badges;
    }

    return Object.freeze({
      folderHeaderSummaryHtml,
      renderBadges,
      renderFileHeader,
      renderFileHeaderLine,
      renderFolderHeader,
      viewHeaderAgeHtml,
      viewHeaderEyebrowHtml,
      viewHeaderHtml,
      viewHeaderItemsHtml,
      viewHeaderName,
      viewHeaderUpHtml,
    });
  }

  /**
   * Delegated click handler for frame-0 synchronous `.view-header-standing` HTML links
   * (`renderRepoStandingHtml`) so clicking the license link navigates cleanly in-app even
   * before `mountRepoStanding` repaints live DOM nodes.
   *
   * @param {Event} event
   */
  function onStandingLinkClick(event) {
    const mouse = /** @type {MouseEvent} */ (event);
    if (
      mouse.defaultPrevented ||
      mouse.button !== 0 ||
      mouse.metaKey ||
      mouse.ctrlKey ||
      mouse.shiftKey ||
      mouse.altKey
    ) {
      return;
    }
    const rawTarget = mouse.target;
    const origin =
      rawTarget && typeof (/** @type {Element} */ (rawTarget).closest) === "function"
        ? /** @type {Element} */ (rawTarget)
        : rawTarget && "parentElement" in rawTarget
          ? /** @type {Element | null} */ (rawTarget.parentElement)
          : null;
    const link = origin?.closest?.(
      ".view-header-standing[data-repo-standing] a.view-header-standing-link",
    );
    if (!link) {
      return;
    }
    const nav = window.metabrowser?.navigation;
    if (typeof nav?.open !== "function") {
      return;
    }
    const licensePath = link.getAttribute("data-standing-license-path");
    if (licensePath) {
      mouse.preventDefault();
      void nav.open({ path: decodeURIComponent(licensePath) });
    }
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener("click", onStandingLinkClick);
  }

  /** @param {string} value */
  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  /**
   * Whether *repoContext* names the root of a GitHub repository (not a served subfolder).
   *
   * @param {Window["METABROWSER_REPOSITORY_CONTEXT"]} [repoContext]
   * @returns {boolean}
   */
  function isGithubRepoRoot(repoContext) {
    const ctx = repoContext !== undefined ? repoContext : window.METABROWSER_REPOSITORY_CONTEXT;
    if (!ctx || typeof ctx !== "object") {
      return false;
    }
    const prefix = typeof ctx.served_prefix === "string" ? ctx.served_prefix : "";
    return (
      prefix === "" &&
      typeof ctx.owner === "string" &&
      ctx.owner.length > 0 &&
      typeof ctx.name === "string" &&
      ctx.name.length > 0
    );
  }

  /**
   * Keep only absolute `http:` or `https:` URLs; reject scripts, data URIs, and control bytes.
   *
   * @param {unknown} raw
   * @returns {string | null}
   */
  function safeHttpUrl(raw) {
    if (typeof raw !== "string") {
      return null;
    }
    const trimmed = raw.trim();
    if (!trimmed || /\p{Cc}/u.test(trimmed)) {
      return null;
    }
    try {
      const parsed = new URL(trimmed);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        return null;
      }
      return parsed.href;
    } catch {
      return null;
    }
  }

  /**
   * Short display label for a repository homepage URL (`example.com/demo`).
   *
   * @param {string} url
   * @returns {string}
   */
  function formatHomepageLabel(url) {
    try {
      const parsed = new URL(url);
      const path = parsed.pathname === "/" ? "" : parsed.pathname.replace(/\/+$/, "");
      return `${parsed.host}${path}`;
    } catch {
      return url;
    }
  }

  // Cap visible topic tags beside the repository description in `.view-header-description`
  // so repositories with up to 20 GitHub topics never crowd out the header; overflow topics
  // fold into a `+{N} more` chip with the full list in its tooltip (`mb-duym`).
  const VIEW_HEADER_MAX_TOPICS = 6;

  /**
   * Default integer grouping when `mb.formatInteger` is not supplied (browserless tests).
   *
   * @param {number} value
   * @returns {string}
   */
  function fallbackFormatInteger(value) {
    const n = Math.trunc(Number.isFinite(value) ? value : 0);
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  /**
   * Format a non-negative integer compactly (`42`, `1.2k`, `12.4k`, `1.3M`) using the SDK's
   * integer formatter for values under 1,000 and clean one-decimal suffixes above.
   *
   * @param {number} value
   * @param {(n: number) => string} [formatInteger]
   * @returns {string}
   */
  function formatCompactCount(value, formatInteger) {
    const fmt =
      formatInteger ?? window.MetabrowserFormatters?.formatInteger ?? fallbackFormatInteger;
    const n = Math.max(0, Math.trunc(Number.isFinite(value) ? value : 0));
    if (n < 1000) {
      return fmt(n);
    }
    if (n < 1_000_000) {
      const scaled = Math.round(n / 100) / 10;
      if (scaled >= 1000) {
        return "1M";
      }
      const text = scaled % 1 === 0 ? String(Math.trunc(scaled)) : scaled.toFixed(1);
      return `${text}k`;
    }
    const millions = Math.round(n / 100_000) / 10;
    const text = millions % 1 === 0 ? String(Math.trunc(millions)) : millions.toFixed(1);
    return `${text}M`;
  }

  /** @param {string} path */
  function encodeRepoPath(path) {
    return path
      .split("/")
      .map((segment) => encodeURIComponent(segment))
      .join("/");
  }

  /**
   * Pure description of the root `.view-header-standing` line (`RP-3 = A`) from either a
   * `GET /api/plugin/github/repo-metadata` envelope or a canonical `mb.objects` repository
   * record. Never invents zero counts when standing is absent or signed out.
   *
   * @param {unknown} snapshot
   * @param {Window["METABROWSER_REPOSITORY_CONTEXT"]} [repoContext]
   * @param {{
   *   formatInteger?: (n: number) => string,
   *   licensePath?: string | null,
   *   nowMs?: number,
   *   inFlight?: boolean,
   * }} [options] `inFlight` says the standing's request or job is running
   *   (`mb.refreshWork`), the only time a missing standing paints its skeleton
   * @returns {MetabrowserRepoStandingDescription}
   */
  function describeRepoStanding(snapshot, repoContext, options = {}) {
    const fmt =
      options.formatInteger ?? window.MetabrowserFormatters?.formatInteger ?? fallbackFormatInteger;
    const env =
      snapshot && typeof snapshot === "object"
        ? /** @type {Record<string, unknown>} */ (snapshot)
        : null;
    /** @type {Record<string, unknown> | null} */
    let standing = null;
    if (env) {
      if (env.standing && typeof env.standing === "object") {
        standing = /** @type {Record<string, unknown>} */ (env.standing);
      } else if (env.repository && typeof env.repository === "object") {
        const repoObj = /** @type {Record<string, unknown>} */ (env.repository);
        if (repoObj.standing && typeof repoObj.standing === "object") {
          standing = /** @type {Record<string, unknown>} */ (repoObj.standing);
        }
      }
    }

    const githubRoot = isGithubRepoRoot(repoContext);
    if (!githubRoot && standing === null) {
      return Object.freeze({
        visible: false,
        mode: "hidden",
        badges: Object.freeze([]),
        forkParent: null,
        counters: Object.freeze([]),
        license: null,
        description: null,
        topics: Object.freeze([]),
        homepage: null,
      });
    }

    if (standing === null) {
      const state = typeof env?.state === "string" ? env.state : "";
      if (state === "not_github") {
        return Object.freeze({
          visible: false,
          mode: "hidden",
          badges: Object.freeze([]),
          forkParent: null,
          counters: Object.freeze([]),
          license: null,
          description: null,
          topics: Object.freeze([]),
          homepage: null,
        });
      }
      // Only work in flight earns the skeleton: a hold, a failure, a signed-out reader, and
      // a standing never read all paint nothing.
      return Object.freeze({
        visible: true,
        mode: options.inFlight === true ? "pending" : "quiet",
        badges: Object.freeze([]),
        forkParent: null,
        counters: Object.freeze([]),
        license: null,
        description: null,
        topics: Object.freeze([]),
        homepage: null,
      });
    }

    /** @type {MetabrowserRepoStandingBadge[]} */
    const badges = [];
    const vis = typeof standing.visibility === "string" ? standing.visibility.toLowerCase() : "";
    if (vis === "public" || vis === "private" || vis === "internal") {
      badges.push(
        Object.freeze({
          kind: "visibility",
          label: vis.charAt(0).toUpperCase() + vis.slice(1),
          tone: "muted",
        }),
      );
    } else if (typeof standing.is_private === "boolean") {
      badges.push(
        Object.freeze({
          kind: "visibility",
          label: standing.is_private ? "Private" : "Public",
          tone: "muted",
        }),
      );
    }
    if (standing.is_archived === true) {
      badges.push(Object.freeze({ kind: "archived", label: "Archived", tone: "warning" }));
    }
    if (standing.is_template === true) {
      badges.push(Object.freeze({ kind: "template", label: "Template", tone: "muted" }));
    }

    let forkParent = null;
    if (standing.is_fork === true && standing.parent && typeof standing.parent === "object") {
      const parentObj = /** @type {Record<string, unknown>} */ (standing.parent);
      const name = typeof parentObj.name === "string" ? parentObj.name.trim() : "";
      if (name) {
        forkParent = Object.freeze({ name, url: safeHttpUrl(parentObj.url) });
      }
    }

    /** @type {MetabrowserRepoStandingCounter[]} */
    const counters = [];
    /** @type {readonly [ "stars" | "forks" | "watchers", "star" | "gitFork" | "eye", string, string ][]} */
    const counterSpecs = [
      ["stars", "star", "star", "stars"],
      ["forks", "gitFork", "fork", "forks"],
      ["watchers", "eye", "watcher", "watchers"],
    ];
    for (const [key, icon, singular, plural] of counterSpecs) {
      const rawCount = standing[key];
      if (typeof rawCount === "number" && Number.isFinite(rawCount) && rawCount >= 0) {
        const count = Math.trunc(rawCount);
        const label = count === 1 ? singular : plural;
        const exact = fmt(count);
        const display = formatCompactCount(count, fmt);
        counters.push(
          Object.freeze({
            key,
            icon,
            label,
            count,
            display,
            exact,
            tooltip: count >= 1000 ? `${exact} ${label}` : null,
          }),
        );
      }
    }

    let license = null;
    if (standing.license && typeof standing.license === "object") {
      const licObj = /** @type {Record<string, unknown>} */ (standing.license);
      const rawSpdx = typeof licObj.spdx_id === "string" ? licObj.spdx_id.trim() : "";
      const spdxId = rawSpdx && rawSpdx.toUpperCase() !== "NOASSERTION" ? rawSpdx : null;
      const licName = typeof licObj.name === "string" ? licObj.name.trim() : "";
      const label = spdxId ?? licName;
      if (label) {
        const licensePath =
          typeof options.licensePath === "string" && options.licensePath.trim()
            ? options.licensePath.trim()
            : null;
        const href = licensePath ? `/view/${encodeRepoPath(licensePath)}` : null;
        license = Object.freeze({
          label,
          spdxId,
          href,
          tooltip: licName && licName !== label ? licName : null,
        });
      }
    }

    const description =
      typeof standing.description === "string" && standing.description.trim()
        ? standing.description.trim()
        : null;
    const topics = Array.isArray(standing.topics)
      ? Object.freeze(
          standing.topics
            .filter((t) => typeof t === "string" && t.trim().length > 0)
            .map((t) => t.trim())
            .slice(0, 20),
        )
      : Object.freeze([]);
    const homepageUrl = safeHttpUrl(standing.homepage_url);
    const homepage = homepageUrl
      ? Object.freeze({ url: homepageUrl, label: formatHomepageLabel(homepageUrl) })
      : null;

    return Object.freeze({
      visible: true,
      mode: "ready",
      badges: Object.freeze(badges),
      forkParent,
      counters: Object.freeze(counters),
      license,
      description,
      topics,
      homepage,
    });
  }

  /**
   * Render the repository description and any GitHub topic tags beside it for synchronous
   * frame-0 paint when `mb.objects` already holds cached standing (`mb-jwe0`, `mb-duym`).
   *
   * @param {MetabrowserRepoStandingDescription} desc
   * @param {{ formatInteger?: (n: number) => string }} [helpers]
   * @returns {string}
   */
  function renderRepoDescriptionHtml(desc, helpers = {}) {
    if (desc.mode !== "ready" || (!desc.description && desc.topics.length === 0)) {
      return "";
    }
    const fmt =
      helpers.formatInteger ?? window.MetabrowserFormatters?.formatInteger ?? fallbackFormatInteger;
    /** @type {string[]} */
    const chunks = [];
    if (desc.description) {
      chunks.push(
        `<span class="view-header-description-text" data-tip-text="${escapeHtml(desc.description)}">${escapeHtml(desc.description)}</span>`,
      );
    }
    if (desc.topics.length > 0) {
      const visible = desc.topics.slice(0, VIEW_HEADER_MAX_TOPICS);
      const hidden = desc.topics.slice(VIEW_HEADER_MAX_TOPICS);
      const chips = visible.map(
        (topic) => `<span class="view-header-topic">${escapeHtml(topic)}</span>`,
      );
      if (hidden.length > 0) {
        chips.push(
          `<span class="view-header-topic view-header-topic-more" data-tip-text="${escapeHtml(hidden.join(", "))}">+${escapeHtml(fmt(hidden.length))} more</span>`,
        );
      }
      chunks.push(`<span class="view-header-topics">${chips.join("")}</span>`);
    }
    return chunks.join("");
  }

  /**
   * Render a ready repository homepage link with its link glyph for synchronous frame-0
   * paint when `mb.objects` already holds cached standing (`mb-uxcv`).
   *
   * @param {MetabrowserRepoStandingDescription} desc
   * @param {{ pulseGlyph?: (name: string) => string }} [helpers]
   * @returns {string}
   */
  function renderRepoHomepageHtml(desc, helpers = {}) {
    if (desc.mode !== "ready" || !desc.homepage) {
      return "";
    }
    const glyph = helpers.pulseGlyph ?? (() => "");
    return (
      `<a class="view-header-homepage-link" href="${escapeHtml(desc.homepage.url)}" target="_blank" rel="noopener noreferrer" data-tip-text="${escapeHtml(desc.homepage.url)}">` +
      `<span class="view-header-standing-icon view-header-homepage-icon" aria-hidden="true">${glyph("link")}</span>` +
      `<span class="view-header-homepage-label">${escapeHtml(desc.homepage.label)}</span>` +
      "</a>"
    );
  }

  /**
   * Render a ready repository standing description to markup for synchronous frame-0 paint
   * when `mb.objects` already holds cached standing.
   *
   * @param {MetabrowserRepoStandingDescription} desc
   * @param {{
   *   pulseGlyph?: (name: string) => string,
   *   ageLabelHtml?: (secondsSinceEpoch: number | null | undefined, options?: MetabrowserAgeLabelOptions) => string,
   *   countPartsHtml?: (parts: MetabrowserCountParts) => string,
   * }} [helpers]
   * @returns {string}
   */
  function renderRepoStandingHtml(desc, helpers = {}) {
    if (desc.mode !== "ready") {
      return "";
    }
    const glyph = helpers.pulseGlyph ?? (() => "");
    const paintCount =
      helpers.countPartsHtml ??
      ((parts) =>
        parts
          .map((part) =>
            typeof part === "string"
              ? escapeHtml(part)
              : "number" in part
                ? `<strong>${escapeHtml(part.number)}</strong>`
                : "separator" in part
                  ? escapeHtml(part.separator)
                  : "punctuation" in part
                    ? escapeHtml(part.punctuation)
                    : "",
          )
          .join(""));
    const sepHtml = `<span class="view-header-standing-sep">${paintCount([{ separator: "·", spoken: ", " }])}</span>`;

    /** @type {string[]} */
    const chunks = [];
    if (desc.badges.length > 0) {
      chunks.push(
        `<span class="view-header-standing-badges">${desc.badges
          .map(
            (badge) =>
              `<span class="file-header-badge view-header-standing-badge view-header-standing-badge-${escapeHtml(badge.tone)}">${escapeHtml(badge.label)}</span>`,
          )
          .join("")}</span>`,
      );
    }

    /** @type {string[]} */
    const items = [];
    if (desc.forkParent) {
      const parentHtml = desc.forkParent.url
        ? `<a class="view-header-standing-link" href="${escapeHtml(desc.forkParent.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(desc.forkParent.name)}</a>`
        : escapeHtml(desc.forkParent.name);
      items.push(
        `<span class="view-header-standing-item view-header-standing-fork">Forked from ${parentHtml}</span>`,
      );
    }
    for (const counter of desc.counters) {
      const tip = counter.tooltip ? ` data-tip-text="${escapeHtml(counter.tooltip)}"` : "";
      items.push(
        `<span class="view-header-standing-item view-header-standing-counter view-header-standing-${escapeHtml(counter.key)}" data-standing-counter="${escapeHtml(counter.key)}"${tip}>` +
          `<span class="view-header-standing-icon" aria-hidden="true">${glyph(counter.icon)}</span>` +
          paintCount([{ number: counter.display }, ` ${counter.label}`]) +
          "</span>",
      );
    }
    if (desc.license) {
      const tip = desc.license.tooltip
        ? ` data-tip-text="${escapeHtml(desc.license.tooltip)}"`
        : "";
      const licPath = desc.license.href ? desc.license.href.replace(/^\/view\//, "") : "";
      const licInner = desc.license.href
        ? `<a class="view-header-standing-link" href="${escapeHtml(desc.license.href)}" data-standing-license-path="${escapeHtml(licPath)}">${escapeHtml(desc.license.label)}</a>`
        : escapeHtml(desc.license.label);
      items.push(
        `<span class="view-header-standing-item view-header-standing-license"${tip}>` +
          `<span class="view-header-standing-icon" aria-hidden="true">${glyph("scale")}</span>` +
          `${licInner}</span>`,
      );
    }

    if (chunks.length > 0 && items.length > 0) {
      return `${chunks.join("")}${sepHtml}${items.join(sepHtml)}`;
    }
    return [...chunks, ...items].join(sepHtml);
  }

  /**
   * Mount the shared SDK view-header frame (mb-7t5s; docs/design-system.md, "View Headers")
   * into *container*, without app.js's internal shell closures, and return slot references
   * plus an in-place `update(nextParts)` handle so async metadata and counterpart controls
   * never recreate the header box or shift its geometry. Plugin pages reach it through
   * `metabrowser.mountViewHeaderFrame`.
   *
   * @param {HTMLElement} container
   * @param {MetabrowserViewHeaderFrameParts} initialParts
   * @returns {MetabrowserViewHeaderFrameHandle}
   */
  function mountFrame(container, initialParts) {
    let current = { ...initialParts };
    const doc = container.ownerDocument;
    const hasCounterpart =
      current.counterpart === true ||
      (current.counterpart !== false && Boolean(window.METABROWSER_REPOSITORY_CONTEXT));
    const hasTabs = Boolean(current.tabsHtml);

    const element = doc.createElement("header");
    element.className = `view-header view-header-frame${hasTabs ? " view-header-frame--tabbed" : " view-header-frame--ruled"}${current.className ? ` ${current.className}` : ""}`;
    if (current.path !== undefined) {
      element.setAttribute("data-path", current.path);
    }

    const eyebrow = doc.createElement("div");
    eyebrow.className = "view-header-eyebrow";
    eyebrow.innerHTML = current.eyebrowHtml ?? "";

    const heading = doc.createElement("div");
    heading.className = "view-header-heading";

    const icon = doc.createElement("span");
    icon.className = `view-header-icon file-identity-icon${current.iconClass ? ` ${current.iconClass}` : ""}`;
    icon.setAttribute("aria-hidden", "true");
    if (current.iconStyle) {
      icon.setAttribute("style", current.iconStyle);
    }
    icon.innerHTML = current.iconHtml ?? "";

    const titleGroup = doc.createElement("div");
    titleGroup.className = "view-header-title-group";

    const title = doc.createElement("h1");
    title.className = "view-header-title page-heading";
    title.textContent = current.title;

    const line = doc.createElement("div");
    line.className = "view-header-line page-header-line";
    line.innerHTML = current.lineHtml ?? "";

    const end = doc.createElement("span");
    end.className = "view-header-end";
    if (hasCounterpart) {
      end.setAttribute("data-counterpart", "");
    }
    end.innerHTML = current.endHtml ?? "";

    titleGroup.appendChild(title);
    titleGroup.appendChild(end);
    titleGroup.appendChild(line);
    heading.appendChild(icon);
    heading.appendChild(titleGroup);

    element.appendChild(eyebrow);
    element.appendChild(heading);

    /** @type {HTMLElement | null} */
    let tabs = null;
    if (hasTabs) {
      tabs = doc.createElement("div");
      tabs.className = "tab-bar view-header-tabs";
      tabs.setAttribute("role", "tablist");
      tabs.innerHTML = current.tabsHtml ?? "";
      element.appendChild(tabs);
    }

    container.replaceChildren(element);

    let slots = Object.freeze({ eyebrow, icon, title, line, end, tabs });
    let disposed = false;

    function syncHeaderClasses() {
      const modeClass = tabs !== null ? "view-header-frame--tabbed" : "view-header-frame--ruled";
      element.className = `view-header view-header-frame ${modeClass}${current.className ? ` ${current.className}` : ""}`;
    }

    /** @param {Partial<MetabrowserViewHeaderFrameParts>} next */
    function update(next) {
      if (disposed) {
        return;
      }
      current = { ...current, ...next };
      if ("path" in next) {
        if (typeof current.path === "string") {
          element.setAttribute("data-path", current.path);
        } else {
          element.removeAttribute("data-path");
        }
      }
      if (next.title !== undefined) {
        slots.title.textContent = current.title;
      }
      if (next.eyebrowHtml !== undefined) {
        slots.eyebrow.innerHTML = current.eyebrowHtml ?? "";
      }
      if (next.iconHtml !== undefined) {
        slots.icon.innerHTML = current.iconHtml ?? "";
      }
      if (next.iconClass !== undefined) {
        slots.icon.className = `view-header-icon file-identity-icon${current.iconClass ? ` ${current.iconClass}` : ""}`;
      }
      if (next.iconStyle !== undefined) {
        if (current.iconStyle) {
          slots.icon.setAttribute("style", current.iconStyle);
        } else {
          slots.icon.removeAttribute("style");
        }
      }
      if (next.lineHtml !== undefined) {
        slots.line.innerHTML = current.lineHtml ?? "";
      }
      if (next.endHtml !== undefined) {
        slots.end.innerHTML = current.endHtml ?? "";
      }
      if (next.counterpart !== undefined) {
        if (current.counterpart) {
          slots.end.setAttribute("data-counterpart", "");
        } else {
          slots.end.removeAttribute("data-counterpart");
        }
      }
      let tabsModeChanged = false;
      if (next.tabsHtml !== undefined) {
        const wantsTabs = Boolean(current.tabsHtml);
        if (wantsTabs) {
          if (tabs === null) {
            tabs = doc.createElement("div");
            tabs.className = "tab-bar view-header-tabs";
            tabs.setAttribute("role", "tablist");
            element.appendChild(tabs);
            slots = Object.freeze({ eyebrow, icon, title, line, end, tabs });
            tabsModeChanged = true;
          }
          tabs.innerHTML = current.tabsHtml ?? "";
        } else if (tabs !== null) {
          tabs.remove();
          tabs = null;
          slots = Object.freeze({ eyebrow, icon, title, line, end, tabs });
          tabsModeChanged = true;
        }
      }
      if ("className" in next || tabsModeChanged) {
        syncHeaderClasses();
      }
    }

    function dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      element.remove();
    }

    return Object.freeze({
      element,
      get slots() {
        return slots;
      },
      update,
      dispose,
    });
  }

  window.MetabrowserViewHeader = Object.freeze({
    create,
    mountFrame,
    isGithubRepoRoot,
    formatCompactCount,
    VIEW_HEADER_MAX_TOPICS,
    describeRepoStanding,
    renderRepoStandingHtml,
    renderRepoDescriptionHtml,
  });
})();
