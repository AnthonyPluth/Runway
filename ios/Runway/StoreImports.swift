import Foundation

/// How one store's import ended.
enum ImportOutcome: Equatable, Sendable {
    /// Read through; the line the Stores card shows (the extension's `summary`).
    case done(String)
    /// Stopped at the store's sign-in or robot check; the page is kept for the person to sign in on.
    case needsSignIn(String)
    case failed(String)
    /// Stopped by the app (it went to the background, or the store was signed out): nothing is recorded.
    case cancelled
}

/// Runs one store's import (`StoreEngine`); a fake in the tests.
@MainActor
protocol ImportRunning: AnyObject {
    func run(_ store: StoreID, progress: @escaping @MainActor (String) -> Void) async -> ImportOutcome
    /// Stops the import that is running, if any; its `run` returns `.cancelled`.
    func cancel()
    /// The page an import stopped on for a sign-in is no longer wanted (the person wasn't shown it).
    func discardSignInPage(_ store: StoreID)
}

/// Shows a store's sign-in sheet (`StoreSignInPresenter`); a fake in the tests.
@MainActor
protocol SignInPresenting: AnyObject {
    /// Whether a sheet is showing now (only one at a time).
    var showing: StoreID? { get }
    /// Shows the store's sign-in, on the page its import stopped at if there is one. Calls `StoreImports.signedIn` once the page
    /// is past the sign-in, `signInClosed` if the person closes it.
    func present(_ store: StoreID)
    func dismiss()
}

/// What the app keeps about each store (never a page, a cookie or a credential: those stay in the store's own web data).
struct StoreRecord: Codable, Equatable {
    /// Signed in through the app at least once (or imported): the store is in the automatic imports.
    var setUp = false
    var needsSignIn = false
    var last: LastImport?
    var lastSuccess: Date?
    var lastAttempt: Date?
    /// The sheet came up by itself for this sign-in already: an automatic import doesn't bring it up again.
    var prompted = false
    /// Imports started by themselves after a sign-in, within the last hour (at most `StoreImports.resumesPerHour`).
    var resumes: [Date] = []
}

struct LastImport: Codable, Equatable {
    var ok: Bool
    var at: Date
    var message: String
}

struct StoresState: Codable, Equatable {
    /// The Runway these stores were set up for (`Endpoints.canonical`). Another one deletes them (`StoreImports.checkServer`).
    var server: String?
    /// How often Carta is read in the automatic imports, in days: 1, 7 or 30 (the extension's Options).
    var cartaEvery = 1
    var stores: [String: StoreRecord] = [:]
    /// Stores whose website data (their sign-in) WebKit hasn't deleted yet: tried again before anything opens that store's
    /// pages, so a new sign-in never finds the old account still signed in.
    var deleting: Set<String>?

    func record(_ store: StoreID) -> StoreRecord { stores[store.rawValue] ?? StoreRecord() }
}

/// The store imports: which store is set up, signed in, waiting for a sign-in or importing, and when each is imported.
///
/// iOS gives an app no dependable time in the background, so imports run only while the app is open: when it comes to the
/// foreground, each set-up store whose last import is more than about a day old (Carta: the Carta setting) is imported,
/// one at a time; "Import now" adds one. Going to the background stops the running import cleanly; it starts again the next
/// time. A store that stops at its sign-in waits as "needs sign-in": its sheet comes up by itself once, and again whenever
/// the person taps Sign in; past the sign-in the sheet closes and the import starts again.
@MainActor
final class StoreImports {
    static let shared = StoreImports(
        runner: StoreEngine.shared, presenter: StoreSignInPresenter.shared,
        defaults: .standard, currentServer: { await ServerSession.shared.server },
        removeData: { store in await StoreEngine.removeData(for: store) },
        serverLast: { await RunwayExt.lastImports() })

    static let stateKey = "storeImports"
    static let valuesKey = "storeImports.values"
    /// "About a day": a store is imported again on the first open after this.
    static let dailyPeriod: TimeInterval = 20 * 3600
    /// After a failed import, the automatic one waits this long before trying again.
    static let retryAfterFailure: TimeInterval = 3600
    static let resumesPerHour = 3
    /// Coming to the foreground, imports wait this long so the web app loads first.
    static var foregroundDelay: UInt64 = 5_000_000_000

    private let runner: ImportRunning
    private let presenter: SignInPresenting
    private let defaults: UserDefaults
    private let currentServer: @Sendable () async -> URL?
    private let removeData: @MainActor (StoreID) async -> Bool
    private let serverLast: @Sendable () async -> [StoreID: Date]
    var now: () -> Date = Date.init

