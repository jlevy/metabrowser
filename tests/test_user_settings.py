"""Global settings stay sparse and feed every inventory consumer."""

from __future__ import annotations

import asyncio
import errno
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from metabrowser.cache.layout import ConfigurationError, read_config
from metabrowser.config_file import CONFIG_RECORD, ConfigStorageError
from metabrowser.dir_lock import DirLock
from metabrowser.errors import CLIError
from metabrowser.home import configuration_directory
from metabrowser.inventory_engine.contract import DiagnosticsQuery, LifecyclePhase, ReadRequest
from metabrowser.inventory_engine.runtime import InventoryRuntime, default_inventory_config
from metabrowser.open_in import browser_delivery_allowed, configured_open_in
from metabrowser.user_settings import (
    INVENTORY_LIMIT,
    inventory_max_files,
    read_config_setting,
    update_config_setting,
)
from tests.git_pin_harness import fast_import_store, pinned_client
from tests.golden_harness import run_metab


def test_read_and_reset_defaults_never_create_configuration(tmp_path: Path) -> None:
    directory = tmp_path / "config"
    assert inventory_max_files(directory) == INVENTORY_LIMIT.default
    update_config_setting("inventory_max_files", None, directory=directory)
    update_config_setting("inventory_max_files", str(INVENTORY_LIMIT.default), directory=directory)
    assert not directory.exists()


@pytest.mark.parametrize("existing_config", [False, True])
def test_absent_override_loads_no_schema_or_cache_package(
    tmp_path: Path, existing_config: bool
) -> None:
    directory = tmp_path / "config"
    if existing_config:
        update_config_setting("inventory_max_files", "7", directory=directory)
        update_config_setting("inventory_max_files", None, directory=directory)
        path = directory / CONFIG_RECORD
        path.write_text(path.read_text() + "  open_in: browser\n  unrelated: {theme: quiet}\n")
    script = """
import sys
from pathlib import Path
from metabrowser.user_settings import INVENTORY_LIMIT, inventory_max_files
assert inventory_max_files(Path(sys.argv[1])) == INVENTORY_LIMIT.default
assert not any(name == 'softschema' or name.startswith('softschema.') for name in sys.modules)
assert not any(name == 'metabrowser.cache' or name.startswith('metabrowser.cache.') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(directory)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_present_override_loads_no_schema_or_cache_contracts(tmp_path: Path) -> None:
    directory = tmp_path / "config"
    update_config_setting("inventory_max_files", "250000", directory=directory)
    path = directory / CONFIG_RECORD
    path.write_text(
        "# operator note\n"
        + path.read_text()
        + "  open_in: browser # preferred delivery\n"
        + "  present_browser: false\n"
        + "  custom: {theme: quiet, nested: [1, true, null, 1.5]}\n"
    )
    script = """
import os
import sys
from pathlib import Path

directory = Path(sys.argv[1])
os.environ["METABROWSER_CONFIG_DIR"] = str(directory)
from metabrowser.inventory_engine.runtime import default_inventory_config
from metabrowser.user_settings import inventory_max_files

