// Built-in Code Analysis plugin entry point.
// Loads lazily on tab activation so the shell pays zero eager startup bytes.

const mb = window.metabrowser;
if (!mb) {
  throw new Error("metabrowser code-analysis plugin: SDK is unavailable");
}

mb.registerView("folder", "code", {
  render(container) {
    container.textContent = "";
    const notice = document.createElement("div");
    notice.className = "notice";
    notice.textContent = "Code Analysis view is initializing.";
    container.append(notice);
    return {
      dispose() {
        container.textContent = "";
      },
    };
  },
});

export {};
