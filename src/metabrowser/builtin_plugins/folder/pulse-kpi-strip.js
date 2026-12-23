// Shared on-demand KPI tally strip component for Repository Pulse surfaces
// (`Overview` `Repository Pulse` and `Activity` (`Y`) Band 1).
//
// Renders calm hairline KPI tally boxes directly on `--bg` (`pulse.css`: `.pulse-kpi-strip`,
// `.pulse-kpi`), keeping distinct tallies (Commits, Contributors, Pulls, Issues, Branches &
// Tags, Releases, Net Churn) separate rather than bundling unrelated dimensions into one box.
// Strictly on-demand inside `builtin_plugins/folder/` (zero startup script bytes).

/**
 * @typedef {Readonly<{
 *   key: string,
 *   label: string,
 *   primaryNodes: readonly (Node | string)[],
 *   secondaryNodes?: readonly (Node | string)[],
 *   href?: string | null,
 *   external?: boolean,
 *   onClick?: (() => void) | null,
 *   tip?: string | null,
 *   className?: string,
 * }>} PulseKpiItem
 *
 * @typedef {Readonly<{
 *   density?: "default" | "compact",
 *   className?: string,
 *   itemClassName?: string,
 *   ariaLabel?: string,
 * }>} PulseKpiStripOptions
 */

/** @param {MouseEvent} event @returns {boolean} */
function isPlainPrimaryClick(event) {
  return (
    !event.defaultPrevented &&
    event.button === 0 &&
    !event.metaKey &&
    !event.ctrlKey &&
    !event.shiftKey &&
    !event.altKey
  );
}

/**
 * Build one calm hairline KPI tally card (anchor, button, or `div` depending on whether
 * the tally navigates to a URL, triggers an action, or is a static readout).
 *
 * @param {Document} doc
 * @param {PulseKpiItem} item
 * @param {{itemClassName?: string}} [options]
 * @returns {HTMLElement}
 */
export function buildPulseKpiCard(doc, item, options = {}) {
  const tag = item.href ? "a" : item.onClick ? "button" : "div";
  const el = doc.createElement(tag);
  const classes = ["pulse-kpi", `pulse-kpi-${item.key}`];
  if (options.itemClassName) {
    classes.push(options.itemClassName);
  }
  if (item.className) {
    classes.push(item.className);
  }
  el.className = classes.join(" ");
  el.setAttribute("data-kpi-key", item.key);

  if (item.href) {
    el.setAttribute("href", item.href);
    if (item.external) {
      el.setAttribute("target", "_blank");
      el.setAttribute("rel", "noopener noreferrer");
    } else if (item.onClick) {
      el.addEventListener("click", (event) => {
        const mouse = /** @type {MouseEvent} */ (event);
        if (!isPlainPrimaryClick(mouse)) {
          return;
        }
        mouse.preventDefault();
        item.onClick?.();
      });
    }
  } else if (item.onClick) {
    el.setAttribute("type", "button");
    el.addEventListener("click", item.onClick);
  }

  if (item.tip) {
    el.setAttribute("data-tip-text", item.tip);
  }

  const labelEl = doc.createElement("span");
  labelEl.className = "pulse-kpi-label";
  labelEl.textContent = item.label;

  const valueEl = doc.createElement("span");
  valueEl.className = "pulse-kpi-value";
  valueEl.append(...item.primaryNodes);

  el.append(labelEl, valueEl);

  if (item.secondaryNodes && item.secondaryNodes.length > 0) {
    const subEl = doc.createElement("span");
    subEl.className = "pulse-kpi-sub";
    subEl.append(...item.secondaryNodes);
    el.append(subEl);
  }

  return el;
}

/**
 * Paint *items* into an existing *container*, applying the shared `.pulse-kpi-strip` classes
 * and optional compact density modifier (`pulse-kpi-strip--compact` for Overview).
 *
 * @param {Document} doc
 * @param {HTMLElement} container
 * @param {readonly PulseKpiItem[]} items
 * @param {PulseKpiStripOptions} [options]
 * @returns {HTMLElement}
 */
export function paintPulseKpiStrip(doc, container, items, options = {}) {
  container.classList.add("pulse-kpi-strip");
  if (options.density === "compact") {
    container.classList.add("pulse-kpi-strip--compact");
  } else {
    container.classList.remove("pulse-kpi-strip--compact");
  }
  if (options.className) {
    for (const token of options.className.split(/\s+/)) {
      if (token) {
        container.classList.add(token);
      }
    }
  }
  if (options.ariaLabel) {
    container.setAttribute("aria-label", options.ariaLabel);
  }

  /** @type {HTMLElement[]} */
  const cards = [];
  for (const item of items) {
    cards.push(buildPulseKpiCard(doc, item, { itemClassName: options.itemClassName }));
  }
  container.replaceChildren(...cards);
  return container;
}

/**
 * Create and populate a standalone `.pulse-kpi-strip` element for *items*.
 *
 * @param {Document} doc
 * @param {readonly PulseKpiItem[]} items
 * @param {PulseKpiStripOptions} [options]
 * @returns {HTMLDivElement}
 */
export function renderPulseKpiStrip(doc, items, options = {}) {
  const el = doc.createElement("div");
  paintPulseKpiStrip(doc, el, items, options);
  return el;
}
