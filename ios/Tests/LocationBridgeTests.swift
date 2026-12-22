import CoreLocation
import Network
import WebKit
import XCTest
@testable import Runway

/// The phone's location, faked. The location is a made-up spot in the sea.
@MainActor
private final class FakeLocation: LocationSource {
    var authorization: CLAuthorizationStatus
    var onAuthorization: (() -> Void)?
    var onFix: ((LocationFix) -> Void)?
    var servicesOn = true
    /// Sent when a location is asked for.
    var fixes: [LocationFix] = []
    private(set) var prompts = 0
    private(set) var starts = 0
    private(set) var stops = 0

    init(_ authorization: CLAuthorizationStatus) { self.authorization = authorization }

    func servicesEnabled() async -> Bool { servicesOn }
    func askPermission() { prompts += 1 }
    func start() {
        starts += 1
        for fix in fixes { onFix?(fix) }
    }
    func stop() { stops += 1 }

    /// The person answers iOS's prompt (or changes it in Settings).
    func decide(_ authorization: CLAuthorizationStatus) {
        self.authorization = authorization
        onAuthorization?()
    }
}

/// What Runway sends with its page while the store lookup is on, and while it is off (`permissions_policy` in handler.py).
private let allowing = "camera=(), microphone=(), geolocation=(self), payment=(), usb=()"
private let refusing = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

private extension PageLocation {
    /// The page showing was sent with this `Permissions-Policy`.
    static func served(with policy: String?) -> PageLocation {
        let page = PageLocation()
        page.show(policy)
        return page
    }

    func show(_ policy: String?) {
        started()
        answered(policy)
        committed()
    }
}

/// A reply of the bridge, as the web app would read it.
private struct Reply: Sendable {
    let state: String?
    let error: String?
    let fix: LocationFix?
    let keys: [String]
}

@MainActor
final class LocationBridgeTests: XCTestCase {
    private let here = LocationFix(latitude: 0.0123, longitude: 0.0456, accuracy: 12)

    private func ask(_ bridge: LocationBridge, _ op: String) async throws -> Reply {
        let answered = try await bridge.answer(["op": op])
        let reply = try XCTUnwrap(answered as? [String: Any])
        var fix: LocationFix?
        if let latitude = reply["latitude"] as? Double, let longitude = reply["longitude"] as? Double, let accuracy = reply["accuracy"] as? Double {
            fix = LocationFix(latitude: latitude, longitude: longitude, accuracy: accuracy)
        }
        return Reply(state: reply["state"] as? String, error: reply["error"] as? String, fix: fix, keys: reply.keys.sorted())
    }

    private func until(_ condition: @MainActor () -> Bool) async {
        for _ in 0..<200 {
            if condition() { return }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        XCTFail("It never happened.")
    }

    func testStatusSaysWhatIsAllowedAndNeverPrompts() async throws {
        let cases: [(CLAuthorizationStatus, String)] = [(.authorizedWhenInUse, "granted"), (.authorizedAlways, "granted"),
                                                        (.notDetermined, "prompt"), (.denied, "denied"), (.restricted, "denied")]
        for (authorization, state) in cases {
            let phone = FakeLocation(authorization)
            let reply = try await ask(LocationBridge(source: phone, page: .served(with: allowing)), "status")
            XCTAssertEqual(reply.state, state)
            XCTAssertEqual(reply.keys, ["state"])
            XCTAssertEqual(phone.prompts, 0)
            XCTAssertEqual(phone.starts, 0)
        }
    }

    func testAPageServedWithTheLookupOffGetsNoLocationAndNoPrompt() async throws {
        for authorization: CLAuthorizationStatus in [.notDetermined, .authorizedWhenInUse] {
            let phone = FakeLocation(authorization)
            phone.fixes = [here]
            let page = PageLocation.served(with: refusing)
            let bridge = LocationBridge(source: phone, page: page)
            let status = try await ask(bridge, "status")
            XCTAssertEqual(status.state, "denied")
            let located = try await ask(bridge, "locate")
            XCTAssertEqual(located.error, "denied")
            XCTAssertNil(located.fix)
            XCTAssertEqual(phone.prompts, 0)
            XCTAssertEqual(phone.starts, 0)
        }
    }

    func testTheLocationFollowsThePageShowing() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        phone.fixes = [here]
        let page = PageLocation()
        let bridge = LocationBridge(source: phone, page: page)
        let before = try await ask(bridge, "locate")   // no page has loaded
        XCTAssertEqual(before.error, "denied")
        page.show(allowing)
        let on = try await ask(bridge, "locate")
        XCTAssertEqual(on.fix, here)
        page.show(refusing)
        let off = try await ask(bridge, "locate")
        XCTAssertEqual(off.error, "denied")
        XCTAssertEqual(phone.starts, 1)
    }

