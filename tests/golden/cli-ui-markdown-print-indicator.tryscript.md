---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Document Print Button

A rendered document whose view prints the document itself carries a print button in the
upper right corner of its card: the Markdown file’s Document view and the README on a
folder’s Overview ask for it, and a mount whose host does not ask has none.
The shell’s header has no print button, and printing is the browser’s: the button calls
`window.print()`, as Command-P prints, and the macOS app answers a page’s print with
File > Print’s path.

This browserless session runs the production `builtin_plugins/markdown/index.js`,
`builtin_plugins/markdown/rendered.js`, `builtin_plugins/markdown/print-indicator.js`,
`builtin_plugins/markdown/print-ready.js`, `builtin_plugins/folder/readme-panel.js`, and
the trusted and inert placement modules on a small DOM of its own.
It shows the button in the document’s own card and not a nested transclusion’s, last in
it, named and labelled, owner-marked as the very element `ownDelegate` marked, with no
`id`; that a click prints once and a document’s own copy of its markup prints nothing;
that a click first makes the document ready to print (`print-ready.js`): an image not
yet loaded is made eager and waited for, a second click meanwhile prints nothing more,
and the heading before the image is given its size; that a print in the dark theme
resolves the page light, with the crossfade off, and restores it after, while a rendered
document holds one pair of print listeners for the page; that an inert render has the
same button, and a failed render and a host that does not ask have none; and that
disposing removes it with its listener, so a view mounted again has one.
Where the button lands, that nothing moves when it arrives, and the table of contents
toggle beside it are layout, which `tests/test_document_print_chrome.py` measures in
headless Chrome.

```console
$ node tests/dom/markdown-print-indicator-session.js
{
  "broken": {
    "buttons": 0,
    "card": false
  },
  "click": {
    "documentCopy": 0,
    "waiting": {
      "busy": "true",
      "loading": "eager",
      "prints": 0
    },
    "pageButton": 1,
    "busyAfter": null,
    "headingImage": {
      "ratio": "0.625",
      "width": "1600px"
    },
    "documentListeners": 0
  },
  "disposed": {
    "buttons": 0,
    "listeners": 0,
    "removed": true
  },
  "file": {
    "buttons": 1,
    "ariaLabel": "Print document",
    "className": "icon-btn metabrowser-print-indicator",
    "icon": "<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2\"/><path d=\"M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6\"/><rect x=\"6\" y=\"14\" width=\"12\" height=\"8\" rx=\"1\"/></svg>",
    "id": null,
    "inCard": true,
    "lastInCard": true,
    "ownerMarked": true,
    "pageElement": true,
    "tipText": "Print document",
    "type": "button"
  },
  "hosts": {
    "asked": 1,
    "notAsked": 0,
    "off": 0
  },
  "inert": {
    "buttons": 1,
    "lastInCard": true
  },
  "note": {
    "buttons": 1,
    "lastInCard": true
  },
  "readme": {
    "buttons": 1,
    "lastInCard": true
  },
  "replaced": 1,
  "theme": {
    "printingDark": {
      "anim": false,
      "kpress": "light",
      "theme": "light"
    },
    "afterDark": {
      "anim": true,
      "kpress": "dark",
      "theme": "dark"
    },
    "printingLight": {
      "anim": true,
      "kpress": "light",
      "theme": "light"
    },
    "printListeners": 2,
    "printListenersAfterAll": 0
  },
  "failures": []
}
```
