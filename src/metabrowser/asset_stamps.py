"""Addresses that name their content, so a browser can keep an asset without asking.

A response a browser holds is used without a request only while it is fresh, and the
application's own scripts, stylesheets, and fonts are fresh forever at an address that
changes whenever they do. Three classes of asset get such an address:

- ``/static/<file>?v=<digest>``: one file, stamped by the digest of its own bytes, which
  the static directory's :class:`TreeStamp` records and ``_static_asset_url`` in
  ``server.py`` writes. :class:`StampedStaticFiles` serves it.
- ``/plugin-static/<plugin>/@<digest>/<file>``: every file of one plugin's directory.
- ``/kpress-static/@<digest>/v<version>/<file>``: every file of the KPress package.

A whole tree takes one stamp, a :class:`TreeStamp`, in the path rather than in a query,
because a module's relative imports, a worker's ``new URL("./x.js", import.meta.url)``,
and a stylesheet's ``url(../fonts/…)`` resolve against the path. They inherit the stamp
with no import map and no build step.

The digest is of the tree's contents, so the same release has the same addresses on
every machine and after every restart, and a golden that shows one stays still. Python
files and ``__pycache__`` are left out: no browser asks for them, and a server-side edit
should not make every browser fetch the plugin's scripts again.

**When a tree is stamped.** In an installed release nothing under a package changes while
the process runs, so its stamp is taken once. A tree that can change underneath the
process -- an editable install, or an operator's plugin directory -- is *live*: each page
the server renders takes its stamp again, from one ``stat`` per file, and reads and
hashes the files only when a stat moved. A page rendered after an edit therefore names
the edited tree, the way a ``?v=`` stamp follows an edited file.

**When an answer is immutable.** Only when the address names the content the server has
now (``http_caching.stamped_asset_cache_control``). A page rendered before an edit still
asks with the old stamp; the bytes it gets are the new ones, so they are revalidated
rather than kept under an address that names the old. For a plugin and a static file the
check is also per file: the file must have the size, modification time, change time, and
inode it had when the stamp was taken. KPress resolves its own files, so its check is
that the bytes served are among those the stamp was taken from. One exception, as before
these stamps: a KPress font at an address with no stamp segment, whatever its version
segment, is immutable (``kpress_static_asset`` in ``server.py``). And a static file whose
path names its content hash or exact vendored graph version, under a prefix the
``/static`` mount is given, is immutable at its plain address while the stamp holds it
(:class:`StampedStaticFiles`).

The work is bounded: a tree past :data:`MAX_TREE_FILES` files or :data:`MAX_TREE_BYTES`
bytes is not stamped, and its assets keep unstamped addresses, which are revalidated.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from starlette.datastructures import Headers, QueryParams
from starlette.staticfiles import StaticFiles

from metabrowser import encoded_assets
from metabrowser.encoded_assets import EncodedAssetResponse, file_loader
from metabrowser.http_caching import stamped_asset_cache_control

if TYPE_CHECKING:
    from starlette.responses import Response
    from starlette.types import Scope

LOG = logging.getLogger(__name__)

# The bounds on one tree, past which it is not stamped and its assets keep unstamped,
# revalidated addresses. Review B of #372 measured them on a loaded laptop at 640e008d
# (load average 4 to 6): stamping a fresh tree at both bounds, 2,000 files of 64 MiB,
# took 170 ms (n=1), and re-stating it for a page as a live tree 26.7 ms at the median
# (n=10); the trees stamped today took 5.5 ms (the built-in plugins) and 5.0 ms (KPress)
# fresh, 1.31 ms to re-stat. A release stamps at serve start, before any page, and a
# live tree re-stats in a thread, so the bound keeps a page's added wait under about
# 30 ms; a tree past it is found once and not walked again in the process.
MAX_TREE_FILES = 2000
MAX_TREE_BYTES = 64 * 1024 * 1024

# The shell's stylesheet measured 369 KB identity and 111 KB gzipped. Its cold
# responses took up to 119 ms during the project-10 inventory (run 46202199649).
# KPress's shell token stylesheet measured 40,514 bytes identity and 12,685 gzipped;
# exp-150 recorded 77.3 ms to its response headers while inventory was running.
# Bound both prepared stylesheets here, including an installed file that grows.
MAX_PREPARED_STYLESHEET_BYTES = 512 * 1024

_STAMP_SEGMENT = re.compile(r"@([0-9a-f]{16})/(.*)", re.DOTALL)


def split_stamp(path: str) -> tuple[str | None, str]:
    """``(digest, rest)`` for ``@<digest>/rest``, else ``(None, path)``."""
    matched = _STAMP_SEGMENT.fullmatch(path)
    if matched is None:
        return None, path
    return matched.group(1), matched.group(2)


def content_digest(body: bytes) -> str:
    """The digest a stamp records for one file's bytes."""
    return hashlib.blake2b(body, digest_size=16).hexdigest()


