---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  GIT_AUTHOR_NAME: "Fixture Author"
  GIT_AUTHOR_EMAIL: "author@example.invalid"
  GIT_COMMITTER_NAME: "Fixture Author"
  GIT_COMMITTER_EMAIL: "author@example.invalid"
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_SYSTEM: "/dev/null"
  GIT_AUTHOR_DATE: "2026-01-01T00:00:00 +0000"
  GIT_COMMITTER_DATE: "2026-01-01T00:00:00 +0000"
---
# Golden tests: --diff

The diff data plane end to end from the CLI, with no server running: manifest text,
single-file hunks, the hydrated JSON document, the apply oracle, a standalone patch
file, and the error paths.
Identity and both git dates are pinned in the frontmatter, so commit ids and tree hashes
are literal — a changed id here means the fixture or the model changed, which is exactly
what a golden is for.

## Test: build the fixture repository

Two commits whose delta covers modify, rename-with-edit, and add.
The second commit re-pins the dates so both ids stay deterministic.

```console
$ unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY \
>   GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES \
>   && git init -q -b main repo \
>   && cd repo \
>   && printf 'def f():\n    return 1\n' > a.py \
>   && printf 'x = 1\n' > u.py \
>   && git add -A && git commit -qm base \
>   && export GIT_AUTHOR_DATE='2026-01-02T00:00:00 +0000' \
>   && export GIT_COMMITTER_DATE='2026-01-02T00:00:00 +0000' \
>   && printf 'def f():\n    return 2\n' > a.py \
>   && mkdir h && git mv u.py h/u.py \
>   && printf 'x = 1\ny = 2\n' > h/u.py \
>   && printf 'hello\n' > new.md \
>   && git add -A && git commit -qm target
? 0
```

## Test: manifest summary in text

Line totals read as the browser’s do (`line_totals`, mb-ox6a): a total of zero is left
out, so a file that only adds lines reads `[+1]`, and a change of no lines reads
`0 lines`.

```console
$ metab diff 'HEAD^..HEAD' -C repo
comparison git:10e5320d75eeeaf3 (direct)
left  ac107eaa9009cb6012a76154510bfdd9927b5fc2
right cde4cdc5bf066da46253dae484db273f8d35cb70
files 3  +3 -1  (exact)
M    a.py  [+1 -1]
R50  u.py -> h/u.py  [+1]
A    new.md  [+1]
? 0
```

## Test: one revision compares against its first parent

```console
$ metab diff HEAD -C repo
comparison git:10e5320d75eeeaf3 (first_parent)
left  ac107eaa9009cb6012a76154510bfdd9927b5fc2
right cde4cdc5bf066da46253dae484db273f8d35cb70
files 3  +3 -1  (exact)
M    a.py  [+1 -1]
R50  u.py -> h/u.py  [+1]
A    new.md  [+1]
? 0
```

## Test: one file’s hunks

```console
$ metab diff 'HEAD^..HEAD' -C repo --patch a.py
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2
? 0
```

## Test: the apply oracle from the CLI

The produced hash is the change set applied to the base tree; the target hash is git’s
own tree. Equal hashes are the completeness proof.

```console
$ metab diff 'HEAD^..HEAD' -C repo --check
produced f478561cac77f02927fc25b25e35c321c86a71e934524059e3dcc589e37227f8
target   f478561cac77f02927fc25b25e35c321c86a71e934524059e3dcc589e37227f8
apply: clean
? 0
```

## Test: the hydrated JSON document is format-valid on the wire

The full ChangeSetDocument for the same comparison, exactly what the diff plugin’s
comparison hook serves and the browser model validates.

