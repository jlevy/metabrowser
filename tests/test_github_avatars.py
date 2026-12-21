"""Optional avatar normalization does not admit arbitrary browser image origins."""

from typing import Any

import pytest
from pydantic import BaseModel

from metabrowser.builtin_plugins.github.avatars import (
    AVATAR_SIZES,
    AvatarUrl,
    AvatarUrl80,
    avatar_url,
)
from metabrowser.builtin_plugins.github.pull_list import PullListRow
from metabrowser.builtin_plugins.github.pull_list_refresh import _row
from tests.github_pull_fixture import generated_item


@pytest.mark.parametrize("kind", ["u", "in"])
def test_provider_avatar_size_is_canonical_and_cached_values_are_checked(kind: str) -> None:
    raw = f"https://avatars.githubusercontent.com/{kind}/123?v=4&size=900&other=discarded"
    canonical = f"https://avatars.githubusercontent.com/{kind}/123?s=40"
    canonical_80 = f"https://avatars.githubusercontent.com/{kind}/123?s=80"
    assert set(AVATAR_SIZES) == {40, 80}
    assert avatar_url(raw) == canonical
    assert avatar_url(raw, size=40) == canonical
    assert avatar_url(raw, size=80) == canonical_80
    item = generated_item(7)
    item["user"]["avatar_url"] = raw
    row, cut = _row(item)
    assert not cut and row.author_avatar_url == canonical
    cached = row.model_dump() | {"author_avatar_url": "https://elsewhere.invalid/image.png"}
    assert PullListRow.model_validate(cached).author_avatar_url is None
    del cached["author_avatar_url"]
    assert PullListRow.model_validate(cached).author_avatar_url is None


def test_avatar_url_80_pydantic_validator_and_invalid_size_rejection() -> None:
    class _ProfileModel(BaseModel):
        small: AvatarUrl = None
        large: AvatarUrl80 = None

    raw = "https://avatars.githubusercontent.com/u/583231?v=4&s=460"
    parsed = _ProfileModel.model_validate({"small": raw, "large": raw})
    assert parsed.small == "https://avatars.githubusercontent.com/u/583231?s=40"
    assert parsed.large == "https://avatars.githubusercontent.com/u/583231?s=80"

    invalid = _ProfileModel.model_validate(
        {"small": "https://evil.invalid/u/1", "large": "http://avatars.githubusercontent.com/u/1"}
    )
    assert invalid.small is None and invalid.large is None

    for bad_size in (0, 20, 64, 128, "80", True):
        with pytest.raises(ValueError, match="unsupported avatar size"):
            avatar_url(raw, size=bad_size)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value",
    [
        None,
        7,
        {},
        "",
        "http://avatars.githubusercontent.com/u/1",
        "https://avatars.githubusercontent.com.evil.invalid/u/1",
        "https://user@avatars.githubusercontent.com/u/1",
        "https://avatars.githubusercontent.com:443/u/1",
        "//avatars.githubusercontent.com/u/1",
        "https://avatars.githubusercontent.com/u/1#fragment",
        "https://avatars.githubusercontent.com/u/1\n",
        "https://avatars.githubusercontent.com/u/1\\x",
        "https://avatars.githubusercontent.com/%75/1",
        "https://avatars.githubusercontent.com/u/../1",
        "https://avatars.githubusercontent.com/user-name",
        "https://avatars.githubusercontent.com/u/" + "1" * 21,
        "https://avatars.githubusercontent.com/u/1?" + "x" * 512,
        "https://[invalid/u/1",
    ],
)
def test_invalid_optional_avatar_is_absent_without_losing_the_row(value: Any) -> None:
    item = generated_item(7)
    item["user"]["avatar_url"] = value
    row, cut = _row(item)
    assert row.number == 7 and row.author_avatar_url is None and not cut


def test_deleted_actor_keeps_the_record_without_an_avatar() -> None:
    item = generated_item(7)
    item["user"] = None
    row, cut = _row(item)
    assert row.author is None and row.author_avatar_url is None and not cut
