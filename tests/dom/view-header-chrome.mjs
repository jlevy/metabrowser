// Headless Chrome over one live `metab` server: a file's and a folder's view header
// (docs/design-system.md, "View Headers") at several pane widths in both themes, with the
// View on GitHub button after its title (docs/design-system.md, "View on GitHub").
//
// For each page it reads the header's rows, its ground and rules, the title's and the
// metadata line's type, where the title's text and the line sit and their baselines, each
// metadata item's box, and the button's; then it changes the line's values in place, as the
// folder header's live refresh does (`folderHeaderSummaryHtml` in view-header.js), and
// reads every box again, and it opens the button's menu and reads where it lies against
// the main view (MENU_PLACED). With each page it reads the top bar's rhythm across the
// divider (RHYTHM_SOURCE). Then, in each theme: Up under the pointer and away, the button's menu
// opened with a click and walked with the keys, a page with no counterpart, and a commit's
// page at a wide and a narrow pane. The caller (tests/test_view_header_chrome.py) judges
// the record.
// Arguments: the `metab` executable, the served root, a port to start the server's search
// from, a state directory for its cache and config, and the commit the served checkout is
// at.
//
// Prints one JSON line, `{"results": [...], "menus": [...], "absent": [...],
// "commits": [...], "ups": [...]}`; each step's time goes to stderr.
import { spawn } from "node:child_process";
import path from "node:path";
import { launchChrome } from "./chrome-session.mjs";

const [metab, root, port, state, commit] = process.argv.slice(2);
const started = Date.now();
const phase = (name) => process.stderr.write(`phase ${name} ${Date.now() - started}\n`);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const SERVING = /Serving .* at http:\/\/127\.0\.0\.1:(\d+)\/view\//;
// The navigation pane is set to 300 px and the window sized to each, so these are the
// main view's widths: a wide pane, a middling one, a phone's, and the narrowest a 620 px
// window gives at the narrowest navigation pane.
const PANES = [1400, 800, 360, 260];
// The name no pane holds on one line (tests/test_view_header_chrome.py, `_WRAPPED`).
const WRAPPED =
  "a-file-name-so-long-that-no-pane-the-session-draws-holds-it-on-one-line-3f9a0c5be1d2476a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a-of-the-view-header-so-it-wraps-and-its-size-and-age-follow-its-last-line.md";
// The pages: a file two folders down with a long name, its folder, the served root, and a
// file whose name is too long for any pane's row.
const PAGES = [
  { kind: "file", href: "/view/docs/notes/a-long-name-for-a-view-header-title.md" },
  { kind: "folder", href: "/view/docs/notes/" },
  { kind: "root", href: "/view/" },
  { kind: "wrapped", href: `/view/docs/notes/${WRAPPED}` },
];
// A file the checkout does not track, which has no counterpart on github.com.
const ABSENT = "/view/docs/notes/draft.txt";
// The commit's page at a pane where its reading column ends short of the pane's end, and one
// where it reaches it.
const COMMIT_PANES = [1180, 480];
// Names the heading row's whole width holds, at main views where the room the old corner
// button took beside the title's first line broke them mid-word (review A on #608), and one
// main view wide enough for that room and the name beside it.
const BAND = [
  { pane: 480, href: "/view/CONTRIBUTING.md" },
  { pane: 560, href: "/view/docs/notes/arch-views-models-routes.md" },
  { pane: 720, href: "/view/docs/notes/arch-views-models-routes.md" },
];

async function serve() {
  const server = spawn(
    metab,
    [
      "serve",
      root,
      "--no-open",
      "--port",
      port,
      "--cache-dir",
      path.join(state, "cache"),
      "--config-dir",
      path.join(state, "config"),
    ],
    {
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env, METABROWSER_LOG_LEVEL: "WARNING" },
    },
  );
  const exited = new Promise((resolve) => server.once("exit", resolve));
  let output = "";
  const took = await new Promise((resolve, reject) => {
    const bound = setTimeout(() => reject(new Error(`no server: ${output}`)), 30000);
    const read = (chunk) => {
      output += chunk;
      const serving = SERVING.exec(output);
      if (serving) {
        clearTimeout(bound);
        resolve(Number(serving[1]));
      }
    };
    server.stdout.on("data", read);
    server.stderr.on("data", read);
    server.once("exit", () => reject(new Error(`server exited: ${output}`)));
  });
  return {
    base: `http://127.0.0.1:${took}`,
    async stop() {
      server.kill("SIGTERM");
      await Promise.race([exited, sleep(20000)]);
    },
  };
}

