"""Descriptive attachment metadata for recorded Conversation messages."""

from __future__ import annotations

from typing import Final, Literal, NotRequired, TypedDict

from .readers import as_dict, as_list, as_str

# The Conversation page reader bounds record bytes. These limits bound the
# additional projection and keep multiple labels from dominating a message.
_MAX_ATTACHMENTS: Final = 12
_MAX_LABEL_LENGTH: Final = 120


class AttachmentDescriptor(TypedDict):
    kind: Literal["image", "document"]
    name: NotRequired[str]


def _label(block: dict[str, object]) -> str | None:
    for key in ("filename", "name", "title"):
        value = as_str(block.get(key))
        if value is None or len(value) > _MAX_LABEL_LENGTH:
            continue
        label = value.strip()
        if (
            label
            and label not in (".", "..")
            and label.isprintable()
            and not any(separator in label for separator in ("/", "\\", ":"))
        ):
            return label
    return None


def attachment_descriptors(content: object, *, provider: str) -> list[AttachmentDescriptor]:
    """Describe recognized blocks without inspecting their URLs, paths or contents."""
    attachments: list[AttachmentDescriptor] = []
    for part in as_list(content):
        block = as_dict(part)
        if block is None:
            continue
        block_type = block.get("type")
        descriptor: AttachmentDescriptor
        if (provider == "claude" and block_type == "image") or (
            provider == "codex" and block_type in ("image", "localImage", "input_image")
        ):
            descriptor = {"kind": "image"}
        elif provider == "claude" and block_type == "document":
            descriptor = {"kind": "document"}
        else:
            continue
        if (label := _label(block)) is not None:
            descriptor["name"] = label
        attachments.append(descriptor)
        if len(attachments) == _MAX_ATTACHMENTS:
            break
    return attachments
