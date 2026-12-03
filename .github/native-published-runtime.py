"""Source and installed-wheel evidence for the held native qualification workflow."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

RELEASE = "0.16.0"
RELEASE_SOURCE = "86902f246ac4d6b2ca93155d17d38fd1f3d42bb6"
WHEEL = "metabrowser-0.16.0-py3-none-any.whl"
WHEEL_SHA256 = "4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    source = Path(os.environ["SOURCE_ROOT"]).resolve()
    root = Path(os.environ["QUALIFICATION_ROOT"]).resolve()
    evidence = Path(os.environ["EVIDENCE_DIR"]).resolve()

    def save(name: str, value: object) -> None:
        (evidence / name).write_text(json.dumps(value, indent=2) + "\n")

    def run(name: str, args: list[str]) -> str:
        result = subprocess.run(args, cwd=root, text=True, capture_output=True, timeout=120)
        (evidence / f"{name}.stdout").write_text(result.stdout)
        (evidence / f"{name}.stderr").write_text(result.stderr)
        save(f"{name}.command.json", {"argv": args, "exit": result.returncode})
        require(result.returncode == 0, f"{name} failed: see retained command evidence")
        return result.stdout

    if sys.argv[1] == "download":
        head = run("native-source", ["git", "-C", str(source), "rev-parse", "HEAD"]).strip()
        require(head == os.environ["NATIVE_SOURCE"], "Wrong native source checkout")
        tag = run(
            "published-tag", ["git", "-C", str(source), "rev-parse", "v0.16.0^{commit}"]
        ).strip()
        require(tag == RELEASE_SOURCE, "Published CLI tag moved")
        config = run(
            "release-uv-config", ["git", "-C", str(source), "show", f"{RELEASE_SOURCE}:uv.toml"]
        )
        (root / "release-uv.toml").write_text(config)
        # Supply the candidate's actual minimum/version metadata without building or
        # signing an app. Both raw Doctor and the native reader see this same fixture.
        contents = Path(os.environ["METABROWSER_DOCTOR_APP"]) / "Contents"
        contents.mkdir(parents=True)
        shutil.copyfile(source / "apps/macos/Resources/Info.plist", contents / "Info.plist")
        with urlopen(f"https://pypi.org/pypi/metabrowser/{RELEASE}/json", timeout=60) as response:
            metadata = json.load(response)
        save("pypi.json", metadata)
        wheel = [item for item in metadata["urls"] if item["filename"] == WHEEL]
        require(len(wheel) == 1, "Published wheel missing or ambiguous")
        entry = wheel[0]
        require(entry["digests"]["sha256"] == WHEEL_SHA256, "PyPI wheel digest changed")
        location = urlparse(entry["url"])
        require(
            location.scheme == "https" and location.hostname == "files.pythonhosted.org",
            "Unexpected PyPI artifact origin",
        )
        with urlopen(entry["url"], timeout=60) as response:
            data = response.read()
        require(hashlib.sha256(data).hexdigest() == WHEEL_SHA256, "Wheel download digest mismatch")
        (evidence / WHEEL).write_bytes(data)
        save(
            "source-attestation.json",
            {
                "native_source": head,
                "release_source": tag,
                "release": RELEASE,
                "wheel_sha256": WHEEL_SHA256,
                "diagnostic_commit": os.environ["GITHUB_SHA"],
                "run_id": os.environ["GITHUB_RUN_ID"],
                "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            },
        )
    elif sys.argv[1] == "inspect":
        import softschema

        import metabrowser

        require(importlib.metadata.version("metabrowser") == RELEASE, "Wrong installed CLI")
        require(importlib.metadata.version("ruamel.yaml.clib") == "0.2.15", "Wrong accelerator")
        require(softschema.yaml_parser_mode() == "c-first", "YAML accelerator is not active")
        require(
            Path(metabrowser.__file__).is_relative_to(root), "CLI imported outside private runtime"
        )
        distribution = importlib.metadata.distribution("metabrowser")
        direct = json.loads(distribution.read_text("direct_url.json") or "null")
        save("installed-wheel-receipt.json", direct)
        # uv records a local archive's URL without hashes in archive_info. The
        # download phase checked the bytes against the published and approved digest.
        require(
            direct["url"] == (evidence / WHEEL).as_uri(),
            "Installed wheel receipt differs from verified artifact",
        )
        save(
            "installed-runtime.json",
            {
                "python": sys.version,
                "executable": sys.executable,
                "module": metabrowser.__file__,
                "metabrowser": RELEASE,
                "softschema": importlib.metadata.version("softschema"),
                "clib": importlib.metadata.version("ruamel.yaml.clib"),
                "yaml_parser": softschema.yaml_parser_mode(),
                "direct_url": direct,
            },
        )
        metab = os.environ["METABROWSER_SHELL_TEST_METAB"]
        require(run("version", [metab, "--version"]).strip() == "metab 0.16.0", "Wrong launcher")
        # Only the candidate's pure contract projector is imported, after the installed
        # runtime is identified; the CLI subprocesses never import source-checkout code.
        sys.path.insert(0, str(source))
        from devtools import app_contract

        contract = app_contract.load()
        for name in ("doctor", "plugins"):
            surface = contract.surface(name)
            require(surface is not None, f"Candidate omits the {name} contract")
            assert surface is not None
            answer = json.loads(run(name, [metab, *surface.argv]))
            save(f"{name}-consumed-contract.json", app_contract.project(answer, surface.json))
            if name == "doctor":
                require(
                    answer["ok"] and not answer["problems"], "Doctor reported blocking problems"
                )
            else:
                require(not answer["errors"] and bool(answer["plugins"]), "Plugin discovery failed")
    else:
        raise RuntimeError("Expected download or inspect")


if __name__ == "__main__":
    main()