    private(set) var state: StoresState
    private(set) var running: StoreID?
    private(set) var progress: String?
    /// Waiting to run, in order. `explicit`: asked for by the person (Import now, a sign-in), so a sign-in it stops at is shown.
    private(set) var queue: [(store: StoreID, explicit: Bool)] = []
    private var foreground = false
    private var runTask: Task<Void, Never>?
    private var startTask: Task<Void, Never>?

    /// Called with the new status after every change (the shell sends it to the web app's Stores card).
    var onChange: ((StoresStatus) -> Void)?

    init(runner: ImportRunning, presenter: SignInPresenting, defaults: UserDefaults, currentServer: @escaping @Sendable () async -> URL?,
         removeData: @escaping @MainActor (StoreID) async -> Bool, serverLast: @escaping @Sendable () async -> [StoreID: Date] = { [:] }) {
        self.serverLast = serverLast
        self.runner = runner
        self.presenter = presenter
        self.defaults = defaults
        self.currentServer = currentServer
        self.removeData = removeData
        if let data = defaults.data(forKey: Self.stateKey), let saved = try? JSONDecoder().decode(StoresState.self, from: data) {
            state = saved
        } else {
            state = StoresState()
        }
    }

    // MARK: - What the person sees

    var status: StoresStatus {
        StoresStatus(running: running, cartaEvery: state.cartaEvery, stores: StoreID.allCases.map { store in
            let record = state.record(store)
            let shown: StoreStatus.State = running == store ? .importing
                : record.needsSignIn ? .needsSignIn : record.setUp ? .signedIn : .notSetUp
            return StoreStatus(id: store, state: shown, progress: running == store ? progress : nil, last: record.last)
        })
    }

    // MARK: - The app coming and going

