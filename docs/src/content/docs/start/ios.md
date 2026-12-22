---
title: iPhone app
description: How the Runway iPhone app signs in to your own server, what it can reach and how to end it.
sidebar:
  order: 4
---

The Runway iPhone app is a native shell around your own Runway: it shows the same web app you open in a browser, signed in to the server you point it at. It talks only to that server, apart from the store imports and Apple Maps for the [store lookup](#your-location), if you use them. It isn't in the App Store; it is built from `ios/` in the repository and shipped to TestFlight (see `ios/README.md`). The maintainer has run it on a phone, but it is lightly tested.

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

Each time the app opens, it calls `POST /auth/app-session` with its access token, and your server gives the app's web view a normal web session. Everything else is the web app itself, as in a browser.

The same token also opens the store imports (`/api/ext/*`), for the app's own imports from Amazon, Target, Costco and Carta, and nothing else; it is the only credential those calls take. A proxy in front of Runway must let them through.

## Store imports (Amazon, Target, Costco, Carta)

The app reads your Amazon, Target and Costco orders and your Carta grants with your sign-in to each store, and sends them to your Runway, which matches them to your transactions and equity (see [Store orders and grants](/Runway/using/store-imports/)). This is the only way to import them: they need an iPhone, and they run only while the app is open (below). If a store signs you out, the app shows **needs sign-in** itself; Runway sends no notification.

:::caution[Lightly tested]
The maintainer has run the receipt import on a phone, but the store imports are lightly tested against real stores: bot checks at Costco and Amazon may still interrupt them. They also need a Runway with sign-in turned on, of a version that takes the app's sign-in on `/api/ext/`; an older one makes the Stores card say Runway needs an update.
:::

In the app, open **Settings → Services**: the **Stores** card (shown only in the app) lists each store with its state, **Sign in**, **Import now** and **Sign out**, and how often Carta is read.

- **Signing in.** **Sign in** opens the store's own page in a sheet titled "Sign in to <store>", showing the address you are on. You type your password into the store's page, as in Safari; Password AutoFill and text-message codes should work as in any app's web page. Once the page is past the store's sign-in, the sheet closes itself and the import starts. The app never reads the page's fields and never sends your store sign-in to Runway: only the pages Runway reads. "Sign in with Google" inside an app's web page is refused by Google, and passkeys may not work there, so sign in to the store with its own password.
- **When imports run.** iOS gives apps no dependable time in the background, so imports run only while the app is open: when you open it, each store you signed in to whose last import is more than about a day old is imported, one at a time (Carta: every day, about once a week or about once a month, as you choose). **Import now** imports one at once. Leaving the app stops an import cleanly; it carries on the next time you open it.
- **When a store asks you to sign in again.** The store shows **Needs sign-in**. The first time, the sheet comes up by itself; after that, tap **Sign in**. Once you are through, the import carries on.
- **Where your store sign-ins live.** Each store has its own website data on the phone, apart from Runway's and from every other store's. **Sign out** on a store deletes it. Signing out of Runway and back in to the same Runway keeps them; **Use another Runway**, or signing in to a different Runway, deletes them all.

## Your location

The app asks for your location for one thing only: finding the store you're in for Which card?, when you turned on the [store lookup](/Runway/using/churning/#the-store-youre-in). iOS asks the first time you tap **Use my location** there; choose **Allow While Using App**, and Which card? looks by itself each time you open it from then on. The location goes to Apple Maps, never to your Runway server, and the app keeps none. With the store lookup off, the app refuses the page the location and iOS never asks. It isn't used in the background. To change your answer, open the iPhone's Settings and find Runway's Location setting.

An app from before this was added can't ask for the location, so Which card? doesn't offer the store lookup in it: update the app.

## Signing out

**Sign out** in the web app signs the app out too: the app revokes its refresh token, deletes the web view's data for your server and shows **You are signed out of Runway.** with a **Sign in** button. **Use another Runway**, on the screen the app shows when it can't reach your server, does the same. While the web app is showing, a `401` from your server's `/api/` makes the app ask for a new web session first (the old one may only have expired while the app was in the background) and reload; if your server refuses that, the app signs out the same way. So revoking the app's access on the server signs the app out the next time it asks for data. Signing out in a browser ends only that browser's session, not the app's. A revocation that can't reach the server is kept and tried again the next time the app opens.

## Encryption

The app sets `ITSAppUsesNonExemptEncryption` to `false`: it uses only the encryption built into iOS (HTTPS, the Keychain and the system sign-in sheet) and adds none of its own (the SHA-256 it computes is PKCE's challenge). This is a judgment, not legal advice; revisit it if the app ever encrypts data itself.
