import AppKit
import ShellCore
import os

/// This build: its name, its variant, its bundle identifier, which keeps its settings
/// and recents apart from the other variant's, and the log and session folders, named
/// for the app, that both variants share.
nonisolated let appIdentity = AppIdentity.current

nonisolated enum AppLog {
    static let subsystem = appIdentity.bundleIdentifier
    static let app = Logger(subsystem: subsystem, category: "app")
    static let server = Logger(subsystem: subsystem, category: "server")
}

/// App lifecycle: the runtime, the folder sessions, the menus, and quitting.
final class AppDelegate: NSObject, NSApplicationDelegate {
    private let settings = RuntimeSettings()
    private lazy var recentFolders = RecentTargetsMenu(
        setup: { [weak self] in self?.operations.launchableSetup() },
        open: { [weak self] in self?.requestRecent($0) },
        clearPortHints: { [weak self] in self?.stickyPorts.clear() })
    /// The folder chooser each window's title opens (`FolderChooser`).
    private lazy var folderChooser = FolderChooserMenu(
        openFolders: { [weak self] in self?.folderWindows.chooserFolders(for: $0) ?? [] },
        recent: { [weak self] in self?.recentFolders.listed() ?? [] },
        choose: { [weak self] in self?.choose($0, in: nil) },
        hasBackgroundFolders: { [weak self] in self?.folderSessions.contains(where: \.isInBackground) ?? false },
        closeBackgroundFolders: { [weak self] in
            AppLog.app.info("closing every folder open in the background")
            self?.folderWindows.closeBackgroundFolders()
        })
    /// View > Switch Folder…, the chooser's keyboard route (`FolderSwitcher`), made the
    /// first time it opens (`showSwitchFolder`).
    private var switchFolderPanel: SwitchFolderWindowController?
    private let launchGate = LaunchGate()
    /// Already-cached repository mirrors (`LaunchLane.repositories`), whose servers bind
    /// promptly without cloning (`gate(for:)`).
    private let repositoryLaunchGate = LaunchGate()
    /// Uncached repositories performing a first clone (`LaunchLane.cloningRepositories`),
    /// kept behind a gate and port walk of their own so a slow cold clone never blocks
    /// launching a cached mirror or a local folder (`gate(for:)`).
    private let cloningLaunchGate = LaunchGate()
    private let runtimeModel = RuntimeModel()
    /// Settings > Plugins, kept while the window is closed, so reopening it lists them at once.
    private let pluginList = PluginListModel()
    /// The runtime, and the folders waiting for one. `runtimeModel` only mirrors it.
    private lazy var selection = RuntimeSelection(settings: settings, setup: settings.usable(in: .live(saved: nil)))
    /// The window each waiting folder was asked to open in (`request(_:into:)`).
    private var waitingWindows = WaitingWindows<BrowserWindowController>()
    /// The recent or project-menu repositories the user chose that still wait in RuntimeSelection.
    private var waitingRecentRepositories: Set<URL> = []
    /// Opens an external web page; tests replace this to verify dispatch without launching a browser.
    var openExternalURL: (URL) -> Void = { NSWorkspace.shared.open($0) }
    /// Overrides opening a canonical GitHub repository mirror window in tests.
    var onOpenRepositoryMirror: ((URL) -> Void)?
    /// The searches, rechecks, and choices that change `selection`, and what follows each.
    private lazy var operations: RuntimeOperations = {
        let settings = self.settings
        let operations = RuntimeOperations(
            selection: selection,
            work: RuntimeOperations.Work(
                discover: { await RuntimeDiscovery.discover(.live(saved: settings.load()?.runtime)) },
                validate: { path, source in
                    let fingerprint = FileFingerprint.of(path)
                    return (fingerprint, await RuntimeDiscovery.validate(path, .live(saved: nil), source: source))
                },
                tools: { [weak self] in
                    RuntimeDiscovery.resolveTools(
                        in: .live(saved: nil), loginPath: self?.lastLoginPath, keeping: $0)
                }))
        operations.onChange = { [weak self] in self?.presentRuntime() }
        operations.onStart = { start in
            if case .recheck(let path) = start {
                AppLog.app.info("\(path, privacy: .public) changed; checking its version again")
            }
        }
        operations.onFinish = { [weak self] in await self?.finished($0) }
        operations.onRefusal = { path, reason in
            AppLog.app.error(
                "not starting a server from \(path, privacy: .public): \(reason, privacy: .public); checking it again")
        }
        return operations
    }()
    /// Open folders by canonical path and repositories by canonical URL
    /// (`SessionRoot.key`: one session, and so one server, per root), plus the sessions of
    /// closed windows whose servers are still stopping.
    private let sessions = ServerFleet()
    /// Open at launch to prune expired and legacy entries even with no windows.
    private let stickyPorts = StickyPortStore(
        directory: appIdentity.supportDirectory(), inherited: ProcessInfo.processInfo.environment)
    private lazy var folderWindows = FolderWindows(
        store: SessionStore(directory: appIdentity.supportDirectory()),
        openSessions: { [weak self] in self?.sessions.openServers.compactMap { $0 as? FolderSession } ?? [] },
        session: { [weak self] key in self?.sessions[key] as? FolderSession })
    /// Set when a launch found no runtime, so the last session is restored once one is.
    private var restoreAfterDiscovery = false
    /// Metabrowser > Settings…, made the first time it is shown and kept.
    private var settingsWindow: SettingsWindowController?
    /// Governs when the non-modal startup CLI setup prompt opens, defers behind
    /// `LaunchLocationNotice`, or closes without stacking over Settings.
    private var startupPromptPolicy = StartupPromptPolicy()
    /// Non-modal startup prompt shown when launch discovery finds no usable `metab`.
    private var cliSetupPromptWindow: CLISetupPromptWindowController?
    /// The last standard About panel shown, ordered out before opening a refreshed one
    /// when the connected `metab` CLI version changes (`close()` on AppKit's standard
    /// About panel crashes on the next run-loop turn).
    private weak var aboutPanel: NSWindow?
    private let checkSetupModel = CheckSetupModel()
    private let updatesModel = UpdatesModel()
    private let welcomeStore = WelcomeStore()
    private var hasStartedStartupUpdateCheck = false
    private var suppressNextUpdatesAutoCheck = false
    private var signalSources: [any DispatchSourceSignal] = []
    private var showPanelAfterDiscovery = false
    private var showPanelAfterRestore = false
    private var reachability: SystemReachability?
    private var isTerminating = false
    /// Set once a quit has begun stopping the servers, so a link that `metab` resolves
    /// after that starts none.
    private var isQuitting = false
    /// The GitHub links waiting for `metab` to resolve them, one at a time.
    private var links = LinkQueue()
    /// The repositories a link may clone, and the questions about the rest, which wait
    /// beside the queue.
    private var clones = CloneQuestions()
    /// What the links since the last alert could not open, said once the burst has ended.
    private var linkProblems = LinkProblems()
    /// Whether a clone question or the problems alert is up: one at a time.
    private var isShowingLinkModal = false
    private weak var cloneQuestionAlert: NSAlert?
    /// File > Open URL…, made the first time it is chosen and kept: it starts empty each
    /// time it comes on screen.
    private lazy var openURLWindow = OpenURLWindowController(
        onOpen: { [weak self] in self?.checkEnteredLink($0) },
        onDrop: { [weak self] in self?.stopCheckingEnteredLink($0) },
        onRecovery: { [weak self] in self?.performSetupRecovery($0) })
    /// The panel's one request, waiting for its own dry run / cache lookup or for a runtime to check it.
    private let enteredLinkCheck = OpenURLSubmissionRunner()
    private var waitingEnteredLink: OpenURLPanel.Request?
    private var hasPendingEnteredLink: Bool { enteredLinkCheck.isActive || waitingEnteredLink != nil }
    /// The runtime's file, or where `metab` may appear while there is none.
    private var watch: SetupWatch?
    private var watchedRuntime: Runtime?
    private var watchedPaths: [String] = []
    private var isOfferingRestart = false
    /// The login shell's `PATH` from the last search that read it, for locating uv.
    private var lastLoginPath: [String]?
    private var guideRequests = 0

    // MARK: - Lifecycle

