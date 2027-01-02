import CoreGraphics
import Foundation
import Testing
@testable import ShellCore

@Suite struct ProjectLinksTests {
    @Test func theRepositoryLinkIsCanonicalOnGitHub() {
        #expect(ProjectLinks.repository.absoluteString == "https://github.com/jlevy/metabrowser")
        #expect(ProjectLinks.repository.scheme == "https")
        #expect(ProjectLinks.repository.host() == "github.com")
        #expect(PresentPlan.repositoryURL(ProjectLinks.repository.absoluteString) == ProjectLinks.repository)
        #expect(ProjectLinks.markMenuLabel == "Metabrowser")
    }

    @Test func theCreditLeadsToTheAuthorsPage() {
        #expect(ProjectLinks.authorName == "Joshua Levy")
        #expect(ProjectLinks.author.absoluteString == "https://x.com/ojoshe")
        #expect(ProjectLinks.author.scheme == "https")
    }

    @Test func theProjectMenuItemsExposeWebsiteDocsAndCloudMirrorInOrder() {
        #expect(ProjectMenuItem.allCases == [.website, .documentation, .code])
        #expect(
            ProjectMenuItem.allCases.map(\.title) == [
                "Metabrowser Website",
                "Metabrowser Documentation",
                "Metabrowser Code",
            ])
        #expect(ProjectMenuItem.website.action == .openExternalURL(URL(string: "https://metabrowser.dev/")!))
        #expect(ProjectMenuItem.documentation.action == .openExternalURL(URL(string: "https://metabrowser.dev/docs/")!))
        #expect(
            ProjectMenuItem.code.action
                == .openRepositoryMirror(URL(string: "https://github.com/jlevy/metabrowser")!))
    }

    @Test func theWebsiteDocsAndSetupLinksMatchTheirDestinations() {
        #expect(ProjectLinks.installationGuide.absoluteString
            == "https://metabrowser.dev/docs/installation.html")
        #expect(ProjectLinks.website.absoluteString == "https://metabrowser.dev/")
        #expect(ProjectLinks.docs.absoluteString == "https://metabrowser.dev/docs/")
        #expect(ProjectLinks.setupHelp.absoluteString
            == "https://metabrowser.dev/docs/installation.html#diagnose-your-setup")
    }

    @Test func theSetupUvAndReleaseLinksMatchTheirDestinations() {
        #expect(ProjectLinks.uvInstallation.absoluteString
            == "https://docs.astral.sh/uv/getting-started/installation/")
        #expect(ProjectLinks.ghInstallation.absoluteString == "https://cli.github.com/")
        #expect(ProjectLinks.macosSetupGuide.absoluteString
            == "https://metabrowser.dev/docs/macos.html")
        #expect(ProjectLinks.releases.absoluteString == "https://github.com/jlevy/metabrowser/releases")
        for url in [
            ProjectLinks.uvInstallation, ProjectLinks.ghInstallation, ProjectLinks.macosSetupGuide,
            ProjectLinks.releases,
        ] {
            #expect(url.scheme == "https")
        }
    }
}

@Suite struct TitleBarMarkLayoutTests {
    private let aspectRatio = AppIconMark.ink.width / AppIconMark.ink.height
    /// The title bar's height, measured on macOS 26.5.
    private let barHeight: CGFloat = 32

    @Test func theMarkIsThirteenPointsTallAndCenteredOnTheButtons() {
        let layout = TitleBarMarkLayout(markAspectRatio: aspectRatio, barHeight: barHeight)
        #expect(layout.mark.height == 13)
        // 9.5 to 22.5 points below the top, about the buttons' center at 16, on a Retina pixel.
        #expect(layout.mark.minY == 9.5 && layout.mark.maxY == 22.5)
        #expect(abs(layout.mark.width - 18.814) < 0.001)
    }

    @Test func itsInkEndsAboutFourteenPointsFromTheWindowsTrailingEdge() {
        let layout = TitleBarMarkLayout(markAspectRatio: aspectRatio, barHeight: barHeight)
        // A whole-point accessory and a whole-point stem: 14.19 points from the edge.
        #expect(TitleBarMarkLayout.edgeGap == 14)
        #expect(layout.width == 38)
        #expect(layout.mark.minX == 5)
        #expect(layout.trailingGap >= TitleBarMarkLayout.edgeGap && layout.trailingGap < TitleBarMarkLayout.edgeGap + 0.5)
        #expect(abs(layout.trailingGap - 14.186) < 0.001)
    }

