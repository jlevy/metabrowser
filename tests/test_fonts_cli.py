"""CLI tests for `metab font`, `metab doctor` fonts check, and `metab cache clean --fonts`."""

from __future__ import annotations

import hashlib
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path

import pytest

from metabrowser.cli.app import run_cli
from metabrowser.cli.core.context import CommandContext
from metabrowser.cli.core.output import OutputManager
from metabrowser.cli.doctor import fonts_check
from metabrowser.cli.fonts import export_fontsets
from metabrowser.errors import CLIError
from metabrowser.fonts import (
    BUILTIN_FONTSET_IDS,
    DEFAULT_FONTSET_ID,
    FONTSET_CONTRACT_ID,
    WOFF2_MAGIC,
    Fontset,
    FontsetEntry,
    FontsetManifest,
    FontsetRegistry,
    ResolvedFontFace,
    compile_fontset_schema,
    fontset_schema_sha256,
    load_builtin_fontset,
    load_builtin_fontset_text,
)
from metabrowser.fonts.cache import (
    _dump_manifest_yaml,
    installed_fontset_path,
    manifest_path,
    remove_fontset,
    write_font_cache_file,
)
from metabrowser.home import CACHEDIR_TAG_CONTENT, CACHEDIR_TAG_PATH


@dataclass(frozen=True)
class _CliResult:
    exit_code: int
    stdout: str
    stderr: str


def _run_metab(args: list[str], *, env: dict[str, str]) -> _CliResult:
    saved: dict[str, str | None] = {}
    for key, value in env.items():
        saved[key] = os.environ.get(key)
        os.environ[key] = value
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    exit_code = 0
    try:
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            try:
                run_cli(args, prog_name="metab")
            except SystemExit as exc:
                exit_code = exc.code if isinstance(exc.code, int) else 1
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
    return _CliResult(
        exit_code=exit_code, stdout=stdout_buf.getvalue(), stderr=stderr_buf.getvalue()
    )


