"""Read the identity stories a browserless session prints, and hold them to their rules.

``tests/dom/contributors-recorded-server.js`` logs every request the production
Contributors tab or Overview panel makes of the recorded contributors server, and each
scene of a story prints the lines since the scene before. The checks here are the rules
both surfaces share, since both ask through ``createIdentityAsk`` in
``builtin_plugins/folder/contributors-model.js``.

Only reads the server answered are folded into one line with a count. A request the routes
never judged has a line of its own, so counting those lines counts the requests.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Final, Literal

Scene = dict[str, Any]
Story = list[Scene]

# How a request ends that the contributors routes never judged: the server is stopped,
# something in front of it answers in its place, or the route raised.
_LOST: Final = r"gets (?P<lost>no answer)|-> (?P<refused>HTTP 500|plugin_error)"
_PAGE_POST: Final = re.compile(
    r"^\+[\d.]+s POST (?P<body>\{.*\}) "
    r"(?:-> (?P<verdict>started|joined|not_due)"
    r"|is (?P<fate>on its way|abandoned before it arrives)"
    rf"|{_LOST})$"
)
_READ: Final = re.compile(r"^\+[\d.]+s GET contributors -> (?P<said>[^(]*)")
_LOST_READ: Final = re.compile(rf"^\+(?P<at>[\d.]+)s GET contributors (?:{_LOST})$")
_GITHUB: Final = re.compile(
    r"^\+[\d.]+s GitHub is asked about (?P<targets>\[.*\]) and answers(?P<failed> HTTP 500)?$"
)

Unjudged = Literal["no answer", "HTTP 500", "plugin_error"]
Fate = Literal["started", "joined", "not_due", "on its way", "abandoned", Unjudged]
UNJUDGED: Final[tuple[Unjudged, ...]] = ("no answer", "HTTP 500", "plugin_error")


@dataclass(frozen=True)
class PagePost:
    """One ask the page under test sent, and what became of it."""

    body: dict[str, Any]
    fate: Fate

    @property
    def targets(self) -> str:
        """What the ask names, whoever asks and however."""

        named = {key: self.body[key] for key in ("sample_oids", "logins") if key in self.body}
        return json.dumps(named, sort_keys=True)


def _readers_own(body: dict[str, Any]) -> bool:
    """Whether a reader asked: Retry, Refresh, or a contributor's own page."""

    return body.get("retry") is True or body.get("selected") is True


def page_posts(scene: Scene) -> list[PagePost]:
    """The asks the page sent in *scene*, in order; another page's are not this page's."""

    posts: list[PagePost] = []
    for line in scene["asked"]:
        match = _PAGE_POST.match(line)
        if match is None:
            continue
        fate = match["verdict"] or match["lost"] or match["refused"]
        if fate is None:
            fate = "abandoned" if "abandoned" in match["fate"] else "on its way"
        posts.append(PagePost(json.loads(match["body"]), fate))  # type: ignore[arg-type]
    return posts


def lost_reads(scene: Scene) -> list[float]:
    """When each read of the snapshot in *scene* went unanswered, in seconds of the session."""

    return [float(match["at"]) for match in map(_LOST_READ.match, scene["asked"]) if match]


def github_answers(scene: Scene) -> list[tuple[list[str], bool]]:
    """Each query GitHub was sent in *scene*: what it named, and whether GitHub answered."""

    answers: list[tuple[list[str], bool]] = []
    for line in scene["asked"]:
        match = _GITHUB.match(line)
        if match is not None:
            answers.append((json.loads(match["targets"]), match["failed"] is None))
    return answers


def assert_asks_follow_the_view(story: Story) -> None:
    """In view a surface asks as the reader's page; behind another tab, speculatively."""

    for scene in story:
        for post in page_posts(scene):
            assert (post.body.get("speculative") is True) is (not scene["inView"]), (scene, post)


def assert_nothing_is_asked_under_a_hold(story: Story) -> None:
    """No automatic ask follows a read that names a hold, whatever either clock says."""

    held = False
    for scene in story:
        for line in scene["asked"]:
            read = _READ.match(line)
            if read is not None:
                held = "held" in read["said"]
                continue
            post = _PAGE_POST.match(line)
            if post is not None and not _readers_own(json.loads(post["body"])):
                assert not held, (scene["when"], line)


def assert_one_answer_never_repeats_its_ask(story: Story) -> None:
    """Within a scene, where no reader acts, an ask the server judged is not sent again."""

    for scene in story:
        judged: set[str] = set()
        for post in page_posts(scene):
            assert post.targets not in judged, (scene["when"], post)
            if post.fate in ("started", "not_due"):
                judged.add(post.targets)


def waits_for_github(story: Story) -> list[bool]:
    """Whether the page is waiting on GitHub as each scene of *story* ends.

    It waits from an ask that started or joined a job, or is still on its way, until a
    read says no job is running, and an ask answered ``not_due`` waits for nothing.
    """

    waiting = False
    ends: list[bool] = []
    for scene in story:
        for line in scene["asked"]:
            read = _READ.match(line)
            if read is not None:
                waiting = waiting and "a job is running" in read["said"]
                continue
            post = _PAGE_POST.match(line)
            if post is None:
                continue
            if post["verdict"] is not None:
                waiting = post["verdict"] != "not_due"
            elif post["fate"] == "on its way":
                waiting = True
        ends.append(waiting)
    return ends