    @Test func theRoundedHighlightMatchesSharedTitleBarControlHeightAndClearsTheEdge() {
        let layout = TitleBarMarkLayout(markAspectRatio: aspectRatio, barHeight: barHeight)
        #expect(layout.highlight.contains(layout.mark))
        // Matches the unified title-bar hover-plate height (`NativeChromeStyle.titleBarControlHeight`)
        // and corner radius (`NativeChromeStyle.cornerRadius`), centered on the title bar.
        #expect(TitleBarMarkLayout.highlightHeight == NativeChromeStyle.titleBarControlHeight)
        #expect(layout.highlight.height == NativeChromeStyle.titleBarControlHeight)
        #expect(layout.highlight.midY == barHeight / 2)
        #expect(layout.highlight.minY == (barHeight - NativeChromeStyle.titleBarControlHeight) / 2)
        #expect(layout.highlight == layout.mark.insetBy(
            dx: -TitleBarMarkLayout.highlightPadding.width,
            dy: -TitleBarMarkLayout.highlightPadding.height))
        #expect(TitleBarMarkLayout.highlightCornerRadius == NativeChromeStyle.cornerRadius)
        // Clear of the window's rounded trailing corner: 9.19 points short of the edge.
        #expect(abs(layout.highlightTrailingGap - 9.186) < 0.001)
        #expect(layout.highlight.minX >= 0 && layout.highlight.maxX <= layout.width)
        #expect(layout.highlight.minY >= 0 && layout.highlight.maxY <= barHeight)
    }

    @Test func rightToLeftMirrorsIt() {
        let ltr = TitleBarMarkLayout(markAspectRatio: aspectRatio, barHeight: barHeight)
        let rtl = TitleBarMarkLayout(markAspectRatio: aspectRatio, barHeight: barHeight, rightToLeft: true)
        #expect(rtl.width == ltr.width)
        #expect(abs(rtl.mark.minX - (ltr.width - ltr.mark.maxX)) < 0.001)
        #expect(abs(rtl.trailingGap - ltr.trailingGap) < 0.001)
        #expect(rtl.mark.minY == ltr.mark.minY)
    }
}

@Suite struct TitleBarPressInteractionTests {
    private let inside = CGPoint(x: 680, y: 16)

    @Test func aPressReleasedInsideOpensThePageOnce() {
        var mark = TitleBarPressInteraction()
        mark.pointerEntered()
        mark.pressed(at: inside)
        #expect(mark.isPressed)
        #expect(mark.moved(to: CGPoint(x: inside.x + 1, y: inside.y + 1)) == nil)  // a tremor is still a click
        #expect(mark.released(inside: true) == .open)
        #expect(!mark.isPressed && !mark.isHovered)
        // A second release, with no press, opens nothing more.
        #expect(mark.released(inside: true) == nil)
    }

    @Test func anAccessibilityPressOpensThePageOnce() {
        var mark = TitleBarPressInteraction()
        #expect(mark.accessibilityPressed() == .open)
        #expect(mark.released(inside: true) == nil)
    }

    @Test func aReleaseOutsideTheHighlightOpensNothing() {
        var mark = TitleBarPressInteraction()
        mark.pressed(at: inside)
        #expect(mark.released(inside: false) == nil)
        #expect(!mark.isPressed)
    }

    @Test func aPressThatMovesThreePointsDragsAndNeverOpens() {
        var mark = TitleBarPressInteraction()
        mark.pressed(at: inside)
        #expect(mark.moved(to: CGPoint(x: inside.x + 2.9, y: inside.y)) == nil)
        #expect(mark.moved(to: CGPoint(x: inside.x + 3, y: inside.y)) == .drag)
        // The drag is reported once, and its release opens nothing, back inside or not.
        #expect(mark.moved(to: CGPoint(x: inside.x + 20, y: inside.y)) == nil)
        #expect(mark.released(inside: true) == nil)
        // Diagonally, the distance counts, not either axis alone.
        mark.pressed(at: inside)
        #expect(mark.moved(to: CGPoint(x: inside.x + 2.2, y: inside.y - 2.2)) == .drag)
    }

    @Test func deactivationMidPressOpensNothing() {
        var mark = TitleBarPressInteraction()
        mark.pointerEntered()
        mark.pressed(at: inside)
        mark.deactivated()
        #expect(!mark.isPressed && !mark.isHovered)
        #expect(mark.released(inside: true) == nil)
    }

    @Test func aFirstClickInAWindowThatIsNotKeyOpensOnce() {
        // The key-window tracking area reports no hover there: the press comes unlit.
        var mark = TitleBarPressInteraction()
        #expect(!mark.isHovered)
        mark.pressed(at: inside)
        #expect(mark.released(inside: true) == .open)
        #expect(mark.released(inside: true) == nil)
    }

    /// A control drags a window that is not key from its first press, as the rest of the
    /// title bar does: the title, which spans much of the title bar, is grabbed there most.
    @Test func aFirstPressInAWindowThatIsNotKeyCanDrag() {
        var title = TitleBarPressInteraction()
        title.pressed(at: inside)
        // The window becomes key under the held press, and its tracking area starts
        // reporting the pointer; neither ends the press.
        title.pointerEntered()
        #expect(title.isPressed)
        #expect(title.moved(to: CGPoint(x: inside.x, y: inside.y + 3)) == .drag)
        #expect(title.released(inside: true) == nil)
        #expect(!title.isPressed)
    }

    @Test func theHoverGoesOutOnExitAndOnDeactivation() {
        var mark = TitleBarPressInteraction()
        mark.pointerEntered()
        #expect(mark.isHovered)
        mark.pointerExited()
        #expect(!mark.isHovered)
        // Resigning key and resigning active both reach `deactivated`.
        mark.pointerEntered()
        mark.deactivated()
        #expect(!mark.isHovered)
    }
}
