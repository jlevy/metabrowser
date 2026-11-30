// The Overview's first layout runs when its deep rollup arrives. On project-10 it
// occupied 43–50 ms before paint (run 46202199649). Keep the same cells as the
// full map, but allow pointer and keyboard input while its geometry is computed.
import { layoutTree } from "./treemap-layout.js";

/** @typedef {Record<string, any>} TreeNode */

/** The registry owns the sort key, including for unrecognized and compound extensions.
 * Send the worker its answers for just the extensions present in this tree.
 * @param {TreeNode} root
 * @param {(ext: string) => string} typeOf
 */
function treeTypes(root, typeOf) {
  const types = new Map();
  const pending = [root];
  while (pending.length) {
    const node = /** @type {TreeNode} */ (pending.pop());
    const extension = (node.type === "dir" ? node.dominant_ext : node.ext) || "";
    if (!types.has(extension)) {
      types.set(extension, typeOf(extension));
    }
    if (Array.isArray(node.children)) {
      for (const child of node.children) {
        pending.push(child);
      }
    }
  }
  return types;
}

export function createCompactLayout() {
  /** @type {Worker | null} */
  let worker = null;
  /** @type {TreeNode | null} */
  let sent = null;
  /** @type {(() => void) | null} */
  let finish = null;
  let painted = Promise.resolve();
  let unavailable = false;

  function dispose() {
    worker?.terminate();
    worker = null;
    sent = null;
    finish?.();
    finish = null;
  }

  function cancel() {
    // A worker doing synchronous geometry cannot receive a cancellation message
    // until it finishes. Terminate only an outstanding job; reuse an idle worker.
    if (finish) {
      dispose();
    }
  }

  /**
   * @param {TreeNode} node
   * @param {{w: number, h: number}} box
   * @param {Record<string, any>} options
   * @param {(ext: string) => string} typeOf
   * @param {(cells: TreeNode[]) => void} publish
   */
  function run(node, box, options, typeOf, publish) {
    const fallback = () => publish(layoutTree(node, box, { ...options, typeOf }));
    if (unavailable) {
      fallback();
      return;
    }
    try {
      worker ??= new Worker(new URL("./treemap-layout-worker.js", import.meta.url), {
        type: "module",
      });
      const current = worker;
      current.onmessage = (event) => {
        if (current !== worker) {
          return;
        }
        const completed = finish;
        finish = null;
        try {
          publish(event.data);
        } finally {
          completed?.();
        }
      };
      current.onerror = current.onmessageerror = () => {
        if (current === worker) {
          const needsLayout = Boolean(finish);
          dispose();
          unavailable = true;
          if (needsLayout) {
            fallback();
          }
        }
      };
      const tree = node === sent ? undefined : { node, types: treeTypes(node, typeOf) };
      painted = new Promise((resolve) => {
        finish = resolve;
      });
      current.postMessage({ tree, box, options });
      sent = node;
    } catch {
      dispose();
      unavailable = true;
      fallback();
    }
  }

  async function whenPainted() {
    // A newer size or measure may supersede the awaited layout.
    while (finish) {
      await painted;
    }
  }

  return { run, cancel, dispose, whenPainted };
}
