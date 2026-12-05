import AppKit
import CoreGraphics
import Foundation

let environment = ProcessInfo.processInfo.environment
guard environment["GITHUB_ACTIONS"] == "true",
      environment["RUNNER_ENVIRONMENT"] == "github-hosted",
      CommandLine.arguments.count == 2 else {
    fatalError("The temporary display lease is only for this hosted rehearsal")
}

let output = URL(fileURLWithPath: CommandLine.arguments[1])
let display = CGMainDisplayID()
guard let original = CGDisplayCopyDisplayMode(display),
      let modes = CGDisplayCopyAllDisplayModes(display, nil) as? [CGDisplayMode],
      let reviewMode = modes.first(where: {
          $0.width == 1600 && $0.height == 1200 &&
              $0.pixelWidth == 1600 && $0.pixelHeight == 1200 && $0.refreshRate == 60
      }) else {
    fatalError("The preflight's 1600×1200 logical mode at 60 Hz is unavailable")
}
let changed = CGDisplaySetDisplayMode(display, reviewMode, nil)
guard changed == .success else {
    fatalError("The hosted display rejected the temporary mode with code \(changed.rawValue)")
}

// The process holds the temporary mode while both engines run. Quartz restores the
// permanent display setting when the process exits, including on workflow cancellation.
for _ in 0..<40 {
    if let active = CGDisplayCopyDisplayMode(display),
       active.width == 1600, active.height == 1200,
       let screen = NSScreen.screens.first,
       screen.visibleFrame.width >= 1200, screen.visibleFrame.height >= 842 {
        let data = try JSONSerialization.data(withJSONObject: [
            "display": display,
            "priorWidth": original.width, "priorHeight": original.height,
            "width": active.width, "height": active.height,
            "visibleWidth": screen.visibleFrame.width, "visibleHeight": screen.visibleFrame.height,
            "refreshHz": active.refreshRate, "scale": screen.backingScaleFactor,
        ], options: [.sortedKeys, .prettyPrinted])
        try data.write(to: output, options: .atomic)
        while true { Thread.sleep(forTimeInterval: 30) }
    }
    RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.25))
}
fatalError("The active display did not expose the full protocol window")
