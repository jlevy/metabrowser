import Darwin
import Foundation
import Testing
@testable import ShellCore

/// The last check before a restored background server spawns: after the launch gate and
/// any earlier child's termination, not before them (review E1).
@Suite struct RestoreLaunchTests {
    private let spec = LaunchSpec(executable: "/usr/bin/false")

    private func policy() -> SupervisorPolicy {
        var policy = SupervisorPolicy()
        policy.startupTimeout = startupCeiling
        policy.shutdownGrace = .milliseconds(100)
        policy.probeInterval = .milliseconds(5)
        return policy
    }

    /// A home folder in a temporary directory with an ordinary root and Documents.
    private func folders() throws -> (directory: URL, home: String, root: String) {
        let directory = try temporaryDirectory()
        let home = FileChecks.canonicalPath(directory.path(percentEncoded: false))
        for folder in ["wrk/app", "Documents/secret"] {
            try FileManager.default.createDirectory(atPath: home + "/" + folder, withIntermediateDirectories: true)
        }
        return (directory, home, home + "/wrk/app")
    }

    private func supervisor(gate: LaunchGate, spawned: Recorder<Int>) -> ServerSupervisor {
        ServerSupervisor(
            spec: spec, launch: CLIServeLaunch(), policy: policy(), gate: gate,
            makeProcess: { _ in
                spawned.append(1)
                let child = FakeProcess()
                child.say("Serving /tmp/root at http://127.0.0.1:8412/view/")
                return child
            },
            probe: { _ in true })
    }

    @Test func aRootReplacedWhileItsServerWaitsAtTheGateIsNotSpawned() async throws {
        let (directory, home, root) = try folders()
        defer { try? FileManager.default.removeItem(at: directory) }
        #expect(RootAdmission.admit(root, home: home) == .open(root))
        let gate = LaunchGate()
        await gate.acquire()  // an earlier folder's server is starting
        let spawned = Recorder<Int>()
        let checks = Recorder<Bool>()
        let subject = supervisor(gate: gate, spawned: spawned)
        subject.mayLaunch = {
            let admitted = RootAdmission.admit(root, home: home) == .open(root)
            checks.append(admitted)
            return admitted
        }
        let starting = Task { await subject.start() }
        #expect(await eventually { subject.state == .starting })
        // While it waits behind the gate, the root becomes a link into Documents.
        try FileManager.default.moveItem(atPath: root, toPath: root + "-moved")
        try FileManager.default.createSymbolicLink(atPath: root, withDestinationPath: home + "/Documents/secret")
        gate.release()
        await starting.value
        #expect(checks.all == [false])
        #expect(spawned.count == 0)
        #expect(subject.state == .stopped)
        #expect(subject.launchWasRefused)
        // The gate is free for the next server.
        let acquired = Recorder<Bool>()
        Task {
            await gate.acquire()
            acquired.append(true)
        }
        #expect(await eventually { acquired.count == 1 })
    }

    @Test func anUnchangedRootStartsAndAClearedCheckIsNotAsked() async throws {
        let (directory, home, root) = try folders()
        defer { try? FileManager.default.removeItem(at: directory) }
        let spawned = Recorder<Int>()
        let subject = supervisor(gate: LaunchGate(), spawned: spawned)
        subject.mayLaunch = { RootAdmission.admit(root, home: home) == .open(root) }
        await subject.start()
        #expect(spawned.count == 1)
        #expect(!subject.launchWasRefused)
        await subject.stop()

        // A selected window clears the check: it starts as the user's choice.
        subject.mayLaunch = { Issue.record("a cleared check was asked"); return false }
        subject.mayLaunch = nil
        await subject.start()
        #expect(spawned.count == 2)
        await subject.stop()
    }

    /// An evicted repository whose pre-spawn cache check fails never spawns a server
    /// (preventing unasked cold clones) and frees the gate for the next server.
    @Test func anEvictedRepositoryRefusedAtLaunchSpawnsNothingAndFreesItsGate() async {
        let gate = LaunchGate()
        await gate.acquire()
        let spawned = Recorder<Int>()
        let cached = URL(string: "https://github.com/octo/evicted")!
        var stillCached = true
        let subject = supervisor(gate: gate, spawned: spawned)
        subject.mayLaunch = {
            SavedSession.admitRoot(cached.absoluteString, local: { _ in .invalid }, isCachedRepository: { _ in stillCached })
                == .open(cached.absoluteString)
        }
        let starting = Task { await subject.start() }
        #expect(await eventually { subject.state == .starting })
        stillCached = false
        gate.release()
        await starting.value
        #expect(spawned.count == 0)
        #expect(subject.launchWasRefused)
        #expect(subject.state == .stopped)
        #expect(!gate.isHeld)
    }