// What a header's View on GitHub button draws: its group's box, the hooks the macOS app reads
// (mb-4wqh), its mark's box, the inks and fills of its link and chevron
// and its frame (`buttonInks`, apart from the header's own `inks`), and the tokens they
// should resolve to, read from a probe painted with each. As a function's source, so READ
// and COMMIT_READ share it in the page.
const BUTTON_SOURCE = `(slot) => {
  const button = slot ? slot.querySelector(':scope > .counterpart') : null;
  if (!button) return { button: null, hooks: null, buttonInks: null, want: null, markBox: null };
  const round = (n) => Math.round(n * 100) / 100;
  const svgInkMid = (svg) => {
    if (!svg) return null;
    const b = svg.getBBox();
    const vb = svg.viewBox.baseVal;
    const r = svg.getBoundingClientRect();
    const tf = getComputedStyle(svg).transform;
    if (tf && tf !== 'none') {
      const m = new DOMMatrix(tf);
      const cx = b.x + b.width / 2 - (vb.x + vb.width / 2);
      const cy = b.y + b.height / 2 - (vb.y + vb.height / 2);
      const rcy = m.b * cx + m.d * cy;
      return round(r.top + r.height / 2 + rcy * (r.height / vb.height));
    }
    return round(r.top + (b.y + b.height / 2 - vb.y) * (r.height / vb.height));
  };
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: round(r.left), top: round(r.top), right: round(r.right), bottom: round(r.bottom), width: round(r.width), height: round(r.height) };
  };
  const resolved = (property, value) => {
    const probe = document.createElement('span');
    probe.style.position = 'absolute';
    probe.style[property] = value;
    document.body.append(probe);
    const out = getComputedStyle(probe)[property];
    probe.remove();
    return out;
  };
  const group = button.querySelector('.counterpart-group');
  const open = button.querySelector('[data-web-view=open]');
  const external = button.querySelector('[data-web-view=external]');
  const more = button.querySelector('.counterpart-more');
  const paint = (el) => ({ ink: getComputedStyle(el).color, fill: getComputedStyle(el).backgroundColor });
  const frame = getComputedStyle(group);
  return {
    button: box(group),
    markBox: box(button.querySelector('.counterpart-mark svg')),
    markInkMid: svgInkMid(button.querySelector('.counterpart-mark svg')),
    chevInkMid: svgInkMid(button.querySelector('.counterpart-more svg')),
    hooks: {
      root: button.hasAttribute('data-view-on-github'),
      label: open ? open.getAttribute('aria-label') : null,
      text: open ? open.textContent : null,
      open: open ? open.getAttribute('href') : null,
      openTarget: open ? open.getAttribute('target') : null,
      openRel: open ? open.getAttribute('rel') : null,
      external: external ? external.getAttribute('href') : null,
      externalTarget: external ? external.getAttribute('target') : null,
      externalRel: external ? external.getAttribute('rel') : null,
      items: [...button.querySelectorAll('.counterpart-menu .menu-item')].map((item) => item.textContent.trim()),
      expanded: more ? more.getAttribute('aria-expanded') : null,
      popup: more ? more.getAttribute('aria-haspopup') : null,
      menuHidden: button.querySelector('.counterpart-menu').hidden,
    },
    buttonInks: {
      open: paint(open),
      more: paint(more),
      frame: { border: frame.borderTopColor, ground: frame.backgroundColor, radius: frame.borderTopLeftRadius },
    },
    want: {
      text: resolved('color', 'var(--text)'),
      muted: resolved('color', 'var(--muted)'),
      border: resolved('borderTopColor', 'var(--viz-border)'),
      surface: resolved('backgroundColor', 'var(--viz-surface)'),
      radius: resolved('borderTopLeftRadius', 'var(--radius-pill)'),
      glyph: resolved('width', 'var(--counterpart-icon-size)'),
      chipFont: resolved('fontSize', 'var(--ui-small-font-size)'),
    },
  };
}`;

