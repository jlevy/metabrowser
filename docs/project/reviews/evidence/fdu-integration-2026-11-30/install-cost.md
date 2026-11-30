# Installation Cost of fdu as Metabrowser’s Inventory Backend

Measured 2026-11-30. (Saved by the orchestrator from the measuring agent’s hand-back.)
**Before** is `main` at `32575b573` (the `v0.15.0` release; its built wheel and sdist
match PyPI’s 0.15.0 sizes exactly).
**After** is `claude/cool-edison-avg57h-4g-fdu-provider` at `663fe42b9`, which adds
`fdu = ["fdu==0.6.0; platform_python_implementation == 'CPython'"]` and `uv.toml`
`no-build-package = ["fdu"]`; its dependency set is otherwise identical to main’s.

Environment: Linux x86_64 (glibc), CPython 3.14.6 with the GIL (`--python 3.14+gil`), uv
0.11.32; `UV_EXCLUDE_NEWER=2026-11-30T00:00:00Z`, `UV_NO_CONFIG=1`, empty `UV_CACHE_DIR`
for every cold install; 4 CPUs at load average 12–20. Sizes are exact; times are noisy
(medians and minima; a difference counts only when larger than the spread).
MB = 10^6 bytes, MiB = 2^20.

## Main Table

`metabrowser` (main) against `metabrowser[fdu]` (4g), Linux x86_64.

| Metric | Before | After | Delta | Source |
| --- | ---: | ---: | ---: | --- |
| Metabrowser wheel, download / unpacked | 5.61 / 18.75 MB | 5.68 / 19.01 MB | +0.07 / +0.26 MB | `evidence/mb-wheel-compare.json` |
| … of which the fdu adapter | – | 0.026 / 0.104 MB |  | same |
| Metabrowser sdist | 17.16 MB | 17.40 MB | +0.24 MB | `dist/` |
| Packages installed | 46 | 47 | +1 (`fdu`, no Python deps) | `evidence/installs/*.json` |
| Download, whole install | 19.74 MB | 22.29 MB | +2.55 MB (+13%); fdu wheel 2.48 MB | same |
| Installed site-packages | 58.50 MB | 64.30 MB | +5.81 MB (+10%); fdu 5.55 MB | same |
| Site-packages after first run (bytecode) | 63.66 MB | 69.61 MB | +5.95 MB | same |
| Native code (`.so`) | 20.72 MB | 26.00 MB | +5.28 MB (+25%): `fdu/_native.abi3.so` | same |
| uv cache after cold install | 67.70 MB | 73.52 MB | +5.82 MB | same |
| Cold install, median of 3 (min) | 1.52 s (1.47) | 2.03 s (1.75) | ~+0.3–0.5 s; spread ±0.5 s | same |
| Warm install, median of 3 | 0.32 s | 0.30 s | none measurable | same |
| `metab --version`, warm, median (min) of 25 | 0.83 s (0.56) | 0.89 s (0.52) | none measurable | `evidence/startup-ab.json` |
| Import self time of `--version`, median (min) | 664 ms (456) | 736 ms (477) | none measurable | same |
| fdu modules imported by `--version` or a Python-provider request | – | none | 0 | same (`-X importtime`) |
| Startup peak RSS, `metab --version` | 53.6 MiB | 54.1 MiB | +0.5 MiB (4g’s own code) | same |
| Peak RSS, `--api /api/tree?depth=1`, Python provider | 73.3 MiB | 73.8 MiB | +0.5 MiB (4g’s code) | same |
| Peak RSS, same request, `--inventory-provider fdu` | – | 85.9 MiB | +12.1 MiB over Python | same |
| Import time fdu adds when selected | – | min 105 ms, median 232 ms | only when selected | `evidence/fdu-import-in-metab.txt` |

With the YAML accelerator the deltas are the same (+1 package, +2.55 MB download, +5.81
MB installed, 61.22 → 67.03 MB, +5.28 MB native).
A plain install of the 4g wheel adds no package: +0.07 MB download, +0.26 MB installed,
all Metabrowser’s own provider-neutral code.

### Inside fdu’s Wheel

