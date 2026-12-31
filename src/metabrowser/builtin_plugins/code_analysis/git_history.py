"""Bounded Git history, Code River series, PR lineage, and per-file churn extraction.

All Git subprocess execution routes strictly through :mod:`metabrowser.git.process`
(:func:`run_git_at` on :class:`GitLocation`) so the server keeps a single hardened Git
process boundary (``--no-optional-locks``, ``log.showSignature=false``, chunked capped
stdout, event logging, and server-timing spans).

Language streams classify files through :data:`metabrowser.file_type_registry.DEFAULT_FILE_TYPE_REGISTRY`
so Code River language bands share the exact canonical family IDs and ``family:<id>``
distribution keys used by Folder Overview, Treemap, and ``/api/plugin/code-analysis/report``.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict, deque
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from metabrowser.builtin_plugins.code_analysis.cache import history_cache
from metabrowser.builtin_plugins.code_analysis.graph_model import (
    classify_file_role,
    classify_module_group,
)
from metabrowser.commit_ids import short_commit
from metabrowser.file_type_registry import load_file_type_registry
from metabrowser.git.process import (
    GitError,
    GitLocation,
    run_git_at,
)

# Measured 2026-12-31 on the Metabrowser repository (~4,200 commits):
#   - `git rev-list --count HEAD`: ~12 ms.
#   - `git log --first-parent --reverse -z --no-renames --numstat`: ~620 ms, ~4.8 MiB stdout.
#   - `git log --format=%H%x1f%P%x1f%ct` (topology scan): ~45 ms, ~480 KiB stdout.
# Switching to `--first-parent` past 1,500 commits keeps request latency under ~1 s even
# on multi-year repositories while preserving mainline PR merges and file churn.
HISTORY_PROBE_TIMEOUT_S: Final[float] = 5.0
HISTORY_LOG_FULL_TIMEOUT_S: Final[float] = 15.0
HISTORY_LOG_FIRST_PARENT_TIMEOUT_S: Final[float] = 25.0
HISTORY_TOPOLOGY_TIMEOUT_S: Final[float] = 8.0
HISTORY_MAX_STDOUT_BYTES: Final[int] = 32 * 1024 * 1024
HISTORY_TOPOLOGY_MAX_BYTES: Final[int] = 8 * 1024 * 1024
FIRST_PARENT_COMMIT_THRESHOLD: Final[int] = 1500

MAX_RIVER_MODULES: Final[int] = 8
MAX_RIVER_LANGUAGES: Final[int] = 8
MAX_MILESTONES: Final[int] = 24
SHOCKWAVE_MIN_FILES: Final[int] = 25
MAX_SHOCKWAVES: Final[int] = 8
MAX_PR_LINEAGE: Final[int] = 1000
MAX_PR_FILES: Final[int] = 32
MAX_PR_WALK_COMMITS: Final[int] = 64
MAX_PR_COMMIT_POINTS: Final[int] = 24
MAX_FILE_MOD_POINTS: Final[int] = 48
MAX_FILE_CHURN_ENTRIES: Final[int] = 5000

_PR_MERGE_RE: Final[re.Pattern[str]] = re.compile(r"^Merge pull request #(\d+)\b", re.IGNORECASE)
_PR_MERGE_FROM_RE: Final[re.Pattern[str]] = re.compile(
    r"^Merge pull request #\d+ from \S+\s*(.*)$", re.IGNORECASE
)
_PR_PARENS_NUM_RE: Final[re.Pattern[str]] = re.compile(r"\(#(\d+)\)")
_CONVENTIONAL_KIND_RE: Final[re.Pattern[str]] = re.compile(
    r"^(feat|fix|refactor|docs|test|perf|chore|style|port|build|ci)(?:\([^)]+\))?!?:",
    re.IGNORECASE,
)

# Canonical semantic category river stack (id, label).
CATEGORY_SPECS: Final[tuple[tuple[str, str], ...]] = (
    ("code", "Source Code"),
    ("test", "Tests"),
    ("doc", "Documentation"),
    ("data", "Data & Assets"),
    ("config", "Config & CI"),
    ("other", "Other"),
)

# Canonical conventional-commit kind river stack (id, label).
COMMIT_KIND_SPECS: Final[tuple[tuple[str, str], ...]] = (
    ("feat", "Features"),
    ("fix", "Fixes"),
    ("refactor", "Refactors"),
    ("docs", "Docs"),
    ("test", "Tests"),
    ("perf", "Performance"),
    ("chore", "Chore / CI"),
    ("style", "Style"),
    ("port", "Ports"),
    ("other", "Other"),
)

_REGISTRY = load_file_type_registry()
_FAMILIES_BY_ID: Final[dict[str, str]] = {fam.id: fam.label for fam in _REGISTRY.families}

_DATA_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {
        ".json",
        ".jsonl",
        ".ndjson",
        ".csv",
        ".tsv",
        ".psv",
        ".parquet",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".xml",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".pdf",
        ".woff",
        ".woff2",
    }
)


def _empty_pr_lineage() -> dict[str, Any]:
    return {
        "paths": [],
        "categories": [],
        "languages": [],
        "subsystems": [],
        "file_mod_t": [],
        "prs": [],
    }


def _empty_history(served_base_path: str) -> dict[str, object]:
    return {
        "schema": "metabrowser.code_analysis.history/1",
        "path": served_base_path,
        "git_available": False,
        "used_first_parent": False,
        "total_commits": 0,
        "first_commit_ts": None,
        "last_commit_ts": None,
        "bucket_unit": "none",
        "milestones": [],
        "shockwaves": [],
        "river": {
            "labels": [],
            "bucket_commits": [],
            "category_series": [],
            "language_series": [],
            "module_series": [],
            "delta_series": [],
            "pr_kind_series": [],
        },
        "pr_lineage": _empty_pr_lineage(),
        "file_churn": {},
    }


def _logical_ext(rel_path: str) -> str:
    base = posixpath.basename(rel_path).lower()
    dot = base.rfind(".")
    if dot <= 0:
        return ""
    return base[dot:]


def _classify_file_family(rel_path: str) -> tuple[str, str, str]:
    """Return ``(family_id, display_label, distribution_key)`` from Metabrowser's registry."""
    base = posixpath.basename(rel_path)
    ext = _logical_ext(rel_path)
    cls = _REGISTRY.classify(base, ext)
    if cls.family_id is not None:
        label = _FAMILIES_BY_ID.get(cls.family_id, cls.family_id.title())
        return cls.family_id, label, f"family:{cls.family_id}"
    return "other", "Other", "other"


