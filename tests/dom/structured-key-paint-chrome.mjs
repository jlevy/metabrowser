import assert from "node:assert/strict";
import { launchChrome } from "./chrome-session.mjs";

const [base, revision] = process.argv.slice(2);
const chrome = await launchChrome(process.env.CHROME_BIN, {
  profiles: process.env.CHROME_PROFILES,
});

const pane = "#preview-pane";
const activeCode = `${pane} .metabrowser-source-lines > code.hljs`;
const dollarKeys = ["$schema", "$custom", "$quoted"];
const yamlKeys = [...dollarKeys, "café", "@context"];
const sourceKeys = (language) =>
  language === "yaml" ? [...yamlKeys, "@nested", "quantity"] : [...dollarKeys, "quantity"];
const block = (lang) => `${activeCode}.language-${lang}`;
const testTheme = (theme) => `document.documentElement?.dataset.theme === "${theme}"`;

async function open(path, theme) {
  await chrome.send("Page.navigate", { url: `${base}${path}` });
  await chrome.waitFor(
    `location.pathname === ${JSON.stringify(path.split("#")[0])} && ${testTheme(theme)}`,
  );
}

async function clickNamed(root, name) {
  const target = `[...document.querySelectorAll(${JSON.stringify(root)})].find(
    (el) => el.getClientRects().length && el.textContent.trim() === ${JSON.stringify(name)})`;
  await chrome.waitFor(`Boolean(${target})`);
  await chrome.evaluate(`${target}.click()`);
}

async function keys(selector, texts, label, expected = undefined) {
  await chrome.waitFor(
    `[...document.querySelectorAll(${JSON.stringify(selector)})]
      .filter((el) => el.getClientRects().length).length >= ${texts.length}`,
  );
  const styles = await chrome.evaluate(`(() => {
    const found = [...document.querySelectorAll(${JSON.stringify(selector)})]
      .filter((el) => el.getClientRects().length);
    const style = (el) => {
      const { color, fontWeight, fontStyle } = getComputedStyle(el);
      return { color, fontWeight, fontStyle };
    };
    const ordinary = document.createElement("span");
    ordinary.style.color = "var(--text)";
    ordinary.style.fontWeight = "var(--weight-normal)";
    document.body.append(ordinary);
    const text = style(ordinary);
    ordinary.remove();
    return {
      text,
      keyStyles: Object.fromEntries(found.map((el) => [
        el.textContent.replace(/["':]/g, "").trim(),
        style(el),
      ])),
    };
  })()`);
  for (const token of texts) {
    assert.deepEqual(styles.keyStyles[token], expected ?? styles.text, `${label}: ${token}`);
  }
  return styles.text;
}

async function scalarPaint(host, textPaint, label) {
  const styles = await chrome.evaluate(`(() => {
    const values = [...document.querySelectorAll(${JSON.stringify(
      `${host} :is(.hljs-string, .hljs-number, .hljs-literal)`,
    )})].filter((el) => el.getClientRects().length);
    return Object.fromEntries(values.map((el) => [
      el.textContent, getComputedStyle(el).color,
    ]));
  })()`);
  for (const value of ['"$schema"', "true", "12"]) {
    assert.ok(styles[value] && styles[value] !== textPaint.color, `${label}: accent on ${value}`);
  }
}