// The top bar's rhythm across the divider (mb-ch82, mb-tatf, mb-tl7p): the navigation's
// path row, its rule, and its name's baseline; the Metabrowser menu's gear's center; and in
// the main view's header *scope*, the
// eyebrow's rule and its address's baseline, Up's box and paint at rest, and the title's
// first line's baseline. Its own function, so READ and COMMIT_READ share it in the page.
const RHYTHM_SOURCE = `(scope) => {
  const round = (n) => Math.round(n * 100) / 100;
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: round(r.left), top: round(r.top), right: round(r.right), bottom: round(r.bottom), width: round(r.width), height: round(r.height) };
  };
  // A probe of no size before an element's first text rests on its first line's baseline.
  // A flex or grid parent would make the probe a box of its own, so the text is wrapped in
  // an inline span with the probe for the read, and put back.
  const firstBaseline = (el) => {
    if (!el) return null;
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
      acceptNode: (node) => (node.textContent.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP),
    });
    const text = walker.nextNode();
    if (!text) return null;
    const probe = document.createElement('span');
    probe.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
    const wrap = document.createElement('span');
    text.parentNode.insertBefore(wrap, text);
    wrap.append(probe, text);
    const y = probe.getBoundingClientRect().top;
    wrap.replaceWith(text);
    return round(y);
  };
  // Where a box's bottom rule is drawn: the top of its last pixel row, and its paint.
  const rule = (el) => {
    if (!el) return null;
    const look = getComputedStyle(el);
    const width = parseFloat(look.borderBottomWidth);
    if (!width) return null;
    return { top: round(el.getBoundingClientRect().bottom - width), width, color: look.borderBottomColor };
  };
  const centre = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return round(r.top + r.height / 2);
  };
  const nav = document.querySelector('.app-header');
  const name = nav && nav.querySelector('.header-path');
  const eyebrow = scope && scope.querySelector(':scope > .view-header-eyebrow');
  const up = eyebrow && eyebrow.querySelector('.folder-up');
  return {
    navRow: box(nav),
    navRule: rule(nav),
    navNameBaseline: firstBaseline(name),
    gear: centre(document.getElementById('settings-btn')),
    eyebrowRule: rule(eyebrow),
    addressBaseline: firstBaseline(eyebrow && eyebrow.querySelector('.file-header-path')),
    upBox: box(up),
    upRest: up ? { border: getComputedStyle(up).borderTopColor, ground: getComputedStyle(up).backgroundColor } : null,
    titleBaseline: firstBaseline(scope && scope.querySelector('.page-heading')),
  };
}`;
// Up's paint once its transitions have run.
const UP_LOOK = `(() => {
  const up = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-eyebrow > .folder-up');
  return Promise.all(up.getAnimations().map((animation) => animation.finished)).then(() => {
    const look = getComputedStyle(up);
    return { border: look.borderTopColor, ground: look.backgroundColor };
  });
})()`;
const UP_AT = `(() => {
  const r = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-eyebrow > .folder-up').getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
})()`;

