import XCTest
@testable import Runway

private final class SwitchableKeychain: KeychainReading, @unchecked Sendable {
    var available = false
    let items: [String: Data]

    init(items: [String: Data]) {
        self.items = items
    }

    func read(_ key: String) -> KeychainRead {
        guard available else { return .unavailable }
        if let data = items[key] { return .found(data) }
        return .missing
    }
}

private final class Recorder: @unchecked Sendable {
    private let lock = NSLock()
    private var items: [String] = []

    func add(_ item: String) {
        lock.lock()
        items.append(item)
        lock.unlock()
    }

    var all: [String] {
        lock.lock()
        defer { lock.unlock() }
        return items
    }
}

private final class FakeServerAPI: ServerAPI, @unchecked Sendable {
    static let sample = WebCookie(name: "runway_session", value: "session-value", maxAge: 3600, secure: true)

    let cookieRequests = Recorder()
    let refreshRequests = Recorder()
    let revoked = Recorder()
    var cookie: @Sendable (String) async throws -> WebCookie = { _ in FakeServerAPI.sample }
    var refreshFailure: Error?
    var refreshDelay: UInt64 = 0

    func endpoints(_ server: URL) async throws -> Endpoints {
        let base = server.absoluteString
        return Endpoints(issuer: base, authorizationEndpoint: URL(string: base + "/oauth/authorize")!,
                         tokenEndpoint: URL(string: base + "/oauth/token")!, revocationEndpoint: URL(string: base + "/oauth/revoke")!)
    }

    func refresh(_ refreshToken: String, endpoints: Endpoints) async throws -> Tokens {
        refreshRequests.add(refreshToken)
        if refreshDelay > 0 { try? await Task.sleep(nanoseconds: refreshDelay) }
        if let refreshFailure { throw refreshFailure }
        return Tokens(accessToken: "rwa_renewed", refreshToken: "rwr_renewed", expiresAt: Date().addingTimeInterval(3600))
    }

    func webCookie(_ server: URL, accessToken: String) async throws -> WebCookie {
        cookieRequests.add(accessToken)
        return try await cookie(accessToken)
    }

    func revoke(_ refreshToken: String, endpoints: Endpoints) async -> Bool {
        revoked.add(refreshToken)
        return true
    }
}

final class LockedKeychainTests: XCTestCase {
    private let home = URL(string: "https://runway.example.com")!

    func testAKeychainThatCannotBeReadAtInitIsNotKeptAsNoServer() async throws {
        let tokens = Tokens(accessToken: "rwa_held", refreshToken: "rwr_held", expiresAt: Date().addingTimeInterval(3600))
        let keychain = SwitchableKeychain(items: ["server": Data(home.absoluteString.utf8), "tokens": try JSONEncoder().encode(tokens)])
        let session = ServerSession(keychain: keychain)
        let before = await session.standing()
        XCTAssertEqual(before, .unknown)
        let none = await session.server
        XCTAssertNil(none)
        keychain.available = true
        let after = await session.standing()
        XCTAssertEqual(after, .connected)
        let found = await session.server
        XCTAssertEqual(found, home)
    }

    func testOnlyAReadableKeychainWithNothingInItIsNotConnected() async {
        let keychain = SwitchableKeychain(items: [:])
        let session = ServerSession(keychain: keychain)
        let locked = await session.standing()
        XCTAssertEqual(locked, .unknown)
        keychain.available = true
        let readable = await session.standing()
        XCTAssertEqual(readable, .notConnected)
    }

    func testAServerWithNoSignInOfItsOwnIsConnectedWithoutTokens() async {
        let keychain = SwitchableKeychain(items: ["server": Data(home.absoluteString.utf8), "open": Data("1".utf8)])
        keychain.available = true
        let session = ServerSession(keychain: keychain)
        let standing = await session.standing()
        XCTAssertEqual(standing, .connected)
        let ready = try? await session.prepareWebView()
        XCTAssertEqual(ready, home, "an open server needs no cookie")
    }
}

final class LaunchGateTests: XCTestCase {
    func testALaunchStartsOnlyWhileActiveAndUnlockedAndOnlyOnce() {
        let gate = LaunchGate()
        XCTAssertFalse(gate.begin(active: false, protectedDataAvailable: true))
        XCTAssertFalse(gate.begin(active: true, protectedDataAvailable: false))
        XCTAssertTrue(gate.begin(active: true, protectedDataAvailable: true))
        XCTAssertFalse(gate.begin(active: true, protectedDataAvailable: true))
        gate.end()
        XCTAssertTrue(gate.begin(active: true, protectedDataAvailable: true))
    }

