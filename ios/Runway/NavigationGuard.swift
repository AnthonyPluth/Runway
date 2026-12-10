import Capacitor
import WebKit

/// Keeps the web app's Sign out inside the app. After `POST /auth/logout` the page goes to the provider's end-session page, another
/// host, which Capacitor would open in Safari (`allowedNavigationHostnames`) while the shell is still removing the web view. Once the
/// page has reported its Sign out (`UnauthorizedHandler`), a main-frame navigation off the server is cancelled instead. A plugin
/// because Capacitor asks plugins first (`shouldOverrideLoad`); it has no methods the page can call.
@objc(RunwayNavigationGuard)
final class NavigationGuard: CAPPlugin, CAPBridgedPlugin {
    let identifier = "RunwayNavigationGuard"
    let jsName = "RunwayNavigationGuard"
    let pluginMethods: [CAPPluginMethod] = []

    /// Set on the main thread when the page reports its Sign out; a new shell starts with a new guard.
    var signedOut = false

    override func shouldOverrideLoad(_ navigationAction: WKNavigationAction) -> NSNumber? {
        let cancel = MainActor.assumeIsolated {
            let isMainFrame = navigationAction.targetFrame?.isMainFrame ?? true
            return Self.cancels(navigationAction.request.url, isMainFrame: isMainFrame, server: ShellViewController.serverURL,
                                signedOut: signedOut)
        }
        // nil leaves the decision to Capacitor: the server's pages load, any other address opens in Safari.
        return cancel ? true : nil
    }

    /// Whether to cancel a navigation rather than let Capacitor decide: only after the Sign out, only the main frame (or a new
    /// window, which has no target frame), and only an address off the server's host.
    static func cancels(_ url: URL?, isMainFrame: Bool, server: URL?, signedOut: Bool) -> Bool {
        guard signedOut, isMainFrame else { return false }
        guard let host = url?.host, let serverHost = server?.host else { return true }
        return host.lowercased() != serverHost.lowercased()
    }
}
