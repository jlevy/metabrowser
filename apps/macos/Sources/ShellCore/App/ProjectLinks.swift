import Foundation

/// The project's destinations that the app opens: the website and documentation in the
/// default browser, the project repository as a cloud mirror window in the app (and on
/// GitHub from the About panel), setup and release links, and the author's page from the
/// About panel's credit.
public nonisolated enum ProjectLinks {
    // Literals that parse, as `ProjectLinksTests` checks.
    public static let repository = URL(string: "https://github.com/jlevy/metabrowser")!
    /// What the title bar's mark says in its tooltip, dropdown menu title, and
    /// accessibility label.
    public static let markMenuLabel = "Metabrowser"
    /// The About panel's credit, "By" and the author's name, which links to `author`.
    public static let authorName = "Joshua Levy"
    public static let author = URL(string: "https://x.com/ojoshe")!

    public static let website = URL(string: "https://metabrowser.dev/")!
    public static let docs = URL(string: "https://metabrowser.dev/docs/")!
    public static let releasesManifest = URL(string: "https://metabrowser.dev/releases.json")!
    public static let installationGuide = URL(string: "https://metabrowser.dev/docs/installation.html")!
    public static let setupHelp = URL(
        string: "https://metabrowser.dev/docs/installation.html#diagnose-your-setup")!
    public static let uvInstallation = URL(string: "https://docs.astral.sh/uv/getting-started/installation/")!
    public static let ghInstallation = URL(string: "https://cli.github.com/")!
    public static let macosSetupGuide = URL(
        string: "https://metabrowser.dev/docs/macos.html")!
    public static let releases = URL(string: "https://github.com/jlevy/metabrowser/releases")!
}

/// The project menu items shared by the Help menu and each window's title-bar mark
/// dropdown, in display order. Both menus build their items from `allCases`, so their
/// titles, order, and actions cannot drift apart.
public nonisolated enum ProjectMenuItem: CaseIterable, Equatable, Hashable, Sendable {
    case website
    case documentation
    case code

    public enum Action: Equatable, Sendable {
        /// Open an external page in the user's default browser.
        case openExternalURL(URL)
        /// Open a canonical GitHub repository as a cloud mirror window inside Metabrowser.
        case openRepositoryMirror(URL)
    }

    public var title: String {
        switch self {
        case .website: "Metabrowser Website"
        case .documentation: "Metabrowser Documentation"
        case .code: "Metabrowser Code"
        }
    }

    public var action: Action {
        switch self {
        case .website: .openExternalURL(ProjectLinks.website)
        case .documentation: .openExternalURL(ProjectLinks.docs)
        case .code: .openRepositoryMirror(ProjectLinks.repository)
        }
    }
}
