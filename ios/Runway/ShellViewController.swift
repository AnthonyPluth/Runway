import Capacitor
import SwiftUI
import WebKit

/// Capacitor's bridge view controller, loading the person's own Runway instead of bundled files.
final class ShellViewController: CAPBridgeViewController {
    static var serverURL: URL?

    /// The native bridges the web app can call (`WebBridge`), each answering only the main frame of `serverURL`: the Stores
    /// card's `runwayStores` (`StoresBridge`) and Which card?'s `runwayLocation` (`LocationBridge`).
    @MainActor static var bridges: () -> [WebBridge] = { [StoresBridge(), LocationBridge(source: PhoneLocation())] }

    /// Cancels off-server navigations once the page has reported its Sign out, instead of Capacitor opening them in Safari.
    let navigationGuard = NavigationGuard()

    override func instanceDescriptor() -> InstanceDescriptor {
        let descriptor = super.instanceDescriptor()
        descriptor.handleApplicationNotifications = false
        if let url = Self.serverURL {
            descriptor.serverURL = url.absoluteString
            // Only the server's own pages open in the web view; Capacitor hands any other address to Safari (but not after the
            // page's Sign out: NavigationGuard).
            if let host = url.host { descriptor.allowedNavigationHostnames = [host] }
        }
        return descriptor
    }

    override func capacitorDidLoad() {
        bridge?.registerPluginInstance(navigationGuard)
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        NotificationCenter.default.addObserver(self, selector: #selector(reloadPage(_:)), name: .reloadWebView, object: nil)
    }

    /// The web session was renewed after the page was refused: load the page again with the new cookie.
    @objc private func reloadPage(_ note: Notification) {
        DispatchQueue.main.async { [weak self] in self?.webView?.reload() }
    }

    override func webView(with frame: CGRect, configuration: WKWebViewConfiguration) -> WKWebView {
        let handler = UnauthorizedHandler { [weak self] in self?.navigationGuard.signedOut = true }
        configuration.userContentController.add(handler, name: UnauthorizedReport.handlerName)
        configuration.userContentController.addUserScript(
            WKUserScript(source: UnauthorizedReport.script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        if let server = Self.serverURL {
            for bridge in Self.bridges() {
                OriginBoundBridge.install(bridge, server: server, on: configuration.userContentController)
            }
        }
        let webView = super.webView(with: frame, configuration: configuration)
        webView.allowsBackForwardNavigationGestures = true
        // The Stores card hears of every change to the store imports while the page is the person's own server.
        StoreImports.shared.onChange = { [weak webView] status in StoresEvent.send(status, to: webView, server: Self.serverURL) }
        return webView
    }
}

struct Shell: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> ShellViewController { ShellViewController() }
    func updateUIViewController(_ controller: ShellViewController, context: Context) {}
}
