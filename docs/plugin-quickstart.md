# Plugin Quickstart

Build a custom Metabrowser view plugin in two files, verify it from the command line,
and inspect built-in plugins for larger patterns.

## How a Plugin Works

A Metabrowser plugin is a directory with a `manifest.toml` and an `index.js`. The
manifest declares file kinds, preview views, optional assets, and optional Python data
hooks or table sources.
The JavaScript entry point registers renderers with the browser SDK
(`window.metabrowser`). Every built-in view is a plugin of this shape;
[Plugin System](project/architecture/arch-plugin-system.md) describes how the host loads
them and walks through adding a file type.

If you already maintain a plugin, check the host before changing its manifest.
[Moving from SDK 0.9 to 0.10](plugin-sdk-reference.md#moving-from-sdk-09-to-010) covers
the progress API and the matching dependency and SDK declaration.

## Minimal Plugin

This plugin gives a Markdown file with a `hello` frontmatter field a **Hello** view.

### 1. Define `manifest.toml`

In an empty working directory, create a folder for plugins and another for the files you
want to browse. The shell example uses `jq` to read the SDK version from the installed
Markdown plugin.

```shell
mkdir -p plugins/hello notes
sdk_version=$(metab plugins show markdown --json | jq -er '.plugin.sdk_version')
cat > plugins/hello/manifest.toml <<EOF
[plugin]
name = "hello"
display_name = "Hello"
version = "0.1.0"
sdk_version = "$sdk_version"

[[kind]]
id = "hello-document"
match = { ext = ".md", frontmatter_has_key = "hello" }
priority = 100

[[view]]
kind = "hello-document"
id = "card"
label = "Hello"
default = true
EOF
```

### 2. Add the `index.js` Renderer

Save this renderer as `plugins/hello/index.js`.

```javascript
(function () {
  const mb = window.metabrowser;

  mb.registerView("hello-document", "card", {
    render(container, ctx) {
      container.innerHTML = mb.render(
        '<section class="mb-plugin-hello">Hello, {{frontmatter.hello}}!</section>',
        ctx,
      );
    },
  });
})();
```

### 3. Verify and Preview Locally

Create a matching file and check which view the host selected.

```shell
cat > notes/greeting.md <<'EOF'
---
hello: Ada
---
EOF
metab show greeting.md -C notes --plugins-dir plugins
```

The report names the kind `hello-document` and the default view `card`. Open the same
file with `metab serve notes/greeting.md --plugins-dir plugins` to see “Hello, Ada!”
in the **Hello** tab.

Plugin discovery happens at startup, so restart the server after changing a manifest or
entry point.

## Built-In Plugin Examples

The repository’s built-in plugins use the same manifest and SDK contract as external
plugins. These three are compact starting points for common shapes:

- **Browser views with cleanup (`html`):**
  [`builtin_plugins/html/`](../src/metabrowser/builtin_plugins/html/) matches `.html`
  and `.htm` in [`manifest.toml`](../src/metabrowser/builtin_plugins/html/manifest.toml)
  and registers two views (`preview` and `source`) in
  [`index.js`](../src/metabrowser/builtin_plugins/html/index.js), returning a
  `dispose()` handle for the sandboxed preview frame and delegating source text to
  `mb.renderSourceView`.
- **Table source and plugin dependency (`delimited`):**
  [`builtin_plugins/delimited/`](../src/metabrowser/builtin_plugins/delimited/) declares
  `requires = ["table"]` and a Python `[[table_source]]` adapter in
  [`manifest.toml`](../src/metabrowser/builtin_plugins/delimited/manifest.toml), parses
  `.csv`, `.tsv`, and `.psv` files in
  [`source.py`](../src/metabrowser/builtin_plugins/delimited/source.py), and mounts the
  shared table view via `mb.plugins.load("table")` in
  [`index.js`](../src/metabrowser/builtin_plugins/delimited/index.js).
- **Python data hook (`binary`):**
  [`builtin_plugins/binary/`](../src/metabrowser/builtin_plugins/binary/) exposes a
  bounded `chunk` route via `[[data_hook]]` in
  [`manifest.toml`](../src/metabrowser/builtin_plugins/binary/manifest.toml) backed by
  [`sidekick.py`](../src/metabrowser/builtin_plugins/binary/sidekick.py) and loads its
  ES module view from [`index.js`](../src/metabrowser/builtin_plugins/binary/index.js).

## Next Steps

- Read the [Plugin SDK Reference](plugin-sdk-reference.md) for all manifest fields,
  renderer methods, table sources, and Python hooks.
- Run the [testing checklist](plugin-sdk-reference.md#testing-checklist) before sharing
  a plugin.
- See [Adding a Programming Language](plugin-adding-a-language.md) when you only need
  source syntax highlighting and file-type recognition for a language.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
