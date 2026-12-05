# Native Package Lifecycle Observation Diagnosis

Status: corrected observation prepared for independent review; this attempt has not
launched. This fills the package-level gap in the existing macOS unit/live tests and ad
hoc packaging rehearsal: launch the actual release-variant app, open one public local
folder through LaunchServices, verify its server, and request an orderly AppKit quit.
It is not a performance run or a release qualification, and does not change exp-152’s
hold.

## Evidence for a Distinct Attempt

Run `47473029318` remains refused after its server-announcement observation timed out.
Its authenticated event log contains 99 records from server PID 3905, beginning with
`server.start` for the exact fixture and development CLI, followed by successful shell,
identity, tree, progress, and browser asset requests.
The requested runtime and folder therefore did start serving; their process ownership
and orderly shutdown were not established by that attempt.
Its controller wrote an empty predicted `server.log` and used fallback app quit.
The old `server_still_running: false` field represented an unavailable parsed child, not
an observation that PID 3905 or its group had disappeared.

The observer duplicated a product path calculation incorrectly.
For the same directory URL, Foundation’s legacy `.path` removes the trailing slash,
whereas `.path(percentEncoded: false)` retains it.
`AppDelegate.request` constructs the directory URL, `ServerLog.fileName` hashes its
decoded path, and `CLIServeLaunch` sends that decoded path as the root argument.
The old controller hashed the legacy path and required it in the command.
It predicted `fixture-246036ba.log`; the product algorithm yields `fixture-d08131c3.log`
for the recorded fixture.
The actual first-run native log name was not retained, so the diagnosis combines a
reproduced observer defect with the independent event-log proof of a serving runtime.
The correction uses the decoded directory path for log identity and the exact command
argument, while continuing to require the canonical no-slash path in Python’s `Serving`
announcement. It does not accept arbitrary trailing slashes, paths, runtimes, or log
files.

A local read-only replay verifies the first attempt’s retained hashes; that replay and
its output stay outside the remote source bundle.
The authenticated original GitHub artifact retains the operational evidence.
The controller’s offline self-test proves the Foundation path distinction and rejects
the old command spelling.
The new attempt retains additional observations described below without weakening its
HTTP, PID, listener, window, quit, or process-group checks.

## Exact Inputs and Invocation

The workflow reuses the app already produced by run `47469200684`, artifact
`15911705105`, from source `a9685d185fa591f4a9011fcf1ff633c82c01df51` and tree
`13b413e39f0e33c936917b74e1c06b0aa8369607`. The outer archive, nested app archive,
executable, source commit, tree, bundle ID, variant, and existing ad hoc signature are
checked before launch.
Their pins live in the workflow and `run.sh`. No app rebuild, signing, notarization,
tag, or publication is performed.
The source checkout installs its committed locks with the prior native workflow’s
toolchain and `make install` to provide the exact development CLI reported by that
rehearsal. This is source-identical runtime qualification; rebuilding its development
environment does not claim a byte-identical Python interpreter or environment.

Stage this complete directory at `.github/native-lifecycle-diagnosis/` and duplicate the
unchanged workflow at `.github/workflows/cli-0170-native-lifecycle.yml`. The copy inside
the directory remains a manifest input.
The workflow uses a separate checkout for the pinned app source.
Its single hosted invocation is:

```shell
bash diagnostic/.github/native-lifecycle-diagnosis/run.sh \
  "$PWD/candidate" \
  "$RUNNER_TEMP/native-lifecycle/application/Metabrowser.app" \
  "$RUNNER_TEMP/native-lifecycle/evidence"
```

The only dependencies beyond the prior reviewed locked CLI setup are macOS’s
AppKit/Foundation/CryptoKit, Xcode’s Swift compiler, and installed system `ps`, `lsof`,
`curl`, `codesign`, `ditto`, `plutil`, and the hosted GitHub CLI. The app’s existing
byte identity is verified before any launch.
The GitHub token is scoped to archive download and unset before extraction or execution.

## Admission and Evidence

Both run-only entry points require `GITHUB_ACTIONS=true` and
`RUNNER_ENVIRONMENT=github-hosted`; the offline parser self-test remains available.
`Lifecycle.swift` refuses local application launch and existing app instances, native
preferences, logs, or saved-session state.
The fresh hosted account owns all native state created by this one invocation; no
existing state is reset or deleted.
It opens a newly created plain folder containing one fixed public text file.
Explicit `METABROWSER_METAB`, config, cache, state, record-recent, and
temporary-directory settings accompany the launch.
The app’s child allowlist forwards config, state, and record-recent, but **does not
forward the cache override** in this source.
Ordinary local-folder browsing does not initialize the repository cache
(`src/metabrowser/home.py`); this rehearsal makes no clone or cache operation.
The parent cache setting is retained as requested, without claiming child cache
isolation that the product does not provide.
Native logs and preferences use the disposable runner account’s standard locations.
Before launch, `prelaunch-state.json` retains the empty-state checks, both Foundation
home-directory results, runtime executable identity, fixture URL, command spelling, and
expected log filename.
Supplemental observation errors are recorded separately; the original fresh-state
admission checks still apply.

