# Plugin Quickstart

A Metabrowser plugin is a directory with a `manifest.toml` and an `index.js`. The
manifest declares file kinds, preview views, optional assets, and optional Python data
hooks. The JavaScript entry point registers renderers with the browser SDK. Every
built-in view is a plugin of this shape;
[Plugin System](project/architecture/arch-plugin-system.md) describes how the host loads
them and walks through adding a file type.

If you already maintain a plugin, check the host before changing its manifest.
[Moving from SDK 0.9 to 0.10](plugin-sdk-reference.md#moving-from-sdk-09-to-010) covers
the progress API and the matching dependency and SDK declaration.

## Minimal Plugin

This plugin gives a Markdown file with a `hello` frontmatter field a **Hello** view.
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

For manifest fields, renderer methods, and Python hooks, see the
[Plugin SDK Reference](plugin-sdk-reference.md).
Use its [testing checklist](plugin-sdk-reference.md#testing-checklist) before sharing a
plugin.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