13 files: the extension module, five Python modules, a stub, `py.typed`, dist-info with
its SBOM. There is no separate CLI binary: the console script `fdu = fdu:_main` calls
the CLI compiled into the same extension.
`uv tool install` puts only `metab` and `metabrowser` on `PATH`; `fdu` lands only in the
tool venv’s `bin/`.

| fdu 0.6.0 artifact | Download | Unpacked | Native module | SBOM components |
| --- | ---: | ---: | ---: | ---: |
| macOS arm64 (`macosx_11_0_arm64`) | 2.18 MB | 4.43 MB | 4.17 MB | 46 |
| macOS x86_64 (`macosx_11_0_x86_64`) | 2.34 MB | 5.04 MB | 4.78 MB | 46 |
| Linux aarch64 (`manylinux2014`) | 2.30 MB | 4.67 MB | 4.40 MB | 49 |
| Linux x86_64 (`manylinux2014`) | 2.48 MB | 5.55 MB | 5.28 MB | 49 |
| Windows x86_64 (`win_amd64`) | 2.54 MB | 6.29 MB | 6.02 MB (`.pyd`) | 50 |
| sdist | 1.47 MB | 6.32 MB | – | 82 packages in `Cargo.lock` |

Sources: `evidence/pypi-fdu-0.6.0.json`, `evidence/fdu-0.6.0.sha256` (all six SHA-256
verified), `evidence/fdu-0.6.0-wheels.json`. “About 80 crates” is `Cargo.lock`’s 82
packages (all targets plus dev/test); each wheel’s SBOM lists the 46–50 crates that
build it. The Linux extension is already stripped: `.text` 4.22 MB of 5.28 MB; unwind
tables 0.47 MB; needs glibc ≤ `GLIBC_2.14`.

Code size by crate (unstripped build of the same release profile, reproducing PyPI’s
size to within 7 KB; `evidence/native-size-by-crate.txt`; LTO makes shares approximate):
`fdu_core` 41.0%; `core`/`alloc`/`std` monomorphized 31.9%; CLI (`clap_builder` 6.0%,
`fdu` CLI crate 5.1%, `anyhow`, `strsim`, `signal_hook`) ~11.7% (~0.5 MB); `_native`
binding 5.6%
+ `pyo3` 1.6%; `pulldown_cmark` 2.5%; backtrace symbolizer 1.8%; `notify` 1.0%.

### Relative to What Metabrowser Already Ships

| Package | Language | Download | Installed | Native |
| --- | --- | ---: | ---: | ---: |
| pypdfium2 5.15.2 | C++ | 4.02 MB | 8.91 MB | 8.27 MB |
| **fdu 0.6.0 (new)** | **Rust (PyO3)** | **2.48 MB** | **5.55 MB** | **5.28 MB** |
| pydantic_core 2.50.5 | Rust (PyO3) | 2.27 MB | 5.42 MB | 5.06 MB |
| PyYAML 6.0.4 | C | 0.82 MB | 2.94 MB | 2.71 MB |
| ruamel.yaml.clib 0.2.15 (accelerator) | C | 0.78 MB | 2.73 MB | 2.72 MB |
| nh3 0.3.8 | Rust (PyO3) | 0.84 MB | 2.53 MB | 2.43 MB |
| watchfiles 1.3.0 | Rust (PyO3) | 0.46 MB | 1.25 MB | 1.16 MB |
| rpds-py 2026.9.1 | Rust (PyO3) | 0.37 MB | 1.07 MB | 1.04 MB |
| MarkupSafe 3.0.4 | C | 0.02 MB | 0.07 MB | 0.04 MB |
| Metabrowser itself | Python | 5.61 MB | 18.75 MB | 0 |
| 38 other pure-Python packages | Python | 5.34 MB | 17.56 MB | 0 |

The four existing Rust extensions total 3.94 MB download and 10.28 MB installed; fdu
alone is ~60% of them by download and 54% installed.

## Platform Coverage

`--no-build` resolutions of the 4g wheel (`evidence/platform-matrix.json`).

