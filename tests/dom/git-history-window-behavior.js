// Structural checks for the bounded Git history page cache and virtual window.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const failures = [];

function assertEqual(label, actual, expected) {
  const a = JSON.stringify(actual);
  const b = JSON.stringify(expected);
  if (a !== b) {
    failures.push(`${label}: expected ${b} got ${a}`);
  }
}

function assertTrue(label, value) {
  if (!value) {
    failures.push(`${label}: expected true`);
  }
}

const sandbox = { window: {}, console, Number, Math, Map, Object, RangeError, Error };
sandbox.window = sandbox;
vm.createContext(sandbox);
const source = fs.readFileSync(
  path.join(repoRoot, "src/metabrowser/static/git-history-window.js"),
  "utf-8",
);
vm.runInContext(source, sandbox, { filename: "git-history-window.js" });
const historyWindow = sandbox.MetabrowserGitHistoryWindow;

function page(number, dispose) {
  return {
    page: number,
    startOrdinal: number * 250,
    commits: [],
    checkpoint: {
      version: 1,
      priorSwimlanes: [],
      colorIndex: -1,
      headRevision: null,
      scopeFingerprint: "scope",
    },
    pageCursor: `page-${number}`,
    nextCursor: `next-${number}`,
    previousCursor: number === 0 ? null : `page-${number - 1}`,
    dispose,
  };
}

// The decoded cache is exact LRU, never exceeds its configured budget, and
// disposes both evicted and explicitly cleared page ownership.
{
  const disposed = [];
  const cache = historyWindow.createPageCache({ maxPages: 8 });
  for (let i = 0; i < 8; i += 1) {
    cache.put(page(i, () => disposed.push(i)));
  }
  assertEqual("cache: fills to budget", cache.size, 8);
  assertTrue("cache: hit returns the page", cache.get(0)?.page === 0);
  cache.put(page(8, () => disposed.push(8)));
  assertEqual("cache: remains bounded", cache.size, 8);
  assertEqual("cache: hit promoted page zero", cache.keys(), [2, 3, 4, 5, 6, 7, 0, 8]);
  assertEqual("cache: least recently used page disposed", disposed, [1]);
  cache.put(page(0, () => disposed.push(100)));
  assertEqual("cache: replacing a page disposes old ownership", disposed, [1, 0]);
  cache.clear();
  assertEqual("cache: clear drops every decoded page", cache.size, 0);
  assertEqual("cache: clear invokes every remaining disposer", disposed.length, 10);
  cache.dispose();
  cache.dispose();
}

// Teardown gives up every owned page even when one page-specific disposer
// fails. The first error still reaches the caller after the cache is empty.
{
  const disposed = [];
  const cache = historyWindow.createPageCache({ maxPages: 3 });
  cache.put(
    page(0, () => {
      disposed.push(0);
      throw new Error("disposal failed");
    }),
  );
  cache.put(page(1, () => disposed.push(1)));
  let threw = false;
  try {
    cache.dispose();
  } catch {
    threw = true;
  }
  assertTrue("cache: disposal reports the first ownership error", threw);
  assertEqual("cache: disposal attempts every page owner", disposed, [0, 1]);
  assertEqual("cache: failed disposal still empties the cache", cache.size, 0);
  threw = false;
  try {
    cache.get(0);
  } catch {
    threw = true;
  }
  assertTrue("cache: failed disposal still seals the cache", threw);
}