```console
$ metab diff 'HEAD^..HEAD' -C repo --json
{
  "manifest": {
    "files": [
      {
        "additions": 1,
        "availability": "ready",
        "binary": false,
        "deletions": 1,
        "id": "f1",
        "kind": "modified",
        "new": {
          "content": {
            "kind": "git_object",
            "oid": "ea743618ff6e9efc040fe434725239c7c5ebf113"
          },
          "entry_type": "file",
          "mode": "100644",
          "path": "a.py"
        },
        "old": {
          "content": {
            "kind": "git_object",
            "oid": "b8595995dba30b1cf7ee90f336b3e3356ee99e1b"
          },
          "entry_type": "file",
          "mode": "100644",
          "path": "a.py"
        }
      },
      {
        "additions": 1,
        "availability": "ready",
        "binary": false,
        "deletions": 0,
        "id": "f2",
        "kind": "renamed",
        "new": {
          "content": {
            "kind": "git_object",
            "oid": "2c1854573a40224de599dd57077637eb5f882072"
          },
          "entry_type": "file",
          "mode": "100644",
          "path": "h/u.py"
        },
        "old": {
          "content": {
            "kind": "git_object",
            "oid": "7d4290a117a4ddcc11daae7ea675841033830c8f"
          },
          "entry_type": "file",
          "mode": "100644",
          "path": "u.py"
        },
        "similarity": 50
      },
      {
        "additions": 1,
        "availability": "ready",
        "binary": false,
        "deletions": 0,
        "id": "f3",
        "kind": "added",
        "new": {
          "content": {
            "kind": "git_object",
            "oid": "ce013625030ba8dba906f756967f9e9ca394464a"
          },
          "entry_type": "file",
          "mode": "100644",
          "path": "new.md"
        }
      }
    ],
    "totals": {
      "additions": 3,
      "deletions": 1,
      "exact": true,
      "files": 3
    },
    "truncated": false
  },
  "patches": {
    "f1": {
      "file_id": "f1",
      "hunks": [
        {
          "lines": [
            {
              "no_newline": false,
              "op": "context",
              "text": "def f():"
            },
            {
              "no_newline": false,
              "op": "del",
              "text": "    return 1"
            },
            {
              "no_newline": false,
              "op": "add",
              "text": "    return 2"
            }
          ],
          "new_count": 2,
          "new_start": 1,
          "old_count": 2,
          "old_start": 1
        }
      ],
      "truncated": false
    },
    "f2": {
      "file_id": "f2",
      "hunks": [
        {
          "lines": [
            {
              "no_newline": false,
              "op": "context",
              "text": "x = 1"
            },
            {
              "no_newline": false,
              "op": "add",
              "text": "y = 2"
            }
          ],
          "new_count": 2,
          "new_start": 1,
          "old_count": 1,
          "old_start": 1
        }
      ],
      "truncated": false
    },
    "f3": {
      "file_id": "f3",
      "hunks": [
        {
          "lines": [
            {
              "no_newline": false,
              "op": "add",
              "text": "hello"
            }
          ],
          "new_count": 1,
          "new_start": 1,
          "old_count": 0,
          "old_start": 0
        }
      ],
      "truncated": false
    }
  },
  "resolved": {
    "base_policy": "direct",
    "comparison_id": "git:10e5320d75eeeaf3",
    "kind": "content",
    "left": {
      "id": "ac107eaa9009cb6012a76154510bfdd9927b5fc2",
      "kind": "commit",
      "symbolic": "HEAD^"
    },
    "options": {
      "context": 3,
      "rename_detection": true,
      "rename_similarity": 50
    },
    "right": {
      "id": "cde4cdc5bf066da46253dae484db273f8d35cb70",
      "kind": "commit",
      "symbolic": "HEAD"
    },
    "source": {
      "name": "git"
    },
    "warnings": []
  },
  "schema": "file-diff-v1",
  "schema_version": 1
}
? 0
```

## Test: a standalone patch file needs no repository

```console
$ printf 'diff --git a/x.txt b/x.txt\n--- a/x.txt\n+++ b/x.txt\n@@ -1,1 +1,1 @@\n-old\n+new\n' > standalone.patch
? 0
```

```console
$ metab diff standalone.patch -C .
comparison patch:f8a380fbae536e49 (direct)
left  patch
right patch
files 1  +1 -1  (exact)
M    x.txt  [+1 -1]
? 0
```

## Test: what the source could not model is said above the files

The page shows a document’s warnings above its files; the text form says the same.

```console
$ printf 'this is not a diff at all\n' > prose.patch && metab diff prose.patch -C .
comparison patch:[..] (direct)
left  patch
right patch
files 0  0 lines  (exact)
warning: No changes could be read from this patch.
? 0
```

## Test: three-dot compares against the merge base

A side branch diverges from `main^`; `main...side` must diff from the merge base
(three-dot, the pull-request semantics), not from `main` directly.
The side branch adds one file, so the merge-base comparison shows exactly that file and
none of main’s own changes.

```console
$ unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY \
>   GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES \
>   && git -C repo checkout -q -b side 'HEAD^' \
>   && export GIT_AUTHOR_DATE='2026-01-03T00:00:00 +0000' \
>   && export GIT_COMMITTER_DATE='2026-01-03T00:00:00 +0000' \
>   && printf 'side change\n' > repo/side.txt \
>   && git -C repo add -A && git -C repo commit -qm side \
>   && git -C repo checkout -q main
? 0
```

```console
$ metab diff 'main...side' -C repo
comparison git:0626f0b9ec0a1ec4 (merge_base)
left  ac107eaa9009cb6012a76154510bfdd9927b5fc2
right d1d6c6b344905bbc379b0f996e6dcd7922b70f4a
files 1  +1  (exact)
A    side.txt  [+1]
? 0
```

## Test: YAML output emits the hydrated document

```console
$ metab diff HEAD -C repo --format yaml > diff.yaml
? 0
```

```console
$ head -n 6 diff.yaml
manifest:
  files:
  - additions: 1
    availability: ready
    binary: false
    deletions: 1
? 0
```

## Test: invalid --format value is refused

```console
$ metab diff HEAD -C repo --format bogus 2>&1
Usage: metab diff [OPTIONS] SPEC
Try 'metab diff --help' for help.

Error: Invalid value for --format: 'bogus' is not one of text, json, yaml
? 2
```

## Test: unknown revision reports and exits 2

```console
$ metab diff nosuchref -C repo 2>&1
Error: unknown revision 'nosuchref'
? 1
```

## Test: the oracle refuses a patch-file comparison

```console
$ metab diff standalone.patch -C . --check 2>&1
Error: --check needs a revision comparison, not a patch file
? 1
```
