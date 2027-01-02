// Behavioural checks for static/filter-controls.js: the selection
// semantics that separate single- from multi-select, and the markup
// contract the stylesheet keys off.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");

const menuChevron = '<svg class="toggle-chevron" data-test-icon="shared-chevron"></svg>';
const sandbox = {
  console: { warn() {} },
  JSON,
  String,
  Array,
  Object,
  MetabrowserIcons: { toggle: menuChevron },
  metabrowser: {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

const source = fs.readFileSync(
  path.join(repoRoot, "src/metabrowser/static/filter-controls.js"),
  "utf-8",
);
vm.runInContext(source, sandbox, { filename: "filter-controls.js" });
// The closing every menu has, which a dropdown's Escape and outside press reach, as the
// shell's tools load it.
vm.runInContext(
  fs.readFileSync(path.join(repoRoot, "src/metabrowser/static/menus.js"), "utf-8"),
  sandbox,
  { filename: "menus.js" },
);

const fc = sandbox.metabrowser.filterControls;
const failures = [];

assertEqual("filter controls join the plugin SDK", sandbox.metabrowser.filterControls, fc);

function assertEqual(label, actual, expected) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    failures.push(`${label}: expected ${JSON.stringify(expected)} got ${JSON.stringify(actual)}`);
  }
}

function assertContains(label, haystack, needle) {
  if (String(haystack).indexOf(needle) === -1) {
    failures.push(`${label}: ${JSON.stringify(needle)} not found in ${JSON.stringify(haystack)}`);
  }
}

function assertMissing(label, haystack, needle) {
  if (String(haystack).indexOf(needle) !== -1) {
    failures.push(`${label}: ${JSON.stringify(needle)} unexpectedly present`);
  }
}

// ── Selection semantics ────────────────────────────────────────

assertEqual("single-select replaces the current value", fc.nextSelection("one", "a", "b"), "b");
assertEqual(
  "single-select re-picking the same value is idempotent",
  fc.nextSelection("one", "a", "a"),
  "a",
);

assertEqual("multi-select adds to an empty set", fc.nextSelection("many", null, "a"), ["a"]);
assertEqual("multi-select accumulates", fc.nextSelection("many", ["a"], "b"), ["a", "b"]);
assertEqual("multi-select toggles off", fc.nextSelection("many", ["a", "b"], "a"), ["b"]);
// Empty and null both mean "no constraint", so they must normalize to
// one value or activeCount would report a filter nobody set.
assertEqual(
  "emptying a multi-select normalizes to null",
  fc.nextSelection("many", ["a"], "a"),
  null,
);

assertEqual("isSelected on a scalar", fc.isSelected("a", "a"), true);
assertEqual("isSelected on a list", fc.isSelected(["a", "b"], "b"), true);
assertEqual("isSelected rejects a miss", fc.isSelected(["a"], "b"), false);

// ── Markup contract ────────────────────────────────────────────

const single = fc.groupHtml({
  key: "recency",
  select: "one",
  label: "Modified within",
  options: [
    { value: "all", label: "All" },
    { value: "1h", label: "1h" },
  ],
  value: "1h",
});
assertContains("single-select group is a radiogroup", single, 'role="radiogroup"');
assertContains("single-select group declares its variant", single, 'data-select="one"');
assertContains("single-row groups default to joined layout", single, 'data-layout="joined"');
assertContains("segments are radios", single, 'role="radio"');
assertContains(
  "the active segment is checked",
  single,
  'data-chip-value="1h" role="radio" aria-checked="true"',
);
assertContains(
  "the inactive segment is not",
  single,
  'data-chip-value="all" role="radio" aria-checked="false"',
);
// Roving tabindex: the group is one tab stop.
assertContains("the active segment is the tab stop", single, 'aria-checked="true" tabindex="0"');
assertContains("inactive segments are skipped", single, 'aria-checked="false" tabindex="-1"');
assertMissing("single-select does not use aria-pressed", single, "aria-pressed");
assertMissing("single-select enables the check mark by default", single, "data-check=");

const singleCheckTrue = fc.groupHtml({
  key: "recency",
  select: "one",
  label: "Modified within",
  showCheck: true,
  options: [{ value: "all", label: "All" }],
  value: "all",
});
assertMissing("showCheck: true omits data-check=off on groups", singleCheckTrue, "data-check=");

const singleCheckOff = fc.groupHtml({
  key: "recency",
  select: "one",
  label: "Modified within",
  showCheck: false,
  options: [{ value: "all", label: "All" }],
  value: "all",
});
assertContains(
  "showCheck: false emits data-check=off on single-select groups",
  singleCheckOff,
  'data-select="one" data-layout="joined" data-check="off"',
);

const multi = fc.groupHtml({
  key: "types",
  select: "many",
  layout: "wrap",
  label: "File type",
  options: [
    { value: "ft-md", label: "md", className: "chip-ft ft-md" },
    { value: "ft-code", label: "code", className: "chip-ft ft-code" },
  ],
  value: ["ft-md"],
});
assertContains("multi-select group is a plain group", multi, 'role="group"');
assertContains("multi-select group declares its variant", multi, 'data-select="many"');
assertContains("long multi-select groups declare wrapped layout", multi, 'data-layout="wrap"');
assertContains("selected chips are pressed", multi, 'data-chip-value="ft-md" aria-pressed="true"');
assertContains("unselected chips are not", multi, 'data-chip-value="ft-code" aria-pressed="false"');
assertContains("type chips carry their file-type class", multi, 'class="chip chip-ft ft-md"');
assertMissing("multi-select does not use radio semantics", multi, 'role="radio"');
// Every multi-select chip is independently reachable.
assertMissing("multi-select chips are not roving", multi, "tabindex");
assertMissing("multi-select enables the check mark by default", multi, "data-check=");
const multiCheckOff = fc.groupHtml({
  key: "traffic",
  select: "many",
  layout: "wrap",
  label: "Traffic",
  showCheck: false,
  options: [{ value: "api", label: "API" }],
  value: ["api"],
});
assertContains(
  "showCheck: false emits data-check=off on multi-select groups",
  multiCheckOff,
  'data-select="many" data-layout="wrap" data-check="off"',
);