    func testAPageReplacedWhileThePromptIsUpGetsNoLocation() async throws {
        let phone = FakeLocation(.notDetermined)
        phone.fixes = [here]
        let page = PageLocation.served(with: allowing)
        let bridge = LocationBridge(source: phone, page: page)
        let locating = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { phone.prompts == 1 }
        page.show(refusing)
        phone.decide(.authorizedWhenInUse)
        let reply = try await locating.value
        XCTAssertEqual(reply.error, "denied")
        XCTAssertEqual(phone.starts, 0)
    }

    func testLocationServicesOffIsDeniedAndNeverPrompts() async throws {
        let phone = FakeLocation(.notDetermined)
        phone.servicesOn = false
        let bridge = LocationBridge(source: phone, page: .served(with: allowing))
        let status = try await ask(bridge, "status")
        XCTAssertEqual(status.state, "denied")
        let located = try await ask(bridge, "locate")
        XCTAssertEqual(located.error, "denied")
        XCTAssertEqual(phone.prompts, 0)
        XCTAssertEqual(phone.starts, 0)
    }

    func testAllowedAlreadyItAnswersWithOneLocationAndStops() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        phone.fixes = [here, LocationFix(latitude: 1, longitude: 1, accuracy: 5)]
        let bridge = LocationBridge(source: phone, page: .served(with: allowing))
        let found = try await ask(bridge, "locate")
        XCTAssertEqual(found.fix, here)
        XCTAssertEqual(phone.prompts, 0)
        XCTAssertEqual(phone.starts, 1)
        XCTAssertEqual(phone.stops, 1)
        let again = try await ask(bridge, "locate")   // asked again, it looks again
        XCTAssertEqual(again.fix, here)
        XCTAssertEqual(phone.starts, 2)
        XCTAssertEqual(phone.stops, 2)
    }

    func testNotAskedYetItPromptsThenLooksWithoutCountingThePrompt() async throws {
        let phone = FakeLocation(.notDetermined)
        phone.fixes = [here]
        let bridge = LocationBridge(source: phone, page: .served(with: allowing), limit: 0.1)
        let locating = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { phone.prompts == 1 }
        phone.decide(.notDetermined)   // Core Location also calls this before the person has answered
        try await Task.sleep(nanoseconds: 300_000_000)   // longer at the prompt than a location may take
        XCTAssertEqual(phone.starts, 0)
        phone.decide(.authorizedWhenInUse)
        let found = try await locating.value
        XCTAssertEqual(found.fix, here)
        XCTAssertEqual(phone.prompts, 1)
    }

    func testRefusedAtThePromptOrBeforeItIsDenied() async throws {
        let asked = FakeLocation(.notDetermined)
        let bridge = LocationBridge(source: asked, page: .served(with: allowing))
        let locating = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { asked.prompts == 1 }
        asked.decide(.denied)
        let refused = try await locating.value
        XCTAssertEqual(refused.error, "denied")
        XCTAssertEqual(asked.starts, 0)

        let before = FakeLocation(.denied)
        let reply = try await ask(LocationBridge(source: before, page: .served(with: allowing)), "locate")
        XCTAssertEqual(reply.error, "denied")
        XCTAssertEqual(before.prompts, 0)
        XCTAssertEqual(before.starts, 0)
    }

    func testRefusedWhileItLooksIsDenied() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        let bridge = LocationBridge(source: phone, page: .served(with: allowing))
        let locating = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { phone.starts == 1 }
        phone.decide(.denied)
        let reply = try await locating.value
        XCTAssertEqual(reply.error, "denied")
        XCTAssertEqual(phone.stops, 1)
    }

    func testWithNoLocationInTimeItIsUnavailable() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        let bridge = LocationBridge(source: phone, page: .served(with: allowing), limit: 0.05)
        let reply = try await ask(bridge, "locate")
        XCTAssertEqual(reply.error, "unavailable")
        XCTAssertEqual(reply.keys, ["error"])
        XCTAssertEqual(phone.stops, 1)
        phone.onFix?(here)   // too late: nobody is told, and the next request doesn't get it
        let again = try await ask(bridge, "locate")
        XCTAssertEqual(again.error, "unavailable")
        XCTAssertEqual(LocationBridge.limit, 5)
    }

    func testWithOnlyRoughLocationsItAnswersTheBestOnceTheTimeIsUp() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        phone.fixes = [LocationFix(latitude: 0, longitude: 0, accuracy: 900), LocationFix(latitude: 0.0123, longitude: 0.0456, accuracy: 80),
                       LocationFix(latitude: 0, longitude: 0, accuracy: 400)]
        let reply = try await ask(LocationBridge(source: phone, page: .served(with: allowing), limit: 0.05), "locate")
        XCTAssertEqual(reply.fix, LocationFix(latitude: 0.0123, longitude: 0.0456, accuracy: 80))
    }

    func testCallsThatOverlapShareOneRequest() async throws {
        let phone = FakeLocation(.notDetermined)
        phone.fixes = [here]
        let bridge = LocationBridge(source: phone, page: .served(with: allowing))
        let first = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { phone.prompts == 1 }
        let second = Task { @MainActor in try await self.ask(bridge, "locate") }
        let status = try await ask(bridge, "status")   // still answered while the prompt is up
        XCTAssertEqual(status.state, "prompt")
        phone.decide(.authorizedWhenInUse)
        let firstFound = try await first.value
        XCTAssertEqual(firstFound.fix, here)
        let secondFound = try await second.value
        XCTAssertEqual(secondFound.fix, here)
        XCTAssertEqual(phone.prompts, 1)
        XCTAssertEqual(phone.starts, 1)
    }

    func testAnythingElseIsRefused() async {
        let phone = FakeLocation(.authorizedWhenInUse)
        let bridge = LocationBridge(source: phone, page: .served(with: allowing))
        let bodies: [Any] = [["op": "watch"], ["latitude": 1], "locate", ["op": 1]]
        for body in bodies {
            do {
                _ = try await bridge.answer(body)
                XCTFail("answered \(body)")
            } catch {}
        }
        XCTAssertEqual(phone.starts, 0)
    }

    func testOnlyAFreshLocationWithAnAccuracyCounts() {
        let now = Date(timeIntervalSince1970: 1_000_000)
        func location(_ accuracy: Double, age: TimeInterval) -> CLLocation {
            CLLocation(coordinate: CLLocationCoordinate2D(latitude: 0.0123, longitude: 0.0456), altitude: 0, horizontalAccuracy: accuracy,
                       verticalAccuracy: -1, timestamp: now.addingTimeInterval(-age))
        }
        XCTAssertEqual(PhoneLocation.fix([location(12, age: 1)], now: now), here)
        XCTAssertNil(PhoneLocation.fix([location(12, age: 60)], now: now))
        XCTAssertNil(PhoneLocation.fix([location(-1, age: 1)], now: now))
        XCTAssertNil(PhoneLocation.fix([], now: now))
    }

    /// Without it iOS shows no prompt and gives no answer, and the page waits for a location that never comes.
    func testTheAppSaysWhyItAsksForTheLocation() throws {
        let info = try XCTUnwrap(Bundle(for: ShellViewController.self).infoDictionary)
        XCTAssertEqual(info["NSLocationWhenInUseUsageDescription"] as? String,
                       "Which card? uses your location to find the store you’re in. It goes to Apple Maps, never to your Runway server.")
        XCTAssertNil(info["NSLocationAlwaysAndWhenInUseUsageDescription"])
        XCTAssertNil(info["UIBackgroundModes"])
    }
}

