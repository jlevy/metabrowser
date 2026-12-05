import AppKit
import CryptoKit
import Darwin
import Foundation

// Hosted-only package rehearsal. --self-test exercises pure receipt parsing only.
let sourceCommit = "a9685d185fa591f4a9011fcf1ff633c82c01df51"
let releaseID = "io.github.jlevy.metabrowser"
let fixtureBytes = "Native lifecycle rehearsal: public synthetic fixture.\n"
enum Refusal: Error { case reason(String) }
func require(_ condition: Bool, _ reason: String) throws {
  if !condition { throw Refusal.reason(reason) }
}
func match(_ pattern: String, _ text: String) -> [[String]] {
  let regex = try! NSRegularExpression(pattern: pattern)
  return regex.matches(in: text, range: NSRange(text.startIndex..., in: text)).map { result in
    (1..<result.numberOfRanges).map { String(text[Range(result.range(at: $0), in: text)!]) }
  }
}
struct Child {
  let pid: Int32
  let entry: URL
}
func folderArgument(_ canonicalPath: String) -> String {
  // AppDelegate.request creates this directory URL; CLIServeLaunch uses its decoded path.
  URL(filePath: canonicalPath, directoryHint: .isDirectory).path(percentEncoded: false)
}
func folderLogName(_ canonicalPath: String) -> String {
  let identity = folderArgument(canonicalPath)
  let digest = SHA256.hash(data: Data(identity.utf8)).prefix(4).map { String(format: "%02x", $0) }
    .joined()
  return "fixture-\(digest).log"
}
func parseChild(_ text: String, fixture: String, metab: String) throws -> Child? {
  let starts = match(
    #"(?m)^\[metabrowser-app [^\n]+\] started pid ([0-9]+), the leader of its own process group: ([^\n]+)$"#,
    text)
  try require(starts.count <= 1, "multiple server launches; no replacement admitted")
  guard let start = starts.first else { return nil }
  try require(
    start[1]
      == "\(metab) \(folderArgument(fixture)) --no-open --exit-on-eof --host 127.0.0.1 --port 8411",
    "unexpected server command")
  let lines = text.split(separator: "\n").map(String.init).filter {
    $0.hasPrefix("Serving \(fixture) at ")
  }
  try require(lines.count <= 1, "multiple ready announcements")
  guard let line = lines.first else { return nil }
  let address = line.dropFirst("Serving \(fixture) at ".count).components(
    separatedBy: "  [dev build: ")[0]
  guard let url = URL(string: address), url.scheme == "http", url.host == "127.0.0.1",
    let port = url.port, (8411..<8443).contains(port), url.user == nil, url.password == nil,
    url.path == "/view" || url.path.hasPrefix("/view/"), let pid = Int32(start[0]), pid > 1
  else { throw Refusal.reason("invalid loopback announcement") }
  return Child(pid: pid, entry: url)
}
func stoppedCleanly(_ text: String, pid: Int32) -> Bool {
  text.contains("stopping pid \(pid): SIGTERM to its process group")
    && (text.contains("pid \(pid) stopped (exit status 0)")
      || text.contains("pid \(pid) stopped (signal 15 (SIGTERM))"))
    && !text.contains("SIGKILL") && !text.contains("giving up on it")
}
func command(_ executable: String, _ args: [String]) throws -> (Int32, String) {
  let process = Process()
  process.executableURL = URL(fileURLWithPath: executable)
  process.arguments = args
  let output = Pipe()
  process.standardOutput = output
  process.standardError = output
  try process.run()
  let bytes = output.fileHandleForReading.readDataToEndOfFile()
  process.waitUntilExit()
  return (process.terminationStatus, String(decoding: bytes, as: UTF8.self))
}
func ps(_ pid: Int32, _ fields: String) throws -> String? {
  let (code, output) = try command("/bin/ps", ["-p", String(pid), "-o", fields])
  if code == 1 && output.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return nil }
  try require(code == 0, "ps failed")
  return output.trimmingCharacters(in: .whitespacesAndNewlines)
}
func gone(_ pid: Int32) -> Bool { kill(pid, 0) == -1 && errno == ESRCH }
struct GroupPresence {
  let result: Int32
  let error: Int32
  var absent: Bool { result == -1 && error == ESRCH }
  var receipt: [String: Any] {
    ["signal": 0, "result": result, "errno": error, "absence_confirmed": absent]
  }
}
func groupPresence(_ leader: Int32) -> GroupPresence {
  let result = kill(-leader, 0)
  return GroupPresence(result: result, error: result == -1 ? errno : 0)
}
func spin(_ seconds: TimeInterval, until condition: () throws -> Bool) rethrows -> Bool {
  let end = ProcessInfo.processInfo.systemUptime + seconds
  repeat {
    if try condition() { return true }
    RunLoop.main.run(until: Date(timeIntervalSinceNow: 0.1))
  } while ProcessInfo.processInfo.systemUptime < end
  return try condition()
}
func writeJSON(_ object: [String: Any], to url: URL) throws {
  let data = try JSONSerialization.data(
    withJSONObject: object, options: [.prettyPrinted, .sortedKeys])
  try data.write(to: url, options: .atomic)
}
final class ProcessSamples {
  var known: [Int32: String] = [:]
  var errors: [String] = []
  let destination: URL
  init(_ destination: URL) { self.destination = destination }
  func capture(_ stage: String, application: NSRunningApplication?) {
    do { try captureThrowing(stage, application: application) } catch {
      errors.append("\(stage): \(error)")
    }
  }
  private func captureThrowing(_ stage: String, application: NSRunningApplication?) throws {
    let (code, output) = try command("/bin/ps", ["-axo", "pid=,ppid=,pgid=,lstart=,command="])
    try require(code == 0, "process sampling failed")
    let rows = output.split(separator: "\n").compactMap { line -> (Int32, Int32, Int32, String)? in
      let columns = line.split(maxSplits: 3, whereSeparator: { $0.isWhitespace })
      guard columns.count == 4, let pid = Int32(columns[0]), let parent = Int32(columns[1]),
        let group = Int32(columns[2])
      else { return nil }
      return (pid, parent, group, String(columns[3]))
    }
    var owned = Set(rows.filter { known[$0.0] == $0.3 }.map { $0.0 })
    if let application, !application.isTerminated { owned.insert(application.processIdentifier) }
    var previous = -1
    while owned.count != previous {
      previous = owned.count
      for row in rows where owned.contains(row.1) { owned.insert(row.0) }
    }
    let selected = rows.filter { owned.contains($0.0) }
    for row in selected { known[row.0] = row.3 }
    let value: [String: Any] = [
      "stage": stage, "uptime_seconds": ProcessInfo.processInfo.systemUptime,
      "rows": selected.map {
        ["pid": $0.0, "ppid": $0.1, "pgid": $0.2, "start_and_command": $0.3] as [String: Any]
      },
    ]
    var data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    data.append(10)
    if !FileManager.default.fileExists(atPath: destination.path) {
      try Data().write(to: destination, options: .withoutOverwriting)
    }
    let handle = try FileHandle(forWritingTo: destination)
    defer { try? handle.close() }
    try handle.seekToEnd()
    try handle.write(contentsOf: data)
  }
}
func retainOwnedLogs(_ directory: URL, evidence: URL, stage: String) throws {
  let fm = FileManager.default
  let destination = evidence.appendingPathComponent("native-logs-" + stage)
  try fm.createDirectory(at: destination, withIntermediateDirectories: false)
  let exists = fm.fileExists(atPath: directory.path)
  let entries =
    exists ? try fm.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil) : []
  try writeJSON(
    [
      "directory": directory.path, "exists": exists,
      "entries": entries.map(\.lastPathComponent).sorted(),
    ], to: destination.appendingPathComponent("index.json"))
  let logs = entries.filter {
    $0.lastPathComponent.hasSuffix(".log") || $0.lastPathComponent.hasSuffix(".log.1")
  }
  try require(logs.count <= 34, "unexpected native log count")
  for file in logs {
    let attributes = try fm.attributesOfItem(atPath: file.path)
    try require(
      attributes[.type] as? FileAttributeType == .typeRegular, "native log is not a regular file")
    try require(
      ((attributes[.size] as? NSNumber)?.intValue ?? Int.max) <= 5_000_000,
      "native log exceeds bound")
    try Data(contentsOf: file).write(
      to: destination.appendingPathComponent(file.lastPathComponent), options: .withoutOverwriting)
  }
}
func selfTest() throws {
  let launch =
    "[metabrowser-app time] started pid 1234, the leader of its own process group: /owned/metab /owned/fixture/ --no-open --exit-on-eof --host 127.0.0.1 --port 8411\n"
  let ready = "Serving /owned/fixture at http://127.0.0.1:8411/view/  [dev build: exact]\n"
  try require(
    try parseChild(launch + ready, fixture: "/owned/fixture", metab: "/owned/metab")?.pid == 1234,
    "valid child refused")
  for text in [
    launch + launch + ready,
    launch + ready.replacingOccurrences(of: "127.0.0.1", with: "example.org"),
    launch.replacingOccurrences(of: "/owned/metab", with: "/other/metab") + ready,
    launch.replacingOccurrences(of: "/owned/fixture/ --", with: "/owned/fixture --") + ready,
  ] {
    var refused = false
    do { _ = try parseChild(text, fixture: "/owned/fixture", metab: "/owned/metab") } catch {
      refused = true
    }
    try require(refused, "bad identity was admitted")
  }
  let stop = "stopping pid 1234: SIGTERM to its process group\npid 1234 stopped (exit status 0)"
  try require(stoppedCleanly(stop, pid: 1234), "clean stop refused")
  try require(!stoppedCleanly(stop + " SIGKILL", pid: 1234), "forced stop admitted")
  try require(!stoppedCleanly(stop, pid: 4321), "wrong child stop admitted")
  try require(
    !stoppedCleanly(stop.replacingOccurrences(of: "status 0", with: "status 1"), pid: 1234),
    "failed server exit admitted")
  try require(GroupPresence(result: -1, error: ESRCH).absent, "absent group refused")
  try require(!GroupPresence(result: 0, error: 0).absent, "present group admitted")
  try require(!GroupPresence(result: -1, error: EPERM).absent, "inaccessible group admitted")
  let root = URL(filePath: "/owned/fixture", directoryHint: .isDirectory)
  try require(
    root.path == "/owned/fixture" && root.path(percentEncoded: false) == "/owned/fixture/",
    "Foundation directory-path distinction changed")
  try require(
    folderArgument(root.path) == root.path(percentEncoded: false), "wrong command path basis")
  let legacyDigest = SHA256.hash(data: Data(root.path.utf8)).prefix(4).map {
    String(format: "%02x", $0)
  }.joined()
  try require(
    folderLogName(root.path) != "fixture-\(legacyDigest).log", "legacy log hash was reused")
  print(
    "PASS: valid child, duplicate launch, foreign origin/runtime, clean/forced/wrong-PID stop, absent/present/inaccessible group"
  )
}

