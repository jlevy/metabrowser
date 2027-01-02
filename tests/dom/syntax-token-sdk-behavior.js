// DOM-free behavioral contracts for mb.highlightSyntax.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(process.argv[2]);
const syntaxSettings = JSON.parse(process.argv[3]);
const syntaxLanguageByBasename = syntaxSettings.SYNTAX_LANGUAGE_BY_BASENAME;
const syntaxLanguageByExtension = syntaxSettings.SYNTAX_LANGUAGE_BY_EXTENSION;
const compressionCodecs = syntaxSettings.COMPRESSION_CODECS;

function check(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

function createSandbox() {
  const listeners = new Map();
  const documentListeners = new Map();
  const sandbox = {
    AbortController,
    DOMException,
    Map,
    Promise,
    Set,
    TextEncoder,
    URL,
    clearInterval,
    clearTimeout,
    console,
    fetch: () => Promise.reject(new Error("fetch unavailable in syntax SDK test")),
    location: { origin: "http://localhost" },
    METABROWSER_SETTINGS: {
      SYNTAX_HIGHLIGHT_MAX_BYTES: 512 * 1024,
      SYNTAX_LANGUAGE_BY_BASENAME: syntaxLanguageByBasename,
      SYNTAX_LANGUAGE_BY_EXTENSION: syntaxLanguageByExtension,
      COMPRESSION_CODECS: compressionCodecs,
    },
    setInterval,
    setTimeout,
    addEventListener(type, listener) {
      const entries = listeners.get(type) ?? [];
      entries.push(listener);
      listeners.set(type, entries);
    },
    removeEventListener(type, listener) {
      listeners.set(
        type,
        (listeners.get(type) ?? []).filter((entry) => entry !== listener),
      );
    },
    dispatchEvent(event) {
      for (const listener of listeners.get(event.type) ?? []) {
        listener(event);
      }
      return true;
    },
    document: {
      cookie: "",
      head: { append() {} },
      body: { append() {} },
      documentElement: { getAttribute: () => null },
      addEventListener(type, listener) {
        const entries = documentListeners.get(type) ?? [];
        entries.push(listener);
        documentListeners.set(type, entries);
      },
      createElement(tag) {
        return {
          tagName: String(tag).toUpperCase(),
          addEventListener() {},
          append() {},
          getAttribute: () => null,
          setAttribute() {},
        };
      },
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  return sandbox;
}

function load(sandbox, relativePath) {
  const filename = path.basename(relativePath);
  vm.runInContext(fs.readFileSync(path.join(repoRoot, relativePath), "utf-8"), sandbox, {
    filename,
  });
}

function loadSdk(sandbox) {
  for (const filename of [
    "request-error.js",
    "formatters.js",
    "inventory-scope.js",
    "resource-context.js",
    "view-state.js",
    "navigation.js",
  ]) {
    load(sandbox, `src/metabrowser/static/${filename}`);
  }
  load(sandbox, "src/metabrowser/static/plugin-sdk.js");
  // The helpers a view's renderer calls, which the shell loads with the compositor.
  load(sandbox, "src/metabrowser/static/plugin-sdk-views.js");
}

async function main() {
  const ready = createSandbox();
  load(ready, "src/metabrowser/static/vendor/highlight.min.js");
  // Every grammar the shell's prefetched tier loads after the runtime: those vendored
  // beside it and the first-party ports in static/syntax/.
  const vendorDir = "src/metabrowser/static/vendor";
  for (const name of fs.readdirSync(path.join(repoRoot, vendorDir)).sort()) {
    if (/^highlight-.+\.min\.js$/.test(name)) {
      load(ready, `${vendorDir}/${name}`);
    }
  }
  const syntaxDir = "src/metabrowser/static/syntax";
  for (const name of fs.readdirSync(path.join(repoRoot, syntaxDir)).sort()) {
    if (name.endsWith(".js")) {
      load(ready, `${syntaxDir}/${name}`);
    }
  }
  // An earlier auto-detected block can compile YAML before the view helpers arrive.
  ready.hljs.highlightAuto("one line of generic text");
  loadSdk(ready);
  const readySyntaxFallbacks = [];
  ready.metabrowser.perf = {
    measure(label, work, metadata) {
      readySyntaxFallbacks.push({ label, metadata });
      return work();
    },
    measureAsync(_label, work) {
      return work();
    },
  };

  for (const [extension, language] of Object.entries(syntaxLanguageByExtension)) {
    check(
      ready.hljs.getLanguage(language),
      `${extension} maps to unavailable shipped grammar ${language}`,
    );
    check(
      ready.metabrowser.langForExtension(extension) === language,
      `${extension} should resolve through the injected registry`,
    );
  }
  for (const [basename, language] of Object.entries(syntaxLanguageByBasename)) {
    check(ready.hljs.getLanguage(language), `${basename} maps to unavailable grammar ${language}`);
    check(
      ready.metabrowser.langForPath(`nested/${basename}`) === language,
      `${basename} should resolve through the injected basename registry`,
    );
  }
  check(ready.metabrowser.langForExtension(".unknown") === "", "unknown extensions stay plain");
  check(ready.metabrowser.langForPath("Makefile.gz") === "makefile", "compressed names resolve");
  check(ready.metabrowser.langForPath("Makefile.zst") === "makefile", "zstd basenames resolve");
  check(ready.metabrowser.langForPath("nested/app.py.zst") === "python", "zstd extensions resolve");
  check(ready.metabrowser.langForPath("nested/app.rs.bz2") === "rust", "bz2 extensions resolve");
  check(
    ready.metabrowser.langForPath("nested/app.ts.xz") === "typescript",
    "xz extensions resolve",
  );
  check(ready.metabrowser.langForPath("nested/example.rs") === "rust", "paths infer extensions");

  const sourceStyle = new Map();
  const sourceContainer = {
    classList: {
      add(name) {
        this.added = name;
      },
    },
    style: {
      setProperty(name, value) {
        sourceStyle.set(name, value);
      },
      removeProperty(name) {
        sourceStyle.delete(name);
      },
    },
    innerHTML: "",
    querySelector: () => null,
  };
  ready.metabrowser.renderSourceView(sourceContainer, {
    content: "const literal = '<script>';",
    ext: ".ts",
  });
  check(
    sourceContainer.classList.added === "metabrowser-source-host",
    "shared source renderer should install the host class",
  );
  check(
    sourceContainer.innerHTML.includes('class="language-typescript"'),
    "shared source renderer should use the injected grammar mapping",
  );
  check(
    sourceContainer.innerHTML.includes("&lt;script&gt;") &&
      !sourceContainer.innerHTML.includes("'<script>'"),
    "shared source renderer should escape exact source text",
  );
  const excerpt = {
    ...sourceContainer,
    ownerDocument: { createElement: () => ({ setAttribute() {} }) },
    querySelector: () => ({
      prepend(element) {
        excerpt.copy = element.textContent;
      },
    }),
    querySelectorAll: () => [],
  };
  const authored = "\r\n  key: <long-value>\r\n\r\n";
  ready.metabrowser.renderSourceView(
    excerpt,
    { content: authored, ext: ".yaml" },
    { lineStart: 1 },
  );
  assert.equal(excerpt.copy, authored, "copy retains authored leading blank and CRLF");
  const displayed = [...excerpt.innerHTML.matchAll(/data-line="(\d+)">([^<]*)<\/span>/g)].map(
    (match) => [match[1], match[2]],
  );
  assert.deepEqual(
    displayed,
    [
      ["1", ""],
      ["2", "  key: &lt;long-value&gt;"],
      ["3", ""],
    ],
    "wrapped source keeps one label per authored line",
  );
  ready.metabrowser.renderSourceView(sourceContainer, {
    content: "target:\n\tbuild\n",
    ext: "",
    path: "nested/Makefile",
  });
  check(
    sourceContainer.innerHTML.includes('class="language-makefile"'),
    "shared source renderer should highlight extensionless source names",
  );
  check(
    !sourceStyle.has("--mb-gutter-digits"),
    "untruncated source view must not force a reserved gutter width",
  );
  ready.metabrowser.renderSourceView(sourceContainer, {
    content: "line 1\nline 2\n",
    ext: ".txt",
    content_truncated: true,
    bytes_read: 14,
    size: 20_000,
  });
  check(
    sourceStyle.get("--mb-gutter-digits") === "6",
    "truncated source view must reserve at least 6 gutter digits",
  );
  ready.metabrowser.renderSourceView(sourceContainer, {
    content: "x\n".repeat(100),
    ext: ".txt",
    content_truncated: true,
    bytes_read: 200,
    size: 4_000_000,
  });
  check(
    sourceStyle.get("--mb-gutter-digits") === "7",
    "truncated source view should scale reserved gutter digits for 1M+ estimated lines",
  );
  ready.metabrowser.renderSourceView(sourceContainer, {
    content: "short\n",
    ext: ".txt",
  });
  check(
    !sourceStyle.has("--mb-gutter-digits"),
    "re-rendering an untruncated file into the same host must clear --mb-gutter-digits",
  );

  // Code that is not highlighted is written `no-highlight`, as a child of the gridded
  // <pre>, and nothing else is. The stylesheet selects exactly that
  // (`pre.code-block.metabrowser-source-lines:has(> code.no-highlight)`) to give such
  // a window the line pitch it had before the gutter; tests/test_source_line_anchors.py
  // holds the rule.
  const unhighlighted =
    /<pre class="code-block metabrowser-source-lines"><span class="source-line-numbers"[^>]*>[^<]*<\/span><code class="plaintext no-highlight">/;
  const pastTheBound = `${"x".repeat(79)}\n`.repeat((512 * 1024) / 80 + 1);
  check(
    new TextEncoder().encode(pastTheBound).length > 512 * 1024,
    "the fixture should be past the highlight bound",
  );
  for (const [label, data] of [
    ["a text file past the highlight bound", { content: pastTheBound, ext: ".txt" }],
    ["a source file past the highlight bound", { content: pastTheBound, ext: ".py" }],
    [
      "a file the server will not highlight",
      { content: "a\n", ext: ".py", highlight_disabled: true },
    ],
  ]) {
    ready.metabrowser.renderSourceView(sourceContainer, data);
    check(unhighlighted.test(sourceContainer.innerHTML), `${label} should be written no-highlight`);
  }
  for (const [label, data] of [
    ["a text file within the bound", { content: pastTheBound.slice(0, 512 * 1024), ext: ".txt" }],
    ["a source file", { content: "a = 1\n", ext: ".py" }],
    ["a file with no known language", { content: "a\n", ext: ".zzz" }],
  ]) {
    ready.metabrowser.renderSourceView(sourceContainer, data);
    const pre = sourceContainer.innerHTML.slice(sourceContainer.innerHTML.indexOf("<pre"));
    check(
      pre.startsWith('<pre class="code-block metabrowser-source-lines">') &&
        !pre.includes("no-highlight"),
      `${label} is highlighted, so it should not be written no-highlight`,
    );
  }

  const markdownSource = fs.readFileSync(
    path.join(repoRoot, "src/metabrowser/builtin_plugins/markdown/source.js"),
    "utf-8",
  );
  const markdownModule = await import(
    `data:text/javascript;base64,${Buffer.from(markdownSource).toString("base64")}`
  );
  // The Markdown Source tab renders through the shared source view: front matter and
  // body are YAML and Markdown blocks under one gutter, with one whole-text payload.
  const markdownText = "---\ntitle: Example\n---\n# Heading\n";
  markdownModule.renderMarkdownSource(
    sourceContainer,
    { raw: { content: markdownText, ext: ".md" } },
    ready.metabrowser,
  );
  const markdownHtml = sourceContainer.innerHTML;
  check(
    markdownHtml.includes(
      `<code data-mb-copy-payload class="no-highlight" hidden>${markdownText}</code>`,
    ),
    "frontmatter Source should retain one exact whole-document copy payload",
  );
  check(
    markdownHtml.includes(
      '<code class="language-yaml">---\ntitle: Example\n---\n</code><code class="language-markdown"># Heading\n</code></pre>',
    ),
    "the YAML block should end its closing-delimiter line and the Markdown block follow it",
  );
  check(
    markdownHtml.includes(">1\n2\n3\n4</span>"),
    "one gutter should number the front matter and the body together",
  );
  const markdownCrLf = "---\r\ntitle: Example\r\n---\r\n<script>\r\n";
  markdownModule.renderMarkdownSource(
    sourceContainer,
    { raw: { content: markdownCrLf, ext: ".md" } },
    ready.metabrowser,
  );
  check(
    sourceContainer.innerHTML.includes(
      '<code class="language-yaml">---\ntitle: Example\n---\n</code><code class="language-markdown">&lt;script&gt;\n</code>',
    ),
    "CRLF frontmatter should show the lines the browser parses, and escape the body",
  );
  check(
    !sourceContainer.innerHTML.includes("<script>"),
    "frontmatter Source should escape its whole-document payload and visible body",
  );
  markdownModule.renderMarkdownSource(
    sourceContainer,
    { raw: { content: "---\nnever: closed\n", ext: ".md" } },
    ready.metabrowser,
  );
  check(
    sourceContainer.innerHTML.includes(
      '<code class="language-markdown">---\nnever: closed\n</code>',
    ) && !sourceContainer.innerHTML.includes("data-mb-copy-payload"),
    "unclosed front matter should stay one Markdown block",
  );

  // A partly loaded file is the notice, the code, then the Load more footer, in that
  // order: a reader who reached the end of what loaded finds the control there. Front
  // matter does not change it, though it shows as one block while more remains.
  const partialOrder = (content) => {
    markdownModule.renderMarkdownSource(
      sourceContainer,
      {
        raw: { content, ext: ".md", content_truncated: true, bytes_read: 64, size: 4096 },
      },
      ready.metabrowser,
    );
    const html = sourceContainer.innerHTML;
    const at = (text) => {
      const first = html.indexOf(text);
      check(
        first >= 0 && html.indexOf(text, first + 1) < 0,
        `a partly loaded Markdown Source should have exactly one ${text}`,
      );
      return first;
    };
    return {
      html,
      notice: at('<div class="notice-row partial-notice metabrowser-source-truncation-warning"'),
      wrap: at('<div class="content-copy-wrap">'),
      code: at('<pre class="code-block'),
      codeEnd: at("</pre></div>"),
      footer: at('<div class="notice-row partial-notice metabrowser-source-more-footer"'),
    };
  };
  for (const content of ["# Heading\nbody\n", "---\ntitle: Example\n---\n# Heading\n"]) {
    const partial = partialOrder(content);
    check(
      partial.notice === 0 &&
        partial.notice < partial.wrap &&
        partial.wrap < partial.code &&
        partial.code < partial.codeEnd &&
        partial.codeEnd + "</pre></div>".length === partial.footer,
      "a partly loaded Markdown Source should be the notice, the code, then the footer",
    );
    const footer = partial.html.slice(partial.footer);
    check(
      footer.includes('data-position="bottom"') &&
        footer.includes('class="btn metabrowser-load-more"') &&
        footer.endsWith("Load more</button></div>") &&
        footer.includes("</span></div><button"),
      "the Load more footer should be the last thing in a partly loaded Markdown Source",
    );
    check(
      partial.html.slice(0, partial.wrap).includes('data-position="top"'),
      "the notice ahead of the code should be the top one",
    );
  }
  markdownModule.renderMarkdownSource(
    sourceContainer,
    { raw: { content: "# Heading\nbody\n", ext: ".md" } },
    ready.metabrowser,
  );
  check(
    sourceContainer.innerHTML.startsWith('<div class="content-copy-wrap">') &&
      sourceContainer.innerHTML.endsWith("</pre></div>") &&
      !sourceContainer.innerHTML.includes("partial-notice"),
    "a whole Markdown Source should have neither notice nor footer",
  );

  const source = "/* first line\n+ * second line */";
  const lines = await ready.metabrowser.highlightSyntax(source, "javascript");
  check(Array.isArray(lines), "ready grammar should return token lines");
  check(lines.length === 2, `expected two token lines, got ${lines.length}`);
  check(
    lines.map((runs) => runs.map((run) => run.text).join("")).join("\n") === source,
    "token line text must round-trip exactly",
  );
  check(
    lines.every((runs) => runs.some((run) => run.classes.includes("hljs-comment"))),
    "a multiline token class must remain active across the newline",
  );
  check(
    lines.every((runs) => runs.every((run) => !Object.hasOwn(run, "nodeType"))),
    "token runs must be plain data rather than DOM nodes",
  );
  const trailing = await ready.metabrowser.highlightSyntax("const value = 1;\n", "javascript");
  check(trailing?.length === 2, "a trailing newline must retain its empty final token line");

  const yaml = String.raw`$schema: "$value"
café: "café"
"@context": true
"say \"Hi\"": "say \"Hi\""
'can''t': 'can''t'
config: {"$schema":true,"space key":4,inner:[foo:true,"quoted: scalar"]}
commented: { # comment before the first key
  first: true, # comment before the second key
  &anchor !!str second: false,
  !<tag:yaml.org,2002:str> &other third: https://example.org
}
link: https://example.org
nested:
  - café: 12
ordinary: "$schema"
`;
  for (const alias of ["yaml", "yml"]) {
    const yamlTokens = await ready.metabrowser.highlightSyntax(yaml, alias);
    assert.equal(yamlTokens?.map((runs) => runs.map((run) => run.text).join("")).join("\n"), yaml);
    const runs = yamlTokens.flat();
    const withClass = (kind) =>
      Array.from(
        runs.filter((run) => run.classes.includes(kind)),
        (run) => run.text,
      );
    assert.deepEqual(withClass("hljs-attr"), [
      "$schema:",
      "café:",
      '"@context":',
      String.raw`"say \"Hi\"":`,
      "'can''t':",
      "config:",
      '"$schema":',
      '"space key":',
      "inner:",
      "commented:",
      "first:",
      "second:",
      "third:",
      "link:",
      "nested:",
      "café:",
      "ordinary:",
    ]);
    for (const value of [
      '"$schema"',
      '"café"',
      String.raw`"say \"Hi\""`,
      "foo:true",
      '"quoted: scalar"',
      "https://example.org",
    ]) {
      assert.ok(withClass("hljs-string").includes(value), `${alias} keeps ${value} a string`);
    }
    assert.deepEqual(withClass("hljs-literal"), ["true", "true", "true", "false"]);
    assert.deepEqual(withClass("hljs-number"), ["4", "12"]);
  }

  const vendoredEntities = ready.hljs.highlight("&<>\"'", {
    language: "plaintext",
    ignoreIllegals: true,
  }).value;
  check(
    vendoredEntities === "&amp;&lt;&gt;&quot;&#x27;",
    `vendored Highlight.js entity vocabulary changed: ${vendoredEntities}`,
  );

  let highlightOptions = null;
  ready.hljs = {
    getLanguage: () => true,
    highlight(_text, options) {
      highlightOptions = options;
      return {
        value:
          '<span class="hljs-string">&amp;&lt;&gt;&quot;&#x27;</span>' +
          '<span class="hljs-variable language_">x</span>',
      };
    },
  };
  const entityLines = await ready.metabrowser.highlightSyntax("&<>\"'x", "javascript");
  check(entityLines?.[0]?.map((run) => run.text).join("") === "&<>\"'x", "entities decode");
  check(
    entityLines?.[0]?.at(-1)?.classes.includes("language_") === true,
    "validated Highlight.js helper classes should survive",
  );
  check(highlightOptions?.ignoreIllegals === true, "lexer calls must ignore illegal lexemes");

  const malformedMarkup = [
    "<em>plain</em>",
    '<span id="x" class="hljs-keyword">plain</span>',
    '<span class="plain">plain</span>',
    '<span class="hljs-keyword invalid!">plain</span>',
    "&nbsp;",
    '<span class="hljs-keyword">plain',
  ];
  for (const value of malformedMarkup) {
    ready.hljs.highlight = () => ({ value });
    check(
      (await ready.metabrowser.highlightSyntax("plain", "javascript")) === null,
      `malformed highlighter markup should return null: ${value}`,
    );
  }
  ready.hljs.highlight = () => {
    throw new Error("simulated grammar failure");
  };
  check(
    (await ready.metabrowser.highlightSyntax("plain", "javascript")) === null,
    "lexer exceptions should return null",
  );
  check(
    readySyntaxFallbacks.filter(({ label }) => label === "syntaxHighlight:fallback:markup_rejected")
      .length === malformedMarkup.length,
    "rejected markup should expose one fixed fallback reason per request",
  );
  check(
    readySyntaxFallbacks.at(-1)?.label === "syntaxHighlight:fallback:lexer_threw" &&
      readySyntaxFallbacks.at(-1)?.metadata.language === "javascript" &&
      readySyntaxFallbacks.at(-1)?.metadata.input_bytes === 5,
    "lexer exceptions should expose bounded diagnostic metadata",
  );

  const bounded = createSandbox();
  bounded.METABROWSER_SETTINGS = {
    SYNTAX_HIGHLIGHT_MAX_BYTES: 4,
    SYNTAX_LANGUAGE_BY_BASENAME: syntaxLanguageByBasename,
    SYNTAX_LANGUAGE_BY_EXTENSION: syntaxLanguageByExtension,
  };
  load(bounded, "src/metabrowser/static/vendor/highlight.min.js");
  loadSdk(bounded);
  const boundedSyntaxFallbacks = [];
  bounded.metabrowser.perf = {
    measure(label, work, metadata) {
      boundedSyntaxFallbacks.push({ label, metadata });
      return work();
    },
    measureAsync(_label, work) {
      return work();
    },
  };
  check(
    Array.isArray(await bounded.metabrowser.highlightSyntax("éé", "javascript")),
    "UTF-8 input at the injected byte bound should highlight",
  );
  check(
    (await bounded.metabrowser.highlightSyntax("ééx", "javascript")) === null,
    "UTF-8 input beyond the injected byte bound should stay plain",
  );
  check(
    boundedSyntaxFallbacks.length === 1 &&
      boundedSyntaxFallbacks[0].label === "syntaxHighlight:fallback:over_limit" &&
      boundedSyntaxFallbacks[0].metadata.input_bytes === 5,
    "over-limit input should expose its measured fallback reason",
  );
  check(
    bounded.metabrowser.isLargeTextPreview({ content: "éé" }) === false &&
      bounded.metabrowser.isLargeTextPreview({ content: "ééx" }) === true,
    "regular previews and syntax tokens should share the injected UTF-8 byte bound",
  );
  check(
    bounded.metabrowser.isLargeTextPreview({ size: 4 }) === false &&
      bounded.metabrowser.isLargeTextPreview({ size: 5 }) === true,
    "DOM-free reconstructed inputs should share the injected byte bound",
  );
  check(
    bounded.metabrowser.isLargeTextPreview({
      content: "éé",
      content_truncated: true,
      size: 1_000_000,
    }) === false,
    "a bounded loaded prefix should highlight even when the backing file is larger",
  );
  check(
    bounded.metabrowser.isLargeTextPreview({ content: "éé", highlight_disabled: true }) === true,
    "an explicit server decision should disable highlighting",
  );

  const delayed = createSandbox();
  loadSdk(delayed);
  let settled = false;
  const pending = delayed.metabrowser.highlightSyntax("$schema: one", "yaml").then((value) => {
    settled = true;
    return value;
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  check(!settled, "syntax request should wait while prefetched assets are pending");
  load(delayed, "src/metabrowser/static/vendor/highlight.min.js");
  delayed.dispatchEvent({ type: "metabrowser:optional-asset-loaded" });
  const delayedLines = await pending;
  assert.equal(
    delayedLines?.[0]?.find((run) => run.text === "$schema:")?.classes.includes("hljs-attr"),
    true,
    "a pending token request uses the extended grammar when the library arrives",
  );

  const unavailable = createSandbox();
  loadSdk(unavailable);
  const unavailableSyntaxFallbacks = [];
  unavailable.metabrowser.perf = {
    measure(label, work, metadata) {
      unavailableSyntaxFallbacks.push({ label, metadata });
      return work();
    },
    measureAsync(_label, work) {
      return work();
    },
  };
  const missing = unavailable.metabrowser.highlightSyntax("plain", "not-a-language");
  unavailable.dispatchEvent({ type: "metabrowser:optional-assets-loaded" });
  check((await missing) === null, "terminal asset failure should settle to null");
  check(
    (await unavailable.metabrowser.highlightSyntax("plain", "not-a-language")) === null,
    "unknown language after terminal settlement should return null immediately",
  );
  check(
    unavailableSyntaxFallbacks.length === 2 &&
      unavailableSyntaxFallbacks.every(
        ({ label, metadata }) =>
          label === "syntaxHighlight:fallback:no_grammar" &&
          metadata.language === "not-a-language" &&
          metadata.input_bytes === 5,
      ),
    "unknown grammars should expose a fixed fallback reason before and after settlement",
  );

  // The service loads with the first view, which can be after the optional assets
  // settled. The event has been and gone; the shell's prefetch chain leaves a flag
  // behind it, and a request for a grammar that never arrived must not wait forever.
  const late = createSandbox();
  late.METABROWSER_OPTIONAL_ASSETS_SETTLED = true;
  loadSdk(late);
  const lateResult = await Promise.race([
    late.metabrowser.highlightSyntax("plain", "not-a-language"),
    new Promise((resolve) => setTimeout(() => resolve("still waiting"), 200)),
  ]);
  check(
    lateResult === null,
    `a service loaded after settlement should answer null at once, got ${lateResult}`,
  );

  const aborting = createSandbox();
  loadSdk(aborting);
  const controller = new AbortController();
  const aborted = aborting.metabrowser.highlightSyntax("plain", "javascript", {
    signal: controller.signal,
  });
  controller.abort();
  let abortName = "";
  try {
    await aborted;
  } catch (error) {
    abortName = error?.name ?? "";
  }
  check(abortName === "AbortError", `expected AbortError, got ${abortName || "no rejection"}`);
  console.log("syntax token SDK OK");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