/// A web server on this machine: `/on`, `/off` and any other path answer with a page, sent with the `Permissions-Policy` of the
/// store lookup on, off, or none. Real HTTP, as Runway's pages come: for a scheme of the app's own (`WKURLSchemeHandler`) WebKit
/// hands the delegate a response without its headers.
private final class Pages {
    private let listener: NWListener

    init() throws {
        let loopback = NWParameters.tcp
        loopback.requiredInterfaceType = .loopback   // nobody else on the network can reach it
        listener = try NWListener(using: loopback, on: .any)
        listener.newConnectionHandler = { connection in
            connection.start(queue: .global())
            connection.receive(minimumIncompleteLength: 1, maximumLength: 65_536) { data, _, _, _ in
                guard let data, let request = String(data: data, encoding: .utf8) else { connection.cancel(); return }
                let body = "<!doctype html><title>x</title>"
                var head = ["HTTP/1.1 200 OK", "Content-Type: text/html; charset=utf-8", "Content-Length: \(body.utf8.count)",
                            "Cache-Control: no-store", "Connection: close"]
                if request.hasPrefix("GET /on ") { head.append("Permissions-Policy: \(allowing)") }
                if request.hasPrefix("GET /off ") { head.append("Permissions-Policy: \(refusing)") }
                let reply = head.joined(separator: "\r\n") + "\r\n\r\n" + body
                connection.send(content: Data(reply.utf8), completion: .contentProcessed { _ in connection.cancel() })
            }
        }
        listener.start(queue: .global())
    }

    /// Where it listens, once it does.
    func address() async throws -> String {
        for _ in 0..<500 {
            if case .ready = listener.state, let port = listener.port { return "http://localhost:\(port.rawValue)" }
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        throw URLError(.cannotConnectToHost)
    }

    func stop() { listener.cancel() }
}

/// Stands in for Capacitor's delegate.
@MainActor
private final class OwnDelegate: NSObject, WKNavigationDelegate {
    private(set) var started = 0
    private(set) var finished = 0
    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) { started += 1 }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { finished += 1 }
}

