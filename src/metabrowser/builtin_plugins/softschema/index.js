// Collection choices and index status around the shared Table view.
export {};

const mb = window.metabrowser;
if (!mb) {
  throw new Error("metabrowser softschema plugin: SDK is unavailable");
}

/** @typedef {{id: string, label: string, count: number}} CollectionTable */
/** @typedef {{root: string, state: string, generation: string, complete: boolean, paths_checked: number, summary: {problems: {code: string}[]} | null, tables: CollectionTable[]}} CollectionAnswer */
/** @typedef {typeof import("../table/index.js")} TableExports */
/** @typedef {(host: HTMLElement, value: unknown) => ({dispose?: () => void} | undefined)} RenderRecordValue */

const INDEXING = "Indexing the collection";
const INDEX_POLL_MS = 350;
const REFRESH_POLL_MS = 3000;

/** @param {{code: string}[]} problems @param {(n: number) => string} count */
function coverageWarning(problems, count) {
  let entryLimit = false;
  let byteLimit = false;
  let oversized = 0;
  let unreadable = 0;
  let unreadableNames = 0;
  for (const { code } of problems) {
    switch (code) {
      case "entry_limit":
        entryLimit = true;
        break;
      case "total_byte_limit":
        byteLimit = true;
        break;
      case "file_too_large":
        oversized++;
        break;
      case "entry_unreadable":
      case "file_unreadable":
      case "directory_unreadable":
      case "object_unavailable":
        unreadable++;
        break;
      case "non_utf8_path":
        unreadableNames++;
        break;
    }
  }
  const reasons = [];
  if (entryLimit) {
    reasons.push("the scan reached its file and folder limit");
  }
  if (byteLimit) {
    reasons.push("the scan reached its total size limit");
  }
  if (oversized) {
    reasons.push(
      `${count(oversized)} ${oversized === 1 ? "file was" : "files were"} too large to read`,
    );
  }
  if (unreadable) {
    reasons.push(`${count(unreadable)} ${unreadable === 1 ? "path" : "paths"} could not be read`);
  }
  if (unreadableNames) {
    reasons.push(
      `${count(unreadableNames)} ${unreadableNames === 1 ? "path name" : "path names"} could not be read`,
    );
  }
  return reasons.length
    ? `Some records may be missing because ${new Intl.ListFormat("en").format(reasons)}.`
    : "Some records may be missing because the scan did not finish.";
}

