import AuthenticationServices
import WebKit
import XCTest
@testable import Runway

final class PKCETests: XCTestCase {
    func testTheChallengeMatchesTheRFC7636Example() {
        XCTAssertEqual(PKCE.challenge(for: "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
                       "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
    }

    func testAVerifierIsLongEnoughAndUsesOnlyAllowedCharacters() throws {
        let v = try PKCE.random()
        XCTAssertTrue((43...128).contains(v.count))
        XCTAssertNil(v.rangeOfCharacter(from: CharacterSet(charactersIn: "+/=")))
        XCTAssertNotEqual(v, try PKCE.random())
    }

    func testFailsInsteadOfUsingZeroBytesWhenTheRandomSourceFails() {
        XCTAssertThrowsError(try PKCE.random { _, _ in errSecAllocate })
    }
}

final class ServerAddressTests: XCTestCase {
    func testAnAddressWithoutASchemeGetsHTTPS() throws {
        XCTAssertEqual(try ServerClient.normalize(" runway.example.com/ ").absoluteString, "https://runway.example.com")
    }

    func testAnHTTPAddressIsKeptForALocalServer() throws {
        XCTAssertEqual(try ServerClient.normalize("http://192.168.1.20:8080").absoluteString, "http://192.168.1.20:8080")
    }

    func testRefusesWhatIsNotAWebAddress() {
        for bad in ["", "   ", "ftp://example.com", "https://user:pw@example.com", "https://"] {
            XCTAssertThrowsError(try ServerClient.normalize(bad), bad)
        }
    }
}

@MainActor
final class SignInSessionTests: XCTestCase {
    func testTheSheetIsEphemeralSoIOSAsksNoConsent() {
        let session = SignIn.makeSession(url: URL(string: "https://runway.example.com/oauth/authorize")!) { _, _ in }
        XCTAssertTrue(session.prefersEphemeralWebBrowserSession)
    }
}

final class SignInReplyTests: XCTestCase {
    private let issuer = "https://runway.example.com"

    func testTakesTheCodeFromAMatchingReply() throws {
        let url = URL(string: "runway://auth?code=rwo_abc&state=s1&iss=\(issuer)")!
        XCTAssertEqual(try SignIn.code(from: url, state: "s1", issuer: issuer), "rwo_abc")
    }

    func testRefusesAReplyForAnotherSignIn() {
        let url = URL(string: "runway://auth?code=rwo_abc&state=other")!
        XCTAssertThrowsError(try SignIn.code(from: url, state: "s1", issuer: issuer))
    }

    func testRefusesAReplyFromAnotherServer() {
        let url = URL(string: "runway://auth?code=rwo_abc&state=s1&iss=https://evil.example")!
        XCTAssertThrowsError(try SignIn.code(from: url, state: "s1", issuer: issuer))
    }

    func testRefusesAReplyWithNoIssuer() {
        let url = URL(string: "runway://auth?code=rwo_abc&state=s1")!
        XCTAssertThrowsError(try SignIn.code(from: url, state: "s1", issuer: issuer))
    }

    func testReportsADeniedSignIn() {
        let url = URL(string: "runway://auth?error=access_denied&error_description=No&state=s1")!
        XCTAssertThrowsError(try SignIn.code(from: url, state: "s1", issuer: issuer))
    }
}

final class WebDataScopeTests: XCTestCase {
    func testMatchesTheServersOwnName() {
        XCTAssertTrue(WebDataScope.covers(recordName: "runway.example.com", host: "runway.example.com"))
    }

    func testMatchesTheParentDomainRecordOfAServerOnASubdomain() {
        XCTAssertTrue(WebDataScope.covers(recordName: "example.com", host: "runway.example.com"))
    }

    func testMatchesASubdomainRecordOfAServerOnTheParentDomain() {
        XCTAssertTrue(WebDataScope.covers(recordName: "app.example.com", host: "example.com"))
    }

    func testIgnoresOtherSitesEvenWithASimilarName() {
        XCTAssertFalse(WebDataScope.covers(recordName: "example.org", host: "runway.example.com"))
        XCTAssertFalse(WebDataScope.covers(recordName: "notexample.com", host: "example.com"))
        XCTAssertFalse(WebDataScope.covers(recordName: "", host: "example.com"))
    }
}

final class EndpointBindingTests: XCTestCase {
    private let server = URL(string: "https://runway.example.com")!

    private func endpoints(issuer: String = "https://runway.example.com",
                           authorize: String = "https://runway.example.com/oauth/authorize",
                           token: String = "https://runway.example.com/oauth/token",
                           revoke: String? = "https://runway.example.com/oauth/revoke") -> Endpoints {
        Endpoints(issuer: issuer, authorizationEndpoint: URL(string: authorize)!, tokenEndpoint: URL(string: token)!,
                  revocationEndpoint: revoke.flatMap { URL(string: $0) })
    }

    func testAcceptsMetadataOfTheEnteredServer() throws {
        try endpoints().validate(for: server)
        try endpoints(issuer: "https://Runway.Example.com/", revoke: nil).validate(for: server)
    }

    func testRefusesAnIssuerThatIsNotTheEnteredServer() {
        XCTAssertThrowsError(try endpoints(issuer: "https://other.example.com").validate(for: server))
        XCTAssertThrowsError(try endpoints(issuer: "http://runway.example.com").validate(for: server))
    }

    func testRefusesEndpointsOutsideTheIssuer() {
        XCTAssertThrowsError(try endpoints(authorize: "https://evil.example/oauth/authorize").validate(for: server))
        XCTAssertThrowsError(try endpoints(token: "https://evil.example/oauth/token").validate(for: server))
        XCTAssertThrowsError(try endpoints(revoke: "https://evil.example/oauth/revoke").validate(for: server))
    }
}

final class PendingRevocationTests: XCTestCase {
    func testKeepsEachTokenOnceAndSurvivesEncoding() throws {
        let one = PendingRevocation(server: "https://runway.example.com", refreshToken: "rwr_one")
        let two = PendingRevocation(server: "https://runway.example.com", refreshToken: "rwr_two")
        let list = PendingRevocation.adding(one, to: PendingRevocation.adding(two, to: [one]))
        XCTAssertEqual(list, [one, two])
        XCTAssertEqual(try JSONDecoder().decode([PendingRevocation].self, from: JSONEncoder().encode(list)), list)
    }
}

final class WebSessionClockTests: XCTestCase {
    private let now = Date(timeIntervalSince1970: 1_000_000)

    func testNeedsRenewalWhenNoSessionWasMinted() {
        XCTAssertTrue(WebSessionClock.needsRenewal(expiresAt: nil, now: now))
    }

    func testKeepsAFreshSession() {
        XCTAssertFalse(WebSessionClock.needsRenewal(expiresAt: now.addingTimeInterval(86_400), now: now))
    }

    func testRenewsWithinTheMarginAndAfterExpiry() {
        XCTAssertTrue(WebSessionClock.needsRenewal(expiresAt: now.addingTimeInterval(120), now: now))
        XCTAssertTrue(WebSessionClock.needsRenewal(expiresAt: now.addingTimeInterval(-10), now: now))
    }
}

final class PendingRevocationRemovalTests: XCTestCase {
    private let a = PendingRevocation(server: "https://a.example", refreshToken: "rwr_a")
    private let b = PendingRevocation(server: "https://b.example", refreshToken: "rwr_b")

    func testRemovingKeepsRecordsAddedSinceTheSnapshot() {
        let latest = PendingRevocation.adding(b, to: [a])
        XCTAssertEqual(PendingRevocation.removing(a, from: latest), [b])
    }

    func testRemovingARecordThatIsGoneChangesNothing() {
        XCTAssertEqual(PendingRevocation.removing(a, from: [b]), [b])
    }
}

final class SingleFlightTests: XCTestCase {
    private actor Counter {
        var count = 0
        func next() -> Int { count += 1; return count }
    }

    func testOverlappingCallersShareOneRun() async throws {
        let flight = SingleFlight<Int>()
        let counter = Counter()
        let work: @Sendable () async throws -> Int = {
            try await Task.sleep(nanoseconds: 200_000_000)
            return await counter.next()
        }
        async let first = flight.run(work)
        async let second = flight.run(work)
        let results = try await [first, second]
        let runs = await counter.count
        XCTAssertEqual(results, [1, 1])
        XCTAssertEqual(runs, 1)
    }

    func testALaterCallerStartsANewRun() async throws {
        let flight = SingleFlight<Int>()
        let counter = Counter()
        let first = try await flight.run { await counter.next() }
        let second = try await flight.run { await counter.next() }
        XCTAssertEqual([first, second], [1, 2])
    }
}

final class LocalNetworkRetryTests: XCTestCase {
    func testRetriesAConnectionRefusedWhileThePermissionIsPending() {
        XCTAssertTrue(ServerClient.shouldRetry(.notConnectedToInternet, attempt: 0))
        XCTAssertTrue(ServerClient.shouldRetry(.cannotConnectToHost, attempt: 1))
    }

    func testGivesUpAfterTwoRetries() {
        XCTAssertFalse(ServerClient.shouldRetry(.notConnectedToInternet, attempt: 2))
    }

    func testNeverRetriesAFailureThatMayHaveReachedTheServer() {
        XCTAssertFalse(ServerClient.shouldRetry(.timedOut, attempt: 0))
        XCTAssertFalse(ServerClient.shouldRetry(.networkConnectionLost, attempt: 0))
    }
}

final class ConnectFormTests: XCTestCase {
    func testStaysDisabledWhileWorkingOrEmpty() {
        XCTAssertFalse(ConnectView.canConnect(address: "https://x.example", working: true))
        XCTAssertFalse(ConnectView.canConnect(address: "  \n", working: false))
        XCTAssertTrue(ConnectView.canConnect(address: "https://x.example", working: false))
    }
}

final class UnauthorizedReportTests: XCTestCase {
    private func ended(_ body: Any = ["status": 401, "path": "/api/state"], scheme: String = "https", host: String = "runway.example.com",
                       port: Int = 0, server: URL? = URL(string: "https://runway.example.com"), main: Bool = true) -> Bool {
        UnauthorizedReport.isSessionEnded(body: body, scheme: scheme, host: host, port: port, server: server, isMainFrame: main)
    }

    func testAnApiCallAnswering401EndsTheSession() {
        XCTAssertTrue(ended())
        XCTAssertTrue(ended(["status": 401, "path": "/api/transactions"], host: "Runway.Example.com", port: 443))
    }

    func testOtherStatusesAndPathsAreIgnored() {
        XCTAssertFalse(ended(["status": 403, "path": "/api/state"]))
        XCTAssertFalse(ended(["status": 404, "path": "/api/state"]), "another refusal is the web app's own business")
        XCTAssertFalse(ended(["status": 401, "path": "/oauth/token"]))
        XCTAssertFalse(ended(["status": 401, "path": "/apix"]))
        XCTAssertFalse(ended(["status": 200, "path": "/api/state"]), "an ordinary answer ends nothing")
    }

    func testTheWebAppsOwnSignOutEndsTheSession() {
        XCTAssertTrue(ended(["status": 200, "path": "/auth/logout"]), "Sign out answers 200, not 401")
        XCTAssertTrue(ended(["status": 200, "path": "/auth/signed-out"]), "the page Sign out lands on without a provider sign-out page")
        XCTAssertFalse(ended(["status": 403, "path": "/auth/logout"]), "a refused sign-out did not sign out")
        XCTAssertFalse(ended(["status": 200, "path": "/auth/logout"], host: "other.example.com"))
        XCTAssertFalse(ended(["status": 200, "path": "/auth/login"]))
    }

    func testA401IsARefusalToRenewButSigningOutIsFinal() {
        func report(_ body: [String: Any]) -> WebSessionReport? {
            UnauthorizedReport.report(body: body, scheme: "https", host: "runway.example.com", port: 0,
                                      server: URL(string: "https://runway.example.com"), isMainFrame: true)
        }
        XCTAssertEqual(report(["status": 401, "path": "/api/sync/auto"]), .refused(pageStarted: nil))
        XCTAssertEqual(report(["status": 401, "path": "/api/sync/auto", "page": 1_700_000_000_500.0]),
                       .refused(pageStarted: Date(timeIntervalSince1970: 1_700_000_000.5)))
        XCTAssertEqual(report(["status": 200, "path": "/auth/logout"]), .signedOut)
        XCTAssertEqual(report(["status": 200, "path": "/auth/signed-out"]), .signedOut)
        XCTAssertNil(report(["status": 200, "path": "/api/state"]))
    }

    func testTheScriptReportsSignOutAnswersAndTheSignedOutPage() {
        XCTAssertTrue(UnauthorizedReport.script.contains(#"status >= 200 && status < 300 && path === "/auth/logout""#),
                      "only a successful sign-out is reported, not every 2xx")
        XCTAssertTrue(UnauthorizedReport.script.contains(#"status === 401 && (path === "/api" || path.indexOf("/api/") === 0)"#),
                      "an /api/ 401 is reported")
        XCTAssertTrue(UnauthorizedReport.script.contains(#"addEventListener("runway:signed-out", function (e) { e.preventDefault(); })"#),
                      "the web app's own sign-in redirect is cancelled; the shell decides")
        XCTAssertTrue(UnauthorizedReport.script.contains(#"location.pathname === "/auth/signed-out""#))
    }

    func testAReportFromAnotherOriginOrFrameIsIgnored() {
        XCTAssertFalse(ended(host: "other.example.com"))
        XCTAssertFalse(ended(scheme: "http"))
        XCTAssertFalse(ended(port: 8443))
        XCTAssertFalse(ended(main: false))
    }

    func testNothingEndsWhenNoServerIsConnected() {
        XCTAssertFalse(ended(server: nil))
    }

    func testAMalformedReportIsIgnored() {
        XCTAssertFalse(ended("401"))
        XCTAssertFalse(ended(["status": "401", "path": "/api/state"]))
        XCTAssertFalse(ended(["status": 401]))
    }
}

final class WebViewInsetTests: XCTestCase {
    // The shell lets the web view run under the status bar and home indicator (`Shell().ignoresSafeArea()`) and the web
    // page pads itself once with env(safe-area-inset-*). Capacitor's "always" would inset the scroll view by the safe
    // area as well, and the page would pad again: a band under the status bar and a doubled gap above the home indicator.
    func testTheWebViewIsNotInsetByTheSafeAreaBecauseThePagePadsItself() throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("capacitor.config.json")
        let config = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        let ios = try XCTUnwrap(config["ios"] as? [String: Any])
        XCTAssertEqual(ios["contentInset"] as? String, "never")
    }

    // A swipe from the screen edge goes back or forward through the pages, as in Safari.
    func testTheWebViewGoesBackAndForwardWithAnEdgeSwipe() {
        let webView = ShellViewController().webView(with: .zero, configuration: WKWebViewConfiguration())
        XCTAssertTrue(webView.allowsBackForwardNavigationGestures)
    }
}