    /// The app is in front (and signed in to a Runway): after a moment, import each store that is due.
    func foregrounded() {
        foreground = true
        startTask?.cancel()
        startTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: Self.foregroundDelay)
            guard !Task.isCancelled, let self, self.foreground else { return }
            await self.startDue()
        }
    }

    func startDue() async {
        guard await checkServer() else { return }
        await finishDeletions()
        // Runway's own record counts too: a store the browser extension imported today isn't due here.
        let elsewhere = StoreID.allCases.contains { state.record($0).setUp } ? await serverLast() : [:]
        for store in StoreID.allCases where Self.due(Self.counting(elsewhere[store], in: state.record(store)), store: store,
                                                     cartaEvery: state.cartaEvery, now: now()) {
            enqueue(store, explicit: false)
        }
        pump()
    }

    /// The app went to the background (or the Runway sign-in ended): the running import stops cleanly and waits, at the front of
    /// the queue, for the next time. A sign-in sheet stays: the person may be fetching a code from another app.
    func backgrounded() {
        foreground = false
        startTask?.cancel()
        runner.cancel()
    }

    // MARK: - The Stores card's requests

    func importNow(_ which: String) async {
        guard await checkServer() else { return }
        if which == "all" {
            for store in StoreID.allCases where state.record(store).setUp && !state.record(store).needsSignIn { enqueue(store, explicit: true) }
        } else if let store = StoreID(rawValue: which) {
            let record = state.record(store)
            if !record.setUp || record.needsSignIn { await signIn(store); return }
            enqueue(store, explicit: true)
        }
        pump()
        changed()
    }

    /// Shows the store's sign-in sheet (not while that store is importing: its import will show it if it needs to).
    func signIn(_ store: StoreID) async {
        guard running != store, presenter.showing == nil, foreground else { return }
        if state.deleting?.contains(store.rawValue) == true {
            guard await delete(store) else {
                var record = state.record(store)
                record.last = LastImport(ok: false, at: now(),
                                         message: "Couldn't finish signing out of \(store.name) on this phone yet. Try again in a moment.")
                update(store, record)
                changed()
                return
            }
            guard running != store, presenter.showing == nil, foreground else { return }
        }
        presenter.present(store)
    }

    /// The store's sheet reached a page past its sign-in: the store is set up, and its import starts (again).
    func signedIn(_ store: StoreID) {
        var record = state.record(store)
        record.setUp = true
        record.needsSignIn = false
        record.prompted = false
        let hourAgo = now().addingTimeInterval(-3600)
        record.resumes = record.resumes.filter { $0 > hourAgo }
        // A store that keeps asking: the next import is the person's to start (as the extension's SIGNIN_RESUMES).
        let resume = record.resumes.count < Self.resumesPerHour
        if resume { record.resumes.append(now()) }
        update(store, record)
        if resume {
            enqueue(store, explicit: true)
            pump()
        }
        changed()
    }

    /// The person closed the sheet: nothing changes (a store waiting for its sign-in still is), except that a sign-in page that
    /// didn't load is said on the card.
    func signInClosed(_ store: StoreID, loadFailed: Bool = false) {
        if loadFailed {
            var record = state.record(store)
            record.last = LastImport(ok: false, at: now(), message: Self.signInPageFailed(store))
            update(store, record)
        } else {
            clearStaleFailure(store)
        }
        changed()
    }

    /// A store not set up has no import to report: a failure shown on it (a sign-out not finished, a sign-in page that didn't
    /// load) goes once that is over, so the card doesn't keep telling the person to try again.
    private func clearStaleFailure(_ store: StoreID) {
        var record = state.record(store)
        guard !record.setUp, record.last?.ok == false else { return }
        record.last = nil
        update(store, record)
    }

    static func signInPageFailed(_ store: StoreID) -> String {
        "Couldn't load \(store.name)'s sign-in page. Check your connection, then tap Sign in again."
    }

    /// Forgets the store on this phone: stops its import, closes its pages and deletes its website data (its sign-in).
    func signOut(_ store: StoreID) async {
        queue.removeAll { $0.store == store }
        if presenter.showing == store { presenter.dismiss() }
        if running == store { runner.cancel() }
        runner.discardSignInPage(store)
        update(store, StoreRecord())
        changed()
        _ = await delete(store)
    }

    func setCartaEvery(_ days: Int) {
        guard [1, 7, 30].contains(days) else { return }
        state.cartaEvery = days
        save()
        changed()
    }

    /// "Use another Runway", or a sign-in to a different server: every store's sign-in and record goes.
    func forgetAll() async {
        queue.removeAll()
        if presenter.showing != nil { presenter.dismiss() }
        runner.cancel()
        for store in StoreID.allCases { runner.discardSignInPage(store) }
        state = StoresState(deleting: Set(StoreID.allCases.map(\.rawValue)))
        save()
        forgetValues()
        changed()
        await finishDeletions()
    }

    /// Deletes the store's website data, keeping it on the pending list until WebKit has (it refuses while a web view, such as
    /// a page call still finishing, uses it). True once it is gone.
    private func delete(_ store: StoreID) async -> Bool {
        state.deleting = (state.deleting ?? []).union([store.rawValue])
        save()
        let done = await removeData(store)
        if done {
            state.deleting?.remove(store.rawValue)
            clearStaleFailure(store)
            save()
        }
        return done
    }

    /// Tries again each deletion WebKit refused before (on coming to the foreground, and before a sign-in to that store).
    func finishDeletions() async {
        for name in state.deleting ?? [] {
            if let store = StoreID(rawValue: name) { _ = await delete(store) } else { state.deleting?.remove(name) }
        }
        save()
    }

    // MARK: - Running

    /// Store sign-ins belong to the Runway they were set up for: signed in to another one, they are all forgotten (a sign-out
    /// and back in to the same Runway keeps them). False while no Runway is signed in: nothing runs then.
    func checkServer() async -> Bool {
        guard let live = await currentServer() else { return false }
        let key = Endpoints.canonical(live)
        if let owner = state.server, owner != key { await forgetAll() }
        if state.server != key {
            state.server = key
            save()
        }
        return true
    }

    /// The record with Runway's own last full import of the store, when that is later than the app's.
    static func counting(_ server: Date?, in record: StoreRecord) -> StoreRecord {
        guard let server, server > (record.lastSuccess ?? .distantPast) else { return record }
        var record = record
        record.lastSuccess = server
        return record
    }

    static func due(_ record: StoreRecord, store: StoreID, cartaEvery: Int, now: Date) -> Bool {
        guard record.setUp, !record.needsSignIn else { return false }
        if let attempt = record.lastAttempt, now.timeIntervalSince(attempt) < retryAfterFailure { return false }
        guard let success = record.lastSuccess else { return true }
        // Carta: a little under the whole period, so opening the app at a different hour can't push a weekly read to the eighth day.
        let period = store == .carta ? max(dailyPeriod, TimeInterval(cartaEvery * 24 - 2) * 3600) : dailyPeriod
        return now.timeIntervalSince(success) >= period
    }

    private func enqueue(_ store: StoreID, explicit: Bool) {
        if running == store { return }
        if let at = queue.firstIndex(where: { $0.store == store }) {
            if explicit { queue[at].explicit = true }
            return
        }
        queue.append((store, explicit))
    }

    /// Starts the next import if none is running: one at a time, only in the foreground.
    private func pump() {
        guard running == nil, foreground, !queue.isEmpty else { return }
        let next = queue.removeFirst()
        running = next.store
        progress = nil
        changed()
        runTask = Task { [weak self] in
            guard let self else { return }
            // Gone to the background (or the store signed out) between scheduling and starting: the runner had nothing to
            // cancel yet, so don't start; keep it for the next time.
            guard self.foreground, self.running == next.store, self.state.record(next.store).setUp else {
                if self.running == next.store {
                    self.running = nil
                    self.progress = nil
                }
                if self.state.record(next.store).setUp, !self.queue.contains(where: { $0.store == next.store }) {
                    self.queue.insert(next, at: 0)
                }
                self.changed()
                return
            }
            let outcome = await self.runner.run(next.store) { [weak self] line in
                guard let self, self.running == next.store else { return }
                self.progress = line
                self.changed()
            }
            self.finished(next, outcome)
        }
    }

    private func finished(_ item: (store: StoreID, explicit: Bool), _ outcome: ImportOutcome) {
        let store = item.store
        running = nil
        progress = nil
        var record = state.record(store)
        switch outcome {
        case .cancelled:
            // Stopped by the app: started again next time, unless the store was signed out meanwhile.
            if record.setUp && !queue.contains(where: { $0.store == store }) { queue.insert(item, at: 0) }
            changed()
            return
        case .done(let message):
            record.setUp = true
            record.needsSignIn = false
            record.prompted = false
            record.last = LastImport(ok: true, at: now(), message: message)
            record.lastSuccess = now()
        case .needsSignIn(let message):
            record.needsSignIn = true
            record.last = LastImport(ok: false, at: now(), message: message)
            let show = foreground && presenter.showing == nil && (item.explicit || !record.prompted)
            record.prompted = true
            update(store, record)
            if show { presenter.present(store) } else { runner.discardSignInPage(store) }
        case .failed(let message):
            record.last = LastImport(ok: false, at: now(), message: message)
        }
        record.lastAttempt = now()
        update(store, record)
        changed()
        pump()
    }

    private func update(_ store: StoreID, _ record: StoreRecord) {
        state.stores[store.rawValue] = record
        save()
    }

    private func save() {
        if let data = try? JSONEncoder().encode(state) { defaults.set(data, forKey: Self.stateKey) }
    }

    private func changed() { onChange?(status) }

    // MARK: - The Target importer's own values (`store.get`/`store.set` in engine.js)

    /// The only names kept: Target's order API address and key, and the order addresses it learned (no sign-in, no page).
    nonisolated static let valueNames: Set<String> = ["targetApi", "targetLearned"]
    static let valuesLimit = 64 * 1024

    func values(_ names: [String]) -> [String: Any] {
        guard let data = defaults.data(forKey: Self.valuesKey),
              let all = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return all.filter { names.contains($0.key) && Self.valueNames.contains($0.key) }
    }

    func setValues(_ values: [String: Any]) throws {
        guard values.keys.allSatisfy(Self.valueNames.contains) else { throw EngineRefusal("not a value the app keeps") }
        var all = (defaults.data(forKey: Self.valuesKey).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }) ?? [:]
        all.merge(values) { _, new in new }
        guard JSONSerialization.isValidJSONObject(all), let data = try? JSONSerialization.data(withJSONObject: all),
              data.count <= Self.valuesLimit else { throw EngineRefusal("too much to keep") }
        defaults.set(data, forKey: Self.valuesKey)
    }

    func forgetValues() { defaults.removeObject(forKey: Self.valuesKey) }
}

/// The Stores card's view of the imports (sent over the `runwayStores` bridge, and in its `runway-stores` event).
struct StoresStatus: Equatable {
    var running: StoreID?
    var cartaEvery: Int
    var stores: [StoreStatus]

    var json: [String: Any] {
        [
            "running": running?.rawValue ?? NSNull(),
            "cartaEvery": cartaEvery,
            "stores": stores.map(\.json),
        ]
    }
}

struct StoreStatus: Equatable {
    enum State: String { case notSetUp, signedIn, needsSignIn, importing }
    var id: StoreID
    var state: State
    var progress: String?
    var last: LastImport?

    var json: [String: Any] {
        [
            "id": id.rawValue,
            "name": id.name,
            "state": state.rawValue,
            "progress": progress ?? NSNull(),
            "last": last.map { ["ok": $0.ok, "at": ISO8601DateFormatter().string(from: $0.at), "message": $0.message] as [String: Any] } ?? NSNull(),
        ]
    }
}

/// A request from the engine page the app won't carry out; its message goes back to the page as the error.
struct EngineRefusal: Error, Equatable, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}
