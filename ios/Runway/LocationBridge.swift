import CoreLocation
import WebKit

/// One location, as the web app gets it: degrees, and how far off it may be in metres.
struct LocationFix: Equatable, Sendable {
    let latitude: Double
    let longitude: Double
    let accuracy: Double
}

/// What `locate` answers.
enum LocationAnswer: Equatable, Sendable {
    case found(LocationFix)
    case denied
    case unavailable

    var json: [String: Any] {
        switch self {
        case .found(let fix): return ["latitude": fix.latitude, "longitude": fix.longitude, "accuracy": fix.accuracy]
        case .denied: return ["error": "denied"]
        case .unavailable: return ["error": "unavailable"]
        }
    }
}

/// The phone's location, as `LocationBridge` uses it (`PhoneLocation`; a fake in the tests).
@MainActor
protocol LocationSource: AnyObject {
    var authorization: CLAuthorizationStatus { get }
    /// Called when `authorization` may have changed.
    var onAuthorization: (() -> Void)? { get set }
    /// Called with each location found between `start` and `stop`.
    var onFix: ((LocationFix) -> Void)? { get set }
    /// Whether Location Services is on for the phone as a whole.
    func servicesEnabled() async -> Bool
    /// Shows iOS's prompt (When In Use), when the person hasn't answered it yet.
    func askPermission()
    func start()
    func stop()
}

/// The `runwayLocation` bridge: Which card?'s store lookup asks for the location once, to find the store the person is in.
/// WebKit's own geolocation would put a prompt for the site on top of iOS's. Registered through `OriginBoundBridge`, so it
/// answers only the main frame of the person's own Runway while it is the signed-in one.
///
/// `status` answers `{"state": "granted" | "prompt" | "denied"}` and never shows a prompt. `locate` shows iOS's prompt if
/// the person hasn't answered it, then answers `{"latitude", "longitude", "accuracy"}` or `{"error": "denied" |
/// "unavailable"}`. On a page the server didn't allow the location (`PageLocation`: the store lookup is off), both answer denied
/// and iOS is never asked. Nothing about a location is logged or kept.
@MainActor
final class LocationBridge: WebBridge {
    /// How long a location may take once it is allowed. The time iOS's prompt is up doesn't count (the page has a limit for that).
    nonisolated static let limit: TimeInterval = 5
    /// A location this good, in metres, is answered at once: the web app tells one store from the next with it (`CLEAR_ACCURACY_M`
    /// in storeLookup.ts). While they are rougher, iOS gets the rest of the limit to find a better one.
    nonisolated static let goodAccuracy: Double = 50

    let name = "runwayLocation"
    private let source: LocationSource
    private let page: PageLocation
    private let limit: TimeInterval
    private var request: Task<LocationAnswer, Never>?
    private var deciding: CheckedContinuation<Void, Never>?
    private var finding: CheckedContinuation<LocationAnswer, Never>?
    private var timer: Task<Void, Never>?
    private var best: LocationFix?

    init(source: LocationSource, page: PageLocation, limit: TimeInterval = LocationBridge.limit) {
        self.source = source
        self.page = page
        self.limit = limit
        source.onAuthorization = { [weak self] in self?.authorizationChanged() }
        source.onFix = { [weak self] fix in self?.received(fix) }
    }

    func answer(_ body: Any) async throws -> Any? {
        guard let message = body as? [String: Any], let op = message["op"] as? String else { throw EngineRefusal("Not a request.") }
        switch op {
        case "status":
            return ["state": await state()]
        case "locate":
            guard page.allowed else { return LocationAnswer.denied.json }
            return await locate().json
        default:
            throw EngineRefusal("Not a request.")
        }
    }

    private var allowed: Bool { source.authorization == .authorizedWhenInUse || source.authorization == .authorizedAlways }

    private func state() async -> String {
        guard page.allowed, await source.servicesEnabled() else { return "denied" }
        if source.authorization == .notDetermined { return "prompt" }
        return allowed ? "granted" : "denied"
    }

    /// Calls that overlap share one request: one prompt, one location.
    private func locate() async -> LocationAnswer {
        if let request { return await request.value }
        let task = Task { @MainActor in
            let answer = await self.find()
            self.request = nil
            return answer
        }
        request = task
        return await task.value
    }

    private func find() async -> LocationAnswer {
        guard await source.servicesEnabled() else { return .denied }
        if source.authorization == .notDetermined {
            await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
                deciding = continuation
                source.askPermission()
            }
        }
        guard allowed, page.allowed else { return .denied }   // the page may have changed while the prompt was up
        return await withCheckedContinuation { (continuation: CheckedContinuation<LocationAnswer, Never>) in
            finding = continuation
            timer = Task { @MainActor in
                try? await Task.sleep(nanoseconds: UInt64(self.limit * 1_000_000_000))
                guard !Task.isCancelled else { return }
                self.finish(self.best.map { LocationAnswer.found($0) } ?? .unavailable)
            }
            source.start()
        }
    }

    private func authorizationChanged() {
        guard source.authorization != .notDetermined else { return }   // also called before the person has answered
        if let deciding {
            self.deciding = nil
            deciding.resume()
        } else if !allowed {
            finish(.denied)
        }
    }

    private func received(_ fix: LocationFix) {
        guard finding != nil else { return }
        if fix.accuracy <= Self.goodAccuracy { finish(.found(fix)); return }
        if let best, best.accuracy <= fix.accuracy { return }
        best = fix
    }

    private func finish(_ answer: LocationAnswer) {
        guard let finding else { return }
        self.finding = nil
        timer?.cancel()
        timer = nil
        best = nil
        source.stop()
        finding.resume(returning: answer)
    }
}

/// The phone's own location (Core Location), only while it is asked for: no background location and no Always permission.
@MainActor
final class PhoneLocation: NSObject, LocationSource, CLLocationManagerDelegate {
    /// A location found longer ago than this is one iOS had kept, from before the person asked.
    nonisolated static let freshness: TimeInterval = 5

    var onAuthorization: (() -> Void)?
    var onFix: ((LocationFix) -> Void)?
    private let manager = CLLocationManager()

    override init() {
        super.init()
        manager.desiredAccuracy = kCLLocationAccuracyBest
        manager.delegate = self
    }

    var authorization: CLAuthorizationStatus { manager.authorizationStatus }

    /// Asked off the main thread: it can wait on the system, and Core Location warns about it there.
    func servicesEnabled() async -> Bool {
        await Task.detached { CLLocationManager.locationServicesEnabled() }.value
    }

    func askPermission() { manager.requestWhenInUseAuthorization() }

    /// Updates until `stop`, not `requestLocation()`: that one waits for its best accuracy, which can take longer than the
    /// bridge's limit, and gives nothing before then.
    func start() { manager.startUpdatingLocation() }
    func stop() { manager.stopUpdatingLocation() }

    /// The newest location that can be used, or nil: a negative accuracy means it isn't one.
    nonisolated static func fix(_ locations: [CLLocation], now: Date = Date()) -> LocationFix? {
        guard let last = locations.last, last.horizontalAccuracy >= 0, now.timeIntervalSince(last.timestamp) <= freshness else { return nil }
        return LocationFix(latitude: last.coordinate.latitude, longitude: last.coordinate.longitude, accuracy: last.horizontalAccuracy)
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        Task { @MainActor in self.onAuthorization?() }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let fix = Self.fix(locations) else { return }
        Task { @MainActor in self.onFix?(fix) }
    }

    /// Core Location goes on looking after most errors, so the bridge's limit ends it; a refusal comes as an authorization change.
    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {}
}
