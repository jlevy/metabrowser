# Makefile for easy development workflows.
# See docs/development.md for docs.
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
# The lint targets fail a branch that adds an entry to CHANGELOG.md's Unreleased section
# since its merge base with this ref; entries go in changelog.d/ (devtools/changelog.py).
CHANGELOG_BASE ?= origin/main

# Some managed agent environments export pnpm-style npm variables that npm 11
# treats as unknown configuration. Repository policy lives in .npmrc, so prevent
# those ambient aliases from adding warnings or changing command behavior.
unexport NPM_CONFIG_FROZEN_LOCKFILE
unexport NPM_CONFIG_MINIMUM_RELEASE_AGE
# A host-level publication cutoff conflicts with the repository's release-age gate in
# npm 11. Repository installs must use the reviewed .npmrc policy instead.
unexport NPM_CONFIG_BEFORE

.PHONY: default install hooks-install biome-fix browser-types format format-markdown lint lint-check test test-parallel test-serial test-chrome test-goldens test-admitted-git test-neutral audit lock upgrade build verify clean

default: install format lint test

install:
	# --locked also asserts uv.lock matches pyproject.toml and uv.toml, so a
	# stale or locally contaminated lock fails here instead of shipping.
	$(UV) sync --all-groups --locked
	npm ci

hooks-install: install
	npx --no-install lefthook install

biome-fix:
	npx --no-install biome check --write --unsafe --no-errors-on-unmatched $(STAGED_FILES)

browser-types:
	npx --no-install tsc --noEmit -p tsconfig.json
	npx --no-install tsc --noEmit -p tsconfig.legacy.json
	npx --no-install tsc --noEmit -p apps/macos/webkit-gate/tsconfig.json

# A CI job calls each test tier's target directly, so each installs first, as `test` does.
format lint lint-check test test-parallel test-serial test-chrome test-goldens test-admitted-git test-neutral audit build: | install

lint:
	$(UV_RUN) python -m devtools.lint
	$(UV_RUN) python -m devtools.public_hygiene
	$(UV_RUN) python -m devtools.check_file_type_colors --quiet
	$(UV_RUN) python -m devtools.check_tooltips
	$(UV_RUN) python -m devtools.check_supply_chain
	$(UV_RUN) python -m devtools.check_ci
	$(UV_RUN) python -m devtools.check_artifact_contracts
	$(UV_RUN) python -m devtools.check_parity
	$(UV_RUN) python -m devtools.check_plugin_deps
	$(UV_RUN) python -m devtools.check_app_contract check --against $(CHANGELOG_BASE)
	$(UV_RUN) python -m devtools.check_goldens
	$(UV_RUN) python -m devtools.changelog check --against $(CHANGELOG_BASE)

format:
	$(MAKE) format-markdown
	$(UV_RUN) ruff format src tests devtools explorations
	npx --no-install biome format --write \
		apps/macos/webkit-gate src/metabrowser/static src/metabrowser/builtin_plugins tests/dom \
		explorations \
		biome.json package.json tsconfig.json tsconfig.legacy.json

format-markdown:
	$(FLOWMARK) --auto --inplace --nobackup .

# Refresh vendored browser assets from lockfile-verified node_modules.
# Run after bumping a browser library pin in package.json; commit the
# resulting static/vendor/ changes. Tests verify manifest parity.
vendor-assets: install
	$(UV_RUN) python devtools/vendor_assets.py --write

