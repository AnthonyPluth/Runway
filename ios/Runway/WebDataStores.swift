import CryptoKit
import Foundation
import WebKit

/// Persistent website data stores kept apart from the main web view's (`WKWebsiteDataStore.default()`, which holds the Runway
/// session). A web view the app presents for another site (a store's own sign-in page) gets one of these, named for that site,
/// so its cookies survive relaunches but are never shared with Runway's page or with another site's view.
enum WebDataStores {
    /// A stable identifier for a store's name: the same name gives the same store on every launch.
    static func identifier(for name: String) -> UUID {
        var bytes = Array(SHA256.hash(data: Data("runway.webdatastore.\(name)".utf8)).prefix(16))
        bytes[6] = (bytes[6] & 0x0F) | 0x50   // version 5 style (name-based)
        bytes[8] = (bytes[8] & 0x3F) | 0x80   // RFC 4122 variant
        return UUID(uuid: (bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7],
                           bytes[8], bytes[9], bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15]))
    }

    @MainActor
    static func store(named name: String) -> WKWebsiteDataStore {
        WKWebsiteDataStore(forIdentifier: identifier(for: name))
    }

    /// A configuration for a separate web view: its own persistent store, and none of the shell's script handlers.
    @MainActor
    static func configuration(named name: String) -> WKWebViewConfiguration {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = store(named: name)
        return configuration
    }

    /// Deletes a store and everything in it. WebKit refuses while a web view still uses it.
    @MainActor
    static func remove(named name: String) async throws {
        try await WKWebsiteDataStore.remove(forIdentifier: identifier(for: name))
    }
}