def _seed_cached_builtin(cache_root: Path, fontset_id: str) -> None:
    fs = load_builtin_fontset(fontset_id)
    raw = WOFF2_MAGIC + f"seed-{fontset_id}".encode()
    digest = hashlib.sha256(raw).hexdigest()
    write_font_cache_file(cache_root, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
    write_font_cache_file(cache_root, f"fonts/blobs/{digest}.woff2", raw)
    manifest = FontsetManifest(
        fontset_id=fontset_id,
        sources_digest=fs.sources_digest(),
        pulled_at="2026-12-28T00:00:00Z",
        faces=[
            ResolvedFontFace(
                role="sans",
                weight="400",
                style="normal",
                sha256=digest,
                size_bytes=len(raw),
                source_url="https://fonts.gstatic.com/seed.woff2",
            )
        ],
    )
    write_font_cache_file(
        cache_root,
        f"fonts/manifests/{fontset_id}.yml",
        _dump_manifest_yaml(manifest).encode("utf-8"),
    )


def _storage_env(tmp_path: Path) -> dict[str, str]:
    cache_dir = tmp_path / "cache"
    config_dir = tmp_path / "config"
    state_dir = tmp_path / "state"
    for path in (cache_dir, config_dir, state_dir):
        path.mkdir(mode=0o700, exist_ok=True)
    return {
        "METABROWSER_CACHE_DIR": str(cache_dir),
        "METABROWSER_CONFIG_DIR": str(config_dir),
        "METABROWSER_STATE_DIR": str(state_dir),
    }


def test_font_list_show_and_validate_cli(tmp_path: Path) -> None:
    env = _storage_env(tmp_path)

    listed = _run_metab(["font", "list", "--json"], env=env)
    assert listed.exit_code == 0, listed.stderr
    payload = json.loads(listed.stdout)
    assert payload["default"] == "public"
    ids = [item["id"] for item in payload["fontsets"]]
    assert ids == ["kpress", "public", "hanken", "hyperlegible", "noto", "plex", "system"]
    statuses = {item["id"]: item["status"] for item in payload["fontsets"]}
    assert statuses == {
        "kpress": "not_cached",
        "public": "not_cached",
        "hanken": "not_cached",
        "hyperlegible": "not_cached",
        "noto": "not_cached",
        "plex": "not_cached",
        "system": "system",
    }
    summaries = {item["id"]: item["roleSummary"] for item in payload["fontsets"]}
    assert (
        summaries["hyperlegible"]["sans"] == "Atkinson Hyperlegible Next (0–9: Radio Canada 96.8%)"
    )
    assert summaries["hyperlegible"]["serif"] == "Gelasio (97.6%)"
    assert summaries["hyperlegible"]["mono"] == "Google Sans Code (93.3%; ss01; w390)"
    assert summaries["plex"] == {
        "sans": "IBM Plex Sans",
        "serif": "IBM Plex Serif",
        "mono": "IBM Plex Mono",
    }

    shown = _run_metab(["font", "show", "noto"], env=env)
    assert shown.exit_code == 0, shown.stderr
    assert "Google Sans Code" in shown.stdout
    assert '"ss01" 1' in shown.stdout

    shown_hyper = _run_metab(["font", "show", "hyperlegible"], env=env)
    assert shown_hyper.exit_code == 0, shown_hyper.stderr
    assert "Atkinson Hyperlegible Next" in shown_hyper.stdout
    assert "Radio Canada [U+0030-0039, 96.8%]" in shown_hyper.stdout

    shown_public = _run_metab(["font", "show", "public"], env=env)
    assert shown_public.exit_code == 0, shown_public.stderr
    assert "Public Sans" in shown_public.stdout
    assert "Arimo [U+0030-0039, 105.1%]" in shown_public.stdout

    valid_builtin = _run_metab(["font", "validate", "kpress", "--json"], env=env)
    assert valid_builtin.exit_code == 0
    assert json.loads(valid_builtin.stdout)["valid"] is True

    bad_file = tmp_path / "bad.fontset.yml"
    bad_file.write_text("id: Bad_ID\ndelivery: cached\n", encoding="utf-8")
    invalid = _run_metab(["font", "validate", str(bad_file), "--json"], env=env)
    assert invalid.exit_code == 1
    assert json.loads(invalid.stdout)["valid"] is False


def test_doctor_fonts_check_states_and_offline_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _storage_env(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    cache_dir = Path(env["METABROWSER_CACHE_DIR"])

    # Uncached fresh cache -> ok (offline-safe, zero noisy warnings before first pull).
    uncached = fonts_check()
    assert uncached.id == "fonts"
    assert uncached.state == "ok"
    assert uncached.remedy is None

    # Seed kpress + hyperlegible + noto + public + hanken + plex -> ok!
    _seed_cached_builtin(cache_dir, "kpress")
    _seed_cached_builtin(cache_dir, "hyperlegible")
    _seed_cached_builtin(cache_dir, "noto")
    _seed_cached_builtin(cache_dir, "public")
    _seed_cached_builtin(cache_dir, "hanken")
    _seed_cached_builtin(cache_dir, "plex")
    healthy = fonts_check()
    assert healthy.state == "ok"
    assert healthy.remedy is None
    assert "kpress, public, hanken, hyperlegible, noto, plex" in healthy.summary

    # Edited URL without re-pull -> warning with pull remedy!
    stale_yaml = load_builtin_fontset("noto").model_copy(deep=True)
    stale_yaml.roles.mono.subsets = ["latin", "latin-ext"]
    inst_noto = installed_fontset_path(cache_dir, "noto")
    inst_noto.parent.mkdir(parents=True, exist_ok=True)
    import yaml

    inst_noto.write_text(
        yaml.safe_dump(stale_yaml.model_dump(mode="json", exclude_none=True), sort_keys=False),
        encoding="utf-8",
    )
    stale_check = fonts_check()
    assert stale_check.state == "warning"
    assert stale_check.remedy is not None
    assert stale_check.remedy.command == "metab font pull --all"

    # Invalid edited YAML -> warning pointing to validate, never problem!
    inst_noto.write_text("not: valid: fontset\n", encoding="utf-8")
    warned = fonts_check()
    assert warned.state == "warning"
    assert "noto" in warned.summary


def test_install_capacity_keeps_existing_sets_visible_and_remove_recovers_an_overfull_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.fonts import cache

    monkeypatch.setattr(cache, "MAX_FONTSET_FILES", 1)
    env = _storage_env(tmp_path)
    root = Path(env["METABROWSER_CACHE_DIR"])
    paths = [tmp_path / f"{name}.fontset.yml" for name in ("first", "second")]
    for name, path in zip(("first", "second"), paths, strict=True):
        path.write_text(load_builtin_fontset_text("system").replace("id: system", f"id: {name}"))
    first, second = paths
    for _ in range(2):
        result = _run_metab(["font", "pull", str(first), "--json"], env=env)
        assert result.exit_code == 0, result.stderr
    rejected = _run_metab(["font", "pull", str(second), "--json"], env=env)
    assert rejected.exit_code == 1
    failure = json.loads(rejected.stdout)
    assert not failure["results"]
    error = failure["errors"][0]["error"]
    assert "fonts/installed" in error and "metab font remove" in error
    assert not installed_fontset_path(root, "second").exists()
    assert installed_fontset_path(root, "first").read_bytes() == first.read_bytes()
    assert _run_metab(["font", "show", "first"], env=env).exit_code == 0

    # An older writer or a manual copy can already have exceeded the limit.
    # Removal by exact ID must still work without a full registry listing.
    write_font_cache_file(root, "fonts/installed/second.fontset.yml", second.read_bytes())
    removed = _run_metab(["font", "remove", "second", "--json"], env=env)
    assert removed.exit_code == 0, removed.stderr
    assert json.loads(removed.stdout)["removed_installed"]
    assert _run_metab(["font", "show", "first"], env=env).exit_code == 0


def test_pulling_an_installed_path_keeps_the_editable_file(tmp_path: Path) -> None:
    env = _storage_env(tmp_path)
    root = Path(env["METABROWSER_CACHE_DIR"])
    _seed_cached_builtin(root, "public")
    raw = (load_builtin_fontset_text("public") + "# edit\n").encode()
    installed = write_font_cache_file(root, "fonts/installed/public.fontset.yaml", raw)
    original = installed.stat()
    result = _run_metab(["font", "pull", str(installed), "--json"], env=env)
    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)["results"][0]["installed_path"] == str(installed)
    assert os.path.samestat(original, installed.stat())
    assert installed.read_bytes() == raw
    assert not installed_fontset_path(root, "public").exists()


@pytest.mark.parametrize("victim", ["custom", "public"])
def test_bulk_pull_skips_a_definition_removed_during_an_earlier_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, victim: str
) -> None:
    import yaml

    env = _storage_env(tmp_path)
    root = Path(env["METABROWSER_CACHE_DIR"])
    for name in BUILTIN_FONTSET_IDS:
        if name not in {"system", "kpress", victim}:
            _seed_cached_builtin(root, name)
    for name in ("kpress", victim):
        doc = yaml.safe_load(load_builtin_fontset_text("system"))
        doc.update(id=name, delivery="cached")
        doc["roles"]["sans"]["faces"] = [{"url": f"https://fonts.gstatic.com/{name}.woff2"}]
        write_font_cache_file(
            root, f"fonts/installed/{name}.fontset.yml", yaml.safe_dump(doc).encode()
        )

    fetched: list[str] = []

    def fetch(url: str, _limit: int, **_kwargs: object) -> bytes:
        fetched.append(url)
        if len(fetched) == 1:
            # --all has already selected both entries, but only the first is locked.
            assert remove_fontset(victim, cache_root=root).removed_installed
        return WOFF2_MAGIC + b"first"

    monkeypatch.setattr("metabrowser.fonts.downloader._default_fetch_bytes", fetch)
    result = _run_metab(["font", "pull", "--all", "--json"], env=env)
    assert fetched == ["https://fonts.gstatic.com/kpress.woff2"]
    assert result.exit_code == 1
    (failure,) = json.loads(result.stdout)["errors"]
    assert failure["id"] == victim and "removed" in failure["error"]
    assert not installed_fontset_path(root, victim).exists()
    assert not manifest_path(root, victim).exists()