    func applicationWillFinishLaunching(_ notification: Notification) {
        // Before the menus, which AppKit would otherwise give its tab items.
        BrowserWindowController.refuseTabs()
        NSApp.mainMenu = MainMenu.build(appName: appIdentity.name, recentFolders: recentFolders)
        installTerminationSignals()
        presentRuntime()
        // AppKit delivers launch folders (`open -a`, Open With) after this method and
        // before applicationDidFinishLaunching. Marking the search as running now makes
        // such a folder wait for it, instead of opening Settings as if none was found.
        // Restoring now puts the last session's windows behind any such folder.
        if selection.setup == nil {
            restoreAfterDiscovery = true
            beginDiscovery()
        } else if let runtime = selection.setup?.runtime,
                  !runtime.isCurrent(fingerprint: FileFingerprint.of(runtime.executable)) {
            // A saved runtime whose file changed, or whose version this build does not
            // accept, is checked before the restored folders start it.
            restoreAfterDiscovery = true
            beginRecheck()
        } else {
            restoreLastSession()
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        startupPromptPolicy.launchNoticeWillShow()
        LaunchLocationNotice.showIfNeeded()
        handleStartupPromptAction(startupPromptPolicy.launchNoticeDidClose())
        FolderPage.sweepOpenedCopies()
        if folderSessions.isEmpty {
            WebViewPrewarmer.shared.warm { FolderPage.makePrewarmedWebView() }
        }
        if let setup = selection.setup {
            AppLog.app.info("using saved runtime \(setup.runtime.executable, privacy: .public)")
            openPendingFolders()
        }
        // Only run the startup update check once the saved runtime is verified launchable;
        // an outdated or modified saved binary waits for `beginRecheck()` / `adopted(_:)`.
        if let launchable = selection.launchableSetup {
            beginStartupUpdateCheckIfNeeded(setup: launchable)
        }
        startWatching()
        startReachability()
    }

    private func startReachability() {
        let monitor = SystemReachability(
            onTransition: { [weak self] transition in
                self?.broadcastConnectivity(transition)
            },
            onRecheckFailures: { [weak self] in
                self?.recheckFailuresAfterReconnect()
            })
        monitor.onAvailable = { [weak self] in self?.warmFontsIfNeeded() }
        reachability = monitor
        monitor.start()
    }

    /// Pushes a reachability or wake hint concurrently to all running managed servers via
    /// `POST /api/source/connectivity`, and checks health of visible sessions after wake.
    private func broadcastConnectivity(_ transition: ConnectivityTransition) {
        guard !isQuitting else { return }
        let serving = folderSessions.compactMap { session -> (session: FolderSession, origin: URL, authorization: WebAuthorization)? in
            guard let target = session.servingOrigin else { return nil }
            return (session, target.origin, target.authorization)
        }
        guard !serving.isEmpty else { return }
        let payload = transition.payload
        let client = ConnectivityClient()
        let targets = serving.map { (origin: $0.origin, authorization: $0.authorization) }
        Task {
            await withTaskGroup(of: Void.self) { group in
                for target in targets {
                    group.addTask {
                        _ = await client.notify(
                            baseURL: target.origin,
                            payload: payload,
                            authorization: target.authorization)
                    }
                }
            }
        }
        if payload.reason == "wake", payload.hint == .online {
            for entry in serving where !entry.session.isInBackground {
                Task { _ = await entry.session.checkHealth() }
            }
        }
    }

    /// Retries open repository sessions whose start failed with a reconnect-recoverable
    /// failure (`ServerFailure.rechecksOnReconnect`), leaving healthy and permanently failed
    /// windows untouched.
    private func recheckFailuresAfterReconnect() {
        guard !isQuitting else { return }
        folderSessions.forEach { $0.recheckAfterReconnect() }
    }

    /// Coming back from Terminal, where an install or upgrade most likely ran.
    func applicationDidBecomeActive(_ notification: Notification) {
        lookForRuntimeChanges()
        // And where `metab` may have served a folder, which File > Open Recent then lists.
        recentFolders.refresh()
        // And where a GitHub sign-in may have been fixed: a repository whose start failed on
        // GitHub starts again, and no other window changes.
        sessions.openServers.compactMap { $0 as? FolderSession }.forEach { $0.recheckAfterActivation() }
    }

    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    /// Folders dropped on the Dock icon, opened with Open With, or passed to `open -a`, and
    /// links sent with `open -b`, as `metab LINK --present` sends them.
    func application(_ application: NSApplication, open urls: [URL]) {
        urls.forEach { request($0, as: .opened) }
    }

    /// The Dock icon's menu: the recent targets, as File > Open Recent lists them.
    func applicationDockMenu(_ sender: NSApplication) -> NSMenu? {
        recentFolders.dockMenu()
    }

    func applicationShouldOpenUntitledFile(_ sender: NSApplication) -> Bool { true }

    /// A launch or reopen with nothing to show offers the Open panel.
    func applicationOpenUntitledFile(_ sender: NSApplication) -> Bool {
        if selection.setup != nil {
            if folderWindows.isRestoring {
                showPanelAfterRestore = true
            } else if sessions.openServers.isEmpty && selection.waitingFolders.isEmpty && linksAreIdle && !hasPendingEnteredLink {
                openFolder(nil)
            }
        } else {
            showPanelAfterDiscovery = true
        }
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    /// Stops every server, each with SIGTERM to its group, a bounded wait, then SIGKILL,
    /// before the app exits.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        isQuitting = true
        WebViewPrewarmer.shared.tearDown()
        reachability?.stop()
        reachability = nil
        enteredLinkCheck.cancelAll()
        let warmup = fontWarmupTask
        warmup?.cancel()
        fontWarmupTask = nil
        let activeUpdate = updatesModel.cancelAndDrainTask()
        folderWindows.cancelRestore()
        folderWindows.saveForQuit()
        guard warmup != nil || activeUpdate != nil || !sessions.isEmpty else { return .terminateNow }
        AppLog.app.info(
            "quitting: stopping \(self.sessions.openServers.count) server(s), \(self.sessions.stoppingCount) already stopping"
        )
        Task {
            await warmup?.value
            await activeUpdate?.value
            await sessions.stopAll()
            AppLog.app.info("all servers stopped")
            NSApp.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }

    /// A last resort for any server child still unreaped here, which the normal quit
    /// path never leaves.
    func applicationWillTerminate(_ notification: Notification) {
        let remaining = sessions.childPIDs
        guard !remaining.isEmpty else { return }
        AppLog.app.error("servers \(remaining, privacy: .public) still running at exit; stopping their groups")
        let survivors = ExitSweep.end(remaining)
        if !survivors.isEmpty {
            AppLog.app.error("servers \(survivors, privacy: .public) outlasted SIGTERM; their groups got SIGKILL")
        }
    }

    /// AppKit's default for SIGTERM, SIGINT, and SIGHUP is to die on the spot, which
    /// would orphan every server. Route them through the normal quit instead.
    ///
    /// The quit must start from the run loop, not from inside the dispatch handler:
    /// `.terminateLater` spins a nested run loop until the servers have stopped, and
    /// that loop cannot drain the main dispatch queue (where the stopping task runs)
    /// while one of that queue's own blocks is still on the stack. Calling `terminate`
    /// directly here deadlocked the first live run.
    ///
    /// The handler must be `@Sendable`. Without it, main-actor default isolation infers
    /// the closure as main-actor, and Swift 6's runtime check traps (SIGTRAP) when it
    /// runs on the global queue: the second live run died that way, orphaning its server.
    private func installTerminationSignals() {
        for signalNumber in [SIGTERM, SIGINT, SIGHUP] {
            signal(signalNumber, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: signalNumber, queue: .global())
            // The block finds the delegate on the main actor rather than capturing `self`,
            // so nothing crosses from this nonisolated block into the main actor (Swift 6.2
            // rejected the captured form as a data race).
            source.setEventHandler { @Sendable in
                let main = CFRunLoopGetMain()
                CFRunLoopPerformBlock(main, CFRunLoopMode.commonModes.rawValue) {
                    MainActor.assumeIsolated {
                        (NSApp.delegate as? AppDelegate)?.terminateForSignal(signalNumber)
                    }
                }
                CFRunLoopWakeUp(main)
            }
            source.resume()
            signalSources.append(source)
        }
    }

    private func terminateForSignal(_ signalNumber: Int32) {
        guard !isTerminating else { return }
        isTerminating = true
        AppLog.app.info("received signal \(signalNumber); quitting")
        // AppKit does not quit while a sheet or modal alert waits for an answer, such as
        // the offer to restart after an upgrade, and a signal has nobody to answer it.
        for window in NSApp.windows {
            if let sheet = window.attachedSheet { window.endSheet(sheet, returnCode: .abort) }
        }
        if NSApp.modalWindow != nil { NSApp.abortModal() }
        NSApp.terminate(nil)
    }

    /// A click on the Dock icon with no window on screen shows the open folder shown most
    /// recently, which may be minimized or in the background, else offers the Open panel.
    /// Bringing a folder forward is not an open, so the recent targets stay as they were;
    /// a folder chosen in the panel is one.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !hasVisibleWindows {
            if let session = folderWindows.mostRecentFolder() {
                recentFolders.shown(session.root, .reopenedFromTheDock)
                session.showFrontWindow()
            } else if folderWindows.isRestoring {
                showPanelAfterRestore = true
            } else if selection.setup != nil {
                openFolder(nil)
            } else {
                showRuntimeSettings()
            }
        }
        return true
    }

    // MARK: - Folders

    /// Opens `url`: a folder in its own server and window, or a file at its page
    /// inside the open folder that holds it, else inside its own folder (`OpenTarget`). A
    /// folder already open brings its window forward. A GitHub link opens as `requestLink`
    /// says.
    ///
    /// With `window`, a folder that opens is shown in that window in place of the folder it
    /// shows (`FolderWindows.switchWindow`), as the Switch Folder panel opens a recent folder,
    /// and one that waits for a runtime still opens there (`WaitingWindows`). A link still
    /// opens in a window of its own: which repository it names is `metab`'s answer, which
    /// arrives later.
    ///
    /// With `inOwnFolder`, a file opens in its own folder even inside an open one, as
    /// `metab FILE` would serve it (Help > Open Event Log, `EventLogLocation`). `showing`,
    /// which every caller names, says why: `.opened` for the user's open, or
    /// `.openedForTheApp` for a folder the app opens for itself, such as the event log's
    /// directory, which the user did not choose and Open Recent does not list (`showOpened`).
    func request(
        _ url: URL, into window: BrowserWindowController? = nil, inOwnFolder: Bool = false,
        as showing: RecentTargets.Showing, finderRecovery: URL? = nil
    ) {
        guard url.isFileURL else { return requestLink(url) }
        let path = FileChecks.canonicalPath(url.path(percentEncoded: false))
        let openRoots = inOwnFolder ? [String]() : folderSessions.filter(\.isLocal).map(\.path)
        guard let target = OpenTarget.resolve(path, kind: OpenTarget.Kind(of: path), openRoots: openRoots) else {
            return refuse(
                "Metabrowser opens folders and files",
                "\(url.lastPathComponent) is not a folder or a file, or it no longer exists.")
        }
        let root = URL(filePath: target.root, directoryHint: .isDirectory)
        if let reason = CLIServeLaunch.unservableReason(root) {
            return refuse("Metabrowser cannot open this folder", "\(root.lastPathComponent) cannot be served: \(reason).")
        }
        if let session = sessions[SessionRoot.folder(root).key] as? FolderSession {
            showOpened(session, in: .front(page: target.page), as: showing, finderRecovery: finderRecovery)
            return
        }
        recheckChangedRuntime()
        // A request waiting for a runtime is resolved again when one is found.
        let waiting = URL(filePath: path)
        guard selection.setupForOpening(waiting) != nil, let session = session(for: .folder(root)) else {
            if let window, selection.waitingFolders.contains(waiting) { waitingWindows.wait(waiting, in: window) }
            if !selection.isBusy { showRuntimeSettings() }
            return
        }
        showOpened(
            session, in: window.map { .window($0, page: target.page) } ?? .front(page: target.page),
            as: showing, finderRecovery: finderRecovery)
        Task { await session.startServer() }
    }

    /// Where a folder that opens is shown (`showOpened`).
    private enum WindowForOpen {
        /// Its front window, brought forward, showing `page` if one is given.
        case front(page: PageAddress?)
        /// The repository's front window, whose server opens `link` (`FolderSession.open(link:)`).
        case link(URL, showingProgress: Bool)
        /// `window`, in place of the folder it shows (`FolderWindows.switchWindow`).
        case window(BrowserWindowController, page: PageAddress?)
        /// A new window of its own, or for a folder in the background, the window its page
        /// moves to.
        case newWindow
    }

