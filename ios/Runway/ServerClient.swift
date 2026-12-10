import Foundation

/// The app as an OAuth client of the person's own Runway: the built-in public client the server knows by this id.
enum AppClient {
    static let clientID = "rwc_runway_ios"
    static let redirectURI = "runway://auth"
    static let callbackScheme = "runway"
    static let scope = "app"
}

struct Tokens: Codable, Equatable {
    var accessToken: String
    var refreshToken: String
    var expiresAt: Date
}

struct Endpoints: Decodable {
    let issuer: String
    let authorizationEndpoint: URL
    let tokenEndpoint: URL
    let revocationEndpoint: URL?

    enum CodingKeys: String, CodingKey {
        case issuer
        case authorizationEndpoint = "authorization_endpoint"
        case tokenEndpoint = "token_endpoint"
        case revocationEndpoint = "revocation_endpoint"
    }

    var resource: String { issuer + "/app" }

    func validate(for server: URL) throws {
        guard let issuerURL = URL(string: issuer), Endpoints.canonical(issuerURL) == Endpoints.canonical(server) else {
            throw ServerError.notRunway
        }
        let owned = [authorizationEndpoint, tokenEndpoint] + (revocationEndpoint.map { [$0] } ?? [])
        guard owned.allSatisfy({ Endpoints.origin($0) == Endpoints.origin(issuerURL) }) else {
            throw ServerError.notRunway
        }
    }

    static func canonical(_ url: URL) -> String {
        var path = url.path
        while path.hasSuffix("/") { path.removeLast() }
        return origin(url) + path
    }

    static func origin(_ url: URL) -> String {
        let scheme = url.scheme?.lowercased() ?? ""
        let port = url.port ?? (scheme == "https" ? 443 : scheme == "http" ? 80 : 0)
        return "\(scheme)://\(url.host?.lowercased() ?? ""):\(port)"
    }
}

enum ServerError: LocalizedError, Equatable {
    case badAddress
    case notReachable(String)
    case notRunway
    case needsPublicURL
    case signInFailed(String)
    case signedOut

    var errorDescription: String? {
        switch self {
        case .badAddress:
            return "That doesn't look like a web address. Try something like https://runway.example.com."
        case .notReachable(let why):
            return "Couldn't reach that address: \(why)"
        case .notRunway:
            return "That address answered, but it doesn't look like Runway."
        case .needsPublicURL:
            return "This Runway can't sign in apps yet. Set RUNWAY_PUBLIC_URL on the server."
        case .signInFailed(let why):
            return "Sign-in didn't finish: \(why)"
        case .signedOut:
            return "You've been signed out of Runway. Sign in again."
        }
    }
}

private struct TokenReply: Decodable {
    let accessToken: String
    let refreshToken: String
    let expiresIn: Double

    enum CodingKeys: String, CodingKey {
        case accessToken = "access_token"
        case refreshToken = "refresh_token"
        case expiresIn = "expires_in"
    }
}

private struct OAuthFailure: Decodable {
    let error: String
    let errorDescription: String?

    enum CodingKeys: String, CodingKey {
        case error
        case errorDescription = "error_description"
    }
}

struct WebCookie: Decodable, Equatable {
    let name: String
    let value: String
    let maxAge: Int
    let secure: Bool

    enum CodingKeys: String, CodingKey {
        case name, value, secure
        case maxAge = "max_age"
    }
}

enum ServerClient {
    /// The header Runway's server asks of a state-changing request from its own app (handler.py's NO_APP_HEADER).
    static let appHeader = "X-Runway"
    /// The cheap API call that says whether the server has a sign-in: 200 with JSON means it has none.
    static let probePath = "api/state"

    static func normalize(_ text: String) throws -> URL {
        var t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.isEmpty { throw ServerError.badAddress }
        if !t.contains("://") { t = "https://" + t }
        while t.hasSuffix("/") { t.removeLast() }
        guard let url = URL(string: t), let scheme = url.scheme, ["https", "http"].contains(scheme),
              let host = url.host, !host.isEmpty, url.user == nil else { throw ServerError.badAddress }
        return url
    }

    static func get(_ url: URL, bearer: String? = nil) async throws -> (Data, HTTPURLResponse) {
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.setValue("1", forHTTPHeaderField: appHeader)
        if let bearer { request.setValue("Bearer \(bearer)", forHTTPHeaderField: "Authorization") }
        return try await send(request)
    }

    static let session: URLSession = {
        let configuration = URLSessionConfiguration.default
        configuration.waitsForConnectivity = true
        configuration.timeoutIntervalForResource = 45
        // The app's own calls carry their token, never a cookie: the web view's session lives in WKWebsiteDataStore.
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        return URLSession(configuration: configuration)
    }()

    static let retryDelay: UInt64 = 1_500_000_000

    /// iOS refuses the first connections to a home-network address while it asks for the local network permission; those
    /// failures never reached the server, so they are tried again a couple of times.
    static func shouldRetry(_ code: URLError.Code, attempt: Int) -> Bool {
        guard attempt < 2 else { return false }
        return code == .notConnectedToInternet || code == .cannotConnectToHost
    }

