# Documentation Refactor

**Date:** 2026-12-02

**Status:** Complete.
[#1034](https://github.com/jlevy/metabrowser/pull/1034) delivers the manuals, installed
help, and UI walkthrough.
[#1044](https://github.com/jlevy/metabrowser/pull/1044) reconciles plan and bead status.

## Overview

Metabrowser gives people and coding agents a shared way to inspect live files, logs,
structured data, Git revisions, and pull requests.
Its documentation should give a first-time visitor a quick way in, explain the product’s
design, and put workflows, formats, and implementation details where each reader can
find them.

The earlier
[documentation reorganization](../done/plan-2026-11-14-documentation-from-first-principles.md)
established one owner per fact, link checks, and stable paths.
Keep those rules.
Reassign material by audience, ownership, and what causes it to change.
Preserve existing explanations, examples, edge cases, and links as the material moves.

## Goals

- Give newcomers a short path from the README to a working command and the right docs.
- Give the product’s purpose, principles, motivation, and tradeoffs a top-level design
  document distinct from the architecture overview.
- Make version-matched operational help discoverable from an installed `metab` and use
  the skill to route agent tasks to that help.
- Give Guided Pull Requests a standalone guide with its authoring workflow and exact
  specification for both PR and stack guides.
- Separate extension contracts, current implementation, and contributor procedures so
  each can be maintained with the changes it describes.

## Scope

The refactor reorganizes and verifies documentation.
The CLI help work adds a way to read the manuals.
Existing modes, routes, formats, and UI behavior retain their semantics.
Feature fixes discovered during the migration are tracked separately.
Dated plans, research, and release records keep their original prose.
Links to current manuals follow the moves.

## Ownership and Source Map

| Reader’s job | Destination | Existing material to start from |
| --- | --- | --- |
| Orient on arrival | Root README and a short docs index | README introduction, quickstart, and Documentation section, plus the setup entry points in [Installation](../../../guide-installation.md) |
| Learn the interface | [UI Walkthrough](../../../guide-ui-walkthrough.md) | The Files, Commits, and Pulls references, existing screenshots, and the [captured walkthrough scenario](../../../../explorations/gui-demo/scenarios/walkthrough.vidtk.md) |
| Understand why Metabrowser works this way | [Metabrowser System Design and Principles](../../../metabrowser-system-design.md) and the installed `design` help topic | The original README motivation, the product goals supplied during review, and the source, view, and runtime boundaries in the current architecture |
| Operate Metabrowser from an agent | Installed CLI topics and a short dispatch skill | [Command Line](../../../reference-cli.md), the [Metabrowser skill](../../../../skills/metabrowser/SKILL.md), and the operating recipes in [Working With Agents](../../../guide-working-with-agents.md) |
| Understand user-visible behavior and data | [Metabrowser Concepts](../../../metabrowser-concepts.md) and focused feature references | The product vocabulary in [Open Modes](../../architecture/arch-open-modes.md) and [Views, Models, and Routes](../../architecture/arch-views-models-routes.md), plus [Browsing Files](../../../reference-files.md), [Browsing History](../../../reference-git-history.md), [Reviewing Pull Requests](../../../reference-plugin-github.md), and the [Design System](../../../design-system.md) |
| Extend Metabrowser | Plugin quickstart and SDK reference | [Plugin Authoring](../../../plugin-sdk-reference.md), [Adding a Programming Language](../../../plugin-adding-a-language.md), and extension-facing material in the [Plugin System](../../architecture/arch-plugin-system.md) |
| Change Metabrowser internals | [Metabrowser Technical Architecture](../../../metabrowser-architecture.md) and `arch-*` references, including `arch-plugin-<name>*` for plugin ownership | The [subsystem index](../../README.md#architecture) and implementation notes currently carried by product guides and the Design System |
| Build, test, and release | Contributor entry point and project procedures | [Development](../../../dev-workflow.md), [End-to-End Testing](../../../dev-e2e-testing.md), [Publishing](../../../dev-publishing.md), the [Mac app build guide](../../../../apps/macos/README.md), and [AGENTS.md](../../../../AGENTS.md) |

The README summarizes the use cases and goals.
The concepts guide connects product vocabulary to worked examples over the same files
and revisions.
The design principles explain the product’s place alongside file managers,
editors, and agent desktops, and trace each goal to choices in the product.
Architecture follows requests and data through the code.

The walkthrough owns first-use actions across tabs.
Feature references own view behavior, data sources, freshness, partial results, and
unavailable data. Agent workflows give the CLI counterparts.
Shared rules for tokens, controls, accessibility, icons, and reader messages belong in
the design system.

## Migration Method

1. Start from a fresh `origin/main`. Before editing a document, map each affected
   heading to its destination and identify incoming links, including fragments cited by
   released help, installed skills, and historical records.
2. Move complete sections verbatim wherever possible.
   For a split, compare the moved text against the source at the branch base.
   Record any changed headings, relative links, or index entries separately from prose
   changes. Keep small forwarding sections at referenced paths and anchors as needed.
3. In a separate reviewable change, edit only to close an identified gap, fix a verified
   error, or join relocated sections.
   Check behavior against code, schema, or golden evidence.
   Preserve caveats and examples during consolidation, and point duplicated facts to
   their owning section.
4. Run the documented checks after each slice.
   Review the before-and-after section inventory and the diff before adding the next
   slice.

## Implementation Plan

### Phase 1. Extract Guided Pull Requests

Move the Guided Review and stack guide sections out of Reviewing Pull Requests, keep
their old anchors as links, and index the extracted guide.
Pick this slice because it exercises one public artifact, agent authoring, and UI
interpretation. Keep the first change mechanical apart from navigation, with further
editorial changes clearly visible.

Make a focused second pass over the guide to put a minimal example first and verify the
specification. Cover the `Collection/v1` envelope and both fence carriers, comparison
pins, required fields, ordering and grouping, all four reference forms, validation,
freshness, and the CLI verification commands.
Label authoring advice separately from parser requirements.
Use the
[compiled schema](../../../../src/metabrowser/builtin_plugins/github/collection-v1.schema.yaml)
and [parser](../../../../src/metabrowser/builtin_plugins/github/guided_review.py) for
the exact contract and test the examples with the production parser.
Keep proposed collection carriers in project material.

Give stack comparison semantics a home in the Pull Requests and Stacks feature
reference. The
[partial stack overview change](https://github.com/jlevy/metabrowser/pull/1032) is the
migration case. Verify the explanation against the current comparison code.
Keep comparison identity and path attribution details with the GitHub subsystem.

### Phase 2. Establish the Entry Points and Installed Help

Create the concise orientation and product design entry points.
Reuse the existing introductory and design prose in their new homes and link out to
Concepts, Architecture, and extension docs.

Bundle the CLI manuals and feature references used by ordinary operators.
Discover topics from `metab --help`, with short descriptions and approximate sizes.
Keep raw Markdown available for agents and readable output for a terminal.
Use an explicit flat option so positional targets such as a directory named `help` keep
their meaning. Use the same Markdown sources for GitHub readers and installed help.
Prefer a single topic registry for CLI discovery and skill routing.
Port the PR and guide workflows first, then shorten the skill as the corresponding
topics ship.

### Phase 3. Reorganize the Remaining References

Move file browsing, Git history, and agent-session explanations into feature references,
distinguishing agent-operated Metabrowser workflows from browsing agent history.
Extract plugin onboarding from the SDK reference and route loader internals to
Architecture. Move feature-specific state and rationale out of the Design System one
subsystem at a time.
Consolidate build, verification, and release procedures at the contributor entry point.
Keep active design proposals and dated evidence under the project index.

## Verification and Rollout

- Use the existing documentation checks for links, fragments, reachability, and the
  shared footer. Preserve links from released help and skills.
  Where relative paths are shipped, check them in the installed document set as well as
  in the checkout.
- Use Git to confirm a mechanical extraction preserves the source passages.
  Review the subsequent edits against the schema, parser, routes, and current UI
  behavior.
- Exercise help discovery from an installed wheel without a checkout or network.
  Confirm that the output identifies its topic, can be piped as Markdown, and leaves
  normal `ROOT` invocation intact.
- Run `make verify` before handing off each PR. Keep the branch reviewable by landing
  only complete, independently navigable slices.

## References

- [Common Documentation Guidelines](https://github.com/jlevy/practical-prose/blob/main/docs/common-doc-guidelines.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
