import { createDistributionLegend } from "./distribution-legend.js";

/** @param {HTMLElement} parent @param {string} className */
function element(parent, className) {
  const child = document.createElement("div");
  child.className = className;
  parent.append(child);
  return child;
}

let distributionViewSequence = 0;

// Closing grid setup and midpoint layout, Chrome 152 at 1280 x 900 on an
// Apple M1 Pro, 2026-11-29 (load average 147; three runs): 10 rows 2.3-2.7 ms,
// 20 rows 7.0-7.4 ms, 40 rows 26.3-28.0 ms. Keep this below a frame's layout budget;
// a longer range changes immediately. Each row keeps its semantic table cells.
export const FAMILY_MOTION_MAX_ROWS = 20;

/** @param {HTMLElement} cell @param {HTMLElement} contents */
function revealCell(cell, contents) {
  const reveal = document.createElement("div");
  reveal.className = "file-type-summary-cell-reveal";
  const clip = document.createElement("div");
  clip.className = "file-type-summary-cell-clip";
  clip.append(contents);
  reveal.append(clip);
  cell.append(reveal);
}

/**
 * Make the section's status line a `.notice` of one severity, or plain muted text for
 * `null`. A line that says something is incomplete or failed is a notice; progress and a
 * neutral fact are not.
 *
 * @param {Element} status
 * @param {"warning" | "error" | null} severity
 */
export function setStatusNotice(status, severity) {
  status.classList?.toggle("notice", severity !== null);
  if (severity === null) {
    status.removeAttribute?.("data-severity");
  } else {
    status.setAttribute?.("data-severity", severity);
  }
}

/** @param {DistributionHandle} handle @param {string} key */
function controlledRowId(handle, key) {
  return `${handle.idPrefix}-${encodeURIComponent(key).replace(/%/g, "_")}`;
}

function createMetricCell() {
  const cell = document.createElement("td");
  const contents = document.createElement("div");
  contents.className = "file-type-summary-metric-content";
  const value = document.createElement("span");
  const track = document.createElement("div");
  track.className = "file-type-summary-track";
  track.setAttribute("aria-hidden", "true");
  const fill = document.createElement("span");
  fill.className = "file-type-summary-fill";
  track.append(fill);
  const percent = document.createElement("span");
  percent.className = "file-type-summary-percent data-num";
  contents.append(value, track, percent);
  revealCell(cell, contents);
  return { cell, fill, percent, value };
}

/**
 * A group's rows under its heading. The heading names the category in the shared
 * category heading's type, led by the category's icon, `iconSvg`, when it has one
 * (docs/design-system.md, "File-Type Category Icons").
 * @param {string} className @param {string} label @param {string} iconSvg
 */
function createGroupBody(className, label, iconSvg) {
  const body = document.createElement("tbody");
  body.className = className;
  const headingRow = document.createElement("tr");
  headingRow.className = "file-type-summary-group-row";
  const heading = document.createElement("th");
  heading.scope = "rowgroup";
  // The table's resting label type (docs/design-system.md, "Data Tables").
  heading.className = "data-label";
  heading.colSpan = 2;
  // The icon's markup is the shell's own icon registry's, never the folder's data.
  heading.innerHTML = iconSvg;
  const name = document.createElement("span");
  name.textContent = label;
  heading.append(name);
  headingRow.append(heading);
  body.append(headingRow);
  return body;
}

/**
 * @param {HTMLElement} container
 * @param {SummaryModel} model
 * @param {Palette} palette
 * @param {MetricClasses} metricClasses
 * @param {FileTypeIconResolver} fileTypeIcon
 * @param {DistributionHover} hover The hover the legend shares with the population bars
 *   above it, which draw it, as the Details table's rows do while it is open.
 * @param {CategoryIconResolver} categoryIcon A category's icon, by the name a group gives.
 */