# Check-only lint, matching CI (does not modify files).
lint-check:
	$(UV_RUN) python -m devtools.lint --check
	$(UV_RUN) python -m devtools.public_hygiene
	$(UV_RUN) python -m devtools.check_file_type_colors --quiet
	$(UV_RUN) python -m devtools.check_tooltips
	$(UV_RUN) python -m devtools.check_supply_chain
	$(UV_RUN) python -m devtools.check_ci
	$(UV_RUN) python -m devtools.check_artifact_contracts
	$(UV_RUN) python -m devtools.check_parity
	$(UV_RUN) python -m devtools.check_plugin_deps
	$(UV_RUN) python -m devtools.check_app_contract check --against $(CHANGELOG_BASE)
	$(UV_RUN) python -m devtools.check_goldens
	$(UV_RUN) python -m devtools.changelog check --against $(CHANGELOG_BASE)
	$(UV_RUN) python -m devtools.check_startup_scripts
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
# How many golden files devtools/run_goldens.py runs at a time: one per processor of a CI
# runner, which has four. tryscript runs a file's commands one after another, each in a
# process of its own. On a shared 4-processor machine at a load average near 1, the 82
# goldens and their 457 commands took 307 s one at a time and 81 s four at a time, with
# the same verdict for every file (2026-11-17); the longest file alone is 38 s.
GOLDEN_JOBS ?= 4
# devtools/run_goldens.py adds each golden's path to the command after its `--`.
RUN_GOLDENS = $(UV_RUN) python -m devtools.run_goldens --jobs $(GOLDEN_JOBS)

# In CI a skip has to belong to a tier docs/e2e-testing.md names, or the test fails:
# a reason outside them means a test the suite is believed to run did not. Locally a
# platform or an old Git may skip more, so this is on only where CI is set, or where
# the caller sets the variable; see tests/suite_gates.py.
STRICT_SKIPS := $(if $(CI),METABROWSER_STRICT_SKIPS=1)

# Workers for the parallel tier and test-admitted-git, one per logical processor. xdist's
# `auto` counts physical cores through psutil, which this project installs, and a CI
# runner's four processors can be two cores with two threads each. A shared or loaded
# machine lowers it, as in `make test PYTEST_WORKERS=2`. Measured only at three workers
# (a shared 4-processor machine) and four (CI's runners), as the fast CI plan's Phase 1
# Measurements record; a machine with more processors may want a cap.
PYTEST_WORKERS ?= logical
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
PYTEST := $(STRICT_SKIPS) $(UV_RUN) pytest -rs --durations=25 --file-durations=0 \
	$(if $(SHARD),--shard=$(SHARD))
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

test-parallel:
	$(PYTEST) -m "$(PARALLEL_TIER)" -n $(PYTEST_WORKERS) --dist loadfile --shard-by=file

test-serial:
	$(PYTEST) $(EVERY_TEST) -m "$(SERIAL_TIER)"

test-chrome:
	$(PYTEST) $(EVERY_TEST) -m "$(CHROME_TIER)"

test-goldens:
	$(RUN_GOLDENS) $(if $(SHARD),--shard $(SHARD)) $(QUOTED_GOLDENS) -- $(TRYSCRIPT) run

# The size of the suite by area, at the working tree or at the commits in REFS, and with
# LOG the time each test file and golden took in that CI job log:
#   make test-report
#   make test-report REFS="origin/main ." LOG=run.log
# docs/e2e-testing.md ("Measuring the Suite") says how each number is taken.
.PHONY: test-report
test-report:
	$(UV_RUN) python -m devtools.suite_report $(REFS) $(if $(LOG),--log $(LOG))

# Each CI job's median and 90th percentile, push to green by kind of run, and reruns, over
# the newest runs of ci.yml as gh reads them; CI_REPORT_FLAGS passes devtools/ci_report.py
# its options:
#   make ci-report
#   make ci-report CI_REPORT_FLAGS="--runs 300 --branch main --steps --save attic/ci-runs"
# docs/e2e-testing.md ("Measuring CI") says how each number is taken.
.PHONY: ci-report
ci-report:
	$(UV_RUN) python -m devtools.ci_report $(CI_REPORT_FLAGS)