    /// Holding the cold-clone gate (`LaunchLane.cloningRepositories`) blocks another cold
    /// clone on the same lane while never blocking an already-cached repository mirror
    /// routed to `LaunchLane.repositories` via `SessionRoot.lane(cloning:)`.
    @Test func aColdCloneHoldingItsGateDoesNotBlockACachedMirror() async {
        let gates = Dictionary(uniqueKeysWithValues: LaunchLane.allCases.map { ($0, LaunchGate()) })
        let coldCloneRoot = SessionRoot.repository(URL(string: "https://github.com/octo/cold-clone")!)
        let secondCloneRoot = SessionRoot.repository(URL(string: "https://github.com/octo/second-clone")!)
        let cachedMirrorRoot = SessionRoot.repository(URL(string: "https://github.com/octo/cached-mirror")!)

        let cloningLane = coldCloneRoot.lane(cloning: true)
        let secondCloneLane = secondCloneRoot.lane(cloning: true)
        let cachedLane = cachedMirrorRoot.lane(cloning: false)
        #expect(cloningLane == .cloningRepositories)
        #expect(secondCloneLane == .cloningRepositories)
        #expect(cachedLane == .repositories)
        #expect(!cloningLane.ports.overlaps(cachedLane.ports))

        let cloningGate = gates[cloningLane]!
        let cachedGate = gates[cachedLane]!

        // First cold clone holds the cloningRepositories gate until its child announces a port.
        let coldChild = FakeProcess(pid: 5101)
        let coldCloneSpawned = Recorder<Int>()
        let coldClone = ServerSupervisor(
            spec: spec,
            launch: CLIServeLaunch(basePort: cloningLane.basePort),
            policy: policy(),
            gate: cloningGate,
            makeProcess: { _ in
                coldCloneSpawned.append(1)
                return coldChild
            },
            probe: { _ in true })
        let coldCloneStart = Task { await coldClone.start() }
        #expect(await eventually { coldCloneSpawned.count == 1 && cloningGate.isHeld && coldClone.state == .starting })

        // A second cold clone routed to the same lane waits at the held cloningRepositories gate.
        let secondCloneWaited = Recorder<Bool>()
        let secondCloneSpawned = Recorder<Int>()
        let secondClone = ServerSupervisor(
            spec: spec,
            launch: CLIServeLaunch(basePort: secondCloneLane.basePort),
            policy: policy(),
            gate: gates[secondCloneLane]!,
            makeProcess: { _ in
                secondCloneSpawned.append(1)
                let child = FakeProcess(pid: 5102)
                child.say("Serving /tmp/root at http://127.0.0.1:\(secondCloneLane.basePort + 1)/view/")
                return child
            },
            probe: { _ in true })
        secondClone.onGateWait = { secondCloneWaited.append($0) }
        let secondCloneStart = Task { await secondClone.start() }
        #expect(await eventually { secondCloneWaited.all.contains(true) })
        #expect(secondCloneSpawned.count == 0)

        // Meanwhile, an already-cached mirror routed via SessionRoot.lane(cloning: false)
        // uses LaunchLane.repositories and reaches .ready without waiting on the cold-clone gate.
        let cachedWaited = Recorder<Bool>()
        let cachedSpawned = Recorder<Int>()
        let cachedMirror = ServerSupervisor(
            spec: spec,
            launch: CLIServeLaunch(basePort: cachedLane.basePort),
            policy: policy(),
            gate: cachedGate,
            makeProcess: { _ in
                cachedSpawned.append(1)
                let child = FakeProcess(pid: 5103)
                child.say("Serving /tmp/root at http://127.0.0.1:\(cachedLane.basePort)/view/")
                return child
            },
            probe: { _ in true })
        cachedMirror.onGateWait = { cachedWaited.append($0) }
        await cachedMirror.start()
        #expect(cachedSpawned.count == 1)
        #expect(cachedWaited.all.isEmpty)
        #expect(cloningGate.isHeld)
        if case .ready = cachedMirror.state {} else {
            Issue.record("expected cached mirror to reach .ready while cold-clone gate is held")
        }

        // Release the first cold clone and verify both cold clones complete and free the gate.
        coldChild.say("Serving /tmp/root at http://127.0.0.1:\(cloningLane.basePort)/view/")
        await coldCloneStart.value
        await secondCloneStart.value
        #expect(secondCloneSpawned.count == 1)
        #expect(!cloningGate.isHeld)
        #expect(!cachedGate.isHeld)

        await cachedMirror.stop()
        await coldClone.stop()
        await secondClone.stop()
    }
}