const toggle = fc.toggleHtml({ key: "showIgnored", label: "Gitignored", pressed: false, badge: 3 });
assertContains("a toggle is a pressed button", toggle, 'aria-pressed="false"');
assertMissing("a text toggle enables the check mark by default", toggle, "data-check=");
assertMissing(
  "showCheck: true omits data-check=off on text toggles",
  fc.toggleHtml({ key: "showIgnored", label: "Gitignored", pressed: true, showCheck: true }),
  "data-check=",
);
assertContains(
  "showCheck: false emits data-check=off on text toggles",
  fc.toggleHtml({ key: "showIgnored", label: "Gitignored", pressed: true, showCheck: false }),
  'class="chip chip-toggle" data-check="off"',
);
assertContains("a toggle can carry a count", toggle, '<span class="chip-badge">3</span>');
assertMissing(
  "a zero count renders nothing",
  fc.toggleHtml({ key: "showIgnored", label: "Gitignored", badge: 0 }),
  "chip-badge",
);

const tallied = fc.groupHtml({
  key: "state",
  select: "one",
  layout: "joined",
  label: "State",
  options: [
    { value: "open", label: "Open", tally: 23 },
    { value: "closed", label: "Closed", tally: "1,237" },
    { value: "all", label: "All" },
  ],
  value: "open",
});
assertContains(
  "a chip option tally uses the shared control-tally span with a semantic leading space",
  tallied,
  '>Open<span class="control-tally"> 23</span></button>',
);
assertContains(
  "string tallies pass through formatted inside control-tally",
  tallied,
  '>Closed<span class="control-tally"> 1,237</span></button>',
);
assertContains("options without a tally emit no control-tally span", tallied, ">All</button>");

// Icon variant: every icon-only control in the app is the same
// control, so this renders on .icon-btn rather than as a pill with a
// glyph in it. A glyph says nothing to a screen reader, so the
// accessible name is not optional — it describes the action, not the
// icon.
const iconToggle = fc.toggleHtml({
  key: "drawer",
  icon: "<svg></svg>",
  className: "filter-drawer-toggle",
  pressed: true,
  badge: 2,
  showCheck: false,
  ariaLabel: "Hide more filters (2 active)",
});
assertContains("the icon variant uses the icon-btn primitive", iconToggle, 'class="icon-btn');
assertMissing("the icon variant is not a pill", iconToggle, "chip-toggle");
assertMissing("the icon variant ignores showCheck", iconToggle, "data-check=");
assertContains("the icon variant carries its glyph", iconToggle, "<svg></svg>");
assertContains(
  "the icon variant names itself",
  iconToggle,
  'aria-label="Hide more filters (2 active)"',
);
// The badge rides outside the button: .icon-btn is a fixed box built
// to hold exactly one glyph.
assertContains(
  "the badge precedes the button",
  iconToggle,
  '<span class="chip-badge">2</span><button',
);

// Chips and groups are buttons, never hidden inputs — one state
// mechanism for anything that carries a filter *value*.
for (const [label, html] of [
  ["single-select", single],
  ["multi-select", multi],
  ["toggle", toggle],
]) {
  assertMissing(`${label} uses buttons, not checkboxes`, html, "<input");
}

// The one deliberate exception: a boolean whose polarity has to be
// legible. "Show ignored" with a tick says which way it points;
// a pressed pill reading "Gitignored" does not.
const check = fc.checkHtml({ key: "showIgnored", label: "Show ignored", checked: true });
assertContains("a check is a real checkbox", check, '<input type="checkbox"');
assertContains("it carries its key", check, 'data-chip-check="showIgnored"');
assertContains("a checked box reports it", check, "checked>");
assertContains("the label states the polarity", check, "<span>Show ignored</span>");
assertMissing(
  "an unchecked box has no checked attribute",
  fc.checkHtml({ key: "showIgnored", label: "Show ignored" }),
  "checked>",
);

// ── Multi-select dropdown ──────────────────────────────────────

const menuOptions = [
  { value: ".py", label: ".py", count: 156, icon: "<svg id='py'></svg>", iconClass: "ft-code" },
  { value: ".md", label: ".md", count: 33, icon: "<svg id='md'></svg>", iconClass: "ft-md" },
];
const menuClosed = fc.menuGroupHtml({
  key: "types",
  label: "File extension",
  options: menuOptions,
  value: null,
  anyLabel: "Any type",
  menuId: "m",
});
assertContains("closed menu reports its state", menuClosed, 'aria-expanded="false"');
// The trigger has to answer "what is filtered?" without being opened.
assertContains("no selection summarises as the any-label", menuClosed, ">Any type<");
assertContains("menu triggers use the shared disclosure chevron", menuClosed, menuChevron);
assertMissing("menu triggers do not use a text caret", menuClosed, "⌄");
assertContains("the any row is checked when nothing is picked", menuClosed, "data-chip-any");
assertContains("rows are checkbox menu items", menuClosed, 'role="menuitemcheckbox"');
assertContains("rows carry their tally", menuClosed, '<span class="chip-menu-count">156</span>');
// The icon identifies the type, the way it does on a tree row; the
// ft-* class on it supplies the subtype hue. The label stays plain so
// eight tinted rows do not fight the check mark for the eye.
assertContains("rows carry the file-type icon", menuClosed, "<svg id='py'></svg>");
assertContains("the icon carries the subtype hue", menuClosed, 'class="menu-item-icon ft-code"');
assertMissing("row labels are not tinted", menuClosed, 'class="menu-item-label ft-');

const menuOne = fc.menuGroupHtml({
  key: "types",
  label: "File extension",
  options: menuOptions,
  value: [".py"],
  anyLabel: "Any type",
  open: true,
  menuId: "m",
});
assertContains("open menu reports its state", menuOne, 'aria-expanded="true"');
assertContains("a single pick shows as itself", menuOne, ">.py<");
assertContains(
  "the picked row is checked",
  menuOne,
  'aria-checked="true" data-chip-key="types" data-chip-value=".py"',
);
// The any row goes unchecked once a real value is picked.
assertContains(
  "the any row clears",
  menuOne,
  'aria-checked="false" data-chip-key="types" data-chip-any',
);

const menuMany = fc.menuGroupHtml({
  key: "types",
  label: "File extension",
  options: menuOptions,
  value: [".py", ".md"],
  anyLabel: "Any type",
  menuId: "m",
});
// Several picks summarise as "first +n" rather than overflowing the
// 300px pane with a comma list.
assertContains("several picks summarise compactly", menuMany, ">.py +1<");

// Single-select dropdown: a scalar value and radio rows. Getting the
// role wrong is the same failure the chip groups guard against — the
// control would not say which kind it is.
const menuOne1 = fc.menuGroupHtml({
  key: "recency",
  select: "one",
  label: "Modified within",
  options: [
    { value: "live", label: "Live" },
    { value: "7d", label: "Past week" },
  ],
  value: "7d",
  anyLabel: "Any age",
  anyValue: "all",
  menuId: "r",
});
assertContains("single-select rows are radios", menuOne1, 'role="menuitemradio"');
assertMissing("single-select rows are not checkboxes", menuOne1, "menuitemcheckbox");
assertContains("the trigger names the choice", menuOne1, ">Past week<");
assertContains(
  "the chosen row is checked",
  menuOne1,
  'aria-checked="true" data-chip-key="recency" data-chip-value="7d"',
);

