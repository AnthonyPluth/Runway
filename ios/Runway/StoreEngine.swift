import UIKit
import WebKit

/// Runs the store importers (`StoreEngine/importers/amazon.js`, `target.js`, `costco.js`, `carta.js`) in the app.
///
/// - The engine: a web view, never shown, on a page bundled with the app (`StoreEngine/engine.html`, served from the
///   `runway-engine:` scheme by `EngineFiles`) that loads the importers and `engine.js`. It has no network of its own:
///   its CSP refuses every request, its navigation is held to its own page, and its data store is not persistent. Everything
///   it does outside the page is a request to the app (`EngineRequest`), which the app checks and carries out.
/// - A store's pages: web views with that store's own persistent data store (`WebDataStores`), so its sign-in is the store's
///   cookies and storage, never the Runway session (which is in the main web view's store) and never another store's. They
///   load only `storeUrl` addresses on the store's own site; the store's own redirects and links stay on that site. The
///   importers' in-page functions (`importers/page.js`) run in them with `callAsyncJavaScript`, in the world each asks for.
/// - Runway: `runway(path, body)` is a POST from the app to the person's own server, `/api/ext/...` only, with the app's
///   access token, never following a redirect (`RunwayExt`). No store page ever sees the token.
/// Nothing here writes a page, a reply or an address to the log.
@MainActor
final class StoreEngine: NSObject, ImportRunning {
    static let shared = StoreEngine()

    nonisolated static let scheme = "runway-engine"
    nonisolated static let handlerName = "runwayEngine"
    nonisolated static let engineURL = URL(string: "runway-engine://app/engine.html")!
    /// Where the importers' in-page functions run when they don't need the page's own world.
    static let importWorld = WKContentWorld.world(name: "runway-import")
    nonisolated static let pageCallTimeout: TimeInterval = 90
    nonisolated static let loadTimeout: TimeInterval = 45

    private var engine: WKWebView?
    private var engineLoad: LoadWaiter?
    private var store: StoreID?
    private var pageScript = ""
    private var pages: [Int: StorePage] = [:]
    private var nextPage = 0
    private var signInPages: [StoreID: StorePage] = [:]
    private var progress: (@MainActor (String) -> Void)?
    private var finish: ((ImportOutcome) -> Void)?

    // MARK: - ImportRunning

    func run(_ store: StoreID, progress: @escaping @MainActor (String) -> Void) async -> ImportOutcome {
        guard self.store == nil else { return .failed("Another import is running.") }
        guard let script = Self.bundled("importers/page.js").flatMap({ String(data: $0, encoding: .utf8) }) else {
            return .failed("This build of the app is missing its import files.")
        }
        self.store = store
        self.progress = progress
        pageScript = script
        signInPages.removeValue(forKey: store)?.close()
        defer { tearDown() }
        let view = makeEngineView()
        engine = view
        return await withCheckedContinuation { (continuation: CheckedContinuation<ImportOutcome, Never>) in
            let once = Once(continuation)
            finish = { once.resume($0) }
            Task { @MainActor in
                do {
                    let load = LoadWaiter()
                    self.engineLoad = load
                    view.load(URLRequest(url: Self.engineURL))
                    try await load.wait(timeout: Self.loadTimeout)
                    let result = try await view.callAsyncJavaScript("return await window.runwayEngine.runImport(store);",
                                                                    arguments: ["store": store.rawValue], in: nil, contentWorld: .page)
                    once.resume(Self.outcome(result))
                } catch {
                    once.resume(.failed("The app's import stopped before it finished. Try again."))
                }
            }
        }
    }

    func cancel() { finish?(.cancelled) }

    func discardSignInPage(_ store: StoreID) { signInPages.removeValue(forKey: store)?.close() }

    /// The page a store's import stopped on for its sign-in, for the sign-in sheet (which shows it, or opens a phone page instead).
    func takeSignInPage(_ store: StoreID) -> StorePage? { signInPages.removeValue(forKey: store) }

