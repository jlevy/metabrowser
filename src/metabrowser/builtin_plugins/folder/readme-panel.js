/** @param {{raw?: unknown}} context */
export function resolveReadme(context) {
  const raw =
    context.raw && typeof context.raw === "object"
      ? /** @type {Record<string, unknown>} */ (context.raw)
      : {};
  const path = typeof raw.readme_path === "string" ? raw.readme_path : "";
  return path ? Object.freeze({ key: path, data: Object.freeze({ path }) }) : null;
}

/** @param {MetabrowserPublicSdk} mb */
export function createReadmePanel(mb) {
  return Object.freeze({
    label: "README",
    placement: /** @type {const} */ ("content"),
    presentation: /** @type {const} */ ("document"),
    printable: true,
    collapsible: true,
    defaultExpanded: true,
    resolve: resolveReadme,
    /** @param {HTMLElement} container @param {{path?: string, raw?: unknown}} context @param {{path: string}} data @param {{signal?: AbortSignal}} options */
    async mount(container, context, data, options) {
      const value = data;
      // The Markdown plugin's exports (`requires` in manifest.toml); a failed load
      // rejects, and the panel shows its failure.
      const markdown = await mb.plugins.load("markdown");
      if (options.signal?.aborted) {
        return undefined;
      }
      const rendered = /**
        @type {{
          dispose?: () => void,
          ready?: Promise<void>,
          suspend?: () => void,
          resume?: () => void,
          preferDetached?: boolean,
          dependentPaths?: Iterable<string>,
        } | undefined}
      */ (
        markdown.mountRendered(
          container,
          { ...context, kind: "markdown", path: value.path },
          // The README is this page's document, so it keeps its table of contents and
          // its print button as when it is opened as a file, and its fragments are
          // places on the folder's page: an entry scrolls the Overview rather than
          // opening the file. The Overview prints its printable panels, the README.
          { signal: options.signal, pagePath: context.path, printIndicator: true },
        )
      );
      /** @type {Set<string>} */
      const dependentPaths = new Set();
      if (typeof value.path === "string" && value.path) {
        dependentPaths.add(value.path.endsWith("/") ? value.path.slice(0, -1) : value.path);
      }
      const syncDeps = () => {
        if (rendered?.dependentPaths) {
          for (const dep of rendered.dependentPaths) {
            if (typeof dep === "string" && dep) {
              dependentPaths.add(dep);
            }
          }
        }
      };
      syncDeps();
      const ready = Promise.resolve(rendered?.ready).then(() => {
        syncDeps();
      });
      return Object.freeze({
        ready,
        dependentPaths,
        preferDetached: true,
        suspend() {
          rendered?.suspend?.();
        },
        resume() {
          rendered?.resume?.();
        },
        dispose() {
          rendered?.dispose?.();
        },
      });
    },
  });
}