    func testTheLaunchDecisionSendsToConnectOnlyForAKeychainThatWasReadAndIsEmpty() {
        XCTAssertEqual(LaunchDecision.of(.connected), .launch)
        XCTAssertEqual(LaunchDecision.of(.notConnected), .connect)
        XCTAssertEqual(LaunchDecision.of(.unknown), .failed(LaunchDecision.unreadable))
        XCTAssertFalse(LaunchDecision.unreadable.isEmpty)
    }
}

final class WebLaunchTests: XCTestCase {
    private var api: FakeServerAPI!
    private var installed: Recorder!
    private var cleared: Recorder!
    private var sessions: [ServerSession] = []
    private let home = URL(string: "https://runway.example.com")!

    override func setUp() {
        super.setUp()
        api = FakeServerAPI()
        installed = Recorder()
        cleared = Recorder()
        sessions = []
    }

    override func tearDown() {
        let finishing = sessions
        let done = expectation(description: "pending revocations settled")
        Task {
            for session in finishing { await session.retryPendingRevocations() }
            done.fulfill()
        }
        wait(for: [done], timeout: 10)
        super.tearDown()
    }

    private func makeSession(tokens: Tokens? = nil) -> ServerSession {
        let held: Tokens? = tokens ?? Tokens(accessToken: "rwa_held", refreshToken: "rwr_held", expiresAt: Date().addingTimeInterval(3600))
        let installed = installed!
        let cleared = cleared!
        let session = ServerSession(
            api: api, restoring: (home, held),
            installCookie: { cookie, _ in installed.add(cookie.value) },
            clearWebData: { host in cleared.add(host ?? "") })
        sessions.append(session)
        return session
    }

    private var expired: Tokens {
        Tokens(accessToken: "rwa_old", refreshToken: "rwr_old", expiresAt: Date().addingTimeInterval(-60))
    }

    func testAnAnsweringServerOpensWithItsCookie() async {
        let launch = await makeSession().launchWebView()
        XCTAssertEqual(launch, .server(home))
        XCTAssertEqual(api.cookieRequests.all, ["rwa_held"])
        XCTAssertEqual(installed.all, ["session-value"])
    }

    func testAnExpiredTokenIsRenewedBeforeTheCookieIsAskedFor() async {
        let launch = await makeSession(tokens: expired).launchWebView()
        XCTAssertEqual(launch, .server(home))
        XCTAssertEqual(api.refreshRequests.all, ["rwr_old"])
        XCTAssertEqual(api.cookieRequests.all, ["rwa_renewed"])
    }

    func testA401FromTheCookieRequestSignsOutAndClearsTheWebData() async {
        api.cookie = { _ in throw ServerError.signedOut }
        let session = makeSession()
        let launch = await session.launchWebView()
        XCTAssertEqual(launch, .signedOut)
        let server = await session.server
        XCTAssertNil(server)
        XCTAssertEqual(installed.all, [])
        XCTAssertEqual(cleared.all, ["runway.example.com"])
        let standing = await session.standing()
        XCTAssertEqual(standing, .notConnected)
    }

    func testARefusedRenewalSignsOut() async {
        api.refreshFailure = ServerError.signedOut
        let launch = await makeSession(tokens: expired).launchWebView()
        XCTAssertEqual(launch, .signedOut)
        XCTAssertEqual(api.cookieRequests.all, [])
    }

    func testSigningOutRevokesTheRefreshToken() async {
        let session = makeSession()
        await session.signOut()
        await session.revocationsSettled()
        XCTAssertTrue(api.revoked.all.contains("rwr_held"))
    }

    func testOtherFailuresShowTheErrorAndKeepTheSignIn() async {
        for failure in [ServerError.notRunway, ServerError.notReachable("certificate"), ServerError.needsPublicURL] {
            api.cookie = { _ in throw failure }
            let session = makeSession()
            let launch = await session.launchWebView()
            XCTAssertEqual(launch, .failed(failure.localizedDescription), "\(failure)")
            let server = await session.server
            XCTAssertEqual(server, home)
        }
        XCTAssertEqual(cleared.all, [])
    }

    func testOverlappingCallersRenewTheTokenOnce() async throws {
        api.refreshDelay = 200_000_000
        let session = makeSession(tokens: expired)
        async let first = session.accessToken()
        async let second = session.accessToken()
        let tokens = try await [first, second]
        XCTAssertEqual(tokens, ["rwa_renewed", "rwa_renewed"])
        XCTAssertEqual(api.refreshRequests.all, ["rwr_old"], "a rotating refresh token is sent once")
    }