# Rewrite devtools/shard_weights.json, the seconds SHARD's parts are dealt by, from the
# newest green CI run on main as gh reads its job logs; SHARD_WEIGHTS_FLAGS passes
# devtools/refresh_shard_weights.py its options:
#   make shard-weights
#   make shard-weights SHARD_WEIGHTS_FLAGS="--run 45062416967"
# docs/e2e-testing.md ("Time limits and shards") says when to.
.PHONY: shard-weights
shard-weights:
	$(UV_RUN) python -m devtools.refresh_shard_weights $(SHARD_WEIGHTS_FLAGS)

# The baseline scale benchmark that docs/scale-benchmark.md records: one run of
# devtools/bench_serving.py per size on its synthetic corpus under .bench/, then one
# Markdown table. Both sizes stay under the serving cap (INVENTORY_MAX_FILES in
# settings.py). The cold scan is skipped because no figure in the table comes from it.
# Another registered inventory provider runs as `make benchmark BENCHMARK_PROVIDER=name`.
BENCHMARK_SIZES := 100000 300000
BENCHMARK_PROVIDER ?= python
# The fdu provider runs with the `fdu` extra, which the run names so that it is installed
# whatever synced the environment last.
BENCHMARK_UV_RUN = $(UV_RUN)$(if $(filter fdu,$(BENCHMARK_PROVIDER)), --extra fdu)
.PHONY: benchmark
benchmark: | install
	@for files in $(BENCHMARK_SIZES); do \
		$(BENCHMARK_UV_RUN) python -m devtools.bench_serving --files $$files \
			--provider $(BENCHMARK_PROVIDER) --skip-cold-scan --label benchmark-$$files \
			--json .bench/benchmark-$(BENCHMARK_PROVIDER)-$$files.json || exit 1; \
	done
	@$(BENCHMARK_UV_RUN) python -m devtools.bench_serving --markdown \
		$(foreach files,$(BENCHMARK_SIZES),.bench/benchmark-$(BENCHMARK_PROVIDER)-$(files).json)

# Acquisition and store-read tests on a real Git the acquisition floor admits,
# with nothing patched. They skip on a Git below the floor. The CI admitted-git
# job builds each admitted release and sets METABROWSER_REQUIRE_ADMITTED_GIT, which
# turns that skip into a failure; see tests/admitted_git.py. A test that asks for the
# floor from a module this list leaves out fails; see tests/suite_gates.py. The list runs
# beside other workers, like the parallel tier, so the same gates fail a serial or chrome
# test in it.
ADMITTED_GIT_TESTS := \
	tests/test_git_file_ages.py \
	tests/test_git_revision_ages_routes.py \
	tests/test_git_full_clone_acceptance.py \
	tests/test_cli_live_acquire_golden.py \
	tests/test_cache_acquire.py \
	tests/test_cache_publish.py \
	tests/test_cache_store_rename.py \
	tests/test_cli_acquire.py \
	tests/test_cli_cache_acquire_golden.py \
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
	tests/test_github_pulls.py \
	tests/test_guided_review_route.py \
	tests/test_github_pull_list.py \
	tests/test_pulls_nav.py \
	tests/test_checkout_overlay.py \
	tests/test_checkout_revisions.py \
	tests/test_checkout_store.py \
	tests/test_source_ref_selector_origin_session.py \
	tests/test_cli_source_checkout_golden.py \
	tests/test_cli_checkout_store_golden.py \
	tests/test_github_checkout.py \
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
	$(STRICT_SKIPS) $(UV_RUN) pytest -rs --file-durations=25 -n $(PYTEST_WORKERS) --dist loadfile \
		$(if $(SHARD),--shard=$(SHARD) --shard-by=file) $(ADMITTED_GIT_TESTS)