// The measured 22 px model mounts only a bounded viewport plus at most the
// measured overscan on either side. Spacers account for every unmounted row.
{
  const virtual = historyWindow.createVirtualWindow({
    rowHeight: 22,
    maxRows: 256,
    overscanRows: 64,
    rebasePx: 8_000_000,
  });
  virtual.setRowCount(10_000);
  const top = virtual.read(0, 900);
  assertEqual("window: begins at first ordinal", top.start, 0);
  assertTrue("window: top mounts within hard bound", top.end - top.start <= 256);
  assertEqual("window: top spacer is empty", top.topSpacerPx, 0);
  assertEqual(
    "window: top spacers preserve logical height",
    top.topSpacerPx + (top.end - top.start) * 22 + top.bottomSpacerPx,
    top.segmentHeightPx,
  );

  const middle = virtual.read(5_000 * 22, 900);
  assertTrue("window: middle has leading overscan", middle.start < middle.visibleStart);
  assertTrue("window: middle has trailing overscan", middle.end > middle.visibleEnd);
  assertTrue("window: middle stays under row budget", middle.end - middle.start <= 256);
  assertTrue("window: leading overscan is bounded", middle.visibleStart - middle.start <= 64);
  assertTrue("window: trailing overscan is bounded", middle.end - middle.visibleEnd <= 64);
  assertEqual(
    "window: middle spacers preserve logical height",
    middle.topSpacerPx + (middle.end - middle.start) * 22 + middle.bottomSpacerPx,
    middle.segmentHeightPx,
  );
}

// A synthetic small segment forces both forward and backward rebasing. The
// logical row at the viewport top and its intra-row pixel offset do not move.
{
  const virtual = historyWindow.createVirtualWindow({
    rowHeight: 10,
    maxRows: 20,
    overscanRows: 5,
    rebasePx: 1_000,
  });
  virtual.setRowCount(1_000);
  assertEqual(
    "rebase: segment capacity derives from measured pixels",
    virtual.segmentCapacity,
    100,
  );
  const forward = virtual.read(807, 100);
  assertTrue("rebase: forward edge moves the segment", forward.rebased);
  assertEqual("rebase: logical top survives forward rebase", forward.visibleStart, 80);
  assertEqual("rebase: segment height never exceeds budget", forward.segmentHeightPx, 1_000);

  const backward = virtual.read(0, 100);
  assertTrue("rebase: backward edge moves the segment", backward.rebased);
  assertEqual("rebase: earlier logical rows become reachable", backward.visibleStart, 35);

  const targetScroll = virtual.rebaseToOrdinal(900, 100, "center");
  const target = virtual.read(targetScroll, 100);
  assertTrue("rebase: direct target is mounted", target.start <= 900 && 900 < target.end);
  assertTrue(
    "rebase: direct target is visible",
    target.visibleStart <= 900 && 900 < target.visibleEnd,
  );
  virtual.dispose();
  let threw = false;
  try {
    virtual.read(0, 100);
  } catch {
    threw = true;
  }
  assertTrue("rebase: disposed model rejects retained work", threw);
}

// The module has no DOM dependency, so callers are not guaranteed to pass
// real scrollTop values. A non-finite scrollTop reads as the segment top
// instead of producing a NaN range that renders an empty frame.
{
  const virtual = historyWindow.createVirtualWindow({
    rowHeight: 10,
    maxRows: 20,
    overscanRows: 5,
    rebasePx: 1_000,
  });
  virtual.setRowCount(1_000);
  virtual.read(807, 100);
  const guarded = virtual.read(Number.NaN, 100);
  assertTrue(
    "window: NaN scrollTop yields a finite range",
    Number.isFinite(guarded.start) &&
      Number.isFinite(guarded.end) &&
      Number.isFinite(guarded.topSpacerPx) &&
      Number.isFinite(guarded.bottomSpacerPx) &&
      Number.isFinite(guarded.scrollTop),
  );
  const recovered = virtual.read(500, 100);
  assertTrue(
    "window: read after NaN input stays coherent",
    Number.isFinite(recovered.start) && recovered.end >= recovered.start,
  );
  virtual.dispose();
}