    /// Shows `session`, a folder that opens or is open already, in `window`. Every
    /// open of a folder comes through here: File > Open, `open -a`, a Dock drop, Open
    /// With, `metab --present`, a sent GitHub link, Open Recent, the Dock menu, and the
    /// folder chooser and Switch Folder panel. A folder that has no window yet gets one of
    /// its own, never a tab (`FolderWindows.place`).
    ///
    /// Each records the folder as the most recent target, once, unless `showing` says the
    /// app opened it for itself (`RecentTargetsMenu.shown`, `RecentTargets.changes`). This
    /// is where the app records an open, so that what Open Recent lists is what the user
    /// opened, most recent first; the server an open starts records nothing (mb-1q02). A
    /// sent link into a repository already open is the one open shown without this, and
    /// records with the same call.
    ///
    /// Three ways a window appears do not come through here. Reopening the last session
    /// (`FolderWindows.restore`) puts the saved windows back, each alone, rather than
    /// opening folders the user chose now. A Dock click with no window on screen brings
    /// forward a folder already open. Both report what they show as what it is, which
    /// records nothing. A page's link that opens a new window
    /// (`FolderSession.openWindow(at:)`) opens another window of its own folder.
    private func showOpened(
        _ session: FolderSession, in window: WindowForOpen, as showing: RecentTargets.Showing,
        finderRecovery: URL? = nil
    ) {
        recentFolders.shown(session.root, showing)
        switch window {
        case .front(let page):
            if session.pages.isEmpty {
                folderWindows.place(session.makeWindow(page: page, finderRecovery: finderRecovery))
            } else {
                session.showFrontWindow(page: page, finderRecovery: finderRecovery)
            }
        case .link(let link, let showingProgress):
            if session.pages.isEmpty {
                // A new session holds its link until its server is ready.
                folderWindows.place(session.makeWindow())
            } else {
                session.open(link: link, showingProgress: showingProgress)
            }
        case .window(let target, let page):
            // A window with a sheet open refuses the switch (`FolderWindows.switchWindow`); a
            // folder with no page then opens in a window of its own rather than in the
            // background with none.
            if !folderWindows.switchWindow(target, to: session, page: page), session.pages.isEmpty {
                folderWindows.place(session.makeWindow(page: page))
            }
        case .newWindow:
            // A folder in the background moves its page to the new window; one shown
            // elsewhere gets a second page.
            if session.isInBackground {
                session.showFrontWindow()
            } else {
                folderWindows.place(session.makeWindow())
            }
        }
    }

    /// Opens a GitHub link. `metab` resolves each (`PresentDryRun`), one at a time
    /// (`LinkQueue`), to its repository and the canonical link into it. A repository with
    /// a window opens the link in its running server, which shows the revision and page
    /// the link names (`FolderSession.open(link:)`, `SourceLink`). Otherwise a new session
    /// starts its server on the repository and opens the link once it is ready, after
    /// asking first when `metab`'s cache does not hold the repository, a question that
    /// waits beside the queue (`CloneQuestions`).
    /// The links a burst could not open are said in one alert once the burst has ended. A
    /// link waits for a runtime as a folder does. A repository's windows are not saved with
    /// the session (`FolderWindows.snapshot`).
    private func requestLink(_ url: URL) {
        guard GitHubLink.accepts(url) else {
            return noteLinkProblem(LinkAlert(
                message: "Metabrowser opens folders, files, and GitHub links",
                detail: "\(GitHubLink.shown(url)) is not a folder, a file, or an https link to GitHub."))
        }
        recheckChangedRuntime()
        guard selection.setupForOpening(url) != nil else {
            if selection.droppedLinks > 0 { showNextLinkModal() }
            if !selection.isBusy { showRuntimeSettings() }
            return
        }
        switch links.offer(url) {
        case .queued:
            break
        case .repeated:
            AppLog.app.info("a link already waiting was sent again; it opens once")
        case .dropped:
            AppLog.app.error("\(LinkQueue.limit) links are waiting to be resolved; one more was dropped")
        }
        resolveNextLink()
    }

    /// Resolves the next waiting link, unless one is being resolved; once none waits, the
    /// burst may have ended (`showNextLinkModal`).
    private func resolveNextLink() {
        guard let url = links.next() else {
            if links.isIdle { showNextLinkModal() }
            return
        }
        Task {
            await resolveLink(url)
            links.finish()
            resolveNextLink()
        }
    }

    /// The link itself is logged private: it is what a sender wrote, which can carry a
    /// token that `metab` drops. The repository it resolves to is canonical and carries none.
    private func resolveLink(_ url: URL) async {
        guard !isQuitting else { return }
        guard let setup = operations.launchableSetup() else {
            // Refused at this moment and being checked again: the link waits for that check.
            _ = selection.setupForOpening(url)
            return
        }
        let answer = await askMetab(about: url, with: setup)
        guard !isQuitting else { return }
        let link = url.absoluteString
        switch answer {
        case .plan(let plan):
            AppLog.app.info(
                "\(link, privacy: .private) resolves to \(plan.kind.rawValue, privacy: .public) in \(plan.repository.absoluteString, privacy: .public)")
            await open(plan, with: setup)
        case .refused(let refusal):
            AppLog.app.info("metab refused \(link, privacy: .private): \(refusal.code, privacy: .public)")
        case .unreadable(let reason, _):
            AppLog.app.error("could not resolve \(link, privacy: .private): metab \(reason, privacy: .public)")
        }
        if let alert = answer.alert(link: url, metab: Self.describe(setup)) {
            noteLinkProblem(alert)
        }
    }

    /// What `metab LINK --present --dry-run --format json` says `url` opens: the one
    /// command a link sent to the app and a link typed into File > Open URL… are both
    /// resolved with.
    private func askMetab(about url: URL, with setup: RuntimeSetup) async -> PresentAnswer {
        let spec = PresentDryRun.spec(
            for: url, with: setup, inherited: ProcessInfo.processInfo.environment, home: NSHomeDirectory())
        return PresentDryRun.answer(await CommandRunner.run(spec, timeout: PresentDryRun.timeout))
    }

    /// The `metab` an alert or the Open URL… panel names when it could not read its answer.
    private static func describe(_ setup: RuntimeSetup) -> String {
        "metab \(setup.runtime.version) at \(setup.runtime.executable)"
    }

    /// File > Open URL…: a GitHub URL or repository shortcut, always opened in a mirror.
    /// The panel owns the submission through the dry run and window placement, so a
    /// refusal stays under the field and the app can stop work on a cancelled request.
    @objc func showOpenURL(_ sender: Any?) {
        openURLWindow.show()
    }

    private func checkEnteredLink(_ request: OpenURLPanel.Request) {
        guard !isQuitting else { return }
        recheckChangedRuntime()
        guard let setup = operations.launchableSetup() else {
            waitForEnteredRuntime(request)
            return
        }
        guard openURLWindow.setWaitingForRuntime(false, for: request) else { return }
        waitingEnteredLink = nil
        let link = request.link
        enteredLinkCheck.start(
            request,
            resolve: { [weak self] url in
                guard let self else { return .unreadable(reason: "app is closing", output: []) }
                return await self.askMetab(about: url, with: setup)
            },
            accept: { [weak self] answer, request in
                guard let self, !self.isQuitting else { return nil }
                let text = link.absoluteString
                switch answer {
                case .plan(let plan):
                    AppLog.app.info(
                        "Open URL…: \(text, privacy: .private) resolves to \(plan.kind.rawValue, privacy: .public) in \(plan.repository.absoluteString, privacy: .public)")
                case .refused(let refusal):
                    AppLog.app.info("Open URL…: metab refused \(text, privacy: .private): \(refusal.code, privacy: .public)")
                case .unreadable(let reason, let output):
                    AppLog.app.error(
                        "Open URL…: could not resolve \(text, privacy: .private): metab \(reason, privacy: .public); its last output: \(output.suffix(PresentDryRun.shownLines).joined(separator: " | "), privacy: .private)")
                }
                return self.openURLWindow.answered(answer, for: request, metab: Self.describe(setup))
            },
            needsClone: { [weak self] root in
                guard let self, !self.isQuitting else { return false }
                if self.sessions[root.key] != nil { return false }
                return await self.lookUpCache(root, with: setup) != .cached
            },
            present: { [weak self] plan, isCloning, request in
                guard let self, !self.isQuitting else { return }
                if self.openEntered(plan, cloning: isCloning) {
                    self.openURLWindow.presented(for: request)
                } else if self.selection.isBusy {
                    self.waitForEnteredRuntime(request)
                } else {
                    self.openURLWindow.failed(
                        "Metabrowser could not open a repository window. Try again.", for: request)
                }
            })
    }

    private func waitForEnteredRuntime(_ request: OpenURLPanel.Request) {
        if selection.isBusy {
            if openURLWindow.setWaitingForRuntime(true, for: request) { waitingEnteredLink = request }
        } else {
            waitingEnteredLink = nil
            openURLWindow.failed(Self.openURLRuntimeUnavailable, recovery: .openCLISetup, for: request)
        }
    }

    private static let openURLRuntimeUnavailable =
        "Metabrowser needs the metab CLI to open this URL. Click Open CLI Setup… to configure it, then try again."

    private func failEnteredRuntimeWait() {
        guard let request = waitingEnteredLink else { return }
        waitingEnteredLink = nil
        openURLWindow.failed(Self.openURLRuntimeUnavailable, recovery: .openCLISetup, for: request)
    }

    /// The panel no longer awaits this submission, so it cannot open when a runtime is
    /// found or after its current dry run or cache lookup returns.
    private func stopCheckingEnteredLink(_ request: OpenURLPanel.Request) {
        if waitingEnteredLink == request { waitingEnteredLink = nil }
        enteredLinkCheck.cancel(request)
    }

    /// Shows `plan` in its repository's window, or in a new session of the repository.
    /// Either way the repository's one server, started on the repository itself, opens
    /// `plan.link` once it is ready (`FolderSession.open(link:)`, `SourceLink`): it
    /// resolves the link against its mirror, so a ref with a `/` in it opens the right
    /// page, and a second pull request of the repository opens in the same window.
    ///
    /// A sent link looks up its repository in the cache unless it already has approval.
    /// A repository the cache does not hold needs a question. The question and later
    /// links into that repository wait beside the queue, so other links go on.
    private func open(_ plan: PresentPlan, with setup: RuntimeSetup) async {
        let root = SessionRoot.repository(plan.repository)
        if let session = sessions[root.key] as? FolderSession {
            // Shown in the window it is in already, not through `showOpened`, so recorded here.
            recentFolders.shown(session.root, .opened)
            return session.open(link: plan.link)
        }
        let name = root.identity().fullName
        switch clones.arrive(plan.link, into: root) {
        case .open:
            openRepository(root, on: plan.link)
        case .waits:
            AppLog.app.info("\(name, privacy: .public): a link waits for the answer about cloning it")
        case .declined:
            AppLog.app.info("\(name, privacy: .public): a link was not opened, since cloning it was declined")
        case .dropped:
            AppLog.app.error(
                "\(CloneQuestions.limit) repositories wait for an answer about cloning them; a link into \(name, privacy: .public) was dropped")
        case .lookUp:
            let answer = await lookUpCache(root, with: setup)
            // An explicit open can supersede this lookup while it is suspended.
            guard !isQuitting, sessions[root.key] == nil else { return }
            switch answer {
            case .cached:
                if let link = clones.found(root) { openRepository(root, on: link) }
            case .notCached:
                clones.ask(root)
                showNextLinkModal()
            case .unknown(let reason):
                AppLog.app.error(
                    "could not ask metab whether it has \(root.key, privacy: .public): \(reason, privacy: .public); asking before it clones")
                clones.ask(root)
                showNextLinkModal()
            case .futureFormat(let found, let supported, let message):
                let count = clones.cancelLookup(root)
                guard count > 0 else { return }
                AppLog.app.error(
                    "metab refused \(root.key, privacy: .public) due to newer cache format (\(found ?? "unknown", privacy: .public) vs \(supported ?? "unknown", privacy: .public))")
                noteLinkProblem(
                    LinkAlert.futureCacheFormat(
                        name, found: found, supported: supported, message: message, count: count))
            }
        }
    }