/// Stands in for a delegate of Capacitor's that also decides about responses.
@MainActor
private final class DecidingDelegate: NSObject, WKNavigationDelegate {
    var decision = WKNavigationResponsePolicy.allow
    private(set) var asked = 0
    private(set) var finished = 0
    private(set) var failed = 0
    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse) async -> WKNavigationResponsePolicy {
        asked += 1
        return decision
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { finished += 1 }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { failed += 1 }
}

@MainActor
final class PageLocationTests: XCTestCase {
    func testOnlyAPolicyThatGivesThePageTheLocationAllowsIt() {
        XCTAssertTrue(PageLocation.allows(allowing))
        XCTAssertTrue(PageLocation.allows("geolocation=(self)"))
        for policy in [nil, "", refusing, "camera=(self)", "geolocation", "geolocation=*", "geolocation=(self \"https://other.example.com\")",
                       "geolocation=(self), geolocation=()", "x-geolocation=(self)"] {
            XCTAssertFalse(PageLocation.allows(policy), policy ?? "none")
        }
    }

    func testANewPageStartsOverAndTheOldOneKeepsItsAnswerUntilThen() {
        let page = PageLocation()
        XCTAssertFalse(page.allowed)
        page.started()
        page.answered(allowing)
        XCTAssertFalse(page.allowed)   // still the old page
        page.committed()
        XCTAssertTrue(page.allowed)
        page.started()
        page.committed()   // shown again without an answer from the server
        XCTAssertFalse(page.allowed)
        page.started()
        page.answered(allowing)   // this one never replaced the page
        page.started()
        page.committed()
        XCTAssertFalse(page.allowed)
    }

    /// Loads a page and waits until `done`.
    private func load(_ address: String, in webView: WKWebView, until done: @MainActor () -> Bool) async throws {
        webView.load(URLRequest(url: try XCTUnwrap(URL(string: address))))
        for _ in 0..<1500 where !done() { try await Task.sleep(nanoseconds: 10_000_000) }
        let loaded = done()
        XCTAssertTrue(loaded, "\(address) didn't load")
    }

    func testTheWebViewsPagesAreReadAndCapacitorStillHearsOfThem() async throws {
        let pages = try Pages()
        defer { pages.stop() }
        let address = try await pages.address()
        let page = PageLocation()
        let own = OwnDelegate()
        let navigation = PageNavigation(page: page, passingOnTo: own)
        let webView = WKWebView(frame: CGRect(x: 0, y: 0, width: 100, height: 100))
        webView.navigationDelegate = navigation
        for (index, (path, allowed)) in [("on", true), ("off", false), ("on", true), ("none", false)].enumerated() {
            try await load("\(address)/\(path)", in: webView) { own.finished > index }
            XCTAssertEqual(own.finished, index + 1)
            XCTAssertEqual(own.started, index + 1)
            XCTAssertEqual(page.allowed, allowed, path)
        }
    }

    func testCapacitorStillDecidesAboutAResponseWhenItHasASay() async throws {
        let pages = try Pages()
        defer { pages.stop() }
        let address = try await pages.address()
        let page = PageLocation()
        let own = DecidingDelegate()
        let navigation = PageNavigation(page: page, passingOnTo: own)
        let webView = WKWebView(frame: CGRect(x: 0, y: 0, width: 100, height: 100))
        webView.navigationDelegate = navigation
        try await load("\(address)/on", in: webView) { own.finished == 1 }
        XCTAssertEqual(own.asked, 1)
        XCTAssertTrue(page.allowed)
        try await load("\(address)/off", in: webView) { own.finished == 2 }
        XCTAssertEqual(own.asked, 2)
        XCTAssertFalse(page.allowed)
        own.decision = .cancel
        try await load("\(address)/on", in: webView) { own.failed == 1 }
        XCTAssertEqual(own.asked, 3)
        XCTAssertEqual(own.finished, 2)
        XCTAssertFalse(page.allowed)   // refused, so the page showing is still the old one
    }

    func testTheShellReadsItsPagesBeforeTheFirstOneLoads() throws {
        ShellViewController.serverURL = URL(string: "https://runway.example.com")
        defer { ShellViewController.serverURL = nil }
        let shell = ShellViewController()
        shell.loadView()   // makes the web view; its first page loads in viewDidLoad
        let webView = try XCTUnwrap(shell.webView)
        XCTAssertTrue(webView.navigationDelegate is PageNavigation)
        XCTAssertFalse(shell.pageLocation.allowed)
    }
}
