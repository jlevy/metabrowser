// The alignment fixture uses the public file/link helpers and the actual PR and view
// header builders. Only its navigation and sample layout are fixture markup.
import { titleHeading } from "../../src/metabrowser/builtin_plugins/github/pull-page.js";
import {
  readinessBadge,
  readinessIcon,
} from "../../src/metabrowser/builtin_plugins/github/pull-readiness.js";
import { pullStateIcon } from "../../src/metabrowser/builtin_plugins/github/pull-state.js";

const mb = window.metabrowser;
const samples = document.querySelector("#samples");
const pulls = document.querySelector("#pulls");
const navPane = document.createElement("div");
navPane.className = "tree-pane";
const navRows = document.createElement("div");
navRows.id = "tab-files";
navPane.append(navRows);
const proseColumn = document.createElement("div");
samples.append(navPane, proseColumn);
const pairedSamples = [];
for (const size of [null, 13, 16, 20]) {
  for (const name of ["README.md", "config.json", "table.csv"]) {
    const icon = mb.fileTypeIcon(name);
    const row = document.createElement("div");
    row.className = "tree-item tree-file";
    if (size !== null) {
      row.style.fontSize = `${size}px`;
    }
    row.innerHTML = `<span class="tree-item-icon file-identity-icon ${icon.className}" style="${icon.style}">${icon.svg}</span><span class="tree-item-name">${name}</span>`;
    const prose = document.createElement("div");
    prose.className = "metabrowser-kpress-host";
    prose.innerHTML = `<article class="kpress kpress-prose">Read <a href="/view/${name}">${name}</a> in this paragraph.</article>`;
    if (size !== null) {
      prose.querySelector("article").style.fontSize = `${size}px`;
    }
    mb.previewLink(prose, prose.querySelector("a"), { kind: "view", target: { path: name } });
    pairedSamples.push({ name, size: size ?? "default", row, prose: prose.firstElementChild });
    navRows.append(row);
    proseColumn.append(prose);
  }
}
const header = document.createElement("div");
header.className = "fixture-title";
header.append(
  titleHeading(pullStateIcon("open"), ["Align file and pull request icons"], 42).heading,
);
pulls.append(header);
const file = mb.fileTypeIcon("README.md");
const fileHeader = document.createElement("div");
fileHeader.innerHTML = window.MetabrowserViewHeader.create({ esc: mb.escapeHtml }).viewHeaderHtml({
  path: "README.md",
  title: "README.md",
  eyebrow: "",
  iconHtml: file.svg,
  iconClass: file.className,
  iconStyle: file.style,
  line: "",
});
pulls.append(fileHeader);
for (const state of ["open", "merged", "draft", "closed"]) {
  const row = document.createElement("div");
  row.className = "github-pulls-row";
  const heading = document.createElement("div");
  heading.className = "github-pulls-heading";
  const text = document.createElement("span");
  text.className = "github-pull-row-copy";
  text.textContent = "A pull request title";
  heading.append(pullStateIcon(state), text);
  row.append(heading);
  pulls.append(row);
}
const other = document.createElement("div");
other.innerHTML = `<div class="menu-item"><span class="menu-item-icon">${window.MetabrowserIcons.file}</span>Menu item</div>
<div class="search-palette-option"><span class="search-palette-icon">${window.MetabrowserIcons.file}</span><span>Search result</span></div>
<div><span id="category"></span>Category</div>
<span class="counterpart"><span class="counterpart-group"><a class="chip counterpart-open"><span class="counterpart-mark">${window.MetabrowserIcons.file}</span><span class="counterpart-label">View on GitHub</span></a></span></span>
<span class="github-pull-stack-trigger"><span class="github-pull-stack-icon">${mb.pulseGlyph("layers")}</span>Stack</span>`;
const category = new DOMParser().parseFromString(window.MetabrowserIcons.doc, "text/html").body
  .firstElementChild;
category.classList.add("category-icon");
other.querySelector("#category").replaceWith(category);
const outside = document.createElement("a");
outside.id = "outside-issue";
outside.href = "https://github.com/octo/demo/issues/1";
outside.textContent = "An issue";
mb.decorateExternalLink(outside);
other.append(outside);
const outsideGithub = document.createElement("a");
outsideGithub.id = "outside-github";
outsideGithub.href = "https://github.com/octo/demo";
outsideGithub.textContent = "GitHub repository";
mb.decorateExternalLink(outsideGithub);
other.append(outsideGithub);
const ready = { verdict: "ready", tone: "success", label: "Ready to merge" };
other.append(readinessIcon(ready), readinessBadge(ready));
pulls.append(other);
const control = document.createElement("button");
control.className = "icon-btn";
control.id = "standalone";
control.innerHTML = window.MetabrowserIcons.gear;
pulls.append(control);
// The current registry's icons have square viewBoxes. A wide drawing proves the
// intrinsic-width contract independently of those particular shapes.
const natural = document.createElement("p");
natural.id = "natural";
natural.innerHTML =
  '<span class="link-destination-icon file-identity-icon link-icon-leading"><svg viewBox="0 0 48 24"><path d="M0 0h48v24H0z"/></svg></span>Wide file glyph';
