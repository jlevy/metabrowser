import SwiftUI

/// Settings > General: session restore and external-link preferences.
struct GeneralSettingsView: View {
    var body: some View {
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: 14) {
                Text("Windows & Links").font(SettingsTypography.heading)
                WindowPreferencesView().textSelection(.disabled)
                VStack(alignment: .leading, spacing: 6) {
                    Text(
                        "Session restore reopens local folders and cached GitHub repositories from your last session without cloning uncached repositories."
                    )
                    .font(SettingsTypography.small).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    Text(
                        "When preview popover is off, clicking an external URL opens it directly in your default web browser."
                    )
                    .font(SettingsTypography.small).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                }
            }
            .textSelection(.enabled)
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
