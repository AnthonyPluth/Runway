import Foundation
import WebKit

enum WebLaunch: Equatable {
    case server(URL)
    case signedOut
    case failed(String)
}

/// The person's server and the app's tokens for it, kept in the Keychain.
actor ServerSession {
    static let shared = ServerSession()

    private static let serverKey = "server"
    private static let tokensKey = "tokens"
    private static let openKey = "open"
    private static let revocationsKey = "pending-revocations"

    private var heldServer: URL?
    private var loaded = false
    private let keychain: KeychainReading

    /// The server, read again from the Keychain while an earlier read could not be made (before the first unlock after a restart): a failed
    /// read is never kept as "no server".
    private(set) var server: URL? {
        get {
            reloadIfNeeded()
            return heldServer
        }
        set {
            heldServer = newValue
        }
    }

    private var tokens: Tokens?
    private var open = false
    private var webSessionExpiresAt: Date?
    private let renewals = SingleFlight<String>()
    private let api: ServerAPI
    private let installCookie: @Sendable (WebCookie, URL) async throws -> Void
    private let wipeWebData: @Sendable (String?) async -> Void

    init(api: ServerAPI = LiveServerAPI(),
         restoring: (server: URL, tokens: Tokens?)? = nil,
         keychain: KeychainReading = LiveKeychainReader(),
         installCookie: @escaping @Sendable (WebCookie, URL) async throws -> Void = { try await ServerSession.install($0, for: $1) },
         clearWebData: @escaping @Sendable (String?) async -> Void = { await ServerSession.clearWebData(host: $0) }) {
        self.api = api
        self.installCookie = installCookie
        self.wipeWebData = clearWebData
        self.keychain = keychain
        if let restoring {
            heldServer = restoring.server
            tokens = restoring.tokens
            loaded = true
            return
        }
        if let found = Self.load(keychain) {
            heldServer = found.server
            open = found.open
            tokens = found.tokens
            loaded = true
        }
    }

    private struct Stored {
        var server: URL?
        var open: Bool
        var tokens: Tokens?
    }

    private static func load(_ keychain: KeychainReading) -> Stored? {
        let serverRead = keychain.read(serverKey)
        let openRead = keychain.read(openKey)
        let tokensRead = keychain.read(tokensKey)
        if serverRead == .unavailable || openRead == .unavailable || tokensRead == .unavailable { return nil }
        var stored = Stored(server: nil, open: openRead != .missing, tokens: nil)
        if case .found(let data) = serverRead, let text = String(data: data, encoding: .utf8) {
            stored.server = URL(string: text)
        }
        if case .found(let data) = tokensRead {
            stored.tokens = try? JSONDecoder().decode(Tokens.self, from: data)
        }
        return stored
    }

    private func reloadIfNeeded() {
        guard !loaded, let found = Self.load(keychain) else { return }
        heldServer = found.server
        open = found.open
        tokens = found.tokens
        loaded = true
    }

    enum Standing: Equatable {
        case connected
        case notConnected
        case unknown
    }

    /// Whether the app is connected, not connected, or cannot yet tell because the Keychain is not readable (before the first unlock after a
    /// restart). Only `notConnected` sends the person to the connect screen.
    func standing() -> Standing {
        reloadIfNeeded()
        if !loaded { return .unknown }
        return isConnected ? .connected : .notConnected
    }

    var isConnected: Bool { server != nil && (open || tokens != nil) }

    func connect(to address: String, signIn: @MainActor () -> SignIn) async throws {
        let url = try ServerClient.normalize(address)
        if try await ServerClient.opensWithoutSignIn(url) {
            keep(server: url, tokens: nil)
            open = true
            Keychain.set(Data("1".utf8), for: Self.openKey)
            return
        }
        let endpoints = try await ServerClient.endpoints(url)
        let fresh = try await signIn().run(endpoints: endpoints)
        keep(server: url, tokens: fresh)
        open = false
        Keychain.remove(Self.openKey)
    }

    /// The current access token, renewed first when it is about to expire. Renewals run one at a time: refresh tokens rotate, and
    /// the server revokes the whole grant when one is used twice, so two callers must never send the same refresh token.
    func accessToken() async throws -> String {
        guard server != nil, let current = tokens else { throw ServerError.signedOut }
        if current.expiresAt.timeIntervalSinceNow > 60 { return current.accessToken }
        return try await renewals.run { [self] in try await renewAccessToken() }
    }

    /// A new access token after the server refused `refused` before its expiry (a store import's `/api/ext/` call): renewed once,
    /// through the same single renewal, unless another caller already replaced it. `ServerError.signedOut` if the server refuses
    /// the renewal too.
    func renewedAccessToken(replacing refused: String) async throws -> String {
        guard server != nil, let current = tokens else { throw ServerError.signedOut }
        if current.accessToken != refused { return current.accessToken }
        return try await renewals.run { [self] in try await renewAccessToken(replacing: refused) }
    }

    private func renewAccessToken(replacing refused: String? = nil) async throws -> String {
        guard let server, let current = tokens else { throw ServerError.signedOut }
        if let refused {
            if current.accessToken != refused { return current.accessToken }
        } else if current.expiresAt.timeIntervalSinceNow > 60 {
            return current.accessToken
        }
        let endpoints = try await api.endpoints(server)
        do {
            let renewed = try await api.refresh(current.refreshToken, endpoints: endpoints)
            guard self.server == server, tokens == current else { throw ServerError.signedOut }
            keep(server: server, tokens: renewed)
            return renewed.accessToken
        } catch ServerError.signedOut {
            if self.server == server, tokens == current { forgetTokens() }
            throw ServerError.signedOut
        }
    }

    /// For the store imports' calls to `/api/ext/` (`RunwayExt`): the server, and the access token (renewed first when it is
    /// about to expire, through the same single renewal as everything else), or no token for a server without a sign-in
    /// (which takes no store imports from the app: `StoreEngine` says so).
    func importCredentials() async throws -> (server: URL, token: String?) {
        guard let server else { throw ServerError.signedOut }
        if open { return (server, nil) }
        return (server, try await accessToken())
    }

    /// Gives the web view its session cookie (`POST /auth/app-session` with the access token) and returns the address to load.
    func prepareWebView() async throws -> URL {
        guard let server else { throw ServerError.signedOut }
        if open { return server }
        let cookie = try await api.webCookie(server, accessToken: try await accessToken())
        try await installCookie(cookie, server)
        webSessionExpiresAt = Date().addingTimeInterval(TimeInterval(cookie.maxAge))
        return server
    }

    /// How the web view opens at launch. A refused sign-in (a 401 or 403 from the cookie request, or `invalid_grant` on renewal)
    /// signs out; any other failure is shown with Try again and keeps the sign-in.
    func launchWebView() async -> WebLaunch {
        do {
            return .server(try await prepareWebView())
        } catch ServerError.signedOut {
            await signOut()
            return .signedOut
        } catch {
            return .failed(error.localizedDescription)
        }
    }

    enum Recovery: Equatable {
        /// A new web session cookie is installed: reload the page.
        case renewed
        /// The server refused the app's sign-in (or refused the page again right after a renewal): sign out.
        case signedOut
        /// The server couldn't be asked (no connection, an error): keep the sign-in and the page as they are.
        case unchanged
    }

    /// A 401 within this long after a renewal is not an expired cookie: the server is refusing the app, so it signs out (no loop).
    static let recoveryCooldown: TimeInterval = 30

    private var recovering: Task<Recovery, Never>?
    private var lastRecovery: Date?

    /// The page's `/api/` answered 401. That may only mean its cookie expired before `prepareWebView` renewed it (the app came back
    /// to the front and the page asked first), so renew the access token if needed and ask for a new web session; sign out only
    /// when the server refuses that, or when the page is refused again just after a renewal. Overlapping reports share one renewal.
    /// `pageStarted` is when the reporting page started loading: a late 401 from a page that started before the last renewal (the
    /// old page, its requests still carrying the expired cookie) says nothing about the renewed session, so it neither signs out nor
    /// asks the server again: the page is reloaded (`.renewed`) onto the new cookie, which is already installed.
    func recoverWebSession(pageStarted: Date? = nil, now: Date = Date()) async -> Recovery {
        if let recovering { return await recovering.value }
        if let lastRecovery, now.timeIntervalSince(lastRecovery) < Self.recoveryCooldown {
            if let pageStarted, pageStarted < lastRecovery { return .renewed }
            return .signedOut
        }
        return await renewWebSession(now: now)
    }

    /// Coming back to the front: renew the web session when its cookie is near or past `max_age` (the server never extends it).
    /// The same single renewal as a refused page's, so the two never ask `/auth/app-session` twice (each answer replaces the last
    /// session, which would kill the cookie just installed), and a 401 from a page that started before it is taken as stale.
    func renewWebSessionIfNeeded(now: Date = Date()) async -> Recovery {
        if let recovering { return await recovering.value }
        guard webSessionNeedsRenewal(now: now) else { return .unchanged }
        return await renewWebSession(now: now)
    }

    /// One renewal at a time: refresh the access token if needed, ask `/auth/app-session` (which replaces the grant's earlier session),
    /// and install the new cookie before anything else is told it is done. A renewal that fails without a refusal (the server couldn't
    /// be reached, or it answered but the cookie couldn't be installed) is `.unchanged` and marks the web session as needing renewal,
    /// so the next 401 or return renews again: the old cookie's `max_age` may still be far off, but the 401 already said it is dead.
    private func renewWebSession(now: Date) async -> Recovery {
        let task = Task { [self] () -> Recovery in
            guard server != nil, !open else { return .signedOut }
            do {
                _ = try await prepareWebView()
                return .renewed
            } catch ServerError.signedOut {
                return .signedOut
            } catch {
                return .unchanged
            }
        }
        let began = Date()
        recovering = task
        let outcome = await task.value
        recovering = nil
        // When the new cookie was in place: a page that started loading before then (even during the renewal) sent the old one.
        if outcome == .renewed { lastRecovery = now.addingTimeInterval(Date().timeIntervalSince(began)) }
        if outcome == .unchanged { webSessionExpiresAt = nil }
        return outcome
    }

    func webSessionNeedsRenewal(now: Date = Date()) -> Bool {
        guard server != nil, !open else { return false }
        return WebSessionClock.needsRenewal(expiresAt: webSessionExpiresAt, now: now)
    }

    /// Ends the sign-in on this phone: forgets the server and tokens, clears the web view's data for the server, and revokes the
    /// refresh token (kept in the Keychain until the server confirms, so a revocation that fails offline is tried again later).
    func signOut() async {
        var ending: PendingRevocation?
        if let server, let current = tokens {
            let pending = PendingRevocation(server: server.absoluteString, refreshToken: current.refreshToken)
            savePending(PendingRevocation.adding(pending, to: pendingRevocations()))
            ending = pending
        }
        let host = server?.host
        loaded = true
        server = nil
        open = false
        forgetTokens()
        Keychain.remove(Self.openKey)
        Keychain.remove(Self.serverKey)
        webSessionExpiresAt = nil
        // The token being ended is revoked from memory, so a Keychain write that failed doesn't skip it; the saved copy is only for retrying.
        revoking = Task { [self] in
            if let ending { await revoke(ending) }
            await retryPendingRevocations()
        }
        await wipeWebData(host)
    }

    private var revoking: Task<Void, Never>?

    /// Waits for the revocation a sign-out started (for tests and for callers that want it settled).
    func revocationsSettled() async {
        await revoking?.value
    }

    func retryPendingRevocations() async {
        for pending in pendingRevocations() {
            await revoke(pending)
        }
    }

    private func revoke(_ pending: PendingRevocation) async {
        guard let server = URL(string: pending.server), let endpoints = try? await api.endpoints(server) else { return }
        if await api.revoke(pending.refreshToken, endpoints: endpoints) {
            savePending(PendingRevocation.removing(pending, from: pendingRevocations()))
        }
    }

    private func pendingRevocations() -> [PendingRevocation] {
        guard let data = Keychain.get(Self.revocationsKey) else { return [] }
        return (try? JSONDecoder().decode([PendingRevocation].self, from: data)) ?? []
    }

    private func savePending(_ list: [PendingRevocation]) {
        if list.isEmpty {
            Keychain.remove(Self.revocationsKey)
        } else if let data = try? JSONEncoder().encode(list) {
            Keychain.set(data, for: Self.revocationsKey)
        }
    }

    private func keep(server: URL, tokens: Tokens?) {
        self.server = server
        loaded = true
        self.tokens = tokens
        Keychain.set(Data(server.absoluteString.utf8), for: Self.serverKey)
        if let tokens, let data = try? JSONEncoder().encode(tokens) {
            Keychain.set(data, for: Self.tokensKey)
        }
    }

    private func forgetTokens() {
        tokens = nil
        Keychain.remove(Self.tokensKey)
    }

    @MainActor
    static func install(_ cookie: WebCookie, for server: URL) async throws {
        var properties: [HTTPCookiePropertyKey: Any] = [
            .domain: server.host ?? "", .path: "/", .name: cookie.name, .value: cookie.value,
            .expires: Date().addingTimeInterval(TimeInterval(cookie.maxAge)),
            .sameSitePolicy: HTTPCookieStringPolicy.sameSiteLax,
            HTTPCookiePropertyKey("HttpOnly"): "TRUE",
        ]
        if cookie.secure { properties[.secure] = "TRUE" }
        guard let made = HTTPCookie(properties: properties) else { throw ServerError.notRunway }
        await WKWebsiteDataStore.default().httpCookieStore.setCookie(made)
    }

    /// Removes the server's cookies and storage from the main web view's data store. Separate stores (`WebDataStores`) are not touched here.
    @MainActor
    static func clearWebData(host: String?) async {
        guard let host else { return }
        let store = WKWebsiteDataStore.default()
        let records = await store.dataRecords(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes())
        let mine = records.filter { WebDataScope.covers(recordName: $0.displayName, host: host) }
        await store.removeData(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(), for: mine)
    }
}

