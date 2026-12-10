import WebKit

extension Notification.Name {
    static let webViewUnauthorized = Notification.Name("RunwayWebViewUnauthorized")
}

/// The web session ended, so the app's sign-in must end too: a 401 from the web app's own `/api/` (the app's grant was revoked,
/// or the person signed out elsewhere), a successful `/auth/logout` (the web app's own Sign out, which the server answers 200),
/// or the main frame showing `/auth/signed-out` (where Sign out lands when the provider has no sign-out page of its own).
/// This script, injected into the main frame, reports those to the shell, which then signs out natively (revoking the refresh
/// token) instead of keeping tokens that would silently sign the person in again at the next launch. A 423 (the app lock) is
/// not reported.
enum UnauthorizedReport {
    static let handlerName = "runwayUnauthorized"

    static let script = """
    (function () {
      if (location.pathname === "/auth/signed-out") {
        window.webkit.messageHandlers.\(handlerName).postMessage({ status: 200, path: location.pathname });
      }
      var report = function (status, url) {
        var path;
        try {
          var parsed = new URL(url, location.href);
          if (parsed.origin !== location.origin) { return; }
          path = parsed.pathname;
        } catch (e) { return; }
        var apiRefused = status === 401 && (path === "/api" || path.indexOf("/api/") === 0);
        var signedOut = status >= 200 && status < 300 && path === "/auth/logout";
        if (!apiRefused && !signedOut) { return; }
        window.webkit.messageHandlers.\(handlerName).postMessage({ status: status, path: path });
      };
      var nativeFetch = window.fetch;
      window.fetch = function () {
        var args = arguments;
        return nativeFetch.apply(this, args).then(function (response) {
          report(response.status, response.url);
          return response;
        });
      };
      var nativeSend = XMLHttpRequest.prototype.send;
      XMLHttpRequest.prototype.send = function () {
        this.addEventListener("loadend", function () { report(this.status, this.responseURL); });
        return nativeSend.apply(this, arguments);
      };
    })();
    """

    static func isSessionEnded(body: Any, scheme: String, host: String, port: Int, server: URL?, isMainFrame: Bool) -> Bool {
        guard BridgeOrigin.allows(scheme: scheme, host: host, port: port, isMainFrame: isMainFrame, server: server) else { return false }
        guard let fields = body as? [String: Any],
              let status = fields["status"] as? Int,
              let path = fields["path"] as? String else { return false }
        if status == 401 { return path == "/api" || path.hasPrefix("/api/") }
        return (200..<300).contains(status) && signOutPaths.contains(path)
    }

    /// The web app's Sign out (`POST /auth/logout`) and the page it lands on when the provider has no sign-out page.
    static let signOutPaths: Set<String> = ["/auth/logout", "/auth/signed-out"]
}

final class UnauthorizedHandler: NSObject, WKScriptMessageHandler {
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        let origin = message.frameInfo.securityOrigin
        let scheme = origin.`protocol`
        let host = origin.host
        let port = origin.port
        let isMain = message.frameInfo.isMainFrame
        let body = message.body
        Task {
            let server = await ServerSession.shared.server
            guard UnauthorizedReport.isSessionEnded(body: body, scheme: scheme, host: host, port: port, server: server, isMainFrame: isMain) else {
                return
            }
            await MainActor.run { NotificationCenter.default.post(name: .webViewUnauthorized, object: nil) }
        }
    }
}