// The any-row is checked when the scalar sits at its default, so the
// menu never shows a dimension as constrained when it is not.
const menuOneAny = fc.menuGroupHtml({
  key: "recency",
  select: "one",
  label: "Modified within",
  options: [{ value: "live", label: "Live" }],
  value: "all",
  anyLabel: "Any age",
  anyValue: "all",
  menuId: "r",
});
assertContains("the default reads as the any-label", menuOneAny, ">Any age<");

// Age rows wear the tree's freshness ramp, so the menu is the legend
// for the colours in the listing below it.
const menuAged = fc.menuGroupHtml({
  key: "recency",
  select: "one",
  label: "Modified within",
  options: [
    {
      value: "live",
      label: "Live",
      ageClass: "age-live",
      tip: "Files modified in the past 90 seconds",
      count: 12,
    },
    { value: "1h", label: "Past hour", ageClass: "age-min" },
  ],
  value: "all",
  anyLabel: "Any age",
  anyValue: "all",
  menuId: "r",
});
assertContains(
  "age-menu Live uses the shared freshest colour",
  menuAged,
  "chip-menu-item age-live",
);
assertMissing("age rows use text color without a marker", menuAged, "file-age-marker");
assertContains(
  "live explains its exact cutoff",
  menuAged,
  'data-tip-text="Files modified in the past 90 seconds"',
);
assertContains("the hour row takes the under-an-hour colour", menuAged, "chip-menu-item age-min");
assertContains(
  "age rows carry the same tally as file-type rows",
  menuAged,
  '<span class="chip-menu-count">12</span>',
);
assertContains(
  "the any row is checked at the default",
  menuOneAny,
  'aria-checked="true" data-chip-key="recency" data-chip-any',
);

// ── Menu presets ───────────────────────────────────────────────

const PRESETS = [
  { id: "docs", label: "Docs", values: [".md", "readme"], count: 34 },
  { id: "code", label: "Code", values: [".py", ".ts"], count: 159 },
];
const menuPresets = fc.menuGroupHtml({
  key: "types",
  label: "File extension",
  options: menuOptions,
  presets: PRESETS,
  value: null,
  anyLabel: "Any type",
  menuId: "m",
});
assertContains("presets render above the raw list", menuPresets, 'data-chip-preset="docs"');
assertContains("presets are separated from the extensions", menuPresets, "menu-separator");
assertContains(
  "presets carry the same tally as extension rows",
  menuPresets,
  '<span class="chip-menu-count">34</span>',
);
// A half-covered group must not claim to be on.
assertContains(
  "an unselected preset is unchecked",
  menuPresets,
  'aria-checked="false" data-chip-key="types" data-chip-preset="docs"',
);

const menuHalfPreset = fc.menuGroupHtml({
  key: "types",
  label: "File extension",
  options: menuOptions,
  presets: PRESETS,
  value: [".md"],
  anyLabel: "Any type",
  menuId: "m",
});
assertContains(
  "a partially covered preset stays unchecked",
  menuHalfPreset,
  'aria-checked="false" data-chip-key="types" data-chip-preset="docs"',
);

const menuFullPreset = fc.menuGroupHtml({
  key: "types",
  label: "File extension",
  options: menuOptions,
  presets: PRESETS,
  value: [".md", "readme"],
  anyLabel: "Any type",
  menuId: "m",
});
assertContains(
  "a fully covered preset is checked",
  menuFullPreset,
  'aria-checked="true" data-chip-key="types" data-chip-preset="docs"',
);
// The user picked "Docs"; say Docs rather than ".md +1".
assertContains("an exact preset names the trigger", menuFullPreset, ">Docs<");

const menuSections = fc.menuGroupHtml({
  key: "types",
  label: "File type",
  options: menuOptions,
  presetSections: [
    { id: "categories", label: "Groups", presets: PRESETS },
    {
      id: "families",
      label: "Code",
      // The category's icon, as markup from the shell's icon registry.
      icon: '<svg class="category-icon"></svg>',
      presets: [
        { id: "family:javascript", label: "JavaScript", values: [".js", ".mjs"], count: 10 },
      ],
    },
  ],
  value: [".js", ".mjs"],
  anyLabel: "Any type",
  menuId: "m",
});
assertContains(
  "preset sections keep category and family tiers distinct",
  menuSections,
  'data-chip-menu-section="categories"',
);
assertContains("preset sections have visible group labels", menuSections, ">Groups</div>");
assertContains("family sections have visible group labels", menuSections, ">Code</div>");
assertContains(
  "preset section labels name semantic groups",
  menuSections,
  'role="group" aria-labelledby="m-section-0"',
);
assertContains(
  "semantic families are selectable parents",
  menuSections,
  'data-chip-preset="family:javascript"',
);
// One group pattern (docs/design-system.md, "Groups in a Menu"): each section is a
// .menu-group named by its .group-heading, and draws its own divider, so the one
// .menu-separator left is the one before the raw rows, which no heading names.
assertContains(
  "a preset section is the menu group",
  menuSections,
  '<div class="menu-group" role="group" aria-labelledby="m-section-1" data-chip-menu-section="families">' +
    '<div class="group-heading" id="m-section-1">',
);
// A category's section leads its heading with the category's icon, before the name; a
// section with no icon, Groups, has none (docs/design-system.md, "File-Type Category
// Icons").
assertContains(
  "a category's heading leads with its icon",
  menuSections,
  '<div class="group-heading" id="m-section-1"><svg class="category-icon"></svg>Code</div>',
);
assertContains(
  "a heading without an icon is its name alone",
  menuSections,
  '<div class="group-heading" id="m-section-0">Groups</div>',
);
assertEqual(
  "only the raw rows are set off by a separator",
  menuSections.split('class="menu-separator"').length - 1,
  1,
);

// ── Menu height ────────────────────────────────────────────────
// Up to 16 rows of the rendered row, and never past the window's bottom edge less 8 px.
// The numbers are the Files type menu's, measured in Chrome: 29 px rows, a 10 px frame,
// and the panel's top at 105 px under the filter row.
const menuGeometry = { rowHeight: 29, frame: 10, top: 105 };
assertEqual(
  "a tall window holds 16 rows",
  fc.menuMaxHeight({ ...menuGeometry, windowHeight: 900 }),
  16 * 29 + 10,
);
assertEqual(
  "a short window holds what fits above its edge",
  fc.menuMaxHeight({ ...menuGeometry, windowHeight: 420 }),
  420 - 8 - 105,
);
assertEqual(
  "the cap follows the rendered row",
  fc.menuMaxHeight({ ...menuGeometry, rowHeight: 24, windowHeight: 900 }),
  16 * 24 + 10,
);
assertEqual(
  "a menu with no room still shows one row",
  fc.menuMaxHeight({ ...menuGeometry, windowHeight: 120 }),
  29 + 10,
);

