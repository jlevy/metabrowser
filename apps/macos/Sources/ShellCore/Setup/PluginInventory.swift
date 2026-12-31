import Foundation

/// The plugins and discovery errors reported by the selected runtime. A discovery
/// error can leave other plugins available, so an exit status of 1 can carry a list.
public nonisolated struct PluginInventory: Decodable, Equatable, Sendable {
    /// What enables a disabled plugin: a sentence, and a command to copy or an https page.
    public struct Remedy: Decodable, Equatable, Sendable {
        public var text: String
        public var command: String?
        public var url: String?

        public init(text: String, command: String? = nil, url: String? = nil) {
            self.text = text
            self.command = command
            self.url = url
        }

        /// Only an `https` page: a report is `metab`'s output, and the app opens nothing else.
        public var httpsURL: URL? {
            url.flatMap(URL.init(string:)).flatMap { $0.scheme == "https" ? $0 : nil }
        }

        enum CodingKeys: String, CodingKey {
            case text = "text"
            case command = "command"
            case url = "url"
        }
    }

    public struct Plugin: Decodable, Equatable, Sendable, Identifiable {
        public var name: String
        public var displayName: String
        public var version: String
        public var source: String
        public var enabled: Bool?
        public var availabilitySummary: String?
        public var remedy: Remedy?
        public var staticRoot: String
        public var requires: [String]?
        public var id: String { name }

        /// Older `metab` releases omit `enabled`; every listed plugin there is active.
        public var isEnabled: Bool { enabled ?? true }

        enum CodingKeys: String, CodingKey {
            case name = "name"
            case displayName = "display_name"
            case version = "version"
            case source = "source"
            case enabled = "enabled"
            case availabilitySummary = "availability_summary"
            case remedy = "remedy"
            case staticRoot = "static_root"
            case requires = "requires"
        }
    }

    public var plugins: [Plugin]
    public var errors: [String]

    public var disabledCount: Int { plugins.filter { !$0.isEnabled }.count }

    /// The selected runtime's built-in plugin folder, only when its built-in entries
    /// all name absolute paths with the same parent. Installed plugins live elsewhere.
    public var builtinPluginsDirectory: URL? {
        let builtins = plugins.filter { $0.source == "builtin" }
        guard !builtins.isEmpty else { return nil }
        var directory: URL?
        for plugin in builtins {
            guard plugin.staticRoot.hasPrefix("/") else { return nil }
            let parent = URL(filePath: plugin.staticRoot, directoryHint: .isDirectory)
                .deletingLastPathComponent().standardizedFileURL
            if let directory, directory != parent { return nil }
            directory = parent
        }
        return directory
    }

    enum CodingKeys: String, CodingKey {
        case plugins = "plugins"
        case errors = "errors"
    }

    public enum Answer: Equatable, Sendable {
        case inventory(PluginInventory)
        case unavailable(String)
    }

    public static let arguments = ["plugins", "list", "--json"]
    public static let timeout = Duration.seconds(20)

    /// Use the same executable and environment as a new folder server.
    public static func spec(setup: RuntimeSetup, inherited: [String: String]) -> LaunchSpec {
        LaunchSpec(
            executable: setup.runtime.executable, arguments: arguments,
            environment: ChildEnvironment.build(inherited: inherited, toolDirectories: setup.tools.directories))
    }

    public static func answer(_ result: CommandResult) -> Answer {
        if let launchError = result.launchError {
            return .unavailable("Could not run metab: \(launchError)")
        }
        if result.timedOut {
            return .unavailable("Plugin discovery timed out.")
        }
        switch JSONAnswer.object(in: result.output) {
        case .success(let data):
            if let inventory = try? JSONDecoder().decode(Self.self, from: data) {
                return .inventory(inventory)
            }
            return .unavailable("metab returned a plugin list this app cannot read.")
        case .failure(let problem):
            return .unavailable("Could not read the plugin list: \(problem.description).")
        }
    }
}
