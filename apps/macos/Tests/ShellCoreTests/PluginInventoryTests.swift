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
