// The notice Overview, Pulse, Activity, and Contributors show when GitHub data could not be
// refreshed: what it offers, from the shared refresh-outcome policy, and the one box and
// button that offer it.

const CACHE_CLEAR_ROUTE = "/api/plugin/github/cache-clear";
const RESET_FAILED = "Could not reset saved GitHub data.";

/**
 * @typedef {Readonly<{
 *   actionLabel: "Retry" | "Reset saved data" | null,
 *   actionKind?: "retry" | "reset_data",
 * }>} GitHubNoticeOffer
 * @typedef {Readonly<{
 *   show: boolean,
 *   severity: "warning" | "error" | null,
 *   message: string | null,
 * }> & GitHubNoticeOffer} GitHubNotice
 */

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
      return { actionLabel: "Reset saved data", actionKind: "reset_data" };
    default:
      return { actionLabel: null };
  }
}

/** Discard the repository's saved GitHub data. The server's own words stay out of the page. */
async function resetSavedData() {
  const response = await fetch(CACHE_CLEAR_ROUTE, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: "{}",
  });
  if (!response.ok) {
    throw new Error(RESET_FAILED);
  }
}

/**
 * The painter of one view's notice slot. An unchanged notice keeps its box, so the button's
 * click must hand the button back itself, whatever the answer: a reset that leaves the same
 * failure standing paints nothing.
 *
 * @param {HTMLElement} slot
 * @param {string} className `notice` and the view's own class, which places the box
 */
export function createGitHubNoticePainter(slot, className) {
  const doc = slot.ownerDocument;
  let painted = "";

  /**
   * @param {GitHubNotice} notice
   * @param {(() => Promise<unknown> | undefined) | null} refresh fetches again, or null where
   *   the view has nothing to fetch with
   */
  return function paint(notice, refresh) {
    const signature = JSON.stringify([notice, refresh !== null]);
    if (signature === painted) {
      return;
    }
    painted = signature;
    if (!notice.show || !notice.message) {
      slot.hidden = true;
      slot.replaceChildren();
      return;
    }
    const box = doc.createElement("div");
    box.className = className;
    const failed = notice.severity === "error";
    box.setAttribute("data-severity", failed ? "error" : "warning");
    box.setAttribute("role", failed ? "alert" : "status");
    const message = doc.createElement("span");
    message.textContent = notice.message;
    box.append(message);
    if (notice.actionLabel && refresh !== null) {
      const button = doc.createElement("button");
      button.type = "button";
      button.className = "btn";
      button.textContent = notice.actionLabel;
      button.addEventListener("click", async () => {
        if (button.disabled) {
          return;
        }
        button.disabled = true;
        try {
          if (notice.actionKind === "reset_data") {
            try {
              await resetSavedData();
            } catch {
              message.textContent = RESET_FAILED;
              return;
            }
          }
          await refresh();
        } catch {
          // The view's own subscription paints a refresh's failure.
        } finally {
          button.disabled = false;
        }
      });
      box.append(button);
    }
    slot.replaceChildren(box);
    slot.hidden = false;
  };
}
