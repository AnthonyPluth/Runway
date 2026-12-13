import SwiftUI

struct SignedOutView: View {
    var signIn: () -> Void

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("You are signed out of Runway.")
                } footer: {
                    Text("Sign in again to open Runway.")
                }
                Section {
                    Button("Sign in") { signIn() }
                }
            }
            .navigationTitle("Runway")
        }
    }
}
