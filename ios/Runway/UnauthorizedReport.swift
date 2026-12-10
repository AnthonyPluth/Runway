import WebKit

extension Notification.Name {
    /// The page reported the end of its web session; the object is a `WebSessionReport`.
    static let webViewUnauthorized = Notification.Name("RunwayWebViewUnauthorized")
    /// The web session was renewed after a refusal: the shell reloads the page.
    static let reloadWebView = Notification.Name("RunwayReloadWebView")
}

/// What the page's web session says, reported to the shell by a script injected into the main frame: a 401 from the web app's own
/// `/api/` (its cookie expired, or the app's grant was revoked: the shell renews first, `WebSessionReport.refused`), a successful
/// `/auth/logout` (the web app's own Sign out, which the server answers 200) or the main frame showing `/auth/signed-out` (where
/// Sign out lands when the provider has no sign-out page of its own). On a Sign out the shell signs out natively (revoking the
/// refresh token) instead of keeping tokens that would silently sign the person in again at the next launch. A 423 (the app
/// lock) is not reported. The script also cancels the web app's `runway:signed-out` event, so on a 401 the page doesn't go to
/// the provider's sign-in (which would open in Safari); the shell decides instead.
enum UnauthorizedReport {
    static let handlerName = "runwayUnauthorized"

    static let script = """
    (function () {
      window.addEventListener("runway:signed-out", function (e) { e.preventDefault(); });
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
        window.webkit.messageHandlers.\(handlerName).postMessage({ status: status, path: path, page: performance.timeOrigin });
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
        report(body: body, scheme: scheme, host: host, port: port, server: server, isMainFrame: isMainFrame) != nil
    }

    /// What a message from the page says, or nil when it is not one the shell acts on.
    static func report(body: Any, scheme: String, host: String, port: Int, server: URL?, isMainFrame: Bool) -> WebSessionReport? {
        guard BridgeOrigin.allows(scheme: scheme, host: host, port: port, isMainFrame: isMainFrame, server: server) else { return nil }
        guard let fields = body as? [String: Any],
              let status = fields["status"] as? Int,
              let path = fields["path"] as? String else { return nil }
        if status == 401 {
            // performance.timeOrigin: when the reporting page started loading, in milliseconds since 1970.
            let started = (fields["page"] as? Double).map { Date(timeIntervalSince1970: $0 / 1000) }
            return path == "/api" || path.hasPrefix("/api/") ? .refused(pageStarted: started) : nil
        }
        return (200..<300).contains(status) && signOutPaths.contains(path) ? .signedOut : nil
    }

    /// The web app's Sign out (`POST /auth/logout`) and the page it lands on when the provider has no sign-out page.
    static let signOutPaths: Set<String> = ["/auth/logout", "/auth/signed-out"]
}

/// What the page told the shell about its web session.
enum WebSessionReport: Equatable {
    /// The web app's own `/api/` answered 401: the web session is gone, which may only mean its cookie expired while the app
    /// was in the background. The shell renews it first (`ServerSession.recoverWebSession`) and signs out only if that is refused.
    /// `pageStarted` is when the reporting page started loading, so a late 401 from the page that was showing before a renewal
    /// isn't taken for a refusal of the renewed session.
    case refused(pageStarted: Date?)
    /// The person signed out in the web app: the shell signs out at once.
    case signedOut
}

final class UnauthorizedHandler: NSObject, WKScriptMessageHandler {
    /// Told at once, on the main thread, of the page's Sign out, before the page can go on to the provider's sign-out page
    /// (`NavigationGuard`); the report below takes a few hops to reach the app.
    private let onSignOut: @MainActor () -> Void

    init(onSignOut: @escaping @MainActor () -> Void = {}) {
        self.onSignOut = onSignOut
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        let origin = message.frameInfo.securityOrigin
        let scheme = origin.`protocol`
        let host = origin.host
        let port = origin.port
        let isMain = message.frameInfo.isMainFrame
        let body = message.body
        // Checked against the server the web view loaded; this only stops navigations, so it needn't wait for the session.
        if UnauthorizedReport.report(body: body, scheme: scheme, host: host, port: port, server: ShellViewController.serverURL,
                                     isMainFrame: isMain) == .signedOut {
            MainActor.assumeIsolated { onSignOut() }
        }
        Task {
            let server = await ServerSession.shared.server
            guard let report = UnauthorizedReport.report(body: body, scheme: scheme, host: host, port: port, server: server, isMainFrame: isMain) else {
                return
            }
            await MainActor.run { NotificationCenter.default.post(name: .webViewUnauthorized, object: report) }
        }
    }
}