// Fitting reads that geometry from the rendered panel and sets max-height on every open
// menu; bind fits them again when the window resizes, and its disposer stops.
{
  const viewListeners = {};
  const view = {
    innerHeight: 420,
    getComputedStyle: () => ({
      paddingTop: "4px",
      paddingBottom: "4px",
      borderTopWidth: "1px",
      borderBottomWidth: "1px",
    }),
    addEventListener(type, listener) {
      viewListeners[type] = listener;
    },
    removeEventListener(type, listener) {
      if (viewListeners[type] === listener) {
        delete viewListeners[type];
      }
    },
  };
  const doc = { defaultView: view, addEventListener() {}, removeEventListener() {} };
  const panel = {
    ownerDocument: doc,
    style: {},
    getClientRects: () => [{}],
    getBoundingClientRect: () => ({ top: 105 }),
    querySelector: (selector) =>
      selector === ".menu-item" ? { getBoundingClientRect: () => ({ height: 29 }) } : null,
  };
  const empty = {
    ownerDocument: doc,
    style: {},
    getClientRects: () => [{}],
    querySelector: () => null,
  };
  // Under a hidden toolbar a panel has rows but no box: every rect reads zero.
  const hidden = {
    ownerDocument: doc,
    style: {},
    getClientRects: () => [],
    getBoundingClientRect: () => ({ top: 0 }),
    querySelector: (selector) =>
      selector === ".menu-item" ? { getBoundingClientRect: () => ({ height: 0 }) } : null,
  };
  let asked = "";
  const root = {
    ownerDocument: doc,
    addEventListener() {},
    removeEventListener() {},
    querySelectorAll(selector) {
      asked = selector;
      return [panel, empty, hidden];
    },
    // Only the panels are drawn, so bind finds no dropdown open to keep closing.
    querySelector: () => null,
  };
  fc.fitOpenMenus(root);
  assertEqual(
    "fitting looks only at open menus",
    asked,
    '.chip-menu[aria-expanded="true"] > .chip-menu-panel',
  );
  assertEqual("an open menu is fitted to the room", panel.style.maxHeight, "307px");
  assertEqual("a menu with no rows is left alone", empty.style.maxHeight, undefined);
  assertEqual("a menu with no box is not fitted to nothing", hidden.style.maxHeight, undefined);
  const dispose = fc.bind(root, {});
  view.innerHeight = 900;
  viewListeners.resize?.();
  assertEqual("a resize fits the open menu again", panel.style.maxHeight, "474px");
  dispose();
  assertEqual("the disposer stops listening for resizes", viewListeners.resize, undefined);

  // A click on a trigger: the consumer renders the menu open, then bind fits it, so a
  // consumer that only binds still gets a fitted menu.
  const rootListeners = {};
  const order = [];
  const toggle = {
    getAttribute: (name) => (name === "data-chip-menu-toggle" ? "types" : null),
    closest: (selector) => (selector === ".chip-menu" ? { getAttribute: () => "false" } : null),
  };
  const clicked = {
    ownerDocument: doc,
    addEventListener(type, listener) {
      rootListeners[type] = listener;
    },
    removeEventListener() {},
    contains: () => true,
    querySelectorAll() {
      order.push("fit");
      return [];
    },
    // No menu here opened, so there is no row to focus (the focus path is checked below,
    // on a rendered bar).
    querySelector: () => null,
  };
  fc.bind(clicked, {
    onMenuToggle(key, open) {
      order.push(`toggle ${key} ${open}`);
    },
  });
  rootListeners.click({
    target: { closest: (selector) => (selector === "[data-chip-menu-toggle]" ? toggle : null) },
  });
  assertEqual("bind fits a menu after its consumer opens it", order, ["toggle types true", "fit"]);
}
assertContains("an exact family names the trigger", menuSections, ">JavaScript<");

const emptyPreset = fc.menuGroupHtml({
  key: "types",
  label: "File type",
  options: menuOptions,
  presets: [{ id: "other", label: "Other", values: [] }],
  value: [],
  anyLabel: "Any type",
  menuId: "m",
});
assertContains("an empty preset cannot claim the empty selection", emptyPreset, ">Any type<");

// ── Escaping ───────────────────────────────────────────────────

const hostile = fc.groupHtml({
  key: 'k"><script>',
  select: "one",
  label: '"><img>',
  options: [{ value: '"><b>', label: "<i>x</i>" }],
  value: null,
});
assertMissing("option labels are escaped", hostile, "<i>x</i>");
assertMissing("values cannot break out of the attribute", hostile, '"><b>');
assertMissing("group labels are escaped", hostile, '"><img>');

// An arrow key selects, and a consumer repaints the group from its state, which replaces
// the element holding focus. Focus follows the chosen value, or the next key does nothing.
{
  const listeners = {};
  let focused = null;
  const group = {};
  const chip = (value) => {
    const element = {
      isConnected: true,
      getAttribute: (name) =>
        name === "data-chip-key" ? "measure" : name === "data-chip-value" ? value : null,
      focus() {
        focused = element;
      },
      closest: (selector) =>
        selector.startsWith(".chip[") ? element : selector.startsWith(".chip-group") ? group : null,
    };
    return element;
  };
  let chips = [chip("files"), chip("size")];
  group.querySelectorAll = () => chips;
  const root = {
    addEventListener(type, listener) {
      listeners[type] = listener;
    },
    removeEventListener() {},
    contains: () => true,
    ownerDocument: null,
    querySelectorAll: () => chips,
    // A segmented group and no dropdown, so none is open to keep closing.
    querySelector: () => null,
  };
  const chosen = [];
  fc.bind(root, {
    onChange(_key, value) {
      chosen.push(value);
      for (const old of chips) {
        old.isConnected = false;
      }
      chips = [chip("files"), chip("size")];
    },
  });
  // A key held with Command, Control, or Option is the browser's: Command-Left and
  // Alt-Left go back, and Command-Up scrolls to the top. A segmented group's arrows and a
  // menu's rows move only unmodified.
  const menuRow = {
    focus() {
      focused = menuRow;
    },
    closest: (selector) =>
      selector === ".chip-menu-panel"
        ? { querySelectorAll: () => [menuRow, menuRow] }
        : selector === ".chip-menu-item"
          ? menuRow
          : null,
  };
  const swallowed = [];
  for (const [target, keys] of [
    [chips[0], ["ArrowLeft", "ArrowRight", "Home", "End", "r"]],
    [menuRow, ["ArrowDown", "ArrowUp", "Home", "End", "r"]],
  ]) {
    for (const key of keys) {
      for (const modifier of ["metaKey", "ctrlKey", "altKey"]) {
        let prevented = false;
        listeners.keydown({
          key,
          [modifier]: true,
          target,
          preventDefault() {
            prevented = true;
          },
        });
        if (prevented) {
          swallowed.push(`${target === menuRow ? "menu" : "group"} ${modifier} ${key}`);
        }
      }
    }
  }
  if (swallowed.length > 0 || chosen.length > 0) {
    failures.push(
      `a modified key is the browser's: ${swallowed.join(", ")}; chose ${chosen.join()}`,
    );
  }
  listeners.keydown({ key: "ArrowRight", target: chips[0], preventDefault() {} });
  if (chosen.join() !== "size") {
    failures.push(`an arrow key selects: ${chosen.join()}`);
  }
  if (focused !== chips[1]) {
    failures.push("focus follows the chosen value across a repaint");
  }
}

