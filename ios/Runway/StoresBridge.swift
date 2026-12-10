import WebKit

/// The `runwayStores` bridge: the web app's Stores card (Settings, shown only in the app) asks for the stores' status and
/// starts sign-ins, imports and sign-outs. Registered through `OriginBoundBridge`, so it answers only the main frame of the
/// person's own Runway while it is the signed-in one; every answer is the status (`StoresStatus.json`).
@MainActor
final class StoresBridge: WebBridge {
    let name = "runwayStores"
    private let imports: StoreImports

    init(imports: StoreImports = .shared) { self.imports = imports }

    func answer(_ body: Any) async throws -> Any? {
        guard let message = body as? [String: Any], let op = message["op"] as? String else { throw EngineRefusal("Not a request.") }
        let store = (message["store"] as? String).flatMap(StoreID.init(rawValue:))
        switch op {
        case "status":
            _ = await imports.checkServer()
        case "signIn":
            guard let store else { throw EngineRefusal("Not a store.") }
            guard await imports.checkServer() else { break }
            await imports.signIn(store)
        case "import":
            guard let which = message["store"] as? String, which == "all" || store != nil else { throw EngineRefusal("Not a store.") }
            await imports.importNow(which)
        case "signOut":
            guard let store else { throw EngineRefusal("Not a store.") }
            await imports.signOut(store)
        case "setCartaEvery":
            guard let days = message["days"] as? Int, [1, 7, 30].contains(days) else { throw EngineRefusal("Not a choice.") }
            imports.setCartaEvery(days)
        default:
            throw EngineRefusal("Not a request.")
        }
        return imports.status.json
    }
}

/// Tells the web app the stores' status changed: a `runway-stores` event on its window, only while the main web view shows the
/// person's own server (the page it shows can't leave that host: `ShellViewController`).
enum StoresEvent {
    static let name = "runway-stores"
    static let script = "window.dispatchEvent(new CustomEvent(\"runway-stores\", { detail: detail }));"

    @MainActor
    static func send(_ status: StoresStatus, to webView: WKWebView?, server: URL?) {
        guard let webView, shows(webView.url, server: server) else { return }
        webView.callAsyncJavaScript(script, arguments: ["detail": status.json], in: nil, in: .page) { _ in }
    }

    static func shows(_ url: URL?, server: URL?) -> Bool {
        guard let url, let host = url.host else { return false }
        return BridgeOrigin.allows(scheme: url.scheme ?? "", host: host, port: url.port ?? 0, isMainFrame: true, server: server)
    }
}
