# Makefile for easy development workflows.
# See docs/dev-workflow.md for docs.
# GitHub Actions use these targets so local and CI gates stay aligned.

.DEFAULT_GOAL := default
# Keep install and quality stages ordered even when callers pass `-j`.
.NOTPARALLEL:

# Safe default for every dependency resolution invoked through this Makefile.
UV_EXCLUDE_NEWER ?= 14 days
export UV_EXCLUDE_NEWER
# Prevent machine-global uv policy from changing the repository lock. Pass the
# checked-in configuration explicitly so every command is self-contained and
# reviewable instead of depending on an inherited UV_CONFIG_FILE setting.
UV := uv --config-file $(CURDIR)/uv.toml
UVX := uvx --config-file $(CURDIR)/uv.toml
UV_RUN := $(UV) run --frozen
# First-party exception reviewed in SUPPLY-CHAIN-SECURITY.md. The cutoff is
# package-scoped and only admits the exact formatter release pinned here.
FLOWMARK_VERSION := 0.3.2
FLOWMARK_EXCEPTION := 2026-07-16T00:00:00Z
FLOWMARK := $(UVX) --exclude-newer-package 'flowmark-rs=$(FLOWMARK_EXCEPTION)' flowmark-rs@$(FLOWMARK_VERSION)

# Some managed agent environments export pnpm-style npm variables that npm 11
# treats as unknown configuration. Repository policy lives in .npmrc, so prevent
# those ambient aliases from adding warnings or changing command behavior.
unexport NPM_CONFIG_FROZEN_LOCKFILE
unexport NPM_CONFIG_MINIMUM_RELEASE_AGE
# A host-level publication cutoff conflicts with the repository's release-age gate in
# npm 11. Repository installs must use the reviewed .npmrc policy instead.
unexport NPM_CONFIG_BEFORE

.PHONY: default install hooks-install biome-fix biome-fix-staged browser-types format format-markdown lint lint-check playground fonts-pull test test-parallel test-serial test-chrome test-goldens test-admitted-git test-yaml-accelerator audit lock upgrade build verify clean

ENV_STAMP := .venv/.metab-env.stamp
PYTHON_LOCK_DEPS := pyproject.toml uv.lock uv.toml
NODE_LOCK_DEPS := package.json package-lock.json .npmrc
NODE_MODULES_STAMP := node_modules/.package-lock.json

default: install format lint test

WEBSITE_MASTERS ?= attic/gui-demo
WEBSITE_CAPTURES ?= attic/gui-demo/website/captures
WEBSITE_POSTERS ?= attic/gui-demo/website/posters
WEBSITE_EDITOR = $(UV_RUN) python -m website.film --masters "$(WEBSITE_MASTERS)" --captures "$(WEBSITE_CAPTURES)"

.PHONY: website website-capture website-media-check website-media website-posters
website:
	$(UV_RUN) python -m website.build $(if $(WEBSITE_MEDIA),--media "$(WEBSITE_MEDIA)") $(if $(WEBSITE_OUTPUT),--output "$(WEBSITE_OUTPUT)")

website-capture:
	node explorations/gui-demo/website/capture.mjs "$(SCENE)" "$(or $(PORT),--corpus)" "$(WEBSITE_CAPTURES)/$(SCENE)"

website-media-check:
	$(WEBSITE_EDITOR) --check

website-media:
	$(WEBSITE_EDITOR) --output "$(or $(WEBSITE_MEDIA),website/media)"
	$(MAKE) website

website-posters:
	$(WEBSITE_EDITOR) --posters-only --output "$(WEBSITE_POSTERS)" $(if $(FILM),"$(FILM)")

install:
	# --locked also asserts uv.lock matches pyproject.toml and uv.toml, so a
	# stale or locally contaminated lock fails here instead of shipping.
	$(UV) sync --all-groups --locked
	npm ci
	# vidtk, when its submodule is checked out (the `vidtk` target below).
	$(if $(wildcard $(VIDTK_DIR)/package.json),$(MAKE) vidtk)
	@touch $(ENV_STAMP)

$(NODE_MODULES_STAMP): $(NODE_LOCK_DEPS)
	npm ci
	@touch $@

$(ENV_STAMP): $(PYTHON_LOCK_DEPS) $(NODE_MODULES_STAMP)
	# --locked also asserts uv.lock matches pyproject.toml and uv.toml, so a
	# stale or locally contaminated lock fails here instead of shipping.
	$(UV) sync --all-groups --locked
	@touch $@

hooks-install: | $(ENV_STAMP)
	npx --no-install lefthook install

BIOME_FIX := npx --no-install biome check --write --unsafe --no-errors-on-unmatched --

