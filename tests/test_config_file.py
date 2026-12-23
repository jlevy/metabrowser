"""Tests for ``contributor_aliases`` validation, hashing, privacy, and reader parity in ``config.yml``."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cache.contracts import parse_application_config
from metabrowser.cache.layout import ConfigurationError, read_config, serialize_config
from metabrowser.cache.records import ApplicationConfig, ContributorAliases
from metabrowser.config_file import (
    CONFIG_FORMAT,
    CONFIG_MAX_BYTES,
    CONFIG_RECORD,
    CONTRIBUTOR_ALIASES_MAX_ENTRIES,
    EMPTY_CONTRIBUTOR_ALIASES,
    ConfigSettingError,
    ConfigStorageError,
    configured_contributor_aliases,
    git_id_for_email_hash,
    hash_contributor_email,
    parse_contributor_aliases,
    resolve_contributor_aliases,
)
from metabrowser.git.wire import contributor_id_for

_CONFIG_HEADER = (
    "softschema:\n"
    "  contract: metabrowser.config:ApplicationConfig/v1\n"
    "  envelope: config\n"
    "  status: permissive\n"
)


def _write_private_config(directory: Path, body: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        directory.chmod(0o700)
    path = directory / CONFIG_RECORD
    path.write_text(_CONFIG_HEADER + body, encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    return path


def test_empty_and_null_aliases_produce_empty_resolution_and_digest() -> None:
    assert resolve_contributor_aliases(None, repo="octo/demo") == EMPTY_CONTRIBUTOR_ALIASES
    assert resolve_contributor_aliases(parse_contributor_aliases(None), repo="octo/demo") == (
        EMPTY_CONTRIBUTOR_ALIASES
    )
    assert resolve_contributor_aliases(parse_contributor_aliases({}), repo="octo/demo") == (
        EMPTY_CONTRIBUTOR_ALIASES
    )
    assert (
        resolve_contributor_aliases(
            parse_contributor_aliases({"global": None, "repos": None}), repo="octo/demo"
        )
        == EMPTY_CONTRIBUTOR_ALIASES
    )
    assert EMPTY_CONTRIBUTOR_ALIASES.digest == ""


def test_hashing_normalization_precedence_and_etag_digest() -> None:
    secret_email = "Alice.Secret@OldCorp.Example"
    other_email = "  Bob.Private@Home.Example  "
    repo_only_email = "carol@project.example"

    expected_alice_hash = hashlib.sha256(b"alice.secret@oldcorp.example").hexdigest()
    expected_bob_hash = hashlib.sha256(b"bob.private@home.example").hexdigest()
    expected_carol_hash = hashlib.sha256(b"carol@project.example").hexdigest()

    assert hash_contributor_email(secret_email) == expected_alice_hash
    assert git_id_for_email_hash(expected_alice_hash) == contributor_id_for("Alice", secret_email)

    hashed = parse_contributor_aliases(
        {
            "global": {
                secret_email: "alice-global",
                other_email: "dependabot[bot]",
            },
            "repos": {
                "Octo/Demo": {
                    "alice.secret@oldcorp.example": "alice-repo",
                    repo_only_email: "carol_emu",
                },
                "other/project": {
                    secret_email: "alice-other",
                },
            },
        }
    )

    # Privacy-by-construction: raw emails never survive into hashed or resolved objects.
    for raw_email in (
        "alice.secret@oldcorp.example",
        "Alice.Secret@OldCorp.Example",
        "bob.private@home.example",
        "Bob.Private@Home.Example",
        repo_only_email,
    ):
        assert raw_email not in repr(hashed)

    # Repo alias > global alias (case-insensitive owner/repo lookup).
    for slug in ("octo/demo", "Octo/Demo", "  OCTO/DEMO  "):
        resolved = resolve_contributor_aliases(hashed, repo=slug)
        assert dict(resolved.by_email_hash) == {
            expected_alice_hash: "alice-repo",
            expected_bob_hash: "dependabot[bot]",
            expected_carol_hash: "carol_emu",
        }
        assert dict(resolved.by_git_id) == {
            contributor_id_for("Alice", secret_email): "alice-repo",
            contributor_id_for("Bob", other_email): "dependabot[bot]",
            contributor_id_for("Carol", repo_only_email): "carol_emu",
        }
        assert len(resolved.digest) == 64
        assert "alice.secret@oldcorp.example" not in repr(resolved)
        assert "bob.private@home.example" not in repr(resolved)

    # Unrelated repo uses global aliases alone; digest differs from octo/demo.
    resolved_global_only = resolve_contributor_aliases(hashed, repo="unrelated/repo")
    resolved_octo = resolve_contributor_aliases(hashed, repo="octo/demo")
    assert dict(resolved_global_only.by_email_hash) == {
        expected_alice_hash: "alice-global",
        expected_bob_hash: "dependabot[bot]",
    }
    assert resolved_global_only.digest != resolved_octo.digest

    # Editing an unrelated repo does NOT change octo/demo's digest!
    hashed_unrelated_edit = parse_contributor_aliases(
        {
            "global": {
                secret_email: "alice-global",
                other_email: "dependabot[bot]",
            },
            "repos": {
                "Octo/Demo": {
                    "alice.secret@oldcorp.example": "alice-repo",
                    repo_only_email: "carol_emu",
                },
                "other/project": {
                    secret_email: "changed-other-login",
                },
            },
        }
    )
    assert (
        resolve_contributor_aliases(hashed_unrelated_edit, repo="octo/demo").digest
        == resolved_octo.digest
    )

    # Changing an active repo override DOES change octo/demo's digest immediately.
    hashed_active_edit = parse_contributor_aliases(
        {
            "global": {
                secret_email: "alice-global",
                other_email: "dependabot[bot]",
            },
            "repos": {
                "Octo/Demo": {
                    "alice.secret@oldcorp.example": "alice-repo-v2",
                    repo_only_email: "carol_emu",
                },
            },
        }
    )
    assert (
        resolve_contributor_aliases(hashed_active_edit, repo="octo/demo").digest
        != resolved_octo.digest
    )


@pytest.mark.parametrize(
    "bad_aliases",
    [
        "not-a-mapping",
        ["alice@example.com"],
        {"globals": {"alice@example.com": "octocat"}},
        {"global": ["alice@example.com"]},
        {"repos": ["octo/demo"]},
        {"repos": {"octo/demo": None}},
        {"global": {"not-an-email": "octocat"}},
        {"global": {"a@b@c.com": "octocat"}},
        {"global": {"bad email@example.com": "octocat"}},
        {"global": {"alice@example.com": ""}},
        {"global": {"alice@example.com": "@octocat"}},
        {"global": {"alice@example.com": "-leading-hyphen"}},
        {"global": {"alice@example.com": "bad[notbot]"}},
        {"global": {"alice@example.com": "octo/demo"}},
        {"global": {"alice@example.com": 123}},
        {"global": {"alice@example.com": True}},
        {"global": {"Alice@example.com": "octocat", "alice@example.com": "other"}},
        {"global": {"alice@example.com": "octocat", "  ALICE@EXAMPLE.COM  ": "other"}},
        {"repos": {"noslash": {"alice@example.com": "octocat"}}},
        {"repos": {"octo/demo/extra": {"alice@example.com": "octocat"}}},
        {"repos": {"octo/.": {"alice@example.com": "octocat"}}},
        {"repos": {"octo/..": {"alice@example.com": "octocat"}}},
        {"repos": {"-bad/demo": {"alice@example.com": "octocat"}}},
        {
            "repos": {
                "Octo/Demo": {"alice@example.com": "octocat"},
                "octo/demo": {"bob@example.com": "bob"},
            }
        },
        {
            "repos": {
                "octo/demo": {
                    "Alice@example.com": "octocat",
                    "alice@example.com": "other",
                }
            }
        },
    ],
)
def test_invalid_contributor_aliases_rejected_by_both_readers(bad_aliases: Any) -> None:
    with pytest.raises(ValueError):
        parse_contributor_aliases(bad_aliases)

    full_config = {
        "format": CONFIG_FORMAT,
        "written_by": "0.19.0",
        "upgrades": [],
        "contributor_aliases": bad_aliases,
    }
    with pytest.raises(ValueError):
        parse_application_config(full_config)


def test_validation_errors_never_leak_raw_email_addresses() -> None:
    secret_email = "super-secret-personal@private-domain.example"

    with pytest.raises(ValueError) as fast_exc:
        parse_contributor_aliases({"global": {secret_email: "@invalid-login"}})
    assert secret_email not in str(fast_exc.value)

    with pytest.raises(ValueError) as contract_exc:
        parse_application_config(
            {
                "format": CONFIG_FORMAT,
                "written_by": "0.19.0",
                "upgrades": [],
                "contributor_aliases": {"global": {secret_email: "@invalid-login"}},
            }
        )
    assert secret_email not in str(contract_exc.value)
    assert "config.contributor_aliases.global.<email>" in str(contract_exc.value)

    with pytest.raises(ValueError) as repo_contract_exc:
        parse_application_config(
            {
                "format": CONFIG_FORMAT,
                "written_by": "0.19.0",
                "upgrades": [],
                "contributor_aliases": {"repos": {"octo/demo": {secret_email: "@invalid-login"}}},
            }
        )
    assert secret_email not in str(repo_contract_exc.value)
    assert "config.contributor_aliases.repos.octo/demo.<email>" in str(repo_contract_exc.value)


def test_contributor_aliases_entry_count_bound_enforced_by_both_readers() -> None:
    over_limit = {
        f"u{i}@example.com": f"user-{i}" for i in range(CONTRIBUTOR_ALIASES_MAX_ENTRIES + 1)
    }
    with pytest.raises(ValueError, match="at most"):
        parse_contributor_aliases({"global": over_limit})
    with pytest.raises(ValueError, match="at most"):
        parse_application_config(
            {
                "format": CONFIG_FORMAT,
                "written_by": "0.19.0",
                "upgrades": [],
                "contributor_aliases": {"global": over_limit},
            }
        )

    at_limit = {f"u{i}@example.com": f"user-{i}" for i in range(CONTRIBUTOR_ALIASES_MAX_ENTRIES)}
    hashed = parse_contributor_aliases({"global": at_limit})
    assert len(hashed.global_by_hash) == CONTRIBUTOR_ALIASES_MAX_ENTRIES
    parsed = parse_application_config(
        {
            "format": CONFIG_FORMAT,
            "written_by": "0.19.0",
            "upgrades": [],
            "contributor_aliases": {"global": at_limit},
        }
    )
    assert parsed.contributor_aliases is not None
    assert parsed.contributor_aliases.global_aliases is not None
    assert len(parsed.contributor_aliases.global_aliases) == CONTRIBUTOR_ALIASES_MAX_ENTRIES


def test_configured_contributor_aliases_and_application_config_round_trip(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    # Absent directory / file returns empty cleanly without creating anything.
    assert configured_contributor_aliases("octo/demo", directory=cfg_dir) == (
        EMPTY_CONTRIBUTOR_ALIASES
    )
    assert not cfg_dir.exists()

    # Valid config without contributor_aliases returns empty cleanly.
    _write_private_config(
        cfg_dir,
        "config:\n  format: f01\n  written_by: 0.19.0\n  upgrades: []\n",
    )
    assert configured_contributor_aliases("octo/demo", directory=cfg_dir) == (
        EMPTY_CONTRIBUTOR_ALIASES
    )

    # Full ApplicationConfig round-trip via serialize_config keeps "global" alias key.
    model = ApplicationConfig(
        format=CONFIG_FORMAT,
        written_by="0.19.0",
        upgrades=[],
        contributor_aliases=ContributorAliases.model_validate(
            {
                "global": {"Alice@Old.Example": "alice-global"},
                "repos": {"Octo/Demo": {"alice@old.example": "alice-repo"}},
            }
        ),
    )
    serialized = serialize_config(model)
    assert b"global:" in serialized
    assert b"global_aliases" not in serialized

    (cfg_dir / CONFIG_RECORD).write_bytes(serialized)
    if os.name == "posix":
        (cfg_dir / CONFIG_RECORD).chmod(0o600)

    loaded = read_config(cfg_dir)
    assert loaded is not None
    assert loaded.contributor_aliases is not None
    resolved = configured_contributor_aliases("octo/demo", directory=cfg_dir)
    assert resolved.by_email_hash == {hash_contributor_email("alice@old.example"): "alice-repo"}
    assert resolved.by_git_id == {contributor_id_for("Alice", "alice@old.example"): "alice-repo"}

    # Unset contributor_aliases omits key cleanly on serialize_config.
    unset = ApplicationConfig(format=CONFIG_FORMAT, written_by="0.19.0", upgrades=[])
    assert b"contributor_aliases" not in serialize_config(unset)


def test_configured_contributor_aliases_enforces_size_bound_and_private_permissions(
    tmp_path: Path,
) -> None:
    cfg_dir = tmp_path / "config"
    # Invalid contributor_aliases raises ConfigSettingError (and ConfigurationError via read_config).
    secret = "private-person@corp.example"
    _write_private_config(
        cfg_dir,
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n"
        "  contributor_aliases:\n"
        "    global:\n"
        f"      {secret}: '@bad'\n",
    )
    with pytest.raises(ConfigSettingError) as setting_exc:
        configured_contributor_aliases("octo/demo", directory=cfg_dir)
    assert secret not in str(setting_exc.value)
    with pytest.raises(ConfigurationError) as full_exc:
        read_config(cfg_dir)
    assert secret not in str(full_exc.value)

    # Exceeding CONFIG_MAX_BYTES is refused cleanly.
    oversized = tmp_path / "oversized"
    _write_private_config(
        oversized,
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n"
        f"  padding: {'x' * (CONFIG_MAX_BYTES + 128)}\n",
    )
    with pytest.raises(ConfigSettingError, match="larger than"):
        configured_contributor_aliases("octo/demo", directory=oversized)

    # Over-shared permissions are refused without repairing.
    if os.name == "posix":
        shared = tmp_path / "shared"
        path = _write_private_config(
            shared,
            "config:\n"
            "  format: f01\n"
            "  written_by: 0.19.0\n"
            "  upgrades: []\n"
            "  contributor_aliases:\n"
            "    global:\n"
            "      alice@example.com: octocat\n",
        )
        path.chmod(0o644)
        with pytest.raises(ConfigStorageError):
            configured_contributor_aliases("octo/demo", directory=shared)
        assert (path.stat().st_mode & 0o777) == 0o644
