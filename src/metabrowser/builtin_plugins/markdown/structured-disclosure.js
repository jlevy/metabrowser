/** @typedef {Parameters<MetabrowserPublicSdk["mountStructuredExcerpt"]>[1]} ExcerptOptions */

/**
 * Keep the Markdown placement independent of the shared view. The original
 * summary stays mounted so keyboard focus survives opening and closing.
 * @param {HTMLDetailsElement} details
 * @param {MetabrowserPublicSdk} mb
 * @param {ExcerptOptions} options
 * @param {AbortSignal} lifetime
 * @param {HTMLElement} [fallback]
 */
export function attachStructuredDisclosure(details, mb, options, lifetime, fallback) {
  const summary = /** @type {HTMLElement | null} */ (details.querySelector(":scope > summary"));
  if (!summary || lifetime.aborted) {
    return;
  }
  const trigger = summary;
  details.classList.add("disclosure-native", "disclosure-managed");
  /** @type {((animate: boolean) => void) | undefined} */
  let release;
  /** @type {(() => void) | undefined} */
  let finishClose;
  /** @param {Event} [event] */
  function toggle(event) {
    if (!details.open) {
      release?.(true);
      release = undefined;
      if (fallback && !finishClose) {
        fallback.hidden = false;
      }
      return;
    }
    if (fallback) {
      fallback.hidden = true;
    }
    if (release) {
      return;
    }
    finishClose?.();
    const body = details.ownerDocument.createElement("div");
    body.className = event ? "disclosure-slide disclosure-slide-enter" : "disclosure-slide";
    const clip = details.ownerDocument.createElement("div");
    clip.className = "disclosure-slide-content";
    const content = details.ownerDocument.createElement("div");
    content.className = "managed-disclosure-content";
    clip.append(content);
    body.append(clip);
    details.replaceChildren(trigger, body);
    if (event) {
      body.getAnimations?.();
      body.classList.remove("disclosure-slide-enter");
    }
    let closed = false;
    /** @type {{dispose(): void} | undefined} */
    let handle;
    release = (animate) => {
      closed = true;
      if (body.contains(details.ownerDocument.activeElement)) {
        trigger.focus({ preventScroll: true });
      }
      body.inert = true;
      const dispose = () => {
        handle?.dispose();
        body.remove();
      };
      const flights = animate
        ? body
            .getAnimations?.()
            .filter(
              (flight) =>
                "transitionProperty" in flight &&
                flight.transitionProperty === "grid-template-rows",
            )
        : undefined;
      if (!flights?.length) {
        dispose();
        return;
      }
      // Keep the exiting body only as paint. Reopening or replacing the
      // document releases it synchronously, even if the transition is canceled.
      const finish = () => {
        if (finishClose === finish) {
          finishClose = undefined;
          dispose();
          if (fallback && !details.open) {
            fallback.hidden = false;
          }
        }
      };
      finishClose = finish;
      void Promise.allSettled(flights.map((flight) => flight.finished)).then(finish);
    };
    void mb
      .mountStructuredExcerpt(content, options)
      .then((mounted) => {
        if (closed) {
          mounted.dispose();
        } else {
          handle = mounted;
        }
      })
      .catch((error) => {
        if (!closed) {
          const failure = content.ownerDocument.createElement("div");
          failure.className = "notice-row";
          const notice = content.ownerDocument.createElement("div");
          notice.className = "notice";
          notice.dataset.severity = "warning";
          notice.setAttribute("role", "status");
          console.error("Could not open structured views", error);
          notice.textContent = "The structured views could not be loaded.";
          const action = content.ownerDocument.createElement("button");
          action.type = "button";
          action.className = "btn";
          action.textContent = "View file in Source";
          action.addEventListener(
            "click",
            () => void mb.navigation.open({ path: options.path }, { viewId: "source" }),
          );
          failure.append(notice, action);
          content.replaceChildren(failure);
        }
      });
  }
  details.addEventListener("toggle", toggle);
  lifetime.addEventListener(
    "abort",
    () => {
      details.removeEventListener("toggle", toggle);
      release?.(false);
      finishClose?.();
      if (fallback) {
        fallback.hidden = false;
      }
    },
    { once: true },
  );
  toggle();
}