def _classify_river_category(rel_path: str) -> str:
    role = classify_file_role(rel_path)
    if role == "test":
        return "test"
    if role == "doc":
        return "doc"
    if role == "config-ci":
        return "config"
    if role == "fixture":
        return "data"
    ext = _logical_ext(rel_path)
    if ext in _DATA_EXTENSIONS:
        return "data"
    base = posixpath.basename(rel_path)
    cls = _REGISTRY.classify(base, ext)
    if cls.group_id == "docs":
        return "doc"
    if cls.group_id in {"data", "media", "archives"}:
        return "data"
    if cls.group_id == "code":
        return "code"
    return "other"


def _classify_commit_kind(subject: str) -> str:
    m = _CONVENTIONAL_KIND_RE.match(subject.strip())
    if m is None:
        return "other"
    raw = m.group(1).lower()
    if raw in {"build", "ci"}:
        return "chore"
    return raw


def _format_module_label(mod_id: str) -> str:
    if mod_id == "root":
        return "Root"
    if mod_id == "other":
        return "Other"
    return f"{mod_id}/"


def _downsample_sorted_ints(vals: list[int], max_len: int) -> list[int]:
    n = len(vals)
    if n <= max_len:
        return vals
    if max_len <= 1:
        return [vals[-1]]
    step = (n - 1) / (max_len - 1)
    return [vals[round(i * step)] for i in range(max_len)]


def _clean_pr_title(subject: str) -> str:
    s = subject.strip()
    if m := _PR_MERGE_FROM_RE.match(s):
        cleaned = m.group(1).strip()
        if cleaned:
            return cleaned[:120]
    cleaned = _PR_PARENS_NUM_RE.sub("", s).strip()
    return (cleaned or s)[:120]


async def _run_git_text(
    location: GitLocation,
    args: Sequence[str],
    *,
    timeout_s: float,
    max_bytes: int = HISTORY_MAX_STDOUT_BYTES,
) -> str | None:
    try:
        raw = await run_git_at(args, location, timeout_s=timeout_s, max_bytes=max_bytes)
    except (GitError, OSError):
        return None
    return raw.decode("utf-8", errors="replace")