// Variable row heights (compact merge runs under "Show merges" off, mb-aw7x):
// spacers + mounted row heights must equal segmentHeightPx, ordinalAtScrollTop must invert
// pixel offsets, and forward/backward rebasing must preserve the logical top row and offset.
{
  const pattern = [22, 10, 22, 8, 8, 22, 6, 6, 6, 6];
  const heights = Array.from({ length: 1_000 }, (_, i) => pattern[i % pattern.length]);
  const prefix = new Int32Array(heights.length + 1);
  for (let i = 0; i < heights.length; i += 1) {
    prefix[i + 1] = prefix[i] + heights[i];
  }
  const getRangeHeight = (from, to) => (to <= from ? 0 : prefix[to] - prefix[from]);
  const findOrdinalAtOffset = (baseStart, pixelOffset, baseEnd) => {
    const basePx = prefix[baseStart];
    const targetPx = basePx + Math.max(0, pixelOffset);
    let lo = baseStart;
    let hi = baseEnd;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (prefix[mid + 1] <= targetPx) {
        lo = mid + 1;
      } else {
        hi = mid;
      }
    }
    return {
      ordinal: lo,
      offsetPx: lo < baseEnd ? targetPx - prefix[lo] : 0,
    };
  };

  const virtual = historyWindow.createVirtualWindow({
    rowHeight: 22,
    maxRows: 24,
    overscanRows: 4,
    rebasePx: 2_200,
    getRowHeight: (ordinal) => heights[ordinal] ?? 22,
    getRangeHeight,
    findOrdinalAtOffset,
  });
  virtual.setRowCount(1_000);
  assertEqual("variable: segmentCapacity stays row-bounded", virtual.segmentCapacity, 100);

  const initial = virtual.read(0, 120);
  assertEqual(
    "variable: initial spacer sum equals segmentHeightPx",
    initial.topSpacerPx + getRangeHeight(initial.start, initial.end) + initial.bottomSpacerPx,
    initial.segmentHeightPx,
  );
  // Check inverse accuracy of ordinalAtScrollTop at several pixel positions.
  for (const ord of [0, 1, 2, 6, 9, 15, 42]) {
    const px = getRangeHeight(initial.segmentStart, ord) + 3;
    const located = virtual.ordinalAtScrollTop(px);
    assertEqual(`variable: ordinalAtScrollTop(${ord})`, located, { ordinal: ord, offsetPx: 3 });
  }

  // Forward rebase near the end of segment [0, 100): logical row & intra-row offset survive.
  const triggerPx = getRangeHeight(0, 82) + 4;
  const forward = virtual.read(triggerPx, 120);
  assertTrue("variable: forward scroll triggers rebase", forward.rebased);
  assertEqual("variable: forward rebase preserves visibleStart", forward.visibleStart, 82);
  assertEqual(
    "variable: forward rebase spacer sum equals segmentHeightPx",
    forward.topSpacerPx + getRangeHeight(forward.start, forward.end) + forward.bottomSpacerPx,
    forward.segmentHeightPx,
  );
  assertEqual(
    "variable: forward rebase preserves intra-row offset",
    virtual.ordinalAtScrollTop(forward.scrollTop),
    { ordinal: 82, offsetPx: 4 },
  );

  // Direct rebaseToOrdinal with start / center / end aligns target inside the visible window.
  for (const align of ["start", "center", "end"]) {
    const scroll = virtual.rebaseToOrdinal(650, 120, align);
    const frame = virtual.read(scroll, 120);
    assertTrue(
      `variable: rebaseToOrdinal(${align}) mounts target`,
      frame.start <= 650 && 650 < frame.end,
    );
    assertTrue(
      `variable: rebaseToOrdinal(${align}) makes target visible`,
      frame.visibleStart <= 650 && 650 < frame.visibleEnd,
    );
    assertEqual(
      `variable: rebaseToOrdinal(${align}) spacer sum exact`,
      frame.topSpacerPx + getRangeHeight(frame.start, frame.end) + frame.bottomSpacerPx,
      frame.segmentHeightPx,
    );
  }
  virtual.dispose();
}