// ── A menu's row letters ───────────────────────────────────────
// A dropdown row carries the letter its option declares, and the any-row the menu's
// `anyKey`; a letter is one letter a-z, lowercase, and anything else is no letter. A
// row's letter runs `activateMenuRow`, which is what a click on the row runs, through the
// handlers of the container `bind` wired around it (docs/design-system.md, "Keys in a
// Menu").
{
  const { FakeDocument } = require("./key-reveal-dom.js");
  const keyed = fc.menuGroupHtml({
    key: "group",
    select: "one",
    label: "Group by",
    options: [
      { value: "age", label: "By age", key: "A" },
      { value: "type", label: "By file type", key: "t" },
      { value: "odd", label: "Odd", key: "tt" },
    ],
    value: "none",
    anyLabel: "No grouping",
    anyKey: "n",
    anyValue: "none",
    menuId: "filter-group-menu",
  });
  assertContains("the any-row carries its letter", keyed, 'data-chip-any data-menu-key="n"');
  assertContains(
    "a row carries its letter, lowercase",
    keyed,
    'data-chip-value="age" data-menu-key="a"',
  );
  assertContains("each row has its own", keyed, 'data-chip-value="type" data-menu-key="t"');
  assertMissing("a key that is not one letter is no letter", keyed, 'data-menu-key="tt"');
  assertMissing("a menu with no letters renders none", menuClosed, "data-menu-key");

  const doc = new FakeDocument();
  const root = doc.createElement("div");
  doc.body.append(root);
  root.innerHTML = keyed;
  const picked = [];
  const unbind = fc.bind(root, {
    onMenuPick(key, value) {
      picked.push(`${key}:${value}`);
    },
  });
  const row = (selector) => root.querySelector(`#filter-group-menu ${selector}`);
  assertEqual(
    "a row's letter runs the row's click path",
    [
      fc.activateMenuRow(row('[data-chip-value="type"]')),
      fc.activateMenuRow(row("[data-chip-any]")),
    ],
    [true, true],
  );
  assertEqual("and the consumer hears the picks a click makes", picked, [
    "group:type",
    "group:null",
  ]);
  row('[data-chip-value="age"]').click();
  assertEqual("a click runs the same path", picked.at(-1), "group:age");
  assertEqual(
    "a trigger is not a row",
    fc.activateMenuRow(root.querySelector('[data-chip-menu-toggle="group"]')),
    false,
  );
  unbind();
  assertEqual(
    "once unbound, no container holds the row",
    fc.activateMenuRow(row('[data-chip-value="type"]')),
    false,
  );
  assertEqual("and nothing is picked", picked.length, 3);
}