export function mountDistributionView(
  container,
  model,
  palette,
  metricClasses,
  fileTypeIcon,
  hover,
  categoryIcon,
) {
  const root = document.createElement("div");
  root.className = "file-type-summary";
  const body = element(root, "file-type-summary-body");
  const handle = {
    container,
    root,
    body,
    palette,
    metricClasses,
    fileTypeIcon,
    categoryIcon,
    hover,
    // The legend, bound to the hover while the body shows one (distribution-legend.js).
    legendView: /** @type {DistributionLegend | null} */ (null),
    // The Details row's bar the hover marks, while Details is open (drawHover).
    /** @type {Array<HTMLElement>} */
    hovered: [],
    unsubscribeHover: () => {},
    idPrefix: `file-type-summary-${++distributionViewSequence}`,
    /** @type {Map<string, SummaryRowHandle>} */
    rows: new Map(),
    /** @type {Map<string, SummaryGroupHandle>} */
    groups: new Map(),
    /** @type {Set<string>} */
    expandedFamilies: new Set(),
    familyMotion: /** @type {FamilyMotion | null} */ (null),
    // Whether Details is open. Held on the handle rather than the body, so it
    // survives every repaint of this mount — a control change, a refresh, a
    // skeleton while a rescan runs — and starts closed on the next mount, like
    // every other default in the Overview, rather than becoming a preference.
    detailsExpanded: false,
    /** @type {ReadonlyArray<SummaryRow>} */
    lastRows: [],
    /** @type {ReadonlyArray<SummaryGroup>} */
    lastGroupOrder: [],
    table: /** @type {HTMLTableElement | null} */ (null),
    metricHeader: /** @type {HTMLTableCellElement | null} */ (null),
    caption: /** @type {HTMLElement | null} */ (null),
    detailsToggle: /** @type {HTMLButtonElement | null} */ (null),
    detailsBody: /** @type {HTMLElement | null} */ (null),
    metric: /** @type {"files" | "size"} */ ("files"),
    status: /** @type {HTMLElement | null} */ (null),
    scanPending: window.metabrowser.createLoadingProgress(
      "updating",
      "Scanning the folder",
      document,
    ),
    mode: "",
  };
  handle.unsubscribeHover = hover.subscribe(() => drawHover(handle));
  container.append(root);
  updateDistributionView(handle, model);
  return handle;
}

/**
 * Draw the hover on the Details table; the legend marks its own entry
 * (distribution-legend.js), and the bars draw the rest and the tooltip (folder-totals.js,
 * showHover). A hover from a legend entry, which names the family, marks the bar of the
 * family's own row, not its extensions' rows, which are its parts and other values; a
 * segment names one value and marks no row. Only while Details is open, so the marks on
 * the page are the ones a reader sees, and opening or closing Details draws it again
 * (applyDetailsState).
 *
 * @param {DistributionHandle} handle
 */
function drawHover(handle) {
  for (const marked of handle.hovered) {
    delete marked.dataset.hovered;
  }
  handle.hovered = [];
  const target = handle.hover.current();
  if (!target) {
    return;
  }
  const fill =
    handle.detailsExpanded && target.marks === "family"
      ? handle.rows.get(target.key)?.metricFill
      : undefined;
  if (fill) {
    fill.dataset.hovered = "";
    handle.hovered.push(fill);
  }
}

