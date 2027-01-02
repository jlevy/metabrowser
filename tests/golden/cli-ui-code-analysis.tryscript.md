---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden tests: Code Analysis folder tab UI session

Runs the production report-only model and view against recorded report responses.
Synthetic coverage and folder cases distinguish missing measurements from zero and
account for root files and omitted paths.
Deferred replies cover scope, error, remedy and disposal races even when a transport
ignores cancellation.

## Test: Code summary keeps measured counts, ignored scope and retained state consistent

```console
$ node tests/dom/code-analysis-view-session.js
{
  "default_ignored": "exclude",
  "excluded": {
    "totals": {
      "label": "Total",
      "cells": [
        "134",
        "13",
        "21",
        "100.0%"
      ]
    },
    "coverage": "6 of 6 source files measured",
    "notes": [],
    "language_rows": [
      {
        "language": "python",
        "label": "python",
        "cells": [
          "124",
          "12",
          "20",
          "92.5%"
        ]
      },
      {
        "language": "javascript",
        "label": "javascript",
        "cells": [
          "10",
          "1",
          "1",
          "7.5%"
        ]
      }
    ],
    "folders": [
      {
        "name": "src/",
        "code": "134",
        "share": "100.0%"
      }
    ]
  },
  "included": {
    "totals": {
      "label": "Total",
      "cells": [
        "145",
        "13",
        "21",
        "100.0%"
      ]
    },
    "coverage": "7 of 7 source files measured",
    "notes": [],
    "language_rows": [
      {
        "language": "python",
        "label": "python",
        "cells": [
          "135",
          "12",
          "20",
          "93.1%"
        ]
      },
      {
        "language": "javascript",
        "label": "javascript",
        "cells": [
          "10",
          "1",
          "1",
          "6.9%"
        ]
      }
    ],
    "folders": [
      {
        "name": "src/",
        "code": "134",
        "share": "92.4%"
      },
      {
        "name": "Other paths",
        "code": "11",
        "share": "7.6%"
      }
    ]
  },
  "partial": {
    "totals": {
      "label": "Total",
      "cells": [
        "4",
        "6",
        "1",
        "100.0%"
      ]
    },
    "coverage": "2 of 3 source files measured · 1 unsupported · 1 missing record",
    "notes": [
      "Partial report: totals cover only the files FDU could inspect.",
      "1 scan error may have left out some paths."
    ],
    "language_rows": [
      {
        "language": "python",
        "label": "python",
        "cells": [
          "4",
          "0",
          "0",
          "100.0%"
        ]
      },
      {
        "language": "shell",
        "label": "shell",
        "cells": [
          "0",
          "6",
          "1",
          "0.0%"
        ]
      },
      {
        "language": "css",
        "label": "cssUnmeasured",
        "cells": [
          "—",
          "—",
          "—",
          "—"
        ]
      }
    ],
    "folders": []
  },
  "edge_cases": {
    "mixed": {
      "sourceFiles": 3,
      "analyzedFiles": 2,
      "missingRecords": 1,
      "unsupportedFiles": 1,
      "codeLines": 4,
      "commentLines": 6,
      "blankLines": 1,
      "complete": false,
      "coverageText": "2 of 3 source files measured · 1 unsupported · 1 missing record",
      "notes": [
        "Partial report: totals cover only the files FDU could inspect.",
        "1 scan error may have left out some paths."
      ]
    },
    "unknown_code_lines": null,
    "empty_code_lines": 0,
    "unsupported_code_lines": null,
    "folder_remainder": [
      {
        "name": "src/",
        "path": "src",
        "codeLines": 40,
        "share": 0.4,
        "isOther": false
      },
      {
        "name": "lib/",
        "path": "lib",
        "codeLines": 25,
        "share": 0.25,
        "isOther": false
      },
      {
        "name": "Other paths",
        "path": "",
        "codeLines": 35,
        "share": 0.35,
        "isOther": true
      }
    ]
  },
  "canvas_runtime": {
    "oklch_hue_preserved": true,
    "python_hex": "#1474b8",
    "motion_suspended_zero": true
  },
  "cycle_inspector": {
    "scc_count": 1,
    "loop": [
      "src/a.py",
      "src/b.py",
      "src/a.py"
    ],
    "edge_count": 2
  },
  "navigation_and_tallies": {
    "max_concurrent_streams": 2,
    "history_waited_for_report": true,
    "report_tally_upgraded_in_place": "40 of 100 files analyzed",
    "contours_tally_upgraded_in_place": "120 of 200 files graphed",
    "hotspots_tally_upgraded_in_place": "120 of 200 files graphed",
    "river_tally_upgraded_in_place": "420 of 861 commits scanned",
    "tallies_cleared_on_completion": true,
    "suspend_aborts_in_flight": true,
    "resume_reattaches_non_fresh": true,
    "settled_resume_zero_requests": true,
    "inventory_change_skips_history": true,
    "folder_switch_non_fresh": true,
    "same_folder_refresh_fresh": true,
    "subfolder_preserves_code_fragment": {
      "path": "src",
      "fragment": "code",
      "viewId": "code"
    }
  },
  "cpp_capability_gating": {
    "fdu_081_cpp_filterable": false,
    "fdu_081_cpp_requests_sent": 0,
    "fdu_v2_cpp_filterable": true,
    "fdu_v2_cpp_lang_param": "c,cpp"
  },
  "error": "fdu report unavailableInstall compatible fdu. Run: brew install fduRetry",
  "lifecycle": {
    "report_first_non_blocking": true,
    "clears_pending_and_failed_scope": true,
    "retry_recovers": true,
    "late_success_ignored": true,
    "control_focus_retained": true,
    "suspended_refreshes_coalesced": true,
    "disposed_reply_ignored": true,
    "interactive_cross_filter_and_navigation": true
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