pulls.append(natural);

window.__textIconProbe = () => {
  const rect = (element) => {
    const r = element.getBoundingClientRect();
    return { x: r.x, y: r.y, width: r.width, height: r.height };
  };
  const baseline = (before) => {
    const marker = document.createElement("span");
    marker.style.cssText = "display:inline-block;vertical-align:baseline;width:0;height:0";
    before.after(marker);
    const y = rect(marker).y;
    marker.remove();
    return y;
  };
  const capHeight = (after) => {
    const marker = document.createElement("span");
    marker.style.cssText = "display:inline-block;height:0;width:1cap";
    after.after(marker);
    const width = rect(marker).width;
    marker.remove();
    return width;
  };
  const svgInk = (svg) => {
    const b = svg.getBBox();
    const view = svg.viewBox.baseVal;
    const box = rect(svg);
    const scale = box.height / view.height;
    return {
      bottom: box.y + (b.y + b.height - view.y) * scale,
      center: box.y + (b.y + b.height / 2 - view.y) * scale,
    };
  };
  const marks = [
    ...document.querySelectorAll(`
    .file-identity-icon > svg, .github-pull-state-icon > svg,
    .menu-item-icon > svg, .search-palette-icon > svg, .counterpart-mark > svg,
    .link-destination-icon > svg, .github-pull-stack-icon > svg,
    .github-pull-readiness-icon > svg, .github-pull-badge-glyph > svg,
    svg.category-icon, #standalone svg`),
  ].map((element) => ({
    box: rect(element),
    slot: rect(element.parentElement),
    ink: getComputedStyle(element).color,
    usesCenteredLift:
      !element.closest(
        "#standalone,.link-destination-icon,.github-pull-badge-glyph,.github-pull-stack-trigger > .github-pull-stack-icon",
      ) && !(element.matches("svg.category-icon") && !element.closest(".tree-section-heading")),
  }));
  const pairs = pairedSamples.map(({ name, size, row, prose }) => {
    const nav = row.querySelector("svg");
    const inline = prose.querySelector("svg");
    const slotStyle = getComputedStyle(inline.parentElement);
    const iconGap = parseFloat(slotStyle.paddingInlineEnd);
    const afterContent = getComputedStyle(inline.parentElement, "::after").content;
    const navText = row.querySelector(".tree-item-name");
    const tail = document.createElement("span");
    navText.append(tail);
    const navBase = baseline(tail);
    const navCap = capHeight(tail);
    tail.remove();
    const inlineBase = baseline(inline.parentElement);
    const inlineCap = capHeight(inline.parentElement);
    const inlineBox = rect(inline);
    return {
      name,
      size,
      nav: rect(nav),
      inline: inlineBox,
      slot: rect(nav.parentElement),
      inlineSlot: rect(inline.parentElement),
      iconGap,
      afterContent,
      navFont: getComputedStyle(row).fontSize,
      proseFont: getComputedStyle(prose).fontSize,
      navInk: getComputedStyle(nav).color,
      inlineInk: getComputedStyle(inline).color,
      navInkDeltaToCapCenter: Math.abs(svgInk(nav).center - (navBase - navCap / 2)),
      inlineCapHeight: inlineCap,
      inlineCenterFromBaseline: inlineBox.y + inlineBox.height / 2 - inlineBase,
      inlineInkBottomFromBaseline: svgInk(inline).bottom - inlineBase,
    };
  });
  const inkHeight = (svg) => {
    const b = svg.getBBox();
    const view = svg.viewBox.baseVal;
    return b.height * (rect(svg).height / view.height);
  };
  return {
    offset: getComputedStyle(document.documentElement)
      .getPropertyValue("--text-icon-offset-y")
      .trim(),
    marks,
    pairs,
    text: [
      ...document.querySelectorAll(
        ".tree-item-name,.kpress,.github-pull-row-copy,.github-pull-title-text,.view-header-title",
      ),
    ].map(rect),
    wide: rect(natural.querySelector("svg")),
    wideSlot: rect(natural.querySelector(".file-identity-icon")),
    issueInkHeight: inkHeight(document.querySelector("#outside-issue svg")),
    githubInkHeight: inkHeight(document.querySelector("#outside-github svg")),
  };
};
window.__textIconsReady = true;
