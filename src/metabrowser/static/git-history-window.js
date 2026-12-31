// Bounded client state for the Git history panel.
//
// The server owns the unbounded history walk. This module owns only the
// browser working set: a fixed-size decoded-page cache and a fixed-height
// viewport model whose physical scroll segment never approaches the browser's
// element-height clamp. It deliberately has no DOM or network dependency, so
// the structural bounds can be tested without timing-sensitive browser work.
//
// Coordinate contract: every `scrollTop` this module accepts and returns is
// relative to the *first history row*, not to whatever element scrolls. The
// signatures accept a bare number and cannot enforce that, so the caller owns
// the conversion: `git-panel.js` renders a header tally above the list inside
// the shared `#tree-content` scroller and subtracts its height on the way in,
// adding it back before assigning `scrollTop`. Pass a raw scroller offset and
// the window resolves the wrong logical row and rebases to the wrong pixel —
// quietly, because overscan hides the first symptom.

(() => {
  /** @param {number} value @param {number} minimum @param {number} maximum */
  function clamp(value, minimum, maximum) {
    return Math.max(minimum, Math.min(maximum, value));
  }

  /**
   * @param {unknown} value
   * @param {string} name
   * @param {{minimum?: number, allowZero?: boolean}} [options]
   * @returns {number}
   */
  function integer(value, name, options = {}) {
    const minimum = options.minimum ?? (options.allowZero ? 0 : 1);
    if (!Number.isSafeInteger(value) || Number(value) < minimum) {
      throw new RangeError(`${name} must be a safe integer >= ${minimum}`);
    }
    return Number(value);
  }

  /**
   * @param {{maxPages: number, onEvict?: (page: MetabrowserGitHistoryPage) => void}} options
   * @returns {MetabrowserGitHistoryPageCache}
   */
  function createPageCache(options) {
    const maxPages = integer(options.maxPages, "maxPages");
    /** @type {Map<number, MetabrowserGitHistoryPage>} */
    const pages = new Map();
    let disposed = false;

    /** @param {MetabrowserGitHistoryPage} page */
    function disposePage(page) {
      try {
        page.dispose?.();
      } finally {
        options.onEvict?.(page);
      }
    }

    function assertLive() {
      if (disposed) {
        throw new Error("Git history page cache is disposed");
      }
    }

    /** @param {number} pageNumber */
    function get(pageNumber) {
      assertLive();
      const key = integer(pageNumber, "page", { allowZero: true });
      const page = pages.get(key);
      if (!page) {
        return null;
      }
      pages.delete(key);
      pages.set(key, page);
      return page;
    }

    /** @param {number} pageNumber */
    function peek(pageNumber) {
      assertLive();
      const key = integer(pageNumber, "page", { allowZero: true });
      return pages.get(key) ?? null;
    }

    /** @param {MetabrowserGitHistoryPage} page */
    function put(page) {
      assertLive();
      const key = integer(page.page, "page", { allowZero: true });
      const existing = pages.get(key);
      if (existing && existing !== page) {
        disposePage(existing);
      }
      pages.delete(key);
      pages.set(key, page);
      while (pages.size > maxPages) {
        const oldest = pages.entries().next().value;
        if (!oldest) {
          break;
        }
        pages.delete(oldest[0]);
        disposePage(oldest[1]);
      }
      return page;
    }

    /** @param {number} pageNumber */
    function remove(pageNumber) {
      assertLive();
      const key = integer(pageNumber, "page", { allowZero: true });
      const page = pages.get(key);
      if (!page) {
        return false;
      }
      pages.delete(key);
      disposePage(page);
      return true;
    }

    function clear() {
      assertLive();
      const ownedPages = Array.from(pages.values());
      pages.clear();
      let firstError = null;
      for (const page of ownedPages) {
        try {
          disposePage(page);
        } catch (error) {
          firstError ??= error;
        }
      }
      if (firstError) {
        throw firstError;
      }
    }

    function dispose() {
      if (disposed) {
        return;
      }
      const ownedPages = Array.from(pages.values());
      pages.clear();
      disposed = true;
      let firstError = null;
      for (const page of ownedPages) {
        try {
          disposePage(page);
        } catch (error) {
          firstError ??= error;
        }
      }
      if (firstError) {
        throw firstError;
      }
    }

    return Object.freeze({
      get,
      peek,
      put,
      remove,
      clear,
      dispose,
      get size() {
        return pages.size;
      },
      keys: () => Array.from(pages.keys()),
    });
  }

  /**
   * @param {{
   *   rowHeight: number,
   *   maxRows: number,
   *   overscanRows: number,
   *   rebasePx: number,
   *   getRowHeight?: (ordinal: number) => number,
   *   getRangeHeight?: (startOrdinal: number, endOrdinal: number) => number,
   *   findOrdinalAtOffset?: (segmentStart: number, pixelOffset: number, segmentEnd: number) => {ordinal: number, offsetPx: number},
   * }} options
   * @returns {MetabrowserGitHistoryVirtualWindow}
   */
  function createVirtualWindow(options) {
    const rowHeight = integer(options.rowHeight, "rowHeight");
    const maxRows = integer(options.maxRows, "maxRows");
    const overscanRows = integer(options.overscanRows, "overscanRows", { allowZero: true });
    const rebasePx = integer(options.rebasePx, "rebasePx");
    const customRowHeight =
      typeof options.getRowHeight === "function" ? options.getRowHeight : null;
    const customRangeHeight =
      typeof options.getRangeHeight === "function" ? options.getRangeHeight : null;
    const customFindOrdinal =
      typeof options.findOrdinalAtOffset === "function" ? options.findOrdinalAtOffset : null;
    const hasVariableHeights =
      customRowHeight !== null || customRangeHeight !== null || customFindOrdinal !== null;
    const segmentCapacity = Math.floor(rebasePx / rowHeight);
    if (segmentCapacity < maxRows) {
      throw new RangeError("rebasePx must hold at least maxRows fixed-height rows");
    }

    let rowCount = 0;
    let segmentStart = 0;
    let disposed = false;

    function assertLive() {
      if (disposed) {
        throw new Error("Git history virtual window is disposed");
      }
    }

    /** @param {number} ordinal */
    function heightOf(ordinal) {
      if (!customRowHeight) {
        return rowHeight;
      }
      const h = customRowHeight(ordinal);
      return Number.isFinite(h) && h > 0 ? h : rowHeight;
    }

    /** @param {number} from @param {number} to */
    function rangeHeight(from, to) {
      if (to <= from) {
        return 0;
      }
      if (!hasVariableHeights) {
        return (to - from) * rowHeight;
      }
      if (customRangeHeight) {
        return customRangeHeight(from, to);
      }
      let total = 0;
      for (let i = from; i < to; i += 1) {
        total += heightOf(i);
      }
      return total;
    }

    /**
     * Resolve *pixelOffset* inside `[baseStart, baseEnd)` to its row ordinal and intra-row offset.
     * @param {number} baseStart
     * @param {number} pixelOffset
     * @param {number} baseEnd
     * @returns {{ordinal: number, offsetPx: number}}
     */
    function locateOffset(baseStart, pixelOffset, baseEnd) {
      const clampedOffset = Math.max(0, pixelOffset);
      if (baseEnd <= baseStart) {
        return { ordinal: baseStart, offsetPx: 0 };
      }
      if (!hasVariableHeights) {
        const step = Math.floor(clampedOffset / rowHeight);
        const ordinal = clamp(baseStart + step, baseStart, baseEnd);
        return {
          ordinal,
          offsetPx: ordinal < baseEnd ? clampedOffset - (ordinal - baseStart) * rowHeight : 0,
        };
      }
      if (customFindOrdinal) {
        return customFindOrdinal(baseStart, clampedOffset, baseEnd);
      }
      let acc = 0;
      for (let i = baseStart; i < baseEnd; i += 1) {
        const h = heightOf(i);
        if (clampedOffset < acc + h) {
          return { ordinal: i, offsetPx: clampedOffset - acc };
        }
        acc += h;
      }
      return { ordinal: baseEnd, offsetPx: 0 };
    }

    /** @param {number} nextCount */
    function setRowCount(nextCount) {
      assertLive();
      rowCount = integer(nextCount, "rowCount", { allowZero: true });
      const segmentRows = Math.min(rowCount, segmentCapacity);
      segmentStart = clamp(segmentStart, 0, Math.max(0, rowCount - segmentRows));
    }

    /**
     * @param {number} scrollTop
     * @param {number} viewportHeight
     * @returns {{scrollTop: number, rebased: boolean}}
     */
    function maybeRebase(scrollTop, viewportHeight) {
      const segmentRows = Math.min(rowCount, segmentCapacity);
      if (segmentRows === 0 || rowCount <= segmentCapacity) {
        if (segmentStart !== 0) {
          segmentStart = 0;
          return { scrollTop: Math.max(0, scrollTop), rebased: true };
        }
        return { scrollTop: Math.max(0, scrollTop), rebased: false };
      }

      const segmentEnd = segmentStart + segmentRows;
      const segmentHeight = rangeHeight(segmentStart, segmentEnd);
      const boundedScrollTop = clamp(scrollTop, 0, Math.max(0, segmentHeight - viewportHeight));
      const located = locateOffset(segmentStart, boundedScrollTop, segmentEnd);
      const logicalTop = Math.min(located.ordinal, segmentEnd - 1);
      const pixelOffset = located.offsetPx;
      let nearEarlierEdge;
      let nearLaterEdge;
      let visibleRows;
      if (!hasVariableHeights) {
        const lowerTrigger = segmentHeight * 0.25;
        const upperTrigger = segmentHeight * 0.75;
        nearEarlierEdge = segmentStart > 0 && boundedScrollTop < lowerTrigger;
        nearLaterEdge = segmentEnd < rowCount && boundedScrollTop + viewportHeight > upperTrigger;
        visibleRows = Math.max(1, Math.ceil(viewportHeight / rowHeight));
      } else {
        let acc = -pixelOffset;
        let visibleEnd = logicalTop;
        while (visibleEnd < segmentEnd && acc < viewportHeight) {
          acc += heightOf(visibleEnd);
          visibleEnd += 1;
        }
        visibleRows = Math.max(1, visibleEnd - logicalTop);
        // Trigger and recenter both in row units so crossing a 22 px <-> 6 px compact-merge
        // density boundary cannot place the recentered row outside [25%, 75%] (A4).
        const lowerRow = segmentStart + Math.floor(segmentRows * 0.25);
        const upperRow = segmentStart + Math.ceil(segmentRows * 0.75);
        nearEarlierEdge = segmentStart > 0 && logicalTop < lowerRow;
        nearLaterEdge =
          segmentEnd < rowCount &&
          (visibleEnd > upperRow || boundedScrollTop + viewportHeight >= segmentHeight - 1);
      }
      if (!nearEarlierEdge && !nearLaterEdge) {
        return { scrollTop: boundedScrollTop, rebased: false };
      }

      let targetStart = clamp(
        logicalTop - Math.floor((segmentRows - visibleRows) / 2),
        0,
        rowCount - segmentRows,
      );
      if (
        hasVariableHeights &&
        targetStart + segmentRows < rowCount &&
        rangeHeight(logicalTop, targetStart + segmentRows) < viewportHeight
      ) {
        // Ensure at least one viewport of rows sits below logicalTop in the new segment so
        // read()'s scrollTop clamp never pushes logicalTop backward on dense compact runs.
        targetStart = clamp(logicalTop, 0, rowCount - segmentRows);
      }
      if (targetStart === segmentStart) {
        return { scrollTop: boundedScrollTop, rebased: false };
      }
      segmentStart = targetStart;
      return {
        scrollTop: rangeHeight(segmentStart, logicalTop) + pixelOffset,
        rebased: true,
      };
    }

    /**
     * @param {number} scrollTop
     * @param {number} viewportHeight
     * @returns {MetabrowserGitHistoryWindowRange}
     */
    function read(scrollTop, viewportHeight) {
      assertLive();
      const height = Math.max(rowHeight, Number.isFinite(viewportHeight) ? viewportHeight : 0);
      const top = Math.max(0, Number.isFinite(scrollTop) ? scrollTop : 0);
      const rebase = maybeRebase(top, height);
      const segmentRows = Math.min(rowCount, segmentCapacity);
      const segmentEnd = segmentStart + segmentRows;
      const segmentHeightPx = rangeHeight(segmentStart, segmentEnd);
      const localScrollTop = clamp(rebase.scrollTop, 0, Math.max(0, segmentHeightPx - height));
      const startLoc = locateOffset(segmentStart, localScrollTop, segmentEnd);
      const visibleStart = clamp(startLoc.ordinal, segmentStart, segmentEnd);
      let visibleEnd;
      if (!hasVariableHeights) {
        const unclampedVisibleEnd = segmentStart + Math.ceil((localScrollTop + height) / rowHeight);
        visibleEnd = clamp(
          unclampedVisibleEnd,
          visibleStart,
          Math.min(segmentEnd, visibleStart + maxRows),
        );
      } else {
        const endCap = Math.min(segmentEnd, visibleStart + maxRows);
        let acc = -startLoc.offsetPx;
        let cursor = visibleStart;
        while (cursor < endCap && acc < height) {
          acc += heightOf(cursor);
          cursor += 1;
        }
        visibleEnd = cursor;
      }
      const visibleRows = visibleEnd - visibleStart;
      const extraBudget = Math.max(0, maxRows - Math.min(maxRows, visibleRows));
      let before = Math.min(overscanRows, Math.floor(extraBudget / 2), visibleStart - segmentStart);
      let after = Math.min(overscanRows, extraBudget - before, segmentEnd - visibleEnd);
      const unused = extraBudget - before - after;
      if (unused > 0) {
        const beforeRoom = visibleStart - segmentStart - before;
        const moreBefore = Math.min(unused, beforeRoom, overscanRows - before);
        before += moreBefore;
        after += Math.min(
          unused - moreBefore,
          segmentEnd - visibleEnd - after,
          overscanRows - after,
        );
      }
      const start = visibleStart - before;
      const end = Math.min(segmentEnd, visibleEnd + after, start + maxRows);

      return Object.freeze({
        start,
        end,
        visibleStart,
        visibleEnd,
        segmentStart,
        segmentEnd,
        segmentHeightPx,
        topSpacerPx: rangeHeight(segmentStart, start),
        bottomSpacerPx: rangeHeight(end, segmentEnd),
        scrollTop: localScrollTop,
        rebased: rebase.rebased,
      });
    }

    /**
     * Resolve a scroll offset relative to the first history row into its logical ordinal
     * and intra-row pixel offset inside the active segment.
     *
     * @param {number} scrollTop
     * @returns {{ordinal: number, offsetPx: number}}
     */
    function ordinalAtScrollTop(scrollTop) {
      assertLive();
      const segmentRows = Math.min(rowCount, segmentCapacity);
      if (segmentRows === 0) {
        return { ordinal: 0, offsetPx: 0 };
      }
      const segmentEnd = segmentStart + segmentRows;
      const top = Math.max(0, Number.isFinite(scrollTop) ? scrollTop : 0);
      const located = locateOffset(segmentStart, top, segmentEnd);
      const ordinal = clamp(located.ordinal, 0, rowCount - 1);
      return { ordinal, offsetPx: located.ordinal < segmentEnd ? located.offsetPx : 0 };
    }

    /**
     * Move the physical segment so *ordinal* is mounted, and return the
     * scroll offset that shows it. This is a mutator: an out-of-segment
     * target repositions the window, so the caller must apply the
     * returned offset rather than treating the call as a coordinate
     * query.
     *
     * @param {number} ordinal
     * @param {number} viewportHeight
     * @param {"nearest" | "start" | "center" | "end"} [align]
     */
    function rebaseToOrdinal(ordinal, viewportHeight, align = "nearest") {
      assertLive();
      if (rowCount === 0) {
        return 0;
      }
      const target = clamp(integer(ordinal, "ordinal", { allowZero: true }), 0, rowCount - 1);
      const segmentRows = Math.min(rowCount, segmentCapacity);
      const height = Math.max(rowHeight, viewportHeight);
      if (target < segmentStart || target >= segmentStart + segmentRows) {
        let visibleRows = Math.max(1, Math.ceil(height / rowHeight));
        if (hasVariableHeights) {
          let acc = 0;
          let cursor = target;
          while (cursor < rowCount && cursor < target + segmentRows && acc < height) {
            acc += heightOf(cursor);
            cursor += 1;
          }
          visibleRows = Math.max(1, cursor - target);
        }
        segmentStart = clamp(
          target - Math.floor((segmentRows - visibleRows) / 2),
          0,
          Math.max(0, rowCount - segmentRows),
        );
      }
      if (
        hasVariableHeights &&
        align === "start" &&
        segmentStart + segmentRows < rowCount &&
        rangeHeight(target, segmentStart + segmentRows) < height
      ) {
        segmentStart = clamp(target, 0, Math.max(0, rowCount - segmentRows));
      }
      const segmentEnd = segmentStart + segmentRows;
      const rowTop = rangeHeight(segmentStart, target);
      const targetHeight = heightOf(target);
      const maximum = Math.max(0, rangeHeight(segmentStart, segmentEnd) - height);
      if (align === "start") {
        return clamp(rowTop, 0, maximum);
      }
      if (align === "center") {
        return clamp(rowTop - (height - targetHeight) / 2, 0, maximum);
      }
      if (align === "end") {
        return clamp(rowTop - height + targetHeight, 0, maximum);
      }
      return clamp(rowTop, 0, maximum);
    }

    function dispose() {
      disposed = true;
      rowCount = 0;
      segmentStart = 0;
    }

    return Object.freeze({
      read,
      setRowCount,
      rebaseToOrdinal,
      ordinalAtScrollTop,
      dispose,
      get rowCount() {
        return rowCount;
      },
      get segmentCapacity() {
        return segmentCapacity;
      },
    });
  }

  /**
   * What a failed history page request means for the panel.
   *
   * `stale`: the server's `history_stale` answer. The refs the walk was
   * fingerprinted by moved -- a mirror refresh, or another tab switching the
   * served pin -- so the rows on screen describe history as it was. Replaying a
   * different walk under them would move the reader silently; the panel says the
   * history changed and offers to reload it.
   * `recover`: the server session expired or no longer matches the cursor, with
   * nothing changed, so rebuilding the walk restores the same rows.
   * `failed`: anything else, and any failure of the first page, retried in place.
   * That includes the guard's `pin_changed`: another tab switched the served
   * revision, or a followed branch moved, so the page's revision is no longer
   * served. The rows on screen stay, and the page's freshness row offers the
   * reload (static/source-pin-guard.js); rebuilding the walk would be refused the
   * same way, and the rows were gone.
   *
   * @param {{status: number, code: string | null, initial: boolean}} failure
   * @returns {"stale" | "recover" | "failed"}
   */
  function classifyPageFailure(failure) {
    if (failure.initial) {
      return "failed";
    }
    if (failure.status === 409 && failure.code === "history_stale") {
      return "stale";
    }
    if (failure.status === 409 && failure.code === "pin_changed") {
      return "failed";
    }
    if (failure.status === 400 || failure.status === 409 || failure.status === 410) {
      return "recover";
    }
    return "failed";
  }

  window.MetabrowserGitHistoryWindow = Object.freeze({
    classifyPageFailure,
    createPageCache,
    createVirtualWindow,
  });
})();
