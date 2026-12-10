---
title: iPhone app
description: How the Runway iPhone app signs in to your own server, what it can reach and how to end it.
sidebar:
  order: 4
---

The Runway iPhone app is a native shell around your own Runway: it shows the same web app you open in a browser, signed in to the server you point it at. It talks only to that server. It isn't in the App Store; it is built from `ios/` in the repository and shipped to TestFlight (see `ios/README.md`). It has been built and unit-tested in CI, not yet run on a phone.

:::caution[Signing in needs a server change that isn't released yet]
The app signs in through a built-in app client and a web session route on your server that no Runway release has yet; they come in a separate server change ([#660](https://github.com/AnthonyPluth/Runway/pull/660)). Until your Runway has them, the app opens only a Runway with no sign-in of its own (`OIDC_ISSUER` unset). With a Runway that has sign-in, the sign-in sheet shows Runway's "Can't connect this app" page, and closing it leaves the app on its connect screen with "Sign-in didn't finish". The rest of this page describes how it works once the server supports it.
:::

## Connecting

Open the app and type your Runway's address (`https://runway.example.com`, or `http://` for an address on your home network). The app first makes one API call with no sign-in: a Runway with no sign-in of its own (`OIDC_ISSUER` unset) answers it, and the app just opens it. Otherwise it signs in.

## Signing in

The app opens a system sign-in sheet at your server's `/oauth/authorize` page, the OAuth server an assistant also uses (see [Assistants (MCP)](/Runway/using/mcp/)). The sheet is private: iOS shows no consent prompt of its own, but it doesn't share Safari's logins, so you sign in to your OpenID Connect provider each time you sign in to the app, then allow the app. Allowing sends you back to the app with a one-time code, which the app swaps for tokens using PKCE. The app checks that the answer is for this sign-in (`state`) and came from your server (`iss`).

This needs `RUNWAY_PUBLIC_URL` set: the app reads the server's `/.well-known/oauth-authorization-server`, and without it the app says so.

## What the app can reach

Once the server supports it, the app is the built-in client `rwc_runway_ios`, with the `app` scope, for `<RUNWAY_PUBLIC_URL>/app` only. Its access token is short-lived and its refresh token changes on every renewal; using an old refresh token again ends the whole grant. Both are kept in the iPhone's Keychain, on this device only.

Each time the app opens, it calls `POST /auth/app-session` with its access token, and your server gives the app's web view a normal web session. Everything else is the web app itself, as in a browser, with one exception: the [app lock](/Runway/start/deployment/) can't be used in the app. It needs a passkey, and iOS lets an app's web view use passkeys only for websites named in the app's own associated domains, which can't name your server. The app lock is per device, so a lock you turned on in Safari doesn't apply to the app (and doesn't stop it); the phone's own lock is what guards the app.

The same token also opens the store imports the [browser extension](/Runway/using/browser-extension/) uses (`/api/ext/*`), for the app's own imports from Amazon, Target, Costco and Carta, and nothing else; a proxy in front of Runway must let those calls through, as it does for the extension.

## Signing out

**Sign out** in the web app signs the app out too: the app revokes its refresh token, deletes the web view's data for your server and shows **You are signed out of Runway.** with a **Sign in** button. **Use another Runway**, on the screen the app shows when it can't reach your server, does the same. While the web app is showing, a `401` from your server's `/api/` makes the app ask for a new web session first (the old one may only have expired while the app was in the background) and reload; if your server refuses that, the app signs out the same way. So revoking the app's access on the server signs the app out the next time it asks for data. Signing out in a browser ends only that browser's session, not the app's. A revocation that can't reach the server is kept and tried again the next time the app opens.

## Encryption

The app sets `ITSAppUsesNonExemptEncryption` to `false`: it uses only the encryption built into iOS (HTTPS, the Keychain and the system sign-in sheet) and adds none of its own (the SHA-256 it computes is PKCE's challenge). This is a judgment, not legal advice; revisit it if the app ever encrypts data itself.
