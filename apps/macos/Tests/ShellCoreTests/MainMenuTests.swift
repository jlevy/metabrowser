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
}
