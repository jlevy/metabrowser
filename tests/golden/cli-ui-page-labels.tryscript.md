---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden Test: Navigation Page Labels

The shell gives the browser tab its page title and sends a compact label to the native
host when the current pane shows an identity that matches the address.
This session runs the production route readers and label publisher over the pane’s
committed headings. It covers a retained file while a different address loads, same-page
pull request tabs, traversal between equal URLs, stack and commit details, list filters,
and an ordinary browser without a native bridge.

```console
$ node tests/dom/page-labels-session.js
{"name":"direct file link and selected lines","browser":"index.md","messages":1,"native":{"title":"index.md","icon":"fileText","context":"src · Lines 12–18"}}
{"name":"address changes while the previous file is retained","browser":"index.md","messages":1,"native":null}
{"name":"new file commits","browser":"index.md","messages":2,"native":{"title":"index.md","icon":"fileText","context":"docs"}}
{"name":"addressed file view","browser":"index.md","messages":3,"native":{"title":"index.md","icon":"fileText","context":"docs · Table"}}
{"name":"served root preserves its distinct folder glyph","browser":"demo","messages":4,"native":{"title":"demo","icon":"folderDot","context":null}}
{"name":"served root contributors view uses clean context label","browser":"demo","messages":5,"native":{"title":"demo","icon":"folderDot","context":"Contributors"}}
{"name":"served root pulse view uses clean context label","browser":"demo","messages":6,"native":{"title":"demo","icon":"folderDot","context":"Pulse"}}
{"name":"served root pulse releases section uses clean context label","browser":"demo","messages":7,"native":{"title":"demo","icon":"folderDot","context":"Pulse · Releases"}}
{"name":"served root activity view strips internal query fragment","browser":"demo","messages":8,"native":{"title":"demo","icon":"folderDot","context":"Activity"}}
{"name":"PR commits with its draft icon and changed file","browser":"Refine navigation","messages":9,"native":{"title":"Refine navigation","icon":"gitPullRequestDraft","context":"#23 · Changes · src/index.md"}}
{"name":"another tab uses the same PR heading","browser":"Refine navigation","messages":10,"native":{"title":"Refine navigation","icon":"gitPullRequestDraft","context":"#23 · Conversation"}}
{"name":"traversal to an equal URL reports the new entry","browser":"Refine navigation","messages":11,"native":{"title":"Refine navigation","icon":"gitPullRequestDraft","context":"#23 · Conversation"}}
{"name":"redundant address notification is silent","browser":"Refine navigation","messages":11,"native":{"title":"Refine navigation","icon":"gitPullRequestDraft","context":"#23 · Conversation"}}
{"name":"stack overview and selected view","browser":"Stack Overview","messages":12,"native":{"title":"Stack Overview","icon":"layers","context":"#23 · Guided Review"}}
{"name":"commit subject and change context","browser":"feat: share page labels","messages":13,"native":{"title":"feat: share page labels","icon":"gitCommit","context":"abc1234 · src/index.md"}}
{"name":"empty pulls host waits for mounted page","browser":"Pull requests","messages":13,"native":null}
{"name":"pulls overview and filter","browser":"Pull requests","messages":14,"native":{"title":"Pull requests","icon":"list","context":"Closed"}}
{"name":"neutral Commits entry owns the preview","browser":"Commits","messages":15,"native":{"title":"Commits","icon":"gitCommit","context":null}}
{"name":"checkout entry identifies the working tree","browser":"proof.txt","messages":16,"native":{"title":"proof.txt","icon":"fileText","context":"Working tree"}}
{"name":"qualified working tree","browser":"proof.txt","messages":17,"native":{"title":"proof.txt","icon":"fileText","context":"Working tree"}}
{"name":"named branch","browser":"proof.txt","messages":18,"native":{"title":"proof.txt","icon":"fileText","context":"main"}}
{"name":"remote branch","browser":"proof.txt","messages":19,"native":{"title":"proof.txt","icon":"fileText","context":"Remote upstream/main"}}
{"name":"tag with the branch's name","browser":"proof.txt","messages":20,"native":{"title":"proof.txt","icon":"fileText","context":"Tag main"}}
{"name":"fixed revision","browser":"proof.txt","messages":21,"native":{"title":"proof.txt","icon":"fileText","context":"Commit abc1234"}}
{"name":"pull request head","browser":"proof.txt","messages":22,"native":{"title":"proof.txt","icon":"fileText","context":"Pull request #23"}}
{"name":"ordinary browser updates its title without posting","browser":"index.md","messages":22,"native":null}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