/** @param {DistributionHandle} handle @param {SummaryModel} model */
export function updateDistributionView(handle, model) {
  if (model.state === "pending") {
    resetBody(handle, "pending");
    const skeleton = element(handle.body, "file-type-summary-skeleton mb-delayed-loading");
    skeleton.append(document.createElement("span"), document.createElement("span"));
    const loading = document.createElement("span");
    loading.className = "sr-only";
    loading.textContent = "Loading file types…";
    skeleton.append(loading);
    return;
  }
  if (model.state === "failed") {
    resetBody(handle, "failed");
    const failure = element(handle.body, "file-type-summary-status");
    setStatusNotice(failure, "error");
    failure.setAttribute("role", "alert");
    failure.textContent = "Could not scan this folder; no file summary is available.";
    return;
  }
  if (model.state === "unavailable") {
    resetBody(handle, "unavailable");
    const unavailable = element(handle.body, "file-type-summary-empty");
    unavailable.textContent = "This folder is not in the current file index.";
    return;
  }
  if (model.state === "empty") {
    resetBody(handle, "empty");
    const empty = element(handle.body, "file-type-summary-empty");
    empty.textContent = "No files to summarize.";
    return;
  }
  if (model.state === "ignored-only") {
    resetBody(handle, "ignored-only");
    return;
  }

  ensureDistributionBody(handle);
  handle.metric = model.metric === "size" ? "size" : "files";
  handle.lastRows = model.rows;
  handle.lastGroupOrder = model.groups || [];
  if (handle.caption) {
    handle.caption.textContent = model.caption ?? "";
  }
  // The tally row the legend's shares are of, Total while Show ignored is on and Files
  // while it is off: the row whose segment of a family gives an entry's tooltip.
  handle.legendView?.update(model.legend ?? [], model.showIgnored ? "all" : "files");
  // Rollups behind closed Details update its model only. A family already closing
  // still finishes removing its rows so their full height never returns mid-transition.
  if (handle.detailsExpanded) {
    updateRows(handle);
  }
  if (!handle.status) {
    return;
  }
  handle.status.hidden = false;
  setStatusNotice(handle.status, null);
  if (model.scanning && model.state !== "truncated" && !model.indexFailed) {
    const indexedCount =
      typeof model.indexedFiles === "number" && model.indexedFiles > 0
        ? model.indexedFiles
        : model.indexedFilesText
          ? Number.parseInt(model.indexedFilesText.replace(/,/g, ""), 10)
          : null;
    if (indexedCount !== null && Number.isFinite(indexedCount) && indexedCount > 0) {
      window.metabrowser.renderIndexProgress(handle.status, {
        label: "Scanning the folder",
        count: indexedCount,
        unit: "file",
        verb: "scanned",
        approximate: true,
      });
    } else if (handle.scanPending.parentNode !== handle.status) {
      handle.status.classList.remove("index-progress");
      handle.status.replaceChildren(handle.scanPending);
    }
    return;
  }
  handle.status.replaceChildren();
  handle.status.classList?.remove("index-progress");
  if (model.state === "truncated") {
    setStatusNotice(handle.status, "warning");
    handle.status.textContent = `Index coverage is incomplete${model.maxFilesText ? ` (configured file limit: ${model.maxFilesText})` : ""}; percentages cover indexed files.`;
  } else if (model.indexFailed) {
    setStatusNotice(handle.status, "warning");
    handle.status.textContent =
      "Could not finish scanning this folder; percentages cover the files found before it stopped.";
  } else if (model.state === "zero-bytes") {
    handle.status.textContent = "All included files are zero bytes.";
  } else {
    handle.status.hidden = true;
  }
}

/** @param {DistributionHandle} handle @param {string} mode */
function resetBody(handle, mode) {
  stopFamilyMotion(handle);
  // The legend leaves with the body: it lets go of the hover an entry under the pointer
  // holds, which a removed element never hears leave, and stops listening.
  handle.legendView?.dispose();
  handle.legendView = null;
  handle.mode = mode;
  handle.body.replaceChildren();
  handle.hovered = [];
  handle.rows.clear();
  handle.groups.clear();
  handle.table = null;
  handle.metricHeader = null;
  handle.caption = null;
  handle.detailsToggle = null;
  handle.detailsBody = null;
  handle.status = null;
}

/** @param {FamilyMotion} motion */
function clearFamilyMotion(motion) {
  for (const animation of motion.animations) {
    animation.cancel();
  }
  for (const row of motion.rows) {
    row.tr.classList.remove("file-type-summary-row-motion", "file-type-summary-row-collapsed");
    row.tr.inert = false;
    row.tr.removeAttribute("aria-hidden");
  }
}

/** @param {DistributionHandle} handle */
function stopFamilyMotion(handle) {
  const motion = handle.familyMotion;
  handle.familyMotion = null;
  if (motion) {
    clearFamilyMotion(motion);
  }
}

