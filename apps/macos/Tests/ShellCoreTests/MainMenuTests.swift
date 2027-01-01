import AppKit
import Carbon.HIToolbox
import ShellCore
import Testing
@testable import Metabrowser

struct MainMenuTests {
    private final class RecentFolders: NSObject, NSMenuDelegate {}

    // The menu normally sends these selectors to the active window. Recording the
    // action lets the test exercise AppKit's key lookup without taking focus or
    // moving a window into another Space.
    private final class WindowActions: NSObject {
        var actions: [Selector] = []

        @objc func performMiniaturize(_ sender: Any?) { actions.append(#selector(performMiniaturize(_:))) }
        @objc func toggleFullScreen(_ sender: Any?) { actions.append(#selector(toggleFullScreen(_:))) }
    }

    private final class ZoomActions: NSResponder, NSMenuItemValidation {
        var actions: [Selector] = []
        var isEnabled = true

        @objc func zoomIn(_ sender: Any?) { actions.append(#selector(zoomIn(_:))) }
        @objc func zoomOut(_ sender: Any?) { actions.append(#selector(zoomOut(_:))) }
        @objc func actualSize(_ sender: Any?) { actions.append(#selector(actualSize(_:))) }
        func validateMenuItem(_ item: NSMenuItem) -> Bool { isEnabled }
    }

    /// Exercise AppKit's character and modifier lookup, not a copy of the menu's
    /// declarations: Shift-Equals produces "+", including when ignoring modifiers.
    @Test func zoomShortcutsFollowTheResponderAndDispatchOnce() throws {
        let app = NSApplication.shared
        let previousWindowMenu = app.windowsMenu
        let previousHelpMenu = app.helpMenu
        let previousResponder = app.nextResponder
        defer {
            app.windowsMenu = previousWindowMenu
            app.helpMenu = previousHelpMenu
            app.nextResponder = previousResponder
        }
        let recentFolders = RecentFolders()
        let menu = MainMenu.build(appName: "Metabrowser", recentFolders: recentFolders)
        let zoomIn = #selector(FolderPage.zoomIn(_:))
        let zoomOut = #selector(FolderPage.zoomOut(_:))
        let actualSize = #selector(FolderPage.actualSize(_:))
        let receivers = [ZoomActions(), ZoomActions()]
        for receiver in receivers {
            app.nextResponder = receiver
            for (characters, keyCode, modifiers, action) in [
                ("=", kVK_ANSI_Equal, NSEvent.ModifierFlags.command, zoomIn),
                ("+", kVK_ANSI_Equal, [.command, .shift], zoomIn),
                ("+", kVK_ANSI_KeypadPlus, [.command, .numericPad], zoomIn),
                ("-", kVK_ANSI_Minus, .command, zoomOut),
                ("-", kVK_ANSI_Minus, [.command, .shift], zoomOut),
                ("0", kVK_ANSI_0, .command, actualSize),
            ] {
                let before = receivers.map(\.actions)
                #expect(
                    menu.performKeyEquivalent(with: try keyEvent(characters, keyCode, modifiers)),
                    "key \(characters), modifiers \(modifiers)")
                for (other, actions) in zip(receivers, before) {
                    #expect(other.actions == actions + (other === receiver ? [action] : []))
                }
            }
        }

        let receiver = try #require(receivers.last)
        let before = receiver.actions
        for modifiers: NSEvent.ModifierFlags in [.shift, [.command, .option], [.command, .control]] {
            #expect(!menu.performKeyEquivalent(with: try keyEvent("+", kVK_ANSI_Equal, modifiers)))
        }
        receiver.isEnabled = false
        for (characters, modifiers) in [("=", NSEvent.ModifierFlags.command), ("+", [.command, .shift])] {
            _ = menu.performKeyEquivalent(with: try keyEvent(characters, kVK_ANSI_Equal, modifiers))
        }
        #expect(receiver.actions == before)
    }

    private func keyEvent(
        _ characters: String, _ keyCode: Int, _ modifiers: NSEvent.ModifierFlags
    ) throws -> NSEvent {
        try #require(NSEvent.keyEvent(
            with: .keyDown, location: .zero, modifierFlags: modifiers, timestamp: 0,
            windowNumber: 0, context: nil, characters: characters, charactersIgnoringModifiers: characters,
            isARepeat: false, keyCode: UInt16(keyCode)))
    }

    @Test func windowShortcutsDispatchThroughAppKit() throws {
        let app = NSApplication.shared
        let previousWindowMenu = app.windowsMenu
        let previousHelpMenu = app.helpMenu
        defer {
            app.windowsMenu = previousWindowMenu
            app.helpMenu = previousHelpMenu
        }
        let recentFolders = RecentFolders()
        let menu = MainMenu.build(appName: "Metabrowser", recentFolders: recentFolders)
        let windowMenu = try #require(app.windowsMenu)
        let viewMenu = try #require(menu.item(withTitle: "View")?.submenu)
        #expect(menu.item(withTitle: "Window")?.submenu === windowMenu)

        let minimize = #selector(NSWindow.performMiniaturize(_:))
        let fullScreen = #selector(NSWindow.toggleFullScreen(_:))
        let receiver = WindowActions()
        for (submenu, action, letter, keyCode, modifiers) in [
            (windowMenu, minimize, "m", kVK_ANSI_M, NSEvent.ModifierFlags.command),
            (viewMenu, fullScreen, "f", kVK_ANSI_F, [.control, .command]),
        ] {
            let item = try #require(submenu.items.first { $0.action == action })
            #expect(item.target == nil)
            item.target = receiver
            let event = try #require(NSEvent.keyEvent(
                with: .keyDown, location: .zero, modifierFlags: modifiers, timestamp: 0,
                windowNumber: 0, context: nil, characters: letter, charactersIgnoringModifiers: letter,
                isARepeat: false, keyCode: UInt16(keyCode)))
            #expect(menu.performKeyEquivalent(with: event))
        }
        #expect(receiver.actions == [minimize, fullScreen])
    }

    @Test func appMenuPlacesCheckForUpdatesDirectlyBelowSettings() throws {
        let app = NSApplication.shared
        let previousWindowMenu = app.windowsMenu
        let previousHelpMenu = app.helpMenu
        defer {
            app.windowsMenu = previousWindowMenu
            app.helpMenu = previousHelpMenu
        }
        let recentFolders = RecentFolders()
        let menu = MainMenu.build(appName: "Metabrowser", recentFolders: recentFolders)
        let appSubmenu = try #require(menu.item(withTitle: "Metabrowser")?.submenu)
        let settingsIndex = try #require(appSubmenu.items.firstIndex { $0.title == "Settings…" })
        let updatesItem = appSubmenu.items[settingsIndex + 1]
        #expect(updatesItem.title == "Check for Updates…")
        #expect(updatesItem.action == #selector(AppDelegate.checkForUpdates(_:)))
    }

    @Test func helpMenuAndTitleBarMarkDropdownShareTheSameProjectItems() throws {
        let app = NSApplication.shared
        let previousWindowMenu = app.windowsMenu
        let previousHelpMenu = app.helpMenu
        defer {
            app.windowsMenu = previousWindowMenu
            app.helpMenu = previousHelpMenu
        }
        let recentFolders = RecentFolders()
        let menu = MainMenu.build(appName: "Metabrowser", recentFolders: recentFolders)
        let helpMenu = try #require(app.helpMenu)
        #expect(menu.item(withTitle: "Help")?.submenu === helpMenu)

        let expectedCount = ProjectMenuItem.allCases.count
        let helpProjectItems = Array(helpMenu.items.prefix(expectedCount))
        #expect(helpMenu.items.count == expectedCount + 4)
        #expect(helpMenu.items[expectedCount].isSeparatorItem)
        #expect(
            helpMenu.items.dropFirst(expectedCount + 1).map(\.title) == [
                "Check Setup…",
                "Open Logs Folder",
                "Open Event Log",
            ])

        let markController = TitleBarMarkController()
        let button = markController.button
        #expect(button.toolTip == ProjectLinks.markMenuLabel)
        #expect(button.accessibilityRole() == .popUpButton)
        #expect(button.accessibilityLabel() == ProjectLinks.markMenuLabel)
        #expect(button.isAccessibilitySelectorAllowed(#selector(NSView.accessibilityPerformPress)))
        #expect(button.isAccessibilitySelectorAllowed(#selector(NSView.accessibilityPerformShowMenu)))

        var presentedMenu: NSMenu?
        var wasOpenDuringPresent = false
        button.presentMenu = { dropdown, _, _ in
            wasOpenDuringPresent = button.isMenuOpen
            presentedMenu = dropdown
        }
        button.showMenu()
        #expect(wasOpenDuringPresent)
        #expect(!button.isMenuOpen)

        let dropdownItems = try #require(presentedMenu).items
        #expect(dropdownItems.count == expectedCount)
        #expect(helpProjectItems.map(\.title) == ProjectMenuItem.allCases.map(\.title))
        #expect(dropdownItems.map(\.title) == helpProjectItems.map(\.title))
        #expect(dropdownItems.map(\.action) == helpProjectItems.map(\.action))
        #expect(
            dropdownItems.compactMap { $0.representedObject as? ProjectMenuItem }
                == ProjectMenuItem.allCases)
        #expect(
            helpProjectItems.compactMap { $0.representedObject as? ProjectMenuItem }
                == ProjectMenuItem.allCases)
        #expect(dropdownItems.allSatisfy { $0.target == nil })
        #expect(helpProjectItems.allSatisfy { $0.target == nil })
    }

    @Test func titleBarMarkClickOpensMenuWhileDragMovesWindowInstead() throws {
        let markController = TitleBarMarkController()
        let button = markController.button
        button.layoutSubtreeIfNeeded()
        let center = NSPoint(x: button.bounds.midX, y: button.bounds.midY)

        var menuOpenCount = 0
        var dragCount = 0
        button.presentMenu = { _, _, _ in menuOpenCount += 1 }
        button.dragWindow = { _ in dragCount += 1 }

        let down = try mouseEvent(.leftMouseDown, at: center)
        let up = try mouseEvent(.leftMouseUp, at: center)
        button.mouseDown(with: down)
        button.mouseUp(with: up)
        #expect(menuOpenCount == 1)
        #expect(dragCount == 0)

        let dragStart = try mouseEvent(.leftMouseDown, at: center)
        let dragged = try mouseEvent(
            .leftMouseDragged,
            at: NSPoint(x: center.x + TitleBarPressInteraction.dragDistance + 1, y: center.y))
        let dragEnd = try mouseEvent(.leftMouseUp, at: center)
        button.mouseDown(with: dragStart)
        button.mouseDragged(with: dragged)
        button.mouseUp(with: dragEnd)
        #expect(menuOpenCount == 1)
        #expect(dragCount == 1)
    }

    /// Regression test: right-click and Control-click open the menu without going through
    /// `interaction.released(inside:)`, so `showMenu()` itself must clear hover and press
    /// state before tracking so the highlight never stays stuck lit after the menu closes.
    @Test func titleBarMarkSecondaryAndControlClicksClearHoverAndPressAfterMenuDismisses() throws {
        let markController = TitleBarMarkController()
        let button = markController.button
        button.layoutSubtreeIfNeeded()
        let center = NSPoint(x: button.bounds.midX, y: button.bounds.midY)

        var presentedStates: [(open: Bool, hovered: Bool, pressed: Bool)] = []
        button.presentMenu = { _, _, _ in
            presentedStates.append((button.isMenuOpen, button.isHovered, button.isPressed))
        }

        let enter = try enterEvent(at: center)
        button.mouseEntered(with: enter)
        #expect(button.isHovered)
        button.rightMouseDown(with: try mouseEvent(.rightMouseDown, at: center))
        #expect(presentedStates.count == 1)
        #expect(presentedStates[0].open && !presentedStates[0].hovered && !presentedStates[0].pressed)
        #expect(!button.isHovered && !button.isPressed && !button.isMenuOpen)

        button.mouseEntered(with: enter)
        #expect(button.isHovered)
        button.mouseDown(with: try mouseEvent(.leftMouseDown, at: center, modifiers: [.control]))
        #expect(presentedStates.count == 2)
        #expect(presentedStates[1].open && !presentedStates[1].hovered && !presentedStates[1].pressed)
        #expect(!button.isHovered && !button.isPressed && !button.isMenuOpen)
    }

    /// Regression test: the dropdown anchor mirrors cleanly between LTR and RTL so the
    /// menu stays aligned with the mark's trailing edge inside the window frame.
    @Test func titleBarMarkMenuAnchorAlignsTrailingEdgeInsideWindowInLTRAndRTL() throws {
        let markController = TitleBarMarkController()
        let button = markController.button
        button.layoutSubtreeIfNeeded()

        button.makeMenu = {
            let menu = MainMenu.projectMenu()
            menu.minimumWidth = 180
            return menu
        }

        var captured: [(menuWidth: CGFloat, anchor: NSPoint)] = []
        button.presentMenu = { menu, point, _ in
            captured.append((menu.size.width, point))
        }

        button.userInterfaceLayoutDirection = .leftToRight
        let ltrHighlight = button.placement.highlight
        button.showMenu()
        let ltr = try #require(captured.last)
        #expect(ltr.menuWidth >= 180)
        #expect(ltr.anchor.y == ltrHighlight.minY - 2)
        #expect(ltr.anchor.x == ltrHighlight.maxX - ltr.menuWidth)

        button.userInterfaceLayoutDirection = .rightToLeft
        let rtlHighlight = button.placement.highlight
        button.showMenu()
        let rtl = try #require(captured.last)
        #expect(rtl.menuWidth >= 180)
        #expect(rtl.anchor.y == rtlHighlight.minY - 2)
        #expect(rtl.anchor.x == rtlHighlight.minX + rtl.menuWidth)
    }

    @Test func projectMenuItemsDispatchExternalURLsAndCloudMirrorThroughAppDelegate() throws {
        let app = NSApplication.shared
        let previousWindowMenu = app.windowsMenu
        let previousHelpMenu = app.helpMenu
        defer {
            app.windowsMenu = previousWindowMenu
            app.helpMenu = previousHelpMenu
        }
        let recentFolders = RecentFolders()
        _ = MainMenu.build(appName: "Metabrowser", recentFolders: recentFolders)
        let helpMenu = try #require(app.helpMenu)
        let helpItems = Array(helpMenu.items.prefix(ProjectMenuItem.allCases.count))
        let dropdownItems = MainMenu.projectMenu().items

        let delegate = AppDelegate()
        var openedExternal: [URL] = []
        var openedMirrors: [URL] = []
        delegate.openExternalURL = { openedExternal.append($0) }
        delegate.onOpenRepositoryMirror = { openedMirrors.append($0) }

        for sourceItems in [helpItems, dropdownItems] {
            openedExternal.removeAll()
            openedMirrors.removeAll()
            for item in sourceItems {
                let action = try #require(item.action)
                #expect(app.sendAction(action, to: delegate, from: item))
            }
            #expect(openedExternal == [
                URL(string: "https://metabrowser.dev/")!,
                URL(string: "https://metabrowser.dev/docs/")!,
            ])
            #expect(openedMirrors == [
                URL(string: "https://github.com/jlevy/metabrowser")!,
            ])
        }
    }

    private func mouseEvent(
        _ type: NSEvent.EventType, at location: NSPoint, modifiers: NSEvent.ModifierFlags = []
    ) throws -> NSEvent {
        try #require(NSEvent.mouseEvent(
            with: type, location: location, modifierFlags: modifiers, timestamp: 0,
            windowNumber: 0, context: nil, eventNumber: 0, clickCount: 1, pressure: 1))
    }

    private func enterEvent(at location: NSPoint) throws -> NSEvent {
        try #require(NSEvent.enterExitEvent(
            with: .mouseEntered, location: location, modifierFlags: [], timestamp: 0,
            windowNumber: 0, context: nil, eventNumber: 0, trackingNumber: 0, userData: nil))
    }
}