// Every box the header draws, its ground and rules, and its type. It reads the layout
// before this one too (a title cut to one row, the line on a row of its own under it), so
// the record says how that layout misses the design rather than failing to read it.
const READ = `(() => {
  const BUTTON = ${BUTTON_SOURCE};
  const RHYTHM = ${RHYTHM_SOURCE};
  const header = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header');
  const bar = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar');
  const round = (n) => Math.round(n * 100) / 100;
  const rect = (r) => ({ left: round(r.left), top: round(r.top), right: round(r.right), bottom: round(r.bottom), width: round(r.width), height: round(r.height) });
  const box = (el) => (el ? rect(el.getBoundingClientRect()) : null);
  const style = (el) => (el ? getComputedStyle(el) : null);
  const q = (sel) => header && header.querySelector(sel);
  // Where a box's text sits: a probe of no size at its end rests on the baseline of its
  // last line.
  const baseline = (el) => {
    if (!el) return null;
    const probe = document.createElement('span');
    probe.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
    el.append(probe);
    const y = probe.getBoundingClientRect().top;
    probe.remove();
    return round(y);
  };
  const exMid = (el, atStart) => {
    if (!el) return null;
    const probe = document.createElement('span');
    probe.style.cssText = 'display:inline-block;vertical-align:baseline;width:0;height:1ex';
    if (atStart) el.prepend(probe);
    else el.append(probe);
    const r = probe.getBoundingClientRect();
    probe.remove();
    return round(r.bottom - r.height / 2);
  };
  const svgInkMid = (svg) => {
    if (!svg) return null;
    const b = svg.getBBox();
    const vb = svg.viewBox.baseVal;
    const r = svg.getBoundingClientRect();
    return round(r.top + (b.y + b.height / 2 - vb.y) * (r.height / vb.height));
  };
  const title = q('.view-header-title');
  const group = title ? title.parentElement : null;
  const line = q('.view-header-line');
  // The title's text, a box per line it takes, as its glyphs lie, without its padding.
  const range = document.createRange();
  if (title) range.selectNodeContents(title);
  const textRects = title ? [...range.getClientRects()].filter((r) => r.width > 0).map(rect) : [];
  const textLines = [...new Set(textRects.map((r) => Math.round(r.top)))].length;
  const items = line ? [...line.querySelectorAll('.view-header-item')].map((item) => ({
    text: item.textContent.replace(/\\s+/g, ' ').trim(),
    box: box(item),
  })) : [];
  const pane = document.getElementById('preview-pane');
  const token = (name) => {
    const raw = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    if (!raw.startsWith('calc(')) return raw;
    const probe = document.createElement('span');
    probe.style.cssText = 'position:absolute;visibility:hidden;pointer-events:none;width:' + 'var(' + name + ')';
    document.body.append(probe);
    const resolved = getComputedStyle(probe).width;
    probe.remove();
    return resolved;
  };
  return {
    // The tokens the layout is held to, as the page resolves them.
    tokens: Object.fromEntries(
      ["--pane-header-row-height", "--view-header-line-height", "--view-header-padding-top", "--view-header-padding-bottom", "--page-title-gap", "--page-title-font-size", "--body-font-size", "--nav-font-size", "--view-header-up-size", "--view-header-counterpart-height", "--view-header-counterpart-width", "--content-padding-x"].map((name) => [name, token(name)]),
    ),
    paneWidth: Math.round(pane.getBoundingClientRect().width),
    // The width the main view's container queries test, kpress-doc's: its content box.
    paneInline: pane.clientWidth,
    scheme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light',
    header: box(header),
    // Whether anything in the header runs past its box, as a name or a value pushed out of
    // the pane would.
    headerOverflows: header ? header.scrollWidth > header.clientWidth + 0.5 : null,
    eyebrow: box(q('.view-header-eyebrow')),
    up: box(q('.view-header-eyebrow > .folder-up')),
    upDisabled: !!q('.view-header-eyebrow > .folder-up[disabled]'),
    address: q('.view-header-eyebrow .file-header-path') ? q('.view-header-eyebrow .file-header-path').textContent.replace(/\\s+/g, ' ').trim() : null,
    heading: box(q('.view-header-heading')),
    standing: box(q('.view-header-standing')),
    standingGap: q('.view-header-standing') ? parseFloat(style(q('.view-header-standing')).marginTop) : 0,
    standingRowHeight: q('.view-header-standing') ? parseFloat(style(q('.view-header-standing')).minHeight) : 0,
    description: box(q('.view-header-description')),
    descriptionGap: q('.view-header-description')
      ? parseFloat(style(q('.view-header-description')).marginTop)
      : 0,
    homepage: box(q('.view-header-homepage:not([hidden])')),
    homepageGap: q('.view-header-homepage:not([hidden])')
      ? parseFloat(style(q('.view-header-homepage:not([hidden])')).marginTop)
      : 0,
    icon: box(q('.view-header-icon')),
    iconGlyph: box(q('.view-header-icon svg')),
    iconInkMid: svgInkMid(q('.view-header-icon svg')),
    group: box(group),
    title: box(title),
    titleText: title ? title.textContent : null,
    titleTextRects: textRects,
    titleLines: textLines,
    titleFirstExMid: exMid(title, true),
    titleLastExMid: exMid(title, false),
    // The title's line height, which the heading row's first line is.
    titleLineHeight: title ? parseFloat(style(title).lineHeight) : null,
    // Cut short: an ellipsis, or a box whose text runs past it.
    titleCut: title ? style(title).textOverflow === 'ellipsis' && title.scrollWidth > title.clientWidth + 0.5 : null,
    titleClipped: title ? textRects.some((r) => r.right > box(group).right + 0.5 || r.left < box(group).left - 0.5) : null,
    // Whether the shell's own rule would show the title's tooltip.
    titleTip: title ? tipAddsInformation(title) : null,
    titleBaseline: baseline(title),
    lineBaseline: baseline(q('.view-header-line .file-header-size')),
    end: box(q('.view-header-end')),
    // The slot as it is before the server answers: an empty copy of it put beside it for
    // the read, which holds the width the slot keeps from first paint.
    pendingEnd: (() => {
      const end = q('.view-header-end');
      if (!end) return null;
      const probe = end.cloneNode(false);
      probe.removeAttribute('data-counterpart-state');
      end.after(probe);
      const held = box(probe);
      probe.remove();
      return held;
    })(),
    endMarked: q('.view-header-end') ? q('.view-header-end').hasAttribute('data-counterpart') : null,
    eyebrowRoom: q('.view-header-eyebrow') ? parseFloat(style(q('.view-header-eyebrow')).paddingInlineEnd) : null,
    addressBox: box(q('.view-header-eyebrow .file-header-path')),
    ...BUTTON(q('.view-header-end')),
    rhythm: RHYTHM(header),
    line: box(line),
    items,
    bar: box(bar),
    type: {
      title: style(title) && style(title).fontSize,
      titleWeight: style(title) && style(title).fontWeight,
      eyebrow: style(q('.view-header-eyebrow .file-header-path')) && style(q('.view-header-eyebrow .file-header-path')).fontSize,
      line: style(line) && style(line).fontSize,
    },
    inks: {
      line: style(line) && style(line).color,
      muted: (() => { const probe = document.createElement('span'); probe.style.color = 'var(--muted)'; header.append(probe); const color = getComputedStyle(probe).color; probe.remove(); return color; })(),
    },
    grounds: {
      body: style(document.body).backgroundColor,
      header: style(header).backgroundColor,
      bar: style(bar).backgroundColor,
      nav: style(document.querySelector('.app-header')).backgroundColor,
    },
    rules: {
      headerTop: style(header).borderTopWidth,
      headerBottom: style(header).borderBottomWidth,
      barBottom: style(bar).borderBottomWidth,
      barBottomColor: style(bar).borderBottomColor,
      barTop: style(bar).borderTopWidth,
    },
  };
})()`;

