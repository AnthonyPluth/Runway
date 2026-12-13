import Foundation

/// The launch runs once at a time, and only while the app is active and the phone has been unlocked since it started (the
/// Keychain items are readable only after the first unlock). The first render and the scene becoming active both ask for it;
/// the second ask is refused while the first runs. `end()` lets a launch that failed be started again.
final class LaunchGate {
    private let lock = NSLock()
    private var running = false

    func begin(active: Bool, protectedDataAvailable: Bool) -> Bool {
        guard active, protectedDataAvailable else { return false }
        lock.lock()
        defer { lock.unlock() }
        if running { return false }
        running = true
        return true
    }

    func end() {
        lock.lock()
        running = false
        lock.unlock()
    }
}

enum LaunchDecision: Equatable {
    case launch
    case connect
    case failed(String)

    static let unreadable = "Runway can’t read your saved sign-in right now. Try again, or unlock your phone and reopen the app."

    /// What a launch does for what the Keychain says. Only a Keychain that was read and holds no sign-in sends the person to
    /// the connect screen; one that cannot be read shows the failure screen, whose Try again reads it again, and forgets nothing.
    static func of(_ standing: ServerSession.Standing) -> LaunchDecision {
        switch standing {
        case .connected: return .launch
        case .notConnected: return .connect
        case .unknown: return .failed(unreadable)
        }
    }
}
