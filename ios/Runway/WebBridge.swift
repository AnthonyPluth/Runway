import WebKit

/// Where a message from a web page may come from: only the main frame of the person's own server (same scheme, host and port).
/// Every native bridge the shell registers answers only such a frame, so a page from anywhere else (an embedded frame, a
/// redirect to another site, a store's sign-in page) gets nothing from the app.
enum BridgeOrigin {
    static func allows(scheme: String, host: String, port: Int, isMainFrame: Bool, server: URL?) -> Bool {
        guard isMainFrame, let server, let serverHost = server.host else { return false }
        let serverScheme = server.scheme?.lowercased() ?? ""
        return scheme.lowercased() == serverScheme
            && host.lowercased() == serverHost.lowercased()
            && effectivePort(port, scheme: scheme) == effectivePort(server.port ?? 0, scheme: serverScheme)
    }

    /// WebKit reports port 0 for a scheme's default port, and URL reports nil.
    static func effectivePort(_ port: Int, scheme: String) -> Int {
        if port != 0 { return port }
        switch scheme.lowercased() {
        case "https": return 443
        case "http": return 80
        default: return 0
        }
    }
}

/// A request the web app makes of the shell, answered with a reply (`window.webkit.messageHandlers.<name>.postMessage(...)`
/// returns a promise). Add one by conforming to this and listing it in `ShellViewController.bridges`; `OriginBoundBridge`
/// does the origin check, so a bridge only handles requests that already passed it.
@MainActor
protocol WebBridge: AnyObject {
    /// The message handler's name, as the web app calls it.
    var name: String { get }
    /// Answers one request. Throwing rejects the page's promise.
    func answer(_ body: Any) async throws -> Any?
}

/// Registers a `WebBridge` on a web view so it answers only the main frame of the server the shell loaded, and only while
/// that is still the signed-in server (`BridgeOrigin`).
@MainActor
final class OriginBoundBridge: NSObject, WKScriptMessageHandlerWithReply {
    static let refused = "Not available here."
    static let failed = "That request is not supported."

    private let bridge: WebBridge
    private let server: URL
    private let currentServer: @Sendable () async -> URL?

    init(_ bridge: WebBridge, server: URL, currentServer: @escaping @Sendable () async -> URL? = { await ServerSession.shared.server }) {
        self.bridge = bridge
        self.server = server
        self.currentServer = currentServer
    }

    static func install(_ bridge: WebBridge, server: URL, on controller: WKUserContentController) {
        controller.addScriptMessageHandler(OriginBoundBridge(bridge, server: server), contentWorld: .page, name: bridge.name)
    }

    /// Whether a message from this frame may be answered: the main frame of the loaded server, which is still the signed-in one.
    func accepts(scheme: String, host: String, port: Int, isMainFrame: Bool) async -> Bool {
        guard BridgeOrigin.allows(scheme: scheme, host: host, port: port, isMainFrame: isMainFrame, server: server),
              let live = await currentServer() else { return false }
        return Endpoints.canonical(live) == Endpoints.canonical(server)
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) async -> (Any?, String?) {
        let origin = message.frameInfo.securityOrigin
        guard await accepts(scheme: origin.`protocol`, host: origin.host, port: origin.port, isMainFrame: message.frameInfo.isMainFrame) else {
            return (nil, Self.refused)
        }
        do {
            return (try await bridge.answer(message.body), nil)
        } catch {
            return (nil, Self.failed)
        }
    }
}
