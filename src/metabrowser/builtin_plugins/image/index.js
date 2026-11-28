// Image built-in plugin — the raw-file preview for browser image formats.

(() => {
  const mb = window.metabrowser;
  if (!mb) {
    throw new Error("metabrowser image plugin: SDK is unavailable");
  }

  /**
   * @param {HTMLElement} container
   * @param {{path?: unknown}} ctx
   * @returns {{dispose: () => void, ready: Promise<void>}}
   */
  function renderImage(container, ctx) {
    if (typeof ctx?.path !== "string" || !ctx.path) {
      throw new TypeError("image preview requires a non-empty string path");
    }

    const image = container.ownerDocument.createElement("img");
    image.setAttribute("class", "file-image");
    const raw = `/raw?path=${encodeURIComponent(ctx.path)}`;
    image.setAttribute("src", mb.navigation?.rawHref?.(raw) ?? raw);
    // Navigation identity stays the GitPath wire; alt is the display name.
    const route = window.MetabrowserNavigationRoute;
    const alt =
      route && typeof route.displayPath === "function"
        ? route.displayPath(ctx.path, mb.sourceKind())
        : ctx.path;
    image.setAttribute("alt", alt);
    container.replaceChildren(image);

    let disposed = false;
    // The compositor can keep the previous view until the image can paint.
    const ready = image.decode();
    // Cancellation can dispose the handle before the compositor starts awaiting it.
    void ready.catch(() => {});
    return {
      ready,
      dispose() {
        if (disposed) {
          return;
        }
        disposed = true;
        image.remove();
        image.removeAttribute("src");
      },
    };
  }

  mb.registerView("image", "preview", { render: renderImage });
})();