assert inventory_max_files(directory) == 250000
assert default_inventory_config().budget.max_files == 250000
assert not any(name == 'softschema' or name.startswith('softschema.') for name in sys.modules)
assert not any(name == 'ruamel' or name.startswith('ruamel.') for name in sys.modules)
assert not any(name == 'metabrowser.cache' or name.startswith('metabrowser.cache.') for name in sys.modules)
assert 'jsonschema' not in sys.modules
assert 'metabrowser.plugin_loader.artifact_contracts' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(directory)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_portable_fast_path_agrees_with_softschema_across_edge_cases() -> None:
    import yaml
    from softschema.validate import parse_yaml_text

    from metabrowser.config_file import _FALLBACK, _parse_portable_yaml_fast

    def exact_equal(left: object, right: object) -> bool:
        if type(left) is not type(right):
            return False
        if isinstance(left, float) and isinstance(right, float):
            return left.hex() == right.hex()
        if isinstance(left, dict) and isinstance(right, dict):
            return list(left) == list(right) and all(
                exact_equal(left[key], right[key]) for key in left
            )
        if isinstance(left, list) and isinstance(right, list):
            return len(left) == len(right) and all(
                exact_equal(a, b) for a, b in zip(left, right, strict=True)
            )
        return left == right

    must_hit_fast_path = [
        (
            "softschema:\n"
            "  contract: metabrowser.config:ApplicationConfig/v1\n"
            "  envelope: config\n"
            "  status: permissive\n"
            "config:\n"
            "  format: f01\n"
            "  written_by: 0.17.0\n"
            "  upgrades:\n"
            "    - version: 0.16.0\n"
            "      at: 2026-11-30T12:00:00Z\n"
            "  inventory_max_files: 250000\n"
            "  open_in: browser # comment\n"
            "  present_browser: false\n"
            "  custom: {theme: quiet, count: 3, ratio: 1.5, flag: true, empty: null}\n"
        ),
        "a: 010\nb: 0o10\nc: 0x10\nd: +10\ne: -10\nf: 0\ng: 1.5\nh: 1e3\ni: 1:20\nj: yes\n",
        "\"inventory_max_files\": 250000\n'open_in': 'browser'\nempty:\nnull_val: ~\n",
        "a: 9007199254740991\nb: -9007199254740991\nc: 2026-01-01\nd: =\n",
        "a: 1\r\nb: 2",
    ]
    edge_and_invalid_cases = [
        # Malformed YAML and non-mapping roots
        "config: [\n",
        "",
        "- 1\n- 2\n",
        "just-a-scalar\n",
        # Duplicate keys (root, nested, and config)
        "a: 1\na: 2\n",
        "config:\n  inventory_max_files: 8\n  inventory_max_files: 9\n",
        # Non-portable numbers, negative zero, out-of-range integers
        "a: -0\n",
        "a: -0.0\n",
        "a: 1_000\n",
        "a: 0b101\n",
        "a: -0x10\n",
        "a: .5e3\n",
        "a: .inf\n",
        "a: .nan\n",
        "a: 9007199254740992\n",
        f"a: {'9' * 5000}\n",
        # Anchors, aliases, explicit tags, merge keys, non-string keys
        "a: &ref 1\nb: *ref\n",
        "a: !!str 1\n",
        "<<: {a: 1}\n",
        '"<<": 1\n',
        "a: <<\n",
        "1: a\n",
        "true: a\n",
        "null: a\n",
        # Directives, multi-doc, tabs, controls, glued comments, flow quirks, depth
        "%YAML 1.1\n---\na: 1\n",
        "a: 1\n---\nb: 2\n",
        "a:\t1\n",
        "a: 1\r",
        "a: 1\x85b: 2\n",
        "a: 1\n\ufeffb: 2\n",
        'a: "x"#comment\n',
        "a: []#comment\n",
        "a: {}#comment\n",
        'a: ["b":1]\n',
        "a: {b:[1]}\n",
        "a: {b:{}}\n",
        "a: {b:{c: 1}}\n",
        "a: {? b:[1]}\n",
        "{a:[1]}\n",
        "a: [-]\n",
        "a: [?a]\n",
        f"a: {'[' * 65}{']' * 65}\n",
        f"k{' ' * 600}: 1\n",
    ]

    loaders = [getattr(yaml, "CSafeLoader", yaml.SafeLoader), yaml.SafeLoader]
    for loader in loaders:
        for text in must_hit_fast_path:
            fast = _parse_portable_yaml_fast(text, loader)
            assert fast is not _FALLBACK, f"expected fast path for {text!r}"
            assert exact_equal(fast, parse_yaml_text(text))
        for text in edge_and_invalid_cases:
            fast = _parse_portable_yaml_fast(text, loader)
            if fast is not _FALLBACK:
                assert exact_equal(fast, parse_yaml_text(text))