    /// Opens the plan from a native Open URL submission or a selected recent repository.
    /// That choice authorizes this open. Once its window is shown, a pending question
    /// for an earlier link into the same repository has nothing left to decide.
    private func openEntered(_ plan: PresentPlan, cloning: Bool = false) -> Bool {
        let root = SessionRoot.repository(plan.repository)
        guard !isQuitting, openRepository(root, on: plan.link, cloning: cloning, waitForRuntime: false) else {
            return false
        }
        if clones.openedExplicitly(root), let alert = cloneQuestionAlert, NSApp.modalWindow === alert.window {
            NSApp.abortModal()
        }
        showNextLinkModal()
        return true
    }

    /// Origin and authorization of any running **local folder** server (`isLocal && isServing`),
    /// suitable for fast loopback `GET /api/cache/sources` lookups. Never returns a mirror
    /// server, because acquired-content servers answer HTTP 409 on `/api/cache/*`.
    private var runningLocalServer: (origin: URL, authorization: WebAuthorization)? {
        folderSessions.first { $0.isLocal && $0.isServing }?.servingOrigin
    }

    /// Whether `metab`'s cache holds `repositories` in one batch lookup (`RepositoryCache`),
    /// using a running local folder server over loopback when one exists.
    private func lookUpCache(_ repositories: [URL], with setup: RuntimeSetup) async -> [URL: RepositoryCache.Answer] {
        let folder = appIdentity.supportDirectory()
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let local = runningLocalServer
        return await RepositoryCache.lookUp(
            repositories,
            folder: folder.path(percentEncoded: false),
            with: setup,
            inherited: ProcessInfo.processInfo.environment,
            localServerBaseURL: local?.origin,
            authorization: local?.authorization ?? .none)
    }

    /// Whether `metab`'s cache holds `root` (`RepositoryCache`).
    private func lookUpCache(_ root: SessionRoot, with setup: RuntimeSetup) async -> RepositoryCache.Answer {
        let answers = await lookUpCache([root.url], with: setup)
        return answers[root.url] ?? .notCached
    }

    /// The repository's window, whose server opens `link`, or a new session whose first
    /// ready server opens it, in a window of its own, as every folder opens. Returns
    /// whether a window was shown. A sent link waits for a missing runtime and is
    /// resolved again. A native choice can handle that wait itself.
    ///
    /// Either is an open, so the repository moves to the front of the recent targets
    /// (`showOpened`).
    @discardableResult
    private func openRepository(
        _ root: SessionRoot, on link: URL, cloning: Bool = false, waitForRuntime: Bool = true
    ) -> Bool {
        if let session = sessions[root.key] as? FolderSession {
            showOpened(session, in: .link(link, showingProgress: !waitForRuntime), as: .opened)
            return true
        }
        let setup = waitForRuntime ? selection.setupForOpening(link) : operations.launchableSetup()
        guard setup != nil, let session = session(for: root, cloning: cloning, link: link) else {
            if waitForRuntime, !selection.isBusy { showRuntimeSettings() }
            return false
        }
        showOpened(session, in: .link(link, showingProgress: !waitForRuntime), as: .opened)
        Task { await session.startServer() }
        return true
    }

    private func noteLinkProblem(_ alert: LinkAlert) {
        linkProblems.note(alert)
        showNextLinkModal()
    }

    /// Whether no link waits or is being resolved, and no repository waits for the cache or
    /// a question: the end of a burst, and what the app checks before it offers the Open
    /// panel, since a link under way is about to open a window.
    private var linksAreIdle: Bool { links.isIdle && clones.isIdle }

    /// Asks the next clone question, or once the burst has ended, says in one alert what
    /// its links could not open. One modal at a time, from the run loop (`onRunLoop`):
    /// what gathers while one is up is shown when it closes (review C9 on #539).
    private func showNextLinkModal() {
        onRunLoop { [weak self] in self?.raiseNextLinkModal() }
    }

    private func raiseNextLinkModal() {
        guard !isShowingLinkModal, !isQuitting else { return }
        if let root = clones.nextQuestion() {
            isShowingLinkModal = true
            let clone = askToClone(root)
            isShowingLinkModal = false
            if let link = clones.answer(root, clone: clone), !isQuitting {
                openRepository(root, on: link, cloning: true)
            }
        } else {
            guard linksAreIdle else { return }
            linkProblems.noteTurnedAway(links.takeDropped(), .queueFull)
            linkProblems.noteTurnedAway(clones.takeDropped(), .questionsFull)
            linkProblems.noteTurnedAway(selection.takeDroppedLinks(), .runtimeWaitFull)
            for (root, count) in clones.endBurst().sorted(by: { $0.key.key < $1.key.key }) {
                linkProblems.note(LinkAlert.declined(root.identity().fullName, count: count))
            }
            guard let alert = linkProblems.take() else { return }
            isShowingLinkModal = true
            refuse(alert.message, alert.detail, recovery: alert.recovery)
            isShowingLinkModal = false
        }
        showNextLinkModal()
    }

    /// Asks whether to clone `root`, which its links wait for. Cancel is the default
    /// button, so a Return typed into another app as this one comes forward declines
    /// (review C7 on #539). A quit for a signal aborts the alert, which declines.
    private func askToClone(_ root: SessionRoot) -> Bool {
        let name = root.identity().fullName
        let alert = NSAlert()
        alert.messageText = "Clone \(name)?"
        alert.informativeText =
            "Metabrowser has no copy of \(name) yet. Opening this link clones the repository into metab’s cache, and reads it and its pull requests with your gh sign-in."
        alert.addButton(withTitle: "Cancel")  // the first button is the default
        alert.addButton(withTitle: "Clone and Open")
        cloneQuestionAlert = alert
        defer { cloneQuestionAlert = nil }
        let clone = alert.runModal() == .alertSecondButtonReturn
        guard clones.asking == root else { return false }
        AppLog.app.info("\(name, privacy: .public): clone \(clone ? "confirmed" : "declined", privacy: .public)")
        return clone
    }

    /// The open session for `root`, or a new one with no window and no server yet; nil
    /// without a runtime or for a folder that cannot be served.
    private func session(for root: URL) -> FolderSession? {
        session(for: .folder(root))
    }

    /// The open session for `root`, or a new one, whose first ready server opens `link`
    /// when one is given (`FolderSession.init`).
    private func session(
        for root: SessionRoot, cloning: Bool = false, restoredCached: Bool = false, link: URL? = nil
    ) -> FolderSession? {
        let key = root.key
        if let open = sessions[key] as? FolderSession { return open }
        guard let setup = selection.setup, CLIServeLaunch.unservableReason(root.url) == nil else { return nil }
        let lane = root.lane(cloning: cloning)
        let inUsePorts = Set(sessions.allServers.compactMap { ($0 as? FolderSession)?.activePort })
        let basePort = stickyPorts.preferredBasePort(for: root, lane: lane, excluding: inUsePorts)
        let session = FolderSession(
            root: root, lane: lane, basePort: basePort, restoredCached: restoredCached, link: link, setup: setup,
            gate: gate(for: lane), accepted: { [weak self] in self?.operations.launchableSetup() },
            onBoundPort: stickyPorts.onBoundPort(for: root, lane: lane))
        session.onWaitingForRuntime = { [weak self] in
            // A search, recheck, or choice that is running settles it, and opens Settings if it finds nothing.
            if self?.selection.isBusy == false { self?.showRuntimeSettings() }
        }
        session.onOpenLog = { [weak self] in self?.openAppFile($0) }
        session.onRootRefused = { [weak self] refused in self?.folderWindows.rootRefused(refused) }
        session.onLinkFailure = { [weak self] failed, link, outcome in
            let name = failed.served.identity().fullName
            if let alert = LinkAlert.linkFailure(outcome, link: link, repository: name) { self?.noteLinkProblem(alert) }
        }
        session.onServerReady = { [weak self] _, ready, authorization in
            guard let self, !self.isQuitting,
                  let payload = self.reachability?.initialServerPayload
            else { return }
            let client = ConnectivityClient()
            Task {
                _ = await client.notify(baseURL: ready.origin, payload: payload, authorization: authorization)
            }
        }
        session.onAllPagesClosed = { [weak self] closed in
            self?.sessions.retire(closed)
            self?.folderWindows.folderClosed(closed)
            self?.retitleWindows()
        }
        session.onTitleChange = { [weak self] _ in self?.retitleWindows() }
        session.onWindowShown = { [weak self] folder, controller in
            self?.folderWindows.windowShown(controller, of: folder)
        }
        session.onLayoutChange = { [weak self] in self?.folderWindows.scheduleSave() }
        session.onPlaceWindow = { [weak self] in self?.folderWindows.place($0) }
        sessions.insert(session, for: key)
        folderWindows.folderOpened(session)
        retitleWindows()
        return session
    }

    /// The launch gate of `lane`'s servers: one per lane, whose port walks do not meet.
    private func gate(for lane: LaunchLane) -> LaunchGate {
        switch lane {
        case .folders: launchGate
        case .repositories: repositoryLaunchGate
        case .cloningRepositories: cloningLaunchGate
        }
    }

    /// Gives every open folder's windows their `window.title`: the short name, or the full
    /// name while another open folder shares the short name (`WindowTitle.windowTitles`).
    private func retitleWindows() {
        let open = folderSessions
        for (session, title) in zip(open, WindowTitle.windowTitles(open.map(\.title))) {
            session.windowTitle = title
        }
        // A folder opened, closed, or was renamed: the Switch Folder panel, if up, lists
        // the folders again.
        switchFolderPanel?.foldersChanged()
    }

    /// The folder chooser for `window`'s title.
    func folderChooserMenu(for window: BrowserWindowController) -> NSMenu {
        folderChooser.menu(for: window)
    }

    /// View > Switch Folder…, over `window`.
    func showSwitchFolder(over window: BrowserWindowController) {
        let panel = switchFolderPanel ?? makeSwitchFolderPanel()
        switchFolderPanel = panel
        panel.show(over: window)
    }