def test_font_warmup_selects_only_unedited_builtins(tmp_path: Path) -> None:
    env = {**_storage_env(tmp_path), "METABROWSER_OFFLINE": "1"}
    root = Path(env["METABROWSER_CACHE_DIR"])
    for name in BUILTIN_FONTSET_IDS:
        if name != "system":
            _seed_cached_builtin(root, name)
    stock = load_builtin_fontset_text("public")
    overrides = {
        "public": stock.replace("sans_medium: 550", "sans_medium: 605").encode(),
        "noto": b"broken: [",
        "custom": stock.replace("id: public", "id: custom").encode(),
    }
    for name, raw in overrides.items():
        write_font_cache_file(root, f"fonts/installed/{name}.fontset.yml", raw)

    warmup = _run_metab(["font", "pull", "--all", "--builtins-only", "--json"], env=env)
    assert warmup.exit_code == 0, warmup.stderr
    assert {item["id"] for item in json.loads(warmup.stdout)["results"]} == (
        set(BUILTIN_FONTSET_IDS) - {"system"} - overrides.keys()
    )
    manual = _run_metab(["font", "pull", "--all", "--json"], env=env)
    assert manual.exit_code == 1
    data = json.loads(manual.stdout)
    assert {item["id"] for item in data["errors"]} == {"noto", "custom"}
    assert "public" in {item["id"] for item in data["results"]}
    for flags in (["--all", "--reset"], ["public"]):
        refused = _run_metab(["font", "pull", *flags, "--builtins-only"], env=env)
        assert refused.exit_code != 0
    for name, raw in overrides.items():
        assert installed_fontset_path(root, name).read_bytes() == raw