    func testARefusedPageFirstRenewsTheWebSessionInsteadOfSigningOut() async {
        let session = makeSession(tokens: expired)
        let outcome = await session.recoverWebSession()
        XCTAssertEqual(outcome, .renewed, "an expired cookie is not the end of the sign-in")
        XCTAssertEqual(api.refreshRequests.all, ["rwr_old"])
        XCTAssertEqual(installed.all, ["session-value"])
        let server = await session.server
        XCTAssertEqual(server, home)
        XCTAssertEqual(cleared.all, [])
    }

    func testARefusedRenewalAfterARefusedPageSignsOut() async {
        api.cookie = { _ in throw ServerError.signedOut }
        let outcome = await makeSession().recoverWebSession()
        XCTAssertEqual(outcome, .signedOut)
        api.cookie = { _ in FakeServerAPI.sample }
        api.refreshFailure = ServerError.signedOut
        let refused = await makeSession(tokens: expired).recoverWebSession()
        XCTAssertEqual(refused, .signedOut, "invalid_grant on the refresh")
    }

    func testARenewalThatCannotReachTheServerKeepsTheSignIn() async {
        api.cookie = { _ in throw ServerError.notReachable("offline") }
        let session = makeSession()
        let outcome = await session.recoverWebSession()
        XCTAssertEqual(outcome, .unchanged)
        let server = await session.server
        XCTAssertEqual(server, home)
    }

    func testThePageRefusedAgainRightAfterARenewalSignsOutSoThereIsNoLoop() async {
        let session = makeSession()
        let start = Date()
        let first = await session.recoverWebSession(pageStarted: start.addingTimeInterval(-600), now: start)
        XCTAssertEqual(first, .renewed)
        let again = await session.recoverWebSession(pageStarted: start.addingTimeInterval(2), now: start.addingTimeInterval(5))
        XCTAssertEqual(again, .signedOut, "the page loaded after the renewal was refused too")
        let later = await session.recoverWebSession(pageStarted: start.addingTimeInterval(2),
                                                    now: start.addingTimeInterval(ServerSession.recoveryCooldown + 1))
        XCTAssertEqual(later, .renewed, "a refusal long after the last renewal is renewed again")
        XCTAssertEqual(api.cookieRequests.all.count, 2)
    }

    func testALate401FromThePageBeforeTheRenewalIsReloadedWithoutAskingAgain() async {
        let session = makeSession()
        let start = Date()
        let oldPage = start.addingTimeInterval(-600)
        let first = await session.recoverWebSession(pageStarted: oldPage, now: start)
        XCTAssertEqual(first, .renewed)
        let stale = await session.recoverWebSession(pageStarted: oldPage, now: start.addingTimeInterval(1))
        XCTAssertEqual(stale, .renewed, "the old page's request still carried the expired cookie: reload it, ask nothing")
        let server = await session.server
        XCTAssertEqual(server, home)
        XCTAssertEqual(cleared.all, [])
        XCTAssertEqual(api.cookieRequests.all.count, 1)
    }

    func testAPageThatStartedDuringTheRenewalIsStale() async {
        api.cookie = { _ in
            try await Task.sleep(nanoseconds: 500_000_000)
            return FakeServerAPI.sample
        }
        let session = makeSession()
        let start = Date()
        let first = await session.recoverWebSession(pageStarted: start.addingTimeInterval(-600), now: start)
        XCTAssertEqual(first, .renewed)
        let during = await session.recoverWebSession(pageStarted: start.addingTimeInterval(0.1), now: start.addingTimeInterval(1))
        XCTAssertEqual(during, .renewed, "it started before the new cookie was installed: reloaded, not signed out")
        let server = await session.server
        XCTAssertEqual(server, home)
        XCTAssertEqual(api.cookieRequests.all.count, 1)
    }