// The button's menu, opened with a trusted click on the chevron and walked with the keys:
// where it opens, what it holds, whether each item is the element at its own center, which
// item has focus after each key, and where focus goes when it closes.
const MENU_OPEN = `(() => {
  const more = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .counterpart-more');
  const r = more.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
})()`;
// The main view's box that shows its content: the pane's padding box, less its scrollbar's
// gutter, which clips what runs past it. As a function's source, so MENU_READ and
// MENU_PLACED share it in the page.
const VIEW_SOURCE = `() => {
  const pane = document.getElementById('preview-pane');
  const r = pane.getBoundingClientRect();
  const left = r.left + pane.clientLeft;
  const round = (n) => Math.round(n * 100) / 100;
  return { left: round(left), right: round(left + pane.clientWidth) };
}`;
const MENU_READ = `(() => {
  const VIEW = ${VIEW_SOURCE};
  const root = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .counterpart');
  const menu = root.querySelector('.counterpart-menu');
  const more = root.querySelector('.counterpart-more');
  const round = (n) => Math.round(n * 100) / 100;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { left: round(r.left), top: round(r.top), right: round(r.right), bottom: round(r.bottom), width: round(r.width), height: round(r.height) };
  };
  const items = [...menu.querySelectorAll('.menu-item')];
  const active = document.activeElement;
  const caret = more.querySelector(".chip-menu-caret svg");
  const destination = menu.querySelector(".menu-link-url");
  return {
    hidden: menu.hidden,
    triggerBox: box(more),
    caretBox: box(caret),
    caretTransform: getComputedStyle(caret).transform,
    destination: menu.hidden ? null : { text: destination.innerText, box: box(destination) },
    link: items[1].href,
    expanded: more.getAttribute('aria-expanded'),
    menu: menu.hidden ? null : box(menu),
    group: box(root.querySelector('.counterpart-group')),
    view: VIEW(),
    viewport: { width: innerWidth, height: innerHeight },
    items: items.map((item) => {
      const b = box(item);
      const hit = menu.hidden ? null : document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
      const look = getComputedStyle(item);
      return { text: item.textContent.trim(), role: item.getAttribute('role'), top: b.top, topmost: hit !== null && item.contains(hit), look: [look.color, look.textDecorationLine] };
    }),
    focus: active === more ? 'chevron' : items.includes(active) ? active.textContent.trim() : (active ? active.tagName : null),
  };
})()`;
// Where the menu of the one button in the main view opens on this page and at this width:
// MENU_TOGGLE clicks its chevron, which opens the menu and, clicked again, closes it, and
// MENU_PLACED reads the open menu's box, the button's, the main view's, and how the menu
// was aligned.
const MENU_TOGGLE = `(() => {
  document.querySelector('#preview-pane .view-header-end > .counterpart .counterpart-more').click();
  return true;
})()`;
const MENU_PLACED = `(() => {
  const VIEW = ${VIEW_SOURCE};
  const root = document.querySelector('#preview-pane .view-header-end > .counterpart');
  const menu = root.querySelector('.counterpart-menu');
  const round = (n) => Math.round(n * 100) / 100;
  const box = (el) => {
    const r = el.getBoundingClientRect();
    return { left: round(r.left), top: round(r.top), right: round(r.right), bottom: round(r.bottom), width: round(r.width), height: round(r.height) };
  };
  return {
    menu: menu.hidden ? null : box(menu),
    group: box(root.querySelector('.counterpart-group')),
    view: VIEW(),
    align: menu.dataset.align ?? 'start',
  };
})()`;
// A page whose answer says it has no counterpart: its slot, whether the answer has come,
// and what the slot holds.
const ABSENT_READ = `(() => {
  const header = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header');
  const slot = header && header.querySelector('.view-header-end');
  const eyebrow = header && header.querySelector('.view-header-eyebrow');
  return {
    answered: performance.getEntriesByType('resource').some((entry) => entry.name.includes('/api/counterpart?')),
    marked: slot ? slot.hasAttribute('data-counterpart') : null,
    state: slot ? slot.getAttribute('data-counterpart-state') : null,
    display: slot ? getComputedStyle(slot).display : null,
    children: slot ? slot.children.length : null,
    eyebrowRoom: eyebrow ? parseFloat(getComputedStyle(eyebrow).paddingInlineEnd) : null,
    // The gutter at this window, which steps up in wider ones (styles.css).
    gutter: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--content-padding-x')),
  };
})()`;
// A commit's page: its one slot's button after the subject, the commit view that holds it
// and its box, and where the subject's text ends.
const COMMIT_READ = `(() => {
  const BUTTON = ${BUTTON_SOURCE};
  const RHYTHM = ${RHYTHM_SOURCE};
  const slots = document.querySelectorAll('#preview-pane .view-header-end');
  const slot = slots.length === 1 ? slots[0] : null;
  const view = slot && slot.closest('.git-commit-view');
  const subject = slot && slot.parentElement.querySelector(':scope > .page-heading');
  const round = (n) => Math.round(n * 100) / 100;
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: round(r.left), top: round(r.top), right: round(r.right), bottom: round(r.bottom), width: round(r.width), height: round(r.height) };
  };
  const range = document.createRange();
  if (subject) range.selectNodeContents(subject);
  const pane = document.getElementById('preview-pane');
  return {
    slots: slots.length,
    viewClass: view ? view.className : null,
    view: box(view),
    marked: slot ? slot.hasAttribute('data-counterpart') : null,
    afterSubject: slot ? slot.previousElementSibling === subject : null,
    subjectEnd: subject ? round(range.getBoundingClientRect().right) : null,
    paneScrolls: pane.scrollWidth > pane.clientWidth,
    ...BUTTON(slot),
    rhythm: RHYTHM(slot && slot.parentElement),
    subject: box(
      subject && subject.parentElement?.classList.contains('git-commit-title-row')
        ? subject.parentElement
        : subject,
    ),
    firstLine: box(subject && subject.closest('.git-commit-header').querySelector(':scope > .page-header-line')),
  };
})()`;