// ── Focus in a dropdown ─────────────────────────────────────────
// One path for every way a dropdown opens and closes (docs/design-system.md, "Keys in a
// Menu"): opening focuses its checked row or else its first; Escape, a second click, and
// a choice that closes it give focus back to the trigger; a pick or a rebuild while a row
// has focus keeps it there; and focus outside the bar is never taken. The consumer here
// renders from its own state on every change, as the Files filter bar does.
{
  const { FakeDocument, keyEvent } = require("./key-reveal-dom.js");
  const doc = new FakeDocument();
  const root = doc.createElement("div");
  const outside = doc.createElement("button");
  doc.body.append(root, outside);
  const state = { open: null, group: "age", types: [] };
  const render = () => {
    const restore = fc.keepFocus(root);
    root.innerHTML =
      fc.menuGroupHtml({
        key: "group",
        select: "one",
        label: "Group by",
        options: [
          { value: "age", label: "By age", key: "a" },
          { value: "type", label: "By file type", key: "t" },
        ],
        value: state.group,
        anyLabel: "No grouping",
        anyKey: "n",
        anyValue: "none",
        open: state.open === "group",
        menuId: "filter-group-menu",
      }) +
      fc.menuGroupHtml({
        key: "types",
        label: "File type",
        options: [
          { value: ".md", label: ".md" },
          { value: ".py", label: ".py" },
        ],
        value: state.types,
        anyLabel: "Any type",
        open: state.open === "types",
        menuId: "filter-type-menu",
      });
    restore();
  };
  render();
  // The rows the keys move focus to, as the consumer hears them (onMenuFocus).
  const moves = [];
  fc.bind(root, {
    onMenuToggle(key, open) {
      state.open = open ? key : null;
      render();
    },
    onMenuFocus(key, value) {
      moves.push(`${key}:${value}`);
    },
    onMenuPick(key, value) {
      if (key === "group") {
        state.group = value ?? "none";
        state.open = null;
      } else {
        state.types = fc.nextSelection("many", state.types, value) || [];
      }
      render();
    },
  });
  const trigger = (key) => root.querySelector(`[data-chip-menu-toggle="${key}"]`);
  const focused = () => {
    const active = doc.activeElement;
    if (active === outside) {
      return "outside";
    }
    if (!active || active === doc.body) {
      return "body";
    }
    if (!active.isConnected) {
      return "a replaced element";
    }
    const key = active.getAttribute("data-chip-menu-toggle");
    return key ? `${key} trigger` : `${active.querySelector(".menu-item-label").textContent} row`;
  };
  const press = (key, init = {}) =>
    doc.activeElement.dispatchEvent(
      keyEvent("keydown", key, { target: doc.activeElement, ...init }),
    );
  const steps = [];
  const step = (label, work) => {
    work();
    steps.push(`${label}: ${focused()}`);
  };

  steps.push(`a closed menu takes no focus: ${fc.focusMenu(root, "group")}`);
  step("a click opens Group by", () => trigger("group").click());
  step("a second click closes it", () => trigger("group").click());
  step("↓ on its trigger opens it", () => press("ArrowDown"));
  step("↓ in it moves a row", () => press("ArrowDown"));
  step("Option-↓ is the browser's, and moves nothing", () => press("ArrowDown", { altKey: true }));
  step("↑ moves back", () => press("ArrowUp"));
  step("Home moves to the first row", () => press("Home"));
  step("Escape closes it", () => press("Escape"));
  step("an Escape a surface above took leaves it open", () => {
    trigger("group").click();
    press("Escape", { defaultPrevented: true });
  });
  step("the next Escape closes it", () => press("Escape"));
  step("a click opens File type, on its first row with none checked", () =>
    trigger("types").click(),
  );
  step("↓ moves to .md", () => press("ArrowDown"));
  step("picking .md keeps the menu open and focus on .md", () => doc.activeElement.click());
  step("a rebuild keeps focus on .md", render);
  step("Escape closes File type", () => press("Escape"));
  step("a letter's choice closes Group by", () => {
    trigger("group").click();
    fc.activateMenuRow(root.querySelector('#filter-group-menu [data-chip-value="type"]'));
  });
  step("a rebuild while focus is outside leaves it there", () => {
    outside.focus();
    render();
  });
  step("Escape with focus outside the open menu leaves focus outside", () => {
    trigger("group").click();
    outside.focus();
    press("Escape");
  });
  assertEqual("focus follows each way a dropdown opens and closes", steps, [
    "a closed menu takes no focus: null",
    "a click opens Group by: By age row",
    "a second click closes it: group trigger",
    "↓ on its trigger opens it: By age row",
    "↓ in it moves a row: By file type row",
    "Option-↓ is the browser's, and moves nothing: By file type row",
    "↑ moves back: By age row",
    "Home moves to the first row: No grouping row",
    "Escape closes it: group trigger",
    "an Escape a surface above took leaves it open: By age row",
    "the next Escape closes it: group trigger",
    "a click opens File type, on its first row with none checked: Any type row",
    "↓ moves to .md: .md row",
    "picking .md keeps the menu open and focus on .md: .md row",
    "a rebuild keeps focus on .md: .md row",
    "Escape closes File type: types trigger",
    "a letter's choice closes Group by: group trigger",
    "a rebuild while focus is outside leaves it there: outside",
    "Escape with focus outside the open menu leaves focus outside: outside",
  ]);
  assertEqual(
    "the picks reached the consumer",
    [state.group, state.types, state.open],
    ["type", [".md"], null],
  );
  // A key that moves focus to a row reports it, the any-row as null; opening a menu onto
  // its checked row, a chord, and a click report nothing.
  assertEqual("each row a key moved focus to reached the consumer", moves, [
    "group:type",
    "group:age",
    "group:null",
    "types:.md",
  ]);
}

// ── A segmented group wider than its line ──────────────────────
// In a navigation toolbar a joined group that its line cannot hold takes the cluster
// layout. Whether it fits is pure; the widths it is asked about are layout, measured in
// Chrome (tests/test_github_pulls_stacks_chrome.py).

assertEqual(
  "a joined group fits a line exactly its width",
  fc.joinedGroupFits({ joined: 193, room: 193 }),
  true,
);
assertEqual(
  "a joined group a 64th of a pixel wider than its line does not fit",
  fc.joinedGroupFits({ joined: 193.015625, room: 193 }),
  false,
);