// Review A4 regression tests:
// 1. Dense 6 px compact merge runs with a viewport taller than 22 px-estimated rows still
//    advance past segment 0 and never march backward when read repeatedly at constant scroll.
// 2. Crossing a 22 px -> 6 px density boundary does not cause repeated rebases on consecutive
//    1-row scrolls (row-based trigger and row-based centering stay in one unit).
{
  const allCompact = Array.from({ length: 500 }, () => 6);
  const compactRange = (from, to) => (to <= from ? 0 : (to - from) * 6);
  const compactLocate = (baseStart, offset, baseEnd) => {
    const step = Math.floor(Math.max(0, offset) / 6);
    const ordinal = Math.min(baseEnd, baseStart + step);
    return { ordinal, offsetPx: ordinal < baseEnd ? Math.max(0, offset) - step * 6 : 0 };
  };
  const dense = historyWindow.createVirtualWindow({
    rowHeight: 22,
    maxRows: 80,
    overscanRows: 4,
    rebasePx: 2_200,
    getRowHeight: (ord) => allCompact[ord] ?? 6,
    getRangeHeight: compactRange,
    findOrdinalAtOffset: compactLocate,
  });
  dense.setRowCount(500);
  // Scrolling to bottom of segment 0 (600 px - 360 px = 240 px) MUST rebase forward past row 0.
  const bottomScroll = dense.read(240, 360);
  assertTrue(
    "A4 dense: scrolling to bottom of compact segment rebases forward",
    bottomScroll.rebased,
  );
  assertTrue("A4 dense: segmentStart advances beyond 0", bottomScroll.segmentStart > 0);
  // Repeated read at a mid-list target must never march backward.
  const midScroll = dense.rebaseToOrdinal(250, 360, "start");
  const firstRead = dense.read(midScroll, 360);
  const secondRead = dense.read(firstRead.scrollTop, 360);
  assertEqual(
    "A4 dense: repeated read at constant scroll stays pinned at ordinal 250",
    [firstRead.visibleStart, secondRead.visibleStart],
    [250, 250],
  );
  dense.dispose();

  // Density boundary: first 150 rows 22 px, next 350 rows 6 px. Stepping 1 row at a time
  // across the transition should rebase at most once (not on every consecutive step).
  const boundaryHeights = Array.from({ length: 500 }, (_, i) => (i < 150 ? 22 : 6));
  const bPrefix = new Int32Array(boundaryHeights.length + 1);
  for (let i = 0; i < boundaryHeights.length; i += 1) {
    bPrefix[i + 1] = bPrefix[i] + boundaryHeights[i];
  }
  const bRange = (from, to) => (to <= from ? 0 : bPrefix[to] - bPrefix[from]);
  const bLocate = (baseStart, offset, baseEnd) => {
    const target = bPrefix[baseStart] + Math.max(0, offset);
    let lo = baseStart;
    let hi = baseEnd;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (bPrefix[mid + 1] <= target) {
        lo = mid + 1;
      } else {
        hi = mid;
      }
    }
    return { ordinal: lo, offsetPx: lo < baseEnd ? target - bPrefix[lo] : 0 };
  };
  const boundary = historyWindow.createVirtualWindow({
    rowHeight: 22,
    maxRows: 24,
    overscanRows: 4,
    rebasePx: 2_200,
    getRowHeight: (ord) => boundaryHeights[ord] ?? 22,
    getRangeHeight: bRange,
    findOrdinalAtOffset: bLocate,
  });
  boundary.setRowCount(500);
  let curScroll = boundary.rebaseToOrdinal(145, 120, "start");
  let rebaseCount = 0;
  for (let step = 0; step < 12; step += 1) {
    const frame = boundary.read(curScroll, 120);
    if (frame.rebased) {
      rebaseCount += 1;
    }
    curScroll = frame.scrollTop + boundaryHeights[frame.visibleStart];
  }
  assertTrue(
    `A4 boundary: stepping 12 rows across 22px->6px rebases at most once (got ${rebaseCount})`,
    rebaseCount <= 1,
  );
  boundary.dispose();
}

if (failures.length) {
  console.error(failures.join("\n"));
  process.exit(1);
}
console.log("OK git history window behavior");
