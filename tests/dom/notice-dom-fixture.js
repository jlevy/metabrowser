// A stand-in for the few DOM calls the folder views' GitHub notice painter
// (builtin_plugins/folder/github-notice.js) makes: elements with attributes, children, a
// click listener, `closest('[tabindex="-1"]')`, and a document that tracks the focus.
const assert = require("node:assert/strict");

/** A document whose `activeElement` follows `focus()`. */
function createNoticeDocument() {
  const doc = { activeElement: null, createElement: (name) => new NoticeElement(name, doc) };
  return doc;
}

class NoticeElement {
  constructor(tag, doc) {
    this.tag = tag;
    this.children = [];
    this.attributes = new Map();
    this.hidden = false;
    this.textContent = "";
    this.parentNode = null;
    this.ownerDocument = doc;
    this.listeners = new Map();
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  append(...nodes) {
    for (const node of nodes) {
      node.parentNode = this;
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    for (const node of this.children) {
      node.parentNode = null;
    }
    this.children = [];
    this.append(...nodes);
  }
  addEventListener(name, listener) {
    this.listeners.set(name, listener);
  }
  click() {
    this.listeners.get("click")?.();
  }
  closest(selector) {
    assert.equal(selector, '[tabindex="-1"]');
    let node = this;
    while (node !== null && node.getAttribute("tabindex") !== "-1") {
      node = node.parentNode;
    }
    return node;
  }
  focus() {
    this.ownerDocument.activeElement = this;
  }
}

/**
 * A main pane holding one notice slot, as the shell's `#preview-pane` holds a view.
 *
 * @param {ReturnType<typeof createNoticeDocument>} doc
 */
function noticeSlot(doc) {
  const pane = doc.createElement("main");
  pane.setAttribute("tabindex", "-1");
  const slot = doc.createElement("div");
  pane.append(slot);
  return { pane, slot };
}

/** What a painted slot shows: its sentence and button, or null when it is hidden. */
function shown(slot) {
  if (slot.hidden || slot.children.length === 0) {
    return null;
  }
  const [message, button] = slot.children[0].children;
  return {
    message: message.textContent,
    button: button.hidden
      ? null
      : `${button.textContent}${button.getAttribute("aria-disabled") === "true" ? " (held)" : ""}`,
  };
}

module.exports = { createNoticeDocument, noticeSlot, shown };