# The neutral lane: the product inventory suites with every backend this process builds
# served behind tests/perturbed_provider.py's NEUTRAL perturbation (tests/neutral_provider.py):
# renamed, with split, strided, coalesced, and delayed batches, a smaller dirty-path bound,
# and short pages. A test that passes in the default tier and fails here relied on the
# shipped provider's habits, not on the contract. It is the parallel tier of these modules
# only: a serial test measures time, which the lane's delays change by design. The list is
# every module that opens an inventory through tests/inventory_harness.py and the route
# suites that drive the application lifespan's, and tests/test_neutral_provider.py holds it
# to the first.
NEUTRAL_TESTS := \
	tests/test_active_tracker_event_loop_stall.py \
	tests/test_api_folder_envelope.py \
	tests/test_api_logical_fields.py \
	tests/test_bench_engine.py \
	tests/test_browser_active_tracker.py \
	tests/test_browser_events.py \
	tests/test_browser_events_route.py \
	tests/test_browser_inventory.py \
	tests/test_browser_inventory_api.py \
	tests/test_browser_lifespan_e2e.py \
	tests/test_browser_recent.py \
	tests/test_browser_rollup.py \
	tests/test_browser_walk.py \
	tests/test_browser_watch_backends.py \
	tests/test_browser_wire_shape.py \
	tests/test_catalog_feed_server.py \
	tests/test_cli_inventory_moved_golden.py \
	tests/test_e2e_filesystem_to_sse.py \
	tests/test_file_watches.py \
	tests/test_gitignore_hierarchical.py \
	tests/test_hover_prefetch_js.py \
	tests/test_initial_tree_inline.py \
	tests/test_inventory_coordinator.py \
	tests/test_inventory_debug_route.py \
	tests/test_inventory_digest.py \
	tests/test_inventory_discovery_ended.py \
	tests/test_inventory_moved.py \
	tests/test_inventory_path_boundary.py \
	tests/test_inventory_percent_names.py \
	tests/test_inventory_provider_contract.py \
	tests/test_inventory_recovery.py \
	tests/test_inventory_rollup.py \
	tests/test_inventory_root_summary.py \
	tests/test_inventory_runtime.py \
	tests/test_inventory_seams.py \
	tests/test_inventory_walk_work.py \
	tests/test_navigation_tally_staleness.py \
	tests/test_neutral_provider.py \
	tests/test_perf_instrumentation.py \
	tests/test_perturbed_provider.py \
	tests/test_proc_browser_tree.py \
	tests/test_rollup_route.py \
	tests/test_sse_and_activity_gz.py \
	tests/test_startup_nonblocking.py \
	tests/test_tree_filter.py \
	tests/test_tree_folder_markers.py \
	tests/test_tree_groups.py \
	tests/test_tree_row_attributes_js.py \
	tests/test_treemap_rollup_decode.py \
	tests/test_zlib_transparency.py

test-neutral:
	$(PYTEST) -p tests.neutral_provider -m "$(PARALLEL_TIER)" -n $(PYTEST_WORKERS) --dist loadfile \
		$(NEUTRAL_TESTS)

# The fdu lane: the experimental fdu inventory provider, which the `fdu` extra installs,
# run where the conformance registry, the product suites, and the goldens all select it
# (METABROWSER_INVENTORY_PROVIDER=fdu). The CI inventory-fdu job runs it.
# METABROWSER_REQUIRE_FDU turns the fdu tests' skip without the extra into a failure
# (tests/fdu_lane.py), and each provider's expected differences are strict expected
# failures there (tests/provider_differences.py). Every uv run passes --extra fdu, so
# each names the environment it needs: `uv sync` without the extra, as `make install`
# runs it, and `uv run --exact` remove fdu, and a plain `uv run --frozen` only keeps it
# if it is already installed. In order: the type check of what imports fdu, which the
# default check leaves out (devtools/check_fdu_types.py); FDU_CONFORMANCE, the registry
# and fdu's own tests; FDU_TESTS, the product suites' parallel tier, every module that
# opens inventory through tests/inventory_harness.py among them (tests/test_fdu_lane.py
# checks the list); every golden; and the digest differential against python
# (tests/test_fdu_digest.py).
FDU_UV_RUN := $(UV) run --frozen --extra fdu
FDU_ENV := METABROWSER_INVENTORY_PROVIDER=fdu METABROWSER_REQUIRE_FDU=1
FDU_PYTEST := $(STRICT_SKIPS) $(FDU_ENV) $(FDU_UV_RUN) pytest -rs --durations=25 \
	--file-durations=0 -n $(PYTEST_WORKERS) --dist loadfile
