"""Optional public GitHub avatars, restricted to one image origin and bounded sizes."""

from __future__ import annotations

import re
from functools import partial
from typing import Annotated, Final, Literal
from urllib.parse import urlsplit

from pydantic import BeforeValidator

_PATH = re.compile(r"/(?:u|in)/[0-9]{1,20}")
AVATAR_SIZES: Final = frozenset({40, 80})


def avatar_url(value: object, *, size: Literal[40, 80] = 40) -> str | None:
    """Normalize a provider/cache URL to an admitted square size, or leave absent."""
    if type(size) is not int or size not in AVATAR_SIZES:
        raise ValueError(f"unsupported avatar size: {size!r}")
    if not isinstance(value, str) or len(value) > 512:
        return None
    if any(ord(char) < 33 or ord(char) == 127 or char == "\\" for char in value):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.netloc != "avatars.githubusercontent.com"
        or parsed.fragment
        or _PATH.fullmatch(parsed.path) is None
    ):
        return None
    return f"https://avatars.githubusercontent.com{parsed.path}?s={size}"


def avatar_of(actor: object) -> str | None:
    """Read an optional actor without making a deleted account an unreadable item."""
    return avatar_url(actor.get("avatar_url")) if isinstance(actor, dict) else None


type AvatarUrl = Annotated[str | None, BeforeValidator(avatar_url)]
type AvatarUrl80 = Annotated[str | None, BeforeValidator(partial(avatar_url, size=80))]