    /// Deletes a store's website data (its sign-in). Its pages are closed first: WebKit refuses while a web view still uses it.
    /// False if WebKit still refuses after a few tries (a web view still holds it): `StoreImports` keeps it pending and tries again.
    static func removeData(for store: StoreID) async -> Bool {
        shared.discardSignInPage(store)
        if shared.store == store { shared.cancel() }
        for _ in 0..<5 {
            do {
                try await WebDataStores.remove(named: store.dataStoreName)
                return true
            } catch {
                try? await Task.sleep(nanoseconds: 500_000_000)
            }
        }
        return false
    }

    // MARK: - The engine page

    private func makeEngineView() -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.setURLSchemeHandler(EngineFiles(), forURLScheme: Self.scheme)
        configuration.userContentController.addScriptMessageHandler(EngineMessages(self), contentWorld: .page, name: Self.handlerName)
        let view = WKWebView(frame: CGRect(x: 0, y: 0, width: 1, height: 1), configuration: configuration)
        view.navigationDelegate = EngineNavigation.shared
        if #available(iOS 16.4, *) { view.isInspectable = false }
        OffscreenHost.add(view)
        return view
    }

    fileprivate func engineLoaded(_ error: Error?) {
        if let error { engineLoad?.fail(error) } else { engineLoad?.done() }
    }

    private func tearDown() {
        finish = nil
        engineLoad?.fail(EngineRefusal("stopped"))
        engineLoad = nil
        if let engine {
            engine.configuration.userContentController.removeAllScriptMessageHandlers()
            engine.stopLoading()
            engine.navigationDelegate = nil
            engine.removeFromSuperview()
        }
        engine = nil
        for page in pages.values { page.close() }
        pages.removeAll()
        store = nil
        progress = nil
        pageScript = ""
    }

    /// Tells the shell Runway refused the app's sign-in, as the web view's 401 report does (`RunwayApp.sessionReported`).
    nonisolated static func reportSignInEnded() {
        NotificationCenter.default.post(name: .webViewUnauthorized, object: WebSessionReport.refused(pageStarted: nil))
    }

    nonisolated static func outcome(_ result: Any?) -> ImportOutcome {
        guard let reply = result as? [String: Any], let message = reply["message"] as? String else {
            return .failed("The import ended without a result. Try again.")
        }
        if (reply["ok"] as? Bool) == true { return .done(message) }
        if (reply["needsSignIn"] as? Bool) == true { return .needsSignIn(message) }
        return .failed(message)
    }

    nonisolated static func bundled(_ name: String) -> Data? {
        guard let folder = Bundle.main.url(forResource: "StoreEngine", withExtension: nil) else { return nil }
        return try? Data(contentsOf: folder.appendingPathComponent(name))
    }

    // MARK: - The engine page's requests

    /// Whether a message comes from the engine page itself: the main frame of the running engine, on its own scheme.
    func accepts(_ message: WKScriptMessage) -> Bool {
        guard let engine, message.webView === engine, message.frameInfo.isMainFrame else { return false }
        return message.frameInfo.securityOrigin.protocol == Self.scheme
    }

    fileprivate func answer(_ message: WKScriptMessage) async -> (Any?, String?) {
        guard accepts(message), let store else { return (nil, OriginBoundBridge.refused) }
        do {
            return (try await perform(try EngineRequest.parse(message.body, store: store), store: store), nil)
        } catch let refusal as EngineRefusal {
            return (nil, refusal.description)
        } catch let failure as ServerError {
            // Runway refused the app's sign-in (a renewal of an expiring token refused, or no sign-in left): the shell ends it as
            // it does for a refused web page, so the person gets its sign-in screen rather than an import that keeps failing.
            guard failure == .signedOut else { return (nil, failure.localizedDescription) }
            Self.reportSignInEnded()
            return (nil, "Sign in to Runway again.")
        } catch {
            return (nil, "Couldn't reach Runway (\(error.localizedDescription)).")
        }
    }

    private func perform(_ request: EngineRequest, store: StoreID) async throws -> Any {
        switch request {
        case .runway(let path, let body):
            return try await RunwayExt.call(path: path, body: body)
        case .open(let url):
            let page = StorePage(store: store, for: .importer)
            nextPage += 1
            let id = nextPage
            pages[id] = page
            page.goOffscreen()
            try await page.load(url)
            return ["page": id, "url": page.address]
        case .run(let id, let command, let args):
            let page = try self.page(id)
            let result = try await page.run(command, args: args, pageScript: pageScript)
            return ["result": result, "url": page.address]
        case .navigate(let id, let url):
            let page = try self.page(id)
            try await page.load(url)
            return ["url": page.address]
        case .url(let id):
            return ["url": try self.page(id).address]
        case .signIn(let id):
            // Kept on its sign-in page for the sheet; the import that asked ends next and says so.
            signInPages[store] = pages.removeValue(forKey: id)
            return [String: Any]()
        case .close(let id):
            pages.removeValue(forKey: id)?.close()
            return [String: Any]()
        case .progress(let line):
            progress?(line)
            return [String: Any]()
        case .storeGet(let names):
            return StoreImports.shared.values(names)
        case .storeSet(let values):
            try StoreImports.shared.setValues(values)
            return [String: Any]()
        }
    }

    private func page(_ id: Int) throws -> StorePage {
        guard let page = pages[id] else { throw EngineRefusal("That page is closed.") }
        return page
    }
}

