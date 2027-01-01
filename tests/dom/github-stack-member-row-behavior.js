// stackMemberRow, the one builder of a pull request's fields (github/stack-member-row.js),
// run without a browser on the production module: what each layout shows for a pull request
// with and without a stack place and an author, and that a field that is absent draws neither
// itself nor the dot before it, however the row got there.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.attributes = new Map();
    this.children = [];
    this.parentNode = null;
    this.hidden = false;
    this.dataset = {};
    this.classList = {
      add: (name) => this.setAttribute("class", [this.className, name].filter(Boolean).join(" ")),
    };
  }
  get className() {
    return this.getAttribute("class") ?? "";
  }
  set className(value) {
    this.setAttribute("class", value);
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
  append(...nodes) {
    for (const node of nodes) {
      if (typeof node !== "string") {
        node.remove();
        node.parentNode = this;
      }
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    for (const child of this.children) {
      if (typeof child !== "string") {
        child.parentNode = null;
      }
    }
    this.children = [];
    this.append(...nodes);
  }
  insertBefore(node, before) {
    node.remove();
    node.parentNode = this;
    this.children.splice(this.children.indexOf(before), 0, node);
  }
  remove() {
    if (this.parentNode !== null) {
      this.parentNode.children = this.parentNode.children.filter((child) => child !== this);
      this.parentNode = null;
    }
  }
  get textContent() {
    return this.children
      .map((child) => (typeof child === "string" ? child : child.textContent))
      .join("");
  }
  set textContent(value) {
    this.replaceChildren(...(value === "" ? [] : [String(value)]));
  }
}

globalThis.document = {
  createElement: (tag) => new Element(tag),
  importNode: (node) => node,
};
globalThis.DOMParser = class {
  parseFromString() {
    return { body: { firstElementChild: null } };
  }
};

// The DOM order inside `.github-pull-row-copy` floats `#N` inline-end on line 1 before the
// title and inline details so wrapped lines span the full width below (`mb-892r`).
const ORDER = ["number", "title", "place", "by"];

// What a reader meets, in order: each field the row draws, by the layout's name for it, and
// each dot. A hidden node draws nothing; a field drawn empty still counts, as its element is
// on the line; a dot inside a field is met before the field's own words.
const tokens = (link, layout) => {
  const fieldOf = new Map(ORDER.map((name) => [layout[name], name]));
  const met = [];
  const walk = (node, pending) => {
    if (typeof node === "string") {
      const text = node.trim();
      if (text === "·") {
        met.push("·");
      } else if (text !== "" && pending.name !== null && !pending.met) {
        met.push(pending.name);
        pending.met = true;
      }
      return;
    }
    if (node.hidden || node.className.split(" ").includes("sr-only")) {
      return;
    }
    const name = fieldOf.get(node.className);
    const own = name === undefined ? pending : { name, met: false };
    for (const child of node.children) {
      walk(child, own);
    }
    if (own !== pending && !own.met) {
      met.push(own.name);
    }
  };
  walk(link, { name: null, met: true });
  return met;
};

(async () => {
  const module = await import(
    pathToFileURL(
      path.resolve(__dirname, "../../src/metabrowser/builtin_plugins/github/stack-member-row.js"),
    ).href
  );
  const { MEMBER_LINE, PULLS_RUN, stackMemberRow } = module;
  const titleNodes = (title) => [title];
  const identity = (login) => {
    const element = new Element("span");
    element.textContent = login;
    return element;
  };
  const member = (place, author) => ({
    number: 455,
    place,
    title: "feat: one order",
    state: "open",
    author: author === null ? null : { login: author, avatar: null },
  });
  const given = (line) =>
    ORDER.filter(
      (name) => (name === "place" ? line.place : name === "by" ? line.author : 1) !== null,
    );
  // Each case: the members shown one after another; the row is read after the last.
  const cases = {
    placed: [member("14/15", "jlevy")],
    noPlace: [member(null, "jlevy")],
    noAuthor: [member("14/15", null)],
    neither: [member(null, null)],
    placeLost: [member("14/15", "jlevy"), member(null, "jlevy")],
    placeFound: [member(null, "jlevy"), member("2/3", "jlevy")],
    authorLost: [member("2/3", "jlevy"), member("2/3", null)],
  };
  const draw = (layout, members) => {
    const sidebar = layout === PULLS_RUN;
    const link = new Element(sidebar ? "span" : "a");
    const row = stackMemberRow(link, titleNodes, identity, layout);
    for (const line of members) {
      row.show(line);
    }
    if (sidebar) {
      assert.equal(
        row.end.parentNode,
        row.copy,
        "the sidebar floats the number inside row 1's flow-root copy block",
      );
      assert.equal(row.by.parentNode, null, "the sidebar places the author avatar on row 2");
      return {
        heading: tokens(link, layout),
        by: tokens(row.by, layout),
      };
    }
    return { heading: tokens(link, layout), by: [] };
  };
  let drawings = 0;
  for (const [name, members] of Object.entries(cases)) {
    const last = members.at(-1);
    const memberDraw = draw(MEMBER_LINE, members);
    const sidebarDraw = draw(PULLS_RUN, members);
    drawings += 2;

    // MEMBER_LINE: title, optional · place, optional · by, and upper-right #N (no dot before #N).
    const met = memberDraw.heading;
    const said = `${name}: ${met.join(" ")}`;
    assert.ok(
      met[0] !== "·" &&
        met.at(-1) !== "·" &&
        met.every((token, at) => token !== "·" || met[at + 1] !== "·"),
      said,
    );
    const after = met.slice(met.indexOf("title") + 1);
    const dotted = after
      .map((token, at) => (token === "·" ? null : after[at - 1] === "·"))
      .filter((dot) => dot !== null);
    assert.deepEqual(
      dotted,
      dotted.map((_, at) => after.filter((token) => token !== "·")[at] !== "number"),
      said,
    );
    assert.deepEqual(
      met.filter((token) => token !== "·"),
      given(last),
      said,
    );
    assert.deepEqual(memberDraw, draw(MEMBER_LINE, [last]), said);

    // PULLS_RUN: row 1 floats upper-right #N before title; detached row.by holds author without a dot.
    assert.deepEqual(sidebarDraw.heading, ["number", "title"], `${name}: sidebar heading`);
    assert.deepEqual(
      sidebarDraw.by,
      last.author === null ? [] : ["by"],
      `${name}: sidebar row 2 author`,
    );
    assert.deepEqual(sidebarDraw, draw(PULLS_RUN, [last]), `${name}: sidebar idempotent`);
  }
  console.log(
    JSON.stringify({
      cases: Object.keys(cases).length,
      drawings,
      dotsSitBetweenFields: true,
      absentFieldsDrawNothing: true,
      fieldsKeepTheOneOrder: true,
      changedRowsReadAsDrawn: true,
      layoutsAgree: true,
    }),
  );
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
