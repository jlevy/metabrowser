// The notice Overview, Pulse, Activity, and Contributors show when GitHub data could not be
// refreshed: what it offers, from the shared refresh-outcome policy, and the one box and
// button that offer it. "Reset saved data" is the page's one reset
// (`metabrowser.savedGitHubData`, static/plugin-sdk-views.js), which every surface that
// shows saved GitHub data answers, so a press here asks nothing of this view's own.

/**
 * @typedef {Readonly<{
 *   actionLabel: string | null,
 *   actionKind?: "retry" | "reset_data",
 * }>} GitHubNoticeOffer
 * @typedef {Readonly<{
 *   show: boolean,
 *   severity: "warning" | "error" | null,
 *   message: string | null,
 * }> & GitHubNoticeOffer} GitHubNotice
 */

/** @type {GitHubNotice} */
const NO_NOTICE = Object.freeze({ show: false, severity: null, message: null, actionLabel: null });

/** @returns {Pick<MetabrowserSavedGitHubData, "label" | "failed">} */
function savedDataCopy() {
  const reset = globalThis.window?.metabrowser?.savedGitHubData;
  if (!reset) {
    throw new Error("window.metabrowser.savedGitHubData is not loaded");
  }
  return reset;
}

/**
 * What a notice offers for its outcome's policy action.
 *
 * @param {string | null | undefined} action
 * @returns {GitHubNoticeOffer}
 */
export function noticeOffer(action) {
  switch (action) {
    case "retry":
      return { actionLabel: "Retry", actionKind: "retry" };
    case "reset_data":
      return { actionLabel: savedDataCopy().label, actionKind: "reset_data" };
    default:
      return { actionLabel: null };
  }
}

/**
 * A notice's Retry for a projection handle: an explicit refresh, or null where the view has
 * no handle to refresh with.
 *
 * @param {MetabrowserProjectionHandle | null} handle
 * @returns {(() => Promise<unknown>) | null}
 */
export function retryWith(handle) {
  return handle === null ? null : () => handle.refresh({ retry: true });
}

/**
 * The painter of one view's notice slot. The box, its sentence, and its button are kept
 * from paint to paint, so a keyboard press keeps the focus on the button while the answer
 * comes, and the button is held with `aria-disabled` rather than `disabled`, which would
 * drop the focus. What the slot shows is the painter's state: the notice, whether a press
 * is answering, and the failure a reset said, which stands until the next press or another
 * notice. The button comes back after every answer. When the button goes with the focus on
 * it, the focus moves to the nearest `tabindex="-1"` ancestor, the main pane
 * (`#preview-pane`, the shell's focus fallback).
 *
 * @param {HTMLElement} slot
 * @param {string} className `notice` and the view's own class, which places the box
 * @param {Pick<MetabrowserSavedGitHubData, "reset" | "failed">} savedData the page's reset
 */
export function createGitHubNoticePainter(slot, className, savedData) {
  const doc = slot.ownerDocument;
  const box = doc.createElement("div");
  box.className = className;
  const message = doc.createElement("span");
  const button = doc.createElement("button");
  button.type = "button";
  button.className = "btn";
  box.append(message, button);

  let notice = NO_NOTICE;
  /** @type {(() => Promise<unknown> | undefined) | null} */
  let refresh = null;
  let answering = false;
  /** @type {string | null} */
  let failure = null;
  let painted = "";

  button.addEventListener("click", () => {
    void press();
  });

  async function press() {
    const kind = notice.actionKind;
    const retry = refresh;
    if (answering || button.hidden || kind === undefined || retry === null) {
      return;
    }
    answering = true;
    failure = null;
    draw();
    /** @type {string | null} */
    let failed = null;
    try {
      if (kind === "reset_data") {
        if (!(await savedData.reset())) {
          failed = savedData.failed;
        }
      } else {
        await retry();
      }
    } catch {
      // The view's own subscription paints a refresh's failure.
    } finally {
      answering = false;
      failure = failed;
      draw();
    }
  }

  function draw() {
    const signature = JSON.stringify([notice, refresh !== null, answering, failure]);
    if (signature === painted) {
      return;
    }
    painted = signature;
    const focused = doc.activeElement === button;
    const offered = Boolean(notice.actionLabel) && refresh !== null;
    if (!notice.show || !notice.message) {
      slot.hidden = true;
      slot.replaceChildren();
    } else {
      const failedNotice = notice.severity === "error";
      box.setAttribute("data-severity", failedNotice ? "error" : "warning");
      box.setAttribute("role", failedNotice ? "alert" : "status");
      message.textContent = failure ?? notice.message;
      button.hidden = !offered;
      button.textContent = notice.actionLabel ?? "";
      button.setAttribute("aria-disabled", String(answering));
      if (box.parentNode !== slot) {
        slot.replaceChildren(box);
      }
      slot.hidden = false;
    }
    if (focused && (slot.hidden || !offered)) {
      /** @type {HTMLElement | null} */ (slot.closest('[tabindex="-1"]'))?.focus({
        preventScroll: true,
      });
    }
  }

  /**
   * @param {GitHubNotice} next
   * @param {(() => Promise<unknown> | undefined) | null} nextRefresh fetches again, or null
   *   where the view has nothing to fetch with
   */
  return function paint(next, nextRefresh) {
    if (JSON.stringify(next) !== JSON.stringify(notice)) {
      failure = null;
    }
    notice = next;
    refresh = nextRefresh;
    draw();
  };
}