try {
  await chrome.send("Emulation.setDeviceMetricsOverride", {
    width: 1200,
    height: 950,
    deviceScaleFactor: 1,
    mobile: false,
  });
  for (const theme of ["light", "dark"]) {
    await chrome.send("Network.setCookie", {
      name: "metabrowser.themeMode",
      value: theme,
      url: base,
    });
    for (const [extension, lang] of [
      ["yml", "yaml"],
      ["json", "json"],
    ]) {
      await open(`/view/settings.${extension}`, theme);
      await clickNamed(`${pane} .tab-bar button`, "Source");
      const host = block(lang);
      const sourcePaint = await keys(`${host} .hljs-attr`, sourceKeys(lang), `${lang} Source`);
      await scalarPaint(host, sourcePaint, `${lang} Source`);
      for (const view of ["Values", "Tree"]) {
        await clickNamed(`${pane} .tab-bar button`, view);
        await keys(
          `${pane} .tok-key`,
          lang === "yaml" ? yamlKeys : dollarKeys,
          `${lang} ${view}`,
          sourcePaint,
        );
      }
    }

    await open("/view/guide.md", theme);
    await clickNamed(`${pane} .tab-bar button`, "Source");
    await keys(`${block("yaml")} .hljs-attr`, sourceKeys("yaml"), "Markdown front matter");

    await clickNamed(`${pane} .tab-bar button`, "Document");
    for (const lang of ["yaml", "json"]) {
      const fenceLang = `${pane} .kpress-code code.language-${lang}`;
      // Pygments marks plain YAML keys and JSON keys with the same token.
      const fenceText = await keys(
        `${fenceLang} .kpress-token-nt`,
        ["$schema", "$custom", "quantity"],
        `${lang} Document fence`,
      );
      if (lang === "yaml") {
        const directives = await chrome.evaluate(`[...document.querySelectorAll(
          ${JSON.stringify(`${fenceLang} .kpress-token-nt`)})]
          .filter((token) => token.textContent.startsWith("%"))
          .map((token) => [token.textContent, getComputedStyle(token).color, getComputedStyle(token).fontWeight])`);
        assert.deepEqual(
          directives.map(([name]) => name),
          ["%YAML", "%TAG"],
        );
        for (const [name, color, weight] of directives) {
          assert.notEqual(color, fenceText.color, `${name} keeps its accent`);
          assert.notEqual(weight, fenceText.fontWeight, `${name} keeps its weight`);
        }
      }
      const details = `${pane} .metabrowser-structured-fence`;
      await clickNamed(`${details} summary`, `Explore ${lang.toUpperCase()}`);
      await clickNamed(`${details}[open] button`, "Source");
      await keys(
        `${details} .source-excerpt code.language-${lang} .hljs-attr`,
        sourceKeys(lang),
        `${lang} fence Source`,
      );
      await clickNamed(`${details}[open] summary`, `Explore ${lang.toUpperCase()}`);
    }

    await open(`/commit/${revision}`, theme);
    for (const lang of ["yaml", "json"]) {
      const line = `${pane} .diff-line-text.language-${lang}`;
      const diffPaint = await keys(`${line} .hljs-attr`, sourceKeys(lang), `${lang} diff`);
      // $custom's value is the same string as the schema property's name.
      await scalarPaint(line, diffPaint, `${lang} diff`);
    }

    await open("/view/sample.html#L1", theme);
    const attr = `${pane} .hljs .hljs-attr`;
    await chrome.waitFor(`Boolean(document.querySelector(${JSON.stringify(attr)}))`);
    const html = await chrome.evaluate(`(() => {
      const token = document.querySelector(${JSON.stringify(attr)});
      return [token.textContent, getComputedStyle(token).color, getComputedStyle(token.closest(".hljs")).color];
    })()`);
    assert.equal(html[0], "title");
    assert.notEqual(html[1], html[2], "HTML attributes keep their accent");
  }
  process.stdout.write("structured keys in both Chrome themes: passed\n");
} catch (error) {
  const page = await chrome.evaluate(`({
    url: location.href,
    tab: [...document.querySelectorAll("#preview-pane .tab-btn")].map((el) => el.outerHTML),
    text: document.querySelector("#preview-pane")?.textContent.slice(0, 500),
    code: [...document.querySelectorAll("#preview-pane code")].map((el) => el.outerHTML.slice(0, 700)),
  })`);
  process.stderr.write(`${JSON.stringify(page)}\n`);
  throw error;
} finally {
  await chrome.close();
}
