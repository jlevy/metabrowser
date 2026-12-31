"""A pull request's header keeps its nodes across repaints, and each avatar loads by its
placement's policy.

``tests/dom/github-pull-avatar-repaint-behavior.js`` mounts the production pull page on
the recorded record of pull request 7, gives its actors avatars, switches through every
tab and back, and lets two polls find a refresh running, the second finding the record
checked, which changes nothing shown, since the freshness note says the fetch alone.
Then four polls each change one of the header's inputs: a label, the head branch, the
author's avatar, and the state, merged by another actor. It asserts that
every avatar the page creates has its placement's loading, eager in the header and lazy in
the conversation, decodes asynchronously, sits in its 18 px box, and gives the box to
the person glyph on an error; that the header's avatar is the one its actor has at each
step; and this pins the steps it went through, which of the header's parts each found
new, how many header elements each built, and how many it kept but took out of their
parents and put back.

A repaint that changes none of the header's inputs builds none of its nodes and moves
none. Before, it built every part again, about 30 elements on each tab switch and poll,
and a node replaced under the reader lost its focus, as a focused branch chip's copy
button did in headless Chrome. A kept node put back in the same task loses its focus too,
so `detached` counts them: placing the header's parts with `replaceChildren` built
nothing and detached all 42. A changed input builds its part again and only that part,
and moves no other. This checks node lifecycle and attributes, not paint;
explorations/performance-loop/design-rule-measurements.md has the measurements.
"""

from __future__ import annotations

from tests.golden_harness import run_session

# A repaint that changes none of the header's inputs.
UNCHANGED = {"header": "kept", "rebuilt": [], "built": 0, "detached": 0}


def test_the_header_keeps_its_nodes_and_each_avatar_loads_by_its_placement() -> None:
    result = run_session("github-pull-avatar-repaint-behavior.js")
    assert result == {
        "steps": [
            # The header's author; the description's, five timeline cards', and the rail reviewer's.
            {
                "step": "Conversation",
                "header": "first",
                "rebuilt": "first",
                # The 5-tier header (`mb-v5u3`, `mb-2zzb`): Tier 1 title row (5 nodes + empty
                # counterpart corner), Tier 2 meta row (lead -> primary [details (identity 4 +
                # action 1) + ages (2) + empty links span (1)] + note (4) + stack slot & strut
                # (3)), Tier 3 unified badges & labels row (label list + state slot & badge +
                # readiness slot, link, badge, glyph box & svg + label chip), Tier 4 branches
                # row (merge refs 8; Browse code absent on this record), hidden status row (2),
                # dedicated comments row (1 wrapper + 4 comment anchor nodes), Tier 5 size row
                # (3) and Diff summary row (3). Compared to 59 before `mb-2zzb`: +1 `.github-pull-comments`.
                "built": 60,
                "detached": 0,
                "created": {"header": 1, "conversation": 7},
                "shown": 8,
            },
            # Each tab and back: the header keeps every node, its avatar among them.
            {
                "step": "Changes",
                **UNCHANGED,
                "created": {"header": 0, "conversation": 0},
                "shown": 1,
            },
            {
                "step": "Checks",
                **UNCHANGED,
                "created": {"header": 0, "conversation": 0},
                "shown": 1,
            },
            # The conversation and metadata rail keep their nodes across tabs and polls.
            {
                "step": "Conversation again",
                **UNCHANGED,
                "created": {"header": 0, "conversation": 0},
                "shown": 8,
            },
            # A refresh running builds and moves nothing.
            {
                "step": "a poll finds a refresh running",
                **UNCHANGED,
                "created": {"header": 0, "conversation": 0},
                "shown": 8,
            },
            {
                "step": "the next poll finds it checked",
                **UNCHANGED,
                "created": {"header": 0, "conversation": 0},
                "shown": 8,
            },
            # Each changed input builds its own part again, and nothing else (labels live
            # canonically in the header, so adding a label leaves the metadata rail untouched).
            {
                "step": "a label is added",
                "header": "kept",
                "rebuilt": ["labels"],
                "built": 2,
                "detached": 0,
                "created": {"header": 0, "conversation": 0},
                "shown": 8,
            },
            {
                "step": "the head branch is renamed",
                "header": "kept",
                "rebuilt": ["branches", "ref menu triggers"],
                "built": 8,
                "detached": 0,
                "created": {"header": 0, "conversation": 0},
                "shown": 8,
            },
            # The description's author is the header's, so it changes there too.
            {
                "step": "the author's avatar changes",
                "header": "new",
                "rebuilt": ["identity"],
                "built": 4,
                "detached": 0,
                "created": {"header": 1, "conversation": 1},
                "shown": 8,
            },
            # A merge changes the state and the actor: the title's icon, the badge, the
            # sentence, and the row of ages, which gains the merge's. The branches and the
            # labels are kept.
            {
                "step": "another actor merges it",
                "header": "new",
                "rebuilt": [
                    "title",
                    "state icon",
                    "badge",
                    "identity",
                    "action",
                    "opened row",
                ],
                # Rebuilt: title (5) + state badge (1) + identity (4) + action (1) + ages (3) = 14.
                # The comment anchor lives in its own keyed `.github-pull-comments` row (`mb-2zzb`),
                # so state transitions no longer rebuild those 5 nodes; Browse code stays on Tier 4.
                "built": 14,
                "detached": 0,
                "created": {"header": 1, "conversation": 6},
                "shown": 8,
            },
        ],
        "loading": {"header": ["eager"], "conversation": ["lazy"]},
    }
