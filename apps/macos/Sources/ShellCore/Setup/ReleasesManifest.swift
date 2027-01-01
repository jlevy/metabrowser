import Foundation

/// Static release metadata published at `https://metabrowser.dev/releases.json`.
///
/// Used as a lightweight fallback in Settings > Updates when no usable `metab` CLI is
/// installed yet so the app can still tell the user whether a newer Metabrowser.app is
/// available. When `metab` is available, `UpdateCheck` delegates to `metab updates --json`
/// for full CLI/UI parity.
public nonisolated struct ReleasesManifest: Decodable, Equatable, Sendable {
    public struct MacOS: Decodable, Equatable, Sendable {
        public var latest: String
        public var minimumCLI: String
        public var downloadURL: String
        public var releaseURL: String

        enum CodingKeys: String, CodingKey {
            case latest = "latest"
            case minimumCLI = "minimum_cli"
            case downloadURL = "download_url"
            case releaseURL = "release_url"
        }

        public init(latest: String, minimumCLI: String, downloadURL: String, releaseURL: String) {
            self.latest = latest
            self.minimumCLI = minimumCLI
            self.downloadURL = downloadURL
            self.releaseURL = releaseURL
        }
    }

    public var schemaVersion: Int
    public var macos: MacOS
    public var websiteURL: String
    public var docsURL: String

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case macos = "macos"
        case websiteURL = "website_url"
        case docsURL = "docs_url"
    }

    public init(schemaVersion: Int = 1, macos: MacOS, websiteURL: String, docsURL: String) {
        self.schemaVersion = schemaVersion
        self.macos = macos
        self.websiteURL = websiteURL
        self.docsURL = docsURL
    }

    public static let timeout: TimeInterval = 4.0
    public static let maxBytes: Int = 2 * 1024 * 1024

    /// Decodes and validates a `releases.json` payload (bounded size, schema v1, whole-string versions).
    public static func decodeValidated(_ data: Data) -> ReleasesManifest? {
        guard data.count <= maxBytes else { return nil }
        guard let manifest = try? JSONDecoder().decode(ReleasesManifest.self, from: data) else {
            return nil
        }
        guard manifest.schemaVersion == 1,
            isValidWholeVersion(manifest.macos.latest),
            isValidWholeVersion(manifest.macos.minimumCLI)
        else {
            return nil
        }
        return manifest
    }

    private static func isValidWholeVersion(_ raw: String) -> Bool {
        guard !raw.isEmpty,
            raw == raw.trimmingCharacters(in: .whitespacesAndNewlines),
            let parsed = MetabVersion(raw),
            parsed.text == raw
        else { return false }
        return true
    }

    public static func fetch(
        from url: URL = ProjectLinks.releasesManifest,
        inherited: [String: String] = ProcessInfo.processInfo.environment
    ) async -> ReleasesManifest? {
        guard url.scheme?.lowercased() == "https" else { return nil }
        let offline = inherited[ChildEnvironment.offlineVariable]?
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
        guard !["1", "true", "yes", "on"].contains(offline) else { return nil }
        var request = URLRequest(url: url)
        request.timeoutInterval = timeout
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = timeout
        configuration.timeoutIntervalForResource = timeout
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
                return nil
            }
            if http.expectedContentLength > Int64(maxBytes) {
                return nil
            }
            return decodeValidated(data)
        } catch {
            return nil
        }
    }
}