@pytest.mark.parametrize("selector", ["--fonts", "--all"])
def test_font_remove_and_cache_clean_fonts_cli(tmp_path: Path, selector: str) -> None:
    env = _storage_env(tmp_path)
    cache_dir = Path(env["METABROWSER_CACHE_DIR"])
    _seed_cached_builtin(cache_dir, "kpress")
    _seed_cached_builtin(cache_dir, "noto")

    # `metab cache list` reports Fonts area size and classifies a fonts-only root as current (not legacy).
    cache_list = _run_metab(["cache", "list", "--json"], env=env)
    assert cache_list.exit_code == 0, cache_list.stderr
    inv = json.loads(cache_list.stdout)
    assert inv["fonts"]["apparent_bytes"] > 0
    assert inv["admission"] == "current"

    # `metab font remove noto` sweeps noto's manifest and blob while keeping kpress cached.
    removed = _run_metab(["font", "remove", "noto", "--json"], env=env)
    assert removed.exit_code == 0, removed.stderr
    rem_data = json.loads(removed.stdout)
    assert rem_data["removed_manifest"] is True
    assert len(rem_data["swept_blobs"]) == 1

    # Only the downloaded binaries can be regenerated. Keep edit provenance, all
    # installed variants (even malformed files), and lock identities across cleanup.
    stock = load_builtin_fontset_text("kpress")
    custom = load_builtin_fontset_text("system").replace("id: system", "id: local")
    contents = {
        "kpress.fontset.yml": (stock + "# local customization\n").encode(),
        "local.fontset.yaml": custom.encode(),
        "broken.fontset.json": b"{",
    }
    for name, raw in contents.items():
        write_font_cache_file(cache_dir, f"fonts/installed/{name}", raw)
    lock = cache_dir / "fonts/locks/_store.lock"
    lock_inode = lock.stat().st_ino
    manifest = manifest_path(cache_dir, "kpress")
    original = manifest.read_bytes()
    (blob,) = (cache_dir / "fonts/blobs").glob("*.woff2")
    preview = _run_metab(["cache", "clean", selector, "--json"], env=env)
    assert preview.exit_code == 0, preview.stderr
    prev_data = json.loads(preview.stdout)
    assert prev_data["status"] == "preview"
    assert [item["path"] for item in prev_data["selected"]] == ["fonts/blobs"]
    assert prev_data["selected"][0]["apparent_bytes"] == blob.stat().st_size
    assert any("font" in message.lower() for message in prev_data["consequences"])

    applied = _run_metab(["cache", "clean", selector, "--apply", "--json"], env=env)
    assert applied.exit_code == 0, applied.stderr
    app_data = json.loads(applied.stdout)
    assert app_data["status"] == "applied"
    assert not blob.exists()
    assert manifest.read_bytes() == original
    assert lock.stat().st_ino == lock_inode
    for name, raw in contents.items():
        assert (cache_dir / "fonts/installed" / name).read_bytes() == raw
    again = _run_metab(["cache", "clean", selector, "--apply", "--json"], env=env)
    assert again.exit_code == 0, again.stderr
    assert json.loads(again.stdout)["selected"] == []
    removed_local = _run_metab(["font", "remove", "local", "--json"], env=env)
    assert removed_local.exit_code == 0, removed_local.stderr
    assert json.loads(removed_local.stdout)["removed_installed"]