/** @param {DistributionHandle} handle @param {string} key */
function toggleFamily(handle, key) {
  /** @type {SummaryRow | undefined} */
  let family;
  /** @param {ReadonlyArray<SummaryRow>} rows */
  const find = (rows) => {
    for (const row of rows) {
      if (row.key === key) {
        family = row;
      }
      find(row.children || []);
    }
  };
  find(handle.lastRows);
  if (!family) {
    return;
  }
  const previous = handle.familyMotion;
  const reversing = previous?.key === key;
  if (!reversing) {
    stopFamilyMotion(handle);
  }
  const closing = handle.expandedFamilies.has(key);
  if (closing) {
    handle.expandedFamilies.delete(key);
  } else {
    handle.expandedFamilies.add(key);
  }
  /** @type {FamilyMotion} */
  const motion = { key, closing, rows: [], animations: [] };
  handle.familyMotion = motion;
  updateRows(handle, motion);
  /** @param {ReadonlyArray<SummaryRow>} rows */
  const collect = (rows) => {
    for (const row of rows) {
      const drawn = handle.rows.get(row.key);
      if (drawn) {
        motion.rows.push(drawn);
      }
      collect(row.children || []);
    }
  };
  collect(family.children || []);
  const finish = () => {
    if (handle.familyMotion !== motion) {
      return;
    }
    handle.familyMotion = null;
    if (closing) {
      // Only these descendants were retained for their closing paint. A newer
      // rollup may be waiting behind closed Details until the reader reopens it.
      for (const row of motion.rows) {
        row.tr.remove();
        handle.rows.delete(row.key);
      }
    }
    clearFamilyMotion(motion);
  };
  const focused = document.activeElement;
  if (closing && focused && motion.rows.some((row) => row.tr.contains(focused))) {
    handle.rows.get(key)?.disclosure.focus({ preventScroll: true });
  }
  if (!handle.detailsExpanded || motion.rows.length > FAMILY_MOTION_MAX_ROWS) {
    finish();
    return;
  }
  for (const row of motion.rows) {
    row.tr.classList.add("file-type-summary-row-motion");
    if (!closing && !reversing) {
      row.tr.classList.add("file-type-summary-row-collapsed");
    }
    row.tr.inert = closing;
    row.tr.setAttribute("aria-hidden", String(closing));
  }
  // Establish newly inserted cells at zero before opening; on reversal, retain their
  // current interpolated size and let CSS reverse the existing transition.
  motion.rows[0]?.tr.getBoundingClientRect?.();
  for (const row of motion.rows) {
    row.tr.classList.toggle("file-type-summary-row-collapsed", closing);
  }
  motion.animations = motion.rows.flatMap((row) => row.tr.getAnimations?.({ subtree: true }) || []);
  if (
    !motion.animations.some(
      (animation) =>
        "transitionProperty" in animation && animation.transitionProperty === "grid-template-rows",
    )
  ) {
    finish();
    return;
  }
  void Promise.all(motion.animations.map((animation) => animation.finished.catch(() => {}))).then(
    finish,
  );
}

/**
 * Release what this view holds: its markup, its rows, and its disclosure state.
 * The handle is done after this; a later update would build an empty body.
 *
 * @param {DistributionHandle} handle
 */
export function disposeDistributionView(handle) {
  resetBody(handle, "disposed");
  handle.unsubscribeHover();
  handle.expandedFamilies.clear();
  handle.detailsExpanded = false;
  handle.lastRows = [];
  handle.lastGroupOrder = [];
  handle.root.remove();
}

/**
 * Open or close Details. The one transition of the compact summary: the
 * caption and legend above it never move, and the table inside keeps the
 * families someone opened in it. A legend entry under a pointer that has not
 * moved, as while a key opens Details, keeps its hover, so the row it names
 * is marked as it appears and unmarked as it goes.
 *
 * @param {DistributionHandle} handle
 */