def test_unavailable_operator_storage_defaults_only_for_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from metabrowser import home

    def unavailable(*args: object, **kwargs: object) -> bytes:
        raise OSError(errno.EIO, "the volume is unavailable")

    monkeypatch.setattr(home, "read_private_file_bounded", unavailable)
    assert default_inventory_config().budget.max_files == INVENTORY_LIMIT.default
    with pytest.raises(ConfigStorageError, match="cannot be read"):
        read_config_setting(INVENTORY_LIMIT)
    explicit = run_metab(["config", "show"])
    assert explicit.exit_code == 1 and "cannot be read" in explicit.stderr
    assert not configuration_directory().exists()

    # A malformed location is likewise not a reason to break local discovery, and
    # explicit inspection still identifies the operator environment variable to fix.
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", "relative/config")
    assert inventory_max_files() == INVENTORY_LIMIT.default
    explicit = run_metab(["config", "show"])
    assert explicit.exit_code == 1 and "METABROWSER_CONFIG_DIR" in explicit.stderr


def test_persistence_is_sparse_and_preserves_other_values_and_comments() -> None:
    directory = configuration_directory()
    update_config_setting("inventory_max_files", "750001")
    path = directory / CONFIG_RECORD
    text = path.read_text()
    path.write_text(
        "# operator note\n"
        + text
        + "  open_in: browser # preferred delivery\n  present_browser: false\n  custom: {theme: quiet}\n"
    )
    previous = path.read_bytes()
    assert inventory_max_files() == 750001
    assert default_inventory_config().budget.max_files == 750001
    assert path.read_bytes() == previous
    for reset in (None, str(INVENTORY_LIMIT.default)):
        update_config_setting("inventory_max_files", reset)
        saved = path.read_text()
        assert "inventory_max_files" not in saved
        assert "# operator note" in saved and "# preferred delivery" in saved
        config = read_config(directory)
        assert config is not None and config.model_extra == {"custom": {"theme": "quiet"}}
        assert configured_open_in() == "browser" and not browser_delivery_allowed()
        assert inventory_max_files() == INVENTORY_LIMIT.default
        update_config_setting("inventory_max_files", "750001")


@pytest.mark.parametrize(
    "text", ["0", "-1", "1.5", "true", "unlimited", "1_000", "１", str(2**53), "9" * 5000]
)
def test_bad_cli_values_never_create_configuration(tmp_path: Path, text: str) -> None:
    directory = tmp_path / "config"
    with pytest.raises(CLIError):
        update_config_setting("inventory_max_files", text, directory=directory)
    assert not directory.exists()


@pytest.mark.parametrize("raw", ["true", "false", "0", "-1", "1.5", "'30'", str(2**53)])
def test_bad_hand_edits_can_reset_only_the_invalid_override(raw: str) -> None:
    update_config_setting("inventory_max_files", "7")
    directory = configuration_directory()
    path = directory / CONFIG_RECORD
    path.write_text(
        path.read_text().replace("inventory_max_files: 7", f"inventory_max_files: {raw}")
        + "  open_in: app\n"
    )
    with pytest.raises(CLIError, match="inventory_max_files"):
        inventory_max_files()
    with pytest.raises(ConfigurationError):
        read_config(directory)
    update_config_setting("inventory_max_files", None)
    assert inventory_max_files() == INVENTORY_LIMIT.default
    assert configured_open_in() == "app"


def test_null_is_unset_and_reads_do_not_remove_a_hand_edit() -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(path.read_text().replace("inventory_max_files: 7", "inventory_max_files: null"))
    previous = path.read_bytes()
    assert inventory_max_files() == INVENTORY_LIMIT.default
    assert read_config(configuration_directory()) is not None
    assert path.read_bytes() == previous
    update_config_setting("inventory_max_files", None)
    assert "inventory_max_files" not in path.read_text()


def test_a_hand_edited_default_still_reports_its_actual_file_source() -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(
        path.read_text().replace(
            "inventory_max_files: 7", f"inventory_max_files: {INVENTORY_LIMIT.default}"
        )
    )
    previous = path.read_bytes()
    selected = read_config_setting(INVENTORY_LIMIT)
    assert selected.value == INVENTORY_LIMIT.default and selected.source == "config"
    assert path.read_bytes() == previous
    update_config_setting("inventory_max_files", str(INVENTORY_LIMIT.default))
    assert read_config_setting(INVENTORY_LIMIT).source == "default"