def test_retry_font_cleanup_preserves_previously_detached_edits(tmp_path: Path) -> None:
    env = _storage_env(tmp_path)
    root = Path(env["METABROWSER_CACHE_DIR"])
    _seed_cached_builtin(root, "kpress")
    edit = write_font_cache_file(
        root, "cleanup/area.fonts.0123456789abcdef/installed/local.fontset.yml", b"recover me"
    )
    pending = root / "cleanup/fonts.blobs"
    (root / "fonts/blobs").rename(pending)
    retry = _run_metab(["cache", "clean", "--all", "--apply", "--json"], env=env)
    assert retry.exit_code == 0, retry.stderr
    assert not pending.exists()
    assert edit.read_bytes() == b"recover me"
    assert any("area.fonts." in line for line in json.loads(retry.stdout)["diagnostics"])


def test_font_cleanup_refuses_unrecognized_files_in_binary_store(tmp_path: Path) -> None:
    env = _storage_env(tmp_path)
    root = Path(env["METABROWSER_CACHE_DIR"])
    _seed_cached_builtin(root, "public")
    unknown = write_font_cache_file(root, "fonts/blobs/notes.txt", b"keep me")
    refused = _run_metab(["cache", "clean", "--fonts", "--apply", "--json"], env=env)
    assert refused.exit_code != 0
    assert unknown.read_bytes() == b"keep me"
    assert list(unknown.parent.glob("*.woff2"))


def test_font_validate_checks_id_mismatch_non_utf8_and_offline_pull_refusal(
    tmp_path: Path,
) -> None:
    env = _storage_env(tmp_path)
    cache_dir = Path(env["METABROWSER_CACHE_DIR"])

    # Installed override whose YAML declares a different id must fail `metab font validate noto`.
    mismatched = load_builtin_fontset("system").model_copy(deep=True)
    mismatched.id = "other-id"
    import yaml

    write_font_cache_file(
        cache_dir,
        "fonts/installed/noto.fontset.yml",
        yaml.safe_dump(mismatched.model_dump(mode="json", exclude_none=True)).encode("utf-8"),
    )
    bad_id = _run_metab(["font", "validate", "noto", "--json"], env=env)
    assert bad_id.exit_code == 1
    bad_payload = json.loads(bad_id.stdout)
    assert bad_payload["valid"] is False
    assert any("other-id" in err for err in bad_payload["errors"])

    # Non-UTF-8 binary file returns valid=False cleanly without crashing with UnicodeDecodeError.
    write_font_cache_file(cache_dir, "fonts/installed/noto.fontset.yml", b"\xff\xfe\x00\x01")
    bad_utf8 = _run_metab(["font", "validate", "noto", "--json"], env=env)
    assert bad_utf8.exit_code == 1
    assert json.loads(bad_utf8.stdout)["valid"] is False

    # METABROWSER_OFFLINE=1 refuses uncached font downloads without network traffic.
    offline_env = {**env, "METABROWSER_OFFLINE": "1"}
    offline_pull = _run_metab(["font", "pull", "kpress", "--json"], env=offline_env)
    assert offline_pull.exit_code == 1
    offline_data = json.loads(offline_pull.stdout)
    assert any("offline" in item["error"].lower() for item in offline_data["errors"])


