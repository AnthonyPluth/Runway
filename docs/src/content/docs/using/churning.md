---
title: Cards & rewards
description: Sign-up bonuses, 5/24, annual fees, card benefits, bank bonuses and the cards you want next.
sidebar:
  order: 8
---

Cards & rewards (the old Churning) is for credit cards and bank accounts opened for their sign-up bonuses, for you and your partner, at `#cards` in the sidebar's Tools and in More on a phone; `#churning/…` addresses still open it. The figures for 5/24, annual fees and bonuses sit over four tabs: **Overview** (Upcoming, Planned, Which card? and Rewards), **Cards**, **Benefits** and **Bank bonuses**. With more than one person's cards, a switch above them picks whose to show.

![Runway's Cards & rewards page on a desktop: the 5/24, annual fee and bonus figures over the Overview tab](../../../../../screenshots/churning-desktop.png)

## Cards

- **Found on your accounts:** every credit card Runway already syncs that isn't a churning card yet, pre-filled from what the bank reported. **Add** opens the form to review it; **Dismiss** hides one. Banks don't say when a card was opened, so check the date: 5/24 and the bonus rules depend on it.
- **Adding a card:** whose it is, the bank, the card, the day it was opened and the annual fee up front, with earning rates, the sign-up bonus, benefits, your plan and more details in sections that start closed. The annual fee posts in the card's anniversary month.
- **Fill in the rest:** with Ollama set up, a button asks the model about the card (what it earns, the fee, benefits, the current public bonus) and fills what's still empty, marked "Suggested by AI, check before saving". It answers from the model's memory, without a web search, so it may be out of date; only the bank's and card's names are sent. Nothing is saved until you add the card.
- **5/24** per person, with the day each card stops counting (authorized-user, business and product-changed cards left out).
- **Annual fees** coming up, with your plan for each card: keep it, or downgrade or close it and be reminded before the fee. The fee shows net of the credits you use, and lands in the cash-flow forecast through the card's statement unless you plan to close the card first.
- **Bonus spending** is followed from the linked account, counted the way Reports counts spending, with how much a day the rest needs. When a bonus can be earned again follows each bank's commonly reported rule, which you can override.

## Benefits and bank bonuses

- **Benefits and credits:** what's left this period, **Mark used** (asking how much of a credit), and reminders before a credit resets.
- **Bank bonuses:** direct deposits followed from the linked account, due dates, safe-to-close days and fee-waiver reminders, and bonus money per year. Paid or closed bonuses fold into a collapsed group.
- **Which card?** answers which card to use for a purchase by category and an amount if you like, including rates earned only through an issuer's travel portal: your three best cards, the best first and then the next best, each with what it earns and the return. It is the **Which card?** button in the header (one tap from any page; on a phone, the card icon beside the page's title), and the Overview's Which card? section opens that same sheet. It starts on "Anything (base rates)" and doesn't remember the last category you asked about; with the [store lookup](#the-store-youre-in) on, it can find the store you're in. **Rewards** estimates your points by program at values you can change. It lists the banks' own points (Chase, Amex, Citi, Capital One, Bilt, Bank of America and Wells Fargo) and the big airline and hotel programs; add any other, with what a point is worth to you, under **Point values**. Cash back has no balance to enter: what it earned is under **Earned this year**.
- **Planned:** the cards and bank bonuses you want next, with what's in the way (5/24, bonus rules) and the earliest day to apply, plus your own to-dos.

Deadlines are amber, the one colour for what needs you: within 30 days or once overdue, and bolder within 7. A card that is closed, or a bank bonus that is paid, is shown at a lighter strength. What can be put back offers Undo in a toast; what can't (deleting a card with its benefits) asks first.

AI assistants connected over [MCP](/Runway/using/mcp/) can read all of this, and change it once you allow it.

## The store you're in

Which card? can find the store you're standing in and rank your cards for it, with Apple Maps in your browser. It's off until you turn it on, and needs a MapKit JS key from an Apple Developer account.

1. **Make a MapKit JS key.** In your Apple Developer account, under Certificates, Identifiers & Profiles, add a Maps ID (Identifiers), then a key with MapKit JS turned on for that Maps ID (Keys). Download the key's `.p8` file (Apple offers it only once) and note its Key ID and your Team ID (shown in your membership details). Apple's guide: [Create a Maps identifier and private key](https://developer.apple.com/help/account/capabilities/create-a-maps-identifier-and-private-key/).
2. **Set it.** The [variables](/Runway/reference/configuration/#service-keys) are `MAPKIT_TEAM_ID`, `MAPKIT_KEY_ID` and `MAPKIT_PRIVATE_KEY` (the `.p8` file). Then start Runway again.
3. **Turn it on.** In Settings › Services › **Store lookup**, there once all three are set, turn on **Find the store I'm in for Which card?**. Runway never shows the private key or sends it to your browser. A Runway page that was already open offers the lookup once it's reloaded: a page lets Apple's script in only when it loads with the lookup on. Runway signs each token for its own address, so set `RUNWAY_PUBLIC_URL` when you reach it through a proxy or by another name. Browsers give a page the location only over HTTPS (or at `localhost`).
4. **Use it.** The first time, open Which card? and tap **Use my location**, and your browser asks whether to share your location. After that, Which card? looks each time you open it: "Finding where you are…" (the picker works meanwhile), then the store clearly nearest with its category and your cards ranked for it, or "A few places are close by" to pick from. **Wrong store?** lists the other places, and **Pick a category instead** goes back to the picker; picking a category yourself always wins. When nothing is found, or the search fails or takes too long (6 seconds for the whole lookup once your location is allowed), it says "No store found nearby." with **Try again**. When your location doesn't come (your browser can't find it, it takes more than those 6 seconds, or the question about sharing it goes unanswered for 30 seconds), it says "Couldn’t get your location." with **Try again**. With your location blocked, Which card? is as it is with the lookup off.

In the [iPhone app](/Runway/start/ios/#your-location) it works the same way, with the iPhone asking whether Runway may use your location instead of the browser. An app from before this was added can't ask, so Which card? there is as it is with the lookup off until you update the app.

Your location goes from your browser (or the app) straight to Apple Maps, which answers with the places within 150 m. Runway's server never receives your location or the places Apple finds: all the browser asks it for is a token for Apple that lasts 5 minutes (at most 30 an hour for each signed-in session, or for everyone together when sign-in is off), and nothing about a lookup is kept in Runway's database or your browser. The token request carries no location, and Runway's log lists it like any other request: the address it came from, its path, the answer's status and how long it took. Apple's script is loaded only when a lookup runs, never with the lookup off. A place's kind (a cafe, a supermarket, a gas station) picks the category by name among yours, a subcategory before its parent ("Restaurants", "Groceries", "Auto & Gas"); a place whose kind matches none of your categories is ranked at base rates ("Anything").
