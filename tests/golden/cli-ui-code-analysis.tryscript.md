---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden tests: Code Analysis folder tab UI session

Runs production `code-analysis-model.js` and `code-analysis-view.js` browserlessly in
Node against route answers recorded by `tests/test_code_analysis_view_session.py`.

## Test: Code tab defaults to ignored=exclude, projects all 11 FDU views, cross-filters, navigates, and retains state across suspend/resume

```console
$ node tests/dom/code-analysis-view-session.js
{
  "default_ignored": "exclude",
  "sections": [
    "code",
    "documents",
    "tree",
    "classification",
    "files",
    "ages"
  ],
  "kpis_exclude": [
    {
      "id": "sloc",
      "value": "134",
      "detail": "13 comments · 21 blank · 2 languages"
    },
    {
      "id": "files",
      "value": "7 files",
      "detail": "28.0 KB (allocated) · 1 dirs · gitignored excluded"
    },
    {
      "id": "docs",
      "value": "125 words",
      "detail": "0.5 pages · 1 doc files"
    },
    {
      "id": "graph",
      "value": "7 symbols",
      "detail": "4 internal deps · 1 cycle"
    }
  ],
  "kpis_include": [
    {
      "id": "sloc",
      "value": "145"
    },
    {
      "id": "files",
      "value": "8 files"
    },
    {
      "id": "docs",
      "value": "125 words"
    },
    {
      "id": "graph",
      "value": "7 symbols"
    }
  ],
  "extensions": [
    ".py",
    ".md",
    ".js"
  ],
  "filter_chip": [
    "Language: javascript (clear)"
  ],
  "filtered_files_count": 0,
  "opened_targets": [
    {
      "path": "src/core.py"
    },
    {
      "path": "guide.md",
      "query": "plain=1"
    },
    {
      "path": "guide.md",
      "fragment": "L4-L9"
    }
  ],
  "error_notices": [
    "fdu is not on PATH; the Code Analysis tab is disabled."
  ],
  "retry_files": "7 files · 28.0 KB (allocated) · 1 dirs · gitignored excluded",
  "graph_warning": "Could not load the dependency graph. Choose Refresh to try again."
}
? 0
```