biome-fix:
	$(BIOME_FIX) $(STAGED_FILES)

# Preserve argument boundaries through Make, including whitespace inside a path.
biome-fix-staged:
	xargs -0 -r $(BIOME_FIX)

browser-types:
	npx --no-install tsc --noEmit -p tsconfig.json
	npx --no-install tsc --noEmit -p tsconfig.legacy.json
	npx --no-install tsc --noEmit -p apps/macos/webkit-gate/tsconfig.json

# A CI job calls each test tier's target directly, so each ensures locked environments
# are installed first through a file-backed stamp that skips reinstalling unchanged locks.
format lint lint-check test test-parallel test-serial test-chrome test-goldens test-admitted-git test-yaml-accelerator audit build: | $(ENV_STAMP)

lint:
	$(UV_RUN) python -m devtools.lint --repo-checks
	$(MAKE) format-markdown

format:
	$(MAKE) format-markdown
	$(UV_RUN) ruff format src tests devtools explorations website
	npx --no-install biome format --write \
		apps/macos/webkit-gate src/metabrowser/static src/metabrowser/builtin_plugins tests/dom \
		explorations website \
		biome.json package.json tsconfig.json tsconfig.legacy.json

format-markdown:
	$(FLOWMARK) --auto --inplace --nobackup .

# Refresh vendored browser assets from lockfile-verified node_modules.
# Run after bumping a browser library pin in package.json; commit the
# resulting static/vendor/ changes. Tests verify manifest parity.
vendor-assets: install
	$(UV_RUN) python devtools/vendor_assets.py --write

# Launch the interactive Design System Playground on loopback.
playground: | $(ENV_STAMP)
	$(UV_RUN) python -m devtools.design_playground

# Download curated built-in fontsets into the local font cache.
fonts-pull: | $(ENV_STAMP)
	$(UV_RUN) metab font pull --all

# Check-only lint, matching CI (does not modify files).
# devtools.lint --check --repo-checks runs every tool and repository invariant check
# concurrently alongside basedpyright; flowmark stays explicit because it uses its
# pinned uvx invocation.
lint-check:
	$(UV_RUN) python -m devtools.lint --check --repo-checks
	$(FLOWMARK) --auto --check .