func rehearse(_ args: [String]) throws -> Int32 {
  try require(
    ProcessInfo.processInfo.environment["GITHUB_ACTIONS"] == "true"
      && ProcessInfo.processInfo.environment["RUNNER_ENVIRONMENT"] == "github-hosted",
    "hosted-only: no local application launch")
  try require(args.count == 4, "usage: Lifecycle APP METAB WORK EVIDENCE")
  let fm = FileManager.default
  let appURL = URL(fileURLWithPath: args[0]).resolvingSymlinksInPath()
  let metab = args[1]
  let work = URL(fileURLWithPath: args[2]).resolvingSymlinksInPath()
  let evidence = URL(fileURLWithPath: args[3])
  let fixture = work.appendingPathComponent("fixture", isDirectory: true)
  let hostHome = fm.homeDirectoryForCurrentUser
  let logDirectory = hostHome.appendingPathComponent("Library/Logs/Metabrowser")
  let support = hostHome.appendingPathComponent("Library/Application Support/Metabrowser")
  let bundle = Bundle(url: appURL)
  let ids = [releaseID, releaseID + ".dev"]
  var prelaunchObservationError: String?
  do {
    try writeJSON(
      [
        "schema": "native-prelaunch-state/v1",
        "home_environment": ProcessInfo.processInfo.environment["HOME"] ?? "",
        "foundation_home": hostHome.path, "ns_home": NSHomeDirectory(),
        "log_directory": logDirectory.path, "logs_exist": fm.fileExists(atPath: logDirectory.path),
        "support_directory": support.path, "support_exists": fm.fileExists(atPath: support.path),
        "fixture_exists": fm.fileExists(atPath: fixture.path),
        "running_applications": ids.flatMap {
          NSRunningApplication.runningApplications(withBundleIdentifier: $0)
        }.map {
          ["pid": $0.processIdentifier, "bundle": $0.bundleURL?.path ?? ""] as [String: Any]
        },
        "preference_domains_empty": Dictionary(
          uniqueKeysWithValues: ids.map {
            ($0, (UserDefaults.standard.persistentDomain(forName: $0) ?? [:]).isEmpty)
          }),
        "metab_executable": fm.isExecutableFile(atPath: metab),
        "metab_resolved_path": URL(fileURLWithPath: metab).resolvingSymlinksInPath().path,
        "fixture_url": fixture.absoluteString, "canonical_fixture": fixture.path,
        "command_root_argument": folderArgument(fixture.path),
        "expected_log_name": folderLogName(fixture.path),
      ], to: evidence.appendingPathComponent("prelaunch-state.json"))
  } catch { prelaunchObservationError = String(describing: error) }
  try require(bundle?.bundleIdentifier == releaseID, "wrong bundle ID")
  try require(
    bundle?.object(forInfoDictionaryKey: "MetabrowserBuildVariant") as? String == "release",
    "wrong variant")
  try require(
    bundle?.object(forInfoDictionaryKey: "MetabrowserSourceCommit") as? String == sourceCommit,
    "wrong app source")
  for id in [releaseID, releaseID + ".dev"] {
    try require(
      NSRunningApplication.runningApplications(withBundleIdentifier: id).isEmpty,
      "existing app present")
    try require(
      (UserDefaults.standard.persistentDomain(forName: id) ?? [:]).isEmpty,
      "existing native preferences; refuse to alter them")
  }
  try require(
    !fm.fileExists(atPath: logDirectory.path) && !fm.fileExists(atPath: support.path),
    "existing shared app state; fresh host required")
  try require(!fm.fileExists(atPath: fixture.path), "fixture already exists")
  for component in ["fixture", "config", "cache", "state", "tmp"] {
    try fm.createDirectory(
      at: work.appendingPathComponent(component), withIntermediateDirectories: true,
      attributes: [.posixPermissions: 0o700])
  }
  try Data(fixtureBytes.utf8).write(
    to: fixture.appendingPathComponent("hello.txt"), options: .withoutOverwriting)
  let logURL = logDirectory.appendingPathComponent(folderLogName(fixture.path))
  let readLog = { (try? String(contentsOf: logURL, encoding: .utf8)) ?? "" }
  var receipt: [String: Any] = [
    "schema": "native-package-lifecycle/v1", "status": "refused", "source": sourceCommit,
    "app": appURL.path, "metab": metab, "fixture": fixture.path, "release_qualification": false,
    "expected_log": logURL.path, "command_root_argument": folderArgument(fixture.path),
  ]
  receipt["prelaunch_observation_error"] = prelaunchObservationError ?? NSNull()
  let samples = ProcessSamples(evidence.appendingPathComponent("owned-processes.jsonl"))
  var lastSample = -Double.infinity
  var running: NSRunningApplication?
  var ownsApplication = false
  var child: Child?
  var childIdentity: String?
  var forcedCleanup = false
  var failure: String?
  let attemptedAt = Date()
  do {
    let configuration = NSWorkspace.OpenConfiguration()
    configuration.createsNewApplicationInstance = true
    configuration.allowsRunningApplicationSubstitution = false
    configuration.addsToRecentItems = false
    configuration.promptsUserIfNeeded = false
    configuration.environment = [
      "METABROWSER_METAB": metab,
      "METABROWSER_CONFIG_DIR": work.appendingPathComponent("config").path,
      "METABROWSER_CACHE_DIR": work.appendingPathComponent("cache").path,
      "METABROWSER_STATE_DIR": work.appendingPathComponent("state").path,
      "METABROWSER_RECORD_RECENT": "0", "TMPDIR": work.appendingPathComponent("tmp").path,
    ]
    receipt["launch_environment"] = configuration.environment
    var launchFinished = false
    var launchError: String?
    NSWorkspace.shared.open([fixture], withApplicationAt: appURL, configuration: configuration) {
      app, error in
      DispatchQueue.main.async {
        running = app
        launchError = error.map(String.init(describing:))
        launchFinished = true
      }
    }
    try require(spin(30, until: { launchFinished }), "LaunchServices callback timeout")
    try require(launchError == nil, "LaunchServices failed: \(launchError ?? "")")
    guard let app = running else { throw Refusal.reason("no running application returned") }
    receipt["app_pid"] = app.processIdentifier
    try require(
      app.bundleURL?.resolvingSymlinksInPath() == appURL && app.bundleIdentifier == releaseID,
      "LaunchServices substituted app")
    ownsApplication = true
    samples.capture("launched", application: app)
    try require(
      spin(
        45,
        until: {
          try require(!app.isTerminated, "app exited before server readiness")
          if ProcessInfo.processInfo.systemUptime - lastSample >= 1 {
            samples.capture("awaiting-announcement", application: app)
            lastSample = ProcessInfo.processInfo.systemUptime
          }
          child = try parseChild(readLog(), fixture: fixture.path, metab: metab)
          return child != nil
        }), "server launch/announcement timeout")
    guard let server = child else { throw Refusal.reason("no server") }
    let ppid = try ps(server.pid, "ppid=")
    let pgid = try ps(server.pid, "pgid=")
    try require(
      ppid == String(app.processIdentifier) && pgid == String(server.pid),
      "server is not the exact app's direct group leader")
    childIdentity = try ps(server.pid, "lstart=,command=")
    try require(childIdentity != nil, "server identity unavailable")
    receipt["server_pid"] = server.pid
    receipt["server_identity"] = childIdentity
    receipt["server_ppid"] = ppid
    receipt["server_pgid"] = pgid
    receipt["entry_url"] = server.entry.absoluteString
    let port = server.entry.port!
    let origin = "http://127.0.0.1:\(port)"
    try require(
      try spin(
        15,
        until: {
          let (code, listeners) = try command(
            "/usr/sbin/lsof",
            ["-nP", "-a", "-p", String(server.pid), "-iTCP", "-sTCP:LISTEN", "-Fn"])
          let addresses = listeners.split(separator: "\n").filter { $0.hasPrefix("n") }.map(
            String.init)
          if code == 1 && addresses.isEmpty { return false }
          try require(
            code == 0 && addresses == ["n127.0.0.1:\(port)"],
            "unexpected listener ownership/address")
          receipt["listener"] = listeners
          return true
        }), "server did not bind announced loopback address")
    for (name, url) in [
      ("shell", server.entry.absoluteString), ("raw", origin + "/raw/hello.txt"),
      ("tree", origin + "/api/tree?depth=1"),
    ] {
      let file = evidence.appendingPathComponent("http-\(name).body")
      let headers = evidence.appendingPathComponent("http-\(name).headers")
      let (code, status) = try command(
        "/usr/bin/curl",
        [
          "--silent", "--show-error", "--noproxy", "*", "--max-time", "5", "--max-filesize",
          "2097152", "--output", file.path, "--dump-header", headers.path, "--write-out",
          "%{http_code}", url,
        ])
      try require(code == 0 && status == "200", "HTTP \(name) failed: \(code) \(status)")
      let body = try String(contentsOf: file, encoding: .utf8)
      if name == "raw" { try require(body == fixtureBytes, "wrong served file bytes") }
      if name == "shell" {
        try require(
          body.contains("<html") && body.contains("Metabrowser"), "shell is not browsable HTML")
      }
      if name == "tree" {
        _ = try JSONSerialization.jsonObject(with: Data(body.utf8))
        try require(body.contains("hello.txt"), "fixture absent from navigation tree")
      }
    }
    let windows =
      (CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
        as? [[String: Any]]) ?? []
    let ownWindows = windows.filter {
      ($0[kCGWindowOwnerPID as String] as? Int32) == app.processIdentifier
        && ($0[kCGWindowLayer as String] as? Int) == 0
    }
    receipt["visible_window_count"] = ownWindows.count
    try require(!ownWindows.isEmpty, "no on-screen normal app window")
    samples.capture("before-normal-quit", application: app)
    receipt["normal_quit_requested"] = app.terminate()
    try require(receipt["normal_quit_requested"] as? Bool == true, "AppKit rejected quit request")
    try require(
      spin(
        20,
        until: {
          let group = groupPresence(server.pid)
          receipt["server_group_after_normal_quit"] = group.receipt
          return app.isTerminated && gone(server.pid) && group.absent
        }),
      "app/server/process group did not exit after normal quit")
    let finalLog = readLog()
    try require(
      stoppedCleanly(finalLog, pid: server.pid),
      "missing orderly supervisor stop receipt, or SIGKILL escalation")
    let (closed, _) = try command(
      "/usr/bin/curl",
      [
        "--silent", "--noproxy", "*", "--connect-timeout", "2", "--max-time", "3",
        origin + "/view/",
      ])
    try require(closed == 7, "old origin did not refuse the connection")
    receipt["status"] = "passed"
    receipt["app_terminated"] = app.isTerminated
    receipt["server_gone"] = gone(server.pid)
    receipt["closed_origin_curl_exit"] = closed
  } catch { failure = String(describing: error) }

  do {
    samples.capture("before-cleanup", application: ownsApplication ? running : nil)
    try retainOwnedLogs(logDirectory, evidence: evidence, stage: "before-cleanup")
  } catch {
    receipt["forensics_before_cleanup_error"] = String(describing: error)
  }

  // Only the exact NSRunningApplication and previously verified child are eligible.
  // A fallback is failure evidence; it never turns a capture into a pass.
  // A timed-out LaunchServices callback may still have launched the exact bundle.
  // Recover only one new, exact-path application; never select by name alone.
  if !ownsApplication {
    _ = spin(2, until: { false })
    let possible = NSRunningApplication.runningApplications(withBundleIdentifier: releaseID).filter
    {
      $0.bundleURL?.resolvingSymlinksInPath() == appURL
        && ($0.launchDate ?? .distantPast) >= attemptedAt
    }
    if possible.count == 1 {
      running = possible[0]
      ownsApplication = true
    }
  }
  if ownsApplication, let app = running, !app.isTerminated {
    forcedCleanup = true
    _ = app.terminate()
    if !spin(10, until: { app.isTerminated }) {
      _ = app.forceTerminate()
      _ = spin(5, until: { app.isTerminated })
    }
  }
  if let server = child, let identity = childIdentity, !gone(server.pid) {
    forcedCleanup = true
    if (try? ps(server.pid, "lstart=,command=")) == identity
      && (try? ps(server.pid, "pgid=")) == String(server.pid)
    {
      _ = kill(-server.pid, SIGTERM)
      if !spin(3, until: { gone(server.pid) }) {
        if (try? ps(server.pid, "lstart=,command=")) == identity { _ = kill(-server.pid, SIGKILL) }
        _ = spin(3, until: { gone(server.pid) })
      }
    }
  }
  do {
    samples.capture("after-cleanup", application: ownsApplication ? running : nil)
    try retainOwnedLogs(logDirectory, evidence: evidence, stage: "after-cleanup")
  } catch {
    receipt["forensics_after_cleanup_error"] = String(describing: error)
  }
  receipt["expected_log_exists"] = fm.fileExists(atPath: logURL.path)
  receipt["process_sample_errors"] = samples.errors
  receipt["server_identity_verified"] = childIdentity != nil
  receipt["fallback_cleanup"] = forcedCleanup
  receipt["failure"] = failure ?? NSNull()
  receipt["app_still_running"] = running.map { !$0.isTerminated } ?? false
  if let server = child {
    receipt["server_still_running"] = !gone(server.pid)
  } else {
    receipt["server_still_running"] = NSNull()
  }
  var groupStillPresent = false
  if let server = child, childIdentity != nil {
    let group = groupPresence(server.pid)
    receipt["server_group_after_cleanup"] = group.receipt
    groupStillPresent = !group.absent
  }
  if forcedCleanup || failure != nil || receipt["app_still_running"] as? Bool == true
    || receipt["server_still_running"] as? Bool == true || groupStillPresent
  {
    receipt["status"] = "refused"
  }
  try Data(readLog().utf8).write(to: evidence.appendingPathComponent("server.log"))
  try writeJSON(receipt, to: evidence.appendingPathComponent("lifecycle.json"))
  return receipt["status"] as? String == "passed" ? 0 : 2
}

do {
  if CommandLine.arguments.dropFirst() == ["--self-test"] {
    try selfTest()
    exit(0)
  }
  exit(try rehearse(Array(CommandLine.arguments.dropFirst())))
} catch {
  fputs("REFUSED: \(error)\n", stderr)
  exit(2)
}