| Target | Plain, wheels only | fdu wheel | `metabrowser[fdu]` |
| --- | --- | --- | --- |
| Linux x86_64, glibc ≥ 2.17 | yes | `manylinux2014_x86_64` | installs |
| Linux aarch64, glibc ≥ 2.17 | yes | `manylinux2014_aarch64` | installs |
| macOS arm64 ≥ 11 (the macOS app) | yes | `macosx_11_0_arm64` | installs |
| macOS x86_64 ≥ 11 | yes | `macosx_11_0_x86_64` | installs |
| Windows x86_64 | yes | `win_amd64` | installs |
| **Linux musl (Alpine, many containers)** | yes | **none** | builds from sdist |
| **Windows ARM64** | yes | **none** | builds from sdist |
| Windows x86 (32-bit) | 3.12/3.13 yes; 3.14 needs PyYAML sdist | none | builds from sdist |
| riscv64, Android | no (PyYAML or pydantic-core lack wheels) | none | not a target today |
| **Free-threaded CPython (3.13t, 3.14t)** | yes | **none** (abi3 does not load) | builds from sdist |
| CPython 3.12+ with the GIL | yes | one `cp312-abi3` wheel | installs |
| PyPy and others | – | marker skips fdu | installs nothing; choosing fdu refuses with the install step |

PEP 508 has no marker for libc or free-threading.
What “builds from the sdist” does (measured on 3.14t; `evidence/free-threaded-*.log`):

| Machine | Result |
| --- | --- |
| `--no-build-package fdu`, or inside this repo (`uv.toml`) | Fails in 1 s: “fdu … has no usable wheels”, naming the flag |
| No Rust on `PATH` | maturin downloads `rustup-init` (21.3 MB), installs stable Rust 1.100.1 into `~/.cache/puccinialin` (839 MB, left behind), then **fails after 89 s**: fdu 0.6.0 denies warnings (`[workspace.lints.rust] warnings = "deny"`) and Rust 1.100 deprecates `Atomic::fetch_update`, called at `opened.rs:54` and `counters.rs:1024` (both still at fdu HEAD) |
| Rust 1.97 on `PATH` | Builds in 292 s wall / 129 s CPU; `_native.cpython-314t-x86_64-linux-gnu.so` 5.29 MB; GIL stays disabled after `import fdu`; `--inventory-provider fdu` served the tree request (200). fdu’s README still calls free-threaded unsupported |

uv picks the GIL 3.14 for a bare request, `3.14` and `3.14+gil`, and the free-threaded
build only for `3.14t`.

## Building fdu From Source

One `uv build --wheel --python 3.14` of the sdist (`evidence/sdist-build-3.14.json`):
toolchain Rust ≥ 1.85 MSRV (1.97.0 builds it; 1.100.1 does not); the sdist ships no
`rust-toolchain.toml`, so the installed stable is used; maturin 1.14.1; network to
crates.io (no vendored crates); 79 crates downloaded (21.0 MB), 50 compiled; 290 s wall
on 4 CPUs at load 17.5; peak disk 350 MB (target 156, `CARGO_HOME` 168, uv cache 27),
plus ~600 MB if a toolchain must be installed; output wheel 2,482,894 bytes (PyPI’s
2,477,162).

The build happens whenever no wheel fits.
In this repo `no-build-package` stops it and CI’s free-threaded jobs sync no extra; a
person’s `uv tool install`, pipx or pip elsewhere reads none of that.

## Installation Workflows

