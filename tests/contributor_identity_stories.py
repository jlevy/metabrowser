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
# something in front of it answers in its place, the route raised, or the request was
# aborted with nothing in its place.
_LOST: Final = r"gets (?P<lost>no answer)|-> (?P<refused>HTTP 500|plugin_error)|is (?P<cut>aborted)"
_PAGE_POST: Final = re.compile(
    r"^\+[\d.]+s POST (?P<body>\{.*\}) "
    r"(?:-> (?P<verdict>started|joined|not_due)"
    r"|is (?P<fate>on its way|abandoned before it arrives)"
    rf"|{_LOST})$"
)
_READ: Final = re.compile(r"^\+[\d.]+s GET contributors -> (?P<said>[^(]*)")
_LOST_READ: Final = re.compile(rf"^\+(?P<at>[\d.]+)s GET contributors (?:{_LOST})$")
# The hold a read names, with the time it names where it names one.
_HOLD: Final = re.compile(r"held \(\w+\)(?: until \+[\d.]+s)?")
_GITHUB: Final = re.compile(
    r"^\+[\d.]+s GitHub is asked about (?P<targets>\[.*\]) and answers(?P<failed> HTTP 500)?$"
)

Unjudged = Literal["no answer", "HTTP 500", "plugin_error", "aborted"]
Fate = Literal["started", "joined", "not_due", "on its way", "abandoned", Unjudged]
UNJUDGED: Final[tuple[Unjudged, ...]] = ("no answer", "HTTP 500", "plugin_error", "aborted")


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
        fate = match["verdict"] or match["lost"] or match["refused"] or match["cut"]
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


def assert_a_question_is_put_once_until_something_changes(story: Story) -> None:
    """A view's standing question is put once, and again only when something has changed.

    What changes it: the server naming another hold than it did when the question was
    put, which is how a failed job's backoff comes and goes; a view coming into view,
    which asks afresh as the reader's page; a job the ask joined, whose end the source
    waits for before sending it again; and a reader's own ask that overtook it while its
    job ran, so that its own answer was never taken. A request that failed is none of
    these, and neither is a reader's Refresh or Retry that it did not meet.

    A question is what is asked about and from which share, so the ask of a view in front
    and the same ask from a view kept behind another tab are two. Scenes tell a view
    coming into view only from one scene to the next.
    """

    put: dict[str, str | None] = {}
    running: str | None = None
    named: str | None = None
    in_view = story[0]["inView"]
    for scene in story:
        if scene["inView"] is not in_view:
            in_view = scene["inView"]
            put.clear()
        for line in scene["asked"]:
            if _LOST_READ.match(line) is not None:
                # A read nothing judged names no hold, and ends no job.
                continue
            read = _READ.match(line)
            if read is not None:
                hold = _HOLD.search(line)
                named = None if hold is None else hold.group()
                put = {question: under for question, under in put.items() if under == named}
                if "a job is running" not in read["said"]:
                    running = None
                continue
            match = _PAGE_POST.match(line)
            if match is None or match["fate"] == "on its way":
                # An ask on its way has a later line for how it ended.
                continue
            body = json.loads(match["body"])
            if _readers_own(body):
                if running is not None:
                    put.pop(running, None)
                    running = None
                continue
            question = json.dumps(body, sort_keys=True)
            assert question not in put, (scene["when"], line)
            if match["verdict"] == "joined" or match["fate"] is not None:
                continue
            put[question] = named
            if match["verdict"] == "started":
                running = question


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
