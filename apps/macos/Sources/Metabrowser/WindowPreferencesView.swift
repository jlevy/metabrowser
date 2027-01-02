import ShellCore
import SwiftUI

/// Settings > General: the window preferences, in the user defaults `WindowPreferences` reads.
struct WindowPreferencesView: View {
    @AppStorage(WindowPreferences.restoreKey) private var restoresLastSession =
        WindowPreferences.defaultRestoresLastSession

    @AppStorage(WindowPreferences.externalLinkPreviewKey) private var previewsExternalLinks =
        WindowPreferences.defaultPreviewsExternalLinks

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle("Reopen the last session's folders when Metabrowser opens", isOn: $restoresLastSession)
                .nativePointerCursor()
            Toggle("External URL clicks open as preview popover", isOn: $previewsExternalLinks)
                .nativePointerCursor()
        }
    }
}
