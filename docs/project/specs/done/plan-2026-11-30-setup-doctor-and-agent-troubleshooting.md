# Plan for Setup, Doctor, and Agent Troubleshooting

**Date:** 2026-11-30

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Native Setup, actionable Doctor output, and log and plugin browsing landed
in #1000 and #1029, then qualified with CLI 0.16.0 in #1036. `mb-v3ll` retains the
remaining manual troubleshooting walkthrough on a rebuilt app.
Epic `mb-u2vd` tracks implementation.

## Goal

A developer who has trouble opening a folder, using GitHub, or loading a plugin should
be able to tell which runtime and configuration Metabrowser used, which capability is
affected, and how to check that a fix worked.
A person helping them or an agent with shell access should be able to continue from the
same report.

The native app should use its own CLI for diagnostics and its own folder and file views
for logs and installed plugin sources.
Setup remains usable when the CLI has yet to be installed or cannot start.

## Where the Answers Come From

| Question | Owner |
| --- | --- |
| Which runtime and tool paths does the app use? | Native runtime discovery and the server child environment |
| Is the selected `metab` suitable for this app? | The app publishes its runtime requirement. Doctor reads it when the app is identified |
| Which Git and GitHub features does this installation support? | The CLI checks the requirements maintained alongside the code that uses each capability |
| What settings did the process use and where can they be changed? | Doctor reports effective paths, sources, and states through its existing checks |
| Where are built-in plugins installed? | The selected CLI’s plugin inventory |
| Where are the app’s logs? | Native session and logging code supplies paths to the existing open flow |

The [dependencies and Doctor plan](plan-2026-11-18-cli-dependencies-and-doctor.md)
describes the existing checks.
This plan makes their results usable for an operator who starts with a symptom and has
no knowledge of Metabrowser’s setup.

## Doctor From the CLI

A useful check identifies the thing it inspected, shows what it found, describes the
effect of a failure, and gives the next step.
Include the installed version, the applicable requirement, and the resolved executable
when relevant. Each step should be possible from a shell or have a link to a precise
installation or configuration procedure.
Give a command to copy when the install method or configuration action is known.
If that information is missing, explain what to inspect so the operator can choose a
remedy that reaches the intended installation.

| Finding | Information to report |
| --- | --- |
| Selected `metab` below the app’s requirement | The actual version and path, the app’s requirement, and the upgrade or selection step for that installation. In a standalone run, qualify any comparison by which app supplied the requirement |
| Git is missing or below a capability requirement | Separate local file browsing from Git history, remote acquisition, partial cloning, and revision file ages. Name the applicable floor or missing capability and the affected operations |
| `gh` cannot run, lacks a capability, or is signed out | Distinguish missing, outdated, and authentication or scope failures. Explain the effect on GitHub operations and provide the appropriate upgrade, sign-in, or scope action |
| Configuration, cache, or logs are unavailable | Show the effective affected location, diagnosis, feature impact, and a repair that leaves the rest of the setup intact |
| A plugin or optional facility is unavailable | Name the failing requirement and scope. A healthy local setup can still have a degraded optional integration |

Use plain `metab --doctor` for a readable report and `metab --doctor --json` for
automation. Both come from the same checks.
Keep the existing result and remedy structure and its exit semantics.
In particular, exit zero can include warnings.
A tool can pass the checks Doctor runs and still fail a later operation, so state what
was checked and qualify the result accordingly.
Doctor inspects the current setup.
It should leave files, installed tools, and credentials untouched.
It uses existing bounded probes and capability gates.
It needs no release lookup to decide whether a tool can run the required operation.

The installation guide explains where to start and links to the applicable feature
guides. The CLI help and bundled agent skill should lead directly to Doctor and that
guide. An agent identifies the failing capability, checks which executable and
configuration it is about to change, applies the appropriate remedy within its existing
authorization, reruns Doctor, then retries the operation that failed.

## Setup and Check Setup in the Native App

**Setup** contains the runtime selection, discovery results, log access, and window
restore preference. Keep the app’s selected runtime distinct from any `metab` the user’s
terminal happens to find.
A user without a usable runtime can see the requirement, rejected candidates, and how to
select or install one.

