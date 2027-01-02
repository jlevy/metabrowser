// Register the Tail view without fetching its renderer until the Tail tab opens.
const mb = window.metabrowser;

/** @type {WeakMap<HTMLElement, AbortController>} */
const mounts = new WeakMap();
for (const kind of ["text", "unknown-jsonl", "agent-log"]) {
  mb.registerView(kind, "tail", {
    async render(container, ctx) {
      mounts.get(container)?.abort();
      const controller = new AbortController();
      mounts.set(container, controller);
      const { mount } = await import("./tail-view.js");
      if (!controller.signal.aborted) {
        await mount(mb, container, ctx, controller.signal);
      }
    },
    dispose(container) {
      mounts.get(container)?.abort();
      mounts.delete(container);
    },
  });
}

export {};