# What a stamp compares of a file's stat: a rewrite that restores the modification time,
# as npm's fixed 1985 time does, still moves the change time (review C of #372, C2).
_FileStat = tuple[int, int, int, int]


def _file_stat(stat: os.stat_result) -> _FileStat:
    return (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)


@dataclass(frozen=True, slots=True)
class TreeStamp:
    """One tree's stamp, and what it was taken from."""

    digest: str
    # Relative POSIX path -> its stat when it was read: size, mtime, ctime, inode.
    files: Mapping[str, _FileStat]
    # Relative POSIX path -> the content digest of its bytes.
    digests: Mapping[str, str]
    # Every file's content digest, for a reader that does not resolve the path itself.
    contents: frozenset[str]

    def holds(self, rel: str, stat: os.stat_result) -> bool:
        """Whether the file at *rel*, which now has *stat*, is the one this stamp read."""
        return self.files.get(rel) == _file_stat(stat)

    def holds_content(self, body: bytes) -> bool:
        """Whether *body* is the content of one of the files this stamp read."""
        return content_digest(body) in self.contents


_Signature = tuple[tuple[str, _FileStat], ...]


def _skipped_dir(name: str) -> bool:
    # A `node_modules` under an operator's plugin directory is its tooling, not its assets.
    return name in ("__pycache__", "node_modules") or name.startswith(".")


def _skipped_file(name: str) -> bool:
    return name.startswith(".") or name.endswith((".py", ".pyc"))


def _signature(root: Path, max_files: int) -> _Signature | None:
    """Every stamped file under *root* with its stat, sorted; None past the bound."""
    found: list[tuple[str, _FileStat]] = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if not _skipped_dir(name))
        for name in files:
            if _skipped_file(name):
                continue
            full = os.path.join(directory, name)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            found.append((Path(full).relative_to(root).as_posix(), _file_stat(stat)))
            if len(found) > max_files:
                return None
    found.sort()
    return tuple(found)


def _hash_tree(root: Path, signature: _Signature) -> TreeStamp | None:
    tree = hashlib.blake2b(digest_size=8)
    files: dict[str, _FileStat] = {}
    digests: dict[str, str] = {}
    for rel, stat in signature:
        try:
            body = (root / rel).read_bytes()
        except OSError:
            # Gone between the walk and the read: no stamp this time, and the next page
            # walks again.
            return None
        digest = content_digest(body)
        tree.update(f"{rel}\0{digest}\n".encode("utf-8", errors="surrogatepass"))
        files[rel] = stat
        digests[rel] = digest
    return TreeStamp(
        digest=tree.hexdigest(),
        files=files,
        digests=digests,
        contents=frozenset(digests.values()),
    )