    static func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        var attempt = 0
        while true {
            do {
                let (data, response) = try await session.data(for: request)
                guard let http = response as? HTTPURLResponse else { throw ServerError.notRunway }
                return (data, http)
            } catch let error as ServerError {
                throw error
            } catch {
                if let failure = error as? URLError, shouldRetry(failure.code, attempt: attempt) {
                    attempt += 1
                    try? await Task.sleep(nanoseconds: retryDelay)
                    continue
                }
                throw ServerError.notReachable(error.localizedDescription)
            }
        }
    }

    static func opensWithoutSignIn(_ server: URL) async throws -> Bool {
        let (data, response) = try await get(server.appendingPathComponent(probePath))
        return answersWithoutSignIn(data: data, status: response.statusCode)
    }

    static func answersWithoutSignIn(data: Data, status: Int) -> Bool {
        guard status == 200 else { return false }
        return (try? JSONSerialization.jsonObject(with: data)) is [String: Any]
    }

    static func endpoints(_ server: URL) async throws -> Endpoints {
        let (data, response) = try await get(server.appendingPathComponent(".well-known/oauth-authorization-server"))
        if response.statusCode == 404 { throw ServerError.needsPublicURL }
        guard response.statusCode == 200, let found = try? JSONDecoder().decode(Endpoints.self, from: data) else {
            throw ServerError.notRunway
        }
        try found.validate(for: server)
        return found
    }

    static func form(_ url: URL, _ fields: [String: String]) -> URLRequest {
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        var parts = URLComponents()
        parts.queryItems = fields.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
        // URLComponents leaves "+" alone in a query, but a form body reads "+" as a space.
        request.httpBody = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B").data(using: .utf8)
        return request
    }

    static func exchange(code: String, verifier: String, endpoints: Endpoints, now: Date = Date()) async throws -> Tokens {
        try await tokens(from: form(endpoints.tokenEndpoint, [
            "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
            "redirect_uri": AppClient.redirectURI, "client_id": AppClient.clientID, "resource": endpoints.resource,
        ]), now: now)
    }

    static func refresh(_ refreshToken: String, endpoints: Endpoints, now: Date = Date()) async throws -> Tokens {
        try await tokens(from: form(endpoints.tokenEndpoint, [
            "grant_type": "refresh_token", "refresh_token": refreshToken,
            "client_id": AppClient.clientID, "resource": endpoints.resource,
        ]), now: now)
    }

    private static func tokens(from request: URLRequest, now: Date) async throws -> Tokens {
        let (data, response) = try await send(request)
        return try tokens(from: data, status: response.statusCode, now: now)
    }

    /// A token reply. `invalid_grant` (a used or revoked refresh token: refresh tokens rotate, and reusing one revokes the
    /// grant) means the sign-in is over.
    static func tokens(from data: Data, status: Int, now: Date) throws -> Tokens {
        guard status == 200, let reply = try? JSONDecoder().decode(TokenReply.self, from: data) else {
            let why = try? JSONDecoder().decode(OAuthFailure.self, from: data)
            if why?.error == "invalid_grant" { throw ServerError.signedOut }
            throw ServerError.signInFailed(why?.errorDescription ?? "the server said \(status)")
        }
        return Tokens(accessToken: reply.accessToken, refreshToken: reply.refreshToken,
                      expiresAt: now.addingTimeInterval(reply.expiresIn))
    }

    static func webCookieRequest(_ server: URL, accessToken: String) -> URLRequest {
        var request = URLRequest(url: server.appendingPathComponent("auth/app-session"), timeoutInterval: 15)
        request.httpMethod = "POST"
        request.setValue("1", forHTTPHeaderField: appHeader)
        request.setValue("Bearer \(accessToken)", forHTTPHeaderField: "Authorization")
        return request
    }

    static func webCookie(_ server: URL, accessToken: String) async throws -> WebCookie {
        let (data, response) = try await send(webCookieRequest(server, accessToken: accessToken))
        return try cookie(from: data, status: response.statusCode)
    }

    static func cookie(from data: Data, status: Int) throws -> WebCookie {
        if status == 401 || status == 403 { throw ServerError.signedOut }
        guard status == 200, let cookie = try? JSONDecoder().decode(WebCookie.self, from: data) else {
            throw ServerError.notRunway
        }
        return cookie
    }

    static func revoke(_ refreshToken: String, endpoints: Endpoints) async -> Bool {
        guard let url = endpoints.revocationEndpoint else { return true }
        guard let (_, response) = try? await send(form(url, ["token": refreshToken, "client_id": AppClient.clientID])) else {
            return false
        }
        return (200..<300).contains(response.statusCode)
    }
}

/// The server calls `ServerSession` makes, behind a protocol so the tests can answer them.
protocol ServerAPI: Sendable {
    func endpoints(_ server: URL) async throws -> Endpoints
    func refresh(_ refreshToken: String, endpoints: Endpoints) async throws -> Tokens
    func webCookie(_ server: URL, accessToken: String) async throws -> WebCookie
    func revoke(_ refreshToken: String, endpoints: Endpoints) async -> Bool
}

struct LiveServerAPI: ServerAPI {
    func endpoints(_ server: URL) async throws -> Endpoints {
        try await ServerClient.endpoints(server)
    }

    func refresh(_ refreshToken: String, endpoints: Endpoints) async throws -> Tokens {
        try await ServerClient.refresh(refreshToken, endpoints: endpoints)
    }

    func webCookie(_ server: URL, accessToken: String) async throws -> WebCookie {
        try await ServerClient.webCookie(server, accessToken: accessToken)
    }

    func revoke(_ refreshToken: String, endpoints: Endpoints) async -> Bool {
        await ServerClient.revoke(refreshToken, endpoints: endpoints)
    }
}
