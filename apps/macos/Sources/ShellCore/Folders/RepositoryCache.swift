import Foundation

/// Whether `metab`'s cache holds one or more repositories already, which decides whether a
/// link asks before cloning and whether a saved mirror window restores without cloning: a
/// first clone downloads the repository and reads it, and its pull requests, with the
/// user's `gh` sign-in, on the word of whatever process sent the link.
///
/// `metab` answers it in O(1) per URL via repeatable `url` query parameters on
/// `GET /api/cache/sources?url=...` without scanning the cache directory. A repository is
/// cached when a source whose `identity.display_url` is its canonical URL is published with
/// no problems, which is the source `metab URL` serves from without cloning.
///
/// When a **local folder** server is already running, callers may pass its origin via
/// `localServerBaseURL` so checks hit loopback HTTP in <1 ms instead of spawning Python.
/// Never pass a mirror server's URL: acquired-content servers return HTTP 409 on
/// `/api/cache/*`. When no local folder server is running (or the loopback call fails),
/// lookup falls back to a single batch `metab api "/api/cache/sources?url=..."` invocation.
public nonisolated enum RepositoryCache {
    public enum Answer: Equatable, Sendable {
        case cached
        case notCached
        /// The cache directory uses a format newer than this `metab` release reads.
        case futureFormat(found: String?, supported: String?, message: String)
        /// The route could not be read, so the app asks, as for a repository not cached.
        case unknown(String)
    }

    /// `MAX_URL_FILTERS` in `src/metabrowser/cache/projection.py`, which
    /// `tests/test_macos_app_pins.py` pins: the largest number of `url` query parameters
    /// one `/api/cache/sources` request accepts.
    public static let maxURLFilters = 64

    /// RFC 3986 unreserved characters plus `:` and `/` so canonical URLs stay readable in
    /// command lines while `&`, `=`, `+`, `?`, `#`, `%`, and whitespace are percent-encoded.
    private static let queryValueCharacters = CharacterSet(
        charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~:/")

    /// The `/api/cache/sources?url=...` route for one batch of repository URLs.
    public static func route(for repositories: [URL]) -> String {
        let query = repositories.compactMap { repository -> String? in
            guard let encoded = repository.absoluteString.addingPercentEncoding(
                withAllowedCharacters: queryValueCharacters)
            else { return nil }
            return "url=" + encoded
        }.joined(separator: "&")
        return query.isEmpty ? "/api/cache/sources" : "/api/cache/sources?" + query
    }

    /// CLI arguments for one batch `metab api` lookup against `folder`.
    public static func arguments(for repositories: [URL], folder: String) -> [String] {
        ["api", route(for: repositories), "--root", folder, "--json"]
    }

    /// One batch command, in a server's environment, run in `folder`.
    public static func spec(
        for repositories: [URL], folder: String, with setup: RuntimeSetup, inherited: [String: String]
    ) -> LaunchSpec {
        LaunchSpec(
            executable: setup.runtime.executable,
            arguments: arguments(for: repositories, folder: folder),
            environment: ChildEnvironment.build(inherited: inherited, toolDirectories: setup.tools.directories),
            workingDirectory: folder)
    }

    /// Loopback HTTP request against a running **local folder** server (never a mirror
    /// server, which returns 409 on `/api/cache/*`).
    static func httpRequest(
        for repositories: [URL], localServerBaseURL: URL, authorization: WebAuthorization = .none
    ) -> URLRequest? {
        guard let url = URL(string: route(for: repositories), relativeTo: localServerBaseURL)?.absoluteURL
        else { return nil }
        var request = URLRequest(url: url)
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if case .cookie(let name, let value) = authorization {
            request.setValue("\(name)=\(value)", forHTTPHeaderField: "Cookie")
        }
        return request
    }

    /// Decodes a `future_format` error object if *data* carries one.
    private static func futureFormatError(in data: Data) -> Answer? {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              object["code"] as? String == "future_format"
        else { return nil }
        let found = object["found"] as? String
        let supported = object["supported"] as? String
        let message = (object["error"] as? String)
            ?? "This Metabrowser cache directory uses a format newer than this metab release reads."
        return .futureFormat(found: found, supported: supported, message: message)
    }

    /// Decodes a 200 `/api/cache/sources` JSON body into per-repository answers.
    private static func decodeSuccessBody(_ data: Data, looking repositories: [URL]) -> [URL: Answer] {
        guard let page = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let sources = page["sources"] as? [[String: Any]]
        else { return uniform(.unknown("printed no list of sources"), for: repositories) }
        var published: Set<String> = []
        for source in sources {
            let identity = source["identity"] as? [String: Any]
            guard let url = identity?["display_url"] as? String,
                  source["publication"] as? String == "published"
            else { continue }
            if (source["problems"] as? [Any])?.isEmpty ?? true {
                published.insert(url)
            }
        }
        var answers: [URL: Answer] = [:]
        for repository in repositories {
            answers[repository] = published.contains(repository.absoluteString) ? .cached : .notCached
        }
        return answers
    }

    private static func uniform(_ answer: Answer, for repositories: [URL]) -> [URL: Answer] {
        var answers: [URL: Answer] = [:]
        for repository in repositories {
            answers[repository] = answer
        }
        return answers
    }

    /// Decodes one `metab api` subprocess result into answers for each requested repository.
    public static func read(_ result: CommandResult, looking repositories: [URL]) -> [URL: Answer] {
        if repositories.isEmpty { return [:] }
        if let launchError = result.launchError {
            return uniform(.unknown("could not run: \(launchError)"), for: repositories)
        }
        if result.timedOut {
            return uniform(.unknown("did not answer within \(RuntimeDiscovery.versionTimeout)"), for: repositories)
        }
        guard result.succeeded else {
            if case .success(let foundData) = JSONAnswer.object(in: result.output),
               let future = futureFormatError(in: foundData)
            {
                return uniform(future, for: repositories)
            }
            let status = result.status.map { "\(ExitStatus(waitStatus: $0))" } ?? "no exit status"
            return uniform(.unknown("\(status): \(result.output.last ?? "no output")"), for: repositories)
        }
        let data: Data
        switch JSONAnswer.object(in: result.output) {
        case .success(let found): data = found
        case .failure(let problem): return uniform(.unknown(problem.description), for: repositories)
        }
        return decodeSuccessBody(data, looking: repositories)
    }

    /// Convenience single-repository decoder for `metab api` output.
    public static func read(_ result: CommandResult, looking repository: URL) -> Answer {
        read(result, looking: [repository])[repository] ?? .notCached
    }

    /// Batch lookup for any number of repositories, chunked into at most `maxURLFilters`
    /// URLs per request. Uses loopback HTTP when `localServerBaseURL` is a running local
    /// folder server and falls back to one batch `metab api` call otherwise.
    public static func lookUp(
        _ repositories: [URL],
        folder: String,
        with setup: RuntimeSetup,
        inherited: [String: String],
        localServerBaseURL: URL? = nil,
        authorization: WebAuthorization = .none,
        transport: IdentityClient.Transport = IdentityClient.live,
        run: CommandRunner.Run = CommandRunner.live
    ) async -> [URL: Answer] {
        if repositories.isEmpty { return [:] }
        var unique: [URL] = []
        var seen: Set<URL> = []
        for repository in repositories where seen.insert(repository).inserted {
            unique.append(repository)
        }

        var answers: [URL: Answer] = [:]
        var index = 0
        while index < unique.count {
            let end = min(index + maxURLFilters, unique.count)
            let batch = Array(unique[index..<end])
            index = end

            if let localServerBaseURL,
               let request = httpRequest(
                   for: batch, localServerBaseURL: localServerBaseURL, authorization: authorization),
               let response = try? await transport(request)
            {
                if response.status == 200 {
                    for (url, answer) in decodeSuccessBody(response.body, looking: batch) {
                        answers[url] = answer
                    }
                    continue
                }
                if response.status == 409, let future = futureFormatError(in: response.body) {
                    for url in batch { answers[url] = future }
                    continue
                }
            }

            let spec = spec(for: batch, folder: folder, with: setup, inherited: inherited)
            let batchAnswers = read(await run(spec, RuntimeDiscovery.versionTimeout), looking: batch)
            for (url, answer) in batchAnswers {
                answers[url] = answer
            }
        }
        return answers
    }

    /// Asks whether `metab`'s cache holds `repository` in one O(1) lookup.
    public static func lookUp(
        _ repository: URL,
        folder: String,
        with setup: RuntimeSetup,
        inherited: [String: String],
        localServerBaseURL: URL? = nil,
        authorization: WebAuthorization = .none,
        transport: IdentityClient.Transport = IdentityClient.live,
        run: CommandRunner.Run = CommandRunner.live
    ) async -> Answer {
        let answers = await lookUp(
            [repository],
            folder: folder,
            with: setup,
            inherited: inherited,
            localServerBaseURL: localServerBaseURL,
            authorization: authorization,
            transport: transport,
            run: run)
        return answers[repository] ?? .notCached
    }
}