/// The engine page's message handler, holding the engine weakly (the content controller keeps its handlers).
@MainActor
private final class EngineMessages: NSObject, WKScriptMessageHandlerWithReply {
    weak var engine: StoreEngine?
    init(_ engine: StoreEngine) { self.engine = engine }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) async -> (Any?, String?) {
        guard let engine else { return (nil, OriginBoundBridge.refused) }
        return await engine.answer(message)
    }
}

/// The engine page stays on its own page: nothing else ever loads in it.
@MainActor
final class EngineNavigation: NSObject, WKNavigationDelegate {
    static let shared = EngineNavigation()

    nonisolated static func allows(_ url: URL?) -> Bool {
        guard let url else { return false }
        return url.scheme == StoreEngine.scheme && url.host == "app" && url.path == "/engine.html"
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction) async -> WKNavigationActionPolicy {
        Self.allows(navigationAction.request.url) && navigationAction.targetFrame?.isMainFrame == true ? .allow : .cancel
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { StoreEngine.shared.engineLoaded(nil) }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { StoreEngine.shared.engineLoaded(error) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        StoreEngine.shared.engineLoaded(error)
    }
}

/// Serves the engine page and the importers from the app's bundle (`StoreEngine/` in the built app), nothing else.
@MainActor
final class EngineFiles: NSObject, WKURLSchemeHandler {
    nonisolated static let files: Set<String> = Set(["engine.html", "engine.js"]).union(
        ["util", "stores", "amazon", "target", "costco", "carta"].map { "importers/\($0).js" })
    nonisolated static let policy = "default-src 'none'; script-src runway-engine:; base-uri 'none'; form-action 'none'"

    /// The bundled file a `runway-engine://app/...` address names, if it is one the engine page may load.
    nonisolated static func file(for url: URL?) -> String? {
        guard let url, url.scheme == StoreEngine.scheme, url.host == "app", url.query == nil else { return nil }
        let name = String(url.path.drop(while: { $0 == "/" }))
        return files.contains(name) ? name : nil
    }

    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        guard let url = urlSchemeTask.request.url, let name = Self.file(for: url), let data = StoreEngine.bundled(name) else {
            urlSchemeTask.didFailWithError(URLError(.fileDoesNotExist))
            return
        }
        let type = name.hasSuffix(".html") ? "text/html; charset=utf-8" : "text/javascript; charset=utf-8"
        let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: [
            "Content-Type": type, "Content-Security-Policy": Self.policy, "Cache-Control": "no-store",
        ])!
        urlSchemeTask.didReceive(response)
        urlSchemeTask.didReceive(data)
        urlSchemeTask.didFinish()
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {}
}

// MARK: - The engine page's requests

/// The importers' in-page functions (`PAGE_COMMANDS` in `importers/page.js`) and the world each runs in.
enum PageCommand: String, CaseIterable {
    case html, fetch, go, discover, calls, look, costcoState, costcoFetch

