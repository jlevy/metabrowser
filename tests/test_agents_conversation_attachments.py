"""Recorded attachment projection carries display metadata without locators."""

from metabrowser.builtin_plugins.agents.conversation_attachments import attachment_descriptors


def test_codex_image_attachments_keep_only_labels() -> None:
    content = [
        {"type": "text", "text": "Look at these"},
        {"type": "image", "url": "https://example.invalid/image.png", "name": "Diagram"},
        {"type": "localImage", "path": "/private/fixture.png"},
        {"type": "input_image", "image_url": "data:image/png;base64,ZW1wdHk="},
    ]
    assert attachment_descriptors(content, provider="codex") == [
        {"kind": "image", "name": "Diagram"},
        {"kind": "image"},
        {"kind": "image"},
    ]


def test_claude_image_and_document_sources_are_not_projected() -> None:
    content = [
        {"type": "image", "source": {"type": "base64", "data": "ZW1wdHk="}},
        {
            "type": "document",
            "title": "Design notes.pdf",
            "source": {"type": "file", "file_id": "file_fixture"},
        },
        {
            "type": "document",
            "title": "https://example.invalid/document.pdf",
            "source": {"type": "url", "url": "https://example.invalid/document.pdf"},
        },
    ]
    assert attachment_descriptors(content, provider="claude") == [
        {"kind": "image"},
        {"kind": "document", "name": "Design notes.pdf"},
        {"kind": "document"},
    ]


def test_attachment_projection_limits_labels_and_tolerates_malformed_blocks() -> None:
    content = [
        None,
        {"type": {"invalid": True}},
        {"type": "unknown", "name": "Ignored"},
        {"type": "image", "name": "/private/image.png"},
        {"type": "image", "name": "C:\\fixture.png"},
        {"type": "image", "name": "line\nbreak"},
        {"type": "image", "name": "x" * 121},
        *[{"type": "image", "name": f"Image {index}"} for index in range(20)],
    ]
    assert attachment_descriptors(content, provider="claude") == [
        *({"kind": "image"} for _ in range(4)),
        *({"kind": "image", "name": f"Image {index}"} for index in range(8)),
    ]
    assert attachment_descriptors(content, provider="other") == []
    assert attachment_descriptors("simple text", provider="claude") == []
