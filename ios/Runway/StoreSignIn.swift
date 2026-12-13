import UIKit
import WebKit

/// Shows a store's sign-in in a sheet: the store's own page, in its own web view (its own data store), where the person types
/// their password into the store's page as in Safari. The app never reads the page's fields; it only watches the address,
/// and once the page is past the sign-in (`StoreRules.signedIn(at:)`, the extension's `signedInAt`) the sheet closes itself
/// and the store's import starts again.
@MainActor
final class StoreSignInPresenter: SignInPresenting {
    static let shared = StoreSignInPresenter()

    private(set) var showing: StoreID?
    private weak var sheet: UIViewController?

    func present(_ store: StoreID) {
        guard showing == nil, let top = Self.topController() else { return }
        let page: StorePage
        if let kept = StoreEngine.shared.takeSignInPage(store) {
            page = kept
        } else {
            page = StorePage(store: store)
            page.webView.load(URLRequest(url: store.signInStart))
        }
        let controller = StoreSignInController(page: page) { [weak self] end in
            self?.showing = nil
            switch end {
            case .signedIn: StoreImports.shared.signedIn(store)
            case .closed(let loadFailed): StoreImports.shared.signInClosed(store, loadFailed: loadFailed)
            }
        }
        let navigation = UINavigationController(rootViewController: controller)
        navigation.presentationController?.delegate = controller
        showing = store
        sheet = navigation
        top.present(navigation, animated: true)
    }

    func dismiss() {
        (sheet as? UINavigationController)?.viewControllers.compactMap { $0 as? StoreSignInController }.first?.finish(.closed(loadFailed: false))
    }

    static func topController() -> UIViewController? {
        var top = OffscreenHost.keyWindow?.rootViewController
        while let presented = top?.presentedViewController { top = presented }
        return top
    }
}

/// The sheet: "Sign in to <store>", the address the page is on (so the person sees where they are typing), Close, and back and
/// forward for a sign-in that goes through more than one page. Plain system UI.
@MainActor
final class StoreSignInController: UIViewController, UIAdaptivePresentationControllerDelegate {
    /// How long a page past the sign-in must stay put before the sheet closes: a store's page can pass through an address that
    /// looks signed in on its way to its sign-in page.
    static let settle: UInt64 = 1_500_000_000

    enum End: Equatable {
        case signedIn
        /// Closed by the person; `loadFailed` when the last page they saw had failed to load.
        case closed(loadFailed: Bool)
    }

    private let page: StorePage
    private let completion: (End) -> Void
    private var finished = false
    private var loadFailed = false
    private let failure = UIStackView()
    private var watching: [NSKeyValueObservation] = []
    private let titleLabel = UILabel()
    private let hostLabel = UILabel()
    private lazy var back = UIBarButtonItem(image: UIImage(systemName: "chevron.backward"), primaryAction: UIAction { [weak self] _ in
        self?.page.webView.goBack()
    })
    private lazy var forward = UIBarButtonItem(image: UIImage(systemName: "chevron.forward"), primaryAction: UIAction { [weak self] _ in
        self?.page.webView.goForward()
    })

    init(page: StorePage, completion: @escaping (End) -> Void) {
        self.page = page
        self.completion = completion
        super.init(nibName: nil, bundle: nil)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("not used") }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        let webView = page.webView
        webView.removeFromSuperview()
        webView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(webView)
        NSLayoutConstraint.activate([
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            webView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            webView.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor),
        ])

        titleLabel.text = "Sign in to \(page.store.name)"
        titleLabel.font = .preferredFont(forTextStyle: .headline)
        titleLabel.adjustsFontForContentSizeCategory = true
        hostLabel.font = .preferredFont(forTextStyle: .caption1)
        hostLabel.adjustsFontForContentSizeCategory = true
        hostLabel.textColor = .secondaryLabel
        let stack = UIStackView(arrangedSubviews: [titleLabel, hostLabel])
        stack.axis = .vertical
        stack.alignment = .center
        navigationItem.titleView = stack
        navigationItem.rightBarButtonItem = UIBarButtonItem(systemItem: .close, primaryAction: UIAction { [weak self] _ in
            guard let self else { return }
            self.finish(.closed(loadFailed: self.loadFailed))
        })
        toolbarItems = [back, UIBarButtonItem(systemItem: .fixedSpace), forward, UIBarButtonItem(systemItem: .flexibleSpace)]
        navigationController?.isToolbarHidden = false

        watching = [
            webView.observe(\.url, options: [.initial]) { [weak self] view, _ in
                MainActor.assumeIsolated { self?.showAddress(view.url) }
            },
            webView.observe(\.canGoBack, options: [.initial]) { [weak self] view, _ in
                MainActor.assumeIsolated { self?.back.isEnabled = view.canGoBack }
            },
            webView.observe(\.canGoForward, options: [.initial]) { [weak self] view, _ in
                MainActor.assumeIsolated { self?.forward.isEnabled = view.canGoForward }
            },
        ]
        page.onLoad = { [weak self] url in self?.loaded(url) }
        page.onFail = { [weak self] in self?.showFailure(true) }

        // Offline, a timeout, a certificate WebKit refuses: say so, with Try again, instead of a blank sheet.
        let message = UILabel()
        message.text = "Couldn't load \(page.store.name)'s page. Check your connection and try again."
        message.font = .preferredFont(forTextStyle: .body)
        message.adjustsFontForContentSizeCategory = true
        message.numberOfLines = 0
        message.textAlignment = .center
        let retry = UIButton(configuration: .filled(), primaryAction: UIAction(title: "Try again") { [weak self] _ in self?.retry() })
        failure.addArrangedSubview(message)
        failure.addArrangedSubview(retry)
        failure.axis = .vertical
        failure.alignment = .center
        failure.spacing = 16
        failure.isHidden = true
        failure.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(failure)
        NSLayoutConstraint.activate([
            failure.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            failure.leadingAnchor.constraint(equalTo: view.layoutMarginsGuide.leadingAnchor),
            failure.trailingAnchor.constraint(equalTo: view.layoutMarginsGuide.trailingAnchor),
        ])
    }

    private func showFailure(_ shown: Bool) {
        loadFailed = shown
        failure.isHidden = !shown
        page.webView.isHidden = shown
    }

    private func retry() {
        showFailure(false)
        if page.webView.url == nil { page.webView.load(URLRequest(url: page.store.signInStart)) } else { page.webView.reload() }
    }

    private func showAddress(_ url: URL?) {
        guard let url, let host = url.host else {
            hostLabel.text = nil
            return
        }
        hostLabel.text = (url.scheme == "https" ? "🔒 " : "") + host
        hostLabel.accessibilityLabel = (url.scheme == "https" ? "Secure page on " : "Page on ") + host
    }

    private func loaded(_ url: URL?) {
        showFailure(false)
        guard StoreRules.signedIn(at: url) else { return }
        Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: Self.settle)
            guard let self, !self.page.webView.isLoading, StoreRules.signedIn(at: self.page.webView.url) else { return }
            self.finish(.signedIn)
        }
    }

    func finish(_ end: End) {
        guard !finished else { return }
        finished = true
        watching.removeAll()
        page.close()
        if presentingViewController != nil { navigationController?.dismiss(animated: true) }
        completion(end)
    }

    /// Swiped down: the same as Close.
    func presentationControllerDidDismiss(_ presentationController: UIPresentationController) { finish(.closed(loadFailed: loadFailed)) }
}
