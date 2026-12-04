// Loaded with the PR page, on demand. Compare the content it draws, excluding cache
// generations, freshness ages, rendered-Markdown arrivals, and navigation remounts.

/** @typedef {import("./pull-page.js").PullModel} PullModel */

/**
 * The regions changed between two full records of the same displayed page. A preview
 * becoming a full record establishes a baseline; its first discussion and checks are
 * initial content rather than live updates.
 * @param {PullModel | null} before
 * @param {PullModel} next
 */
export function livePullChanges(before, next) {
  const headers = new Set(/** @type {string[]} */ ([]));
  const events = new Set(/** @type {string[]} */ ([]));
  const threads = new Set(/** @type {string[]} */ ([]));
  const checks = new Set(/** @type {number[]} */ ([]));
  let description = false;
  const previous = before?.pull;
  const pull = next.pull;
  const changed = (/** @type {unknown} */ left, /** @type {unknown} */ right) =>
    JSON.stringify(left) !== JSON.stringify(right);
  if (
    before === null ||
    previous == null ||
    pull === null ||
    before.corePreview ||
    next.corePreview ||
    before.number !== next.number ||
    before.tab !== next.tab
  ) {
    return { headers, description, events, threads, checks };
  }
  if (changed([previous.title, previous.state], [pull.title, pull.state])) {
    headers.add("title");
  }
  if (
    changed(
      [previous.state, previous.action, previous.actor],
      [pull.state, pull.action, pull.actor],
    )
  ) {
    headers.add("state");
  }
  const branches = (/** @type {NonNullable<PullModel["pull"]>} */ item) => [
    item.head,
    item.headRef,
    item.headRepository,
    item.base,
    item.baseRef,
    item.baseRepository,
  ];
  if (changed(branches(previous), branches(pull))) {
    headers.add("branches");
  }
  if (changed(previous.labels, pull.labels)) {
    headers.add("labels");
  }
  const readiness = (/** @type {PullModel} */ model) =>
    model.readiness === null || model.readiness === undefined
      ? null
      : [model.readiness.verdict, model.readiness.tone, model.readiness.label];
  if (before.readiness != null && changed(readiness(before), readiness(next))) {
    headers.add("readiness");
  }
  if (next.tab === "") {
    description = changed([previous.text, previous.truncated], [pull.text, pull.truncated]);
    const held = new Map(before.timeline.map((item) => [`${item.kind}/${item.id}`, item]));
    for (const item of next.timeline) {
      const key = `${item.kind}/${item.id}`;
      if (changed(held.get(key), item)) {
        events.add(key);
      }
    }
    const comments = new Map(before.reviewComments.map((item) => [item.part, item]));
    for (const item of next.reviewComments) {
      if (changed(comments.get(item.part), item)) {
        threads.add(item.part);
      }
    }
  }
  if (
    next.tab === "checks" &&
    before.checks !== null &&
    !before.checks.listing &&
    next.checks !== null
  ) {
    /** Match unchanged rendered checks before marking new ones: status sorting can
     * move same-name siblings, and identical signatures still have distinct counts.
     * @type {Map<string, number>} */
    const held = new Map();
    for (const item of before.checks.items) {
      const signature = JSON.stringify(item);
      held.set(signature, (held.get(signature) ?? 0) + 1);
    }
    for (const [at, item] of next.checks.items.entries()) {
      const signature = JSON.stringify(item);
      const remaining = held.get(signature) ?? 0;
      if (remaining === 0) {
        checks.add(at);
      } else {
        held.set(signature, remaining - 1);
      }
    }
  }
  return { headers, description, events, threads, checks };
}