# tryscript in the environment the goldens are recorded in: a failing gh first on PATH,
# and the variables that would otherwise put the machine into a transcript. The script
# holds that environment and why, and runs the same from a shell as from here or from
# devtools/run_goldens.py, which runs it once for each golden.
TRYSCRIPT := $(CURDIR)/devtools/tryscript.sh
# The goldens the golden targets run: files or glob patterns, which the runner and
# tryscript expand, so `make test-goldens GOLDENS='tests/golden/cli-doctor.tryscript.md
# tests/golden/cli-api-*.tryscript.md'` runs those alone. Each word reaches them quoted.
GOLDENS := tests/golden/*.tryscript.md
QUOTED_GOLDENS = $(foreach golden,$(GOLDENS),'$(golden)')
# How many golden files devtools/run_goldens.py runs at a time: 4 on CI runners (one per
# processor) and up to 8 locally (min(logical CPUs, 8)). tryscript runs a file's commands
# one after another, each in a process of its own. On a shared 4-processor machine at a
# load average near 1, the 82 goldens and their 457 commands took 307 s one at a time and
# 81 s four at a time, with the same verdict for every file (2026-11-17); the longest file
# alone is 38 s.
ifeq ($(origin GOLDEN_JOBS),undefined)
ifdef CI
GOLDEN_JOBS := 4
else
GOLDEN_JOBS := $(shell n=$$(nproc 2>/dev/null || sysctl -n hw.logicalcpu 2>/dev/null || echo 4); [ "$$n" -ge 1 ] 2>/dev/null || n=4; [ "$$n" -gt 8 ] && echo 8 || echo "$$n")
endif
endif
# devtools/run_goldens.py adds each golden's path to the command after its `--`.
RUN_GOLDENS = $(UV_RUN) python -m devtools.run_goldens --jobs $(GOLDEN_JOBS)

# In CI a skip has to belong to a tier docs/dev-e2e-testing.md names, or the test fails:
# a reason outside them means a test the suite is believed to run did not. Locally a
# platform or an old Git may skip more, so this is on only where CI is set, or where
# the caller sets the variable; see tests/suite_gates.py.
STRICT_SKIPS := $(if $(CI),METABROWSER_STRICT_SKIPS=1)

# Workers for the parallel tier and test-admitted-git. Defaulting to 4 matches CI's
# 4-processor runners and avoids CPU thrashing on multi-core developer Macs (where
# `logical` spawned 10+ workers). Callers can override with `make test PYTEST_WORKERS=2`.
PYTEST_WORKERS ?= 4
# `SHARD=I/N` runs the Ith of N disjoint parts of a pytest tier (tests/suite_tiers.py) or
# of the goldens (devtools/run_goldens.py); empty runs the whole tier. The parts are dealt
# by the seconds CI measured (devtools/shard_weights.py), which `make shard-weights`
# refreshes.
SHARD ?=
# -rs names every skipped test with its reason, so a skip is read rather than counted,
# and --durations and --file-durations list the slowest tests and every test file
# (tests/suite_timing.py), so a run says where its time went. `make shard-weights` reads
# both from CI's logs to weigh the shards (devtools/refresh_shard_weights.py), which is
# why every file is listed, some 230 lines in a unit job's log, and why the serial and
# Chrome tiers, which are dealt by test, list every test (EVERY_TEST): a part of either
# holds few tests, but more than 25 once the heavy tests fill another part. A missing
# Node or Git stops the run; see tests/required_tools.py.
PYTEST_BASE := $(UV_RUN) pytest -rs --durations=25 --file-durations=0
PYTEST := $(STRICT_SKIPS) $(PYTEST_BASE) $(if $(SHARD),--shard=$(SHARD))
SHARD_FILES := $(STRICT_SKIPS) $(UV_RUN) python -m devtools.shard_files
EVERY_TEST := --durations=0
# The tiers' -m expressions, which tests/suite_tiers.py defines as TIERS: together they
# hold every test once, whatever is marked.
PARALLEL_TIER := not serial and not chrome
SERIAL_TIER := serial and not chrome
CHROME_TIER := chrome

# The default tier, as four parts that CI can also run one at a time. Each file of the
# parallel tier runs on one worker, its tests in order (--dist loadfile), so module-scoped
# fixtures behave as they do in one process. The serial and Chrome tiers run one test at
# a time, after the parallel tier and so never beside its workers.
#
# For the same reason a SHARD of the parallel tier holds whole files (--shard-by=file).
# Dealt by test, the CI unit jobs of run 44037230262 failed in two modules whose tests
# rely on an earlier one in the module: tests/test_cli_git_pin_golden.py, whose first
# test records the clone the rest reuse (bead mb-5zkq), and tests/test_github_pulls.py.
# Whole files stay the right deal once mb-5zkq is fixed, since a module-scoped fixture is
# then built once; the serial and Chrome tiers still deal by test.
test: test-parallel test-serial test-chrome test-goldens

# --max-worker-restart=0 fails fast with StackDumps when a worker crashes or times out
# instead of hitting pytest-xdist 3.8.0's loadscope remove_node infinite empty-work-unit
# deadlock. devtools.shard_files selects each tier's modules (and deals file-sharded
# tiers) before pytest collects so workers never import 600+ unrelated modules.
test-parallel:
	$(SHARD_FILES) --tier parallel $(if $(SHARD),--shard $(SHARD)) -- \
		$(PYTEST_BASE) -m "$(PARALLEL_TIER)" -n $(PYTEST_WORKERS) --dist loadfile --max-worker-restart=0

test-serial:
	$(SHARD_FILES) --tier serial -- $(PYTEST_BASE) $(EVERY_TEST) -m "$(SERIAL_TIER)" $(if $(SHARD),--shard=$(SHARD))

test-chrome:
	$(SHARD_FILES) --tier chrome -- $(PYTEST_BASE) $(EVERY_TEST) -m "$(CHROME_TIER)" $(if $(SHARD),--shard=$(SHARD))

test-goldens:
	$(RUN_GOLDENS) $(if $(SHARD),--shard $(SHARD)) $(QUOTED_GOLDENS) -- $(TRYSCRIPT) run

# The size of the suite by area, at the working tree or at the commits in REFS, and with
# LOG the time each test file and golden took in that CI job log:
#   make test-report
#   make test-report REFS="origin/main ." LOG=run.log
# docs/dev-e2e-testing.md ("Measuring the Suite") says how each number is taken.
.PHONY: test-report
test-report:
	$(UV_RUN) python -m devtools.suite_report $(REFS) $(if $(LOG),--log $(LOG))

# Each CI job's median and 90th percentile, push to green by kind of run, and reruns, over
# the newest runs of ci.yml as gh reads them; CI_REPORT_FLAGS passes devtools/ci_report.py
# its options:
#   make ci-report
#   make ci-report CI_REPORT_FLAGS="--runs 300 --branch main --steps --save attic/ci-runs"
# docs/dev-e2e-testing.md ("Measuring CI") says how each number is taken.
.PHONY: ci-report
ci-report:
	$(UV_RUN) python -m devtools.ci_report $(CI_REPORT_FLAGS)

# Rewrite devtools/shard_weights.json, the seconds SHARD's parts are dealt by, from the
# newest green CI run on main as gh reads its job logs; SHARD_WEIGHTS_FLAGS passes
# devtools/refresh_shard_weights.py its options:
#   make shard-weights
#   make shard-weights SHARD_WEIGHTS_FLAGS="--run 45062416967"
# docs/dev-e2e-testing.md ("Time limits and shards") says when to.
.PHONY: shard-weights
shard-weights:
	$(UV_RUN) python -m devtools.refresh_shard_weights $(SHARD_WEIGHTS_FLAGS)

# Pre-release readiness check for the Python package or native macOS app:
#   make release-check
#   make release-check RELEASE_CHECK_FLAGS="--product macos --commit HEAD"
.PHONY: release-check
release-check:
	$(UV_RUN) python -m devtools.release_check $(RELEASE_CHECK_FLAGS)

# The baseline scale benchmark that docs/benchmark-scale.md records: one run of
# devtools/bench_serving.py per size on its synthetic corpus under .bench/, then one
# Markdown table. Both sizes stay under the serving cap (INVENTORY_MAX_FILES in
# settings.py). The cold scan is skipped because no figure in the table comes from it.
# Another registered inventory provider runs as `make benchmark BENCHMARK_PROVIDER=name`.
BENCHMARK_SIZES := 100000 300000
BENCHMARK_PROVIDER ?= python
.PHONY: benchmark
benchmark: | $(ENV_STAMP)
	@for files in $(BENCHMARK_SIZES); do \
		$(UV_RUN) python -m devtools.bench_serving --files $$files \
			--provider $(BENCHMARK_PROVIDER) --skip-cold-scan --label benchmark-$$files \
			--json .bench/benchmark-$(BENCHMARK_PROVIDER)-$$files.json || exit 1; \
	done
	@$(UV_RUN) python -m devtools.bench_serving --markdown \
		$(foreach files,$(BENCHMARK_SIZES),.bench/benchmark-$(BENCHMARK_PROVIDER)-$(files).json)

# Acquisition and store-read tests on a real Git the acquisition floor admits,
# with nothing patched. They skip on a Git below the floor. The CI admitted-git
# job builds each admitted release and sets METABROWSER_REQUIRE_ADMITTED_GIT, which
# turns that skip into a failure; see tests/admitted_git.py. A test that asks for the
# floor from a module this list leaves out fails; see tests/suite_gates.py. The list runs
# beside other workers, like the parallel tier, so the same gates fail a serial or chrome
# test in it.
ADMITTED_GIT_TESTS := \
	tests/test_fault_injector.py \
	tests/test_layer6_cache_and_cli_continuity.py \
	tests/test_git_file_ages.py \
	tests/test_git_revision_ages_routes.py \
	tests/test_git_full_clone_acceptance.py \
	tests/test_cli_live_acquire_golden.py \
	tests/test_cache_acquire.py \
	tests/test_cache_publish.py \
	tests/test_cache_store_rename.py \
	tests/test_cli_acquire.py \
	tests/test_cli_cache_acquire_golden.py \
	tests/test_cli_cache_maintenance_golden.py \
	tests/test_cli_git_pin_golden.py \
	tests/test_serve_pin.py \
	tests/test_cache_update.py \
	tests/test_source_refresh.py \
	tests/test_cli_git_refresh_golden.py \
	tests/test_refresh_signals.py \
	tests/test_git_revision_open.py \
	tests/test_git_store_read_policy.py \
	tests/test_git_tree_source.py \
	tests/test_git_reader_recovery.py \
	tests/test_git_revision_content_routes.py \
	tests/test_git_revision_diff.py \
	tests/test_cache_resolve.py \
	tests/test_cli_github_url_golden.py \
	tests/test_acquire_stall_and_hangup.py \
	tests/test_acquire_phases.py \
	tests/test_github_live_identity.py \
	tests/test_github_pulls.py \
	tests/test_github_pulls_mirror.py \
	tests/test_github_pulls_jobs.py \
	tests/test_github_pulls_cores.py \
	tests/test_github_pulls_recovery.py \
	tests/test_github_pulls_priority.py \
	tests/test_guided_review_route.py \
	tests/test_github_pull_list.py \
	tests/test_github_issue_record.py \
	tests/test_pulls_nav.py \
	tests/test_checkout_overlay.py \
	tests/test_checkout_overlay_storage.py \
	tests/test_checkout_overlay_lender.py \
	tests/test_checkout_revisions.py \
	tests/test_checkout_tree_source.py \
	tests/test_checkout_store.py \
	tests/test_counterpart.py \
	tests/test_source_ref_selector_origin_session.py \
	tests/test_cli_source_checkout_golden.py \
	tests/test_cli_checkout_store_golden.py \
	tests/test_github_checkout.py \
	tests/test_github_checkout_comparison.py \
	tests/test_cli_github_checkout_golden.py \
	tests/test_cli_checkout_golden.py \
	tests/test_cli_github_pull_golden.py \
	tests/test_cli_github_pull_image_golden.py \
	tests/test_cli_github_pull_size_golden.py \
	tests/test_cli_github_pull_rendered_golden.py \
	tests/test_cli_github_pull_rendered_views_golden.py \
	tests/test_cli_github_pulls_golden.py \
	tests/test_cli_github_stacks_golden.py \
	tests/test_cli_github_stack_change_golden.py \
	tests/test_cli_github_stack_golden.py \
	tests/test_github_stack_change.py \
	tests/test_github_pull_stack.py \
	tests/test_cli_github_labels_golden.py \
	tests/test_cli_github_pull_files_golden.py \
	tests/test_cli_github_pull_files_summary_golden.py \
	tests/test_cli_github_pull_statuses_golden.py \
	tests/test_cli_github_pulls_prefetch_golden.py \
	tests/test_github_ref_pulls.py \
	tests/test_cli_github_ref_pulls_golden.py \
	tests/test_github_pull_files.py \
	tests/test_github_pull_commits.py \
	tests/test_github_pull_files_summary.py \
	tests/test_github_pull_status_scan.py \
	tests/test_github_drawn_from_disk.py \
	tests/test_cache_async_locks.py \
	tests/test_cli_no_serve_surface.py \
	tests/test_diff_view_file_session.py \
	tests/test_github_pull_page_session.py \
	tests/test_github_pulls_panel_session.py \
	tests/test_github_pulls_readiness_session.py \
	tests/test_github_gh_lanes.py \
	tests/test_github_browsing_benchmark.py \
	tests/test_github_pull_files_tree_session.py \
	tests/test_github_serve.py \
	tests/test_source_freshness_session.py \
	tests/test_source_ref_selector_session.py \
	tests/test_key_reveal_session.py \
	tests/test_cli_acquire_error_modes.py \
	tests/test_cli_cache_recovery_golden.py \
	tests/test_source_refs.py \
	tests/test_mirror_heading_session.py \
	tests/test_diff_comparison_cache.py \
	tests/test_github_pull_manifests.py \
	tests/test_github_pull_record_swap.py \
	tests/test_github_comparison_recovery.py \
	tests/test_github_pull_route_probe.py \
	tests/test_github_pull_snapshot.py \
	tests/test_github_pull_publication.py \
	tests/test_app_contract_golden.py \
	tests/test_admitted_git_gate.py

test-admitted-git:
	$(SHARD_FILES) --tier admitted-git $(if $(SHARD),--shard $(SHARD)) -- \
		$(UV_RUN) pytest -rs --file-durations=25 -n $(PYTEST_WORKERS) --dist loadfile --max-worker-restart=0

# YAML C-accelerator parity lane (CPython+GIL only; ruamel.yaml.clib==0.2.15 has no
# cp314t or win_arm64 wheel). Uses `--isolated --extra yaml-accelerator` so `.venv`
# stays unmodified while verifying identical behavior across accelerated (`c-first`) and
# forced pure-Python (`METABROWSER_PURE_YAML=1 SOFTSCHEMA_PURE_YAML=1
# FRONTMATTER_FORMAT_PURE_YAML=1`) modes, including deterministic pure-Python YAML
# emission when `ruamel.yaml.clib` is installed.
YAML_ACCELERATOR_TESTS := \
	tests/test_frontmatter_yaml.py \
	tests/test_frontmatter_bounds.py \
	tests/test_api_file_frontmatter.py \
	tests/test_structured_plugin.py \
	tests/test_structured_yaml_timestamps.py \
	tests/test_structured_nodes.py \
	tests/test_structured_diff_projection.py \
	tests/test_structured_e2e.py \
	tests/test_softschema_pinned_reader.py \
	tests/test_softschema_sqlite_cache.py \
	tests/test_softschema_table_source.py

UV_RUN_YAML_ACCEL := $(UV) run --frozen --isolated --extra yaml-accelerator --group dev

test-yaml-accelerator:
	$(UV_RUN_YAML_ACCEL) python -c \
		"import frontmatter_format, softschema, metabrowser.frontmatter_yaml as fy; assert softschema.yaml_parser_mode() == 'c-first', softschema.yaml_parser_mode(); assert frontmatter_format.yaml_parser_mode() == 'c-first', frontmatter_format.yaml_parser_mode(); assert fy.yaml_parser_mode() == 'c-first', fy.yaml_parser_mode()"
	$(STRICT_SKIPS) $(UV_RUN_YAML_ACCEL) pytest -rs -n $(PYTEST_WORKERS) --dist loadfile --max-worker-restart=0 \
		$(YAML_ACCELERATOR_TESTS)
	METABROWSER_PURE_YAML=1 SOFTSCHEMA_PURE_YAML=1 FRONTMATTER_FORMAT_PURE_YAML=1 \
		$(UV_RUN_YAML_ACCEL) python -c \
		"import frontmatter_format, softschema, metabrowser.frontmatter_yaml as fy; assert softschema.yaml_parser_mode() == 'pure', softschema.yaml_parser_mode(); assert frontmatter_format.yaml_parser_mode() == 'pure', frontmatter_format.yaml_parser_mode(); assert fy.yaml_parser_mode() == 'pure', fy.yaml_parser_mode()"
	METABROWSER_PURE_YAML=1 SOFTSCHEMA_PURE_YAML=1 FRONTMATTER_FORMAT_PURE_YAML=1 \
		$(STRICT_SKIPS) $(UV_RUN_YAML_ACCEL) pytest -rs -n $(PYTEST_WORKERS) --dist loadfile --max-worker-restart=0 \
		$(YAML_ACCELERATOR_TESTS)

# Additional checks for Nightly and releases. See "Test Tiers" in docs/dev-e2e-testing.md.
.PHONY: test-macos test-live-github test-live-github-installation
test-macos test-live-github test-live-github-installation: | $(ENV_STAMP)

# Tests that need macOS: its extended ACLs, or a case-insensitive file system. They are
# part of `make test` on a Mac and skip on Linux. Here a skip is a failure, so this
# target cannot pass on a machine that cannot run them.
test-macos:
	METABROWSER_REQUIRE_MACOS_TIER=1 $(UV_RUN) pytest -rs -m macos_tier

# Both read-only checks need the network and an admitted Git. Pin the expected
# identity so a failed account check can never select the installation tests.
test-live-github:
	METABROWSER_LIVE_GITHUB=1 METABROWSER_LIVE_GITHUB_IDENTITY=user $(UV_RUN) pytest -rPs -m live_github

test-live-github-installation:
	METABROWSER_LIVE_GITHUB=1 METABROWSER_LIVE_GITHUB_IDENTITY=installation $(UV_RUN) pytest -rPs -m live_github

# Regenerate every recorded fixture and golden after an intended surface change.
# The order is the dependency order: the recorders write the response fixtures the
# browserless sessions replay (tests/fixtures/*.json), tryscript then rewrites changed
# blocks with literal output and golden_fixup.py restores the elision patterns, and the
# in-process drivers rewrite tests/golden/*.txt. Every module that calls
# tests/golden_harness.py is in one of these two lists, and the recipe keeps this
# order, or `make lint-check` fails (devtools/check_goldens.py).
# devtools/golden_update.py runs a list with GOLDEN_UPDATE=1 and fails if any test in
# it was skipped, so a host without Node or with a Git below the acquisition floor
# cannot report that it regenerated what it skipped. Review the diff before committing.
GOLDEN_RECORDERS := \
	tests/test_source_kind_session.py \
	tests/test_mirror_heading_session.py \
	tests/test_source_freshness_session.py \
	tests/test_source_ref_selector_session.py \
	tests/test_source_ref_selector_origin_session.py \
	tests/test_key_reveal_session.py \
	tests/test_event_log_view_session.py \
	tests/test_table_view_session.py \
	tests/test_sqlite_info_session.py \
	tests/test_sqlite_tables_session.py \
	tests/test_diff_view_file_session.py \
	tests/test_diff_markdown_session.py \
	tests/test_diff_structured_session.py \
	tests/test_structured_initial_expansion.py \
	tests/test_pdf_surfaces_session.py \
	tests/test_github_pull_page_session.py \
	tests/test_github_pull_readiness_page.py \
	tests/test_cli_github_checkout_golden.py \
	tests/test_github_pulls_panel_session.py \
	tests/test_github_pulls_readiness_session.py \
	tests/test_link_preview_providers_session.py \
	tests/test_github_stack_change.py \
	tests/test_cli_github_stack_golden.py \
	tests/test_github_pull_files_summary.py \
	tests/test_github_pull_files_tree_session.py \
	tests/test_inert_toc.py \
	tests/test_inert_html.py \
	tests/test_code_analysis_view_session.py
GOLDEN_DRIVERS := \
	tests/test_cli_golden.py \
	tests/test_cli_inventory_moved_golden.py \
	tests/test_checkout_tree_source.py \
	tests/test_serve_pin.py \
	tests/test_cli_cache_acquire_golden.py \
	tests/test_cli_cache_maintenance_golden.py \
	tests/test_cli_cache_recovery_golden.py \
	tests/test_cli_live_acquire_golden.py \
	tests/test_cli_git_pin_golden.py \
	tests/test_cli_git_refresh_golden.py \
	tests/test_cli_github_url_golden.py \
	tests/test_cli_github_pull_golden.py \
	tests/test_cli_github_pull_image_golden.py \
	tests/test_cli_github_pull_size_golden.py \
	tests/test_cli_github_pull_rendered_golden.py \
	tests/test_cli_github_pull_rendered_views_golden.py \
	tests/test_cli_github_pulls_golden.py \
	tests/test_cli_github_stacks_golden.py \
	tests/test_cli_github_stack_change_golden.py \
	tests/test_cli_github_stack_golden.py \
	tests/test_cli_github_labels_golden.py \
	tests/test_cli_github_pull_files_golden.py \
	tests/test_cli_github_pull_files_summary_golden.py \
	tests/test_cli_github_pull_statuses_golden.py \
	tests/test_cli_github_pulls_prefetch_golden.py \
	tests/test_cli_github_ref_pulls_golden.py \
	tests/test_cli_checkout_golden.py \
	tests/test_cli_github_checkout_golden.py \
	tests/test_cli_source_checkout_golden.py \
	tests/test_cli_checkout_store_golden.py \
	tests/test_cli_present_golden.py \
	tests/test_cli_code_analysis_golden.py \
	tests/test_app_contract_golden.py \
	tests/test_diff_comparison_cache.py \
	tests/test_agents_mapping_golden.py \
	tests/test_github_provider_shapes.py \
	tests/test_github_browsing_benchmark.py

# `make golden-update ONLY='<file>...'` runs these steps on only what ONLY names:
# transcripts, as .tryscript.md files or patterns, and modules of the two lists, by the
# names the lists give them. A word that is neither stops the run before anything is
# written, as does a transcript pattern that matches no file. A transcript a
# recorder's recording feeds has to be named too, and a step with nothing named is
# skipped. Both tryscript passes run GOLDEN_JOBS files at a time, as `make test-goldens`
# does; the second checks what the first rewrote, once the fixup has restored its
# patterns. A full update omits ONLY entirely.
ONLY_UNLISTED = $(filter-out %.tryscript.md $(GOLDEN_RECORDERS) $(GOLDEN_DRIVERS),$(ONLY))

golden-update:
	$(if $(filter-out undefined,$(origin ONLY)),$(if $(strip $(ONLY)),,$(error ONLY needs at least one transcript pattern or module)))
	$(if $(ONLY_UNLISTED),$(error ONLY names $(ONLY_UNLISTED), which is no .tryscript.md golden and no module of GOLDEN_RECORDERS or GOLDEN_DRIVERS))
	$(if $(and $(strip $(ONLY)),$(GOLDENS)),$(UV_RUN) python -m devtools.run_goldens --check-patterns $(QUOTED_GOLDENS))
	$(if $(GOLDEN_RECORDERS),$(UV_RUN) python -m devtools.golden_update $(GOLDEN_RECORDERS))
	$(if $(GOLDENS),$(RUN_GOLDENS) $(QUOTED_GOLDENS) -- $(TRYSCRIPT) run --update || true)
	$(if $(GOLDENS),$(UV_RUN) python -m devtools.golden_fixup $(QUOTED_GOLDENS))
	$(if $(GOLDENS),$(RUN_GOLDENS) $(QUOTED_GOLDENS) -- $(TRYSCRIPT) run)
	$(if $(GOLDEN_DRIVERS),$(UV_RUN) python -m devtools.golden_update $(GOLDEN_DRIVERS))

# What ONLY narrows golden-update to. Set for that target alone, so `make test-goldens`
# still runs GOLDENS, and after its recipe, which devtools/check_goldens.py reads from the
# target's first line. ONLY takes precedence over a broader command-line selection.
ifneq ($(origin ONLY),undefined)
golden-update: override GOLDENS := $(filter %.tryscript.md,$(ONLY))
golden-update: override GOLDEN_RECORDERS := $(filter $(ONLY),$(GOLDEN_RECORDERS))
golden-update: override GOLDEN_DRIVERS := $(filter $(ONLY),$(GOLDEN_DRIVERS))
endif

audit:
	bash devtools/npm_audit.sh
	$(UV) --preview-features audit-command audit --frozen

lock:
	$(UV) lock

upgrade:
	$(UV) lock --upgrade
	$(UV) sync --all-groups --frozen

build:
	$(UV) build --clear --no-build-isolation
	$(UV_RUN) python -m devtools.check_distribution

verify: install lint-check test audit build

# Demo videos, made by vidtk from explorations/gui-demo's scenarios. vidtk is vendored as
# a Git submodule at vendor/vidtk for co-development (docs/dev-workflow.md, "Demo Videos").
# `vidtk` initializes it when absent and builds it from its committed lock with install
# scripts off; it never moves an existing checkout, so local edits inside vendor/vidtk are
# built as they stand. `install` builds it only when checked out. `demo-audit` audits the
# packages vidtk runs, not its development tools (SUPPLY-CHAIN-SECURITY.md, "vidtk
# Submodule").
#   make demo-check
#   make demo-audit
#   make demo DEMO=quick-macos-frame
#   make demo-render DEMO=quick-macos-frame
#   make demo DEMO=quick-chrome DEMO_FLAGS=--setup DEMO_ARGS='--set pointer.seed=9'
# `demo-prepare` readies a made demo for publishing: vidtk prepare, the README embed, and
# the offline README check. vidtk runs no `gh`; it prints the steps that publish the set.
#   make demo-prepare DEMO=quick-macos-frame DEMO_ARGS='--repo jlevy/metabrowser --tag demos'
# The README demo's GitHub steps, which vidtk leaves to this repository, on the release
# that demo.mjs's README_RELEASE names (docs/dev-workflow.md, "Publishing a Demo From a
# Release"). `release-demo` uploads its prepared set and switches the README and its
# declaration once vidtk reads every file back over HTTP. `demo-check-release` reads the
# declared set from the release.
#   make release-demo
# An explicit VIDTK_CLI uses a separate build instead of the submodule.
VIDTK_DIR := vendor/vidtk
DEMO_DEPS := $(if $(VIDTK_CLI),,vidtk)
DEMO ?=
DEMO_FLAGS ?=
DEMO_ARGS ?=
.PHONY: vidtk demo demo-render demo-review demo-check demo-audit demo-prepare release-demo demo-check-release
vidtk:
	$(if $(wildcard $(VIDTK_DIR)/package.json),,git submodule update --init $(VIDTK_DIR))
	@if [ ! -f "$(VIDTK_DIR)/node_modules/.package-lock.json" ] || [ "$(VIDTK_DIR)/package-lock.json" -nt "$(VIDTK_DIR)/node_modules/.package-lock.json" ]; then \
		(cd $(VIDTK_DIR) && npm ci --ignore-scripts && touch node_modules/.package-lock.json); \
	fi
	cd $(VIDTK_DIR) && npm run build

demo-check: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs --check

.PHONY: demo-check-ui
demo-check-ui: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs --check-ui $(DEMO) $(DEMO_FLAGS)

demo-audit: vidtk
	cd $(VIDTK_DIR) && NPM_AUDIT_SCOPE=runtime bash "$(CURDIR)/devtools/npm_audit.sh"

demo: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs $(DEMO) $(DEMO_FLAGS) -- $(DEMO_ARGS)

demo-render: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs --render $(DEMO) -- $(DEMO_ARGS)

demo-review:
	node explorations/gui-demo/demo.mjs --review --serve

demo-prepare: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs --prepare $(DEMO) -- $(DEMO_ARGS)

release-demo: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs --release

demo-check-release: $(DEMO_DEPS)
	node explorations/gui-demo/demo.mjs --check-release

# The native macOS app in apps/macos (README.md there). It needs macOS and Swift, so
# elsewhere these targets say so and succeed, and `verify` does not depend on them.
MACOS_APP_TARGETS := macos-build macos-test macos-app macos-run macos-dmg macos-release \
	macos-notarize macos-signing-check macos-check-release macos-clean macos-webkit-gate
.PHONY: $(MACOS_APP_TARGETS)
$(MACOS_APP_TARGETS):
ifeq ($(shell uname -s),Darwin)
	$(MAKE) -C apps/macos $(@:macos-%=%)
else
	@echo "$@: the macOS app builds only on macOS; skipping."
endif

clean:
	-rm -rf dist/
	-rm -rf *.egg-info/
	-rm -rf .pytest_cache/
	-rm -rf .ruff_cache/
	-rm -rf .mypy_cache/
	-rm -rf .venv/
	-rm -rf node_modules/
	-find . -type d -name "__pycache__" -exec rm -rf {} +