    /// Target's two read the page's own JavaScript state (its cookie, its list of requests): the page's world
    /// (a browser's MAIN). The rest run in a world of the app's own (a browser's ISOLATED).
    var inPageWorld: Bool { self == .discover || self == .calls }
    /// The commands whose first argument is an address to fetch or go to.
    var takesAddress: Bool { self == .fetch || self == .go || self == .costcoFetch }
}

/// One request from the engine page, checked. Anything not listed, or an address `StoreRules` refuses, is refused here.
enum EngineRequest {
    case runway(path: String, body: [String: Any])
    case open(URL)
    case run(page: Int, command: PageCommand, args: [Any])
    case navigate(page: Int, url: URL)
    case url(page: Int)
    case signIn(page: Int)
    case close(page: Int)
    case progress(String)
    case storeGet([String])
    case storeSet([String: Any])

    static func parse(_ body: Any, store: StoreID) throws -> EngineRequest {
        guard let message = body as? [String: Any], let op = message["op"] as? String else { throw EngineRefusal("Not a request.") }
        func page() throws -> Int {
            guard let id = message["page"] as? Int else { throw EngineRefusal("No page.") }
            return id
        }
        func address() throws -> URL {
            guard let text = message["url"] as? String, let url = StoreRules.storeURL(text, for: store) else {
                throw EngineRefusal("Runway won't open that address: it isn't \(store.name)'s.")
            }
            return url
        }
        switch op {
        case "runway":
            guard let path = message["path"] as? String, RunwayExt.allows(path) else { throw EngineRefusal("Runway won't call that address.") }
            guard let body = message["body"] as? [String: Any], JSONSerialization.isValidJSONObject(body) else {
                throw EngineRefusal("Not something to send to Runway.")
            }
            return .runway(path: path, body: body)
        case "open":
            return .open(try address())
        case "navigate":
            return .navigate(page: try page(), url: try address())
        case "run":
            guard let name = message["cmd"] as? String, let command = PageCommand(rawValue: name) else {
                throw EngineRefusal("Not something the app runs in a store's page.")
            }
            let args = message["args"] as? [Any] ?? []
            if command.takesAddress {
                guard let first = args.first as? String, StoreRules.storeURL(first, for: store) != nil else {
                    throw EngineRefusal("Runway won't read that address: it isn't \(store.name)'s.")
                }
            }
            return .run(page: try page(), command: command, args: args)
        case "url":
            return .url(page: try page())
        case "signIn":
            return .signIn(page: try page())
        case "close":
            return .close(page: try page())
        case "progress":
            return .progress(String((message["message"] as? String ?? "").prefix(300)))
        case "storeGet":
            return .storeGet((message["keys"] as? [String] ?? []).filter(StoreImports.valueNames.contains))
        case "storeSet":
            guard let values = message["values"] as? [String: Any] else { throw EngineRefusal("Nothing to keep.") }
            return .storeSet(values)
        default:
            throw EngineRefusal("Not a request the app answers.")
        }
    }
}

// MARK: - Runway

/// The engine's `runway(path, body)`: a POST to the person's own Runway, at `/api/ext/...` only, with the app's access token.
enum RunwayExt {
    static let timeout: TimeInterval = 120

    /// `/api/ext/` and a plain path after it: no query, no `..`, no second slash run, nothing to send it to another host.
    static func allows(_ path: String) -> Bool {
        guard path.hasPrefix("/api/ext/"), !path.contains(".."), !path.contains("//") else { return false }
        let route = path.dropFirst("/api/ext/".count)
        return !route.isEmpty && route.allSatisfy { $0.isASCII && ($0.isLowercase || $0.isNumber || $0 == "/" || $0 == "_" || $0 == "-") }
    }

    static func request(server: URL, path: String, body: [String: Any], token: String?) throws -> URLRequest {
        guard allows(path) else { throw EngineRefusal("Runway won't call that address.") }
        var base = server.absoluteString
        while base.hasSuffix("/") { base.removeLast() }
        guard let url = URL(string: base + path), Endpoints.origin(url) == Endpoints.origin(server) else {
            throw EngineRefusal("Runway won't call that address.")
        }
        var request = URLRequest(url: url, timeoutInterval: timeout)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("1", forHTTPHeaderField: ServerClient.appHeader)
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        return request
    }