async def _collect_git_topology(
    location: GitLocation,
) -> tuple[dict[str, tuple[list[str], int]], set[str]]:
    topo_out = await _run_git_text(
        location,
        ["log", "--format=%H%x1f%P%x1f%ct"],
        timeout_s=HISTORY_TOPOLOGY_TIMEOUT_S,
        max_bytes=HISTORY_TOPOLOGY_MAX_BYTES,
    )
    if not topo_out:
        return {}, set()
    parent_map: dict[str, tuple[list[str], int]] = {}
    head_sha: str | None = None
    for line in topo_out.splitlines():
        if not line:
            continue
        parts = line.split("\x1f", 2)
        if len(parts) != 3:
            continue
        full_sha, parents_s, ct_s = parts
        if not full_sha:
            continue
        if head_sha is None:
            head_sha = full_sha
        parent_map[full_sha] = (
            [p for p in parents_s.split() if p],
            int(ct_s) if ct_s.isdigit() else 0,
        )
    mainline: set[str] = set()
    cur = head_sha
    while cur and cur in parent_map and cur not in mainline:
        mainline.add(cur)
        ps = parent_map[cur][0]
        cur = ps[0] if ps else None
    return parent_map, mainline


async def _build_pr_lineage(
    location: GitLocation,
    commits: Sequence[
        tuple[str, int, str, list[str], str, dict[str, int], dict[str, int], int, int, int]
    ],
    commit_full_shas: Sequence[str],
    commit_files: Sequence[dict[str, int]],
    file_mod_ts: Mapping[str, list[int]],
    first_ts: int,
    last_ts: int,
    *,
    used_first_parent: bool,
    chosen_modules: set[str],
    chosen_languages: set[str],
) -> dict[str, Any]:
    if not commits:
        return _empty_pr_lineage()

    parent_map, mainline_shas = await _collect_git_topology(location)
    if not mainline_shas:
        if used_first_parent:
            mainline_shas = set(commit_full_shas)
        else:
            local_parents = {
                commit_full_shas[i]: commits[i][3]
                for i in range(len(commits))
                if commit_full_shas[i]
            }
            cur: str | None = commit_full_shas[-1] if commit_full_shas else None
            while cur and cur in local_parents and cur not in mainline_shas:
                mainline_shas.add(cur)
                ps = local_parents[cur]
                cur = ps[0] if ps else None

    sha_to_idx = {sha: i for i, sha in enumerate(commit_full_shas) if sha}
    merged_ancestors: set[str] = set(mainline_shas)
    span_f = float(max(1, last_ts - first_ts))

    def _norm_t(ts_val: int) -> float:
        return round(max(0.0, min(1.0, (ts_val - first_ts) / span_f)), 5)

    raw_prs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    extra_file_ts: defaultdict[str, list[int]] = defaultdict(list)

    for idx, (sha, ts, _author, parents, subj, _d, _ch, fc, ins, dels) in enumerate(commits):
        full_sha = commit_full_shas[idx]
        if mainline_shas and full_sha and full_sha not in mainline_shas:
            continue

        is_merge = len(parents) >= 2
        pr_num: int | None = None
        if m_merge := _PR_MERGE_RE.match(subj):
            pr_num = int(m_merge.group(1))
        elif parens_matches := _PR_PARENS_NUM_RE.findall(subj):
            pr_num = int(parens_matches[-1])

        if not is_merge and pr_num is None:
            continue

        branch_shas: list[str] = []
        if is_merge and parent_map:
            q: deque[str] = deque(parents[1:])
            visited: set[str] = set()
            while q and len(branch_shas) < MAX_PR_WALK_COMMITS:
                cand = q.popleft()
                if cand in merged_ancestors or cand in visited or cand not in parent_map:
                    continue
                visited.add(cand)
                branch_shas.append(cand)
                for p_sha in parent_map[cand][0]:
                    if p_sha not in merged_ancestors and p_sha not in visited:
                        q.append(p_sha)
            merged_ancestors.update(branch_shas)
            branch_ts = sorted({parent_map[x][1] for x in branch_shas if x in parent_map})
            commit_count = max(1, len(branch_shas))
            raw_commit_ts = branch_ts if branch_ts else [ts]
        else:
            commit_count = 1
            raw_commit_ts = [ts]

        pr_file_churn: dict[str, int] = dict(commit_files[idx])
        pr_ins = ins
        pr_del = dels
        if not pr_file_churn and is_merge and branch_shas:
            for b_sha in branch_shas:
                b_idx = sha_to_idx.get(b_sha)
                if b_idx is None:
                    continue
                for rel_p, ch_v in commit_files[b_idx].items():
                    pr_file_churn[rel_p] = pr_file_churn.get(rel_p, 0) + ch_v
                pr_ins += commits[b_idx][8]
                pr_del += commits[b_idx][9]

        for rel_p in pr_file_churn:
            extra_file_ts[rel_p].append(ts)

        ranked_files = sorted(pr_file_churn.items(), key=lambda kv: (-kv[1], kv[0]))
        top_paths = [p for p, _ in ranked_files[:MAX_PR_FILES]]
        files_count = max(fc, len(pr_file_churn))

        sampled_cts = _downsample_sorted_ints(raw_commit_ts, MAX_PR_COMMIT_POINTS)
        commit_t = [_norm_t(ct) for ct in sampled_cts]

        base_id = f"pr-{pr_num}" if pr_num is not None else f"merge-{sha}"
        pr_id = base_id if base_id not in seen_ids else f"{base_id}-{sha}"
        seen_ids.add(pr_id)

        raw_prs.append(
            {
                "id": pr_id,
                "num": pr_num,
                "sha": full_sha,
                "title": _clean_pr_title(subj),
                "merge_ts": ts,
                "merge_t": _norm_t(ts),
                "commit_t": commit_t,
                "commit_count": commit_count,
                "files_count": files_count,
                "ins": pr_ins,
                "del": pr_del,
                "_top_paths": top_paths,
            }
        )

    if not raw_prs:
        return _empty_pr_lineage()

    raw_prs.sort(key=lambda item: (int(item["merge_ts"]), str(item["id"])))
    if len(raw_prs) > MAX_PR_LINEAGE:
        raw_prs = raw_prs[-MAX_PR_LINEAGE:]

    path_to_id: dict[str, int] = {}
    pr_paths: list[str] = []
    pr_categories: list[str] = []
    pr_languages: list[str] = []
    pr_subsystems: list[str] = []
    pr_file_mod_t: list[list[float]] = []

    def _intern_path(rel_p: str) -> int:
        existing = path_to_id.get(rel_p)
        if existing is not None:
            return existing
        fid = len(pr_paths)
        path_to_id[rel_p] = fid
        pr_paths.append(rel_p)
        pr_categories.append(_classify_river_category(rel_p))
        lang_id, _lbl, _dk = _classify_file_family(rel_p)
        if lang_id not in chosen_languages and "other" in chosen_languages:
            lang_id = "other"
        pr_languages.append(lang_id)
        mod_id = classify_module_group(rel_p)
        if mod_id not in chosen_modules and "other" in chosen_modules:
            mod_id = "other"
        pr_subsystems.append(mod_id)
        combined_ts = sorted(set(file_mod_ts.get(rel_p, ())) | set(extra_file_ts.get(rel_p, ())))
        sampled = _downsample_sorted_ints(combined_ts, MAX_FILE_MOD_POINTS)
        pr_file_mod_t.append([_norm_t(t_val) for t_val in sampled])
        return fid

    prs_out: list[dict[str, Any]] = []
    for rec in raw_prs:
        top_paths_list: list[str] = rec.pop("_top_paths")
        rec["file_ids"] = [_intern_path(p) for p in top_paths_list]
        prs_out.append(rec)

    return {
        "paths": pr_paths,
        "categories": pr_categories,
        "languages": pr_languages,
        "subsystems": pr_subsystems,
        "file_mod_t": pr_file_mod_t,
        "prs": prs_out,
    }


