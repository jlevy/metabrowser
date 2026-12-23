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
                "contributor_aliases": {
                    "repos": {"private-org/secret-repo": {secret_email: "@invalid-login"}}
                },
            }
        )
    assert secret_email not in str(repo_contract_exc.value)
    assert "private-org/secret-repo" not in str(repo_contract_exc.value)
    assert "config.contributor_aliases.repos.<repo>.<email>" in str(repo_contract_exc.value)

    # Unknown keys directly under contributor_aliases (e.g. mistyped email or repo slug)
    # and invalid repo keys under repos must also be masked cleanly.
    with pytest.raises(ValueError) as unknown_key_exc:
        parse_application_config(
            {
                "format": CONFIG_FORMAT,
                "written_by": "0.19.0",
                "upgrades": [],
                "contributor_aliases": {secret_email: "octocat"},
            }
        )
    assert secret_email not in str(unknown_key_exc.value)
    assert "config.contributor_aliases.<key>" in str(unknown_key_exc.value)

    with pytest.raises(ValueError) as bad_repo_key_exc:
        parse_application_config(
            {
                "format": CONFIG_FORMAT,
                "written_by": "0.19.0",
                "upgrades": [],
                "contributor_aliases": {
                    "repos": {"private-org/secret-repo": "not-a-mapping"},
                },
            }
        )
    assert "private-org/secret-repo" not in str(bad_repo_key_exc.value)
    assert "config.contributor_aliases.repos.<repo>" in str(bad_repo_key_exc.value)

    with pytest.raises(ValueError) as traversal_repo_exc:
        parse_application_config(
            {
                "format": CONFIG_FORMAT,
                "written_by": "0.19.0",
                "upgrades": [],
                "contributor_aliases": {
                    "repos": {"private-org/..": {secret_email: "octocat"}},
                },
            }
        )
    assert secret_email not in str(traversal_repo_exc.value)
    assert "private-org" not in str(traversal_repo_exc.value)

    # Fast reader also never leaks repo slugs or emails.
    with pytest.raises(ValueError) as fast_repo_exc:
        parse_contributor_aliases(
            {"repos": {"private-org/secret-repo": {secret_email: "@invalid"}}}
        )
    assert secret_email not in str(fast_repo_exc.value)
    assert "private-org/secret-repo" not in str(fast_repo_exc.value)

    # `populate_by_name` is disabled: `global_aliases` is rejected while `global` is accepted.
    with pytest.raises(ValueError):
        ContributorAliases.model_validate({"global_aliases": {"alice@example.com": "octocat"}})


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


def test_configured_contributor_aliases_sanitizes_yaml_parse_and_duplicate_key_errors(
    tmp_path: Path,
) -> None:
    secret_email = "duplicate-secret@private-corp.example"
    secret_repo = "private-org/secret-repo"

    # Exact duplicate YAML key under contributor_aliases.global hits portable YAML fallback:
    # raw email MUST NOT leak into ConfigSettingError or ConfigurationError.
    dup_global = tmp_path / "dup_global"
    _write_private_config(
        dup_global,
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n"
        "  contributor_aliases:\n"
        "    global:\n"
        f"      {secret_email}: first-login\n"
        f"      {secret_email}: second-login\n",
    )
    with pytest.raises(ConfigSettingError) as dup_exc:
        configured_contributor_aliases("octo/demo", directory=dup_global)
    assert secret_email not in str(dup_exc.value)
    assert "not portable YAML" in str(dup_exc.value)

    # Exact duplicate YAML key under contributor_aliases.repos also never leaks repo or email.
    dup_repo = tmp_path / "dup_repo"
    _write_private_config(
        dup_repo,
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n"
        "  contributor_aliases:\n"
        "    repos:\n"
        f"      {secret_repo}:\n"
        f"        {secret_email}: first-login\n"
        f"        {secret_email}: second-login\n",
    )
    with pytest.raises(ConfigSettingError) as dup_repo_exc:
        configured_contributor_aliases(secret_repo, directory=dup_repo)
    assert secret_email not in str(dup_repo_exc.value)
    assert secret_repo not in str(dup_repo_exc.value)

    # Malformed YAML mentioning a secret email and repo under contributor_aliases never leaks.
    malformed = tmp_path / "malformed"
    _write_private_config(
        malformed,
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n"
        "  contributor_aliases:\n"
        f"    {secret_email}: [unterminated\n",
    )
    with pytest.raises(ConfigSettingError) as bad_yaml_exc:
        configured_contributor_aliases("octo/demo", directory=malformed)
    assert secret_email not in str(bad_yaml_exc.value)

    # Unknown key directly under contributor_aliases in on-disk config never leaks on read_config.
    unknown_key_dir = tmp_path / "unknown_key"
    _write_private_config(
        unknown_key_dir,
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n"
        "  contributor_aliases:\n"
        f"    {secret_email}: octocat\n",
    )
    with pytest.raises(ConfigSettingError) as fast_unknown_exc:
        configured_contributor_aliases("octo/demo", directory=unknown_key_dir)
    assert secret_email not in str(fast_unknown_exc.value)
    with pytest.raises(ConfigurationError) as full_unknown_exc:
        read_config(unknown_key_dir)
    assert secret_email not in str(full_unknown_exc.value)
    assert "config.contributor_aliases.<key>" in str(full_unknown_exc.value)