    /// Its own session: no cookies, no cache, and a redirect is never followed (the token and the page only ever go to the
    /// address the app signed in to); a redirect comes back as its 3xx, which the importer reports as Runway's answer.
    static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.urlCache = nil
        configuration.timeoutIntervalForResource = timeout
        return URLSession(configuration: configuration, delegate: RedirectRefuser(), delegateQueue: nil)
    }()

    /// `{status, data}` for engine.js's `runway()`: the status, and Runway's JSON object (empty if it answered something else).
    static func post(_ request: URLRequest) async throws -> [String: Any] {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw ServerError.notRunway }
        return ["status": http.statusCode, "data": (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [String: Any]()]
    }
}

extension RunwayExt {
    /// engine.js's `runway(path, body)`: the POST with the app's token. Only Runway's refusal of the app's own token is worth a
    /// renewal (each one rotates the refresh token), and only one; a Runway that doesn't take the app's token on /api/ext/ yet
    /// answers with the extension's key refusal, which goes back as it is (engine.js says Runway needs an update). A refused
    /// sign-in (the token, or its renewal) is the end of the app's sign-in: `signedOut` tells the shell, which handles it as it
    /// does a refused web page. The defaults are the live ones; the tests pass fakes.
    static func call(path: String, body: [String: Any],
                     credentials: () async throws -> (server: URL, token: String?) = { try await ServerSession.shared.importCredentials() },
                     renew: (String) async throws -> String = { try await ServerSession.shared.renewedAccessToken(replacing: $0) },
                     post: (URLRequest) async throws -> [String: Any] = { try await RunwayExt.post($0) },
                     signedOut: () -> Void = { StoreEngine.reportSignInEnded() }) async throws -> [String: Any] {
        do {
            let (server, token) = try await credentials()
            // Runway takes the app's store imports only with its sign-in (its access token): a Runway without one refuses them.
            guard let token else { throw EngineRefusal("Store imports from the app need a Runway with sign-in turned on.") }
            let reply = try await post(try request(server: server, path: path, body: body, token: token))
            guard refusedAppToken(reply) else { return reply }
            return try await post(try request(server: server, path: path, body: body, token: try await renew(token)))
        } catch ServerError.signedOut {
            signedOut()
            throw EngineRefusal("Sign in to Runway again.")
        }
    }

    /// Runway refused the app's access token itself (#662's 401 for an app token carries `login`), as opposed to a Runway that
    /// reads every bearer as the extension's key.
    static func refusedAppToken(_ reply: [String: Any]) -> Bool {
        guard reply["status"] as? Int == 401, let data = reply["data"] as? [String: Any] else { return false }
        return data["login"] != nil
    }

    /// When Runway last imported each store in full, by any means (`POST /api/ext/status`'s `last`): so a store the browser
    /// extension imported this morning isn't imported again by the app. Empty if Runway can't be asked or doesn't say.
    static func lastImports() async -> [StoreID: Date] {
        guard let credentials = try? await ServerSession.shared.importCredentials(), let token = credentials.token,
              let request = try? request(server: credentials.server, path: "/api/ext/status", body: [:], token: token),
              let reply = try? await post(request), reply["status"] as? Int == 200,
              let data = reply["data"] as? [String: Any], let last = data["last"] as? [String: Any] else { return [:] }
        return parseLast(last)
    }