def _choose_time_buckets(
    commits: Sequence[
        tuple[str, int, str, list[str], str, dict[str, int], dict[str, int], int, int, int]
    ],
    first_ts: int,
    last_ts: int,
) -> tuple[str, list[str], list[list[int]]]:
    total = len(commits)
    span = max(0, last_ts - first_ts)

    def _time_buckets(unit: str, step: int = 0) -> tuple[list[str], list[list[int]]]:
        buckets: dict[str, list[int]] = {}
        for idx, c in enumerate(commits):
            dt = datetime.fromtimestamp(c[1], tz=UTC)
            if unit == "month":
                key = dt.strftime("%Y-%m")
            elif unit == "week":
                iso = dt.isocalendar()
                key = f"{iso.year}-W{iso.week:02d}"
            elif unit == "day":
                key = dt.strftime("%Y-%m-%d") if span >= 270 * 86400 else dt.strftime("%m-%d")
            else:
                key = datetime.fromtimestamp((c[1] // step) * step, tz=UTC).strftime("%m-%d %H:00")
            buckets.setdefault(key, []).append(idx)
        return list(buckets), list(buckets.values())

    def _fallback_fine() -> tuple[str, list[str], list[list[int]]]:
        l4, i4 = _time_buckets("4h", 4 * 3600)
        l2, i2 = _time_buckets("2h", 2 * 3600)
        if 8 <= len(l4) <= 20:
            return "4h", l4, i4
        if 8 <= len(l2) <= 20:
            return "2h", l2, i2
        target = min(14, max(8, total)) if total >= 8 else max(1, total)
        bsz = max(1, (total + target - 1) // target)
        f_unit = "batch" if bsz > 1 else "commit"
        f_labels: list[str] = []
        f_idxs: list[list[int]] = []
        for st in range(0, total, bsz):
            en = min(total, st + bsz)
            tm = datetime.fromtimestamp(commits[en - 1][1], tz=UTC).strftime("%H:%M")
            f_labels.append(f"#{st + 1}-{en} · {tm}" if bsz > 1 else f"#{st + 1} · {tm}")
            f_idxs.append(list(range(st, en)))
        return f_unit, f_labels, f_idxs

    if span >= 270 * 86400:
        lm, im = _time_buckets("month")
        if len(lm) >= 8:
            return "month", lm, im
        return "week", *_time_buckets("week")
    if span >= 28 * 86400:
        lw, iw = _time_buckets("week")
        if len(lw) >= 7:
            return "week", lw, iw
        ld, idxs_d = _time_buckets("day")
        if len(lw) < len(ld) <= 42:
            return "day", ld, idxs_d
        return "week", lw, iw
    if span >= 5 * 86400:
        ld, idxs_d = _time_buckets("day")
        if len(ld) >= 7:
            return "day", ld, idxs_d
        return _fallback_fine()
    return _fallback_fine()


async def _collect_history(target_dir: Path, *, served_base_path: str) -> dict[str, object]:
    location = GitLocation.filesystem(target_dir)
    probe = await _run_git_text(
        location,
        ["rev-parse", "--is-inside-work-tree", "--show-prefix"],
        timeout_s=HISTORY_PROBE_TIMEOUT_S,
        max_bytes=64 * 1024,
    )
    if not probe or probe.partition("\n")[0].strip() != "true":
        return _empty_history(served_base_path)
    prefix = probe.partition("\n")[2].rstrip("\r\n")

    count_str = (
        await _run_git_text(
            location,
            ["rev-list", "--count", "HEAD"],
            timeout_s=HISTORY_PROBE_TIMEOUT_S,
            max_bytes=64 * 1024,
        )
        or ""
    ).strip()
    total_head_commits = int(count_str) if count_str.isdigit() else 0
    if total_head_commits <= 0:
        return _empty_history(served_base_path)

    def _log_args(*, first_parent: bool) -> list[str]:
        args = ["log"]
        if first_parent:
            args.append("--first-parent")
        args.extend(
            [
                "--reverse",
                "-z",
                "--no-renames",
                "--no-textconv",
                "--no-ext-diff",
                "--format=%x00COMMIT%x1f%H%x1f%ct%x1f%aN%x1f%P%x1f%s",
                "--numstat",
            ]
        )
        if prefix:
            args.extend(["--full-history", "--", "."])
        return args

    used_first_parent = False
    if total_head_commits > FIRST_PARENT_COMMIT_THRESHOLD:
        used_first_parent = True
        log_out = await _run_git_text(
            location,
            _log_args(first_parent=True),
            timeout_s=HISTORY_LOG_FIRST_PARENT_TIMEOUT_S,
        )
    else:
        log_out = await _run_git_text(
            location,
            _log_args(first_parent=False),
            timeout_s=HISTORY_LOG_FULL_TIMEOUT_S,
        )
        if not log_out:
            used_first_parent = True
            log_out = await _run_git_text(
                location,
                _log_args(first_parent=True),
                timeout_s=HISTORY_LOG_FIRST_PARENT_TIMEOUT_S,
            )
    if not log_out:
        return _empty_history(served_base_path)

    commits: list[
        tuple[str, int, str, list[str], str, dict[str, int], dict[str, int], int, int, int]
    ] = []
    commit_full_shas: list[str] = []
    commit_files: list[dict[str, int]] = []
    commit_cat_deltas: list[dict[str, int]] = []
    commit_lang_deltas: list[dict[str, int]] = []
    file_mod_ts: defaultdict[str, list[int]] = defaultdict(list)
    born: dict[str, int] = {}
    mod: dict[str, int] = {}
    f_cnt: Counter[str] = Counter()
    lang_meta: dict[str, tuple[str, str]] = {}

    pr_merges = 0
    cur_hdr: tuple[str, int, str, list[str], str] | None = None
    cur_full_sha = ""
    cur_deltas: defaultdict[str, int] = defaultdict(int)
    cur_churn: defaultdict[str, int] = defaultdict(int)
    cur_cat_deltas: defaultdict[str, int] = defaultdict(int)
    cur_lang_deltas: defaultdict[str, int] = defaultdict(int)
    cur_file_churn: dict[str, int] = {}
    cur_files = 0
    cur_ins = 0
    cur_del = 0
    expect_first = False

    tokens = log_out.split("\x00")
    i = 0
    n_tok = len(tokens)
    while i < n_tok:
        tok = tokens[i]
        if tok == "" and i + 1 < n_tok and tokens[i + 1].startswith("COMMIT\x1f"):
            if cur_hdr is not None:
                commits.append(
                    (*cur_hdr, dict(cur_deltas), dict(cur_churn), cur_files, cur_ins, cur_del)
                )
                commit_full_shas.append(cur_full_sha)
                commit_files.append(cur_file_churn)
                commit_cat_deltas.append(dict(cur_cat_deltas))
                commit_lang_deltas.append(dict(cur_lang_deltas))
            cur_deltas = defaultdict(int)
            cur_churn = defaultdict(int)
            cur_cat_deltas = defaultdict(int)
            cur_lang_deltas = defaultdict(int)
            cur_file_churn = {}
            cur_full_sha = ""
            cur_files = cur_ins = cur_del = 0
            parts = tokens[i + 1].split("\x1f", 5)
            if len(parts) == 6:
                cur_full_sha = parts[1].strip()
                ts = int(parts[2]) if parts[2].isdigit() else 0
                author = parts[3] or "Unknown"
                subject = parts[5].strip()
                cur_hdr = (
                    short_commit(cur_full_sha),
                    ts,
                    author,
                    [p for p in parts[4].split() if p],
                    subject,
                )
                if _PR_MERGE_RE.match(subject):
                    pr_merges += 1
                expect_first = True
            else:
                cur_hdr = None
            i += 2
            continue
        if cur_hdr is not None and tok:
            entry = (tok[1:] if (expect_first and tok.startswith("\n")) else tok).strip("\r\n")
            expect_first = False
            if "\t" in entry:
                fields = entry.split("\t", 2)
                if len(fields) == 3:
                    add_s, del_s, rel = fields
                    if prefix and rel.startswith(prefix):
                        rel = rel[len(prefix) :]
                    elif prefix:
                        rel = ""
                    if rel:
                        ts = cur_hdr[1]
                        f_cnt[rel] += 1
                        cur_files += 1
                        born[rel] = ts if rel not in born else min(born[rel], ts)
                        mod[rel] = ts if rel not in mod else max(mod[rel], ts)
                        mod_list = file_mod_ts[rel]
                        if not mod_list or mod_list[-1] != ts:
                            mod_list.append(ts)
                        add_n = int(add_s) if add_s.isdigit() else 0
                        del_n = int(del_s) if del_s.isdigit() else 0
                        cur_ins += add_n
                        cur_del += del_n
                        cur_file_churn[rel] = cur_file_churn.get(rel, 0) + add_n + del_n
                        if add_n or del_n:
                            mod_id = classify_module_group(rel)
                            cur_deltas[mod_id] += add_n - del_n
                            cur_churn[mod_id] += add_n + del_n
                            cat = _classify_river_category(rel)
                            cur_cat_deltas[cat] += add_n - del_n
                            lang_id, lang_lbl, lang_dk = _classify_file_family(rel)
                            lang_meta.setdefault(lang_id, (lang_lbl, lang_dk))
                            cur_lang_deltas[lang_id] += add_n - del_n
        i += 1

    if cur_hdr is not None:
        commits.append((*cur_hdr, dict(cur_deltas), dict(cur_churn), cur_files, cur_ins, cur_del))
        commit_full_shas.append(cur_full_sha)
        commit_files.append(cur_file_churn)
        commit_cat_deltas.append(dict(cur_cat_deltas))
        commit_lang_deltas.append(dict(cur_lang_deltas))

    if not commits:
        return _empty_history(served_base_path)

    first_ts = min(c[1] for c in commits)
    last_ts = max(c[1] for c in commits)
    unit, labels, b_idxs = _choose_time_buckets(commits, first_ts, last_ts)

    commit_to_bucket: dict[int, int] = {}
    for bi, idxs in enumerate(b_idxs):
        for ci in idxs:
            commit_to_bucket[ci] = bi
    bucket_commits = [len(idxs) for idxs in b_idxs]

    milestones = [
        {
            "sha": commit_full_shas[idx],
            "ts": ts,
            "date": datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%d"),
            "title": subj[:120],
            "kind": "init" if idx == 0 else ("pr-merge" if _PR_MERGE_RE.match(subj) else "merge"),
            "bucket_idx": commit_to_bucket.get(idx, 0),
        }
        for idx, (_sha, ts, _a, parents, subj, _d, _ch, _fc, _ins, _del) in enumerate(commits)
        if idx == 0 or _PR_MERGE_RE.match(subj) or (pr_merges == 0 and len(parents) >= 2)
    ]
    if len(milestones) > MAX_MILESTONES:
        milestones = [milestones[0], *milestones[-(MAX_MILESTONES - 1) :]]

    running: Counter[str] = Counter()
    peak: Counter[str] = Counter()
    churn_totals: Counter[str] = Counter()
    snaps: list[dict[str, int]] = []
    churn_snaps: list[dict[str, int]] = []
    cat_running: Counter[str] = Counter()
    cat_peak: Counter[str] = Counter()
    cat_snaps: list[dict[str, int]] = []
    lang_running: Counter[str] = Counter()
    lang_peak: Counter[str] = Counter()
    lang_snaps: list[dict[str, int]] = []
    kind_snaps: list[Counter[str]] = []
    kind_totals: Counter[str] = Counter()

    for idxs in b_idxs:
        b_churn: Counter[str] = Counter()
        b_kinds: Counter[str] = Counter()
        for ci in idxs:
            for mod_id, delta in commits[ci][5].items():
                running[mod_id] = max(0, running[mod_id] + delta)
                peak[mod_id] = max(peak[mod_id], running[mod_id])
            for mod_id, churn in commits[ci][6].items():
                b_churn[mod_id] += churn
                churn_totals[mod_id] += churn
            for cat, c_delta in commit_cat_deltas[ci].items():
                cat_running[cat] = max(0, cat_running[cat] + c_delta)
                cat_peak[cat] = max(cat_peak[cat], cat_running[cat])
            for lang, l_delta in commit_lang_deltas[ci].items():
                lang_running[lang] = max(0, lang_running[lang] + l_delta)
                lang_peak[lang] = max(lang_peak[lang], lang_running[lang])
            c_kind = _classify_commit_kind(commits[ci][4])
            b_kinds[c_kind] += 1
            kind_totals[c_kind] += 1
        snaps.append(dict(running))
        churn_snaps.append(dict(b_churn))
        cat_snaps.append(dict(cat_running))
        lang_snaps.append(dict(lang_running))
        kind_snaps.append(b_kinds)

    # Module series & churn delta series (top 8 + other)
    all_mod_ids = set(peak) | set(churn_totals)
    ranked_mods = sorted(
        (
            (mid, peak.get(mid, 0), churn_totals.get(mid, 0))
            for mid in all_mod_ids
            if mid != "other" and (peak.get(mid, 0) > 0 or churn_totals.get(mid, 0) > 0)
        ),
        key=lambda item: (-item[1], -item[2], item[0]),
    )
    top_mods = [mid for mid, _pk, _ch in ranked_mods[:MAX_RIVER_MODULES]]
    top_mod_set = set(top_mods)
    tail_mods = [mid for mid in sorted(all_mod_ids) if mid not in top_mod_set]

    module_series: list[dict[str, Any]] = []
    delta_series: list[dict[str, Any]] = []
    for mid in top_mods:
        lbl = _format_module_label(mid)
        module_series.append({"id": mid, "label": lbl, "values": [s.get(mid, 0) for s in snaps]})
        delta_series.append(
            {"id": mid, "label": lbl, "values": [cs.get(mid, 0) for cs in churn_snaps]}
        )
    if tail_mods:
        other_vals = [sum(s.get(tid, 0) for tid in tail_mods) for s in snaps]
        other_churn = [sum(cs.get(tid, 0) for tid in tail_mods) for cs in churn_snaps]
        if any(v > 0 for v in other_vals) or any(v > 0 for v in other_churn):
            module_series.append({"id": "other", "label": "Other", "values": other_vals})
            delta_series.append({"id": "other", "label": "Other", "values": other_churn})

    # Category series
    category_series: list[dict[str, Any]] = [
        {
            "id": cid,
            "label": cname,
            "values": [cs.get(cid, 0) for cs in cat_snaps],
        }
        for cid, cname in CATEGORY_SPECS
        if cat_peak.get(cid, 0) > 0
    ]

    # Language series using official Metabrowser family IDs + distribution_key
    ranked_langs = sorted(
        ((lid, pk) for lid, pk in lang_peak.items() if lid != "other" and pk > 0),
        key=lambda item: (-item[1], item[0]),
    )
    top_langs = [lid for lid, _pk in ranked_langs[:MAX_RIVER_LANGUAGES]]
    top_lang_set = set(top_langs)
    tail_langs = [
        lid for lid in sorted(lang_peak) if lid not in top_lang_set and lang_peak.get(lid, 0) > 0
    ]
    language_series: list[dict[str, Any]] = []
    for lid in top_langs:
        lbl, dk = lang_meta.get(lid, (lid.title(), f"family:{lid}"))
        language_series.append(
            {
                "id": lid,
                "label": lbl,
                "distribution_key": dk,
                "values": [ls.get(lid, 0) for ls in lang_snaps],
            }
        )
    if tail_langs:
        other_lang_vals = [sum(ls.get(tid, 0) for tid in tail_langs) for ls in lang_snaps]
        if any(v > 0 for v in other_lang_vals):
            language_series.append(
                {
                    "id": "other",
                    "label": "Other",
                    "distribution_key": "other",
                    "values": other_lang_vals,
                }
            )

    # Conventional commit kind series
    pr_kind_series: list[dict[str, Any]] = [
        {
            "id": kid,
            "label": klbl,
            "values": [ks.get(kid, 0) for ks in kind_snaps],
        }
        for kid, klbl in COMMIT_KIND_SPECS
        if kind_totals.get(kid, 0) > 0
    ]

    # Refactoring shockwaves
    shockwave_cands = [
        (fc, ins + dels, ts, sha, idx, ins, dels, subj)
        for idx, (sha, ts, _a, _p, subj, _d, _ch, fc, ins, dels) in enumerate(commits)
        if fc >= SHOCKWAVE_MIN_FILES
    ]
    shockwave_cands.sort(key=lambda x: (-x[0], -x[1], -x[2], x[3]))
    shockwaves = [
        {
            "idx": commit_to_bucket.get(ci, 0),
            "sha": commit_full_shas[ci],
            "ts": ts,
            "files": fc,
            "insertions": ins,
            "deletions": dels,
            "subject": subj[:140],
        }
        for fc, _churn, ts, _sha, ci, ins, dels, subj in shockwave_cands[:MAX_SHOCKWAVES]
    ]

    pr_lineage = await _build_pr_lineage(
        location,
        commits,
        commit_full_shas,
        commit_files,
        file_mod_ts,
        first_ts,
        last_ts,
        used_first_parent=used_first_parent,
        chosen_modules={str(s["id"]) for s in module_series},
        chosen_languages={str(s["id"]) for s in language_series},
    )

    ranked_churn_files = sorted(f_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[
        :MAX_FILE_CHURN_ENTRIES
    ]
    file_churn = {
        rel: {
            "commits": count,
            "born_ts": born[rel],
            "mod_ts": mod[rel],
        }
        for rel, count in ranked_churn_files
    }

    return {
        "schema": "metabrowser.code_analysis.history/1",
        "path": served_base_path,
        "git_available": True,
        "used_first_parent": used_first_parent,
        "total_commits": len(commits),
        "first_commit_ts": first_ts,
        "last_commit_ts": last_ts,
        "bucket_unit": unit,
        "milestones": milestones,
        "shockwaves": shockwaves,
        "river": {
            "labels": labels,
            "bucket_commits": bucket_commits,
            "category_series": category_series,
            "language_series": language_series,
            "module_series": module_series,
            "delta_series": delta_series,
            "pr_kind_series": pr_kind_series,
        },
        "pr_lineage": pr_lineage,
        "file_churn": file_churn,
    }


async def run_git_history(
    target_dir: Path,
    *,
    served_base_path: str,
    fresh: bool = False,
) -> dict[str, object]:
    """Compute and cache Code River Git history, PR lineage, and per-file churn."""
    cache_key: tuple[object, ...] = ("history", str(target_dir), served_base_path)
    return await history_cache.get_or_compute(
        cache_key,
        lambda: _collect_history(target_dir, served_base_path=served_base_path),
        fresh=fresh,
    )


__all__ = [
    "CATEGORY_SPECS",
    "COMMIT_KIND_SPECS",
    "FIRST_PARENT_COMMIT_THRESHOLD",
    "MAX_FILE_CHURN_ENTRIES",
    "MAX_MILESTONES",
    "MAX_PR_LINEAGE",
    "MAX_RIVER_LANGUAGES",
    "MAX_RIVER_MODULES",
    "MAX_SHOCKWAVES",
    "SHOCKWAVE_MIN_FILES",
    "run_git_history",
]
