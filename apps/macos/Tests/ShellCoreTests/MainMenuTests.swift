import AppKit
import Carbon.HIToolbox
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
}
