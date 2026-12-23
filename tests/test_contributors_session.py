"""Contributors (`C`) folder view, contributor identity unification, and profile panel invariants.

``tests/dom/contributors-session.js`` runs the production
``builtin_plugins/folder/contributors-model.js``,
``builtin_plugins/folder/contributors-view.js``,
``builtin_plugins/folder/repo-pulse-panel.js``, and
``static/plugin-sdk-views.js`` browserlessly, and
``tests/golden/cli-ui-contributors.tryscript.md`` pins its record.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.contributors import ContributorsEnvelope
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "contributors-session.js"
SESSION_TIMEOUT_S = 30


def _extract_last_refresh_literals(session_path: Path) -> list[dict[str, Any]]:
    """Extract literal `last_refresh: { ... }` objects from a DOM session script via TS AST."""
    require_node()
    script = (
        'const fs = require("node:fs");\n'
        'const ts = require("typescript");\n'
        f"const src = fs.readFileSync({json.dumps(str(session_path))}, 'utf8');\n"
        "const sf = ts.createSourceFile('s.js', src, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);\n"
        "const out = [];\n"
        "function lit(node) {\n"
        "  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;\n"
        "  if (ts.isNumericLiteral(node)) return Number(node.text);\n"
        "  if (node.kind === ts.SyntaxKind.NullKeyword) return null;\n"
        "  if (node.kind === ts.SyntaxKind.TrueKeyword) return true;\n"
        "  if (node.kind === ts.SyntaxKind.FalseKeyword) return false;\n"
        "  return undefined;\n"
        "}\n"
        "function visit(node) {\n"
        "  if (ts.isPropertyAssignment(node) && ts.isIdentifier(node.name) &&\n"
        "      node.name.text === 'last_refresh' && ts.isObjectLiteralExpression(node.initializer)) {\n"
        "    const obj = {};\n"
        "    for (const prop of node.initializer.properties) {\n"
        "      if (ts.isPropertyAssignment(prop) && ts.isIdentifier(prop.name)) {\n"
        "        const v = lit(prop.initializer);\n"
        "        if (v !== undefined) obj[prop.name.text] = v;\n"
        "      }\n"
        "    }\n"
        "    out.push(obj);\n"
        "  }\n"
        "  ts.forEachChild(node, visit);\n"
        "}\n"
        "visit(sf);\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_contributors_session_refresh_stamps_match_backend_contract() -> None:
    stamps = _extract_last_refresh_literals(SESSION)
    assert stamps, "expected at least one last_refresh fixture in contributors-session.js"
    for stamp in stamps:
        validated = PullRefreshStamp.model_validate(stamp)
        assert validated.outcome
    assert "last_refresh" in ContributorsEnvelope.__annotations__


@pytest.fixture(scope="module")
def steps() -> dict[str, dict[str, Any]]:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return {step["step"]: step for step in json.loads(result.stdout)["steps"]}


def test_pure_model_merges_multi_email_identities_sorts_searches_and_describes_profile(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "pure model: multi-email GitHub merge, sorts, search, enrichment targets, profile, Overview merge"
    ]
    merged = step["mergedOrder"]
    assert [row["id"] for row in merged] == [
        "gh:OctoAlice",
        "git:bbbbbbbbbbbb",
        "gh:dependabot[bot]",
    ]
    alice = merged[0]
    assert alice["name"] == "Alice Octocat"
    assert alice["login"] == "OctoAlice"
    assert alice["commits"] == 7
    assert alice["coauthored"] == 3
    assert alice["gitIds"] == ["git:aaaaaaaaaaaa", "git:cccccccccccc"]
    assert alice["emailsCount"] == 2
    assert alice["unlinked"] is False
    assert alice["sparklineCounts"] == [3, 0, 2, 2]

    bob = merged[1]
    assert bob["unlinked"] is True
    assert bob["login"] is None

    assert step["noBotsIds"] == ["gh:OctoAlice", "git:bbbbbbbbbbbb"]
    assert step["sortPullsIds"] == ["gh:dependabot[bot]", "gh:OctoAlice", "git:bbbbbbbbbbbb"]
    assert step["sortNameIds"] == ["gh:OctoAlice", "git:bbbbbbbbbbbb", "gh:dependabot[bot]"]
    assert step["searchLoginIds"] == ["gh:OctoAlice"]
    assert step["hasGitHubQueryMatch"] == {
        "atHandle": True,
        "profileName": True,
        "unknown": False,
    }
    assert step["fragmentRoundTrip"]["resolvedMergedFromGitId"] == "gh:OctoAlice"
    # OID_BOB was cached as null (definitively unlinked) so it is NOT re-requested.
    assert step["enrichmentTargets"] == {
        "sampleOids": ["5555555555555555555555555555555555555555"],
        "logins": ["dependabot[bot]"],
    }

    profile = step["profile"]
    assert profile["avatarUrlLarge"] == "https://avatars.githubusercontent.com/u/583231?s=80"
    assert profile["githubProfileUrl"] == "https://github.com/OctoAlice"
    assert profile["identitiesClosedCount"] == 0
    assert profile["identitiesOpenEmails"] == ["alice@work.example", "alice@home.example"]
    assert profile["areas"] == ["src:5:71%", "docs:2:29%"]
    assert profile["areasTruncated"] is True
    assert profile["recentCommits"][0].startswith("1111111:/commit/")
    assert profile["recentPulls"] == [
        "#42:open:Ready to merge",
        "#41:merged:none",
    ]
    assert profile["unsafeWebsiteRejected"] is True

    overview = step["overviewTopMerged"]
    assert overview["mergedDuplicates"] == 1
    assert overview["adjustedTotal"] == 3
    assert overview["rows"][0]["id"] == "gh:OctoAlice"
    assert overview["rows"][0]["commits"] == 7


def test_shared_projections_and_counterpart_view_routing(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["shared projections and mountCounterpart view routing"]
    assert step["preferredView"] == {
        "rootContributor": "contributors",
        "rootContributors": "contributors",
        "subfolderContributor": None,
        "subfolderContributors": None,
    }
    assert step["counterpart"]["defaultHref"] == "https://github.com/octo/demo"
    assert (
        step["counterpart"]["contributorsHref"]
        == "https://github.com/octo/demo/graphs/contributors"
    )
    assert step["counterpart"]["restoredHref"] == "https://github.com/octo/demo"
    assert any("view=contributors" in url for url in step["counterpart"]["fetches"])

    assert step["gitContributors"] == {
        "polls": 2,
        "freshness": "current",
        "rowCount": 4,
        "seededGitContributorTitle": "Alice Work",
    }
    assert step["gitContributor"] == {
        "okCommitsCount": 2,
        "missingErrorCode": "contributor_not_found",
    }
    assert step["githubContributors"]["beforeRefresh"] == "absent"
    assert step["githubContributors"]["afterRefresh"] == "current"
    assert step["githubContributors"]["seededGhProfileTitle"] == "Alice Octocat"
    assert step["githubContributors"]["pin409Code"] == "pin_changed"


def test_mounted_contributors_view_lifecycle_pagination_disclosure_and_local_only(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mounted contributors view: fragment handoff, identities disclosure, pagination, avatar preservation, counterpart, local-only"
    ]
    assert step["sheetInjected"] is True
    assert step["toolbarHasRefreshBtn"] is False
    assert step["initialSelected"] == "gh:OctoAlice"
    assert len(step["disclosedEmails"]) == 2
    assert any("alice@work.example" in line for line in step["disclosedEmails"])
    assert step["includedIdentitiesRequested"] is True
    assert step["pagination"] == {"beforePageCount": 3, "afterPageCount": 4}
    assert step["refresh"] == {
        "returnedTrue": True,
        "dirImgPreserved": True,
        "profileImgPreserved": True,
        "profileImgWidth": "48",
    }
    assert step["afterLiveFragSelected"] == "git:bbbbbbbbbbbb"
    assert step["counterpartCalls"] == [
        {"page": "/view/", "view": "contributors"},
        {"page": "/view/", "view": ""},
    ]
    assert step["listenersAddedOnMount"] == 2
    assert step["listenersLeakedAfterDispose"] == 0
    assert step["localOnly"] == {"githubCalls": 0, "noticeCount": 0, "rowCount": 4}


def test_review_regressions_pagination_cold_load_deep_link_errors_filter_and_id_cap(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "regressions A1-A7: Layer 1 pagination, cold-cache race, deep link & identities reset, cold POST errors, client filter pagination, 16-ID detail cap"
    ]
    # A1: Layer 1 ready page (`complete: true` + non-null `next_after`) exposes `hasMore: true`.
    assert step["layer1Pagination"] == {"nextAfter": "v1:gen-1:2", "hasMore": True}

    # A2 + A3: Cold-cache direct mount triggers one batch POST (zero aborts) and binds `#contributor=gh:BobGH`.
    assert step["coldCacheDirectMount"] == {
        "totalPosts": 1,
        "abortedPosts": 0,
        "postSpeculative": True,
        "postOidCount": 2,
        "ghState": "current",
        "ghFreshness": "current",
        "ghError": None,
        "mergedRowIds": ["gh:AliceGH", "gh:BobGH"],
        "deepLinkSelected": "gh:BobGH",
    }
    assert step["reentrantRunProjection"] == {
        "invokedBatches": ["b", "abort"],
        "reentrantWinner": "b",
        "abortPoisonedError": None,
        "abortFreshness": "stale",
    }

    # A3: Fallback selection after filter change resets `identitiesExpanded` and avoids `include_identities=1`.
    assert step["fallbackIdentitiesReset"] == {
        "fallbackSelected": "gh:AliceGH",
        "fallbackIdentitiesExpanded": "false",
        "leakedAliceIdentities": False,
    }

    # A4: Cold-cache POST HTTP 500 and HTTP 429 `too_many` errors surface `githubNotice` with Retry.
    assert step["coldPostErrors"]["http500"]["show"] is True
    assert step["coldPostErrors"]["http500"]["severity"] == "error"
    assert step["coldPostErrors"]["http500"]["actionLabel"] == "Retry"
    assert step["coldPostErrors"]["http429"]["show"] is True
    assert step["coldPostErrors"]["http429"]["severity"] == "warning"
    assert step["coldPostErrors"]["http429"]["actionLabel"] == "Retry"

    # A5: Client-filtered `@login` search with `hasMore: true` never shows "0 of 0".
    pagination = step["clientFilterPagination"]["modelPagination"]
    assert pagination["hasMore"] is True
    assert pagination["clientFiltered"] is True
    assert pagination["totalMatching"] == 60
    assert "0 of 0" not in step["clientFilterPagination"]["emptyText"]
    assert "0 of 0" not in step["clientFilterPagination"]["paginationText"]

    # A7: Merged contributors with > 16 historical emails cap `/api/git/contributor` IDs at 16.
    assert step["detailIdCap"] == {
        "mergedGitIdsTotal": 20,
        "topGitId": "git:000000000020",
        "cappedLength": 16,
        "allRequestsWithinCap": True,
        "finalRequestedIdCount": 16,
        "requestedTopId": "git:000000000020",
    }
