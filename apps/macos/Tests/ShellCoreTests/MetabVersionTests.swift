import Foundation
import Testing
@testable import ShellCore

/// The version policy (mb-895s): which `metab --version` outputs the app runs, and what
/// it tells a user whose `metab` is older.
@Suite struct MetabVersionTests {
    @Test(arguments: [
        ("0.12.0", [0, 12, 0]),
        ("0.12.1rc1", [0, 12, 1]),
        ("0.12.0.post2", [0, 12, 0]),
        ("1.0", [1, 0]),
        // A checkout prints its commit distance and hash after the version.
        ("0.12.1.dev214+8b0603f7 (+214 commits, 8b0603f78)", [0, 12, 1]),
    ])
    func readsTheFormsThisProjectsBuildsPrint(printed: String, release: [Int]) throws {
        let version = try #require(MetabVersion(printed))
        #expect(version.release == release)
        #expect(!version.text.contains(" "))
    }

    @Test(arguments: ["", "dev", "0.12.x", "v0.12.0", "0.12.0-beta", "1!0.12.0", "0..12", "99999999999999999999.0"])
    func refusesWhatIsNotAVersion(printed: String) {
        #expect(MetabVersion(printed) == nil)
    }

    @Test func theMinimumIsTheSelectedAlphaRuntime() throws {
        #expect(MetabRequirement.minimum == "0.23.0")
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.15.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.15.1"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.12.0.post3"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.9.9"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.16.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.17.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.18.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.19.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.19.1"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.20.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.20.1"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.21.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.21.1"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.22.0"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.22.1"))))
        #expect(MetabRequirement.accepts(try #require(MetabVersion("0.23.0"))))
        #expect(MetabRequirement.accepts(try #require(MetabVersion("0.23.1"))))
        #expect(MetabRequirement.accepts(try #require(MetabVersion("1"))))
    }

    @Test func aRequirementCanSelectAPatchRelease() throws {
        #expect(!(try #require(MetabVersion("0.15.0"))).hasRelease(atLeast: [0, 15, 1]))
        #expect((try #require(MetabVersion("0.15.1"))).hasRelease(atLeast: [0, 15, 1]))
        #expect((try #require(MetabVersion("0.16.0"))).hasRelease(atLeast: [0, 15, 1]))
    }

    /// A source checkout reports the next minor release with `.devN`, which PEP 440 orders
    /// before that release; it still runs, or no development build would.
    @Test func aDevelopmentBuildOfTheMinimumCountsAsIt() throws {
        #expect(MetabRequirement.accepts(try #require(MetabVersion("\(MetabRequirement.minimum).dev1"))))
        #expect(MetabRequirement.accepts(try #require(MetabVersion("\(MetabRequirement.minimum)rc1"))))
        // A checkout built before the minor bump reported the next patch, which is too old.
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.12.1.dev1833+69420ed8a"))))
        #expect(!MetabRequirement.accepts(try #require(MetabVersion("0.12.0.post1.dev2"))))
    }

    /// mb-sugi: validation finds a build whose number meets the minimum too old only for
    /// rejecting one of its flags, and a build without any of them predates the newest,
    /// `--recent`, so that is what the screens say about it.
    @Test func aTooOldBuildThatMeetsTheNumberLacksTheFlag() {
        #expect(MetabRequirement.requiredFlags == ["--color"])
        #expect(MetabRequirement.flagShortfall("\(MetabRequirement.minimum).dev1")
            == "incompatible development build")
        #expect(MetabRequirement.flagShortfall(MetabRequirement.minimum) == "incompatible development build")
        #expect(MetabVersion("0.21.0.dev14+bca77e9")?.releaseText == "0.21.0")
        #expect(MetabRequirement.flagShortfall("0.13.0") == nil)
        #expect(MetabRequirement.flagShortfall("0.12.1.dev38+5f0c2a1 (+38 commits, 5f0c2a1)") == nil)
        #expect(MetabRequirement.flagShortfall("0.12.0.post1.dev2") == nil)
        #expect(MetabRequirement.flagShortfall("soon") == nil)
    }

    @Test func validationRefusesAnOlderMetabAndAnUnreadableVersion() async {
        func validate(_ printed: String) async -> CandidateResult {
            let env = DiscoveryEnvironment(
                home: "/Volumes/Home", environment: [:], saved: nil, shell: nil,
                isExecutable: { _ in true }, canonicalPath: { $0 },
                run: { _, _ in CommandResult(status: 0, output: [printed]) }, refusal: { _ in nil })
            return await RuntimeDiscovery.validate("/opt/metab", env)
        }
        #expect(await validate("metab 0.12.0") == .tooOld(version: "0.12.0"))
        #expect(await validate("metab 0.12.1") == .tooOld(version: "0.12.1"))
        #expect(await validate("metab 0.13.0") == .tooOld(version: "0.13.0"))
        #expect(await validate("metab 0.14.0") == .tooOld(version: "0.14.0"))
        #expect(await validate("metab 0.15.0") == .tooOld(version: "0.15.0"))
        #expect(await validate("metab 0.16.0") == .tooOld(version: "0.16.0"))
        #expect(await validate("metab 0.17.0") == .tooOld(version: "0.17.0"))
        #expect(await validate("metab 0.18.0") == .tooOld(version: "0.18.0"))
        #expect(await validate("metab 0.19.0") == .tooOld(version: "0.19.0"))
        #expect(await validate("metab 0.20.0") == .tooOld(version: "0.20.0"))
        #expect(await validate("metab 0.21.0") == .tooOld(version: "0.21.0"))
        #expect(await validate("metab 0.22.0") == .tooOld(version: "0.22.0"))
        #expect(await validate("metab 0.23.0") == .valid(version: "0.23.0"))
        #expect(await validate("metab soon") == .rejected("printed an unreadable version: soon"))
    }

}