The controller uses `NSWorkspace.open(_:withApplicationAt:configuration:)`, with
new-instance creation and app substitution disabled, to deliver the folder URL. It
validates the returned `NSRunningApplication` bundle URL, bundle ID, and PID. The unique
folder log must identify one launch with the exact CLI path, fixture, and standard
`--exit-on-eof` arguments.
The child’s current parent PID must be the returned app PID, its process group must
equal its PID, and its only TCP listener must be the announced loopback address.
The controller retains its process start/command identity before considering it eligible
for cleanup. At launch, during the same bounded announcement wait, before quit, and
before and after cleanup, `owned-processes.jsonl` retains the exact app and descendant
PID, parent PID, process group, start time, and command.
It remembers a previously observed process only while that start/command identity still
matches; samples authorize no signals.
The fresh native logs directory is retained before and after cleanup, with a bounded
regular-file check and a directory index.
The expected product-named log remains the only input to the single-launch admission
checks.
The wrapper starts a subsystem-filtered unified app log before launch and retains
its PID/start/command identity, output, errors, and exit status.
Unavailable unified-log capture records capability, output, error, and exit receipts
while the core lifecycle proceeds.
Its cleanup signals only the same observed collector identity; no logging settings or
privacy permissions change.
Collector cleanup is bounded; an unobserved exit is recorded without waiting
indefinitely or adding signal authority.
Supplemental process, state, or native-log capture errors cannot override completed core
acceptance when its required receipts remain intact.
An unavailable parsed child is recorded as unknown rather than as proof that no server
remains.

The announced entry page, raw fixture route, and tree route must return HTTP 200 without
redirects; raw bytes must match the fixture and the tree must contain its name.
An on-screen normal window belonging to the exact app PID must exist.
These checks prove a launched window backed by a browsable server, not WebKit DOM
rendering, pixel appearance, keyboard interaction, or a human visual inspection.

`NSRunningApplication.terminate()` requests a normal quit; its Boolean result only
acknowledges sending the request.
Within the same quit timeout, the controller runs the main run loop while waiting for
`isTerminated`, the exact server PID to disappear, and the verified server process group
to be absent: read-only `kill(-server.pid, 0)` must return `-1` with `ESRCH`. Permission
errors do not prove absence.
The last normal-quit group probe and the final post-cleanup probe retain their result,
error, and absence verdict separately, including on refusal.
It then requires the supervisor’s SIGTERM and stopped receipts, no logged SIGKILL
escalation, an expected exit status, and connection refusal at the former origin.
The source supervisor always performs a final process-group sweep after the leader
exits; the rehearsal distinguishes that normal implementation from a leader that needed
a logged SIGKILL timeout escalation.
The relevant actual APIs were checked in the installed SDK’s `NSWorkspace.h` and
`NSRunningApplication.h`, and the product behavior in
`AppDelegate.applicationShouldTerminate`, `CLIServeLaunch`,
`ServerSupervisor.terminate`, and the manual QA’s “Servers and the Runtime” section.

Failure retains the completed log and receipts.
Only the returned verified application (or one exact-path, newly launched instance
recovered after callback timeout) and a previously verified server identity are eligible
for bounded fallback cleanup.
Group signals still require the exact live leader identity; an orphan group is recorded
as a refusal and is not signaled by the controller.
Fallback cleanup is a refusal, never a successful quit.
There is one attempt, no replacement, and no removal of evidence or application state to
enable another attempt.
No broad process killing, Accessibility permission, TCC changes, AppleScript, display
setting changes, or local app interaction is used.

`lifecycle.json`, `server.log`, HTTP bodies/headers, controller stdout/stderr/exit,
runtime identities, original signature checks, tool versions, source scripts, and a
complete evidence manifest are retained unconditionally where available.
A refusal before controller admission may have only stderr/exit and setup receipts;
missing lifecycle evidence is not a pass.
LaunchServices/Gatekeeper refusal, unavailable window-server capability,
trusted-executable rejection, dependency setup failure, and product shutdown failure
remain distinct in those receipts.
The outer job and launch step are bounded; a runner/job hard cancellation can prevent
in-process cleanup and is incomplete evidence.

## Local Validation

Run `node smoke.cjs` and `bash -n run.sh` without launching an app.
Swift type checking and the compiled controller’s `--self-test` exercise receipt
parsing, duplicate-launch refusal, wrong runtime/origin refusal, and clean versus
forced/wrong-PID/failed-exit shutdown receipts, and group absence versus presence or
permission failure. The path self-test includes a command with the product’s directory
slash and a canonical stdout path, and rejects a legacy no-slash command.
The self-test exits before AppKit launch or workspace inspection.
These checks establish preparation correctness only; the real package path remains
unobserved until the reviewed hosted attempt completes.
The existing broader native suite and repository verification are not rerun for this
ignored rehearsal bundle.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
