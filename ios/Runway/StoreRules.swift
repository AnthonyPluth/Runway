import Foundation

/// The stores the app imports from, as the browser extension knows them (`extension/background.js`'s RETAILERS).
enum StoreID: String, CaseIterable, Codable, Sendable {
    case amazon, target, costco, carta

    var name: String {
        switch self {
        case .amazon: return "Amazon"
        case .target: return "Target"
        case .costco: return "Costco"
        case .carta: return "Carta"
        }
    }

    /// The site a store's web views may show: this domain and its subdomains, over https. Its sign-in pages are on it too
    /// (Amazon's /ap/signin, Target's login, signin.costco.com, Carta's login.app.carta.com).
    var domain: String {
        switch self {
        case .amazon: return "amazon.com"
        case .target: return "target.com"
        case .costco: return "costco.com"
        case .carta: return "carta.com"
        }
    }

    /// Where "Sign in" opens: a page behind the store's sign-in, which sends a signed-out person to it and comes back after.
    var signInStart: URL {
        switch self {
        case .amazon: return URL(string: "https://www.amazon.com/cpe/yourpayments/transactions")!
        case .target: return URL(string: "https://www.target.com/orders")!
        case .costco: return URL(string: "https://www.costco.com/OrderStatusCmd")!
        case .carta: return URL(string: "https://app.carta.com/")!
        }
    }

    /// The name of the store's own website data store (`WebDataStores`): its cookies and storage, kept apart from Runway's
    /// web view and from every other store's.
    var dataStoreName: String { "store.\(rawValue)" }
}

/// The extension's address rules (`extension/stores.js`), for the app's side of every store request. The engine page checks
/// each address with the extension's own `storeUrl` first; the app checks again here, so a Runway reply (or a store page)
/// can never point a store's web view, or a request carrying its sign-in, anywhere else. `Tests/StoreURLCases.json` holds
/// the cases both sides are tested against.
enum StoreRules {
    /// `storeUrl`'s hosts.
    static let hosts: Set<String> = ["www.amazon.com", "www.target.com", "api.target.com", "www.costco.com", "ecom-api.costco.com", "carta.com"]

    /// `storeUrl`: https, no user or password, on one of the stores' own hosts (any `*.carta.com`). Nil for anything else.
    static func storeURL(_ text: String) -> URL? {
        guard let url = URL(string: text), let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https", components.user == nil, components.password == nil,
              let host = components.host?.lowercased(), !host.isEmpty else { return nil }
        guard hosts.contains(host) || host.hasSuffix(".carta.com") else { return nil }
        return url
    }

    /// `storeUrl`, and on the given store's own site: the Amazon import never reads Carta with Amazon's sign-in.
    static func storeURL(_ text: String, for store: StoreID) -> URL? {
        guard let url = storeURL(text), onSite(url, of: store) else { return nil }
        return url
    }

    /// Whether a store's web view may show this page as its main frame: https on the store's domain or a subdomain of it.
    static func onSite(_ url: URL, of store: StoreID) -> Bool {
        guard url.scheme?.lowercased() == "https", url.user == nil, url.password == nil,
              let host = url.host?.lowercased() else { return false }
        return host == store.domain || host.hasSuffix("." + store.domain)
    }

    private static let signInPage = try! NSRegularExpression(
        pattern: #"(^|/)(ap|ax)/|sign-?in|sign-?on|log-?in|logon|logoff|log-?out|captcha|mfa|two-?factor|verif"#,
        options: [.caseInsensitive])

    /// `signedInAt`: a store page past its sign-in (on a store's host, and not its sign-in, two-step, robot check or
    /// signed-out page).
    static func signedIn(at url: URL?) -> Bool {
        guard let url, let checked = storeURL(url.absoluteString),
              let components = URLComponents(url: checked, resolvingAgainstBaseURL: false),
              let host = components.host?.lowercased() else { return false }
        let path = components.percentEncodedPath.isEmpty ? "/" : components.percentEncodedPath
        let text = host + path
        return signInPage.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) == nil
    }
}
