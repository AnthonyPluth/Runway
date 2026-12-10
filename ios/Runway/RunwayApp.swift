import SwiftUI
import UIKit

@main
struct RunwayApp: App {
    @State private var phase: Phase = .starting
    @State private var launch = LaunchGate()
    @Environment(\.scenePhase) private var scenePhase

    enum Phase: Equatable {
        case starting
        case connect
        case signedOut
        case shell
        case failed(String)
    }

    var body: some Scene {
        WindowGroup {
            Group {
                content
            }
            .onChange(of: scenePhase) { _, newPhase in
                if newPhase == .active {
                    Task { await openIfAllowed(active: true) }
                    Task { await renewWebSession() }
                    if phase == .shell { StoreImports.shared.foregrounded() }
                } else if newPhase == .background {
                    StoreImports.shared.backgrounded()
                }
            }
            // Store imports run only while the web app is showing, in front (StoreImports).
            .onChange(of: phase) { _, newPhase in
                if newPhase == .shell, UIApplication.shared.applicationState == .active {
                    StoreImports.shared.foregrounded()
                } else if newPhase != .shell {
                    StoreImports.shared.backgrounded()
                }
            }
            .onReceive(NotificationCenter.default.publisher(for: .webViewUnauthorized)) { note in
                let report = note.object as? WebSessionReport ?? .refused(pageStarted: nil)
                Task { await sessionReported(report) }
            }
        }
    }

    @ViewBuilder
    private var content: some View {
        switch phase {
        case .starting:
            ProgressView().task { await openIfAllowed(active: scenePhase == .active) }
        case .connect:
            ConnectView { await open() }
        case .signedOut:
            SignedOutView { phase = .connect }
        case .shell:
            // The web view runs under the status bar and home indicator; the web app pads itself with env(safe-area-inset-*).
            Shell().ignoresSafeArea()
        case .failed(let why):
            VStack(spacing: 16) {
                Text(why).multilineTextAlignment(.center)
                Button("Try again") { phase = .starting }
                Button("Use another Runway", role: .destructive) {
                    Task {
                        // The stores' sign-ins were for this Runway: they go too (a sign-out and back in to the same one keeps them).
                        await StoreImports.shared.forgetAll()
                        await ServerSession.shared.signOut()
                        phase = .signedOut
                    }
                }
            }
            .padding()
        }
    }

    /// `active` is said by the caller, never read here from `scenePhase`: an `onChange` closure is the one made with the view before the
    /// change, so `scenePhase` read from it can still be the old `.inactive`. A cold launch's first render is not active yet either.
    @MainActor
    private func openIfAllowed(active: Bool) async {
        guard phase == .starting,
              launch.begin(active: active, protectedDataAvailable: UIApplication.shared.isProtectedDataAvailable) else { return }
        await open()
        launch.end()
    }

    @MainActor
    private func open() async {
        Task { await ServerSession.shared.retryPendingRevocations() }
        switch LaunchDecision.of(await ServerSession.shared.standing()) {
        case .failed(let why):
            phase = .failed(why)
            return
        case .connect:
            phase = .connect
            return
        case .launch:
            break
        }
        switch await ServerSession.shared.launchWebView() {
        case .server(let url):
            ShellViewController.serverURL = url
            phase = .shell
        case .signedOut:
            phase = .signedOut
        case .failed(let why):
            phase = .failed(why)
        }
    }

    /// The page reported its web session ended. Its own Sign out ends the app's sign-in at once. A 401 from its `/api/` first renews
    /// the web session (the cookie may only have expired in the background) and reloads the page; the sign-in ends only when the
    /// server refuses the renewal, or refuses the page again right after one (`ServerSession.recoverWebSession`), so there is no loop.
    @MainActor
    private func sessionReported(_ report: WebSessionReport) async {
        guard phase == .shell else { return }
        if case .refused(let pageStarted) = report {
            switch await ServerSession.shared.recoverWebSession(pageStarted: pageStarted) {
            case .renewed:
                NotificationCenter.default.post(name: .reloadWebView, object: nil)
                return
            case .unchanged:
                return
            case .signedOut:
                break
            }
        }
        await endSession()
    }

    /// The sign-in is over: sign out (revoking the refresh token) and say so.
    @MainActor
    private func endSession() async {
        guard phase == .shell else { return }
        phase = .signedOut
        await ServerSession.shared.signOut()
    }

    /// Coming back to the app: renew the web view's session cookie when it is close to expiring.
    @MainActor
    private func renewWebSession() async {
        guard phase == .shell, await ServerSession.shared.webSessionNeedsRenewal() else { return }
        do {
            _ = try await ServerSession.shared.prepareWebView()
        } catch ServerError.signedOut {
            await ServerSession.shared.signOut()
            phase = .signedOut
        } catch {
            return
        }
    }
}
