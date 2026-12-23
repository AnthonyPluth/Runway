import Foundation
import Network

/// A web server on this machine for a test's web view: it answers every request with an empty page, sent with the header lines
/// `headers` gives for it, and keeps the request as it came. Real HTTP, as the pages the app shows come: for a scheme of the app's
/// own (`WKURLSchemeHandler`) WebKit hands the delegate a response without its headers.
final class LoopbackServer: @unchecked Sendable {
    private let listener: NWListener
    private let lock = NSLock()
    private var received: [String] = []

    /// `headers`: given the request, the lines to send with the page besides the usual ones.
    init(headers: @escaping @Sendable (String) -> [String] = { _ in [] }) throws {
        let loopback = NWParameters.tcp
        loopback.requiredInterfaceType = .loopback   // nobody else on the network can reach it
        listener = try NWListener(using: loopback, on: .any)
        listener.newConnectionHandler = { [weak self] connection in
            connection.start(queue: .global())
            connection.receive(minimumIncompleteLength: 1, maximumLength: 65_536) { data, _, _, _ in
                guard let data, let request = String(data: data, encoding: .utf8) else { connection.cancel(); return }
                self?.keep(request)
                let body = "<!doctype html><title>x</title>"
                let head = ["HTTP/1.1 200 OK", "Content-Type: text/html; charset=utf-8", "Content-Length: \(body.utf8.count)",
                            "Cache-Control: no-store", "Connection: close"] + headers(request)
                let reply = head.joined(separator: "\r\n") + "\r\n\r\n" + body
                connection.send(content: Data(reply.utf8), completion: .contentProcessed { _ in connection.cancel() })
            }
        }
        listener.start(queue: .global())
    }

    private func keep(_ request: String) {
        lock.lock()
        defer { lock.unlock() }
        received.append(request)
    }

    /// The `User-Agent` a path was asked for with; nil if it wasn't asked for, or without one.
    func userAgent(askingFor path: String) -> String? {
        lock.lock()
        defer { lock.unlock() }
        let name = "user-agent: "
        return received.last { $0.hasPrefix("GET \(path) ") }?.components(separatedBy: "\r\n")
            .first { $0.lowercased().hasPrefix(name) }.map { String($0.dropFirst(name.count)) }
    }

    /// Where it listens, once it does.
    func address() async throws -> String {
        for _ in 0..<500 {
            if case .ready = listener.state, let port = listener.port { return "http://localhost:\(port.rawValue)" }
            try await Task.sleep(nanoseconds: 10_000_000)
        }
        throw URLError(.cannotConnectToHost)
    }

    func stop() { listener.cancel() }
}
