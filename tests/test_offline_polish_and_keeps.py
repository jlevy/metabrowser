"""Browserless JS session tests for Client Keeps Unification (R28) and Offline Polish (R31).

Runs ``tests/dom/offline-polish-and-keeps-session.js`` against unmodified production JS
modules (``app.js``, ``plugin-sdk-views.js``, ``link-previews.js``, ``inert-html.js``,
``diff/index.js``, ``github/comparison-prefetch.js``, ``github/stack-page.js``,
``github/pulls-panel.js``, ``github/guided-review.js``, ``markdown/print-ready.js``).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Final

from tests.required_tools import require_node

ROOT: Final = Path(__file__).resolve().parents[1]
SESSION: Final = ROOT / "tests" / "dom" / "offline-polish-and-keeps-session.js"
SESSION_TIMEOUT_S: Final = 20


def _run_session() -> dict[str, Any]:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
    )
    assert result.returncode == 0, (
        f"offline-polish-and-keeps-session.js failed (rc={result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    parsed: dict[str, Any] = json.loads(result.stdout)
    return parsed


def test_offline_polish_and_keeps_session() -> None:
    report = _run_session()
    assert report["ok"] is True
    scenarios: dict[str, Any] = report["scenarios"]

    # R28: diff `view=types` keep + `documentRendered` view-setting match & continue on error.
    diff_result = scenarios["diff_type_counts_and_rendered_prefetch"]
    assert diff_result["typeReads"] == 2
    assert diff_result["changesPrefetchViews"] == ["full", "full"]
    assert diff_result["docsPrefetchViews"] == ["concise", "concise"]

    # R28: `startHoverPrefetch` persists ETag into `fileETags`.
    hover = scenarios["hover_prefetch_etag"]
    assert hover["savedEtag"] == '"hover-etag-1"'
    assert "README.md" in hover["cachedPaths"]

    # R31: `loadLinkCards` and `loadStateGlyphs` cooldown retries + online recovery.
    cooldowns = scenarios["link_cards_and_state_glyphs_cooldown"]
    assert cooldowns["linkCardsCooldownAttempts"] == 2
    assert cooldowns["linkCardsOnlineAttempts"] == 2
    assert cooldowns["stateGlyphsCooldownAttempts"] == 2
    assert cooldowns["stateGlyphsOnlineAttempts"] == 2

    # R31: offline / BLOCK_REMOTE_IMAGES / broken-image `personGlyph()` avatar fallback.
    avatars = scenarios["offline_avatars"]
    assert avatars["offlineImagesCreated"] == 0
    assert avatars["offlineHtmlBlocked"] is True
    assert avatars["onlineErrorSwappedToGlyph"] is True

    # R31: offline remote-image and broken `<img>` inert HTML fallbacks.
    inert = scenarios["inert_image_fallbacks"]
    assert inert["offlineRemoteFallbacks"] == 2
    assert inert["onlineBrokenSwaps"] == 3

    # R28: `stack-page.js` comparison, Docs, and rendered Markdown client keeps.
    stack = scenarios["stack_page_keeps"]
    assert stack["prefetchCalls"] == ["whole", "type:docs"]
    assert "prefer-full" in stack["markdownPrefetchCalls"]
    assert stack["keptKeys"] >= 2

    # R28: `pull-size` keep + `pull-page.js` shared keep integration + scroll-storm hold protection.
    sizes = scenarios["pull_size_keep_and_scroll_hold"]
    assert sizes["sizeFetches"] >= 1
    assert sizes["warmedSizeCalls"] == 1
    assert sizes["pullPageWarmedFetches"] == 0
    assert sizes["pullPageUnwarmedFetches"] == 1
    assert sizes["corePreparesDuringHold"] == 1
    assert sizes["corePreparesAfterRecovery"] >= 2

    # R31: `guided-review.js` transient Retry notice (zero Details) + offline print-ready.
    guided_print = scenarios["guided_review_retry_and_offline_print"]
    assert guided_print["guided"]["retriedInitialAndStep"] is True
    assert guided_print["print"] == {"offlineWaited": 2, "zeroWaited": 0, "onlineWaited": 1}
