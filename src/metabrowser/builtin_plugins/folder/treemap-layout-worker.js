// Loaded on the first complete Overview map. Keep the tree for measure and size
// changes; its geometry and sort keys are the ones the main-thread map uses.
import { layoutTree } from "./treemap-layout.js";

/** @type {{node: Record<string, any>, types: Map<string, string>}} */
let tree;
globalThis.onmessage = (/** @type {MessageEvent} */ { data }) => {
  if (data.tree) {
    tree = data.tree;
  }
  const typeOf = (/** @type {string} */ ext) => tree.types.get(ext) ?? "";
  globalThis.postMessage(layoutTree(tree.node, data.box, { ...data.options, typeOf }));
};
