import AppKit
import CoreText

/// Loads the app's text faces from its own resources, without registering them systemwide.
enum NativeInterfaceFont {
    private static let regular = descriptor(named: "SourceSans3-Regular")
    private static let semibold = descriptor(named: "SourceSans3-Semibold")

    static func font(ofSize size: CGFloat, weight: NSFont.Weight = .regular) -> NSFont {
        let face: NSFontDescriptor?
        switch weight {
        case .regular: face = regular
        case .semibold: face = semibold
        default: face = nil
        }
        return face.flatMap { NSFont(descriptor: $0, size: size) }
            ?? .systemFont(ofSize: size, weight: weight)
    }

    private static func descriptor(named name: String) -> NSFontDescriptor? {
        guard let url = Bundle.main.url(forResource: name, withExtension: "otf", subdirectory: "Fonts"),
              let fonts = CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as? [NSFontDescriptor]
        else { return nil }
        return fonts.first
    }
}