// Change the line's values in place, as the live refresh does: the folder's summary
// rewritten by the shell's own `folderHeaderSummaryHtml`, a file's age item by
// `viewHeaderAgeHtml`, both the page's own view-header.js builders (app.js's
// viewHeaderBuilders), at the age a just-written folder has, then an hour later.
const RELABEL = (kind, step) => `(() => {
  const now = Date.now() / 1000;
  const mtime = ${step === "pending" ? "null" : step === "fresh" ? "now" : "now - 59 * 60"};
  if ('${kind}' === 'file' || '${kind}' === 'wrapped') {
    const age = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-age');
    age.outerHTML = viewHeaderBuilders().viewHeaderAgeHtml(mtime);
    return true;
  }
  const summary = document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .folder-header-summary');
  summary.innerHTML = viewHeaderBuilders().folderHeaderSummaryHtml(${
    step === "pending"
      ? "{ total_size: null, total_files: null, mtime: null }"
      : "{ total_size: 1234567, total_files: 12345, mtime }"
  });
  return true;
})()`;

async function main() {
  const server = await serve();
  // Where the page's menu opens: opened, read a painted frame later, and closed again.
  const placeMenu = async () => {
    await browser.evaluate(MENU_TOGGLE);
    await browser.evaluate(
      "new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))).then(() => true)",
    );
    const placed = await browser.evaluate(MENU_PLACED);
    await browser.evaluate(MENU_TOGGLE);
    return placed;
  };
  phase("server");
  const browser = await launchChrome(process.env.CHROME_BIN, {
    profiles: process.env.CHROME_PROFILES,
    width: 1280,
    height: 900,
  });
  const results = [];
  const menus = [];
  const absent = [];
  const commits = [];
  const ups = [];
  const band = [];
  try {
    phase("chrome");
    await browser.send("Page.enable");
    // The metadata read finds nothing cached. Hold the automatic refresh until
    // the tabs have painted, then answer with a hold and no description. The
    // reply must land during this measurement regardless of provider timing.
    await browser.send("Page.addScriptToEvaluateOnNewDocument", {
      source: `if (location.pathname === "/view/") {
        const fetch = window.fetch;
        const gate = Promise.withResolvers();
        window.finishRefresh = gate.resolve;
        window.fetch = async (...args) => {
          const url = String(args[0]?.url ?? args[0]);
          if (!url.includes("/api/plugin/github/repo-metadata")) return fetch(...args);
          const absent = { state: "absent", refreshing: false, repository: null };
          if (!url.includes("-refresh")) return Response.json(absent);
          await gate.promise;
          const hold = { reason: "budget_floor", retry_at: "2099-02-01T00:00:00Z" };
          return Response.json({ refresh: "not_due", repo_metadata: { ...absent, hold } });
        };
      }`,
    });
    for (const theme of ["light", "dark"]) {
      await browser.send("Emulation.setEmulatedMedia", {
        features: [{ name: "prefers-color-scheme", value: theme }],
      });
      for (const pane of PANES) {
        // A pane this narrow needs a narrower window: 300 px of navigation beside it.
        await browser.send("Emulation.setDeviceMetricsOverride", {
          width: pane + 300,
          height: 800,
          deviceScaleFactor: 1,
          mobile: false,
        });
        for (const page of PAGES) {
          await browser.send("Page.navigate", { url: `${server.base}${page.href}` });
          await browser.waitFor("document.readyState === 'complete'");
          await browser.evaluate(
            "document.documentElement.style.setProperty('--tree-pane-width', '300px'), true",
          );
          await browser.waitFor(
            `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-age [class*=age-]') !== null && document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .tab-bar') !== null && document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-end > .counterpart') !== null`,
          );
          // Fonts, then two frames, so the boxes read are the painted ones.
          await browser.evaluate(
            "document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))).then(() => true)",
          );
          let loading = null;
          if (page.kind === "root") {
            await browser.waitFor(
              "document.querySelector('[data-standing-mode=pending]') !== null",
            );
            loading = await browser.evaluate(READ);
            await browser.evaluate("window.finishRefresh()");
            await browser.waitFor("document.querySelector('[data-standing-mode=quiet]') !== null");
          }
          const settled = await browser.evaluate(READ);
          const relabeled = {};
          for (const step of ["fresh", "hour", "pending"]) {
            await browser.evaluate(RELABEL(page.kind, step));
            await browser.evaluate(
              "new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))).then(() => true)",
            );
            relabeled[step] = await browser.evaluate(READ);
          }
          results.push({
            ...page,
            theme,
            pane,
            loading,
            settled,
            relabeled,
            placed: await placeMenu(),
          });
        }
      }
      phase(`${theme} pages`);
      for (const { pane, href } of theme === "light" ? BAND : []) {
        await browser.send("Emulation.setDeviceMetricsOverride", {
          width: pane + 300,
          height: 800,
          deviceScaleFactor: 1,
          mobile: false,
        });
        await browser.send("Page.navigate", { url: `${server.base}${href}` });
        await browser.waitFor("document.readyState === 'complete'");
        await browser.evaluate(
          "document.documentElement.style.setProperty('--tree-pane-width', '300px'), true",
        );
        await browser.waitFor(
          `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-end > .counterpart') !== null`,
        );
        await browser.evaluate(
          "document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))).then(() => true)",
        );
        band.push({ pane, href, ...(await browser.evaluate(READ)) });
      }
      await browser.send("Emulation.setDeviceMetricsOverride", {
        width: 1200,
        height: 800,
        deviceScaleFactor: 1,
        mobile: false,
      });
      // The menu: opened with a click on the chevron, then ArrowDown, End, Home, Escape,
      // and opened again from the keyboard with ArrowUp, then Tab.
      await browser.send("Page.navigate", { url: `${server.base}${PAGES[0].href}` });
      await browser.waitFor(
        `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-end > .counterpart') !== null`,
      );
      await browser.evaluate(
        "document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))).then(() => true)",
      );
      const frames =
        "new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))).then(() => true)";
      const key = async (name, code, keyCode) => {
        for (const type of ["keyDown", "keyUp"]) {
          await browser.send("Input.dispatchKeyEvent", {
            type,
            key: name,
            code,
            windowsVirtualKeyCode: keyCode,
          });
        }
        await browser.evaluate(frames);
        return browser.evaluate(MENU_READ);
      };
      // Up under the pointer, then the pointer away (mb-igva): its hover surface and hairline
      // show only while it is hovered.
      const upAt = await browser.evaluate(UP_AT);
      await browser.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: upAt.x, y: upAt.y });
      await browser.evaluate(frames);
      const upHover = await browser.evaluate(UP_LOOK);
      await browser.send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 700, y: 600 });
      await browser.evaluate(frames);
      ups.push({ theme, hover: upHover, away: await browser.evaluate(UP_LOOK) });
      const menu = { theme, steps: {} };
      menu.steps.closed = await browser.evaluate(MENU_READ);
      const at = await browser.evaluate(MENU_OPEN);
      for (const type of ["mousePressed", "mouseReleased"]) {
        await browser.send("Input.dispatchMouseEvent", {
          type,
          x: at.x,
          y: at.y,
          button: "left",
          clickCount: 1,
        });
      }
      await browser.evaluate(frames);
      menu.steps.clicked = await browser.evaluate(MENU_READ);
      menu.steps.arrowDown = await key("ArrowDown", "ArrowDown", 40);
      menu.steps.arrowDownAgain = await key("ArrowDown", "ArrowDown", 40);
      menu.steps.end = await key("End", "End", 35);
      menu.steps.home = await key("Home", "Home", 36);
      menu.steps.escape = await key("Escape", "Escape", 27);
      menu.steps.arrowUp = await key("ArrowUp", "ArrowUp", 38);
      menu.steps.tab = await key("Tab", "Tab", 9);
      // Open again with a click, then a press outside the button closes it.
      for (const type of ["mousePressed", "mouseReleased"]) {
        await browser.send("Input.dispatchMouseEvent", {
          type,
          x: at.x,
          y: at.y,
          button: "left",
          clickCount: 1,
        });
      }
      await browser.evaluate(frames);
      menu.steps.reopened = await browser.evaluate(MENU_READ);
      for (const type of ["mousePressed", "mouseReleased"]) {
        await browser.send("Input.dispatchMouseEvent", {
          type,
          x: 700,
          y: 600,
          button: "left",
          clickCount: 1,
        });
      }
      await browser.evaluate(frames);
      menu.steps.outside = await browser.evaluate(MENU_READ);
      menus.push(menu);
      // A file the checkout does not track: its slot gives its width back and draws nothing.
      await browser.send("Page.navigate", { url: `${server.base}${ABSENT}` });
      await browser.waitFor(
        `document.querySelector('#preview-pane > .preview-surface-host[data-surface-state="active"] > .file-header .view-header-age [class*=age-]') !== null && performance.getEntriesByType('resource').some((entry) => entry.name.includes('/api/counterpart?'))`,
      );
      await browser.evaluate(frames);
      absent.push({ theme, ...(await browser.evaluate(ABSENT_READ)) });
      // The commit's page, its button placed in the page as a view header's is.
      for (const pane of COMMIT_PANES) {
        await browser.send("Emulation.setDeviceMetricsOverride", {
          width: pane + 300,
          height: 800,
          deviceScaleFactor: 1,
          mobile: false,
        });
        await browser.send("Page.navigate", { url: `${server.base}/commit/${commit}` });
        await browser.waitFor("document.readyState === 'complete'");
        await browser.evaluate(
          "document.documentElement.style.setProperty('--tree-pane-width', '300px'), true",
        );
        await browser.waitFor(
          "document.querySelector('#preview-pane .view-header-end > .counterpart') !== null",
        );
        await browser.evaluate(
          "document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))).then(() => true)",
        );
        commits.push({
          theme,
          pane,
          ...(await browser.evaluate(COMMIT_READ)),
          placed: await placeMenu(),
        });
      }
      phase(theme);
    }
  } finally {
    await browser.close();
    await server.stop();
  }
  process.stdout.write(`${JSON.stringify({ results, menus, absent, commits, ups, band })}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