**Check Setup** shows the selected runtime’s path and version and the command the app
runs. It uses the structured output of `--doctor --json` and the same environment
construction as the server, including resolved tool directories and app-specific
context. Display the command as a copyable shell invocation and explain when a terminal
rerun might have a different environment.
Use native status colors, accessible state labels, and consistent rows for the summary,
details, and actions.
Preserve raw diagnostic output when the command fails.
Use existing native patterns for buttons, feedback, and spacing.
The JSON report is structured input for the rows, so rendering it requires no separate
syntax renderer.

The native Settings window is resizable in both dimensions and keeps its chosen frame
when tabs change or a report loads.
Its first presentation fits the usable display; `SettingsWindowController` owns the
initial size and minimum.
Each pane has one body scroller.
Path values in Setup and Check Setup keep one line with middle truncation, full native
selection and copying, and the full displayed accessible value.
Explanations and raw command or report text wrap normally.

**Copy Report** provides the app and CLI versions, selected executable, invocation,
results, and remedies together.
Tell the user that they can give the report and the failing operation to an agent.
A report may contain local paths or account names.
Allow the user to inspect it before sharing, and keep credential material and arbitrary
environment contents out of the report.
If no eligible CLI can run Doctor, Copy Report includes the app’s runtime requirement
and the existing discovery results, so an agent can diagnose the failed selection.

## Browse Logs and Plugins in Metabrowser

Open the app log folder and existing per-server log files through the native open flow.
Reuse the current event-log and file views.
The **Plugins** tab uses the selected runtime’s inventory to locate its built-in plugin
folder. Open that folder in Metabrowser through the same flow.
A path derived from the list must come from entries the CLI marks as built-in, with
agreement on their parent.
Offer explicit Finder access when no runtime is available or when a runtime cannot serve
an attempted diagnostic view.
The in-app open remains the primary action.

## Implementation and Review

One focused pull request covers this spec.
The CLI and native pieces can be developed independently.
The guided review follows an issue from startup or a failed operation through diagnosis
and verification.

- [x] `mb-o672` Make Doctor’s action and impact clear for each affected capability and
  expose the context that an agent needs.
- [x] `mb-nykv` Consolidate General and Runtime as Setup.
- [x] `mb-wbh0` Present the actual Doctor invocation, readable results, and agent
  handoff in Check Setup.
- [x] `mb-eq0l` Open logs and the built-in plugin directory in Metabrowser.
- [x] Update the setup documentation and CLI and skill discovery paths.
- [ ] `mb-v3ll` Exercise the full troubleshooting workflow using the rebuilt development
  app.
- [x] `mb-bb0d` Make native Settings resizable while keeping its frame through pane and
  report changes; exercise real AppKit window sizing and scrolling.
- [x] `mb-9rcy` Keep path values readable on one line with full selection, copying, and
  accessibility; exercise long paths at small and large window sizes.

## Verification and Rollout

- Pin healthy, degraded, and unusable cases in CLI tests and the existing Doctor golden.
  Exercise missing or outdated Git and GitHub CLI, and a CLI below the app requirement.
  Check the effect on each feature, the outputs and exit status, and shell quoting for
  paths containing spaces.
- Exercise native Settings, runtime discovery, Doctor, inventory, and local open actions
  in focused tests. Check what happens when the runtime is missing or the child process
  produces no usable report.
  Verify that the app reports the Git and GitHub executables it actually passes to its
  servers.
- Run the project’s `make verify` and macOS suites.
  Rebuild and relaunch the development app with the updated CLI. Verify that Setup and
  Check Setup open, Copy Report identifies the runtime in use, and log and plugin
  actions open the intended Metabrowser view.
  Record the exact app and CLI builds exercised.

## References

- [Installation and troubleshooting](../../../guide-installation.md)
- [macOS Settings and Check Setup](../../../guide-macos-app.md#settings)
- [CLI architecture](../../architecture/arch-cli.md)
- [Design system messages](../../../design-system-messages.md)
- [Opening from the CLI and app](../active/plan-2026-11-17-open-anything-from-cli-and-app.md)
- [Structured event log](../active/plan-2026-11-19-structured-event-log.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
