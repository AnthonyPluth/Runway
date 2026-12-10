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

## Store imports (Amazon, Target, Costco, Carta)

The app can do what the [browser extension](/Runway/using/browser-extension/) does, without a computer: it reads your Amazon, Target and Costco orders and your Carta grants with your sign-in to each store, and sends them to your Runway, which reads them exactly as it reads the extension's.

:::caution[Not tried on a phone yet]
None of the store imports has run on a phone or against a real store yet: they are built and unit-tested in CI only. Bot checks at Costco and Amazon are the main unknown. Until they have been tried on a phone (through TestFlight), keep the extension for your imports. They also need a Runway with sign-in turned on, of a version that takes the app's sign-in on the extension's routes (`/api/ext/`); an older one makes the Stores card say Runway needs an update.
:::

In the app, open **Settings → Connections**: the **Stores** card (shown only in the app) lists each store with its state, **Sign in**, **Import now** and **Sign out**, and how often Carta is read.

- **Signing in.** **Sign in** opens the store's own page in a sheet titled "Sign in to <store>", showing the address you are on. You type your password into the store's page, as in Safari; Password AutoFill and text-message codes should work as in any app's web page. Once the page is past the store's sign-in, the sheet closes itself and the import starts. The app never reads the page's fields and never sends your store sign-in to Runway: only the pages the extension also sends. "Sign in with Google" inside an app's web page is refused by Google, and passkeys may not work there, so sign in to the store with its own password.
- **When imports run.** iOS gives apps no dependable time in the background, so imports run only while the app is open: when you open it, each store you signed in to whose last import is more than about a day old is imported, one at a time (Carta: every day, about once a week or about once a month, as you choose). **Import now** imports one at once. Leaving the app stops an import cleanly; it carries on the next time you open it.
- **When a store asks you to sign in again.** The store shows **Needs sign-in**. The first time, the sheet comes up by itself; after that, tap **Sign in**. Once you are through, the import carries on.
- **Where your store sign-ins live.** Each store has its own website data on the phone, apart from Runway's and from every other store's. **Sign out** on a store deletes it. Signing out of Runway and back in to the same Runway keeps them; **Use another Runway**, or signing in to a different Runway, deletes them all.

## Signing out

**Sign out** in the web app signs the app out too: the app revokes its refresh token, deletes the web view's data for your server and shows **You are signed out of Runway.** with a **Sign in** button. **Use another Runway**, on the screen the app shows when it can't reach your server, does the same. While the web app is showing, a `401` from your server's `/api/` makes the app ask for a new web session first (the old one may only have expired while the app was in the background) and reload; if your server refuses that, the app signs out the same way. So revoking the app's access on the server signs the app out the next time it asks for data. Signing out in a browser ends only that browser's session, not the app's. A revocation that can't reach the server is kept and tried again the next time the app opens.

## Encryption

The app sets `ITSAppUsesNonExemptEncryption` to `false`: it uses only the encryption built into iOS (HTTPS, the Keychain and the system sign-in sheet) and adds none of its own (the SHA-256 it computes is PKCE's challenge). This is a judgment, not legal advice; revisit it if the app ever encrypts data itself.
