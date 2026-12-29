---
title: Privacy policy
description: What data Runway handles, where it's kept, and who it's shared with.
sidebar:
  order: 1
---

**Effective December 22, 2026.** This policy covers Runway, the self-hosted personal finance app, and Runway for iPhone. Both are made by Snowy Apps ("we").

## The short version

You run Runway on your own computer or server. Your financial data goes into your database, not ours: we have no server that receives it, and we can't see it. Runway has no ads, analytics or tracking, and we don't sell or share your data.

Whoever runs a Runway server controls the data on it. If someone else runs the one you use, ask them how they handle your data.

## What Runway stores

Depending on what you connect or enter, your Runway stores:

- **Accounts and transactions**, balances, card statements, investment holdings and trades.
- **Equity:** companies, grants, shares, vesting and share prices.
- **Store orders:** items, prices and the matching card charges.
- **What you enter:** budgets, categories, recurring items, homes, vehicles, cards and similar.
- **Sign-in details** from your identity provider, such as your name and email.
- **Access to connected services:** tokens, and any API key an earlier version saved, encrypted at rest. API keys set outside Runway aren't stored in it. The rest of the database isn't encrypted by Runway, so protect the machine and its backups.

Everyone you let sign in to your Runway can see everything in it.

## Data from Carta

If you connect Carta through its API, you sign in on Carta's own site and approve the access. Runway never sees your Carta password on this route.

- **What it reads:** your portfolios, the companies in them, your securities (option grants, RSUs and shares, with their vesting) and each company's share price.
- **What it's for:** showing your equity and counting it in your net worth. Nothing else.
- **What it changes at Carta:** nothing. The access is read-only.
- **Where it's kept:** in your own database, including a copy of what Carta sent for each company and grant. Carta's access tokens are encrypted.
- **Who we share it with:** nobody. We never receive it. It leaves your Runway only if you send it somewhere yourself, for example by connecting an AI assistant or making a backup.

**To stop:** disconnect Carta in Settings, which deletes the access tokens from Runway. Companies and grants already read stay until you remove them on the Equity page. You can also ask Carta to withdraw the access.

Runway for iPhone can instead read your grants from Carta's website. You sign in to Carta inside the app, and what it reads goes only to your Runway.

## Services Runway contacts

Runway contacts another service only for a feature that needs it. Most are off until you set them up, and each has its own privacy policy.

| Service | What it's used for |
|---|---|
| Plaid, SimpleFIN | Bank, card and investment data |
| Carta | Equity |
| Yahoo Finance, Finnhub | Prices for the investments you hold (the request names the ticker) |
| Realie | Home value estimates (the request includes the address) |
| Logo.dev | Merchant, bank and stock logos (the request names the merchant, bank or ticker) |
| Gmail (Google) | Finding emailed receipts, read-only |
| Apple Maps | Finding the store you're in, if you turn that on |
| Amazon, Target, Costco | Your orders, read by the iPhone app with your sign-in |
| Your browser's push service | Delivering notifications |
| Your own Ollama server | Optional AI suggestions |
| Your own Infisical server | Runway's own passwords and keys at each start, if you keep them there (nothing about your finances is sent) |

If you connect an AI assistant to Runway, the data it reads goes to that assistant's provider under their terms. You approve each assistant and can disconnect it in Settings.

## What we may receive

- **TestFlight:** if you install the iPhone app through TestFlight, Apple may give us crash reports, basic device and usage details, and any feedback you send.
- **GitHub:** anything you post in an issue or a security report. Issues are public, so don't put financial data in them.

This documentation site is hosted on GitHub Pages, and GitHub may log visitors' IP addresses.

## Keeping and deleting data

Your data stays until you delete it. You can remove items in Runway, or remove everything by deleting its database and backups. We hold no copy, so we can't retrieve or delete it for you.

## Children

Runway isn't meant for children under 13.

## Changes and contact

Changes to this policy are published here, and [every version is on GitHub](https://github.com/AnthonyPluth/Runway/commits/main/docs/src/content/docs/legal/privacy.md).

For questions, [open an issue](https://github.com/AnthonyPluth/Runway/issues). For anything sensitive, [send a private report](https://github.com/AnthonyPluth/Runway/security/advisories/new). How Runway protects your data is described in [Security and privacy](/Runway/reference/architecture/#security-and-privacy).