export function toggleDetails(handle) {
  handle.detailsExpanded = !handle.detailsExpanded;
  if (handle.detailsExpanded) {
    updateRows(handle);
  }
  applyDetailsState(handle);
}

/** @param {DistributionHandle} handle */
function applyDetailsState(handle) {
  if (!handle.detailsToggle || !handle.detailsBody) {
    return;
  }
  handle.detailsToggle.setAttribute("aria-expanded", String(handle.detailsExpanded));
  const focused = document.activeElement;
  if (focused && !handle.detailsExpanded && handle.detailsBody.contains(focused)) {
    handle.detailsToggle.focus({ preventScroll: true });
  }
  handle.detailsBody.inert = !handle.detailsExpanded;
  drawHover(handle);
}

/** @param {DistributionHandle} handle */
function ensureDistributionBody(handle) {
  if (handle.mode === "distribution") {
    return;
  }
  resetBody(handle, "distribution");
  const table = document.createElement("table");
  table.className = "file-type-summary-table";
  const columns = document.createElement("colgroup");
  for (const className of ["file-type-summary-type-column", ""]) {
    const column = document.createElement("col");
    column.className = className;
    columns.append(column);
  }
  const thead = document.createElement("thead");
  thead.className = "sr-only";
  const headerRow = document.createElement("tr");
  for (const label of ["Type", "Files"]) {
    const header = document.createElement("th");
    header.scope = "col";
    header.textContent = label;
    headerRow.append(header);
    if (label !== "Type") {
      handle.metricHeader = header;
    }
  }
  thead.append(headerRow);
  table.append(columns, thead);

  // The compact summary: the largest types. The caption names the population
  // their shares are of, for the legend and the table alike, so it labels both.
  // It is for assistive technology only: on screen the population bars above
  // and the Show ignored checkbox already say which population that is, and a
  // line restating it was one more thing to read before the legend.
  const captionId = `${handle.idPrefix}-caption`;
  const share = element(handle.body, "file-type-summary-share");
  const caption = element(share, "file-type-summary-caption sr-only");
  caption.id = captionId;
  const legend = document.createElement("ul");
  legend.className = "file-type-summary-legend";
  legend.setAttribute("aria-labelledby", captionId);
  share.append(legend);
  handle.legendView = createDistributionLegend(legend, handle.palette, handle.hover);

  // Everything else, behind the same disclosure an "N more" row uses.
  const details = element(handle.body, "file-type-summary-details");
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className =
    "file-type-summary-disclosure section-disclosure-trigger file-type-summary-details-toggle disclosure-toggle";
  toggle.textContent = "Details";
  const body = document.createElement("div");
  body.className = "disclosure-slide";
  body.id = `${handle.idPrefix}-details`;
  table.setAttribute("aria-labelledby", captionId);
  toggle.setAttribute("aria-controls", body.id);
  toggle.addEventListener("click", () => toggleDetails(handle));
  element(body, "disclosure-slide-content").append(table);
  details.append(toggle, body);

  handle.caption = caption;
  handle.detailsToggle = toggle;
  handle.detailsBody = body;
  handle.table = table;
  applyDetailsState(handle);
  handle.status = element(handle.body, "file-type-summary-status");
  handle.status.setAttribute("role", "status");
}

/**
 * @param {HTMLElement} element
 * @param {"files" | "size"} metric
 * @param {number} value
 * @param {string} text
 * @param {MetricClasses} metricClasses
 */
function updateMetricValue(element, metric, value, text, metricClasses) {
  const baseClass = metric === "files" ? "count" : "size";
  const emphasisClass =
    metric === "files" ? metricClasses.countClass(value) : metricClasses.sizeClass(value);
  element.className = `file-type-summary-value data-num ${baseClass} ${emphasisClass}`.trim();
  element.textContent = text;
}

