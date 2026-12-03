import Foundation
import ShellCore

/// A diagnostic executable linked to the candidate's real, unchanged ShellCore objects.
/// The normal native suites also run; this adds live plugin decoding and explicit trust.
@main struct NativePublishedRuntimeProbe {
    struct Failed: Error { let message: String }

    static func require(_ value: Bool, _ message: String) throws {
        if !value { throw Failed(message: message) }
    }

    static func main() async throws {
        let inherited = ProcessInfo.processInfo.environment
        guard let path = inherited["METABROWSER_SHELL_TEST_METAB"] else {
            throw Failed(message: "Missing published runtime")
        }
        try require(MetabRequirement.minimum == "0.16.0", "Native minimum is not the approved release")
        try require(MetabRequirement.isReleased, "Native minimum is marked unpublished")
        try require(ExecutableTrust.refusal(path) == nil, "Published runtime path is not trusted")
        let validated = await RuntimeDiscovery.validate(path, .live(saved: nil))
        guard case .valid(let version) = validated else {
            throw Failed(message: "Published runtime failed native discovery: \(validated)")
        }
        try require(version == "0.16.0", "Native discovery selected a different CLI")
        let setup = RuntimeSetup(
            runtime: Runtime(executable: path, version: version, source: .chosen, fingerprint: nil),
            tools: RuntimeDiscovery.resolveTools(loginPath: nil, isExecutable: FileChecks.isExecutableFile))
        guard let appBundle = inherited["METABROWSER_DOCTOR_APP"] else {
            throw Failed(message: "Missing candidate app metadata fixture")
        }
        let doctorSpec = DoctorRun.spec(setup: setup, inherited: inherited, appBundle: appBundle)
        let doctor = DoctorRun.answer(await CommandRunner.run(doctorSpec, timeout: DoctorRun.timeout))
        guard case .report(let report) = doctor else {
            throw Failed(message: "Native Doctor reader failed: \(doctor)")
        }
        try require(report.ok && report.hasChecks, "Doctor reported blocking problems or no checks")
        try require(!report.rows.contains { $0.state == .other("unreadable") }, "Unreadable Doctor check")
        let pluginsSpec = PluginInventory.spec(setup: setup, inherited: inherited)
        let answer = PluginInventory.answer(await CommandRunner.run(pluginsSpec, timeout: PluginInventory.timeout))
        guard case .inventory(let inventory) = answer else {
            throw Failed(message: "Native plugin reader failed: \(answer)")
        }
        try require(inventory.errors.isEmpty && !inventory.plugins.isEmpty, "Plugin inventory failed")
        guard let builtinDirectory = inventory.builtinPluginsDirectory else {
            throw Failed(message: "Native built-in folder action has no target")
        }
        let evidence: [String: Any] = [
            "metab": version,
            "nativeMinimum": MetabRequirement.minimum,
            "runtimeTrust": "accepted",
            "doctorRows": report.rows.map(\.id),
            "plugins": inventory.plugins.map(\.name),
            "builtinPluginsDirectory": builtinDirectory.path,
        ]
        let data = try JSONSerialization.data(withJSONObject: evidence, options: [.prettyPrinted, .sortedKeys])
        print(String(decoding: data, as: UTF8.self))
    }
}
