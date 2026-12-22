import WebKit

/// Whether the page in the web view may have the location: only one the server sent with `geolocation=(self)` in its
/// `Permissions-Policy`, which Runway does only while the store lookup is on with its credentials saved (`permissions_policy` in
/// runway/server/handler.py). WebKit doesn't hold a native bridge to that header, so `LocationBridge` asks here. Off until a page
/// says so, and each new page starts over.
@MainActor
final class PageLocation {
    private(set) var allowed = false
    private var next = false

    /// A main-frame navigation began. The page showing keeps its own answer until the new one replaces it.
    func started() { next = false }
    /// The new page's `Permissions-Policy`, nil without one.
    func answered(_ policy: String?) { next = Self.allows(policy) }
    /// The new page replaced the old one. A page shown again without asking the server has no answer, so it isn't allowed.
    func committed() {
        allowed = next
        next = false
    }

    /// Whether a `Permissions-Policy` gives the page itself the location, and says nothing else about it.
    nonisolated static func allows(_ policy: String?) -> Bool {
        let entries = (policy ?? "").split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces).lowercased() }
            .filter { $0 == "geolocation" || $0.hasPrefix("geolocation=") }
        return !entries.isEmpty && entries.allSatisfy { $0 == "geolocation=(self)" }
    }
}

/// The web view's navigation delegate: tells `PageLocation` about each page, and passes everything on to Capacitor's own delegate,
/// which doesn't look at a page's headers.
@MainActor
final class PageNavigation: NSObject, WKNavigationDelegate {
    private let page: PageLocation
    private nonisolated(unsafe) let capacitor: NSObject & WKNavigationDelegate   // set once, only read after

    init(page: PageLocation, passingOnTo capacitor: NSObject & WKNavigationDelegate) {
        self.page = page
        self.capacitor = capacitor
        super.init()
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        page.started()
        capacitor.webView?(webView, didStartProvisionalNavigation: navigation)
    }

    // Not the async form: Swift 6.4 crashes compiling an awaited call to an optional delegate method.
    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationResponsePolicy) -> Void) {
        if navigationResponse.isForMainFrame {
            page.answered((navigationResponse.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Permissions-Policy"))
        }
        // Capacitor's delegate decides, if it has a say (8.6.0's doesn't); otherwise what WebKit does when nobody decides.
        let asked: Void? = capacitor.webView?(webView, decidePolicyFor: navigationResponse, decisionHandler: decisionHandler)
        if asked == nil { decisionHandler(navigationResponse.canShowMIMEType ? .allow : .cancel) }
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        page.committed()
        capacitor.webView?(webView, didCommit: navigation)
    }

    // Every other delegate method goes to Capacitor's delegate as if it were the web view's own.
    nonisolated override func responds(to selector: Selector!) -> Bool {
        super.responds(to: selector) || capacitor.responds(to: selector)
    }

    nonisolated override func forwardingTarget(for selector: Selector!) -> Any? {
        capacitor.responds(to: selector) ? capacitor : super.forwardingTarget(for: selector)
    }
}
