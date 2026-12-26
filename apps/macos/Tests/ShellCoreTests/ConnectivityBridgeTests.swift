import Foundation
import Testing
@testable import ShellCore

@Suite struct ConnectivityBridgeTests {
    private let wifi = NetworkSnapshot(isSatisfied: true, isConstrained: false, isExpensive: false, interfaceSignature: "wifi:en0")
    private let wired = NetworkSnapshot(isSatisfied: true, isConstrained: false, isExpensive: false, interfaceSignature: "wired:en5")
    private let offline = NetworkSnapshot(isSatisfied: false, isConstrained: false, isExpensive: false, interfaceSignature: "")

    @Test func stateMachineDeduplicatesInitialOnlineAndRedundantSnapshots() {
        var machine = ConnectivityStateMachine()
        #expect(machine.update(wifi) == nil)
        #expect(machine.current == wifi)
        #expect(machine.update(wifi) == nil)

        // Expensive-only toggle without interface or Low Data Mode change is ignored.
        let hotspotSameInterface = NetworkSnapshot(
            isSatisfied: true, isConstrained: false, isExpensive: true, interfaceSignature: "wifi:en0")
        #expect(machine.update(hotspotSameInterface) == nil)
    }

    @Test func initialOfflineOrConstrainedEmitsImmediately() {
        var offlineMachine = ConnectivityStateMachine()
        #expect(offlineMachine.update(offline) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .offline, constrained: false, reason: "path_offline"),
            shouldRecheckFailures: false))

        var constrainedMachine = ConnectivityStateMachine()
        let lowData = NetworkSnapshot(isSatisfied: true, isConstrained: true, isExpensive: false, interfaceSignature: "wifi:en0")
        #expect(constrainedMachine.update(lowData) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: true, reason: "path_constrained"),
            shouldRecheckFailures: false))
    }

    @Test func offlineOnlineAndInterfaceTransitionsEmitExpectedPayloads() {
        var machine = ConnectivityStateMachine(initial: wifi)

        // Online -> Offline
        #expect(machine.update(offline) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .offline, constrained: false, reason: "path_offline"),
            shouldRecheckFailures: false))

        // Churn while remaining offline deduplicates.
        let stillOffline = NetworkSnapshot(isSatisfied: false, isConstrained: false, isExpensive: true, interfaceSignature: "other")
        #expect(machine.update(stillOffline) == nil)

        // Offline -> Online triggers failure recheck.
        #expect(machine.update(wifi) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: false, reason: "path_online"),
            shouldRecheckFailures: true))

        // Interface switch while online triggers failure recheck.
        #expect(machine.update(wired) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: false, reason: "interface_changed"),
            shouldRecheckFailures: true))

        // Low Data Mode toggle while online updates constrained flag without forcing failure rechecks.
        let wiredLowData = NetworkSnapshot(isSatisfied: true, isConstrained: true, isExpensive: false, interfaceSignature: "wired:en5")
        #expect(machine.update(wiredLowData) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: true, reason: "path_constrained"),
            shouldRecheckFailures: false))
        #expect(machine.update(wired) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: false, reason: "path_unconstrained"),
            shouldRecheckFailures: false))
    }

    @Test func systemWakeEmitsWakeReasonAndRechecksOnlyWhenSatisfied() {
        var onlineWake = ConnectivityStateMachine(initial: wifi)
        #expect(onlineWake.onWake() == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: false, reason: "wake"),
            shouldRecheckFailures: true))

        var offlineWake = ConnectivityStateMachine(initial: wifi)
        #expect(offlineWake.onWake(snapshot: offline) == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .offline, constrained: false, reason: "wake"),
            shouldRecheckFailures: false))
        #expect(offlineWake.current == offline)

        var freshWake = ConnectivityStateMachine()
        #expect(freshWake.onWake() == ConnectivityTransition(
            payload: ConnectivityHintPayload(hint: .online, constrained: false, reason: "wake"),
            shouldRecheckFailures: true))
    }

    @Test func initialServerPayloadReportsOfflineOrConstrainedOnlyWhenActive() {
        var fresh = ConnectivityStateMachine()
        #expect(fresh.initialServerPayload == nil)
        _ = fresh.update(wifi)
        #expect(fresh.initialServerPayload == nil)
        _ = fresh.update(NetworkSnapshot(isSatisfied: true, isConstrained: true, isExpensive: false, interfaceSignature: "wifi:en0"))
        #expect(fresh.initialServerPayload == ConnectivityHintPayload(
            hint: .online, constrained: true, reason: "path_constrained"))
        _ = fresh.update(offline)
        #expect(fresh.initialServerPayload == ConnectivityHintPayload(
            hint: .offline, constrained: false, reason: "path_offline"))
    }

    @Test func clientPostsConnectivityPayloadToLocalHTTPServer() async throws {
        let server = try LocalHTTPServer(body: Data(#"{"manual_offline":false}"#.utf8), contentType: "application/json")
        defer { server.stop() }
        let fileURL = server.start()
        let host = try #require(fileURL.host())
        let port = try #require(fileURL.port)
        let baseURL = try #require(URL(string: "http://\(host):\(port)"))

        let payload = ConnectivityHintPayload(hint: .online, constrained: true, reason: "wake")
        let client = ConnectivityClient()
        let ok = await client.notify(baseURL: baseURL, payload: payload)
        #expect(ok)
        #expect(await server.waitUntilSent())

        let errorServer = try LocalHTTPServer(body: Data(#"{"error":"bad"}"#.utf8), contentType: "application/json", status: "500 Internal Server Error")
        defer { errorServer.stop() }
        let errorFileURL = errorServer.start()
        let errorHost = try #require(errorFileURL.host())
        let errorPort = try #require(errorFileURL.port)
        let errorBaseURL = try #require(URL(string: "http://\(errorHost):\(errorPort)"))
        #expect(await client.notify(baseURL: errorBaseURL, payload: payload) == false)

        // Verify request details and cookie forwarding through mock transport.
        let captured = Recorder<URLRequest>()
        let mock = ConnectivityClient { request in
            captured.append(request)
            return (200, Data("{}".utf8))
        }
        let sent = await mock.notify(
            baseURL: baseURL,
            payload: payload,
            authorization: .cookie(name: "mb_session", value: "tok"))
        #expect(sent)
        let req = try #require(captured.all.first)
        #expect(req.httpMethod == "POST")
        #expect(req.url?.path == "/api/source/connectivity")
        #expect(req.value(forHTTPHeaderField: "Content-Type") == "application/json")
        #expect(req.value(forHTTPHeaderField: "Cookie") == "mb_session=tok")
        #expect(String(decoding: req.httpBody ?? Data(), as: UTF8.self)
            == #"{"constrained":true,"hint":"online","reason":"wake"}"#)
    }
}