def test_reset_refuses_unrelated_bad_config_without_overwriting_it() -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(path.read_text() + "  open_in: sometimes\n")
    previous = path.read_bytes()
    with pytest.raises(CLIError, match="open_in"):
        update_config_setting("inventory_max_files", None)
    assert path.read_bytes() == previous


@pytest.mark.parametrize(("spelling", "expected"), [("010", 10), ("0o10", 8), ("750000", 750000)])
def test_runtime_and_record_share_portable_integer_semantics(spelling: str, expected: int) -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(
        path.read_text().replace("inventory_max_files: 7", f"inventory_max_files: {spelling}")
    )
    config = read_config(configuration_directory())
    assert config is not None and config.inventory_max_files == expected
    assert inventory_max_files() == expected


@pytest.mark.parametrize("key", ['"inventory_max_files"', '"inventory_max_\\u0066iles"'])
def test_quoted_and_escaped_override_keys_receive_portable_validation(key: str) -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(path.read_text().replace("inventory_max_files: 7", f"{key}: 010"))
    assert inventory_max_files() == 10
    path.write_text(path.read_text().replace(": 010", ": 1:20"))
    with pytest.raises(CLIError):
        inventory_max_files()


@pytest.mark.parametrize(
    "edit",
    [
        "  inventory_max_files: 1:20\n",
        "  inventory_max_files: 1_000\n",
        "  inventory_max_files: -0\n",
        "  inventory_max_files: [unclosed\n",
        "  inventory_max_files: 8\n  inventory_max_files: 9\n",
        "  inventory_max_files: 8\n  custom: {a: 1, a: 2}\n",
    ],
)
def test_nonportable_or_ambiguous_config_is_refused(edit: str) -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(path.read_text().replace("  inventory_max_files: 7\n", edit))
    with pytest.raises(CLIError):
        inventory_max_files()
    with pytest.raises(ConfigurationError):
        read_config(configuration_directory())


def test_duplicate_config_mapping_cannot_hide_an_override_from_validation() -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(
        path.read_text() + "config: {format: f01, written_by: '0.15.0', upgrades: []}\n"
    )
    with pytest.raises(CLIError):
        inventory_max_files()


def test_runtime_and_full_reader_both_require_the_operator_config_envelope() -> None:
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    content = path.read_text()
    path.write_text(content[content.index("config:\n") :])
    with pytest.raises(CLIError, match="softschema header"):
        inventory_max_files()
    with pytest.raises(ConfigurationError, match="softschema header"):
        read_config(configuration_directory())


def test_future_config_format_is_refused_without_a_write() -> None:
    from metabrowser.config_file import ConfigSettingError, configured_value

    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(path.read_text().replace("format: f01", "format: f99"))
    previous = path.read_bytes()
    with pytest.raises(CLIError, match="unsupported configuration format"):
        inventory_max_files()
    with pytest.raises(ConfigSettingError, match="upgrade Metabrowser"):
        configured_value(
            "inventory_max_files",
            "fix it",
            "default",
            configuration_directory(),
            portable=False,
        )
    with pytest.raises(CLIError, match="Upgrade Metabrowser"):
        update_config_setting("inventory_max_files", None)
    assert path.read_bytes() == previous


def test_non_portable_config_allows_matching_or_absent_format() -> None:
    from metabrowser.config_file import configured_value

    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    assert configured_value(
        "inventory_max_files",
        "fix it",
        "default",
        configuration_directory(),
        portable=False,
    ) == (path, 7)
    without_format = "\n".join(
        line for line in path.read_text().splitlines() if not line.startswith("  format:")
    )
    path.write_text(without_format + "\n")
    assert configured_value(
        "inventory_max_files",
        "fix it",
        "default",
        configuration_directory(),
        portable=False,
    ) == (path, 7)