// `fitJoinedGroups` must not double-subtract inherited `--pane-header-padding-x-raw` when
// the toolbar row (`line`) itself has `padding-inline: 0` (because `.nav-toolbar` already
// applied `--pane-header-padding-x`), and must stay strictly monotonic across 25 px
// integer-snapping boundaries where `actualRoom` dips by -1 px.
{
  const runFit = ({ lineWidth, paddingX = 0, rawPad, snappedPad, joinedW }) => {
    /** @type {Map<string, string>} */
    const attrs = new Map();
    const probe = {
      style: { cssText: "" },
      removeAttribute() {},
      setAttribute() {},
      querySelectorAll: () => [],
      getBoundingClientRect: () => ({ width: joinedW }),
      remove() {},
    };
    const style = {
      paddingLeft: `${paddingX}px`,
      paddingRight: `${paddingX}px`,
      borderLeftWidth: "0px",
      borderRightWidth: "0px",
      getPropertyValue(name) {
        if (name === "--pane-header-padding-x-raw") {
          return `${rawPad}px`;
        }
        if (name === "--pane-header-padding-x") {
          return `${snappedPad}px`;
        }
        return "";
      },
    };
    const line = {
      getBoundingClientRect: () => ({ width: lineWidth }),
    };
    const group = {
      parentElement: line,
      ownerDocument: { defaultView: { getComputedStyle: () => style } },
      getClientRects: () => [{}],
      cloneNode: () => probe,
      after() {},
      hasAttribute: (k) => attrs.has(k),
      getAttribute: (k) => attrs.get(k) ?? null,
      setAttribute: (k, v) => attrs.set(k, v),
      removeAttribute: (k) => attrs.delete(k),
    };
    const root = {
      querySelectorAll: (sel) => (sel === '.chip-group[data-layout="joined"]' ? [group] : []),
    };
    fc.fitJoinedGroups(root);
    return group.getAttribute("data-fit");
  };

  assertEqual(
    "at default 300 px pane (row width 275 px, row padding 0), a 267.5 px joined chooser stays joined",
    runFit({ lineWidth: 275, paddingX: 0, rawPad: 11.96, snappedPad: 12, joinedW: 267.5 }),
    null,
  );
  assertEqual(
    "at default 300 px pane, a 275.5 px joined chooser wraps",
    runFit({ lineWidth: 275, paddingX: 0, rawPad: 11.96, snappedPad: 12, joinedW: 275.5 }),
    "wrap",
  );
  // Across the 287 -> 288 px pane boundary, snapped padding jumps 11 -> 12 px (+2 px total),
  // dipping `lineWidth` from 265 -> 264 px; `fitJoinedGroups` remains monotonic.
  assertEqual(
    "monotonic across 25 px snap boundary: wrapped at 287 px when joinedW=263.5",
    runFit({ lineWidth: 265, paddingX: 0, rawPad: 11.48, snappedPad: 11, joinedW: 263.5 }),
    "wrap",
  );
  assertEqual(
    "monotonic across 25 px snap boundary: joined at 288 px when joinedW=263.5",
    runFit({ lineWidth: 264, paddingX: 0, rawPad: 11.52, snappedPad: 12, joinedW: 263.5 }),
    null,
  );
  // Non-nested row where `line` itself owns `--pane-header-padding-x` (`paddingX: 12`):
  // `actualRoom = 299 - 24 = 275`, `snapSlack = 0.92`, effective room = `274.08` (no double subtraction).
  assertEqual(
    "non-nested row owning padding keeps 274 px chooser joined at 299 px toolbar width",
    runFit({ lineWidth: 299, paddingX: 12, rawPad: 11.96, snappedPad: 12, joinedW: 274 }),
    null,
  );
  assertEqual(
    "non-nested row owning padding wraps 274.5 px chooser at 299 px toolbar width",
    runFit({ lineWidth: 299, paddingX: 12, rawPad: 11.96, snappedPad: 12, joinedW: 274.5 }),
    "wrap",
  );
  // Outside `.tree-pane`, `@property --pane-header-padding-x-raw` defaults to `0px`,
  // so `snapSlack === 0` and exact `actualRoom` governs the fit boundary.
  assertEqual(
    "outside .tree-pane (rawPad=0), snapSlack is 0 so exact line width fits",
    runFit({ lineWidth: 275, paddingX: 0, rawPad: 0, snappedPad: 12, joinedW: 275 }),
    null,
  );
  assertEqual(
    "outside .tree-pane (rawPad=0), a 64th of a pixel over line width wraps",
    runFit({ lineWidth: 275, paddingX: 0, rawPad: 0, snappedPad: 12, joinedW: 275.015625 }),
    "wrap",
  );
  // Sweep W = 180..520 across both clamp boundaries (200 px and 500 px) and every 25 px
  // snap step: effective room must stay <= actualRoom, within 2 px of actualRoom, and
  // strictly non-decreasing, so every joined width transitions monotonically from wrap -> joined.
  let prevRoom = -Infinity;
  /** @type {Array<{w: number, effRoom: number, actualRoom: number}>} */
  const sweepViolations = [];
  for (let w = 180; w <= 520; w += 1) {
    const rawPad = Math.min(20, Math.max(8, 0.04 * w));
    const snappedPad = Math.round(rawPad);
    const actualRoom = w - 2 * snappedPad;
    // Binary-search the exact effective room accepted by `fitJoinedGroups` at width `w`.
    let lo = 0;
    let hi = w;
    for (let step = 0; step < 30; step += 1) {
      const mid = (lo + hi) / 2;
      if (
        runFit({ lineWidth: actualRoom, paddingX: 0, rawPad, snappedPad, joinedW: mid }) === null
      ) {
        lo = mid;
      } else {
        hi = mid;
      }
    }
    const effRoom = lo;
    if (effRoom > actualRoom + 1e-6 || actualRoom - effRoom > 2.001 || effRoom < prevRoom - 1e-6) {
      sweepViolations.push({ w, effRoom, actualRoom });
    }
    prevRoom = effRoom;
  }
  assertEqual(
    "W=180..520 sweep across 200/500 clamp boundaries has monotonic room <= actualRoom with <= 2 px slack",
    sweepViolations,
    [],
  );
  for (const targetW of [183.5, 263.5, 267.5, 458.5]) {
    let seenJoined = false;
    let flippedBack = false;
    for (let w = 180; w <= 520; w += 1) {
      const rawPad = Math.min(20, Math.max(8, 0.04 * w));
      const snappedPad = Math.round(rawPad);
      const actualRoom = w - 2 * snappedPad;
      const fit = runFit({
        lineWidth: actualRoom,
        paddingX: 0,
        rawPad,
        snappedPad,
        joinedW: targetW,
      });
      if (fit === null) {
        seenJoined = true;
      } else if (seenJoined) {
        flippedBack = true;
      }
    }
    assertEqual(
      `monotonic fit transition across W=180..520 for joinedW=${targetW}`,
      [seenJoined, flippedBack],
      [true, false],
    );
  }
}

// Bound in a navigation toolbar, the groups are fitted at once, on a change to the row's
// text before the browser paints it, and on a change of size in the next frame, never in
// the ResizeObserver's own callback. The disposer takes the observers and any waiting
// frame down, and nothing fires after it.
{
  const log = [];
  /** @type {{resize: any, mutation: any}} */
  const observers = { resize: null, mutation: null };
  const frames = new Map();
  let nextFrame = 1;
  class FakeResizeObserver {
    constructor(callback) {
      this.callback = callback;
      this.targets = new Set();
      observers.resize = this;
    }
    observe(target) {
      this.targets.add(target);
    }
    unobserve(target) {
      this.targets.delete(target);
    }
    disconnect() {
      this.targets.clear();
      log.push("resize observer disconnected");
    }
  }
  class FakeMutationObserver {
    constructor(callback) {
      this.callback = callback;
      this.watching = false;
      /** @type {Array<[unknown, unknown]>} */
      this.targets = [];
      observers.mutation = this;
    }
    observe(target, options) {
      this.watching = true;
      this.targets.push([target, options]);
    }
    takeRecords() {
      return [];
    }
    disconnect() {
      this.watching = false;
      log.push("mutation observer disconnected");
    }
  }
  const view = {
    ResizeObserver: FakeResizeObserver,
    MutationObserver: FakeMutationObserver,
    requestAnimationFrame(callback) {
      const id = nextFrame;
      nextFrame += 1;
      frames.set(id, callback);
      return id;
    },
    cancelAnimationFrame(id) {
      if (frames.delete(id)) {
        log.push("frame cancelled");
      }
    },
    addEventListener() {},
    removeEventListener() {},
  };
  const doc = { defaultView: view, addEventListener() {}, removeEventListener() {} };
  let fitted = 0;
  const rootIn = (toolbar) => ({
    ownerDocument: doc,
    addEventListener() {},
    removeEventListener() {},
    closest: (selector) => (selector === "[data-nav-toolbar]" ? toolbar : null),
    querySelectorAll(selector) {
      if (selector === '.chip-group[data-layout="joined"]') {
        fitted += 1;
      }
      return [];
    },
    querySelector: () => null,
  });
  const runFrames = () => {
    const waiting = [...frames.values()];
    frames.clear();
    for (const callback of waiting) {
      callback();
    }
  };

  fc.bind(rootIn(null), {})();
  assertEqual(
    "outside a navigation toolbar, nothing is observed or fitted",
    [observers, fitted],
    [{ resize: null, mutation: null }, 0],
  );

  const toolbar = {};
  const root = rootIn(toolbar);
  const dispose = fc.bind(root, {});
  assertEqual("bound in a toolbar, the groups are fitted at once", fitted, 1);
  assertEqual("the row is watched for its size", observers.resize.targets.has(root), true);
  assertEqual("and for changes to its text", observers.mutation.watching, true);
  assertEqual(
    "and its toolbar for being shown, so a stale layout is fitted before it paints",
    observers.mutation.targets.map(([target, options]) => [
      target === root ? "row" : target === toolbar ? "toolbar" : "other",
      options,
    ]),
    [
      ["row", { childList: true, characterData: true, subtree: true }],
      ["toolbar", { attributes: true, attributeFilter: ["hidden"] }],
    ],
  );
  observers.resize.callback([]);
  observers.resize.callback([]);
  assertEqual(
    "a change of size waits for one next frame, not the observer's own callback",
    [fitted, frames.size],
    [1, 1],
  );
  runFrames();
  assertEqual("the frame fits the groups", fitted, 2);
  observers.mutation.callback([]);
  assertEqual("a change to the row's text is fitted before the browser paints it", fitted, 3);
  observers.resize.callback([]);
  dispose();
  assertEqual("the disposer takes the observers and the waiting frame down", log, [
    "resize observer disconnected",
    "mutation observer disconnected",
    "frame cancelled",
  ]);
  observers.resize.callback([]);
  observers.mutation.callback([]);
  runFrames();
  assertEqual("after the disposer nothing fires", [fitted, frames.size], [3, 0]);

  // A row that is its own toolbar, as the Files bar is, is one node to observe, and a
  // second `observe` of a node replaces the first's options: it takes both in one.
  const own = rootIn(null);
  own.closest = (selector) => (selector === "[data-nav-toolbar]" ? own : null);
  fc.bind(own, {})();
  assertEqual(
    "a row that is its own toolbar is watched for its text and for being shown at once",
    observers.mutation.targets.map(([target, options]) => [target === own, options]),
    [
      [
        true,
        {
          childList: true,
          characterData: true,
          subtree: true,
          attributes: true,
          attributeFilter: ["hidden"],
        },
      ],
    ],
  );
}