enum WebDataScope {
    static func covers(recordName: String, host: String) -> Bool {
        let name = recordName.lowercased()
        let host = host.lowercased()
        guard !name.isEmpty, !host.isEmpty else { return false }
        return name == host || host.hasSuffix("." + name) || name.hasSuffix("." + host)
    }
}

struct PendingRevocation: Codable, Equatable {
    var server: String
    var refreshToken: String

    static func adding(_ new: PendingRevocation, to list: [PendingRevocation]) -> [PendingRevocation] {
        list.contains(new) ? list : list + [new]
    }

    static func removing(_ done: PendingRevocation, from list: [PendingRevocation]) -> [PendingRevocation] {
        list.filter { $0 != done }
    }
}

/// Overlapping callers share one run of the work; a caller after it finishes starts a new one.
actor SingleFlight<Value: Sendable> {
    private var inFlight: Task<Value, Error>?

    func run(_ work: @escaping @Sendable () async throws -> Value) async throws -> Value {
        if let inFlight { return try await inFlight.value }
        let task = Task { try await work() }
        inFlight = task
        defer { inFlight = nil }
        return try await task.value
    }
}

enum WebSessionClock {
    static let margin: TimeInterval = 300

    static func needsRenewal(expiresAt: Date?, now: Date) -> Bool {
        guard let expiresAt else { return true }
        return expiresAt.timeIntervalSince(now) <= margin
    }
}