    private func makeSwitchFolderPanel() -> SwitchFolderWindowController {
        SwitchFolderWindowController(
            rows: { [weak self] window in
                guard let self else { return [] }
                return FolderChooser.panelRows(
                    open: folderWindows.chooserFolders(for: window), byRecency: folderWindows.openFolders.byRecency,
                    recent: recentFolders.listed())
            },
            choose: { [weak self] in self?.choose($0, in: $1) },
            close: { [weak self] key in
                guard let self, let session = folderSessions.first(where: { $0.path == key }) else { return }
                closeFolder(session)
            })
    }

    /// Carries out a choice from the title menu or the Switch Folder panel over `window`.
    private func choose(_ action: FolderChooser.Action, in window: BrowserWindowController?) {
        let open = { (key: String) in self.folderSessions.first { $0.path == key } }
        switch action {
        case .nothing:
            return
        case .showHere(let key):
            guard let window, let session = open(key) else { return }
            AppLog.app.info("switching a window to \(session.folderName, privacy: .public)")
            showOpened(session, in: .window(window, page: nil), as: .opened)
        case .bringForward(let key):
            guard let session = open(key) else { return }
            showOpened(session, in: .front(page: nil), as: .opened)
        case .newWindow(let key):
            guard let session = open(key) else { return }
            showOpened(session, in: .newWindow, as: .opened)
        case .openHere(let url):
            recentFolders.openListed(url) { [weak self] in self?.requestRecent($0, into: window) }
        case .openInNewWindow(let url):
            recentFolders.openListed(url) { [weak self] in self?.requestRecent($0) }
        }
    }

    /// Reopens the canonical repository the user chose in Open Recent, the Dock menu,
    /// or the folder chooser. A recent folder follows the usual native folder path.
    private func requestRecent(_ url: URL, into window: BrowserWindowController? = nil) {
        guard !isQuitting else { return }
        guard let repository = PresentPlan.repositoryURL(url.absoluteString) else {
            return request(url, into: window, as: .opened)
        }
        openNativeRepository(repository)
    }

    /// Opens a canonical GitHub repository directly as a cloud mirror window in
    /// Metabrowser without an external-link clone confirmation prompt: shared by native
    /// app choices (Help > Metabrowser Code, the title-bar mark dropdown, Open Recent,
    /// the Dock menu, and the folder chooser).
    func openNativeRepository(_ repository: URL) {
        guard !isQuitting else { return }
        guard let canonical = PresentPlan.repositoryURL(repository.absoluteString) else {
            AppLog.app.error("refusing non-canonical repository URL \(repository.absoluteString, privacy: .public)")
            return
        }
        recheckChangedRuntime()
        let root = SessionRoot.repository(canonical)
        let plan = PresentPlan(kind: .folder, repository: canonical, link: canonical, isRoot: true)
        if sessions[root.key] != nil {
            _ = openEntered(plan, cloning: false)
            return
        }
        if let setup = operations.launchableSetup() {
            Task { [weak self] in
                guard let self, !self.isQuitting else { return }
                let isCloning = await self.lookUpCache(root, with: setup) != .cached
                guard !self.isQuitting else { return }
                guard !self.openEntered(plan, cloning: isCloning) else { return }
                _ = self.selection.setupForOpening(canonical)
                if self.selection.waitingFolders.contains(canonical) {
                    self.waitingRecentRepositories.insert(canonical)
                }
                if self.selection.droppedLinks > 0 { self.showNextLinkModal() }
                if !self.selection.isBusy { self.showRuntimeSettings() }
            }
            return
        }
        _ = selection.setupForOpening(canonical)
        if selection.waitingFolders.contains(canonical) { waitingRecentRepositories.insert(canonical) }
        if selection.droppedLinks > 0 { showNextLinkModal() }
        if !selection.isBusy { showRuntimeSettings() }
    }

    /// File > Close Folder, for the folder the key window shows. Returns false, having
    /// beeped, when a sheet open on one of the folder's windows holds it up
    /// (`FolderWindows.closeFolder`).
    @discardableResult
    func closeFolder(_ session: FolderSession) -> Bool {
        AppLog.app.info("closing \(session.folderName, privacy: .public) in every window")
        return folderWindows.closeFolder(session)
    }

    private func restoreLastSession() {
        folderWindows.restore(
            using: { [weak self] root in
                self?.recentFolders.shown(root.url, .restored)
                return self?.session(for: root, cloning: false, restoredCached: !root.isLocal)
            },
            lookUpRepositories: { [weak self] urls in
                guard let self, !self.isQuitting,
                      let setup = self.operations.launchableSetup() ?? self.selection.setup
                else { return [] }
                let answers = await self.lookUpCache(urls, with: setup)
                var cached: Set<URL> = []
                for (url, answer) in answers.sorted(by: { $0.key.absoluteString < $1.key.absoluteString }) {
                    switch answer {
                    case .cached:
                        cached.insert(url)
                    case .notCached:
                        break
                    case .unknown(let reason):
                        AppLog.app.error(
                            "could not check whether metab cache holds \(url.absoluteString, privacy: .public) during session restore: \(reason, privacy: .public); skipping restore to avoid an unasked clone")
                    case .futureFormat(let found, let supported, _):
                        AppLog.app.error(
                            "metab refused cache lookup for \(url.absoluteString, privacy: .public) during session restore due to newer cache format (\(found ?? "unknown", privacy: .public) vs \(supported ?? "unknown", privacy: .public)); skipping restore")
                    }
                }
                return cached
            },
            onComplete: { [weak self] in
                guard let self, !self.isQuitting else { return }
                if self.showPanelAfterRestore, self.sessions.openServers.isEmpty,
                   self.selection.waitingFolders.isEmpty, self.linksAreIdle, !self.hasPendingEnteredLink {
                    self.openFolder(nil)
                }
                self.showPanelAfterRestore = false
            })
    }

    private func refuse(_ message: String, _ detail: String, recovery: SetupRecoveryAction? = nil) {
        let alert = NSAlert()
        alert.messageText = message
        alert.informativeText = detail
        if let recovery {
            alert.addButton(withTitle: recovery.buttonTitle)
            alert.addButton(withTitle: "OK")
            if alert.runModal() == .alertFirstButtonReturn {
                performSetupRecovery(recovery)
            }
        } else {
            alert.runModal()
        }
    }

    private func performSetupRecovery(_ recovery: SetupRecoveryAction) {
        switch recovery {
        case .openCLISetup: showRuntimeSettings()
        case .openCheckSetup: showCheckSetup(nil)
        }
    }

    /// Runs `body` from the run loop rather than inside a main-actor job. A modal loop
    /// entered from a main-actor job stops every other main-actor job, quitting included,
    /// until the alert closes (see `offerRestart`), so an alert a task raises runs from the
    /// run loop instead, as the quit for a signal does (`installTerminationSignals`).
    private func onRunLoop(_ body: @escaping () -> Void) {
        let main = CFRunLoopGetMain()
        CFRunLoopPerformBlock(main, CFRunLoopMode.commonModes.rawValue) {
            MainActor.assumeIsolated { body() }
        }
        CFRunLoopWakeUp(main)
    }

    private func openPendingFolders() {
        openReleased(selection.takeWaitingFolders())
    }

    /// Opens the folders that waited for a runtime, each in the window it was asked to
    /// open in, if one was named and is still open.
    private func openReleased(_ folders: [URL]) {
        for (folder, window) in waitingWindows.release(folders) {
            if waitingRecentRepositories.remove(folder) != nil {
                requestRecent(folder, into: window)
            } else {
                request(folder, into: window, as: .opened)
            }
        }
    }