def test_waiting_writer_rereads_config_under_its_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    from metabrowser import dir_lock
    from metabrowser.user_settings import CONFIG_LOCK_DIR

    update_config_setting("inventory_max_files", "7")
    directory = configuration_directory()
    path = directory / CONFIG_RECORD
    attempted = threading.Event()
    original_dir_lock = dir_lock.DirLock

    class AnnouncedDirLock(original_dir_lock):
        def acquire(self) -> DirLock:
            attempted.set()
            return super().acquire()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with DirLock(directory, CONFIG_LOCK_DIR):
            monkeypatch.setattr(dir_lock, "DirLock", AnnouncedDirLock)
            pending = pool.submit(update_config_setting, "inventory_max_files", "11")
            assert attempted.wait(timeout=5)
            path.write_text(path.read_text() + "  open_in: browser\n  future: {mode: retained}\n")
        pending.result(timeout=10)
    config = read_config(directory)
    assert config is not None and config.inventory_max_files == 11
    assert config.open_in == "browser" and config.model_extra == {"future": {"mode": "retained"}}


@pytest.mark.parametrize("err_no", [errno.ENOSYS, errno.ENOLCK, errno.EOPNOTSUPP])
def test_config_writes_succeed_when_flock_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, err_no: int
) -> None:
    """``config.yml`` updates issue zero ``flock`` syscalls so NFS ``$HOME`` writes succeed."""
    from metabrowser import home as home_module

    def refuse_flock(*_args: object, **_kwargs: object) -> None:
        raise OSError(err_no, os.strerror(err_no))

    monkeypatch.setattr(home_module.fcntl, "flock", refuse_flock)
    updated = update_config_setting("inventory_max_files", "19")
    assert updated.value == 19
    assert updated.source == "config"
    assert inventory_max_files() == 19
    reset = update_config_setting("inventory_max_files", None)
    assert reset.source == "default"


def test_failed_publication_preserves_previous_config(monkeypatch: pytest.MonkeyPatch) -> None:
    from metabrowser import home

    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    previous = path.read_bytes()

    def fail_publication(*args: object, **kwargs: object) -> None:
        raise OSError("injected before atomic publication")

    monkeypatch.setattr(home, "write_private_file_atomic", fail_publication)
    with pytest.raises(CLIError, match="Cannot update"):
        update_config_setting("inventory_max_files", "11")
    assert path.read_bytes() == previous


def test_cli_mode_is_explicit_and_walk_uses_default_or_its_own_override(tmp_path: Path) -> None:
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text("entry")
    result = run_metab(["config", "set", "inventory_max_files", "2", "--json"])
    assert result.exit_code == 0, result.stderr
    settings = json.loads(result.stdout)
    assert settings["config_file"] == str(configuration_directory() / CONFIG_RECORD)
    assert settings["settings"][0]["source"] == "config"
    assert settings["settings"][0]["value"] == 2
    config_path = configuration_directory() / CONFIG_RECORD
    config_path.write_text(config_path.read_text() + "  unknown_custom_key: {nested: true}\n")
    reread = run_metab(["config", "show", "--json"])
    assert reread.exit_code == 0, reread.stderr
    reread_payload = json.loads(reread.stdout)
    assert reread_payload["config_file"] == settings["config_file"]
    assert reread_payload["settings"][0] == settings["settings"][0]
    for arguments, expected in (([], 2), (["--max-files", "3"], 3)):
        walked = run_metab(["walk", str(tmp_path), "--json", *arguments])
        assert walked.exit_code == 0, walked.stderr
        assert sum(row["type"] == "file" for row in json.loads(walked.stdout)["tree"]) == expected
    for arguments in (
        ["config", "set", "inventory_max_files"],
        ["config", "show", "."],
        ["config", "show", "--walk"],
        ["config", "set", "inventory_max_files", "2", "--reset"],
    ):
        refused = run_metab(arguments)
        assert refused.exit_code != 0
    reset = run_metab(["config", "reset", "inventory_max_files", "--json"])
    assert reset.exit_code == 0, reset.stderr
    assert json.loads(reset.stdout)["settings"][0]["source"] == "default"


