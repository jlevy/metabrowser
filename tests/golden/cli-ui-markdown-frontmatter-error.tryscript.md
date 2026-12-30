---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: A Front Matter Error Is Shown Once

The server parses a Markdown file’s front matter from the file’s own bytes, on a served
folder and on a pinned revision alike, and when it cannot its render’s
`frontmatter_error` diagnostic says so in a sentence for the reader, with the parser’s
reason beside it in `frontmatter_error_detail` (`cli-api-pin-frontmatter.tryscript.md`).
KPress draws its Frontmatter error notice ahead of the document; an inert render’s
allowlist cannot keep that box, so the server takes it out of the inert HTML
(`cli-api-frontmatter-bounds.tryscript.md`) and the page draws the same notice from the
diagnostic (`builtin_plugins/markdown/inert-render.js`).

This browserless session mounts the production Document view, `mountRenderedMarkdown` in
`builtin_plugins/markdown/rendered.js`, with the production wiki preprocessing run in
place of its Worker, over a trusted render, inert renders with and without the
front-matter error, and one whose only diagnostic is that error.
Each document’s preamble, at the top of its prose, holds one notice with that sentence
and not the parser’s reason (`detailShown`), and the Diagnostics disclosure lists the
render’s other diagnostics in a field and value table.
The disclosure starts closed, and appears only when there are other diagnostics to list.
`sentText` checks what the view sent to render: ordinary Markdown without wiki syntax
uses GET (no POSTed `sourceText`) and attaches Obsidian heading anchors post-render on
trusted renders only, while a note with wiki syntax POSTs its front matter verbatim with
no heading anchors injected into the source.

```console
$ node tests/dom/markdown-frontmatter-error-session.js
{
  "trusted": {
    "inProse": true,
    "children": [
      {
        "notice": "Frontmatter error",
        "role": "alert",
        "reason": "The frontmatter could not be read."
      },
      {
        "disclosure": "Diagnostics",
        "startsClosed": true,
        "headers": [
          "Field",
          "Value"
        ],
        "fields": [
          [
            "type",
            "broken_anchor"
          ],
          [
            "message",
            "Link to #missing and text <b>anchor</b> & \"quotes\""
          ],
          [
            "severity",
            "warning"
          ]
        ]
      }
    ],
    "notices": 1,
    "detailShown": false
  },
  "inert": {
    "inProse": true,
    "children": [
      {
        "notice": "Frontmatter error",
        "role": "status",
        "reason": "The frontmatter could not be read."
      },
      {
        "disclosure": "Diagnostics",
        "startsClosed": true,
        "headers": [
          "Field",
          "Value"
        ],
        "fields": [
          [
            "type",
            "broken_anchor"
          ],
          [
            "message",
            "Link to #missing and text <b>anchor</b> & \"quotes\""
          ],
          [
            "severity",
            "warning"
          ]
        ]
      }
    ],
    "notices": 1,
    "detailShown": false
  },
  "inertOnlyFrontmatterError": {
    "inProse": true,
    "children": [
      {
        "notice": "Frontmatter error",
        "role": "status",
        "reason": "The frontmatter could not be read."
      }
    ],
    "notices": 1,
    "detailShown": false
  },
  "inertWithoutFrontmatterError": {
    "inProse": true,
    "children": [
      {
        "disclosure": "Diagnostics",
        "startsClosed": true,
        "headers": [
          "Field",
          "Value"
        ],
        "fields": [
          [
            "type",
            "broken_anchor"
          ],
          [
            "message",
            "Link to #missing and text <b>anchor</b> & \"quotes\""
          ],
          [
            "severity",
            "warning"
          ],
          [
            "message",
            "The document contains extra prose."
          ]
        ]
      }
    ],
    "notices": 0,
    "detailShown": false
  },
  "sentText": {
    "renders": 4,
    "ordinaryUsesGet": true,
    "trustedHeadingAnchoredInDom": true,
    "inertHeadingAnchoredInDom": false,
    "wikiFrontMatterAsWritten": true,
    "wikiNoHeadingAnchorInSource": true
  }
}
? 0
```
