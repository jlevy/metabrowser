import CoreGraphics

/// Shared hover, press, transition, and pointer-cursor tokens for interactive controls
/// across the native macOS app (`apps/macos/`).
///
/// Every clickable title-bar control (`TitleBarTitleView`, `NavigationArrow`,
/// `NavigationIconButton`, `NavigationURLButton`, `TitleBarMarkButton`), header/find-bar
/// control (`WebPane`, `FindBar`), and native push button (`ChromePushButton` /
/// `NativePushButton`) reads these tokens and state rules so corner radius, hover/press
/// animation timing, reduced-motion handling, and enabled-only pointing-hand cursor
/// behavior stay uniform by construction.
public nonisolated enum NativeChromeStyle {
    /// Unified continuous corner radius for title-bar hover plates, chrome bar buttons,
    /// and regular macOS push buttons (matching AppKit's `.push` bezel radius measured on
    /// macOS 26.5).
    public static let cornerRadius: CGFloat = 6

    /// Unified hover-plate height for every interactive title-bar control
    /// (`TitleBarTitleView`, `NavigationArrow`, `NavigationIconButton`,
    /// `NavigationURLButton`, and `TitleBarMarkButton`) and compact bar icon buttons
    /// (`WebPane`, `FindBar`), matching a toolbar button's height in macOS 26.5's
    /// 32-point title bar.
    public static let titleBarControlHeight: CGFloat = 22

    /// Continuous corner radius matching AppKit's `.small` `.rounded` push button bezel
    /// (measured on macOS 26.5).
    public static let smallControlCornerRadius: CGFloat = 5

    /// Smooth ease-out hover enter/exit transition duration in seconds (140 ms), aligned
    /// with Metabrowser's web chrome transitions (`--transition-fast`, `--viz-hover-duration`).
    public static let hoverTransitionDuration: Double = 0.14

    /// Crisp ease-out press transition duration in seconds (80 ms) so clicks feel immediate
    /// while hover release eases out smoothly.
    public static let pressTransitionDuration: Double = 0.08

    /// Visual interaction state of a native chrome control.
    public enum ControlState: Equatable, Sendable {
        case disabled
        case idle
        case hovered
        case pressed
        case menuOpen
    }

    /// Foreground ink prominence for a chrome control's glyphs and labels.
    public enum InkRole: Equatable, Sendable {
        case disabled
        case resting
        case active
    }

    /// Resolves a control's visual state from raw interaction flags. Disabled controls
    /// always resolve to `.disabled`, guaranteeing they never show a hover or pressed plate.
    public static func controlState(
        enabled: Bool,
        hovered: Bool,
        pressed: Bool,
        menuOpen: Bool = false
    ) -> ControlState {
        guard enabled else { return .disabled }
        if pressed { return .pressed }
        if menuOpen { return .menuOpen }
        if hovered { return .hovered }
        return .idle
    }

    /// Whether the control should display its rounded hover/active plate.
    public static func showsHoverPlate(for state: ControlState) -> Bool {
        switch state {
        case .disabled, .idle: false
        case .hovered, .pressed, .menuOpen: true
        }
    }

    /// Whether the hover plate should use the deeper pressed fill rather than the hover fill.
    public static func isPressedPlate(for state: ControlState) -> Bool {
        state == .pressed
    }

    /// Foreground ink role corresponding to `state`.
    public static func inkRole(for state: ControlState) -> InkRole {
        switch state {
        case .disabled: .disabled
        case .idle: .resting
        case .hovered, .pressed, .menuOpen: .active
        }
    }

    /// Whether the pointer should switch to the pointing-hand cursor over the control.
    /// Disabled controls keep the standard arrow cursor.
    public static func showsPointingHandCursor(enabled: Bool) -> Bool {
        enabled
    }

    /// Transition duration between two control states, respecting macOS's Reduce Motion
    /// accessibility preference.
    public static func transitionDuration(
        from previous: ControlState,
        to next: ControlState,
        reduceMotion: Bool
    ) -> Double {
        guard !reduceMotion, previous != next else { return 0 }
        return next == .pressed ? pressTransitionDuration : hoverTransitionDuration
    }
}