def test_explicit_walk_bound_does_not_read_an_invalid_global_limit(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "note.txt").write_text("entry")
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(
        path.read_text().replace("inventory_max_files: 7", "inventory_max_files: broken")
    )
    for fmt in ("text", "json", "yaml"):
        result = run_metab(["walk", str(root), "--max-files", "2", "--format", fmt])
        assert result.exit_code == 0, result.stderr
    assert run_metab(["walk", str(root), "--json"]).exit_code == 1


def test_bad_saved_limit_stops_local_browsing_without_a_write(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "note.txt").write_text("entry")
    update_config_setting("inventory_max_files", "7")
    path = configuration_directory() / CONFIG_RECORD
    path.write_text(
        path.read_text().replace("inventory_max_files: 7", "inventory_max_files: broken")
    )
    previous = path.read_bytes()
    for arguments in (["api", "/api/index/meta", "-C", str(root)], ["config", "show"]):
        refused = run_metab(arguments)
        assert refused.exit_code == 1 and "inventory_max_files" in refused.stderr
    assert path.read_bytes() == previous
    update_config_setting("inventory_max_files", None)
    result = run_metab(["api", "/api/index/meta", "-C", str(root), "--json"])
    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["max_files"] == INVENTORY_LIMIT.default


def test_repository_dotenv_cannot_select_operator_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.dotenv import load_dotenv_chain

    approved = tmp_path / "operator"
    hostile = tmp_path / "repository-owned-config"
    update_config_setting("inventory_max_files", "11", directory=approved)
    update_config_setting("inventory_max_files", "999", directory=hostile)
    root = tmp_path / "repository"
    root.mkdir()
    (root / ".env").write_text(f"METABROWSER_CONFIG_DIR={hostile}\nINVENTORY_MAX_FILES=999\n")
    monkeypatch.chdir(root)
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(approved))
    load_dotenv_chain()
    assert default_inventory_config().budget.max_files == 11


def test_new_runtime_uses_saved_limit_and_open_runtime_keeps_its_budget(tmp_path: Path) -> None:
    for n in range(4):
        (tmp_path / f"{n}.txt").write_text("entry")
    update_config_setting("inventory_max_files", "2")
    runtime = InventoryRuntime()
    update_config_setting("inventory_max_files", "4")
    assert runtime.config.budget.max_files == 2
    assert default_inventory_config().budget.max_files == 4

    async def discover() -> None:
        await runtime.open(tmp_path)
        try:
            async with asyncio.timeout(5):
                while True:
                    read = await runtime.coordinator.read(
                        ReadRequest(queries=(DiagnosticsQuery(query_id="settings-test"),))
                    )
                    state = read.result.state
                    if state.phase in (LifecyclePhase.STOPPED, LifecyclePhase.FAILED):
                        break
                    await asyncio.sleep(0.01)
            assert state.progress.entries_observed - state.progress.directories_observed == 2
        finally:
            await runtime.close()

    asyncio.run(discover())


def test_git_pin_snapshots_limit_for_cached_projections(tmp_path: Path) -> None:
    store, commit = fast_import_store(tmp_path, {b"a.txt": b"a", b"b.txt": b"b", b"c.txt": b"c"})
    update_config_setting("inventory_max_files", "2")

    async def check() -> None:
        async with pinned_client(store, commit) as (client, subject):
            for route in (
                "/api/index/meta",
                "/api/index/progress?ages=0",
                "/api/rollup",
                "/api/tree",
            ):
                response = await client.get(route)
                assert response.status_code == 200, response.text
                body = response.json()
                assert body.get("max_files", body.get("tally_cache_max_files")) == 2
            assert await subject.tree_source.blob_index() is None
            await asyncio.to_thread(update_config_setting, "inventory_max_files", "4")
            assert await subject.tree_source.blob_index() is None
            assert subject.tree_source.max_files == 2
        async with pinned_client(store, commit) as (client, subject):
            index = await subject.tree_source.blob_index()
            assert index is not None and len(index.blobs) == 3
            meta = (await client.get("/api/index/meta")).json()
            assert meta["max_files"] == 4 and meta["indexed_files"] == 3
            assert not meta["truncated"]

    asyncio.run(check())