    @objc func openFolder(_ sender: Any?) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = true
        panel.allowsMultipleSelection = true
        // People often want a dot-folder, such as `~/.claude` for an agent's logs, but the
        // open panel hides them by default and few know Command-Shift-Period, which
        // still toggles them for this panel.
        panel.showsHiddenFiles = true
        panel.prompt = "Open"
        panel.message = "Choose a folder to browse with Metabrowser, or a file to see in its folder."
        panel.begin { [weak self] response in
            guard response == .OK else { return }
            panel.urls.forEach { self?.request($0, as: .opened) }
        }
    }

    // MARK: - Runtime

    /// A search the launch, Refresh in CLI Setup or Plugins, or the watch starts
    /// (`RuntimeOperations`). It counts as running before this returns, so a folder
    /// requested in the same run-loop turn waits for it.
    private func beginDiscovery() {
        guard !selection.isSearching else { return }
        runtimeModel.notice = nil
        runtimeModel.noticeIsWarning = false
        runtimeModel.differingOpenFoldersCount = 0
        operations.beginDiscovery()
    }

    /// Shows how a search, recheck, or choice ended, and opens the folders that waited
    /// for a runtime when one was adopted. A search, recheck, or choice that a newer one
    /// overtook changes nothing when it finishes.
    private func finished(_ finish: RuntimeOperations.Finish) async {
        if case .search(let report) = finish.operation {
            for outcome in report.tried {
                guard case .untrusted(let reason) = outcome.result else { continue }
                AppLog.app.error("not running \(outcome.path, privacy: .public): \(reason, privacy: .public)")
            }
        }
        switch (finish.operation, finish.outcome) {
        case (_, .adopted(let found)):
            adopted(found, opening: finish.released)
            if let request = waitingEnteredLink { checkEnteredLink(request) }
            switch finish.operation {
            case .search(let report):
                if let loginPath = report.loginPath { lastLoginPath = loginPath }
                // Refresh also invalidates a cached inventory if the same paths
                // now contain a newly installed or upgraded tool.
                if pluginList.setup != nil { pluginList.refresh(found) }
                if showPanelAfterDiscovery, sessions.openServers.isEmpty, selection.waitingFolders.isEmpty,
                   linksAreIdle, !hasPendingEnteredLink {
                    openFolder(nil)
                }
                showPanelAfterDiscovery = false
            case .choice(let path):
                updateDifferingOpenFoldersCount()
                let versionLabel = RuntimeUpgrade.releaseVersion(found.runtime)
                var notice = runtimeModel.differingOpenFoldersCount > 0
                    ? "Selected metab \(versionLabel). Already-open folders keep their previous version until restarted."
                    : "Selected metab \(versionLabel)."
                var isWarning = false
                // A chosen file runs as chosen; the check discovery would make is shown, not applied.
                if let reason = ExecutableTrust.refusal(path) {
                    notice += " Metabrowser runs \(path) because you chose it, although \(reason)."
                    isWarning = true
                }
                runtimeModel.notice = notice
                runtimeModel.noticeIsWarning = isWarning
            case .recheck:
                break
            }
            if Self.shouldRefreshDoctorOnAdoption(
                isSettingsVisible: settingsWindow?.isWindowVisible == true,
                selectedTab: settingsWindow?.selected)
            {
                runCheckSetup()
            }
        case (.search(let report), .notFound):
            // Folders already open keep their servers; new ones wait for a runtime.
            AppLog.app.error("no usable metab in \(report.tried.count) places")
            updatesModel.invalidate()
            if let loginPath = report.loginPath { lastLoginPath = loginPath }
            failEnteredRuntimeWait()
            await prepareGuide()
            // A runtime may have been adopted while `prepareGuide()` awaited `uv`.
            guard selection.setup == nil, !isQuitting else { return }
            let prompt = StartupSetupPrompt(tried: report.tried, home: DiscoveryEnvironment.live(saved: nil).home)
            let action = startupPromptPolicy.discoveryNotFound(
                prompt, isSettingsVisible: settingsWindow?.isWindowVisible == true)
            welcomeStore.markWelcomed(appIdentity.version)
            handleStartupPromptAction(action)
            beginStartupManifestOnlyCheckIfNeeded(tried: report.tried)
        case (.recheck(let path, let result), .notFound):
            AppLog.app.error(
                "\(path, privacy: .public) is no longer usable (\(CLISetupView.describe(result), privacy: .public)); searching again"
            )
        case (.choice(let path), .rejected(.tooOld(let version))):
            runtimeModel.notice = MetabRequirement.flagShortfall(version).map {
                "\(path) is metab \(version), \($0), which Metabrowser needs."
            } ?? "\(path) is metab \(version), and Metabrowser needs \(MetabRequirement.minimum) or later."
            runtimeModel.noticeIsWarning = true
            runtimeModel.differingOpenFoldersCount = 0
            if !selection.needsRecheck && !selection.needsSearch { failEnteredRuntimeWait() }
        case (.choice(let path), .rejected(let rejected)):
            runtimeModel.notice = "\(path) is not a working metab: \(CLISetupView.describe(rejected))."
            runtimeModel.noticeIsWarning = true
            runtimeModel.differingOpenFoldersCount = 0
            if !selection.needsRecheck && !selection.needsSearch { failEnteredRuntimeWait() }
        case (.search, _):
            AppLog.app.info("a search finished after a newer choice; its result is dropped")
        case (.recheck, _):
            AppLog.app.info("a recheck finished after a newer search or choice; its result is dropped")
        case (.choice, _):
            break
        }
    }

    /// Tracks the runtime identity whose curated font cache has been warmed this session.
    private var warmedFontsForRuntime: Runtime?
    private var fontWarmupTask: Task<Void, Never>?

    private func adopted(_ found: RuntimeSetup, opening waiting: [URL]) {
        AppLog.app.info(
            "using metab \(found.runtime.version, privacy: .public) at \(found.runtime.executable, privacy: .public) (\(found.runtime.source.label, privacy: .public))"
        )
        warmFontsIfNeeded()
        runtimeModel.guide = nil
        handleStartupPromptAction(startupPromptPolicy.runtimeAdopted())
        updatesModel.invalidate(setup: found)
        if !hasStartedStartupUpdateCheck {
            beginStartupUpdateCheckIfNeeded(setup: found)
        } else {
            runUpdatesCheck(refresh: false)
        }
        if restoreAfterDiscovery {
            restoreAfterDiscovery = false
            restoreLastSession()
        }
        openReleased(waiting)
        let held = folderSessions.filter(\.isWaitingForRuntime)
        offerRestart(for: found.runtime)
        updateDifferingOpenFoldersCount()
        // A paused restore carries on in its own order, each root admitted again in its
        // turn; the folders the user opened or restarted meanwhile start one at a time.
        folderWindows.runtimeAccepted()
        Task {
            for session in held { await session.resume() }
        }
    }

    private func warmFontsIfNeeded() {
        guard !isQuitting, let setup = operations.launchableSetup(),
              warmedFontsForRuntime != setup.runtime,
              let command = FontWarmup.spec(
                setup: setup, inherited: ProcessInfo.processInfo.environment,
                network: reachability?.currentSnapshot)
        else { return }
        warmedFontsForRuntime = setup.runtime
        fontWarmupTask?.cancel()
        let targetRuntime = setup.runtime
        fontWarmupTask = Task.detached(priority: .utility) { [weak self] in
            let result = await CommandRunner.live(command, FontWarmup.timeout)
            if !result.succeeded {
                let detail = result.launchError
                    ?? (result.timedOut
                        ? "timed out"
                        : result.status.map { "\(ExitStatus(waitStatus: $0))" } ?? "no exit status")
                AppLog.app.debug(
                    "background font cache warmup skipped or incomplete (\(detail, privacy: .public))"
                )
            }
            await MainActor.run {
                if self?.warmedFontsForRuntime == targetRuntime {
                    self?.fontWarmupTask = nil
                }
            }
        }
    }

    private var folderSessions: [FolderSession] { sessions.openServers.compactMap { $0 as? FolderSession } }

    /// The Settings window shows what `selection` holds, and the watch follows it.
    private func presentRuntime() {
        checkSetupModel.withholdUnless(selection.launchableSetup, app: appIdentity)
        updatesModel.withholdUnless(selection.launchableSetup)
        runtimeModel.setup = selection.setup
        runtimeModel.isSearching = selection.isSearching
        runtimeModel.isChoosing = selection.isChoosing
        runtimeModel.tried = selection.tried
        rewatch()
    }

    /// Metabrowser > Settings…: the pane it showed last.
    @objc func showSettings(_ sender: Any?) {
        showSettings(tab: nil)
    }

    /// Settings > CLI Setup, where a missing or rejected `metab` is explained and another
    /// found or chosen: what every start, link, and menu item that needs a runtime opens.
    func showRuntimeSettings() {
        showSettings(tab: .cliSetup)
    }

    private func handleStartupPromptAction(_ action: StartupPromptPolicy.Action) {
        switch action {
        case .none:
            break
        case .showPrompt(let prompt):
            showCLISetupPrompt(prompt)
        case .openOrKeepSettings:
            showSettings(tab: .cliSetup)
        case .closePrompt:
            cliSetupPromptWindow?.closePrompt()
        case .closePromptAndOpenCLISetup:
            cliSetupPromptWindow?.closePrompt()
            showSettings(tab: .cliSetup)
        }
    }

    private func showCLISetupPrompt(_ prompt: StartupSetupPrompt) {
        if cliSetupPromptWindow == nil {
            let controller = CLISetupPromptWindowController()
            controller.onContinue = { [weak self] in
                guard let self else { return }
                self.handleStartupPromptAction(self.startupPromptPolicy.userContinued())
            }
            controller.onOpenCheckSetup = { [weak self] in
                guard let self else { return }
                self.handleStartupPromptAction(self.startupPromptPolicy.userDismissed())
                self.showCheckSetup(nil)
            }
            controller.onAction = { [weak self] target in
                guard let self else { return }
                switch target {
                case .openCLISetup:
                    self.handleStartupPromptAction(self.startupPromptPolicy.userContinued())
                case .openCheckSetup:
                    self.handleStartupPromptAction(self.startupPromptPolicy.userDismissed())
                    self.showCheckSetup(nil)
                case .openWebsite(let url):
                    NSWorkspace.shared.open(url)
                    self.handleStartupPromptAction(self.startupPromptPolicy.userDismissed())
                case .dismiss:
                    self.handleStartupPromptAction(self.startupPromptPolicy.userDismissed())
                }
            }
            controller.onDismiss = { [weak self] in
                guard let self else { return }
                self.handleStartupPromptAction(self.startupPromptPolicy.userDismissed())
            }
            cliSetupPromptWindow = controller
        }
        if prompt.situation == .welcome {
            welcomeStore.markWelcomed(appIdentity.version)
        }
        cliSetupPromptWindow?.show(prompt)
    }

    /// Runs a non-blocking background `metab updates --json` check once at launch (respecting
    /// cache TTL and `METABROWSER_OFFLINE=1`), driving the unified Welcome / Update prompt.
    private func beginStartupUpdateCheckIfNeeded(setup: RuntimeSetup) {
        guard !hasStartedStartupUpdateCheck, !isQuitting else { return }
        hasStartedStartupUpdateCheck = true
        let isFirstLaunch = welcomeStore.isFirstLaunchOfVersion(appIdentity.version)
        updatesModel.check(
            app: appIdentity,
            eligible: { [weak self] in self?.operations.launchableSetup() },
            discovered: { [weak self] in self?.currentDiscoveredCLI() ?? .missing },
            refresh: false,
            inherited: ProcessInfo.processInfo.environment,
            onComplete: { [weak self] report in
                guard let self, !self.isQuitting, let report else { return }
                if let prompt = StartupSetupPrompt.welcome(
                    appVersion: appIdentity.version,
                    report: report,
                    isFirstLaunchOfVersion: isFirstLaunch
                ) {
                    let action = self.startupPromptPolicy.welcomeReady(
                        prompt, isSettingsVisible: self.settingsWindow?.isWindowVisible == true)
                    self.handleStartupPromptAction(action)
                } else if isFirstLaunch {
                    self.welcomeStore.markWelcomed(appIdentity.version)
                }
            })
    }

    /// Runs a non-blocking manifest-only check (`releases.json`) at startup when discovery
    /// found no runnable CLI, without delaying local CLI setup or executing any rejected CLI.
    private func beginStartupManifestOnlyCheckIfNeeded(tried: [CandidateOutcome]) {
        guard !hasStartedStartupUpdateCheck, !isQuitting, selection.launchableSetup == nil else {
            return
        }
        hasStartedStartupUpdateCheck = true
        let discovered = DiscoveredCLI.classify(setup: nil, tried: tried)
        updatesModel.check(
            app: appIdentity,
            eligible: { [weak self] in self?.operations.launchableSetup() },
            discovered: { [weak self] in
                guard let self else { return discovered }
                return DiscoveredCLI.classify(setup: self.selection.launchableSetup, tried: self.selection.tried)
            },
            refresh: false,
            inherited: ProcessInfo.processInfo.environment,
            onComplete: { [weak self] report in
                guard let self, !self.isQuitting, let report,
                    self.selection.launchableSetup == nil
                else { return }
                if self.startupPromptPolicy.isPromptVisible,
                    let current = self.cliSetupPromptWindow?.currentPrompt,
                    let enriched = current.withAppUpdate(report)
                {
                    self.cliSetupPromptWindow?.show(enriched)
                } else {
                    self.startupPromptPolicy.updateDeferredPrompt { $0.withAppUpdate(report) }
                }
            })
    }

    private func currentDiscoveredCLI() -> DiscoveredCLI {
        DiscoveredCLI.classify(setup: operations.launchableSetup(), tried: selection.tried)
    }

    private func updateDifferingOpenFoldersCount() {
        let current = operations.launchableSetup()?.runtime ?? selection.setup?.runtime
        let folders = folderSessions.filter { !$0.isWaitingForRuntime }
        runtimeModel.differingOpenFoldersCount = RuntimeUpgrade.differing(
            folders.map(\.startedRuntime), current: current).count
    }

    private func restartDifferingOpenFolders() {
        guard let latest = operations.launchableSetup()?.runtime else { return }
        let folders = folderSessions
        let differing = RuntimeUpgrade.differing(folders.map(\.startedRuntime), current: latest)
        differing.forEach { folders[$0].retry() }
        runtimeModel.differingOpenFoldersCount = 0
        if !runtimeModel.noticeIsWarning {
            runtimeModel.notice = nil
        } else if let notice = runtimeModel.notice {
            runtimeModel.notice = notice.replacingOccurrences(
                of: " Already-open folders keep their previous version until restarted.",
                with: "")
        }
    }

    private func showSettings(tab: SettingsTab?) {
        handleStartupPromptAction(startupPromptPolicy.settingsWillOpen())
        updateDifferingOpenFoldersCount()
        if settingsWindow == nil {
            let window = SettingsWindowController(
                runtime: runtimeModel,
                runtimeActions: RuntimeActions(
                    refresh: { [weak self] in self?.beginDiscovery() },
                    choose: { [weak self] in self?.chooseRuntime() },
                    restartOpenFolders: { [weak self] in self?.restartDifferingOpenFolders() }),
                plugins: pluginList,
                checkSetup: checkSetupModel,
                checkSetupActions: CheckSetupActions(refresh: { [weak self] in self?.runCheckSetup() }),
                updates: updatesModel,
                updatesActions: UpdatesActions(
                    checkAgain: { [weak self] in self?.runUpdatesCheck(refresh: true) },
                    openWebsite: { NSWorkspace.shared.open($0) }),
                folders: SettingsFolders(
                    cacheDirectory: appIdentity.cacheDirectory(),
                    logsDirectory: appIdentity.logsDirectory(),
                    openBuiltinPlugins: { [weak self] in self?.openAppFile($0) },
                    openCacheFolder: { [weak self] in self?.openCacheFolder(nil) },
                    openLogsFolder: { [weak self] in self?.openLogsFolder(nil) }),
                app: appIdentity)
            // Check Setup runs each time its pane comes on screen, unless a run is under way.
            // CLI Setup triggers one shared non-blocking Doctor run when no answer is cached yet.
            window.onShow = { [weak self] shown in
                guard let self else { return }
                if shown == .checkSetup { self.runCheckSetup() }
                if shown == .cliSetup, self.checkSetupModel.answer == nil, !self.checkSetupModel.isRunning {
                    self.runCheckSetup()
                }
                if shown == .updates, self.suppressNextUpdatesAutoCheck == false,
                    self.updatesModel.report == nil
                {
                    self.runUpdatesCheck(refresh: false)
                }
            }
            settingsWindow = window
        }
        settingsWindow?.show(tab)
    }

    /// Metabrowser > Check for Updates…: opens Settings directly to the Updates tab and
    /// triggers a fresh check (`metab updates --json --refresh`).
    @objc func checkForUpdates(_ sender: Any?) {
        suppressNextUpdatesAutoCheck = true
        showSettings(tab: .updates)
        suppressNextUpdatesAutoCheck = false
        runUpdatesCheck(refresh: true)
    }

    private func runUpdatesCheck(refresh: Bool) {
        updatesModel.check(
            app: appIdentity,
            eligible: { [weak self] in self?.operations.launchableSetup() },
            discovered: { [weak self] in self?.currentDiscoveredCLI() ?? .missing },
            refresh: refresh,
            inherited: ProcessInfo.processInfo.environment)
    }

    private func chooseRuntime() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.showsHiddenFiles = true
        panel.resolvesAliases = false  // keep ~/.local/bin/metab, not the tool venv behind it
        panel.treatsFilePackagesAsDirectories = true
        panel.directoryURL = URL(filePath: NSHomeDirectory()).appending(path: ".local/bin")
        panel.message = "Choose the metab command-line tool."
        panel.begin { [weak self] response in
            guard response == .OK, let url = panel.url else { return }
            Task { await self?.adoptChosen(url.path(percentEncoded: false)) }
        }
    }

    /// Validates the chosen file and uses it, which overtakes a search still running
    /// (`RuntimeOperations.choose`).
    private func adoptChosen(_ path: String) async {
        runtimeModel.notice = nil
        runtimeModel.noticeIsWarning = false
        runtimeModel.differingOpenFoldersCount = 0
        await operations.choose(path)
    }

    /// Help > Check Setup…: Settings > Check Setup, which runs `metab --doctor --json` each
    /// time it comes on screen, unless a run is under way, and shows its report (`DoctorRun`).
    @objc func showCheckSetup(_ sender: Any?) {
        showSettings(tab: .checkSetup)
    }

    /// Whether adopting a runtime (via Refresh, Choose metab…, or in-place recheck) should
    /// immediately re-run Doctor to refresh `CLI Setup` Sections 2 & 3 or `Check Setup`.
    static func shouldRefreshDoctorOnAdoption(
        isSettingsVisible: Bool, selectedTab: SettingsTab?
    ) -> Bool {
        guard isSettingsVisible, let selectedTab else { return false }
        return selectedTab == .cliSetup || selectedTab == .checkSetup
    }

    private func runCheckSetup() {
        guard !isQuitting else { return }
        operations.refreshTools()
        checkSetupModel.refresh(
            app: appIdentity, inherited: ProcessInfo.processInfo.environment, appBundle: Bundle.main.bundlePath,
            eligible: { [weak self] in
                guard let self, !isQuitting else { return nil }
                recheckChangedRuntime()
                return operations.launchableSetup()
            })
    }

    // MARK: - Watching the Runtime

    /// Looks at the watched files every `SetupWatch.interval` for the app's lifetime.
    private func startWatching() {
        rewatch()
        Task { [weak self] in
            while true {
                do {
                    try await Task.sleep(for: SetupWatch.interval, tolerance: SetupWatch.interval / 2)
                } catch {
                    return  // cancelled, which only ending the app does
                }
                self?.lookForRuntimeChanges()
            }
        }
    }

    /// Open requests check immediately because the watch waits for files to settle.
    private func recheckChangedRuntime() {
        if let runtime = selection.setup?.runtime, !selection.isUnverified,
           !runtime.isCurrent(fingerprint: FileFingerprint.of(runtime.executable)) {
            beginRecheck()
        }
    }

    /// Watches the runtime's file against the fingerprint it was validated with, or,
    /// with no runtime, every place discovery looks for `metab` and every candidate the
    /// last search tried. A watch is replaced only when the runtime changes, so a change
    /// it has seen once still settles.
    private func rewatch() {
        if let runtime = selection.setup?.runtime {
            guard watch == nil || runtime != watchedRuntime else { return }
            watchedRuntime = runtime
            watchedPaths = []
            watch = SetupWatch(runtime: runtime)
            return
        }
        let env = DiscoveryEnvironment.live(saved: settings.load()?.runtime)
        let metab = SetupWatch.metabPaths(
            cheap: RuntimeDiscovery.cheapCandidates(env).map(\.0), tried: selection.tried,
            binDirectory: runtimeModel.guide?.binDirectory)
        let uv = SetupGuide.uvCandidates(home: env.home, environment: env.environment, loginPath: lastLoginPath)
        guard watch == nil || watchedRuntime != nil || metab + uv != watchedPaths else { return }
        watchedRuntime = nil
        watchedPaths = metab + uv
        watch = SetupWatch(waitingFor: metab, uv: uv)
    }

    /// Skipped while a search, recheck, or choice runs, so a change it has not seen stays
    /// pending in the watch until the next look, and no automatic check overtakes a file
    /// the user chose.
    private func lookForRuntimeChanges() {
        guard !selection.isBusy, let action = watch?.look() else { return }
        switch action {
        case .recheck: beginRecheck()
        case .discover: beginDiscovery()
        case .replan: Task { await prepareGuide() }
        }
    }

    /// Reports the last search and asks uv, when available, where to watch for metab.
    private func prepareGuide() async {
        guideRequests += 1
        let request = guideRequests
        runtimeModel.isPreparingGuide = true
        defer { if request == guideRequests { runtimeModel.isPreparingGuide = false } }
        let env = DiscoveryEnvironment.live(saved: nil)
        let candidates = SetupGuide.uvCandidates(home: env.home, environment: env.environment, loginPath: lastLoginPath)
        // Only a uv no other account can change is run (ExecutableTrust).
        let uv = await UvToolDirectory.survey(candidates, env: env, refusal: { ExecutableTrust.refusal($0) })
        for refused in uv.refused {
            AppLog.app.error(
                "not running \(refused.path, privacy: .public): \(refused.reason, privacy: .public)")
        }
        if let ran = uv.run, let reason = uv.failure {
            // The guide names the directory it waits in, so the user sees the guess.
            AppLog.app.error(
                "\(ran, privacy: .public) did not say where it installs tools (\(reason, privacy: .public)); waiting in \(uv.binDirectory, privacy: .public), uv's documented default"
            )
        }
        // A runtime that arrived meanwhile, or a newer request, makes this one moot.
        guard request == guideRequests, selection.setup == nil else { return }
        let tools = RuntimeDiscovery.resolveTools(in: env, loginPath: lastLoginPath)
        runtimeModel.guide = SetupGuide(
            tried: selection.tried, binDirectory: uv.binDirectory, home: env.home, refusedUv: uv.refused,
            uvInstalled: uv.run != nil, uvPath: uv.run, ghPath: tools.gh)
        rewatch()
    }

    /// Holds new servers off the runtime, whose file changed, and checks it again, unless
    /// a search, recheck, or choice already running settles it first
    /// (`RuntimeOperations.beginRecheck`). A new compatible version is adopted, with an
    /// offer to restart the servers started from the old one; anything else leaves no
    /// runtime, and a search looks for another.
    private func beginRecheck() {
        operations.beginRecheck()
    }

    /// Offers to restart the open servers that `current`'s executable started at another
    /// version. Restarting them is the user's choice: a restart reloads every window. A
    /// folder whose server never started, such as a restored one not yet brought forward, is
    /// not offered, and one waiting for a runtime starts from `current` anyway.
    ///
    /// The offer is a sheet, not `runModal`: this runs inside a main-actor task, and a
    /// modal loop entered from a main-queue job stops every other main-actor job,
    /// quitting included, until the alert closes.
    private func offerRestart(for current: Runtime) {
        guard !isOfferingRestart else { return }
        let folders = folderSessions.filter { !$0.isWaitingForRuntime }
        let outdated = RuntimeUpgrade.outdated(folders.map(\.startedRuntime), current: current).map { folders[$0] }
        guard let window = outdated.lazy.compactMap({ $0.windows.first?.window }).first else { return }
        let prompt = RuntimeUpgrade.prompt(outdated: outdated.compactMap(\.startedRuntime), current: current)
        isOfferingRestart = true
        let alert = NSAlert()
        alert.messageText = prompt.title
        alert.informativeText = prompt.message
        alert.addButton(withTitle: prompt.primaryButton)
        alert.addButton(withTitle: prompt.secondaryButton)
        window.makeKeyAndOrderFront(nil)
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self else { return }
            isOfferingRestart = false
            guard response == .alertFirstButtonReturn else {
                AppLog.app.info("restart after the upgrade declined; File > Restart Server restarts a folder")
                return
            }
            // Chosen now, not when the sheet opened: an upgrade, a restart, or a rejection
            // may have come since. With no runtime accepted now, nothing is stopped.
            guard let latest = operations.launchableSetup()?.runtime else {
                AppLog.app.error("not restarting after the upgrade: no metab Metabrowser can run is selected now")
                if !selection.isBusy { showRuntimeSettings() }
                return
            }
            let folders = folderSessions
            RuntimeUpgrade.outdated(folders.map(\.startedRuntime), current: latest).forEach { folders[$0].retry() }
        }
    }

    // MARK: - About and Help

    /// The standard About panel, showing the native app version (with `-dev` for
    /// development builds), build number, and short commit hash on the standard version
    /// line, the connected `metab` CLI version when a verified backend is available, the
    /// author's credit and repository link, and a concise license and no-warranty notice.
    @objc func showAbout(_ sender: Any?) {
        let prior = aboutPanel
        prior?.orderOut(nil)
        let existing = Set(NSApp.windows.map(ObjectIdentifier.init))
        let options = Self.aboutPanelOptions(
            identity: appIdentity,
            metabVersion: selection.launchableSetup?.runtime.version)
        NSApp.orderFrontStandardAboutPanel(options: options)
        aboutPanel = NSApp.windows.first { !existing.contains(ObjectIdentifier($0)) } ?? prior
    }

    static let aboutLicenseNotice = "AGPL-3.0-or-later · Provided without warranty. See LICENSE."

    static func aboutPanelOptions(
        identity: AppIdentity,
        metabVersion: String?
    ) -> [NSApplication.AboutPanelOptionKey: Any] {
        let centered = NSMutableParagraphStyle()
        centered.alignment = .center
        // Match AppKit's standard About panel version line (`NSFont.labelFontSize`,
        // `NSColor.controlTextColor`) so both version lines and the credits share one
        // font size and ink (`docs/design-system.md`, "Native macOS App").
        let font = NSFont.systemFont(ofSize: NSFont.labelFontSize)
        let ink = NSColor.controlTextColor
        let credit: [NSAttributedString.Key: Any] = [
            .font: font,
            .foregroundColor: ink,
            .paragraphStyle: centered,
        ]
        let credits = NSMutableAttributedString()
        if let cliLine = AppIdentity.aboutCLIVersionLine(metabVersion: metabVersion) {
            let cliParagraph = NSMutableParagraphStyle()
            cliParagraph.alignment = .center
            cliParagraph.paragraphSpacing = 6
            credits.append(NSAttributedString(string: "\(cliLine)\n", attributes: [
                .font: font,
                .foregroundColor: ink,
                .paragraphStyle: cliParagraph,
            ]))
        }
        credits.append(NSAttributedString(string: "By ", attributes: credit))
        credits.append(NSAttributedString(string: ProjectLinks.authorName, attributes: [
            .font: font,
            .link: ProjectLinks.author,
            .paragraphStyle: centered,
        ]))
        credits.append(NSAttributedString(string: "\n", attributes: credit))
        let repository = ProjectLinks.repository
        credits.append(NSAttributedString(string: repository.absoluteString, attributes: [
            .font: font,
            .link: repository,
            .paragraphStyle: centered,
        ]))
        credits.append(NSAttributedString(string: "\n", attributes: credit))
        let licenseParagraph = NSMutableParagraphStyle()
        licenseParagraph.alignment = .center
        licenseParagraph.paragraphSpacingBefore = 6
        credits.append(NSAttributedString(string: Self.aboutLicenseNotice, attributes: [
            .font: font,
            .foregroundColor: ink,
            .paragraphStyle: licenseParagraph,
        ]))
        return [
            .applicationName: identity.name,
            .applicationVersion: identity.aboutApplicationVersion,
            .version: identity.aboutBuildVersion,
            .credits: credits,
        ]
    }

    /// Creates the folder first, since it holds nothing until a folder has been served.
    @objc func openLogsFolder(_ sender: Any?) {
        let directory = appIdentity.logsDirectory()
        do {
            try FileManager.default.createDirectory(
                at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        } catch {
            AppLog.app.error("could not create the logs folder: \(error, privacy: .public)")
            return refuse(
                "Could not open the logs folder",
                "\(directory.path(percentEncoded: false)) could not be created: \(error.localizedDescription) "
                    + "Check that ~/Library/Logs is a folder you can write to.")
        }
        openAppFile(directory)
    }

    /// Opens the Metabrowser repository cache folder so the user can browse it directly,
    /// creating an owner-only directory first if no repository has been cached yet.
    @objc func openCacheFolder(_ sender: Any?) {
        let directory = appIdentity.cacheDirectory()
        do {
            try FileManager.default.createDirectory(
                at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        } catch {
            AppLog.app.error("could not create the cache folder: \(error, privacy: .public)")
            return refuse(
                "Could not open the cache folder",
                "\(directory.path(percentEncoded: false)) could not be created: \(error.localizedDescription) "
                    + "Check that ~/.cache is a folder you can write to.")
        }
        openAppFile(directory)
    }

    /// App-owned diagnostics open in their own folder, outside Open Recent. If no
    /// runtime can serve them, keep Finder recovery explicit so logs remain reachable.
    private func openAppFile(_ url: URL) {
        let path = FileChecks.canonicalPath(url.path(percentEncoded: false))
        guard let target = OpenTarget.resolve(path, kind: OpenTarget.Kind(of: path), openRoots: [String]()) else {
            return request(url, inOwnFolder: true, as: .openedForTheApp)
        }
        let existing = sessions[SessionRoot.folder(URL(filePath: target.root)).key] as? FolderSession
        recheckChangedRuntime()
        if existing?.isServing == true || operations.launchableSetup() != nil {
            request(url, inOwnFolder: true, as: .openedForTheApp, finderRecovery: url)
            return
        }
        let alert = NSAlert()
        alert.messageText = "Metabrowser needs metab to open this location"
        alert.informativeText = "Click Open CLI Setup… to configure metab and browse \(url.lastPathComponent). "
            + "You can also reveal it in Finder while repairing the runtime.\n\n\(path)"
        alert.addButton(withTitle: "Open CLI Setup…")
        alert.addButton(withTitle: "Reveal in Finder")
        alert.addButton(withTitle: "Cancel")
        switch alert.runModal() {
        case .alertFirstButtonReturn: showRuntimeSettings()
        case .alertSecondButtonReturn: NSWorkspace.shared.activateFileViewerSelecting([url])
        default: break
        }
    }

    /// Help > Open Event Log: Metabrowser's own log of what its servers did, in a Metabrowser
    /// window. `metab` says where the log is and which segment is newest
    /// (`EventLogLocation`), and the segment opens in a window on the log's own directory,
    /// not inside an open folder that holds it, and without a place in Open Recent
    /// (`EventLogLocation.Action`). A log that does not exist yet, or a `metab` that cannot
    /// say, is told in an alert, not left as a menu item that does nothing.
    @objc func openEventLog(_ sender: Any?) {
        guard let setup = selection.setup else {
            if !selection.isBusy { showRuntimeSettings() }
            return
        }
        let folder = appIdentity.supportDirectory()
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        Task {
            let answer = await EventLogLocation.locate(
                folder: folder.path(percentEncoded: false), with: setup,
                inherited: ProcessInfo.processInfo.environment)
            onRunLoop { [weak self] in
                switch EventLogLocation.action(for: answer) {
                case .open(let segment):
                    self?.request(segment, inOwnFolder: true, as: .openedForTheApp)
                case .tell(let title, let message, let recovery):
                    if case .unavailable(let reason) = answer {
                        AppLog.app.error("could not ask metab where the event log is: \(reason, privacy: .public)")
                    }
                    self?.refuse(title, message, recovery: recovery)
                }
            }
        }
    }

    func perform(_ item: ProjectMenuItem) {
        switch item.action {
        case .openExternalURL(let url):
            openExternalURL(url)
        case .openRepositoryMirror(let repository):
            if let onOpenRepositoryMirror {
                onOpenRepositoryMirror(repository)
            } else {
                openNativeRepository(repository)
            }
        }
    }

    @objc func openWebsite(_ sender: Any?) {
        perform(.website)
    }

    @objc func openDocumentation(_ sender: Any?) {
        perform(.documentation)
    }

    @objc func openCode(_ sender: Any?) {
        perform(.code)
    }

    // MARK: - Website data

    /// Metabrowser > Clear Website Data…: empties the store every web pane shares
    /// (`WebDataStore`), for one site that stored something or for all of them, which signs
    /// you out of each in every window, then reloads, signed out, each open page's popover
    /// whose site's data was cleared, whether a window shows the page or its folder is in
    /// the background. Cancel is the default button, as for the clone question, so a stray
    /// Return keeps the sign-in.
    @objc func clearWebsiteData(_ sender: Any?) {
        Task {
            let sites = await WebDataStore.sites()
            let clearing = askWhichWebsiteDataToClear(sites)
            switch clearing {
            case .cancelled: return
            case .all: AppLog.app.info("clearing website data: every site")
            case .sites: AppLog.app.info("clearing website data: one site")
            }
            await WebDataStore.clear(clearing)
            for page in folderSessions.flatMap(\.pages) { page.reloadWebPopover(after: clearing) }
        }
    }

    /// Asks which sites' data to clear, from a pop-up of `WebDataClearing.menu(sites)`.
    private func askWhichWebsiteDataToClear(_ sites: [String]) -> WebDataClearing {
        let alert = NSAlert()
        alert.messageText = "Clear website data?"
        alert.informativeText =
            "This signs you out of the websites Metabrowser shows in its own web views, such as View on GitHub, and removes the cookies, cache, and other data they stored there. It does not change your gh sign-in, your browser, or Metabrowser’s own settings."
        let choice = NSPopUpButton(frame: NSRect(x: 0, y: 0, width: 260, height: 26), pullsDown: false)
        for title in WebDataClearing.menu(sites) {
            choice.menu?.addItem(title.map { NSMenuItem(title: $0, action: nil, keyEquivalent: "") } ?? .separator())
        }
        choice.selectItem(at: 0)
        alert.accessoryView = choice
        alert.addButton(withTitle: "Cancel")  // the first button is the default
        let clear = alert.addButton(withTitle: "Clear")
        clear.hasDestructiveAction = true
        let confirmed = alert.runModal() == .alertSecondButtonReturn
        return WebDataClearing(confirmed: confirmed, selected: choice.indexOfSelectedItem, sites: sites)
    }
}