// ── The File type menu's rows (typeMenu) ───────────────────────
//
// The Files tab's menu and a diff's build their rows here from a server tally, so the
// rules below hold for both: counts follow Show ignored, the extension list is capped,
// and presets add or remove only their own values.

{
  const tm = fc.typeMenu;
  sandbox.METABROWSER_SETTINGS = {
    FILTER_TYPE_PRESETS: [
      { id: "docs", label: "Docs", values: [".md", "readme"] },
      { id: "code", label: "Code", values: [".py"] },
    ],
  };
  sandbox.MetabrowserFileTypeTaxonomy = {
    displayGroups: [{ id: "documentation", label: "Documentation", icon: "doc" }],
    families: [
      { id: "markdown", label: "Markdown", groupId: "documentation", extensions: [".md"] },
      { id: "plain-text", label: "Plain text", groupId: "documentation", extensions: [".txt"] },
      { id: "python", label: "Python", groupId: "code", extensions: [".py"] },
    ],
  };
  sandbox.MetabrowserIcons.withClass = (name, cls) => `<svg class="${cls}" data-icon="${name}">`;
  sandbox.MetabrowserFileTypes = { iconFor: (name) => ({ svg: `<i>${name}</i>`, cls: "tinted" }) };

  const tally = {
    extensions: [
      [".py", 3, 0],
      [".md", 1, 4],
      [".lock", 0, 2],
    ],
    canonical_extensions: [],
    type_families: [
      ["python", 3, 0],
      ["markdown", 1, 4],
    ],
    type_presets: [
      ["docs", 1, 4],
      ["code", 3, 0],
    ],
  };
  assertEqual(
    "type options count gitignored files while they are shown, ranked by the count shown",
    tm.options(tally).map((o) => [o.value, o.count]),
    [
      [".md", 5],
      [".py", 3],
      [".lock", 2],
    ],
  );
  assertEqual(
    "hiding gitignored files drops a type that has no other files and re-ranks the rest",
    tm.options(tally, { showIgnored: false }).map((o) => [o.value, o.count]),
    [
      [".py", 3],
      [".md", 1],
    ],
  );
  assertEqual(
    "a type row carries the tree's icon for that type, from the shell's resolver",
    [tm.options(tally)[0].icon, tm.options(tally)[0].iconClass],
    ["<i>x.md</i>", "tinted"],
  );
  assertEqual(
    "canonical extensions are preferred when the tally has them",
    tm.options({ ...tally, canonical_extensions: [[".yaml", 2, 0]] }).map((o) => o.value),
    [".yaml"],
  );
  const many = { extensions: Array.from({ length: 30 }, (_, i) => [`.e${i}`, 30 - i, 0]) };
  assertEqual("the extension list is hard capped", tm.options(many).length, tm.MAX_OPTIONS);
  assertEqual("a caller may lower the cap", tm.options(many, { max: 3 }).length, 3);
  assertEqual("an empty tally offers no type rows", tm.options({}), []);

  const sections = tm.presetSections(tally);
  assertEqual(
    "preset sections: Groups first, then each display group",
    sections.map((s) => s.id),
    ["groups", "families:documentation"],
  );
  assertEqual(
    "group presets count gitignored files while they are shown",
    sections[0].presets.map((p) => [p.id, p.count]),
    [
      ["docs", 5],
      ["code", 3],
    ],
  );
  assertEqual(
    "group presets follow Show ignored",
    tm.presetSections(tally, { showIgnored: false })[0].presets.map((p) => p.count),
    [1, 3],
  );
  assertEqual(
    "a display group lists only its families that have files",
    sections[1].presets.map((p) => [p.id, p.values, p.count]),
    [["family:markdown", [".md"], 5]],
  );
  assertEqual(
    "a display group's heading leads with its category icon",
    sections[1].icon,
    '<svg class="category-icon" data-icon="doc">',
  );

  assertEqual(
    "a preset turned on adds its values to the selection",
    tm.togglePreset([".py"], [".md", "readme"], false),
    [".py", ".md", "readme"],
  );
  assertEqual(
    "a preset already part-selected adds only what is missing",
    tm.togglePreset([".md"], [".md", "readme"], false),
    [".md", "readme"],
  );
  assertEqual(
    "a preset turned off removes only its own values",
    tm.togglePreset([".py", ".md", "readme"], [".md", "readme"], true),
    [".py"],
  );
  assertEqual(
    "removing the last values is no constraint",
    tm.togglePreset([".md"], [".md"], true),
    null,
  );
  assertEqual("nothing selected is null", tm.togglePreset(null, [".md"], true), null);
}

if (failures.length > 0) {
  process.stderr.write(`${failures.join("\n")}\n`);
  process.exit(1);
}

process.stdout.write("OK filter controls\n");
