# Independent Design Review of Plugin Sources and Process Isolation

**Astra Max · November 28, 2026 · For owner discussion.** The draft and its eleven
decisions remain open.
The review uses the implementation at `5f0faf112`, the November 26 spike records, and
the upstream changes identified below.
[Design draft](../specs/active/plan-2026-11-12-plugin-sources.md) ·
[Research brief](../research/research-2026-11-12-plugin-sources.md)

## Verdict

**Proceed with one explicitly selected Python environment serving a read-only hook
through an installed `metab`. Hold automatic repository activation until the owner
decides what trusting the environment and loading its JavaScript each allow.** The spike
got a real process model and chart responses across the process boundary.
That gives a system install a credible way to use a project’s dependencies without
reinstalling Metabrowser.
It leaves two independent decisions.
An environment can execute startup code before any named provider is selected.
Once a plugin’s JavaScript enters the application page, it can request the same routes
as that page, including another plugin’s hooks.
A worker’s file and network limits address neither identity within the environment nor
privileges on the page.

For the first slice I would grant authority to the **whole approved environment**, scope
its worker to one server and subject, and keep repository JavaScript off by default.
Use the active subject and required code roots as the read set, private scratch and
cache for writes, and no network or child programs.
An unavailable backend should leave a usable built-in browser and a diagnostic.
I would require a distinct, deliberate choice to run any new source with full account or
application-page authority.

## Evidence at the Review Baseline

| Evidence | What it establishes | What remains open |
| --- | --- | --- |
| Shipping plugin loader | The server discovers plugins at import. Installed entry points can import providers, registration code, and hook handlers in process. Operator directories can supply browser code. Their Python hooks and registration are skipped. SDK 0.8 uses an equality gate. | A foreign environment needs a discovery path that never imports its code into the host. [Discovery](../../../src/metabrowser/plugin_loader/discovery.py) · [Route mounting](../../../src/metabrowser/plugin_loader/static_assets.py) · [Manifest](../../../src/metabrowser/plugin_loader/manifest.py) |
| Shipping children and app | The PDF child already requires a working sandbox for untrusted previews. SQLite pools readers with deadlines and a queue, inheriting the server environment or a copy. Markdown has a long-lived worker, a startup deadline, separate projection and render paths, and its own stop logic. The app signals the folder server’s process group. | Only the PDF path offers OS confinement here. A foreign worker adds its own interpreter, two-way host calls, and a separate process group. [PDF policy](../../../src/metabrowser/builtin_plugins/pdf/preview_isolation.py) · [SQLite readers](../../../src/metabrowser/sqlite_readers.py) · [Markdown worker](../../../src/metabrowser/diff/markdown_projection_worker.py) · [App process ownership](../../../apps/macos/Sources/ShellCore/Supervision/ServerProcess.swift) |
| Linux spike | On x86-64, kernel 6.18, Landlock ABI 7, as root, the revised backend ran an offline stand-in and the existing PDF child. The confined PNG matched the bare render. A second run exposed a missing restriction in the initial socket filter. | Ordinary users, arm64, minimum supported kernels, current downstream packages, and the production launcher remain to be qualified. [Confinement results](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-confine-2.json) · [Worker and PDF results](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-probes-2.json) |
| macOS spike | On Apple Silicon, macOS 26.5.2, the confined worker listed three downstream providers. Synthetic requests exercised nine routes, including two chart cases on one route. The recorded model, chart and six further response bodies matched their controls. The bare interpreter executed a startup write and the confined interpreter reported its refusal. | Header parity was observed at the worker frames. Browser asset execution, other workflow report routes, actual adapter parsing, distributed app privacy behavior and folder shutdown still need end-to-end evidence. [Downstream result](../../../explorations/plugin-worker-spike/results/2026-11-26-macos-downstream.json) · [Launcher and watchdog result](../../../explorations/plugin-worker-spike/results/2026-11-26-macos.json) |

