"""The GitHub repository provider: reducer, ``gh`` credential helper, first-clone checks,
context, the head a pull-request URL pins, the changed file its anchor names, and the
pull requests a server serves.

Before a first clone it runs the GitHub status check (:mod:`.gh_status`): a pull-request
URL that gh cannot read stops there, before anything is cloned, and a repository that
is then not found is explained from that answer, so a token without the ``repo`` scope
says so. A pull request that cannot be read for the same reasons later stops the open
rather than falling back to the default branch (``PullRequestUnavailableError.blocking``).

Core reaches this class only through
:class:`~metabrowser.cache.providers.RepositoryProvider`.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal

from metabrowser import network_cause
from metabrowser.builtin_plugins.github import gh_budget, pull_list_probe
from metabrowser.builtin_plugins.github.gh import (
    ENVIRONMENT_TOKENS,
    GhError,
    gh_executable,
    replace_token_step,
    run_gh,
)
from metabrowser.builtin_plugins.github.gh_status import (
    REQUIRED_SCOPE,
    SIGN_IN_COMMAND,
    SIGN_IN_STATES,
    GithubStatus,
    github_status,
    kept_github_status,
)
from metabrowser.builtin_plugins.github.pull_file_anchor import pull_file_for_anchor
from metabrowser.builtin_plugins.github.pulls import PullDataError, open_pull_request
from metabrowser.builtin_plugins.github.served_pull import ServedPull, ServedPulls
from metabrowser.builtin_plugins.github.urls import (
    CANONICAL_HOST,
    GithubCounterpartHost,
    GithubUrlReducer,
    parse_repository_url,
)
from metabrowser.cache.acquire import AcquisitionError, RemoteAccessError
from metabrowser.cache.free_space import refuse_unless_it_fits
from metabrowser.cache.origin import RemoteFailureState
from metabrowser.cache.providers import (
    ProviderHealthContext,
    PullRequestUnavailableError,
    SubsystemHealth,
)
from metabrowser.connectivity import current_connectivity, is_manual_offline
from metabrowser.git.wire import is_full_revision
from metabrowser.mirror_refresh import mirror_session, refresh_coordinator
from metabrowser.repository_context import RepositoryContext

if TYPE_CHECKING:
    from metabrowser.cache.acquire import PublishedSource
    from metabrowser.cache.providers import (
        CounterpartHost,
        PullRequestFetch,
        PullRequestFile,
        PullRequestPin,
        RefPulls,
    )
    from metabrowser.cache.urls import FileAnchor, GitSource, ProviderUrlReducer
    from metabrowser.mirror_refresh import PullRequestSet
    from metabrowser.updates.registry import UpdateSource


def _parse_utc_stamp(stamp: str | None) -> datetime | None:
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


log = logging.getLogger(__name__)

_GITHUB_HTTPS: Final = f"https://{CANONICAL_HOST}/"

_SIZE_OUTPUT_MAX_BYTES: Final[int] = 64


def _single_quoted(text: str) -> str:
    """POSIX shell single quotes, since Git runs a ``!`` helper through ``sh -c``."""

    return "'" + text.replace("'", "'\"'\"'") + "'"


# The helper runs as ``sh -c '<command> get'`` in acquisition Git's environment, which
# keeps every non-Git variable. These would redirect or log gh, or make it write colour
# or terminal output into the credential answer Git parses; they are cleared for it.
HELPER_UNSET_ENV: Final[tuple[str, ...]] = (
    "GH_DEBUG",
    "GH_HOST",
    "GH_REPO",
    "GH_PAGER",
    "DEBUG",
    "CLICOLOR_FORCE",
    "GH_FORCE_TTY",
)
HELPER_SET_ENV: Final[tuple[tuple[str, str], ...]] = (
    ("GH_PROMPT_DISABLED", "1"),
    ("GH_NO_UPDATE_NOTIFIER", "1"),
    ("NO_COLOR", "1"),
)


def credential_helper_args(gh_path: str, *, home: str | None = None) -> tuple[str, ...]:
    """Clear every configured helper, then let ``gh`` answer for github.com alone.

    Git asks a helper only after the server challenges, so a public repository is
    fetched anonymously without anyone deciding its visibility first. Acquisition Git
    runs with ``HOME=/dev/null`` so curl reads no ``.netrc``; *home*, the real one, is
    given back to ``gh`` alone, which needs it to find its own configuration.
    """

    assignments = [f"{name}={value}" for name, value in HELPER_SET_ENV]
    if home:
        assignments.append(f"HOME={_single_quoted(home)}")
    command = (
        f"unset {' '.join(HELPER_UNSET_ENV)}; "
        f"{' '.join(assignments)} {_single_quoted(gh_path)} auth git-credential"
    )
    return (
        "-c",
        "credential.helper=",
        "-c",
        f"credential.{_GITHUB_HTTPS.rstrip('/')}.helper=!{command}",
    )


def _is_github_remote(url: str) -> bool:
    return url.startswith(_GITHUB_HTTPS)


# The status states in which the size read cannot succeed: no gh, no account, or no
# network. In every other state it is asked, since a gh too old for the status check,
# or one whose answer the check could not type, may still read the API; a read that
# fails steps aside.
_NO_SIZE_READ_STATES: Final = frozenset({"gh_missing", "not_logged_in", "network_error"})


_DOCTOR_HINT: Final = "Run metab doctor for full setup guidance."


class GithubSignInRequiredError(AcquisitionError):
    """A pull-request URL whose first clone would be wasted: gh cannot read the pull
    request until it is installed, updated, or signed in, which the message names."""

    def __init__(self, source_url: str, number: int, status: GithubStatus) -> None:
        super().__init__(
            f"pull request {number} of {source_url} cannot be read: {status.message} "
            f"{_DOCTOR_HINT} ({status.state}); nothing was cloned"
        )
        self.state = status.state


def _status_hint(status: GithubStatus | None) -> str | None:
    """What a repository that was not found tells a reader, from the status check.

    ``None`` when there is no fresh answer, or it adds nothing to the generic hint.
    """

    if status is None:
        return None
    doctor_clause = "run metab doctor for full setup guidance"
    if status.state == "gh_missing":
        install_step = f" ({status.fix})" if status.fix else ""
        return (
            f"if it is private, install GitHub CLI (gh){install_step} and sign in with "
            f"{SIGN_IN_COMMAND}; {doctor_clause}"
        )
    if status.state == "missing_scope":
        return (
            f"if it is private, gh's token for {status.account} lacks the "
            f"{REQUIRED_SCOPE} scope: {status.fix}; {doctor_clause}"
        )
    if status.state == "not_logged_in":
        return f"if it is private, gh is not signed in: {status.fix}; {doctor_clause}"
    if status.state == "gh_too_old":
        return f"if it is private, update GitHub CLI (gh): {status.fix}; {doctor_clause}"
    if status.state == "ok":
        source = status.token_source
        step = replace_token_step(source) if source in ENVIRONMENT_TOKENS else SIGN_IN_COMMAND
        return (
            f"if it is private, gh is signed in as {status.account}, which cannot read it; "
            f"to use an account that can: {step}; {doctor_clause}"
        )
    return None


def _unavailable(published: PublishedSource, number: int, exc: PullDataError) -> str:
    """``<what failed> (<state>)``, naming the pull request, for the CLI to print."""

    text = str(exc)
    where = f"pull request {number} of {published.source.normalized}"
    if where not in text:
        text = f"{where}: {text}"
    return f"{text} ({exc.state})"


def _remote_state_for_cause(cause: network_cause.NetworkCause | None) -> RemoteFailureState:
    if cause in {"connect_timeout", "stalled", "no_answer"}:
        return "timed_out"
    if cause == "connection_reset":
        return "connection_interrupted"
    if cause == "tls_failed":
        return "tls_failed"
    if cause == "proxy_auth_required":
        return "proxy_auth_required"
    if cause == "server_error":
        return "server_error"
    if cause == "rate_limited":
        return "rate_limited"
    return "network_unreachable"


def _confirmed_unreachable_error(
    source_url: str, *, cause: network_cause.NetworkCause | None = None
) -> RemoteAccessError | None:
    """Return a fast-fail :class:`RemoteAccessError` when offline/unreachability is confirmed."""

    if is_manual_offline():
        return RemoteAccessError("network_unreachable", source_url, detail="offline mode is active")
    coord = current_connectivity()
    if coord is not None:
        host = coord.host_state(network_cause.GITHUB_API_HOST)
        if host.state in {"offline", "manual_offline"}:
            return RemoteAccessError(
                _remote_state_for_cause(cause or host.cause),
                source_url,
                detail="offline mode is active"
                if host.state == "manual_offline"
                else "origin is unreachable",
            )
    if cause in network_cause.TRANSPORT_CAUSES:
        return RemoteAccessError(
            _remote_state_for_cause(cause), source_url, detail="origin is unreachable"
        )
    probe = network_cause.recent_probe()
    if probe is not None and not probe.reachable:
        return RemoteAccessError(
            _remote_state_for_cause(probe.cause), source_url, detail="origin is unreachable"
        )
    return None


class GithubProvider:
    """The built-in :class:`~metabrowser.cache.providers.RepositoryProvider` for GitHub."""

    def __init__(self) -> None:
        self._reducer = GithubUrlReducer()
        self._counterpart = GithubCounterpartHost()

    @property
    def reducer(self) -> ProviderUrlReducer:
        return self._reducer

    @property
    def counterpart(self) -> CounterpartHost:
        return self._counterpart

    def git_config(self, remote_url: str) -> tuple[str, ...]:
        if not _is_github_remote(remote_url):
            return ()
        gh = gh_executable()
        if gh is None:
            return ()
        return credential_helper_args(gh, home=os.environ.get("HOME"))

    def credential_hint(self, source_url: str) -> str | None:
        if not _is_github_remote(source_url):
            return None
        hint = _status_hint(kept_github_status())
        if hint is not None:
            return hint
        # The macOS app's GitHubFailureTests.swift holds these two lines as the CLI
        # prints them, so they change together.
        if gh_executable() is None:
            return "if it is private, install GitHub CLI (gh) and sign in with gh auth login"
        return "if it is private, sign in with gh auth login to an account that can read it"

    async def check_first_clone(self, source: GitSource, *, free_bytes: int | None) -> None:
        parsed = parse_repository_url(source.normalized)
        if parsed is None:
            return
        # Fail fast before spawning gh or letting acquire_into_staging burn 30 s on
        # git ls-remote when manual offline mode or ConnectivityCoordinator confirms
        # GitHub is unreachable (R21).
        if is_manual_offline():
            raise RemoteAccessError(
                "network_unreachable",
                source.normalized,
                detail="offline mode is active",
                connectivity_recorded=True,
            )
        coord = current_connectivity()
        canary_claimed = False
        if coord is not None:
            host_before = coord.host_state(network_cause.GITHUB_API_HOST)
            deferred = coord.should_defer(network_cause.GITHUB_API_HOST)
            if deferred is not None and deferred.state in {"offline", "manual_offline"}:
                raise RemoteAccessError(
                    _remote_state_for_cause(deferred.cause),
                    source.normalized,
                    detail="offline mode is active"
                    if deferred.state == "manual_offline"
                    else "origin is unreachable",
                    connectivity_recorded=True,
                )
            canary_claimed = host_before.state == "offline"
        # The GitHub status check comes first, and its answer is kept for the hint a
        # failed clone adds. A public repository clones without gh, so only a pull
        # request, which gh alone can read, stops here.
        status = await github_status(version=False, canary_claimed=canary_claimed)
        selection = source.selection
        number = selection.pull_request if selection is not None else None
        if number is not None and status.stops_github_work:
            raise GithubSignInRequiredError(source.normalized, number, status)
        if (
            status.state == "network_error"
            and (unreachable := _confirmed_unreachable_error(source.normalized)) is not None
        ):
            raise unreachable
        if status.state in _NO_SIZE_READ_STATES or gh_executable() is None:
            # No gh, signed out, or unconfirmed network error: the size read would fail too,
            # and the clone itself reports what is wrong.
            log.debug("skipped the size check for %s: %s", source.normalized, status.state)
            return
        if free_bytes is None:
            # The cache's volume could not be read, so no size would refuse the clone.
            log.debug("skipped the size check for %s: free space unknown", source.normalized)
            return
        owner, repository = parsed
        try:
            out = await run_gh(
                [
                    "api",
                    "--hostname",
                    CANONICAL_HOST,
                    "--method",
                    "GET",
                    f"repos/{owner}/{repository}",
                    "--jq",
                    ".size",
                ],
                max_bytes=_SIZE_OUTPUT_MAX_BYTES,
            )
        except GhError as exc:
            if (
                unreachable := _confirmed_unreachable_error(source.normalized, cause=exc.cause)
            ) is not None:
                raise unreachable from exc
            # Signed out or a repository the API cannot see: the clone itself reports what
            # is wrong, so the check steps aside.
            log.debug("skipped the size check for %s: %s", source.normalized, exc)
            return
        text = out.decode("ascii", errors="replace").strip()
        if not text.isdigit():
            log.debug("skipped the size check for %s: unexpected answer", source.normalized)
            return
        refuse_unless_it_fits(source.normalized, free_bytes, host="GitHub", reported_kb=int(text))

    async def pull_request(
        self, published: PublishedSource, number: int, *, fetch: PullRequestFetch
    ) -> PullRequestPin | None:
        if parse_repository_url(published.source.normalized) is None:
            return None
        try:
            return await open_pull_request(published, number, fetch=fetch)
        except PullDataError as exc:
            message = _unavailable(published, number, exc)
            if exc.state == "not_found_or_private":
                # A cached mirror skips the first-clone check, so ask here; a fresh
                # answer from that check is reused rather than asked again.
                status = await github_status(version=False)
                if status.state == "missing_scope":
                    message += f"; {_status_hint(status)}"
            raise PullRequestUnavailableError(
                exc.state, message, blocking=exc.state in SIGN_IN_STATES
            ) from exc

    async def pull_request_file(
        self, published: PublishedSource, number: int, anchor: FileAnchor
    ) -> PullRequestFile | None:
        if parse_repository_url(published.source.normalized) is None:
            return None
        return await pull_file_for_anchor(published, number, anchor)

    def served_pull_requests(self, published: PublishedSource) -> PullRequestSet | None:
        if parse_repository_url(published.source.normalized) is None:
            return None
        return ServedPulls(published)

    async def ref_pulls(self, app: Any) -> RefPulls | None:
        from metabrowser.builtin_plugins.github.ref_pulls import served_ref_pulls

        return await served_ref_pulls(app)

    async def update_sources(self, app: Any) -> tuple[UpdateSource, ...]:
        from metabrowser.builtin_plugins.github.activity import github_update_sources

        return await github_update_sources(app)

    def health_summary(self, context: ProviderHealthContext) -> SubsystemHealth | None:
        """Build the ``github`` subsystem row for ``GET /api/health`` from memory alone.

        Reads only in-memory ``ConnectivityCoordinator``, ``gh_budget``,
        ``kept_github_status()``, ``ListProbe``, and ``ServedPull`` state; never spawns
        ``gh`` or reads from disk.
        """

        coord = context.connectivity
        mirror = mirror_session(context.app)
        coordinator = refresh_coordinator(context.app)
        list_probes = pull_list_probe.active_probes(coordinator)

        pulls_sets: list[ServedPulls] = []
        is_github_mirror = False
        if mirror is not None:
            origin = (
                getattr(mirror.mirror, "canonical_origin", None) or mirror.mirror.display.origin
            )
            if isinstance(origin, str) and parse_repository_url(origin) is not None:
                is_github_mirror = True
            if isinstance(mirror.pull_requests, ServedPulls):
                is_github_mirror = True
                pulls_sets.append(mirror.pull_requests)

        is_github_repo = (
            context.repository_url is not None
            and parse_repository_url(context.repository_url) is not None
        )
        checkout_mod = sys.modules.get("metabrowser.builtin_plugins.github.checkout")
        if checkout_mod is not None:
            pulls_map = getattr(checkout_mod, "_PULLS", None)
            lock = getattr(checkout_mod, "_LOCK", None)
            if isinstance(pulls_map, dict) and lock is not None:
                with lock:
                    for state in pulls_map.values():
                        held_set = getattr(state, "pulls", None)
                        if isinstance(held_set, ServedPulls):
                            pulls_sets.append(held_set)

        host_tracked = False
        host_view = None
        if coord is not None:
            snap_hosts = coord.snapshot().get("hosts", {})
            if network_cause.GITHUB_API_HOST in snap_hosts:
                host_tracked = True
                host_view = coord.host_state(network_cause.GITHUB_API_HOST)

        if not (is_github_mirror or is_github_repo or host_tracked or list_probes or pulls_sets):
            return None

        now = datetime.now(UTC)
        manual_offline = coord.manual_offline if coord is not None else is_manual_offline()
        reset_at = gh_budget.held_until(now)
        reset_dt = _parse_utc_stamp(reset_at)
        status = kept_github_status()

        held_pulls: list[ServedPull] = [
            pull for pulls_set in pulls_sets for pull in pulls_set.held_pulls()
        ]
        ok_stamps: list[str] = []
        if host_view is not None and host_view.last_ok_at is not None:
            ok_stamps.append(host_view.last_ok_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
        refreshing = False
        latest_failed_probe: tuple[str, network_cause.NetworkCause | None] | None = None

        current_epoch = coord.recovery_epoch if coord is not None else 0
        recovered_stamp = (
            coord.recovered_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            if coord is not None and coord.recovered_at is not None
            else None
        )
        for probe in list_probes:
            if probe.probing:
                refreshing = True
            if probe.checked_at is not None:
                ok_stamps.append(probe.checked_at)
            if probe.last_probe_outcome == "ok" and probe.last_probe_at is not None:
                ok_stamps.append(probe.last_probe_at)
            elif (
                probe.last_probe_outcome == "failed"
                and probe.last_probe_at is not None
                and probe.last_probe_epoch >= current_epoch
                and (latest_failed_probe is None or probe.last_probe_at > latest_failed_probe[0])
            ):
                latest_failed_probe = (probe.last_probe_at, probe.last_probe_cause)

        for pull in held_pulls:
            if pull.refreshing or pull.probing:
                refreshing = True
            if pull.probed_at is not None:
                ok_stamps.append(pull.probed_at)
            if pull.fetched_at is not None:
                ok_stamps.append(pull.fetched_at)
            if pull.last_probe_outcome == "ok" and pull.last_probe_at is not None:
                ok_stamps.append(pull.last_probe_at)
            elif (
                pull.last_probe_outcome == "failed"
                and pull.last_probe_at is not None
                and pull.last_probe_epoch >= current_epoch
                and (latest_failed_probe is None or pull.last_probe_at > latest_failed_probe[0])
            ):
                latest_failed_probe = (pull.last_probe_at, pull.last_probe_cause)
            if (
                pull.last is not None
                and pull.last["outcome"] == "rate_limited"
                and pull.last["reset_at"] is not None
            ):
                candidate_dt = _parse_utc_stamp(pull.last["reset_at"])
                if (
                    candidate_dt is not None
                    and candidate_dt > now
                    and (reset_dt is None or candidate_dt > reset_dt)
                ):
                    reset_dt = candidate_dt
                    reset_at = pull.last["reset_at"]

        last_ok_at = max(ok_stamps) if ok_stamps else None
        effective_stamps: list[str] = list(ok_stamps)
        if recovered_stamp is not None:
            effective_stamps.append(recovered_stamp)
        effective_ok_at = max(effective_stamps) if effective_stamps else None
        consecutive_failures = host_view.consecutive_failures if host_view is not None else 0
        probe_failure_active = latest_failed_probe is not None and (
            effective_ok_at is None or latest_failed_probe[0] > effective_ok_at
        )
        if probe_failure_active and consecutive_failures == 0:
            consecutive_failures = 1

        level: Literal["online", "degraded", "offline"]
        summary: str
        if manual_offline:
            level = "offline"
            summary = "Offline mode is on. GitHub updates are paused."
        elif host_view is not None and host_view.state == "offline":
            level = "offline"
            summary = "GitHub could not be reached. Showing saved pull requests until the connection returns."
        elif reset_at is not None or (host_view is not None and host_view.cause == "rate_limited"):
            level = "degraded"
            summary = (
                "GitHub rate limit reached. Automatic updates will resume when the limit resets."
            )
        elif host_view is not None and host_view.state == "degraded":
            level = "degraded"
            if host_view.cause in network_cause.TRANSPORT_CAUSES:
                summary = (
                    "GitHub connection timed out or dropped. Showing saved data while retrying."
                )
            else:
                summary = "GitHub returned an error. Showing saved data while retrying."
        elif probe_failure_active and latest_failed_probe is not None:
            if latest_failed_probe[1] in network_cause.TRANSPORT_CAUSES:
                level = "offline"
                summary = (
                    "GitHub could not be reached. Showing saved data until the connection returns."
                )
            else:
                level = "degraded"
                summary = "GitHub updates are having trouble. Showing saved data while retrying."
        elif status is not None and status.state in SIGN_IN_STATES:
            if not is_github_mirror and context.mode != "mirror":
                level = "online"
                summary = "GitHub CLI is not set up; local folder and Git browsing work without it."
            else:
                level = "degraded"
                summary = "GitHub CLI needs setup before pull requests can update."
        elif status is not None and status.state == "missing_scope":
            if not is_github_mirror and context.mode != "mirror":
                level = "online"
                summary = (
                    "GitHub CLI can read public repositories only; local folder and Git "
                    "browsing work without it."
                )
            else:
                level = "degraded"
                summary = "GitHub CLI can read public repositories only."
        elif status is not None and status.state == "network_error":
            level = "offline"
            summary = (
                "GitHub could not be reached. Showing saved data until the connection returns."
            )
        else:
            level = "online"
            summary = "GitHub is reachable."

        return SubsystemHealth(
            id="github",
            level=level,
            summary=summary,
            last_ok_at=last_ok_at,
            refreshing=refreshing,
            reset_at=reset_at,
            consecutive_failures=consecutive_failures,
        )

    def repository_context(
        self, source_url: str, *, revision: str, branch: str | None
    ) -> RepositoryContext | None:
        parsed = parse_repository_url(source_url)
        if parsed is None or not is_full_revision(revision) or len(revision) != 40:
            return None
        owner, name = parsed
        return RepositoryContext(
            branch=branch,
            branch_on_origin=branch is not None,
            host=CANONICAL_HOST,
            name=name,
            owner=owner,
            revision=revision,
            served_prefix="",
        )


__all__ = [
    "GithubProvider",
    "GithubSignInRequiredError",
    "credential_helper_args",
]