FDU_CONFORMANCE := \
	tests/test_inventory_provider_contract.py \
	tests/test_inventory_seams.py \
	tests/test_fdu_provider.py \
	tests/test_fdu_image_patch.py \
	tests/test_image_projector.py \
	tests/test_provider_differences.py
FDU_TESTS := \
	tests/test_active_tracker_event_loop_stall.py \
	tests/test_api_folder_envelope.py \
	tests/test_api_logical_fields.py \
	tests/test_bench_engine.py \
	tests/test_bench_serving.py \
	tests/test_browser_active_tracker.py \
	tests/test_browser_assets.py \
	tests/test_browser_client_filestore.py \
	tests/test_browser_events.py \
	tests/test_browser_events_route.py \
	tests/test_browser_filter_ui.py \
	tests/test_browser_inventory.py \
	tests/test_browser_inventory_api.py \
	tests/test_browser_lifespan_e2e.py \
	tests/test_browser_performance_capture.py \
	tests/test_browser_recent.py \
	tests/test_browser_recent_ui.py \
	tests/test_browser_rollup.py \
	tests/test_browser_v2.py \
	tests/test_browser_walk.py \
	tests/test_browser_watch_backends.py \
	tests/test_browser_wire_shape.py \
	tests/test_cache_layout.py \
	tests/test_catalog_feed_server.py \
	tests/test_check_app_contract.py \
	tests/test_check_goldens.py \
	tests/test_check_parity.py \
	tests/test_check_startup_scripts.py \
	tests/test_checkout_overlay.py \
	tests/test_checkout_revisions.py \
	tests/test_checkout_store.py \
	tests/test_chrome_typography.py \
	tests/test_cli_acquire.py \
	tests/test_cli_api_mode.py \
	tests/test_cli_asgi_client.py \
	tests/test_cli_git_pin_golden.py \
	tests/test_cli_github_url_golden.py \
	tests/test_cli_golden.py \
	tests/test_cli_inventory_moved_golden.py \
	tests/test_cli_main.py \
	tests/test_cli_no_serve_surface.py \
	tests/test_cli_source_checkout_golden.py \
	tests/test_content_trust.py \
	tests/test_diff_browser_js.py \
	tests/test_e2e_filesystem_to_sse.py \
	tests/test_event_log.py \
	tests/test_event_log_reports.py \
	tests/test_file_watches.py \
	tests/test_file_watches_session.py \
	tests/test_git_api.py \
	tests/test_git_pin_failures.py \
	tests/test_git_pin_scaling.py \
	tests/test_git_revision_ages_routes.py \
	tests/test_git_revision_content_routes.py \
	tests/test_github_checkout.py \
	tests/test_github_comparison_recovery.py \
	tests/test_github_serve.py \
	tests/test_gitignore_hierarchical.py \
	tests/test_host_validation.py \
	tests/test_hover_prefetch_js.py \
	tests/test_html_kind.py \
	tests/test_inert_html.py \
	tests/test_initial_tree_inline.py \
	tests/test_inventory_coordinator.py \
	tests/test_inventory_debug_route.py \
	tests/test_inventory_digest.py \
	tests/test_inventory_discovery_ended.py \
	tests/test_inventory_moved.py \
	tests/test_inventory_overlay.py \
	tests/test_inventory_path_boundary.py \
	tests/test_inventory_percent_names.py \
	tests/test_inventory_provider_ownership.py \
	tests/test_inventory_recovery.py \
	tests/test_inventory_rollup.py \
	tests/test_inventory_root_summary.py \
	tests/test_inventory_runtime.py \
	tests/test_inventory_selection.py \
	tests/test_inventory_walk_work.py \
	tests/test_markdown_backslash_links.py \
	tests/test_menu_dismissal.py \
	tests/test_navigation_tally_staleness.py \
	tests/test_neutral_provider.py \
	tests/test_page_connections_session.py \
	tests/test_perf_instrumentation.py \
	tests/test_performance_loop_gate.py \
	tests/test_perturbed_provider.py \
	tests/test_plugin_content_reader.py \
	tests/test_plugin_public_api.py \
	tests/test_preview_pane_state_js.py \
	tests/test_proc_browser_tree.py \
	tests/test_pulls_nav.py \
	tests/test_python_inventory_provider.py \
	tests/test_raw_path_route.py \
	tests/test_rollup_route.py \
	tests/test_root_summary_refresh_session.py \
	tests/test_serve_holds_port.py \
	tests/test_serve_ipv6_host.py \
	tests/test_serve_pin.py \
	tests/test_shell_status.py \
	tests/test_skill_commands.py \
	tests/test_source_freshness_session.py \
	tests/test_source_kind_session.py \
	tests/test_source_ref_selector_session.py \
	tests/test_source_refresh.py \
	tests/test_source_refs.py \
	tests/test_source_session.py \
	tests/test_sse_and_activity_gz.py \
	tests/test_startup_nonblocking.py \
	tests/test_stdin_lifeline.py \
	tests/test_subtree_prefetch_viewport_js.py \
	tests/test_transitions_instrument.py \
	tests/test_tree_filter.py \
	tests/test_tree_folder_markers.py \
	tests/test_tree_groups.py \
	tests/test_tree_row_attributes_js.py \
	tests/test_treemap_rollup_decode.py \
	tests/test_tryscript_blocks.py \
	tests/test_user_guide_values.py \
	tests/test_views_models_routes.py \
	tests/test_web_performance.py \
	tests/test_zlib_transparency.py