mb.registerView("folder", "table", {
  render(container, ctx) {
    const path = ctx.path ?? "";
    const abort = new AbortController();
    /** @type {ReturnType<TableExports["mountTable"]> | null} */
    let mounted = null;
    let shown = "";
    let generation = "";
    let warningGeneration = "";
    let warning = "";
    /** @type {ReturnType<typeof setTimeout> | undefined} */
    let timer;
    /** @type {CollectionAnswer | null} */
    let current = null;
    /** @type {Promise<TableExports> | null} */
    let tableAssets = null;
    /** @type {RenderRecordValue | null} */
    let renderRecordValue = null;
    /** @type {string | null} */
    let catalogGeneration = null;
    let revision = 0;
    const initial = mb.createLoadingProgress("missing", INDEXING);
    const progress = document.createElement("span");
    progress.className = "index-progress mb-delayed-loading";
    progress.setAttribute("role", "status");
    progress.hidden = true;
    const status = document.createElement("p");
    status.className = "table-status";
    status.setAttribute("role", "status");
    status.hidden = true;
    const content = document.createElement("div");
    content.className = "table-view-mount";
    container.replaceChildren(initial, progress, status, content);

    /** @param {{path: string, query: string}} target */
    function open(target) {
      void mb.navigation.open(target, { viewId: "table" }).then(show).catch(showFailure);
    }

    /** @param {string} id */
    function tableAddress(id) {
      return { path, query: new URLSearchParams({ table: id }).toString() };
    }

    function loadTable() {
      tableAssets ??= /** @type {Promise<TableExports>} */ (mb.plugins.load("table"));
      return tableAssets;
    }

    /** @param {CollectionAnswer} view @param {TableExports["renderTableCatalog"]} renderTableCatalog */
    function list(view, renderTableCatalog) {
      renderTableCatalog(content, [
        {
          title: "Tables",
          rows: view.tables.map((item) => {
            const target = tableAddress(item.id);
            const count = `${view.complete ? "" : "≥"}${mb.formatInteger(item.count)}`;
            return {
              label: item.label,
              estimate: `${count} ${item.count === 1 && view.complete ? "record" : "records"}`,
              href: mb.navigation.href(target),
              open: () => open(target),
            };
          }),
        },
      ]);
    }

    async function show() {
      const view = current;
      const address = mb.navigation.current();
      if (
        !view ||
        !address ||
        address.path.replace(/\/$/, "") !== path.replace(/\/$/, "") ||
        abort.signal.aborted
      ) {
        return;
      }
      const table = new URLSearchParams(address.query).get("table");
      const selected = view.tables.find((item) => item.id === table);
      const seq = ++revision;
      if (mounted && selected && shown === selected.id) {
        return;
      }
      if (!selected && !mounted && catalogGeneration === view.generation) {
        return;
      }
      if (!selected) {
        mounted?.dispose();
        mounted = null;
        shown = "";
        if (view.tables.length) {
          const { renderTableCatalog } = await loadTable();
          if (seq !== revision || abort.signal.aborted || suspended) {
            return;
          }
          list(view, renderTableCatalog);
        } else {
          content.replaceChildren();
        }
        catalogGeneration = view.generation;
        return;
      }
      const tablePromise = loadTable();
      if (renderRecordValue === null) {
        const [, structured] = await Promise.all([tablePromise, mb.plugins.load("structured")]);
        renderRecordValue = structured.renderRecordValue;
      }
      const { mountTable } = await tablePromise;
      if (seq !== revision || abort.signal.aborted || suspended) {
        return;
      }
      mounted?.dispose();
      catalogGeneration = null;
      shown = selected.id;
      mounted = mountTable(content, {
        path,
        table: selected.id,
        collectionRoot: view.root,
        catalogAddress: tableAddress(""),
        openCollectionAddress: open,
        renderJson: renderRecordValue,
      });
    }

    /** @param {string} message @param {"warning" | "error"} [severity] */
    function setStatus(message, severity) {
      if (status.textContent !== message) {
        status.textContent = message;
      }
      status.classList.toggle("notice", severity !== undefined);
      if (severity) {
        status.dataset.severity = severity;
      } else {
        delete status.dataset.severity;
      }
      status.hidden = !message;
    }

    function showFailure() {
      if (!abort.signal.aborted) {
        initial.hidden = true;
        progress.hidden = true;
        setStatus("The collection could not be read.", "error");
      }
    }

    let suspended = false;
    let pollGeneration = 0;

    async function refresh() {
      const gen = pollGeneration;
      try {
        const answer = /** @type {CollectionAnswer} */ (
          /** @type {unknown} */ (
            await mb.fetchPluginData("softschema", "collection", { path }, { signal: abort.signal })
          )
        );
        if (abort.signal.aborted || suspended || gen !== pollGeneration) {
          return;
        }
        current = answer;
        const cold = answer.state === "indexing" && answer.summary === null;
        initial.hidden = !cold;
        const checked = answer.paths_checked;
        const paths = checked === 1 ? "path" : "paths";
        const count = cold && checked > 0 ? `${mb.formatInteger(checked)} ${paths} checked` : "";
        progress.hidden = count === "";
        if (progress.textContent !== count) {
          progress.textContent = count;
        }
        if (answer.state === "failed") {
          setStatus("The collection index could not be refreshed.", "error");
        } else if (cold) {
          setStatus("");
        } else if (!answer.complete) {
          if (!warning || warningGeneration !== answer.generation) {
            warning = coverageWarning(answer.summary?.problems ?? [], mb.formatInteger);
            warningGeneration = answer.generation;
          }
          setStatus(warning, "warning");
        } else {
          setStatus(answer.tables.length ? "" : "No SoftSchema records in this folder.");
        }
        const previousMount = mounted;
        await show();
        if (abort.signal.aborted || suspended || gen !== pollGeneration) {
          return;
        }
        if (generation && generation !== answer.generation && mounted === previousMount) {
          await mounted?.refresh({ generation: answer.generation });
        }
        if (abort.signal.aborted || suspended || gen !== pollGeneration) {
          return;
        }
        generation = answer.generation;
        clearTimeout(timer);
        timer = setTimeout(
          () => void refresh(),
          answer.state === "indexing" ? INDEX_POLL_MS : REFRESH_POLL_MS,
        );
      } catch {
        if (!suspended && !abort.signal.aborted && gen === pollGeneration) {
          showFailure();
        }
      }
    }

    const onPopState = () => {
      if (!suspended) {
        void show().catch(showFailure);
      }
    };
    window.addEventListener("popstate", onPopState);
    void refresh();
    return {
      suspend() {
        if (suspended || abort.signal.aborted) {
          return;
        }
        suspended = true;
        pollGeneration += 1;
        revision += 1;
        clearTimeout(timer);
        timer = undefined;
        window.removeEventListener("popstate", onPopState);
        mounted?.suspend?.();
      },
      resume() {
        if (!suspended || abort.signal.aborted) {
          return;
        }
        suspended = false;
        pollGeneration += 1;
        window.addEventListener("popstate", onPopState);
        mounted?.resume?.();
        void refresh();
      },
      dispose() {
        suspended = false;
        pollGeneration += 1;
        abort.abort();
        revision += 1;
        clearTimeout(timer);
        timer = undefined;
        window.removeEventListener("popstate", onPopState);
        mounted?.dispose();
      },
    };
  },
});
