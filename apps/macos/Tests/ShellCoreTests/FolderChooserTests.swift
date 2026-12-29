import Foundation
import Testing
@testable import ShellCore

@Suite struct RootMarkTests {
    /// `static/icons.js`, the page's icon registry.
    private static let icons: String = {
        let package = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        let file = package.appending(path: "../../src/metabrowser/static/icons.js").standardizedFileURL
        return (try? String(contentsOf: file, encoding: .utf8)) ?? ""
    }()

    /// The SVG elements of the entry `id` in `icons.js`: what lies between its `<svg>` tags.
    private static func pageMarkup(_ id: String) -> String? {
        guard let key = icons.range(of: "\n    \(id):"),
              let end = icons.range(of: "</svg>", range: key.upperBound..<icons.endIndex),
              let start = icons.range(of: "><", range: key.upperBound..<end.lowerBound)
        else { return nil }
        return String(icons[icons.index(after: start.lowerBound)..<end.lowerBound])
    }

    /// The `viewBox` attribute of the entry `id` in `icons.js`.
    private static func pageViewBox(_ id: String) -> String? {
        guard let key = icons.range(of: "\n    \(id):"),
              let end = icons.range(of: "</svg>", range: key.upperBound..<icons.endIndex)
        else { return nil }
        let slice = icons[key.upperBound..<end.lowerBound]
        if let attr = slice.range(of: #"viewBox=""#),
           let close = slice[attr.upperBound...].firstIndex(of: "\"")
        {
            return String(slice[attr.upperBound..<close])
        }
        return slice.contains("${SA}") ? "0 0 24 24" : nil
    }

    /// The page's glyph for each kind of root, by `kind` in `GET /api/identity`: what the
    /// server writes into the page's first paint (`source-kind-glyphs.json`).
    private static let kindGlyphs: [String: (id: String, viewBox: String, elements: String)] = {
        let package = URL(filePath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent()
        let file = package.appending(path: "../../src/metabrowser/static/source-kind-glyphs.json").standardizedFileURL
        guard let data = try? Data(contentsOf: file),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: [String: String]]
        else { return [:] }
        return object.compactMapValues { entry in
            guard let id = entry["id"], let elements = entry["elements"] else { return nil }
            return (id, entry["viewBox"] ?? "0 0 24 24", elements)
        }
    }()

    @Test func everyRootsMarkIsTheGlyphThePageDrawsForItsKind() throws {
        #expect(!Self.kindGlyphs.isEmpty, "static/source-kind-glyphs.json is readable from the test")
        #expect(
            Set(Self.kindGlyphs.keys) == Set(FolderKind.allCases.map(\.rawValue)), "the page draws the same kinds")
        for kind in FolderKind.allCases {
            let page = try #require(Self.kindGlyphs[kind.rawValue], "the page has a glyph for \(kind)")
            let mark = RootMark(kind)
            #expect(mark.kind == kind)
            #expect(page.elements == mark.markup, "RootMark.\(mark) matches the page's \(page.id)")
            #expect(page.viewBox == mark.viewBox, "RootMark.\(mark) matches the page's viewBox for \(page.id)")
            #expect(page.id == mark.glyphID)
        }
    }

    @Test func theOrdinaryFolderIsThePagesFolder() throws {
        #expect(!Self.icons.isEmpty, "static/icons.js is readable from the test")
        #expect(Self.icons.contains("Lucide v1.17.0"), "the page's glyphs are the version the marks copy")
        let page = try #require(Self.pageMarkup("folder"), "icons.js has a `folder` entry")
        let viewBox = try #require(Self.pageViewBox("folder"), "icons.js has a viewBox for `folder`")
        #expect(page == RootMark.folder.markup)
        #expect(viewBox == RootMark.folder.viewBox)
        #expect(Self.icons.contains("// Lucide `\(RootMark.folder.glyphID)`"))
        #expect(RootMark.folder.kind == nil)
    }