| Path | Opting in | What changes |
| --- | --- | --- |
| `uv tool install` | `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator,fdu]'`, then `--inventory-provider fdu` or `inventory_provider: fdu` | One more package. An upgrade must name the extra again or fdu is dropped (a `config.yml` naming it then refuses, showing the install step). `--no-build-package fdu` makes uncovered targets fail in ~1 s (persistence across `uv tool upgrade` unchecked) |
| pipx | `pipx install --python python3.14 --pip-args='--only-binary=fdu' 'metabrowser[fdu]'` | Without `--only-binary`, pip builds from the sdist on uncovered targets |
| pip in a venv | `python3.14 -m venv .venv && .venv/bin/python -m pip install --only-binary=fdu 'metabrowser[fdu]'` | Also installs the `fdu` command into `.venv/bin` |
| Source checkout | `uv sync --all-groups --locked --extra fdu`; `uv run --extra fdu …`; `make test-fdu` | `make install` removes the extra again; free-threaded fails fast via `no-build-package` |
| macOS app | Install `metab` with the extra; `inventory_provider: fdu` in `config.yml` | Bundle unchanged (the app runs an external `metab` it discovers: saved path, `METABROWSER_METAB`, `~/.local/bin`, uv tool bin, Homebrew, login shell). The app passes neither the flag nor the variable, so `config.yml` is the only way. arm64 wheel +2.18 MB download / 4.43 MB installed; `MetabRequirement.minimumRelease` needs no change for fdu |
| CI | Job `inventory-fdu`: one GIL interpreter, `make test-fdu` | One more job (13–18 min locally, 27-min limit). Gap: no job installs the built wheel with `[fdu]` |

pip and pipx commands were not run (uv only).

Lockfile churn (`evidence/uv-lock-delta.diff`): `uv.lock` +18/−1 lines (one
`[[package]]` entry with sdist + five wheels, the extra, one `requires-dist`,
`provides-extras`). A later bump rewrites only that entry.

Supply chain: fdu is first-party and exempt from the 14-day cool-off (0.6.0 is 18 days
old); a release younger than 14 days needs an `exclude-newer-package` entry like
`flowmark-rs`. Its 46–50 statically linked crates are outside `uv audit`/`npm audit`
(fdu’s own `deny.toml` and `supply-chain-policy.json` cover them), so each bump should
review the SBOM diff (`fdu-<v>.dist-info/sboms/fdu-py.cyclonedx.json`).

Version bump in step: one commit changes the extra’s pin, `FDU_VERSION` and
`FDU_SOURCE_COMMIT`, `uv.lock`, the `vendor/fdu` submodule, and the
SUPPLY-CHAIN-SECURITY.md rows; tests already fail when these disagree.

## Risks

1. The sdist fallback is broken on current stable Rust: a failed install after ~1.5 min
   plus 0.8 GB of toolchain left behind, on any target without a wheel.
   fdu’s CI tests 1.97.1 and the 1.85 MSRV, never latest stable.
2. Platform gaps: musl Linux, Windows ARM64 and free-threaded Python have no fdu wheel.
   If a default flip made fdu required, these would become install failures, since no
   marker can exclude them.
3. Native code outside Metabrowser’s audits (as for the existing PyO3 packages, which
   are third-party and pass the cool-off).
4. An upgrade that forgets the extra silently removes fdu; a `config.yml` naming it then
   refuses to serve (loud by design, still support cost).
5. CI gap: nothing installs `dist/*.whl[fdu]` the way a user does.

## Recommendations

1. Keep fdu an optional extra.
   A plain install’s dependency set is unchanged and the Python path never imports fdu
   (`factory.py` imports the adapter inside its fdu branch after `require_installed`;
   `selection.py` checks only `find_spec` and package metadata).
2. Keep the documented
   `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator,fdu]'`; consider
   `--no-build-package fdu` in it and in `selection.py`’s remedy once its persistence
   across `uv tool upgrade` is checked; pipx and pip forms need `--only-binary=fdu`.
3. Before any default flip, fdu should publish musllinux x86_64/aarch64 and `win_arm64`
   wheels (maturin builds all three), and free-threaded wheels once the binding’s thread
   safety is reviewed (the 3.14t source build ran with the GIL off).
4. Make fdu’s sdist build on every stable Rust (a general fdu improvement): move
   `warnings = "deny"` out of the published manifests and enforce it in CI with
   `RUSTFLAGS=-Dwarnings`; replace or `#[allow(deprecated)]` the two `fetch_update`
   calls (`try_update` is newer than the MSRV); add a CI job building the sdist on
   latest stable and beta.
5. Little is left to shrink without trade-offs: the release profile already has fat LTO,
   one codegen unit, `opt-level = 3`, `strip = true`. `panic = "abort"` is rightly
   rejected (PyO3 needs unwinding).
   Remaining options: `opt-level = "s"` (measure first) and dropping the CLI (~0.5 MB;
   needs a second artifact).