.PHONY: test-fdu
test-fdu: | install
	$(UV) sync --all-groups --locked --extra fdu
	$(FDU_UV_RUN) python -m devtools.check_fdu_types
	$(FDU_PYTEST) $(FDU_CONFORMANCE)
	$(FDU_PYTEST) -m "$(PARALLEL_TIER)" $(FDU_TESTS)
	$(FDU_ENV) $(FDU_UV_RUN) python -m devtools.run_goldens --jobs $(GOLDEN_JOBS) \
		$(QUOTED_GOLDENS) -- $(TRYSCRIPT) run
	$(FDU_PYTEST) tests/test_fdu_digest.py

# The outer tiers nothing in CI runs. docs/e2e-testing.md ("Test Tiers") says what each
# covers and when to run it.
.PHONY: test-macos test-live-github
test-macos test-live-github: | install

# Tests that need macOS: its extended ACLs, or a case-insensitive file system. They are
# part of `make test` on a Mac and skip on Linux. Here a skip is a failure, so this
# target cannot pass on a machine that cannot run them.
test-macos:
	METABROWSER_REQUIRE_MACOS_TIER=1 $(UV_RUN) pytest -rs -m macos_tier

# Read-only smoke tests against public repositories on github.com. They need the
# network, an admitted Git, and a gh signed in to github.com.
test-live-github:
	METABROWSER_LIVE_GITHUB=1 $(UV_RUN) pytest -rs -m live_github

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
	tests/test_fsqlite_info_session.py \
	tests/test_fsqlite_tables_session.py \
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
	tests/test_inert_html.py
GOLDEN_DRIVERS := \
	tests/test_cli_golden.py \
	tests/test_cli_inventory_moved_golden.py \
	tests/test_serve_pin.py \
	tests/test_cli_cache_acquire_golden.py \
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
	tests/test_app_contract_golden.py \
	tests/test_diff_comparison_cache.py \
	tests/test_agents_mapping_golden.py \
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
