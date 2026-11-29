// Shared first-draw policy. This small planner loads on demand with structured views;
// it has no DOM, fetches or mutable rendering state.
// UX budgets requested for a page and a Markdown excerpt, in logical rows rather
// than wrapped text lines. Depth matches the existing bounded Values projection.
export const DEFAULT_MAX_DEPTH = 3;
export const STANDALONE = Object.freeze({ maxRows: 32, maxDepth: DEFAULT_MAX_DEPTH });
export const EMBEDDED = Object.freeze({ maxRows: 16, maxDepth: DEFAULT_MAX_DEPTH });

/** @param {MetabrowserStructuredInitialExpansion} policy */
export function normalize(policy) {
  if (typeof policy === "string") {
    if (policy !== "standalone" && policy !== "embedded") {
      throw new RangeError("Unknown initial expansion preset.");
    }
    policy = policy === "standalone" ? STANDALONE : EMBEDDED;
  }
  const maxDepth = policy.maxDepth ?? DEFAULT_MAX_DEPTH;
  if (!Number.isInteger(policy.maxRows) || policy.maxRows < 3) {
    throw new RangeError("Initial expansion maxRows must be an integer of at least 3.");
  }
  if (!Number.isInteger(maxDepth) || maxDepth < 0) {
    throw new RangeError("Initial expansion maxDepth must be a nonnegative integer.");
  }
  return { maxRows: policy.maxRows, maxDepth };
}

/**
 * Open shallow complete pages first, then cheapest siblings, in source order on
 * ties. An adapter returns null for incomplete pages or a page exceeding its bound.
 * The root normally costs one row. Values uses that row for its column header and
 * supplies a forced root page, whose rows and continuation are already visible.
 * No rejected branch is visited below its summary, and no adapter reads remotely.
 * @template T
 * @param {T} root
 * @param {MetabrowserStructuredInitialExpansion} policy
 * @param {(value: T, path: string, bound: number) => {children: {value: T, path: string}[], more?: boolean} | null} page
 * @param {{children: {value: T, path: string}[], more?: boolean}} [rootPage]
 */
export function plan(root, policy, page, rootPage) {
  const { maxRows, maxDepth } = normalize(policy);
  /** @type {Set<string>} */
  const expanded = new Set();
  let rows = 1;
  let level = [{ value: root, path: "$" }];
  let depth = 0;
  if (rootPage) {
    rows += rootPage.children.length + Number(!!rootPage.more);
    expanded.add("$");
    level = rootPage.children;
    depth = 1;
  }
  while (level.length && depth < maxDepth) {
    const candidates = level.flatMap(({ value, path }) => {
      const children = page(value, path, maxRows - 1);
      return children?.children.length
        ? [{ path, ...children, cost: children.children.length + Number(!!children.more) }]
        : [];
    });
    const sourceOrder = [...candidates];
    candidates.sort((a, b) => a.cost - b.cost);
    for (const candidate of candidates) {
      if (rows + candidate.cost > maxRows) {
        continue;
      }
      expanded.add(candidate.path);
      rows += candidate.cost;
    }
    level = sourceOrder.flatMap((candidate) =>
      expanded.has(candidate.path) ? candidate.children : [],
    );
    depth += 1;
  }
  return { expanded, rows };
}

/** @param {unknown} value @param {string} path @param {number} bound */
export function rawPage(value, path, bound) {
  if (!value || typeof value !== "object") {
    return null;
  }
  const keys = Array.isArray(value) ? null : Object.keys(value);
  const count = keys ? keys.length : /** @type {unknown[]} */ (value).length;
  if (count > bound) {
    return null;
  }
  const children = [];
  for (let index = 0; index < count; index += 1) {
    const key = keys ? keys[index] : index;
    children.push({
      path: `${path}/${index}`,
      value: /** @type {Record<string | number, unknown>} */ (value)[key],
    });
  }
  return { children };
}

// The route's depth bound (structured_nodes.py INLINE_DEPTH_MAX). Requests stay
// bounded even when a caller allows more depth in an already parsed Tree value.
export const MAX_PROJECTION_DEPTH = 4;

/** Apply the shared policy before handing the classic renderer its mutable open set.
 * @param {MetabrowserStructuredRawTreeRenderer} render
 */
export function createTreeRenderer(render) {
  /** @type {MetabrowserStructuredRawTreeRenderer} */
  const wrapped = (container, parsed, options = {}) =>
    render(
      container,
      parsed,
      options,
      options.initialExpansion
        ? plan(parsed, options.initialExpansion, rawPage).expanded
        : undefined,
    );
  return wrapped;
}