def test_offline_cli_does_not_fetch_after_cache_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = {**_storage_env(tmp_path), "METABROWSER_OFFLINE": "1"}
    root = Path(env["METABROWSER_CACHE_DIR"])
    _seed_cached_builtin(root, "noto")
    get = FontsetRegistry.get

    def evict(registry: FontsetRegistry, fontset_id: str) -> FontsetEntry | None:
        entry = get(registry, fontset_id)
        assert entry is not None and entry.status == "cached"
        for path in (root / "fonts/blobs").glob("*.woff2"):
            path.unlink()
        return entry

    def forbidden(*_args: object, **_kwargs: object) -> bytes:
        pytest.fail("attempted a network request after cache eviction")

    monkeypatch.setattr(FontsetRegistry, "get", evict)
    monkeypatch.setattr("metabrowser.fonts.downloader._default_fetch_bytes", forbidden)
    pull = _run_metab(["font", "pull", "noto", "--json"], env=env)
    assert pull.exit_code == 1
    assert "offline" in json.loads(pull.stdout)["errors"][0]["error"].lower()


def test_font_export_cli_is_deterministic_and_validates_all_builtins(tmp_path: Path) -> None:
    env = _storage_env(tmp_path)

    exported_flag = _run_metab(["font", "export", "--format", "json"], env=env)
    assert exported_flag.exit_code == 0, exported_flag.stderr

    exported_default = _run_metab(["font", "export"], env=env)
    assert exported_default.exit_code == 0, exported_default.stderr
    assert exported_default.stdout == exported_flag.stdout

    exported_short = _run_metab(["font", "export", "--json"], env=env)
    assert exported_short.exit_code == 0, exported_short.stderr
    assert exported_short.stdout == exported_flag.stdout

    payload = json.loads(exported_flag.stdout)
    assert payload["contract"] == FONTSET_CONTRACT_ID
    assert payload["default"] == DEFAULT_FONTSET_ID
    assert payload["schema_sha256"] == fontset_schema_sha256()
    assert len(payload["schema_sha256"]) == 64
    assert payload["builtin_order"] == list(BUILTIN_FONTSET_IDS)

    items = payload["fontsets"]
    assert [item["id"] for item in items] == list(BUILTIN_FONTSET_IDS)
    for item in items:
        model = Fontset.model_validate(item["fontset"])
        expected = load_builtin_fontset(item["id"])
        assert model.id == expected.id
        assert item["sources_digest"] == expected.sources_digest()
        assert len(item["packaged_sha256"]) == 64

    # Explicit YAML export is supported; explicit `--format text` is refused cleanly.
    exported_yaml = _run_metab(["font", "export", "--format", "yaml"], env=env)
    assert exported_yaml.exit_code == 0, exported_yaml.stderr
    import yaml

    assert yaml.safe_load(exported_yaml.stdout) == payload

    rejected_text = _run_metab(["font", "export", "--format", "text"], env=env)
    assert rejected_text.exit_code != 0

    # Schema digest is derived directly from the runtime Fontset model (not a stale file field).
    assert payload["schema_sha256"] == compile_fontset_schema(check_only=True).schema_sha256

    # Python handler rejects explicit text output and defaults to JSON when called directly.
    with pytest.raises(CLIError, match="structured output format"):
        export_fontsets(output=OutputManager(CommandContext(output_format="text")))
    direct_buf = io.StringIO()
    with redirect_stdout(direct_buf):
        export_fontsets()
    assert json.loads(direct_buf.getvalue()) == payload