6. Add an installed-wheel smoke test:
   `uv tool install --python 3.14+gil dist/*.whl[fdu]`, `metab --doctor`, one `--api`
   request with `--inventory-provider fdu` (~2 s).
7. Script an SBOM diff for each fdu bump.

## Plan Section (Ready to Paste)

### Installation Cost of the fdu Backend

Only installs that add the `fdu` extra pay for the fdu engine.
A plain install resolves the same packages as today, and the Python provider never
imports fdu: `inventory_engine/factory.py` imports the adapter only inside its fdu
branch, after `selection.py` has checked `find_spec` and the package metadata.

The extra adds one package with no Python dependencies: fdu’s `cp312-abi3` wheel, one
native module and its Python surface.
That is about an eighth more download, a tenth more installed size and a quarter more
native code; fdu becomes the second-largest native package after pypdfium2, about the
size of pydantic-core.
Per-platform download sizes are the `size` fields of `uv.lock`’s `fdu` entry, installed
sizes are each wheel’s RECORD, and the measured before-and-after figures, install times,
startup cost (none when fdu is not selected) and the memory a selected fdu adds are in
the install-cost report of the 2026-11-30 measurement.

Coverage matters more than size.
fdu publishes wheels for glibc Linux (x86-64 and arm64), macOS (x86-64 and arm64) and
Windows x86-64, and none for musl Linux, Windows ARM64 or free-threaded CPython.
On those targets the extra falls back to compiling fdu’s Rust sdist, which with fdu
0.6.0 fails on current stable Rust because the crates deny warnings and call a method
the new release deprecates.
In this repository `no-build-package = ["fdu"]` already stops the fallback; installs
elsewhere should name a GIL interpreter, as the documented command does, and refuse the
build. PEP 508 cannot exclude musl or free-threaded targets, so fdu stays an extra until
it publishes wheels for every target Metabrowser installs on, and a later `auto` default
falls back to Python where fdu is absent rather than requiring it.

The macOS app’s bundle does not change: it runs an external `metab`, and `config.yml`’s
`inventory_provider: fdu` is how to choose fdu there.
Each fdu bump moves the extra’s pin, `FDU_VERSION`, `FDU_SOURCE_COMMIT`, `uv.lock` and
`vendor/fdu` together in one commit, held equal by tests, and includes a review of the
SBOM’s crate changes, which Metabrowser’s audits do not see.

## Evidence

The scripts and evidence files stayed in the measurement’s workspace and are not
committed. The table names them only to say how each figure above was produced; the
`Source` column of each table refers to these names.

| File | What it holds |
| --- | --- |
| `inspect_wheels.py`, writing `fdu-0.6.0-wheels.json` | Per-wheel sizes, native module, entry points, SBOM components, licenses |
| `compare_mb_wheels.py`, writing `mb-wheel-compare.json` | Metabrowser wheel delta, main → 4g, file by file |
| `measure_installs.py`, writing one record per case | Six `uv tool install` cases, 3 cold + 3 warm each |
| `startup_ab.py`, writing `startup-ab.json` | 25 interleaved rounds of startup, import time, RSS, API probes |
| `platform_matrix.py`, writing `platform-matrix.json` | `--no-build` resolutions, 11 targets × 3 Pythons, with and without the extra |
| `build_fdu_sdist.sh`, writing the sdist build’s record, log, and wheel | One sdist build and its wheel |
| `free_threaded.sh`, writing one log per setting | `uv tool install --python 3.14t '…[fdu]'` per setting |
| `puccinialin-side-effect.txt` | The toolchain the no-Rust run left behind, recorded then removed |
| `fdu_import_cost.sh` and `fdu_import_in_metab.sh`, writing the import records | fdu import time and RSS, alone and in a request |
| `attribute_native_size.sh`, writing `native-size-by-crate.txt` | Code size by crate |
| `uv-lock-delta.diff`, the PyPI metadata, and `fdu-0.6.0.sha256` | Lock delta, PyPI metadata, verified digests |

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