    /// `last`: a store's time as ISO 8601 with the server's UTC offset ("2026-12-07T09:00:00-06:00"), Carta's as a date
    /// ("2026-12-07", read as that day's start here), or null. Anything else is left out.
    static func parseLast(_ last: [String: Any]) -> [StoreID: Date] {
        var out: [StoreID: Date] = [:]
        let withOffset = ISO8601DateFormatter()
        withOffset.formatOptions = [.withInternetDateTime]
        let withFraction = ISO8601DateFormatter()
        withFraction.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let day = DateFormatter()
        day.calendar = Calendar(identifier: .gregorian)
        day.locale = Locale(identifier: "en_US_POSIX")
        day.dateFormat = "yyyy-MM-dd"
        for store in StoreID.allCases {
            guard let text = last[store.rawValue] as? String else { continue }
            let date = store == .carta && text.count == 10 ? day.date(from: text)
                : withOffset.date(from: text) ?? withFraction.date(from: text)
            if let date { out[store] = date }
        }
        return out
    }
}

final class RedirectRefuser: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

// MARK: - A store's page

/// What a store's web view is for: the pages the store's importer loads, out of sight, or the person's sign-in, in the sheet.
enum StorePagePurpose: CaseIterable { case importer, signIn }

/// How a store's pages are asked for and laid out. Amazon's phone pages have none of the order details Runway can read, so its
/// importer opens Amazon as a desktop browser would: WebKit's desktop content mode (with WebKit's own user agent for it), in a
/// web view as wide as a desktop window. Its sign-in is a phone page like every other store's: a desktop page squeezed on to a
/// phone isn't a sign-in people can use. A web view keeps one layout for as long as it lives, so an importer's desktop page is
/// never the one in the sheet (`StoreSignInPresenter.page`).
enum StoreLayout {
    case phone, desktop

    static func of(_ store: StoreID, for purpose: StorePagePurpose) -> StoreLayout {
        store == .amazon && purpose == .importer ? .desktop : .phone
    }

    /// The web view's size while it is out of sight; in the sheet it has the sheet's.
    var size: CGSize {
        switch self {
        case .phone: return CGSize(width: 390, height: 844)
        case .desktop: return CGSize(width: 1280, height: 800)
        }
    }

    /// Asks WebKit for this layout in one navigation. `.recommended` is what WebKit does unasked: the phone page, on an iPhone.
    @MainActor
    func ask(_ preferences: WKWebpagePreferences) {
        preferences.preferredContentMode = self == .desktop ? .desktop : .recommended
    }
}

/// One store page: a web view with the store's own website data store, kept to the store's site.
@MainActor
final class StorePage: NSObject, WKNavigationDelegate, WKUIDelegate {
    let store: StoreID
    let layout: StoreLayout
    let webView: WKWebView
    /// Called after each page load finishes (the sign-in sheet watches for the page past the sign-in).
    var onLoad: ((URL?) -> Void)?
    /// Called when a page fails to load (offline, a timeout, a certificate WebKit refuses): the sign-in sheet says so.
    var onFail: (() -> Void)?
    private var waiters: [LoadWaiter] = []

    /// Target's busy orders page fills WebKit's default list of the requests it made (a browser's extension would watch them with
    /// webRequest instead): a longer list, on target.com only. Nothing else is put in a store's page.
    static let longerRequestList = """
    try { if (location.hostname === "www.target.com") performance.setResourceTimingBufferSize(2000); } catch (_) {}
    """