class StampedTree:
    """One directory whose files are served under a content-keyed address."""

    def __init__(
        self,
        root: Path,
        *,
        live: bool,
        max_files: int = MAX_TREE_FILES,
        max_bytes: int = MAX_TREE_BYTES,
    ) -> None:
        self.root = root
        self.live = live
        self._max_files = max_files
        self._max_bytes = max_bytes
        self._lock = threading.Lock()
        self._taken = False
        # A tree found past a bound is not walked again: a live one would otherwise cost
        # its whole walk on every page and give up each time (review B of #372, B5).
        self._past_bound = False
        self._signature: _Signature | None = None
        self._latest: TreeStamp | None = None

    @property
    def settled(self) -> bool:
        """Whether :meth:`stamp` would return without touching the disk."""
        return self._past_bound or (self._taken and not self.live)

    def stamp(self) -> TreeStamp | None:
        """The stamp a page rendered now names, or None for a tree that cannot be stamped.

        Touches the disk on a live tree, so a request handler on the event loop calls it
        in a thread unless :attr:`settled` says it will not.
        """
        if self.settled:
            return self._latest
        with self._lock:
            if self.settled:
                return self._latest
            signature = _signature(self.root, self._max_files)
            if signature is None or sum(stat[0] for _rel, stat in signature) > self._max_bytes:
                self._past_bound = True
                self._latest = None
                LOG.warning(
                    "metabrowser assets under %s are past the stamping bound of %s files "
                    "or %s bytes; they are served at unstamped addresses and revalidated",
                    self.root,
                    self._max_files,
                    self._max_bytes,
                )
                return None
            if self._latest is None or signature != self._signature:
                self._latest = _hash_tree(self.root, signature)
            self._signature = signature
            self._taken = True
            return self._latest

    def latest(self) -> TreeStamp | None:
        """The stamp the last page was given, without touching the disk.

        None before any page was rendered in this process: a page from an earlier one asks
        with a stamp this one never gave, and its answer is revalidated.
        """
        return self._latest

    def prepare_stylesheet(self, rel: str, *, precompress: bool) -> None:
        """Fill the encoded cache ahead of the first request for an installed stylesheet."""
        stamp = self.latest()
        if self.live or stamp is None or (digest := stamp.digests.get(rel)) is None:
            return
        try:
            with (self.root / rel).open("rb") as stream:
                content = stream.read(MAX_PREPARED_STYLESHEET_BYTES + 1)
        except OSError:
            return
        if len(content) <= MAX_PREPARED_STYLESHEET_BYTES and content_digest(content) == digest:
            encoded_assets.ENCODED_ASSETS.prepare(digest, content, precompress=precompress)


class StampedStaticFiles(StaticFiles):
    """``/static``, immutable at the address that names a file's current bytes.

    The shell writes every static URL with ``?v=`` and the digest of the file's bytes
    from *tree*'s stamp (``_static_asset_url`` in ``server.py``). A request whose ``v`` is
    that digest, for a file that still has the stat it was read with, is answered
    ``immutable``; a missing or different one -- an older page, or a hand-written URL --
    is ``no-cache``, so it is revalidated rather than kept under the wrong address. The
    digest names bytes, not a name, size, and time, so a packager that normalizes times
    cannot give two releases one address (review C of #372, C3). An immutable answer is
    sent from memory, read and compressed once under that digest
    (:mod:`metabrowser.encoded_assets`).

    A file under one of the *self_named* prefixes is named by its build with a hash of its
    content, and is fetched by a relative import that drops the importer's ``?v=``. Its
    plain address is answered ``immutable`` while the stamp holds the file, and streamed
    from disk rather than kept in memory: the encoded-asset bound was measured without it.
    """

    def __init__(
        self, *, directory: Path, tree: StampedTree, self_named: tuple[str, ...] = ()
    ) -> None:
        super().__init__(directory=directory)
        self._tree = tree
        self._root = directory.resolve()
        self._self_named = self_named

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        requested = QueryParams(scope.get("query_string", b"")).get("v")
        stamp = self._tree.latest() if requested is not None or self._self_named else None
        current = False
        if stamp is not None:
            try:
                # Starlette's lookup already resolves the path and checks the mount boundary.
                rel = Path(full_path).relative_to(self._root).as_posix()
            except ValueError:
                rel = ""
            if requested is not None:
                current = requested == stamp.digests.get(rel) and stamp.holds(rel, stat_result)
            else:
                current = rel.startswith(self._self_named) and stamp.holds(rel, stat_result)
        # Set on the 304 too: a revalidation's answer refreshes the headers a browser holds.
        response.headers["cache-control"] = stamped_asset_cache_control(current=current)
        if (
            current
            and requested is not None
            and response.status_code == 200
            and scope.get("method") == "GET"
            and "range" not in Headers(scope=scope)
        ):
            # The bytes the stamp names, from memory, compressed once (H115). A range is
            # left to the file response, which serves one; nothing the shell asks for is.
            # So is a HEAD, whose file response reads nothing and is never compressed.
            headers = {k: v for k, v in response.headers.items() if k != "content-length"}
            return EncodedAssetResponse(
                key=requested,
                load=file_loader(Path(full_path), requested, content_digest),
                headers=headers,
                media_type=None,
            )
        return response


__all__ = [
    "MAX_PREPARED_STYLESHEET_BYTES",
    "MAX_TREE_BYTES",
    "MAX_TREE_FILES",
    "StampedStaticFiles",
    "StampedTree",
    "TreeStamp",
    "content_digest",
    "split_stamp",
]