    func testTheForegroundRenewalIsTheSameSingleRenewal() async throws {
        api.cookie = { _ in
            try await Task.sleep(nanoseconds: 300_000_000)
            return FakeServerAPI.sample
        }
        let session = makeSession()
        let start = Date()
        async let foreground = session.renewWebSessionIfNeeded(now: start)
        try await Task.sleep(nanoseconds: 50_000_000)
        async let refused = session.recoverWebSession(pageStarted: start.addingTimeInterval(-600), now: start)
        let outcomes = await [foreground, refused]
        XCTAssertEqual(outcomes, [.renewed, .renewed])
        XCTAssertEqual(api.cookieRequests.all.count, 1, "each /auth/app-session replaces the last, so it is asked once")
        let late = await session.recoverWebSession(pageStarted: start.addingTimeInterval(0.1), now: start.addingTimeInterval(2))
        XCTAssertEqual(late, .renewed, "a request that raced the foreground renewal is stale")
        let fresh = await session.renewWebSessionIfNeeded(now: start.addingTimeInterval(2))
        XCTAssertEqual(fresh, .unchanged, "a fresh cookie is not renewed again")
        XCTAssertEqual(api.cookieRequests.all.count, 1)
    }

    func testACookieThatCouldNotBeInstalledIsRenewedAgainNextTime() async {
        final class Flaky: @unchecked Sendable { var fail = true }
        let flaky = Flaky()
        let installed = installed!
        let session = ServerSession(api: api, restoring: (home, Tokens(accessToken: "rwa_held", refreshToken: "rwr_held", expiresAt: Date().addingTimeInterval(3600))),
                                    installCookie: { cookie, _ in
                                        if flaky.fail { throw ServerError.notRunway }
                                        installed.add(cookie.value)
                                    },
                                    clearWebData: { _ in })
        sessions.append(session)
        let first = await session.recoverWebSession()
        XCTAssertEqual(first, .unchanged, "the server answered but the cookie isn't in place: no reload onto a dead cookie, no sign-out")
        let stillDue = await session.webSessionNeedsRenewal()
        XCTAssertTrue(stillDue)
        flaky.fail = false
        let second = await session.recoverWebSession()
        XCTAssertEqual(second, .renewed, "the next 401 renews again")
        XCTAssertEqual(installed.all, ["session-value"])
    }

    func testAnUnexpiredCookieThatCouldNotBeReplacedIsRenewedOnTheNextReturn() async throws {
        final class Flaky: @unchecked Sendable { var fail = false }
        let flaky = Flaky()
        let installed = installed!
        let session = ServerSession(api: api, restoring: (home, Tokens(accessToken: "rwa_held", refreshToken: "rwr_held", expiresAt: Date().addingTimeInterval(3600))),
                                    installCookie: { cookie, _ in
                                        if flaky.fail { throw ServerError.notRunway }
                                        installed.add(cookie.value)
                                    },
                                    clearWebData: { _ in })
        sessions.append(session)
        _ = try await session.prepareWebView()
        let fresh = await session.webSessionNeedsRenewal()
        XCTAssertFalse(fresh, "the launch's cookie has an hour left")
        flaky.fail = true
        let refused = await session.recoverWebSession()
        XCTAssertEqual(refused, .unchanged)
        flaky.fail = false
        let back = await session.renewWebSessionIfNeeded()
        XCTAssertEqual(back, .renewed, "the 401 said the cookie is dead, whatever its max_age: coming back renews it")
        XCTAssertEqual(installed.all, ["session-value", "session-value"])
        XCTAssertEqual(api.cookieRequests.all.count, 3)
    }

    func testAReportWithNoPageTimeIsTakenAsFromTheCurrentPage() async {
        let session = makeSession()
        let start = Date()
        _ = await session.recoverWebSession(now: start)
        let again = await session.recoverWebSession(now: start.addingTimeInterval(5))
        XCTAssertEqual(again, .signedOut)
    }

    func testOverlappingRefusalsShareOneRenewal() async {
        api.cookie = { _ in
            try await Task.sleep(nanoseconds: 200_000_000)
            return FakeServerAPI.sample
        }
        let session = makeSession()
        async let first = session.recoverWebSession()
        async let second = session.recoverWebSession()
        let outcomes = await [first, second]
        XCTAssertEqual(outcomes, [.renewed, .renewed])
        XCTAssertEqual(api.cookieRequests.all.count, 1)
    }

    func testTheWebSessionIsRenewedOnlyWhenCloseToExpiring() async throws {
        let session = makeSession()
        let before = await session.webSessionNeedsRenewal()
        XCTAssertTrue(before)
        _ = try await session.prepareWebView()
        let fresh = await session.webSessionNeedsRenewal()
        XCTAssertFalse(fresh)
        let later = await session.webSessionNeedsRenewal(now: Date().addingTimeInterval(3500))
        XCTAssertTrue(later)
    }
}

