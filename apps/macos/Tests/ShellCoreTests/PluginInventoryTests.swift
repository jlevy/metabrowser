import Foundation
import Testing
@testable import ShellCore

struct PluginInventoryTests {
    /// Installed plugins can appear first and live elsewhere; only built-in entries
    /// locate the folder, and all of their parents must agree.
    @Test func theBuiltinFolderComesFromTheSelectedRuntimeInventory() throws {
        let inventory = try read([
            ("installed", "entrypoint", "/other/environment/plugins/installed"),
            ("agents", "builtin", "/selected runtime/site-packages/metabrowser/builtin_plugins/agents"),
            ("binary", "builtin", "/selected runtime/site-packages/metabrowser/builtin_plugins/binary"),
        ])
        #expect(inventory.builtinPluginsDirectory == URL(
            filePath: "/selected runtime/site-packages/metabrowser/builtin_plugins", directoryHint: .isDirectory))
    }

    @Test func noFolderIsOfferedWithoutAnUnambiguousAbsoluteBuiltinLocation() throws {
        for plugins in [
            [("external", "entrypoint", "/other/plugins/external")],
            [("agents", "builtin", "relative/builtin_plugins/agents")],
            [("agents", "builtin", "/one/builtin_plugins/agents"), ("binary", "builtin", "/two/builtin_plugins/binary")],
            [],
        ] {
            #expect(try read(plugins).builtinPluginsDirectory == nil)
        }
    }

    @Test func disabledPluginsDecodeAvailabilitySummaryAndRemedy() throws {
        let data = try JSONSerialization.data(withJSONObject: [
            "plugins": [
                [
                    "name": "markdown",
                    "display_name": "Markdown",
                    "version": "0.0.1",
                    "source": "builtin",
                    "enabled": true,
                    "availability_summary": NSNull(),
                    "remedy": NSNull(),
                    "static_root": "/selected/builtin_plugins/markdown",
                ],
                [
                    "name": "optional-tool",
                    "display_name": "Optional Tool",
                    "version": "0.1.0",
                    "source": "builtin",
                    "enabled": false,
                    "availability_summary": "optional-cli is not on PATH.",
                    "remedy": [
                        "text": "Install optional-cli to enable this plugin.",
                        "command": "brew install optional-cli",
                        "url": "https://example.com/install",
                    ],
                    "static_root": "/selected/builtin_plugins/optional_tool",
                ],
                [
                    "name": "legacy-cli",
                    "display_name": "Legacy CLI",
                    "version": "0.0.1",
                    "source": "builtin",
                    "static_root": "/selected/builtin_plugins/legacy_cli",
                ],
            ],
            "errors": [],
        ])
        let inventory = try JSONDecoder().decode(PluginInventory.self, from: data)
        #expect(inventory.disabledCount == 1)
        let active = try #require(inventory.plugins.first { $0.name == "markdown" })
        #expect(active.isEnabled)
        #expect(active.availabilitySummary == nil)
        #expect(active.remedy == nil)

        let disabled = try #require(inventory.plugins.first { $0.name == "optional-tool" })
        #expect(!disabled.isEnabled)
        #expect(disabled.availabilitySummary == "optional-cli is not on PATH.")
        #expect(disabled.remedy?.text == "Install optional-cli to enable this plugin.")
        #expect(disabled.remedy?.command == "brew install optional-cli")
        #expect(disabled.remedy?.httpsURL == URL(string: "https://example.com/install"))

        // Older metab binaries omit `enabled`; they still decode as active.
        let legacy = try #require(inventory.plugins.first { $0.name == "legacy-cli" })
        #expect(legacy.isEnabled)
        // Non-https remedy URLs are rejected.
        let unsafe = PluginInventory.Remedy(text: "Ignore", url: "javascript:alert(1)")
        #expect(unsafe.httpsURL == nil)
    }

    private func read(_ plugins: [(String, String, String)]) throws -> PluginInventory {
        let data = try JSONSerialization.data(withJSONObject: [
            "plugins": plugins.map { name, source, root in
                ["name": name, "display_name": name, "version": "0.0.1", "source": source, "static_root": root]
            },
            "errors": [],
        ])
        return try JSONDecoder().decode(PluginInventory.self, from: data)
    }
}
