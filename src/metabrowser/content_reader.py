"""The bounded read contract for content resolved by a Metabrowser source."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ContentStat:
    """The validated logical size of one content object.

    Logical: the decompressed length of a compressed artifact, the stored
    length of a Git blob. Establishing it can cost a full decode and can fail,
    which is why it is a call of its own rather than a field on the reference.

    A caller that only needs to know whether content fits a bound should ask
    for that many bytes instead. A compressed artifact declares its length in a
    trailer nothing verifies until the stream is decoded, so a bounded read is
    the answer that cannot be forged.
    """

    size: int


@dataclass(frozen=True, slots=True)
class ContentWindow:
    """Exactly the bytes one bounded read returned.

    ``has_more`` says whether content continues past ``offset + len(data)``.
    It is answered by the read itself, so a caller never needs a second open
    to find out whether it has reached the end.
    """

    data: bytes
    offset: int
    has_more: bool


@runtime_checkable
class ContentReader(Protocol):
    """The bounded port one resolved content object hands out.

    Both methods run their blocking work off the event loop: an attached
    filesystem in the thread pool, a pin through its pooled ``cat-file``
    actors, which are already async.
    """

    async def stat(self) -> ContentStat: ...

    async def read_window(self, *, offset: int, max_bytes: int) -> ContentWindow: ...


@dataclass(frozen=True, slots=True)
class ContentRef:
    """An opaque reference to one readable content object.

    It carries the facts resolution already established and a hook needs
    before it reads anything: the identity to echo back to the client, the
    logical extension to dispatch on, a fingerprint that changes exactly
    when the bytes can have, so a hook keys its own cache on it without knowing
    whether that is an mtime hash or a blob object id, and the size the source
    stores. It is not a path, a cache location, or a handle on the source.

    ``stored_size`` is the length of the object as the source holds it: a
    file's size on disk, which for a compressed artifact is its compressed
    size, and a blob's length. It costs no read, unlike the logical size
    :class:`ContentStat` validates, and the two differ exactly for a compressed
    artifact. It is None only for a blob a pin's store does not hold, which no
    read will return either.
    """

    identity: str
    logical_ext: str
    fingerprint: str
    stored_size: int | None
    reader: ContentReader = field(repr=False, compare=False)


async def stat_content(ref: ContentRef) -> ContentStat:
    """Return the validated logical size of *ref*."""

    return await ref.reader.stat()


async def read_content_window(ref: ContentRef, *, offset: int = 0, max_bytes: int) -> ContentWindow:
    """Read at most ``max_bytes`` bytes of *ref* starting at ``offset``.

    ``max_bytes`` is required: there is no unbounded read, and the bound is on
    bytes, not on a decoded string, so a caller that decodes afterwards still
    knows what it asked the server to hold. Both arguments are byte counts and
    must not be negative.

    On a pin a blob streams from its start, like a compressed artifact: reaching
    ``offset`` costs reading up to it, and only the window is held, so no blob is
    refused for its size.
    """

    if offset < 0:
        raise ValueError("content offset cannot be negative")
    if max_bytes < 0:
        raise ValueError("content read bound cannot be negative")
    return await ref.reader.read_window(offset=offset, max_bytes=max_bytes)
