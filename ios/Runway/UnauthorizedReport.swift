import WebKit

extension Notification.Name {
    static let webViewUnauthorized = Notification.Name("RunwayWebViewUnauthorized")
}

/// A 401 from the web app's own `/api/` means the server ended the web session (the app's grant was revoked, or the person
/// signed out elsewhere). This script, injected into the main frame, reports such answers to the shell, which then signs out
/// instead of leaving the web app on a sign-in page it can't finish inside the app. A 423 (the app lock) is not reported.
enum UnauthorizedReport {
    static let handlerName = "runwayUnauthorized"

    static let script = """
    (function () {
      var report = function (status, url) {
        if (status !== 401) { return; }
        var path;
        try {
          var parsed = new URL(url, location.href);
          if (parsed.origin !== location.origin) { return; }
          path = parsed.pathname;
        } catch (e) { return; }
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
              let status = fields["status"] as? Int, status == 401,
              let path = fields["path"] as? String else { return false }
        return path == "/api" || path.hasPrefix("/api/")
    }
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