final class ServerReplyTests: XCTestCase {
    private let cookieBody = Data(#"{"name":"runway_session","value":"v","max_age":3600,"secure":true}"#.utf8)
    private let now = Date(timeIntervalSince1970: 1_000_000)

    func testA200WithACookieIsTaken() throws {
        let cookie = try ServerClient.cookie(from: cookieBody, status: 200)
        XCTAssertEqual(cookie, WebCookie(name: "runway_session", value: "v", maxAge: 3600, secure: true))
    }

    func testA401And403FromTheCookieRequestMeanTheSignInEnded() {
        for status in [401, 403] {
            XCTAssertThrowsError(try ServerClient.cookie(from: Data(), status: status)) { error in
                XCTAssertEqual(error as? ServerError, .signedOut, "\(status)")
            }
        }
    }

    func testAnythingElseIsNotARunwayAnswer() {
        for (data, status) in [(cookieBody, 500), (cookieBody, 423), (Data("nope".utf8), 200)] {
            XCTAssertThrowsError(try ServerClient.cookie(from: data, status: status)) { error in
                XCTAssertEqual(error as? ServerError, .notRunway, "\(status)")
            }
        }
    }

    func testTheCookieRequestCarriesTheTokenAndTheAppHeader() {
        let request = ServerClient.webCookieRequest(URL(string: "https://runway.example.com")!, accessToken: "rwa_x")
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertEqual(request.url?.absoluteString, "https://runway.example.com/auth/app-session")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer rwa_x")
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-Runway"), "1")
    }

    func testATokenReplyGivesTokensThatExpireWhenTheServerSays() throws {
        let body = Data(#"{"access_token":"rwa_a","refresh_token":"rwr_b","expires_in":3600,"token_type":"Bearer"}"#.utf8)
        let tokens = try ServerClient.tokens(from: body, status: 200, now: now)
        XCTAssertEqual(tokens, Tokens(accessToken: "rwa_a", refreshToken: "rwr_b", expiresAt: now.addingTimeInterval(3600)))
    }

    func testAnInvalidGrantEndsTheSignIn() {
        let body = Data(#"{"error":"invalid_grant"}"#.utf8)
        XCTAssertThrowsError(try ServerClient.tokens(from: body, status: 400, now: now)) { error in
            XCTAssertEqual(error as? ServerError, .signedOut)
        }
    }

    func testAnyOtherTokenFailureIsASignInFailure() {
        let body = Data(#"{"error":"invalid_client","error_description":"Unknown app"}"#.utf8)
        XCTAssertThrowsError(try ServerClient.tokens(from: body, status: 401, now: now)) { error in
            XCTAssertEqual(error as? ServerError, .signInFailed("Unknown app"))
        }
    }

    func testOnlyA200WithAJSONObjectMeansNoSignIn() {
        XCTAssertTrue(ServerClient.answersWithoutSignIn(data: Data(#"{"accounts":[]}"#.utf8), status: 200))
        XCTAssertFalse(ServerClient.answersWithoutSignIn(data: Data(#"{"error":"You've been signed out."}"#.utf8), status: 401))
        XCTAssertFalse(ServerClient.answersWithoutSignIn(data: Data("<html></html>".utf8), status: 200), "a sign-in page is not the API")
        XCTAssertFalse(ServerClient.answersWithoutSignIn(data: Data("[]".utf8), status: 200))
    }

    func testTheProbeIsTheStateEndpoint() {
        XCTAssertEqual(URL(string: "https://runway.example.com")!.appendingPathComponent(ServerClient.probePath).absoluteString,
                       "https://runway.example.com/api/state")
    }

    func testAFormBodyKeepsAPlusSign() throws {
        let request = ServerClient.form(URL(string: "https://runway.example.com/oauth/token")!, ["code": "a+b c"])
        XCTAssertEqual(String(data: try XCTUnwrap(request.httpBody), encoding: .utf8), "code=a%2Bb%20c")
    }

    func testTheClientIsRunwaysBuiltInIOSClient() {
        XCTAssertEqual(AppClient.clientID, "rwc_runway_ios")
        XCTAssertEqual(AppClient.redirectURI, "runway://auth")
        XCTAssertEqual(AppClient.scope, "app")
        let endpoints = Endpoints(issuer: "https://runway.example.com", authorizationEndpoint: URL(string: "https://runway.example.com/oauth/authorize")!,
                                  tokenEndpoint: URL(string: "https://runway.example.com/oauth/token")!, revocationEndpoint: nil)
        XCTAssertEqual(endpoints.resource, "https://runway.example.com/app")
    }
}