    @Test func theMarksDrawWithTheStrokeThePageGivesItsGlyphs() {
        for attribute in [
            #"fill="none""#, #"stroke-width="2""#, #"stroke-linecap="round""#,
            #"stroke-linejoin="round""#,
        ] {
            #expect(Self.icons.contains(attribute), "icons.js draws with \(attribute)")
            for mark in RootMark.allCases { #expect(mark.svg.contains(attribute)) }
        }
        for mark in RootMark.allCases {
            #expect(mark.svg.contains(#"viewBox="\#(mark.viewBox)""#))
        }
    }

    @Test func eachKindOfRootHasItsMark() {
        #expect(RootMark(.folder) == .plainFolder)
        #expect(RootMark(.git) == .gitCheckout)
        #expect(RootMark(.mirror) == .mirror)
        for kind in FolderKind.allCases { #expect(RootMark(kind).kind == kind) }
    }

    @Test func aRecentTargetHasTheMarkItsModeAndItsCheckoutFlagSay() {
        let when = "2026-11-18T00:00:00Z"
        #expect(RootMark(RecentTarget(mode: .folder, root: "/a", openedAt: when)) == .plainFolder)
        #expect(RootMark(RecentTarget(mode: .folder, root: "/a", openedAt: when, git: true)) == .gitCheckout)
        #expect(RootMark(RecentTarget(mode: .mirror, root: "https://github.com/o/r", openedAt: when)) == .mirror)
    }

    @Test func aRootsMarkIsNeverTheOrdinaryFoldersAndTheKindsAreFourShapes() {
        // The ordinary folder is a folder above the root; each kind of root differs from it
        // and from each other, so the root of a path stands out in a menu of folders.
        let shapes = RootMark.allCases.map(\.markup)
        #expect(Set(shapes).count == RootMark.allCases.count)
        for kind in FolderKind.allCases { #expect(RootMark(kind) != .folder) }
        #expect(Set(RootMark.allCases.map(\.label)).count == RootMark.allCases.count)
    }

    @Test func aMarkSaysItsKindInTheWordsMetabHas() {
        // `KIND_LABELS` in root_identity.py.
        #expect(RootMark.plainFolder.label == "Local folder")
        #expect(RootMark.gitCheckout.label == "Local Git checkout")
        #expect(RootMark.mirror.label == "Cloud mirror")
        #expect(RootMark.folder.svg.hasPrefix("<svg") && RootMark.folder.svg.hasSuffix("</svg>"))
    }

    @Test func aSubtitledItemsMarkIsRaisedToItsTitlesLine() {
        let layout = RootMark.TitleLineLayout(mark: CGSize(width: 16, height: 16))
        #expect(RootMark.TitleLineLayout.rise == 7)
        // A 30-point image with the mark at its top, so the mark's middle is 7 points above
        // the image's, which AppKit centers on the item.
        #expect(layout.size == CGSize(width: 16, height: 30))
        #expect(layout.mark == CGRect(x: 0, y: 14, width: 16, height: 16))
        #expect(layout.mark.midY - layout.size.height / 2 == RootMark.TitleLineLayout.rise)
        // A whole point up, so the mark lands on whole pixels at 1x and 2x.
        #expect(layout.mark.minY == layout.mark.minY.rounded())
    }

    @Test func aTruncationKeepsTheEndsOfTheText() {
        #expect(FolderChooser.middleTruncated("abcdefgh", keeping: 3) == "ab…h")
        #expect(FolderChooser.middleTruncated("abcdefgh", keeping: 4) == "ab…gh")
        #expect(FolderChooser.middleTruncated("abcdefgh", keeping: 0) == "…")
        #expect(FolderChooser.middleTruncated("abcdefgh", keeping: 8) == "abcdefgh")
        #expect(FolderChooser.middleTruncated("~/a/é/z", keeping: 4) == "~/…/z")
    }

    @Test func aSubtitleThatFitsIsShownWholeAndOneThatDoesNotIsCutAsLittleAsFits() {
        var asked: [String] = []
        // Fits in 12 characters, as a stand-in for AppKit's one line.
        let fits = { (text: String) -> Bool in
            asked.append(text)
            return text.count <= 12
        }
        #expect(FolderChooser.oneLine("~/notes", fits: fits) == "~/notes")
        #expect(asked == ["~/notes"])
        asked = []
        let location = "~/Documents/projects/2026/drafts"
        let shown = FolderChooser.oneLine(location, fits: fits)
        #expect(shown == "~/Docu…rafts")
        #expect(shown == FolderChooser.middleTruncated(location, keeping: 11))
        // The whole, then a binary search: what comes back was asked about.
        #expect(asked.first == location && asked.contains(shown))
        #expect(asked.count <= 1 + Int(log2(Double(location.count))) + 1)
        #expect(FolderChooser.oneLine("", fits: { _ in false }) == "")
        #expect(FolderChooser.oneLine("abc", fits: { $0 == "…" }) == "…")
    }
}

@Suite struct FolderChooserTests {
    private static let home = "/Volumes/Home"

    private func open(_ key: String, _ shown: FolderChooser.Shown, mark: RootMark = .plainFolder) -> FolderChooser.OpenFolder {
        FolderChooser.OpenFolder(
            key: key, title: (key as NSString).lastPathComponent, location: key.replacingOccurrences(of: Self.home, with: "~"),
            mark: mark, shown: shown)
    }

    private func recent(_ root: String, mode: RecentTarget.Mode = .folder, git: Bool = false) -> RecentTargets.Item {
        let target = RecentTarget(mode: mode, root: root, openedAt: "2026-11-18T00:00:00Z", git: git)
        return RecentTargets.items([target], opensURLs: true, home: Self.home)[0]
    }

    @Test func theMenuListsOpenFoldersInOpenOrderThenRecentOnesThatAreNotOpen() {
        let rows = FolderChooser.menuRows(
            open: [open("/Volumes/Home/b", .background), open("/Volumes/Home/a", .here), open("/Volumes/Home/c", .inAnotherWindow)],
            recent: [
                recent("/Volumes/Home/a/"), recent("/Volumes/Home/d"), recent("/Volumes/Home/e", git: true),
                recent("https://github.com/o/r", mode: .mirror),
            ],
            home: Self.home)
        #expect(rows.map(\.title) == ["b", "a", "c", "d", "e", "r"])
        #expect(rows.map(\.section) == [.open, .open, .open, .recent, .recent, .recent])
        #expect(rows.map(\.isChecked) == [false, true, false, false, false, false])
        #expect(
            rows.map(\.subtitle) == ["~/b", "~/a", FolderChooser.inAnotherWindow, "~/d", "~/e", "github.com/o/r"])
        // Each recent row has its own kind's mark, from what the list holds of it.
        #expect(rows.map(\.mark) == [.plainFolder, .plainFolder, .plainFolder, .plainFolder, .gitCheckout, .mirror])
        #expect(rows[3].target == .recent(URL(filePath: "/Volumes/Home/d", directoryHint: .isDirectory)))
    }

    @Test func theTitleMenuCapsRecentTargetsAfterRemovingOpenFolders() {
        let folders = [open("/Volumes/Home/recent0", .here)]
        let recents = (0..<20).map { recent("/Volumes/Home/recent\($0)") }
        let rows = FolderChooser.menuRows(open: folders, recent: recents, home: Self.home)
        #expect(rows.filter { $0.section == .open }.map(\.title) == ["recent0"])
        #expect(rows.filter { $0.section == .recent }.map(\.title) == (1...16).map { "recent\($0)" })
    }

    @Test func anOpenRepositoryIsNotListedAgainAmongTheRecent() {
        let rows = FolderChooser.menuRows(
            open: [open("https://github.com/o/r", .background, mark: .mirror)],
            recent: [recent("https://github.com/o/r", mode: .mirror)], home: Self.home)
        #expect(rows.count == 1)
        #expect(rows[0].section == .open)
    }

    @Test func theTitleMenuFocusesOpenTargetsAndOpensRecentTargetsSeparately() {
        typealias C = FolderChooser
        let folder = URL(filePath: "/d", directoryHint: .isDirectory)
        let mirror = URL(string: "https://github.com/o/r")!
        #expect(C.menuAction(for: .open("/a", .here)) == .nothing)
        #expect(C.menuAction(for: .open("/b", .background)) == .bringForward("/b"))
        #expect(C.menuAction(for: .open("/c", .inAnotherWindow)) == .bringForward("/c"))
        #expect(C.menuAction(for: .recent(folder)) == .openInNewWindow(folder))
        #expect(C.menuAction(for: .recent(mirror)) == .openInNewWindow(mirror))
    }

    @Test func eachChoiceInTheSwitchFolderPanelDoesWhatTheTableSays() {
        typealias C = FolderChooser
        let url = URL(filePath: "/d", directoryHint: .isDirectory)
        #expect(C.action(for: .open("/a", .here), newWindow: false) == .nothing)
        #expect(C.action(for: .open("/b", .background), newWindow: false) == .showHere("/b"))
        #expect(C.action(for: .open("/c", .inAnotherWindow), newWindow: false) == .bringForward("/c"))
        #expect(C.action(for: .recent(url), newWindow: false) == .openHere(url))
        #expect(C.action(for: .open("/a", .here), newWindow: true) == .newWindow("/a"))
        #expect(C.action(for: .open("/b", .background), newWindow: true) == .newWindow("/b"))
        #expect(C.action(for: .open("/c", .inAnotherWindow), newWindow: true) == .newWindow("/c"))
        #expect(C.action(for: .recent(url), newWindow: true) == .openInNewWindow(url))
    }

    @Test func thePanelPutsTheFolderShownLastFirstAndThisWindowsFolderLast() {
        let folders = [
            open("/Volumes/Home/a", .here), open("/Volumes/Home/b", .background), open("/Volumes/Home/c", .inAnotherWindow),
            open("/Volumes/Home/never", .background),
        ]
        let rows = FolderChooser.panelRows(
            open: folders, byRecency: ["/Volumes/Home/a", "/Volumes/Home/c", "/Volumes/Home/b"], recent: [recent("/Volumes/Home/d")],
            home: Self.home)
        #expect(rows.map(\.title) == ["c", "b", "never", "d", "a"])
        #expect(rows.last?.isChecked == true)
    }

    @Test func thePanelMatchesEveryWordInTheTitleOrTheLocation() {
        let rows = FolderChooser.menuRows(
            open: [open("/Volumes/Home/wrk/métabrowser", .here), open("/Volumes/Home/notes", .inAnotherWindow)],
            recent: [recent("https://github.com/jlevy/kpress", mode: .mirror)], home: Self.home)
        #expect(FolderChooser.matching(rows, query: "").count == 3)
        #expect(FolderChooser.matching(rows, query: "META").map(\.title) == ["métabrowser"])
        #expect(FolderChooser.matching(rows, query: "wrk meta").map(\.title) == ["métabrowser"])
        // A folder another window shows is found by its location, not its subtitle.
        #expect(FolderChooser.matching(rows, query: "~/notes").map(\.title) == ["notes"])
        #expect(FolderChooser.matching(rows, query: "another").isEmpty)
        #expect(FolderChooser.matching(rows, query: "github jlevy").map(\.title) == ["kpress"])
    }
}

@Suite struct FolderSwitcherTests {
    private func row(_ title: String, _ target: FolderChooser.Target) -> FolderChooser.Row {
        FolderChooser.Row(
            section: .open, title: title, subtitle: "~/\(title)", location: "~/\(title)", mark: .folder,
            isChecked: target == .open("/\(title)", .here), target: target)
    }

    private var rows: [FolderChooser.Row] {
        [
            row("beta", .open("/beta", .background)), row("gamma", .open("/gamma", .inAnotherWindow)),
            row("delta", .recent(URL(filePath: "/delta", directoryHint: .isDirectory))), row("alpha", .open("/alpha", .here)),
        ]
    }

    @Test func itOpensOnTheFirstRowAndReturnGoesBackToTheFolderShownBefore() {
        let switcher = FolderSwitcher(rows: rows)
        #expect(switcher.selected == 0)
        #expect(switcher.choice(newWindow: false) == .showHere("/beta"))
        #expect(switcher.choice(newWindow: true) == .newWindow("/beta"))
        #expect(FolderSwitcher(rows: []).selected == nil)
        #expect(FolderSwitcher(rows: []).choice(newWindow: false) == nil)
    }

    @Test func theSelectionMovesAndStopsAtEitherEnd() {
        var switcher = FolderSwitcher(rows: rows)
        switcher.move(by: -1)
        #expect(switcher.selected == 0)
        switcher.move(by: 2)
        #expect(switcher.choice(newWindow: false) == .openHere(URL(filePath: "/delta", directoryHint: .isDirectory)))
        switcher.move(by: 5)
        #expect(switcher.selected == 3)
        #expect(switcher.choice(newWindow: false) == FolderChooser.Action.nothing)
        switcher.select(1)
        #expect(switcher.choice(newWindow: false) == .bringForward("/gamma"))
        switcher.select(9)
        #expect(switcher.selected == 1)
    }

    @Test func aSearchSelectsItsFirstMatch() {
        var switcher = FolderSwitcher(rows: rows)
        switcher.move(by: 2)
        switcher.search("ALPHA")
        #expect(switcher.shown.map(\.title) == ["alpha"])
        #expect(switcher.selected == 0)
        switcher.search("nothing like it")
        #expect(switcher.selected == nil)
        #expect(switcher.closable == nil)
        switcher.search("")
        #expect(switcher.shown.count == 4)
    }

    @Test func onlyAnOpenFolderCanBeClosedAndTheListKeepsItsPlace() {
        var switcher = FolderSwitcher(rows: rows)
        #expect(switcher.closable == "/beta")
        switcher.select(2)
        #expect(switcher.closable == nil)
        switcher.select(3)
        #expect(switcher.closable == "/alpha")
        switcher.reload(Array(rows.dropLast()))
        #expect(switcher.selected == 2)
        switcher.search("a")
        switcher.select(1)
        switcher.reload(rows.filter { $0.title != "gamma" })
        #expect(switcher.query == "a")
        #expect(switcher.shown.map(\.title) == ["beta", "delta", "alpha"])
        #expect(switcher.selected == 1)
    }

    @Test func theFieldsKeysMoveChooseAndCloseThePanel() {
        let switcher = FolderSwitcher(rows: rows)
        let command = { (key: FolderSwitcher.Key) in switcher.command(for: key, text: "") }
        #expect(command(.init(command: "moveUp:")) == .move(-1))
        #expect(command(.init(command: "moveDown:")) == .move(1))
        #expect(command(.init(command: "insertNewline:", isReturn: true)) == .choose(newWindow: false))
        #expect(command(.init(command: "cancelOperation:")) == .dismiss)
        // Option-Return arrives as the field editor's own new line.
        #expect(
            command(.init(command: "insertNewlineIgnoringFieldEditor:", isReturn: true, option: true))
                == .choose(newWindow: true))
        #expect(command(.init(command: "insertNewline:", isReturn: true, option: true)) == .choose(newWindow: true))
        // Typing, deleting, and moving the caret are the field's.
        for other in ["insertText:", "deleteBackward:", "moveLeft:", "moveToBeginningOfLine:", "selectAll:"] {
            #expect(command(.init(command: other)) == .edit)
        }
    }

    @Test func commandDeleteClearsTypedTextAndClosesAFolderOnlyWithTheFieldEmpty() {
        var switcher = FolderSwitcher(rows: rows)
        let commandDelete = FolderSwitcher.Key(command: "deleteToBeginningOfLine:")
        #expect(switcher.command(for: commandDelete, text: "") == .close("/beta"))
        // With text typed, it deletes the text, whichever row is selected, this window's own
        // folder's included.
        switcher.search("alp")
        #expect(switcher.closable == "/alpha")
        #expect(switcher.command(for: commandDelete, text: "alp") == .edit)
        #expect(switcher.command(for: commandDelete, text: " ") == .edit)
        // Cleared, the panel lists every row again with the first selected, and that one
        // is what Command-Delete now closes.
        switcher.search("")
        #expect(switcher.command(for: commandDelete, text: "") == .close("/beta"))
        // A recent row is not open, so there is nothing to close.
        switcher.select(2)
        #expect(switcher.command(for: commandDelete, text: "") == .edit)
        #expect(FolderSwitcher(rows: []).command(for: commandDelete, text: "") == .edit)
    }

    @Test func controlOEditsTheFieldAndTabKeepsTheFocusInIt() {
        let switcher = FolderSwitcher(rows: rows)
        // Control-O sends Option-Return's command, but is not Return: it opens no window.
        let controlO = FolderSwitcher.Key(command: "insertNewlineIgnoringFieldEditor:", isReturn: false)
        #expect(switcher.command(for: controlO, text: "be") == .edit)
        #expect(switcher.command(for: .init(command: "insertTab:"), text: "") == .ignore)
        #expect(switcher.command(for: .init(command: "insertBacktab:"), text: "be") == .ignore)
    }

    @Test func thePanelOpensCenteredBelowTheWindowsTopAndStaysOnScreen() {
        let size = CGSize(width: 480, height: 360)
        let visible = CGRect(x: 0, y: 75, width: 1470, height: 844)
        let window = CGRect(x: 100, y: 200, width: 1000, height: 700)
        let drop = FolderSwitcher.dropBelowWindowTop
        #expect(
            FolderSwitcher.frame(size: size, over: window, visible: visible)
                == CGRect(x: 360, y: 900 - drop - 360, width: 480, height: 360))
        #expect(FolderSwitcher.frame(size: size, over: window, visible: nil).origin.x == 360)
        // A short window near the bottom of the screen: the panel rises to its bottom edge.
        let short = CGRect(x: 100, y: 75, width: 600, height: 300)
        #expect(FolderSwitcher.frame(size: size, over: short, visible: visible).minY == visible.minY)
        // A window dragged partly off the left or right edge keeps the panel on screen.
        let left = CGRect(x: -500, y: 200, width: 600, height: 700)
        #expect(FolderSwitcher.frame(size: size, over: left, visible: visible).minX == visible.minX)
        let right = CGRect(x: 1300, y: 200, width: 600, height: 700)
        #expect(FolderSwitcher.frame(size: size, over: right, visible: visible).maxX == visible.maxX)
        // A screen too small for the panel keeps its top left corner, and so its field, on it.
        let tiny = CGRect(x: 10, y: 20, width: 400, height: 300)
        let frame = FolderSwitcher.frame(size: size, over: window, visible: tiny)
        #expect(frame.minX == tiny.minX && frame.maxY == tiny.maxY)
    }
}