The original Softschema resolver conflict was real for Metabrowser 0.12.0. The reviewed
checkout pins 0.9.1. Upstream `a853d6536` pins 0.10.0, outside the draft’s proposed
`<0.10` range, and now requires an `offer` callable for folder table sources.
Re-evaluate co-installation against real consumer bounds, and include the folder-table
offer in the migration.
The upstream comparison leaves the draft, brief, and spike unchanged.
[Reviewed dependency declaration](../../../pyproject.toml) ·
[Pinned upstream comparison](https://github.com/jlevy/metabrowser/compare/5f0faf112...a853d65368546ade3ebcc4eca6f8dcfce1d599c9)

## The Eleven Decisions

### 1. Who Supplies the Runtime

| Option | Benefit in Metabrowser | Cost or condition |
| --- | --- | --- |
| A. Install the SDK in each plugin environment | Reproduces the exact code used in a plugin’s tests. | Bounds fixes wait for consumer relocks. Co-installed plugins must agree on a version, and a checked-in directory has no installer. |
| B. Inject the host’s `metabrowser_sdk` package | One import name works in the server, worker and author’s type checker. A host upgrade delivers fixes to the runtime it ships. | Requires changing three clients, a second audited distribution, and conformance tests against the author’s minimum SDK. |
| C. Inject under `metabrowser` | The prototype ran existing imports unchanged across host and environment versions. | Captures a name a real Metabrowser may already own. Private imports and author installations can then behave differently in the worker. |

**Choose B. High confidence.** Keep one implementation of the public types, codecs and
bounds, with explicit local and worker bindings.
The trusted host must validate every request independently of code inside the worker.
For the hook slice extract the surface the verified hook needs and diagnose
unimplemented extension points.
Preserve the shipping in-process API during migration.
The prototype exercised the C spelling and a subset of the contract.
[Public Python API](../../../src/metabrowser/plugin_api.py) ·
[Spike limitations](../../../explorations/plugin-worker-spike/README.md#two-shapes)

### 2. What Trust Binds To

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Path | Survives edits and is easy to explain. | A different checkout at the same path inherits execution. |
| B. Clone, environment and providers | Worktrees can share a decision. New providers, origins, directories or privileges can trigger targeted review. | A mutable dependency or approved editable provider can change behavior under the existing grant. A token can travel with a copied clone. |
| C. Content | Suitable for a stable, high-authority deployment with infrequent changes. | Hashing all executable input in a live editable workspace is expensive and causes frequent prompts. Hashing provider files alone misses environment startup and native dependencies. |
| D. Parent folder and remote URL | One action covers a team’s clones. | The directory being evaluated supplies its remote URL. It cannot attest to its provenance. |

**Choose B for confined use.
High confidence on the clone binding, conditional on the environment rule in decision
9.** Match a canonical clone path and private token, environment prefix, resolved code
roots, approved provider set and effective permissions.
Denied paths can stay quiet after a reclone.
An unknown provider or expanded grant suspends that environment’s Python until review or
until a previous approved, immutable environment can be selected.
Ordinary updates within the approved boundary are a disclosed consequence.
Offer C later if a consumer can supply immutable artifacts or provenance.
The inode reuse and worktree findings rule out cheaper identity shortcuts.
[Clone identity results](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-probes-2.json)

A named install does not carry a standard `direct_url.json` identifying its index.
Record a verifiable lock source where available, and display unknown provenance
otherwise. Keep remote URLs informational and strip embedded credentials.
Test an editable install that moves, a direct URL replacing a named install, and a named
package whose index cannot be established.
[Python packaging specification](https://packaging.python.org/en/latest/specifications/direct-url/)

### 3. Which Environment Serves Another Folder

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Each browsed repository’s own environment | A reviewer can exercise exactly that checkout. | Repeated setup for linked worktrees. A data directory outside Git has no provider. |
| B. Clone-listed worktrees use primary code | An agent’s changes in a linked tree stay separate from the code its reviewer runs. | Branch-specific behavior requires an explicit, one-command selection. A bare clone needs a named primary source. |
| C. Explicit additional folders | Lets one trusted environment render generated data outside the checkout. | Each addition expands where it can be used. Treat access to each served folder as a separate grant. |
| D. Checked-in Python on an isolated interpreter | Enables stdlib-only hooks without creating a project environment. | Dependencies beyond the runtime or stdlib need a real environment. Import isolation alone leaves filesystem and process authority intact. |

**Choose B and C, then D when both launch paths have passed the same confinement tests.
High confidence.** Validate worktree membership from the recorded clone’s back-pointer,
handle moved or repaired worktrees explicitly, and resolve path components under
verified ownership. A scope selects eligible subjects.
A worker for one subject should not gain every other folder in the scope.
In a Git URL, pin, mirror, or `--untrusted` view, exclude clone-discovered providers.
Preserve separately authorized everywhere sources as a distinct operator choice.
For D, use the host’s verified base interpreter with `-I -S` and the injected runtime.
[Repository discovery design](../specs/active/plan-2026-11-12-plugin-sources.md#discovery)

### 4. Who Sets Up a Missing Environment

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Guess `uv sync` | A single click works on simple uv projects. | The motivating workspace needs submodule initialization and a different sync target. A wrong guess can run build code and change the checkout. |
| B. Run a declared command | Preserves the repository’s intended setup. | The command executes repository code and downloads dependencies with the installer’s authority. Plugin consent cannot authorize that operation. |
| C. Build a separate cached environment | Leaves the developer’s environment alone. | Duplicates dependencies and disk usage. It still executes build code and can omit the workspace’s actual extensions. |
| D. Report the missing providers | Works from metadata on a fresh checkout and leaves the environment under its owner’s control. | Requires the user to perform the repository’s setup. |

**Choose D. High confidence.** Show the provider or environment that is missing and link
to the repository’s documented setup as information.
Revisit B only for a demonstrated onboarding need and a separate, deliberate setup
action. Even then, use the complete project environment for the motivating workflow.
[Downstream workspace findings](../research/research-2026-11-12-plugin-sources.md#repository-plugins-today)

### 5. Agent-Facing Commands and Consent

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Rely on skill wording | No CLI change. | Future flag additions can silently widen the documented command prefix. |
| B. Create `metab-plugins` | A separate executable is easy to recognize and authorize. | Adds discovery and app-contract work and leaves edited code in an already approved primary checkout executable. |
| C. Keep a strict `metab --present` mode | Matches the exemption agents actually use and centralizes rejection of incompatible options. | Only protects the documented prefix. Presenting a previously trusted folder can use code the owner already enabled. |
| D. Require terminal or native confirmation | The user sees the proposal that is about to be written. A reviewed-set digest rejects changes between display and write. | A terminal or digest cannot establish a human’s identity against other programs running as the same account. |

**Choose C and D. High confidence.** Validate the parser’s permitted option set and
exercise reordered/conflicting arguments.
`--present` must neither create grants nor opt a one-shot source in.
Keep source and trust writes out of HTTP and ordinary page-to-native messages.
Bind `--expect` to the effective subject, code roots, providers, scopes, browser
authority and worker grants and recompute under the write lock.
A hash binds a proposal, so the native action still needs an actual confirmation.
[CLI dispatch](../../../src/metabrowser/cli/main.py) ·
[Agent command contract](../../working-with-agents.md)

### 6. Delivery Order

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Mechanism, repository trust, then migration | Designs the full lifecycle together. | Postpones feedback from a real installed plugin until after most implementation decisions. |
| B. Unblock, demonstrate hooks, migrate adapters, then add the registry | Puts real hooks through the risky boundary early. | The app cannot select them until the registry exists, even though hook-only plugins already have value. |
| C. Extract isolation, demonstrate hooks, add the registry, then adapters and repository activation | Gets a verified environment into Settings earlier and tests worker behavior before extending the SDK. | Migrating Git, `gh`, SQLite and Markdown up front can turn the first useful hook into a cross-repository refactor. |

**Choose a narrower C. Medium-high confidence.** Extract the PDF policy seam and the
supervision needed for the first worker.
Keep the existing reader pools, Git credentials, cancellation and Markdown startup
behavior covered as each later caller migrates.
Schedule a dependency-range change independently of the worker.
A backend can qualify on one platform at a time.
The app’s registered-source slice precedes adapters, and automatic repository activation
comes after the consent and browser gates.
Keep the existing installed-entry-point path for a release of real consumer parity, with
a separate Windows decision.
[Phase dependencies](../specs/active/plan-2026-11-12-plugin-sources.md#implementation-plan)

### 7. Where Sources and Decisions Live

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Configuration home | One familiar location to inspect and back up. | Synced dotfiles can transfer a grant onto a different machine with different code at the same path. |
| B. State home | Already available to the CLI and app. Local decisions fit its lifetime and ownership checks. | Clearing state removes registrations. A Finder launch and a shell with a storage override can see different files. |
| C. Repository file | Travels with the project’s declared sources. | A checkout author can change the very file that purports to authorize its code. |

**Choose B. High confidence.** Repository files may propose sources.
Authorize in a private state record under the existing lock with atomic replacement.
A shared file, unknown envelope version, or unverifiable path grants nothing.
Preserve an unknown entry when rewriting known ones and suppress only that entry if its
boundary is understood.
Revalidate before launch and bind cached decisions to the subject and registry
generation. Revocation should stop active workers, invalidate cached authority, and
trigger a clean page/server restart even during the pre-reload phases.
Test concurrent Add/Remove, a rollback to an older reader, and app/CLI state-home
divergence. [Verified home I/O](../../../src/metabrowser/home.py) ·
[App child environment](../../../apps/macos/Sources/ShellCore/Runtime/ChildEnvironment.swift)

### 8. API Version and Build Identity

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. One browser/Python SDK version | An author declares one minimum capability level. A host can explain which addition it lacks. | A change on one side can require updating manifests for consumers of the other side. |
| B. Independent versions | A stable browser-only plugin could keep loading across a Python break. | Two compatibility matrices, two change lists, and conditional manifest fields need maintenance. |
| C. Add wire-protocol negotiation to A or B | Enables independently released host and worker implementations. | The host supplies both ends today. Negotiation would create another compatibility commitment without a consumer. |

**Choose A and compare a build stamp at startup.
High confidence for this release.** Read the version before full TOML schema validation.
Normalize `0.8` to `0.8.0`, define the accepted range and errors for unsupported syntax,
and test older/newer patches and a minor break.
Give the worker a stamp derived independently from its packaged runtime files and
compare it with the running host’s build.
A mismatch must request a server restart before explicit provider registration or hook
dispatch. Check runtime artifacts in the trusted launcher if the release needs to refuse
a mixed build before environment startup code executes.
An echo of the host’s hello proves nothing.
A matching stamp diagnoses version skew and confers no trust on the worker.
Reconsider B if independent consumers experience repeated unnecessary refusals.
[Current version gate](../../../src/metabrowser/plugin_loader/manifest.py) ·
[Cargo compatibility rules](https://doc.rust-lang.org/cargo/reference/specifying-dependencies.html#caret-requirements)

### 9. Worker Sharing and the Unit of Authority

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Per server, environment and grant set | Keeps callbacks and caches attached to one root. Equal-grant plugins can share startup and memory. | Starting that environment can run code from every installed distribution under the selected grant set. Provider names give no isolation from cross-imports. |
| B. One worker per environment across servers | Reduces memory when several app windows use the same environment. | Requires a separate supervisor and root-aware isolation of caches, handles and plugin globals across windows. |
| C. Per server and plugin | Contains one plugin’s crash or slow hook and supports independent recycling. | Pays the memory cost repeatedly. Each process still sees the same environment’s startup and import inputs. |
| D. In the server | Avoids transport and startup costs. | Shares native failures, dependency selection, event-loop delays and the server’s authority. |
| E. Approve the environment as a whole | Describes the unit Python actually starts, including startup hooks, imported siblings and native modules. | Every participating provider shares its effective privileges. A user who wants different grants must separate the environments or select a smaller source. |

**Choose E now, with A’s per-server lifetime and one effective grant set per environment
and subject. High confidence.** This changes the draft’s conditional preference for A.
Show the combined requested privileges and ask before increasing them.
A package that has not registered a plugin can still execute on interpreter startup.
Isolation flags, import finders, per-provider caches and a process per provider cannot
make shared mutable files trustworthy.
A request labeled with a provider’s name cannot establish which code issued it.
Explicit separation is preferable to promising per-provider enforcement and exposing
every sibling to the largest grant.
[Python startup semantics](https://docs.python.org/3.14/library/site.html) ·
[Observed startup behavior](../../../explorations/plugin-worker-spike/results/2026-11-26-macos-downstream.json)

I would reconsider A’s per-provider grants only after demonstrating a trusted bootstrap
before the foreign interpreter, independently authorized code/dependency sets with
read-only executable inputs, and two providers with different grants.
Exercise startup code, a sibling import and a common native dependency in both
directions. Verify at the OS and host-call boundaries that neither provider can exercise
the other’s exclusive grant.
Until then, a worker name or an import guard can serve diagnostics only.

### 10. Log-Adapter Detection

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Declarative predicates for all adapters | The host classifies a file head without starting Python in another environment. One ordering controls built-ins and extensions. | The language must cover nested typed values, ambiguous matches and non-JSON text banners without becoming an interpreter. |
| B. Run code detectors in workers | Preserves arbitrary existing detection logic. | Cold process startup is on the JSONL open path. With multiple candidate environments, one file may wake several workers. |
| C. Manifest predicates for external adapters, code for built-ins | Smaller first language, preserves special cases already tested in the built-in agent plugin. | Two mechanisms with potentially different precedence and behavior on the same input. |

**Choose A conditionally.
Medium confidence.** Specify bounds for input bytes, lines, predicate depth and number;
define precedence, duplicates, malformed lines and unknown detection.
Port the five shipping detectors on positive, ambiguous and negative fixtures, including
the Gemini non-JSON banner.
Keep parsing in the owning worker with bounded batched calls, cursors, cancellation and
stream replay. Measure end-to-end file, pin and live-log paths against today’s parser on
the same machine and inputs.
If a bounded, readable grammar cannot preserve detection semantics, choose C explicitly
and retain one ordered host dispatch.
[Built-in detectors](../../../src/metabrowser/builtin_plugins/agents/adapters.py) ·
[Original parsing measurements](../research/research-2026-11-12-plugin-sources.md#the-spike-data-hooks-over-stdio)

### 11. What a Trusted Source May Do

| Option | Benefit | Cost or condition |
| --- | --- | --- |
| A. Full access | Existing plugins can use all local tools, files and credentials as before. | Each approved mutable project or dependency can exercise the owner’s account privileges. |
| B. Require confinement and approve individual needs | File, network and program authority can expand independently and visibly. The rest of the browser can work on unsupported hosts. | Requires actual backend enforcement and truthful notice for the page as well as the worker. |
| C. Offer full access in the bar when confinement is unavailable | Makes existing hooks usable on unsupported machines. | A routine trust click gives away more authority precisely where enforcement is absent. |
| D. Escalate to full for network or writes | Simple implementation and consent text. | A single scoped output or IP request becomes permission to read and modify the rest of the account. Both spikes show narrower grants are feasible. |
| E. Full access tied to content approval | Detects changes to a reviewed, immutable artifact. | Gives all of the account to code on first approval. Meaningful change detection for an environment includes its dependencies and startup code. |

**Choose B with stricter defaults.
High confidence on policy, conditional by backend.** Require effective confinement for
all *new* directory, environment and repository registrations, including per-command
sources unless the operator explicitly requests full authority.
Registration or a manifest’s `unconfined` declaration alone cannot authorize an implicit
fallback. Keep deliberately granted full authority as a separately confirmed operator
action outside the repository trust bar.
A required property unavailable at launch yields `no_sandbox` or a precise
unsupported-grant reason; show the same effective permissions in CLI, doctor and app.
Allow passive metadata diagnostics.
Page scripts and active assets need their own authority even on a host without a worker
backend.
[PDF refusal precedent](../../../src/metabrowser/builtin_plugins/pdf/preview_isolation.py)
· [Shipping threat model](../architecture/arch-threat-model.md)

## Conditions for Process Isolation

### Effective Grants and Discovery

Containment answers what the operating system and host will let a process touch.
Supervision owns launch, admission, deadlines, cancellation, logs and cleanup.
Use a policy value for the requested grants and a launch result recording the effective
backend and each enforced property.
Keep the choice of `required`, `preferred` or `none` with the caller.
Existing trusted PDF rendering can legitimately prefer confinement, while a newly
registered confined plugin requires it.
Reuse the PDF’s command-prefix seam and the reader’s bounded queue.
Preserve the Markdown worker’s warmup, thread fallback for eligible projections and
mandatory child for inert renders.
Git and `gh` can reuse process ownership without adopting a plugin’s file or credential
policy.
[PDF selection and probe](../../../src/metabrowser/builtin_plugins/pdf/preview_isolation.py)
· [Markdown worker](../../../src/metabrowser/diff/markdown_projection_worker.py) ·
[Git child tracking](../../../src/metabrowser/git/children.py)

The draft’s worker matrix allows confined subprocesses.
Its consent says a default worker cannot start programs.
The macOS default probe actually allowed both a fork and a system tool.
**Set the default to no additional programs on both backends**, with threads available.
Launch the initial interpreter under a trusted supervisor, then verify the resulting
worker cannot start a further program.
Admit a declared executable only after its resolved identity, inherited grants and
descendant cleanup are all enforceable.
Put only the current subject, necessary runtime and verified code roots in the read set.
Mark whole-directory grants as such, especially when a clone contains credentials or
unrelated data. Make all writable roots private and disjoint from executable inputs,
other sources and higher-authority workers’ bytecode or caches.
[macOS profile and controls](../../../explorations/plugin-worker-spike/confine_macos.py)
·
[Enforcement matrix in the draft](../specs/active/plan-2026-11-12-plugin-sources.md#the-enforcement-matrix)

Before consent, listing, doctor, dry run, SDK checks and the app preview should read
bounded data with the host interpreter.
Cap files, byte sizes, traversal and manifest nesting.
Validate metadata-derived paths, symlinks, editable roots and asset paths inside
approved roots before opening them.
Unknown layouts remain unresolved until approval.
An authorized locator can suggest a directory, but the host must validate it before
serving files. Explicitly gate active assets and registration imports too.
Use a controlled startup marker and an independent launch observation to distinguish no
interpreter start from an attempted write refused by confinement.
Recheck ownership of the executable chain and enclosing directories before launch,
including effective group/ACL write access.
Survey real uv and Homebrew layouts before committing to the group-writability rule.
[Metadata locator and startup controls](../../../explorations/plugin-worker-spike/README.md#probes)
· [Existing asset containment](../../../src/metabrowser/plugin_loader/static_assets.py)

Start with a minimal environment, a neutral working directory, closed inherited
descriptors, private temporary and cache homes, and only the explicit protocol and
diagnostic pipes. Proxy URLs can contain credentials.
Agent sockets, cloud credentials, loader settings, an inherited search path and
unreviewed proxy variables should be absent by default.
Resolve approved programs by verified paths.
Grant variable names separately, omit their values from discovery and logs, and elide
secrets in paths/URLs and errors.
Network permission for arbitrary IP may also reach loopback, LAN services and the local
Metabrowser server.
If the product promises external-only or destination-specific access,
use a validated broker or withhold that grant until it can be enforced.
[App-to-server environment](../../../apps/macos/Sources/ShellCore/Runtime/ChildEnvironment.swift)
· [Local-client security boundary](../../../SECURITY.md#the-served-root-boundary)

### Backend Qualification

| Platform | Recommendation | Release evidence |
| --- | --- | --- |
| Linux | Use Landlock for filesystem/domain rights and a reviewed, architecture-aware seccomp allowlist for a supported runtime profile. Prefer a maintained policy mechanism when its deployment and supply-chain costs are acceptable. A refusal list accommodates more native modules but unlisted kernel interfaces add authority. The recorded `io_uring` result changed the verdict on the initial filter. An allowlist costs compatibility work on each architecture and Python/native-library combination. | Establish the lowest feature set that enforces *all* promised properties. Kernel 5.13 introduces file rules, while later ABIs add truncation control, TCP rights and signal/abstract-socket scope. Test the actual ABI, ordinary user, architecture and policy at launch, with positive controls and denied operations. Qualify the proposed floor and current kernels on x86-64 and arm64 before claiming them. A missing feature returns an unsupported result unless an independently verified control covers it. [Linux probe](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-confine-2.json) · [Kernel’s Landlock ABI documentation](https://docs.kernel.org/userspace-api/landlock.html) |
| macOS | Keep the probed `sandbox-exec` prefix as a conditional backend. The shipping PDF implementation identifies this system launcher as deprecated, so requalify it across OS upgrades. File metadata may remain visible. For networking, the default probe refused TCP connection and UDP transmission even though socket creation succeeded. An IP grant enabled TCP, UDP and DNS with the tested Unix socket still denied. Account for necessary system libraries and services explicitly. A nested sandbox failed on the probed Mac. | In an isolated test account use the **distribution-signed installed app** and a synthetic protected file. Establish a positive control through App → server → intended child. With privacy settings held fixed, compare bare versus confined with and without the file grant. Repeat with the OS grant withheld. Record outcome, identity shown and any prompt/order. An ad-hoc hardened launcher proves one launch path. Only the distribution test can settle this product’s privacy claim. [macOS result](../../../explorations/plugin-worker-spike/results/2026-11-26-macos.json) · [Apple’s signing identity guidance](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements) |
| Windows and other unsupported configurations | Keep the pre-existing installed-entry-point behavior where it works. Disable newly discovered repository Python and new sources requiring confinement, with diagnostics. Even an explicit full grant needs a functioning worker transport. Allow separately approved page code only under the browser policy. | A Windows transport needs explicit inherited handles and a tested process owner. A Job Object can bound and terminate a process tree. Files, network and tokens require a separately verified containment design. Defer removal of the existing path until that platform has an accepted worker and migration. [Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) |

On each supported profile, a small controlled child should read an allowed fixture, fail
to read or mutate an outside fixture, write only in designated scratch, exercise the
declared network mode, start a thread, and demonstrate the selected program and
interprocess restrictions.
Include real downstream imports and a known-good PDF. Record the properties actually
tested. A launcher binary’s presence, a single refused socket, or a worker’s `ready`
reply establishes too little to label a whole environment confined.

### Lifecycle, Protocol and Limits

Give each worker group a trusted watchdog with its own server lifeline, independent of
plugin Python, the event loop and protocol reader.
The watchdog must be able to create and stop the target even when the *worker* has no
permission to start children.
Keep the lifeline write end out of worker descendants.
The server can wait on the watchdog it spawned; the watchdog can wait on its worker.
Observe owned children through OS process handles and reap them once.
A PID supplied in a protocol reply or EOF on a descriptor a descendant holds is
insufficient. Preserve process-group ownership through final signalling to avoid acting
on a reused identifier.
[App group ownership](../../../apps/macos/Sources/ShellCore/Supervision/ServerProcess.swift)
·
[Watchdog controls](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-probes-2.json)

At the installed app, wait for explicit readiness of the server, watchdog, worker and an
authorized fixture descendant.
Stop a folder normally, restart it, kill its server and repeat with the worker blocked
in native code. Check every recorded process has exited and a sibling folder still
responds. A group kill covers descendants that remain in that group.
Hold program grants until detachment is prevented or a platform-specific supervisor
demonstrably owns the entire tree.
Also verify the watchdog survives a misbehaving worker and that no denied launch leaves
a child.
[Folder supervisor](../../../apps/macos/Sources/ShellCore/Supervision/ServerSupervisor.swift)
·
[macOS watchdog evidence](../../../explorations/plugin-worker-spike/results/2026-11-26-macos.json)

Treat protocol input as foreign even when the host supplies the SDK. Bound header and
body lengths before allocation, both directions, including decoded or decompressed data.
Bind each callback to a live call, worker generation, authorized subject and content
handle. Verify its operation, paths, request size and remaining budget in the host.
Do not accept a claimed plugin name, arbitrary route or cache path as authority.
Limit nested and concurrent host calls.
Reserve capacity for cancellations and small replies and use fair chunks for large
bodies. Distinguish a late reply to a cancelled call from an unsolicited or malformed
frame. A protocol fault must settle every pending call and replace only the affected
worker.
[Proposed protocol](../specs/active/plan-2026-11-12-plugin-sources.md#protocol) ·
[Observed blocked calls](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-probes-2.json)

Answer the individual deadline first, then terminate the group after a measured grace if
work persists. Replay at most once only for operations explicitly safe to repeat after
uncertain completion.
`GET` alone does not establish a plugin hook’s side effects.
Use per-hook failure backoff, source startup cooldown, capped and continuously drained
diagnostics, bounded scratch/cache growth and limits over the whole managed group.
A resident-size poll is a delayed observation, and Linux address-space and cumulative
process CPU limits measure different things from resident bytes or time per call.
Keep recovery observable while preserving other folders’ service.
[Existing SQLite budget and queue](../../../src/metabrowser/sqlite_readers.py)

Set numeric limits from paired runs.
Alternate the same interpreter, plugin and input bare/confined, cold/warm, with machine
load and OS recorded.
Measure startup to listed and first *useful* response, handler time, p50/p95/tail
latency across representative response sizes, cancellation/replacement, peak
process-tree memory and steady memory for multiple windows.
Exercise a small call during a large reply and a long valid hook alongside an excessive
one. Measure a blocked handler separately from an unresponsive control reader.
Use those distributions to choose idle exit, heartbeat, per-call deadline, grace/hard
deadline, in-flight/queue cap, response/chunk bounds and soft/hard memory limits.
The earlier 61–121 MB worker observations and roughly 122–124 ms for 64 MiB on the Linux
runs are workload samples.
A short call behind that body waited 31 ms in one run and 153 ms in the next.
The macOS paired startup samples changed with load.
[Transport corrections](../research/research-2026-11-12-plugin-sources.md#corrections) ·
[Second Linux run](../../../explorations/plugin-worker-spike/results/2026-11-26-linux-probes-2.json)

## Browser and HTTP Authority

Make browser trust a separate decision from Python confinement.
The shell and a plugin loaded into it share a DOM, the served root’s readable routes and
the enabled same-origin actions.
An SDK wrapper, plugin name, URL prefix or caller-supplied HTTP header cannot prove
which script made a request.
The server deliberately accepts ordinary local HTTP clients without browser origin
headers, and its same-origin check admits application-page requests.
Preserve the current protections for native actions and keep source/decision writes out
of HTTP. Audit writable routes against all executable inputs, including editable roots,
environment startup files and configuration.
A direct request from another local client can also exercise a worker hook, so expose
only capabilities suitable for the server’s existing local-client trust model.
[API origin checks](../../../src/metabrowser/server.py) ·
[Native request origin checks](../../../apps/macos/Sources/ShellCore/Web/WebViewRequests.swift)
· [Shipping security model](../../../SECURITY.md)

Apply `connect-src 'self'` to pages hosting third-party scripts after testing the real
plugin UI, events and remote-session transport.
The untrusted shell already uses it and separately permits some remote images.
It limits script connections, while images, forms, navigation and other allowed
resources have their own rules.
Same-origin server-mediated actions remain available.
Never advertise this header as a guarantee that page code can only contact its own hooks
or keep data on the machine.
In the first slice keep page code disabled.
Existing trusted extension UIs can later request explicit full page authority.
If the goal is a UI that can access *only* its plugin routes, require an isolated origin
or opaque sandboxed frame with a narrowly defined, host-authorized message interface.
Test denial of direct application APIs, cross-plugin calls and native bridges while its
own intended interaction works.
Reconsider the integration cost against the three actual UIs.
[Shell CSP](../../../src/metabrowser/capabilities.py) ·
[CSP connection rules](https://www.w3.org/TR/CSP3/#directive-connect-src)

A worker hook returning an active document is a third boundary.
Have the HTTP host generate `nosniff` and a separate enforcing, scriptless CSP with an
opaque sandbox and external loads disabled for HTML, SVG and XML, on success and error.
Validate MIME, encodings, lengths, duplicate headers, methods and status.
Default unknown types to inert delivery or download.
Permit known read-only request headers, strip credentials/cookies, and prevent responses
from authorizing redirects, cookies, CORS, or injecting application-owned
`x-metabrowser-*` status.
Preserve reviewed binary, range, compression and cache behavior.
Where a hook supplies a stricter CSP, preserve that restriction without accepting
arbitrary reporting destinations.
Restrict use of data endpoints as executable script/worker/style resources as well as
direct and embedded document navigation.
[Current hook mounting](../../../src/metabrowser/plugin_loader/static_assets.py) ·
[CSP multiple-policy semantics](https://www.w3.org/TR/CSP3/#multiple-policies)

Test one downstream captured-page fixture, one active vector image, an unknown content
type and an error through the *actual HTTP endpoint*, as a top-level document, frame and
relevant subresource.
In Chrome and app WebKit, the useful preview should render with its approved inline
styles/data images while synthetic scripts, external fetches and access to the
application origin are denied, including when a hook sends no CSP or a permissive one.
Keep any change to in-process built-in header behavior separately inventoried and
released. The current downstream result verifies an HTML body and provider-supplied
headers in frames.
[HTML fixture result](../../../explorations/plugin-worker-spike/results/2026-11-26-macos-downstream.json)
·
[Raw-document precedent](../architecture/arch-threat-model.md#t2-a-browsed-file-runs-as-a-document-with-the-applications-origin)

## Names, Distribution and Repository Convention

Use `metabrowser_sdk` for imports, `metabrowser-sdk` for the distribution and
`metabrowser.isolation` for the private host implementation.
Confirm ownership and publishing permissions for the normalized package name before
advertising it. Version the SDK distribution independently of the host.
Publish a new wheel when its contents change, record the public SDK level it implements,
and pin that exact wheel version in the host.
A packaging-only patch can retain the same public SDK level.
A build stamp identifies matching artifacts even when the public API number stays the
same. Build and smoke-test both wheels together, publish the SDK first, verify its
published hashes against the reviewed artifact, lock the host to that version under the
repository’s first-party review rules, then publish and smoke-test the host from an
ordinary installed tool environment.
Test an in-place host upgrade with an old server still running.
A compatible SDK release can wait for a failed host release to be fixed.
Coordinate consumer migration only after a usable host is available.
[Supply-chain policy](../../../SUPPLY-CHAIN-SECURITY.md#audited-first-party-exceptions)
· [Publishing](../../publishing.md)

Keep `.metabrowser/plugins/` for checked-in sources and `[tool.metabrowser.plugins]` for
optional overrides. Prefer ordinary locked-environment entry points, one group per tool.
Use one precedence rule if `.metabrowser/config.toml` is also accepted, reject ambiguous
entries, and keep discovery within the verified checkout.
Treat `--plugin-env` as a one-command selection and `--plugins-add`/`--plugins-remove`
as persisted operator actions.
Reserve `--plugins-trust`, `--plugins-deny`, `--plugins-untrust` and scope changes for
explicit decisions. Define `--plugin-repo` and `--plugin-dev` as local opt-ins outside
`--present`. `--plugin-confined` can assert a required profile for scripts if that
remains useful. Defer reload and remote write flags until their lifecycle and terminal
flows exist.
Pin the chosen spellings and bad combinations in CLI, app and parity goldens
before release. Invite the workflow library to adopt the discovery convention as a
separate downstream decision after a shared fixture works.
Its participation should never block the Metabrowser slice.
[Proposed repository convention](../specs/active/plan-2026-11-12-plugin-sources.md#one-convention-for-repository-extensions)
· [App contract](../../../apps/macos/metab-contract.toml)

## Owner Decision Order and Release Gates

1. **Set the authority contract first (9, 11, 2, 5).** Choose environment-wide grants
   and the unsupported-host policy, agree whether a plugin may obtain application-page
   privileges, and decide how changed environment inputs suspend execution.
   These choices determine what the CLI and consent UI can promise.
2. **Choose the executable contract and slice (1, 8, 6).** Agree on runtime ownership,
   the public gate and mixed-build refusal, then select one read-only downstream hook
   and supported backend.
   Decide what passing its acceptance test permits shipping.
3. **Choose persistence and discovery before the app invites trust (7, 3, 4).** Decide
   registry compatibility and revocation, primary-worktree rules, explicit scope and
   setup reporting. Close the signed-app privacy and group-lifetime questions before
   enabling the native path.
4. **Choose detection before migrating adapters (10).** Include register modules, view
   offers, table-source callbacks and folder offers in the migration inventory.
   Publish the conventions and remove legacy loading only after consumer evidence.

| Milestone | Passing evidence | If it fails |
| --- | --- | --- |
| Smallest useful CLI slice | An installed `metab ROOT --plugin-env ENV --api …` serves the real workflow chart hook on a synthetic log, including a checked callback to the host. Compare status, body and relevant headers with the in-process control. Use a different supported interpreter in the plugin environment. Metadata-only listing starts zero foreign interpreters, an older/newer incompatible SDK names the refusal, and a mixed build requests restart. Unsupported extension points are named while allowed hooks work. | Ship static diagnostics independently. Keep the affected hook or platform disabled while the failing contract is corrected. |
| Confined operation on the first supported profile | Verify requested/observed grants at the OS and host boundaries, including allowed use, denied use, registration being unable to widen grants, and denied launch without a backend. A bounded malformed reply, expired callback, stuck hook and simultaneous healthy request each receive a defined outcome. The host stays responsive and cleans up the worker and its descendants under the selected policy. Record the paired latency, RSS and queue data before setting defaults. | Narrow the supported profile or use a separately installed environment. If useful hooks fundamentally need broader rights, bring the concrete missing need and its cost back to the owner. |
| One registered source in the macOS app | Settings previews and confirms the same effective source `metab` reports. The installed, distribution-signed app passes privacy, restart and descendant checks. Changing or revoking a source removes its authority from existing windows. The CLI contract declaration, golden, changelog fragment and app minimum release move together. | Keep the CLI slice usable. Scope app support only to the signed configurations and privileges demonstrated. [App contract and versioning](../architecture/arch-app-contract.md) |
| Automatic discovery and migration | Verify listed/forged/moved worktrees, reclones, external editables, missing, added and changed providers, and denied/untrusted roots. Exercise all three real providers from their own locked environments through the installed CLI and app, including outstanding report hooks, adapters, tables/offers where declared and browser assets under their chosen trust policy. Retain a release with the prior installed plugin path, track Windows separately, and use real multi-window memory and startup data before considering cross-server workers. | Keep explicit sources available. Separate environments, an isolated browser interface, a different backend floor, or a smaller adapter grammar each has an identifiable test that would justify changing this recommendation. |

The macOS spike and the plugin-source epic give these gates a starting point.
They remain proposed acceptance criteria for a production implementation.
[Recorded spike scope](../../../explorations/plugin-worker-spike/README.md#results) ·
[Draft testing strategy](../specs/active/plan-2026-11-12-plugin-sources.md#testing-strategy)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
