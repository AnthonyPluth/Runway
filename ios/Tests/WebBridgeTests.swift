import WebKit
import XCTest
@testable import Runway

final class BridgeOriginTests: XCTestCase {
    private let server = URL(string: "https://runway.example.com")

    func testTheMainFrameOfTheServerIsAllowed() {
        XCTAssertTrue(BridgeOrigin.allows(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: true, server: server))
        XCTAssertTrue(BridgeOrigin.allows(scheme: "HTTPS", host: "Runway.Example.com", port: 443, isMainFrame: true, server: server))
        XCTAssertTrue(BridgeOrigin.allows(scheme: "http", host: "192.168.1.20", port: 8080, isMainFrame: true,
                                          server: URL(string: "http://192.168.1.20:8080")))
    }

    func testAnythingElseIsRefused() {
        XCTAssertFalse(BridgeOrigin.allows(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: false, server: server))
        XCTAssertFalse(BridgeOrigin.allows(scheme: "http", host: "runway.example.com", port: 0, isMainFrame: true, server: server))
        XCTAssertFalse(BridgeOrigin.allows(scheme: "https", host: "runway.example.com", port: 8443, isMainFrame: true, server: server))
        XCTAssertFalse(BridgeOrigin.allows(scheme: "https", host: "evil.example.com", port: 0, isMainFrame: true, server: server))
        XCTAssertFalse(BridgeOrigin.allows(scheme: "https", host: "example.com", port: 0, isMainFrame: true, server: server))
        XCTAssertFalse(BridgeOrigin.allows(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: true, server: nil))
    }
}

@MainActor
private final class EchoBridge: WebBridge {
    let name = "runwayEcho"
    func answer(_ body: Any) async throws -> Any? { body }
}

@MainActor
final class OriginBoundBridgeTests: XCTestCase {
    private let server = URL(string: "https://runway.example.com")!

    func testAnswersOnlyTheLoadedServerWhileItIsStillTheSignedInOne() async {
        let bound = OriginBoundBridge(EchoBridge(), server: server, currentServer: { URL(string: "https://runway.example.com/") })
        let ours = await bound.accepts(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: true)
        XCTAssertTrue(ours)
        let other = await bound.accepts(scheme: "https", host: "shop.example.com", port: 0, isMainFrame: true)
        XCTAssertFalse(other)
        let frame = await bound.accepts(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: false)
        XCTAssertFalse(frame)
    }

    func testNothingIsAnsweredOnceSignedOutOrMovedToAnotherServer() async {
        let signedOut = OriginBoundBridge(EchoBridge(), server: server, currentServer: { nil })
        let none = await signedOut.accepts(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: true)
        XCTAssertFalse(none)
        let moved = OriginBoundBridge(EchoBridge(), server: server, currentServer: { URL(string: "https://other.example.com") })
        let elsewhere = await moved.accepts(scheme: "https", host: "runway.example.com", port: 0, isMainFrame: true)
        XCTAssertFalse(elsewhere)
    }

    func testTheShellRegistersItsBridgesAndTheUnauthorizedReport() {
        ShellViewController.serverURL = server
        let shellBridges = ShellViewController.bridges
        ShellViewController.bridges = { _ in [EchoBridge()] }
        defer {
            ShellViewController.serverURL = nil
            ShellViewController.bridges = shellBridges
        }
        let configuration = WKWebViewConfiguration()
        _ = ShellViewController().webView(with: .zero, configuration: configuration)
        let scripts = configuration.userContentController.userScripts
        XCTAssertTrue(scripts.contains { $0.source == UnauthorizedReport.script && $0.isForMainFrameOnly })
    }
}

final class NavigationGuardTests: XCTestCase {
    private let server = URL(string: "https://runway.example.com")
    private let provider = URL(string: "https://id.example.com/logout")

    func testBeforeTheSignOutCapacitorDecides() {
        XCTAssertFalse(NavigationGuard.cancels(provider, isMainFrame: true, server: server, signedOut: false))
    }

    func testAfterTheSignOutAMainFrameNavigationOffTheServerIsCancelled() {
        XCTAssertTrue(NavigationGuard.cancels(provider, isMainFrame: true, server: server, signedOut: true))
        XCTAssertTrue(NavigationGuard.cancels(URL(string: "mailto:someone@example.com"), isMainFrame: true, server: server, signedOut: true))
        XCTAssertTrue(NavigationGuard.cancels(nil, isMainFrame: true, server: server, signedOut: true))
    }

    func testAfterTheSignOutTheServersOwnPagesAndFramesStillLoad() {
        XCTAssertFalse(NavigationGuard.cancels(URL(string: "https://Runway.example.com/auth/signed-out"), isMainFrame: true,
                                               server: server, signedOut: true))
        XCTAssertFalse(NavigationGuard.cancels(provider, isMainFrame: false, server: server, signedOut: true))
    }
}

@MainActor
final class WebDataStoresTests: XCTestCase {
    func testTheSameNameIsTheSameStoreOnEveryLaunch() {
        XCTAssertEqual(WebDataStores.identifier(for: "amazon"), WebDataStores.identifier(for: "amazon"))
    }

    func testEachNameHasAStoreOfItsOwn() {
        XCTAssertNotEqual(WebDataStores.identifier(for: "amazon"), WebDataStores.identifier(for: "target"))
    }

    func testASeparateStoreIsPersistentAndNotTheShells() {
        let store = WebDataStores.store(named: "test-\(UUID().uuidString)")
        XCTAssertTrue(store.isPersistent)
        XCTAssertFalse(store === WKWebsiteDataStore.default())
    }

    func testASeparateConfigurationCarriesNoneOfTheShellsHandlers() {
        let configuration = WebDataStores.configuration(named: "test")
        XCTAssertTrue(configuration.userContentController.userScripts.isEmpty)
        XCTAssertEqual(configuration.websiteDataStore.identifier, WebDataStores.identifier(for: "test"))
    }
}