/** @param {DistributionHandle} handle @param {SummaryGroup} descriptor */
function ensureGroup(handle, descriptor) {
  const groupId = descriptor.id;
  let group = handle.groups.get(groupId);
  if (group || !handle.table) {
    return group;
  }
  const icon = descriptor.icon ? handle.categoryIcon(descriptor.icon) : "";
  const body = createGroupBody("file-type-summary-group", descriptor.label, icon);
  body.dataset.category = groupId;
  group = { body };
  handle.groups.set(groupId, group);
  handle.table.append(body);
  return group;
}

/** @param {DistributionHandle} handle @param {FamilyMotion | null} [motion] */
function updateRows(handle, motion = null) {
  if (!handle.table) {
    return;
  }
  if (handle.familyMotion !== motion) {
    stopFamilyMotion(handle);
  }
  const focused = /** @type {HTMLElement | null} */ (document.activeElement);
  const { lastRows: rows, lastGroupOrder: groupOrder, metric } = handle;
  if (handle.metricHeader) {
    handle.metricHeader.textContent = metric === "size" ? "Bytes" : "Files";
  }
  const liveKeys = new Set();
  const liveCategories = new Set();
  /** @type {Array<SummaryRow>} */
  const allRows = [];
  /** @param {ReadonlyArray<SummaryRow>} items */
  const collectRows = (items) => {
    for (const row of items) {
      allRows.push(row);
      collectRows(row.children || []);
    }
  };
  collectRows(rows);
  const liveFamilyKeys = new Set(allRows.filter((row) => row.disclosable).map((row) => row.key));
  for (const familyKey of handle.expandedFamilies) {
    if (!liveFamilyKeys.has(familyKey)) {
      handle.expandedFamilies.delete(familyKey);
    }
  }
  const orderedGroups = [
    ...groupOrder,
    ...rows
      .map((row) => row.category)
      .filter(
        (id, index, ids) =>
          !groupOrder.some((group) => group.id === id) && ids.indexOf(id) === index,
      )
      .map((id) => ({ id, label: id })),
  ];
  let groupPosition = 2;
  for (const descriptor of orderedGroups) {
    const category = descriptor.id;
    /** @param {ReadonlyArray<SummaryRow>} items @returns {Array<SummaryRow>} */
    const visibleRows = (items) =>
      items.flatMap((row) => [
        row,
        ...(row.disclosable && (handle.expandedFamilies.has(row.key) || motion?.key === row.key)
          ? visibleRows(row.children || [])
          : []),
      ]);
    const categoryRows = visibleRows(rows.filter((row) => row.category === category));
    if (categoryRows.length === 0) {
      continue;
    }
    liveCategories.add(category);
    const group = ensureGroup(handle, descriptor);
    if (!group) {
      continue;
    }
    if (handle.table.children[groupPosition] !== group.body) {
      handle.table.insertBefore(group.body, handle.table.children[groupPosition] ?? null);
    }
    groupPosition += 1;
    let rowPosition = 1;
    for (const row of categoryRows) {
      liveKeys.add(row.key);
      let rowHandle = handle.rows.get(row.key);
      if (!rowHandle) {
        const tr = document.createElement("tr");
        tr.dataset.typeKey = row.key;
        const type = document.createElement("th");
        type.scope = "row";
        type.className = "file-type-summary-type";
        const typeContent = document.createElement("span");
        typeContent.className = "file-type-summary-type-content";
        const icon = document.createElement("span");
        icon.setAttribute("aria-hidden", "true");
        const label = document.createElement("span");
        const disclosure = document.createElement("button");
        disclosure.type = "button";
        disclosure.className =
          "file-type-summary-disclosure section-disclosure-trigger disclosure-toggle";
        const disclosureLabel = document.createElement("span");
        disclosure.append(disclosureLabel);
        disclosure.addEventListener("click", () => {
          const key = disclosure.dataset.rowKey;
          if (key === undefined) {
            return;
          }
          const keepFocus = document.activeElement === disclosure;
          toggleFamily(handle, key);
          if (keepFocus && document.activeElement !== disclosure) {
            disclosure.focus({ preventScroll: true });
          }
        });
        typeContent.append(icon, label, disclosure);
        revealCell(type, typeContent);
        const metricCell = createMetricCell();
        tr.append(type, metricCell.cell);
        rowHandle = {
          key: row.key,
          tr,
          icon,
          label,
          disclosure,
          disclosureLabel,
          metricCell: metricCell.cell,
          metricValue: metricCell.value,
          metricFill: metricCell.fill,
          metricPercent: metricCell.percent,
        };
        handle.rows.set(row.key, rowHandle);
      }
      rowHandle.tr.id = controlledRowId(handle, row.key);
      rowHandle.tr.classList?.toggle("file-type-summary-child-row", row.child === true);
      const paletteKey = row.paletteKey ?? row.key;
      // Which rows carry an icon is the model's answer, given as a path.
      // It used to be inferred here from "does this row name an extension",
      // which put an icon on every extension and none on the family they
      // belong to — the inverse of what the rows mean.
      //
      // A row inside a family never carries one, whatever it names: the family
      // above it holds the single icon for all of its extensions. A top-level
      // row that names an extension still falls back to that extension, since
      // there is no family row above it to do the naming.
      const extension = row.extension || (row.key.startsWith(".") ? row.key : null);
      const iconPath = row.iconPath ?? (row.child === true || !extension ? null : `x${extension}`);
      const fileIcon = iconPath
        ? handle.fileTypeIcon(iconPath)
        : { className: "", svg: "", style: "" };
      rowHandle.icon.hidden = !fileIcon.svg;
      rowHandle.icon.className = ["file-identity-icon", fileIcon.className]
        .filter(Boolean)
        .join(" ");
      rowHandle.icon.innerHTML = fileIcon.svg;
      // The shared resolver's class and theme properties form one file identity,
      // just as they do for navigation and inline filenames.
      rowHandle.icon.setAttribute("style", fileIcon.style);
      rowHandle.label.textContent = row.label;
      rowHandle.disclosureLabel.textContent = row.label;
      const disclosable = row.disclosable === true;
      rowHandle.label.hidden = disclosable;
      rowHandle.disclosure.hidden = !disclosable;
      if (disclosable) {
        rowHandle.disclosure.dataset.rowKey = row.key;
      } else {
        delete rowHandle.disclosure.dataset.rowKey;
      }
      rowHandle.disclosure.setAttribute(
        "aria-expanded",
        String(disclosable && handle.expandedFamilies.has(row.key)),
      );
      if (disclosable) {
        rowHandle.disclosure.setAttribute(
          "aria-controls",
          (row.children || []).map((child) => controlledRowId(handle, child.key)).join(" "),
        );
      } else {
        rowHandle.disclosure.removeAttribute("aria-controls");
      }
      rowHandle.disclosure.setAttribute(
        "aria-label",
        `${handle.expandedFamilies.has(row.key) ? "Collapse" : "Expand"} ${row.label}`,
      );
      const isFiles = metric === "files";
      rowHandle.metricCell.className = `file-type-summary-metric file-type-summary-metric-${metric}`;
      updateMetricValue(
        rowHandle.metricValue,
        metric,
        isFiles ? row.files : row.bytes,
        isFiles ? row.filesText : row.bytesText,
        handle.metricClasses,
      );
      rowHandle.metricFill.className = "file-type-summary-fill";
      // After the class assignment above, which would otherwise drop the
      // neutral class paint adds for a segment with no family behind it.
      handle.palette.paint(rowHandle.metricFill, paletteKey);
      rowHandle.metricFill.style.width = `${isFiles ? row.fileShare : row.byteShare}%`;
      rowHandle.metricPercent.textContent = isFiles ? row.filePercent : row.bytePercent;
      if (group.body.children[rowPosition] !== rowHandle.tr) {
        group.body.insertBefore(rowHandle.tr, group.body.children[rowPosition] ?? null);
      }
      rowPosition += 1;
    }
  }
  for (const [key, rowHandle] of handle.rows) {
    if (!liveKeys.has(key)) {
      rowHandle.tr.remove();
      handle.rows.delete(key);
    }
  }
  for (const [category, group] of handle.groups) {
    if (!liveCategories.has(category)) {
      group.body.remove();
      handle.groups.delete(category);
    }
  }
  if (focused && handle.root.contains(focused) && document.activeElement !== focused) {
    focused.focus({ preventScroll: true });
  }
}