    /// Whether the page is Amazon's robot check or its sign-in form, whatever its address: by the marks Runway knows them by in
    /// the pages an import sends it (`_amazon_blocked` in runway/domain/retail/parsers/amazon.py; change them together).
    static let askingPage = #"""
    const html = document.documentElement.outerHTML.slice(0, 200000);
    return /\/errors\/validateCaptcha|captchacharacters|<title>[^<]*Robot Check/i.test(html)
        || /<form[^>]+name=['"]signIn['"]|id=['"]ap_email['"]/.test(html);
    """#

    init(store: StoreID, for purpose: StorePagePurpose = .importer) {
        self.store = store
        layout = StoreLayout.of(store, for: purpose)
        let configuration = WebDataStores.configuration(named: store.dataStoreName)
        if store == .target {
            configuration.userContentController.addUserScript(WKUserScript(
                source: Self.longerRequestList, injectionTime: .atDocumentStart, forMainFrameOnly: true, in: StoreEngine.importWorld))
        }
        // The store sees an ordinary Safari, on an iPhone or (Amazon's importer) a Mac: WebKit's own user agent for the layout
        // each navigation asks for, nothing of Runway's in it.
        webView = WKWebView(frame: CGRect(origin: .zero, size: layout.size), configuration: configuration)
        super.init()
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        if #available(iOS 16.4, *) { webView.isInspectable = false }
    }

    var address: String { webView.url?.absoluteString ?? "" }

    /// Puts the page out of sight in the app's window for the importer to work in, at its layout's size.
    func goOffscreen() { OffscreenHost.add(webView, size: layout.size) }

    func load(_ url: URL) async throws {
        guard StoreRules.storeURL(url.absoluteString, for: store) != nil else { throw EngineRefusal("Runway won't open that address.") }
        let waiter = LoadWaiter()
        waiters.append(waiter)
        webView.load(URLRequest(url: url))
        do {
            try await waiter.wait(timeout: StoreEngine.loadTimeout)
        } catch is LoadTimeout {
            throw EngineRefusal("The store's page took too long to load.")
        }
    }

    func run(_ command: PageCommand, args: [Any], pageScript: String) async throws -> Any {
        let body = pageScript + "\nreturn await PAGE_COMMANDS[runwayCommand][0](...runwayArgs);"
        let world = command.inPageWorld ? WKContentWorld.page : StoreEngine.importWorld
        let view = webView
        do {
            return try await withDeadline(StoreEngine.pageCallTimeout) {
                try await view.callAsyncJavaScript(body, arguments: ["runwayCommand": command.rawValue, "runwayArgs": args],
                                                   in: nil, contentWorld: world) ?? NSNull()
            }
        } catch is LoadTimeout {
            throw EngineRefusal("The store's page stopped answering.")
        } catch {
            // The page went elsewhere while it worked (a redirect, a sign-in), or the function itself failed.
            throw EngineRefusal("The store's page moved on.")
        }
    }

    /// Whether Amazon is still asking the person something here (`askingPage`), nil if the page can't say. Only the answer
    /// leaves the page.
    func isAsking() async -> Bool? {
        let view = webView
        return try? await withDeadline(StoreEngine.pageCallTimeout) { () async throws -> Bool? in
            try await view.callAsyncJavaScript(Self.askingPage, arguments: [:], in: nil, contentWorld: StoreEngine.importWorld) as? Bool
        }
    }

    func close() {
        for waiter in waiters { waiter.fail(EngineRefusal("closed")) }
        waiters.removeAll()
        onLoad = nil
        onFail = nil
        webView.stopLoading()
        webView.navigationDelegate = nil
        webView.uiDelegate = nil
        webView.removeFromSuperview()
    }

    // The store's own site only, in the main frame: a link or redirect anywhere else is not followed. Frames inside a store's
    // page (a robot check, a payment form) are the store's business. Each navigation is asked for in the page's layout, a
    // redirect or a link too (WebKit ignores that for a frame). WebKit calls this one instead of the delegate method without
    // `preferences`, so there is only this one.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 preferences: WKWebpagePreferences) async -> (WKNavigationActionPolicy, WKWebpagePreferences) {
        layout.ask(preferences)
        let allowed = StoreNavigation.allows(navigationAction.request.url, mainFrame: navigationAction.targetFrame?.isMainFrame ?? true,
                                             download: navigationAction.shouldPerformDownload, store: store)
        return (allowed ? .allow : .cancel, preferences)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse) async -> WKNavigationResponsePolicy {
        navigationResponse.canShowMIMEType ? .allow : .cancel   // no downloads
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let done = waiters
        waiters.removeAll()
        for waiter in done { waiter.done() }
        onLoad?(webView.url)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { failed(error) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { failed(error) }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { failed(EngineRefusal("The store's page stopped.")) }

    private func failed(_ error: Error) {
        // A load replaced by the next one (a redirect, the page moving on) isn't a failure: the next load finishes it.
        if (error as NSError).domain == NSURLErrorDomain, (error as NSError).code == NSURLErrorCancelled { return }
        let done = waiters
        waiters.removeAll()
        for waiter in done { waiter.fail(EngineRefusal("The store's page didn't load.")) }
        if Self.isLoadFailure(error) { onFail?() }
    }

    /// Whether a failed navigation is one to tell the person about: not a load replaced by the next one, and not a link off the
    /// store's site that the app declined (WebKit's "frame load interrupted by policy change", 102).
    nonisolated static func isLoadFailure(_ error: Error) -> Bool {
        let error = error as NSError
        if error.domain == NSURLErrorDomain, error.code == NSURLErrorCancelled { return false }
        if error.domain == "WebKitErrorDomain", error.code == 102 { return false }
        return true
    }

    /// A link that opens a new window opens here instead, if it is on the store's site.
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, StoreRules.onSite(url, of: store) { webView.load(navigationAction.request) }
        return nil
    }
}

/// Which loads a store's web view lets through.
enum StoreNavigation {
    static func allows(_ url: URL?, mainFrame: Bool, download: Bool, store: StoreID) -> Bool {
        if download { return false }
        guard mainFrame else { return true }
        guard let url else { return false }
        return url.absoluteString == "about:blank" || StoreRules.onSite(url, of: store)
    }
}

// MARK: - Helpers

/// Waits for a page load, or fails after a timeout.
@MainActor
final class LoadWaiter {
    private var continuation: CheckedContinuation<Void, Error>?
    private var result: Result<Void, Error>?

    func wait(timeout: TimeInterval) async throws {
        if let result { return try result.get() }
        let timer = Task { @MainActor [weak self] in
            try await Task.sleep(nanoseconds: UInt64(timeout * 1_000_000_000))
            self?.fail(LoadTimeout())
        }
        defer { timer.cancel() }
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            if let result { continuation.resume(with: result) } else { self.continuation = continuation }
        }
    }

    func done() { settle(.success(())) }
    func fail(_ error: Error) { settle(.failure(error)) }

    private func settle(_ outcome: Result<Void, Error>) {
        guard result == nil else { return }
        result = outcome
        continuation?.resume(with: outcome)
        continuation = nil
    }
}

struct LoadTimeout: Error {}

/// Resumes a continuation once; later calls are ignored (an import that ends after it was cancelled).
@MainActor
final class Once<Value> {
    private var continuation: CheckedContinuation<Value, Never>?
    init(_ continuation: CheckedContinuation<Value, Never>) { self.continuation = continuation }
    func resume(_ value: Value) {
        continuation?.resume(returning: value)
        continuation = nil
    }
}

/// The work's result, or `LoadTimeout` once `seconds` have passed without one (the work is left to finish on its own: a
/// call into a web page can't be called back).
@MainActor
func withDeadline<T>(_ seconds: TimeInterval, _ work: @escaping @MainActor () async throws -> T) async throws -> T {
    let result: Result<T, Error> = await withCheckedContinuation { (continuation: CheckedContinuation<Result<T, Error>, Never>) in
        let once = Once(continuation)
        let timer = Task { @MainActor in
            try await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
            once.resume(.failure(LoadTimeout()))
        }
        Task { @MainActor in
            do { once.resume(.success(try await work())) } catch { once.resume(.failure(error)) }
            timer.cancel()
        }
    }
    return try result.get()
}

/// Where the engine and the stores' pages live while they work: in the app's window (WebKit slows a web view that isn't),
/// out of sight to the left of the screen, not touchable and hidden from VoiceOver. A page wider than the container (a desktop
/// one) reaches past it, still far off the screen.
@MainActor
enum OffscreenHost {
    static let container: UIView = {
        let view = UIView(frame: CGRect(origin: CGPoint(x: -10_000, y: 0), size: StoreLayout.phone.size))
        view.isUserInteractionEnabled = false
        view.accessibilityElementsHidden = true
        return view
    }()

    static func add(_ view: UIView, size: CGSize = StoreLayout.phone.size) {
        if container.window == nil, let window = keyWindow {
            window.addSubview(container)
            window.sendSubviewToBack(container)
        }
        view.frame = CGRect(origin: .zero, size: size)
        container.addSubview(view)
    }

    static var keyWindow: UIWindow? {
        UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows).first(where: \.isKeyWindow)
    }
}
