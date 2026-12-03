"""Independent read-only release checks; invoked only by the diagnostic workflow."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import tempfile
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

RELEASE = "0.16.0"
SOURCE = "86902f246ac4d6b2ca93155d17d38fd1f3d42bb6"
NOTES_SHA256 = "6cb4f589ed2d0ae113d308b9e4531a394a8032ce6b4a608e53b1478dfe7c02ed"
INSTALLER = "1.9.0"
INSTALLER_SRI = (
    "sha512-8p27fa6SnpDLrGIpqbhNIHg8+uukR2lg/0qDoKPk85pU3/zyXiU67tEjvXHLrzyb"
    "BefIAWpWZ2Oc+enlvSSVqg=="
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    source = Path(os.environ["SOURCE_ROOT"]).resolve()
    evidence = Path(os.environ["EVIDENCE_DIR"]).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {
        "release": RELEASE,
        "requested_source": SOURCE,
        "diagnostic_commit": os.environ["GITHUB_SHA"],
        "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "started": datetime.now(UTC).isoformat(),
        "checks": [],
    }
    checks: list[dict[str, object]] = []
    manifest["checks"] = checks

    def save(name: str, value: object) -> None:
        (evidence / name).write_text(json.dumps(value, indent=2) + "\n")

    def run(name: str, args: list[str], cwd: Path, env: dict[str, str] | None = None) -> str:
        result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True)
        (evidence / f"{name}.stdout").write_text(result.stdout)
        (evidence / f"{name}.stderr").write_text(result.stderr)
        checks.append({"name": name, "command": args, "cwd": str(cwd), "exit": result.returncode})
        print(f"{name}: exit {result.returncode}", flush=True)
        require(result.returncode == 0, f"{name} failed; see preserved stdout/stderr")
        return result.stdout

    def get(url: str) -> bytes:
        headers = {"User-Agent": "metabrowser-release-verification"}
        if urlparse(url).hostname == "api.github.com":
            headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
        with urlopen(Request(url, headers=headers), timeout=60) as response:
            require(urlparse(response.url).scheme == "https", "Non-HTTPS redirect")
            return response.read()

    def remote_json(name: str, url: str) -> dict[str, Any]:
        value = json.loads(get(url))
        save(name, value)
        return value

    try:
        for tool in ("uv", "node", "npm", "git"):
            run(f"tool-{tool}", [tool, "--version"], source)
        actual = run("source-head", ["git", "rev-parse", "HEAD"], source).strip()
        tag = run(
            "release-tag", ["git", "rev-parse", f"refs/tags/v{RELEASE}^{{commit}}"], source
        ).strip()
        require(actual == SOURCE == tag, "Approved source and published tag differ")
        manifest["actual_source"] = actual
        manifest["source_tree"] = run(
            "source-tree", ["git", "rev-parse", "HEAD^{tree}"], source
        ).strip()
        project = tomllib.loads((source / "pyproject.toml").read_text())["project"]
        repository = remote_json(
            "repository.json", "https://api.github.com/repos/jlevy/metabrowser"
        )
        require(repository["private"] is False, "Repository is not public")
        require(
            repository["license"]["spdx_id"].startswith("AGPL-3.0"), "Repository license mismatch"
        )
        release = remote_json(
            "release.json",
            f"https://api.github.com/repos/jlevy/metabrowser/releases/tags/v{RELEASE}",
        )
        require(not release["draft"] and not release["prerelease"], "Release is not final/public")
        require(release["tag_name"] == f"v{RELEASE}", "Release tag mismatch")
        require(release["target_commitish"] == SOURCE, "Release target differs from approval")
        notes_digest = hashlib.sha256(release["body"].encode()).hexdigest()
        require(notes_digest == NOTES_SHA256, "Published release notes differ from approval")
        manifest["release_notes_sha256"] = notes_digest
        require(
            "## CLI and core" in release["body"]
            and "## Plugin framework and built-in plugins" in release["body"],
            "Release notes missing reviewed sections",
        )
        require(
            f"/compare/v0.15.0...v{RELEASE}" in release["body"],
            "Release notes lack version comparison",
        )
        require(
            f"## {RELEASE}\n" in (source / "CHANGELOG.md").read_text(),
            "Release absent from approved changelog",
        )
        pypi = remote_json("pypi.json", f"https://pypi.org/pypi/metabrowser/{RELEASE}/json")
        info = pypi["info"]
        require(info["version"] == RELEASE, "PyPI version mismatch")
        require(
            info["license_expression"] == project["license"] == "AGPL-3.0-or-later",
            "PyPI license mismatch",
        )
        require(
            sorted(info["classifiers"]) == sorted(project["classifiers"]),
            "PyPI classifiers differ from source",
        )
        require(
            sorted(info["requires_python"].split(","))
            == sorted(project["requires-python"].split(",")),
            "PyPI Python range mismatch",
        )
        require(info["project_urls"] == project["urls"], "PyPI project links differ from source")
        require(
            info["description"].strip() == (source / "README.md").read_text().strip(),
            "PyPI README differs from approved source",
        )
        require(
            {f["packagetype"] for f in pypi["urls"]} == {"bdist_wheel", "sdist"},
            "PyPI lacks wheel or sdist",
        )
        files = []
        for entry in pypi["urls"]:
            require(not entry["yanked"], "Published file is yanked")
            require(Path(entry["filename"]).name == entry["filename"], "Invalid file name")
            require(
                urlparse(entry["url"]).hostname == "files.pythonhosted.org",
                "Unexpected PyPI file host",
            )
            data = get(entry["url"])
            digest = hashlib.sha256(data).hexdigest()
            require(
                digest == entry["digests"]["sha256"] and len(data) == entry["size"],
                "PyPI file digest or size mismatch",
            )
            (evidence / entry["filename"]).write_bytes(data)
            files.append({"filename": entry["filename"], "sha256": digest, "size": len(data)})
        manifest["pypi_files"] = files
        print("Published metadata, release notes and all file hashes: pass", flush=True)

        work = Path(tempfile.mkdtemp(prefix="postpublication-"))
        runtime = work / "runtime"
        runtime.mkdir()
        bound = datetime.now(UTC).strftime("%Y-%m-%dT23:59:59Z")
        cli = [
            "uv",
            "--config-file",
            str(source / "uv.toml"),
            "tool",
            "run",
            "--refresh-package",
            "metabrowser",
            "--exclude-newer-package",
            f"metabrowser={bound}",
        ]
        run("help-package", [*cli, f"metabrowser@{RELEASE}", "--help"], runtime)
        run("help-metab", [*cli, "--from", f"metabrowser=={RELEASE}", "metab", "--help"], runtime)
        run(
            "help-metabrowser",
            [*cli, "--from", f"metabrowser=={RELEASE}", "metabrowser", "--help"],
            runtime,
        )
        version = run(
            "version", [*cli, "--from", f"metabrowser=={RELEASE}", "metab", "--version"], runtime
        )
        require(version.strip() == f"metab {RELEASE}", "Installed CLI version mismatch")
        doctor = run(
            "doctor",
            [*cli, "--from", f"metabrowser=={RELEASE}", "metab", "--doctor", "--json"],
            runtime,
        )
        save("doctor.json", json.loads(doctor))

        registry = remote_json("skills-registry.json", "https://registry.npmjs.org/skills")
        package = registry["versions"][INSTALLER]
        published = datetime.fromisoformat(registry["time"][INSTALLER].replace("Z", "+00:00"))
        cutoff = datetime.now(UTC) - timedelta(days=14)
        require(published <= cutoff, "Skill installer has not cleared the cool-off")
        require(
            package["dist"]["integrity"] == INSTALLER_SRI,
            "Skill installer registry integrity changed",
        )
        require(
            urlparse(package["dist"]["tarball"]).hostname == "registry.npmjs.org",
            "Unexpected npm tarball host",
        )
        installer_data = get(package["dist"]["tarball"])
        integrity = "sha512-" + base64.b64encode(hashlib.sha512(installer_data).digest()).decode()
        require(integrity == INSTALLER_SRI, "Skill installer bytes do not match reviewed SRI")
        (evidence / "skills-1.9.0.tgz").write_bytes(installer_data)
        installer, exported, installed_project = (
            work / name for name in ("installer", "source", "project")
        )
        for directory in (installer, exported, installed_project):
            directory.mkdir()
        npm_env = {**os.environ, "NPM_CONFIG_BEFORE": cutoff.isoformat().replace("+00:00", "Z")}
        run(
            "skills-installer-install",
            ["npm", "--userconfig", str(source / ".npmrc"), "install", f"skills@{INSTALLER}"],
            installer,
            npm_env,
        )
        lock = json.loads((installer / "package-lock.json").read_text())
        require(
            lock["packages"]["node_modules/skills"]["integrity"] == INSTALLER_SRI,
            "Installed skill lock integrity mismatch",
        )
        installer_version = run(
            "skills-installer-version",
            [str(installer / "node_modules/.bin/skills"), "--version"],
            installer,
        )
        require(
            installer_version.strip() == INSTALLER, "Installed skill installer version mismatch"
        )
        save("skills-package-lock.json", lock)
        archive = work / "skill.tar"
        run(
            "skill-archive",
            ["git", "archive", "--format=tar", f"--output={archive}", SOURCE, "skills/metabrowser"],
            source,
        )
        run("skill-extract", ["tar", "-xf", str(archive), "-C", str(exported)], source)
        run("skill-project-init", ["git", "init", "-q"], installed_project)
        run(
            "skill-install",
            [
                str(installer / "node_modules/.bin/skills"),
                "add",
                str(exported / "skills/metabrowser"),
                "--skill",
                "metabrowser",
                "--agent",
                "codex",
                "--yes",
                "--copy",
            ],
            installed_project,
        )
        targets = list(installed_project.rglob("SKILL.md"))
        require(bool(targets), "No project-local skill installed")
        approved_skill = exported / "skills/metabrowser/SKILL.md"
        installed_paths = []
        for index, target in enumerate(targets):
            require(
                target.resolve().is_relative_to(installed_project.resolve()),
                "Installed skill escapes project",
            )
            require(not target.is_symlink(), "Expected copied skill")
            run(f"skill-cmp-{index}", ["cmp", str(approved_skill), str(target)], installed_project)
            text = target.read_text()
            require(
                "command -v metab" in text and "uvx metabrowser@latest <args>" in text,
                "Installed runner policy changed",
            )
            require(
                "The local command is faster and works offline" in text,
                "Local command preference missing",
            )
            installed_paths.append(str(target))
        manifest["skill"] = {
            "installer": INSTALLER,
            "integrity": integrity,
            "published": published.isoformat(),
            "cutoff": cutoff.isoformat(),
            "source": SOURCE,
            "installed_paths": installed_paths,
            "sha256": hashlib.sha256(approved_skill.read_bytes()).hexdigest(),
            "cmp": "pass",
            "runner_policy": "pass",
        }
        require(
            not run("source-final-status", ["git", "status", "--porcelain"], source).strip(),
            "Source changed during smoke checks",
        )
        manifest["result"] = "success"
    except Exception as error:
        manifest["result"] = "failure"
        manifest["error"] = str(error)
        raise
    finally:
        manifest["finished"] = datetime.now(UTC).isoformat()
        save("manifest.json", manifest)
        with (evidence / "SHA256SUMS").open("w") as stream:
            for path in sorted(evidence.iterdir()):
                if path.is_file() and path.name != "SHA256SUMS":
                    stream.write(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")


if __name__ == "__main__":
    main()
