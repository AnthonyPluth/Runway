import CoreLocation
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
            let reply = try await ask(LocationBridge(source: phone), "status")
            XCTAssertEqual(reply.state, state)
            XCTAssertEqual(reply.keys, ["state"])
            XCTAssertEqual(phone.prompts, 0)
            XCTAssertEqual(phone.starts, 0)
        }
    }

    func testLocationServicesOffIsDeniedAndNeverPrompts() async throws {
        let phone = FakeLocation(.notDetermined)
        phone.servicesOn = false
        let bridge = LocationBridge(source: phone)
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
        let bridge = LocationBridge(source: phone)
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
        let bridge = LocationBridge(source: phone, limit: 0.1)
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
        let bridge = LocationBridge(source: asked)
        let locating = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { asked.prompts == 1 }
        asked.decide(.denied)
        let refused = try await locating.value
        XCTAssertEqual(refused.error, "denied")
        XCTAssertEqual(asked.starts, 0)

        let before = FakeLocation(.denied)
        let reply = try await ask(LocationBridge(source: before), "locate")
        XCTAssertEqual(reply.error, "denied")
        XCTAssertEqual(before.prompts, 0)
        XCTAssertEqual(before.starts, 0)
    }

    func testRefusedWhileItLooksIsDenied() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        let bridge = LocationBridge(source: phone)
        let locating = Task { @MainActor in try await self.ask(bridge, "locate") }
        await until { phone.starts == 1 }
        phone.decide(.denied)
        let reply = try await locating.value
        XCTAssertEqual(reply.error, "denied")
        XCTAssertEqual(phone.stops, 1)
    }

    func testWithNoLocationInTimeItIsUnavailable() async throws {
        let phone = FakeLocation(.authorizedWhenInUse)
        let bridge = LocationBridge(source: phone, limit: 0.05)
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
        let reply = try await ask(LocationBridge(source: phone, limit: 0.05), "locate")
        XCTAssertEqual(reply.fix, LocationFix(latitude: 0.0123, longitude: 0.0456, accuracy: 80))
    }

    func testCallsThatOverlapShareOneRequest() async throws {
        let phone = FakeLocation(.notDetermined)
        phone.fixes = [here]
        let bridge = LocationBridge(source: phone)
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
        let bridge = LocationBridge(source: phone)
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