/** @typedef {{id: string, label: string, icon?: string | null}} SummaryGroup */
/** @typedef {{key: string, label: string, paletteKey: string, kind: "family" | "other", value: number, percent: string, share: number}} SummaryLegendEntry */
/** @typedef {{key: string, rawKey?: string | null, extension?: string | null, iconPath?: string | null, label: string, category: string, kind?: string, child?: boolean, paletteKey?: string, disclosable?: boolean, children?: ReadonlyArray<SummaryRow>, files: number, bytes: number, filesText: string, bytesText: string, filePercent: string, bytePercent: string, fileShare: number, byteShare: number}} SummaryRow */
/** @typedef {{classFor: (key: string) => string, styleFor: (key: string) => string, paint: (element: HTMLElement, key: string) => void}} Palette */
/** @typedef {{countClass: (value: number) => string, sizeClass: (value: number) => string}} MetricClasses */
/** @typedef {Window["metabrowser"]["fileTypeIcon"]} FileTypeIconResolver */
/** @typedef {(name: string) => string} CategoryIconResolver */
/** @typedef {{state: "pending" | "failed" | "unavailable" | "populated" | "empty" | "ignored-only" | "zero-bytes" | "truncated", metric?: "files" | "size", rows: ReadonlyArray<SummaryRow>, legend?: ReadonlyArray<SummaryLegendEntry>, groups?: ReadonlyArray<SummaryGroup>, caption?: string, files?: number, bytes?: number, filesText?: string, allFilesText?: string, bytesText?: string, showIgnored?: boolean, ignoredFiles?: number, ignoredBytes?: number, ignoredFilesText?: string, ignoredBytesText?: string, ignoredFilePercent?: string, ignoredBytePercent?: string, ignoredFileShare?: number, ignoredByteShare?: number, scanning?: boolean, indexFailed?: boolean, indexedFiles?: number, maxFiles?: number, indexedFilesText?: string, maxFilesText?: string}} SummaryModel */
/** @typedef {{body: HTMLTableSectionElement}} SummaryGroupHandle */
/** @typedef {{key: string, tr: HTMLTableRowElement, icon: HTMLElement, label: HTMLElement, disclosure: HTMLButtonElement, disclosureLabel: HTMLElement, metricCell: HTMLTableCellElement, metricValue: HTMLElement, metricFill: HTMLElement, metricPercent: HTMLElement}} SummaryRowHandle */
/** @typedef {{key: string, closing: boolean, rows: SummaryRowHandle[], animations: Animation[]}} FamilyMotion */
/** @typedef {import("./distribution-hover.js").DistributionHover} DistributionHover */
/** @typedef {import("./distribution-legend.js").DistributionLegend} DistributionLegend */
/** @typedef {{body: HTMLElement, container: HTMLElement, root: HTMLElement, palette: Palette, metricClasses: MetricClasses, fileTypeIcon: FileTypeIconResolver, categoryIcon: CategoryIconResolver, hover: DistributionHover, legendView: DistributionLegend | null, hovered: Array<HTMLElement>, unsubscribeHover: () => void, idPrefix: string, rows: Map<string, SummaryRowHandle>, groups: Map<string, SummaryGroupHandle>, expandedFamilies: Set<string>, familyMotion: FamilyMotion | null, lastRows: ReadonlyArray<SummaryRow>, lastGroupOrder: ReadonlyArray<SummaryGroup>, table: HTMLTableElement | null, metricHeader: HTMLTableCellElement | null, caption: HTMLElement | null, detailsToggle: HTMLButtonElement | null, detailsBody: HTMLElement | null, detailsExpanded: boolean, metric: "files" | "size", status: HTMLElement | null, scanPending: HTMLElement, mode: string}} DistributionHandle */
