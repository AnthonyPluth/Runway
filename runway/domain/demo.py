"""Made-up sample data for a preview or a demo: a few accounts, six months of transactions, bills and paychecks,
budgets and a home. Nothing here is real, and seeding refuses to touch a database that already has accounts."""
import math
import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, insert, select, update

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from ..providers import gmail
from ..storage import db
from ..storage import settings_keys as sk
from .forecast import NO_STATEMENT_DUE_DAYS
from . import storelookup
from .retail import apply
from .retail.store import RECEIPT, order_key
from ..storage.models import (Account, Asset, Budget, Category, Holding, InvAccount, Mailbox, ManualStatement, MonthBudget, PlaidAccount,
                              PlaidItem, Price, PriceMeta, ReceiptLookup, Recurring, RetailCharge, RetailItem, RetailOrder, Security,
                              SyncLog, Transaction)

ACCOUNTS = [
    # id, name, org, kind, balance
    ("demo-checking", "Everyday Checking", "Sample Bank", "checking", 4820.55),
    ("demo-savings", "High-Yield Savings", "Sample Bank", "savings", 18250.00),
    ("demo-card", "Rewards Visa", "Sample Card Co", "credit", -1342.18),
    ("demo-mortgage", "Home Mortgage", "Sample Lending", "loan", -284900.00),
    # A second card with no account paying it yet, so Overview has a warning that can be put away.
    ("demo-travel", "Travel Mastercard", "Sample Card Co", "credit", -236.40),
]

# name, account, amount (negative = out), frequency, day of month (or weekday offset), payee match, category
BILLS = [
    ("Paycheck", "demo-checking", 3150.00, "biweekly", None, "acme corp payroll", "Income"),
    ("Mortgage", "demo-checking", -2140.00, "monthly", 1, "sample lending mortgage", "Mortgage"),
    ("Electric", "demo-checking", -118.00, "monthly", 12, "city power & light", "Utilities"),
    ("Internet", "demo-card", -70.00, "monthly", 8, "fastnet internet", "Utilities"),
    ("Streaming", "demo-card", -15.49, "monthly", 20, "streamflix", "Subscriptions"),
    ("Music", "demo-card", -10.99, "monthly", 3, "tuneworld", "Subscriptions"),
    ("Gym", "demo-card", -45.00, "monthly", 5, "fit club", "Extra-Curriculars"),
]

# payee, category, low, high, times per month
EVERYDAY = [
    ("Green Grocer Market", "Groceries", 45, 160, 5),
    ("Corner Coffee", "Coffee & Snacks", 4, 9, 8),
    ("Taco Place", "Restaurants", 18, 55, 3),
    ("Pizza Palace", "Restaurants", 22, 48, 2),
    ("Fuel Stop", "Auto & Gas", 35, 60, 2),
    ("Online Store", "Shopping", 12, 140, 3),
    ("Hardware Depot", "Home Improvement", 20, 180, 1),
    ("City Pharmacy", "Pharmacy", 8, 40, 1),
]

BUDGETS = [("Groceries", 600), ("Restaurants", 250), ("Coffee & Snacks", 60), ("Shopping", 300)]
MONTH_BUDGETS = [("Shopping", 450)]   # this month's own amount (gifts, say); other months keep the usual one

# ticker, name, type, shares, price paid per share, yesterday's close, today's close: one up, one down, one barely moved
# (made-up tickers, so a live price service never has a quote that replaces these prices)
HOLDINGS = [
    ("DEMOTM", "Sample Total Market ETF", "etf", 42.0, 205.00, 281.40, 284.95),
    ("DEMOIN", "Sample International ETF", "etf", 60.0, 61.00, 68.20, 67.55),
    ("DEMOSI", "Sample Industries Inc", "equity", 15.0, 140.00, 192.10, 192.15),
]

# Two people's logins at the same card issuer through Plaid, each bringing in one card's statements (the cards'
# transactions still come through SimpleFIN), the second one needing its sign-in renewed, so Settings → Accounts has
# two connections to tell apart by their cards: login id, its card's account, Plaid's name for the card, its last
# digits, how many days ago it was connected and last synced, and its error. No Plaid keys are saved, so nothing syncs
# them.
PLAID_LOGINS = [
    ("demo-login-1", "demo-card", "Rewards Visa", "4092", 150, 0, None),
    ("demo-login-2", "demo-travel", "Travel Mastercard", "7731", 40, 3, "ITEM_LOGIN_REQUIRED"),
]

PART_PAYMENT = 400.0   # paid toward the card's latest statement a few days after it closed (at most half of it)


def seed(conn, today: date | None = None) -> int:
    """Fill an empty database with sample data. Returns the number of transactions added."""
    if conn.execute(select(func.count()).select_from(Account)).fetchone()[0]:
        raise SystemExit("This database already has accounts; sample data only goes into an empty one.")
    today = today or date.today()
    rnd = random.Random(42)   # the same sample every time
    for acct_id, name, org, kind, balance in ACCOUNTS:
        conn.execute(insert(Account).values(id=acct_id, name=name, org=org, kind=kind, balance=balance,
                                            balance_date=today.isoformat(), provider="simplefin",
                                            pay_from="demo-checking" if acct_id == "demo-card" else None,
                                            in_forecast=1 if kind in ("checking", "savings") else 0))

    txs: list[tuple] = []
    start = today - timedelta(days=180)

    def add(acct, day, amount, payee, category):
        if start <= day <= today:
            txs.append((f"{acct}|demo-{len(txs)}", acct, day.isoformat(), round(amount, 2), payee.upper(), payee, category))

    first_payday = start + timedelta(days=(4 - start.weekday()) % 7)   # Fridays
    for name, acct, amount, freq, dom, match, category in BILLS:
        anchor = first_payday if freq == "biweekly" else start.replace(day=dom)  # type: ignore[arg-type]  # monthly bills all have a day
        conn.execute(insert(Recurring).values(name=name, account_id=acct, amount=amount, frequency=freq,
                                              anchor_date=anchor.isoformat(), match=match))
        day = anchor
        while day <= today:
            add(acct, day, amount * (1 + rnd.uniform(-0.08, 0.08) if category == "Utilities" else 1), match.title(), category)
            if freq == "biweekly":
                day += timedelta(days=14)
            else:
                day = (day.replace(day=1) + timedelta(days=32)).replace(day=dom)  # type: ignore[arg-type]  # as above

    for offset in range(181):
        day = start + timedelta(days=offset)
        for payee, category, low, high, per_month in EVERYDAY:
            if rnd.random() < per_month / 30:
                add("demo-card", day, -rnd.uniform(low, high), payee, category)
        if day.day == 25:   # pay the card, move some to savings
            add("demo-checking", day, -1400, "Rewards Visa Payment", "Credit Card Payment")
            add("demo-card", day, 1400, "Payment Thank You", "Credit Card Payment")
            add("demo-checking", day, -500, "Transfer to Savings", "Transfer")
            add("demo-savings", day, 500, "Transfer from Checking", "Transfer")

    cols = ("id", "account_id", "posted", "amount", "description", "payee", "category")
    conn.execute(insert(Transaction), [{**dict(zip(cols, t, strict=True)), "category_source": "rule"} for t in txs])
    conn.execute(insert(Budget), [{"category": c, "amount": a} for c, a in BUDGETS])
    conn.execute(insert(MonthBudget), [{"category": c, "month": f"{today:%Y-%m}", "amount": a} for c, a in MONTH_BUDGETS])
    conn.execute(update(Category).where(Category.name.in_([c for c, _ in BUDGETS])).values(pay_with="demo-card"))
    # The card's latest statement, entered by hand (a card without Plaid): it closes on the 28th, due NO_STATEMENT_DUE_DAYS
    # later (as the forecast takes a statement with no due date to be).
    close = today.replace(day=28) if today.day >= 28 else (today.replace(day=1) - timedelta(days=1)).replace(day=28)
    prev = (close.replace(day=1) - timedelta(days=1)).replace(day=28)
    owed = -sum(t[3] for t in txs if t[1] == "demo-card" and prev.isoformat() < t[2] <= close.isoformat() and t[6] != "Credit Card Payment")
    conn.execute(insert(ManualStatement).values(account_id="demo-card", statement_date=close.isoformat(), balance=round(owed, 2),
                                                due_date=(close + timedelta(days=NO_STATEMENT_DUE_DAYS)).isoformat()))
    # A part payment a few days after it closed (once that day has come), so the card has less left to pay than its
    # statement.
    paid_on = close + timedelta(days=3)
    if paid_on <= today and owed > 0:
        part = round(min(PART_PAYMENT, owed / 2), 2)
        conn.execute(insert(Transaction), [
            {"id": f"{acct}|demo-part", "account_id": acct, "posted": paid_on.isoformat(), "amount": amount,
             "description": payee.upper(), "payee": payee, "category": "Credit Card Payment", "category_source": "rule"}
            for acct, amount, payee in (("demo-checking", -part, "Rewards Visa Payment"), ("demo-card", part, "Payment Thank You"))])
    conn.execute(insert(ManualStatement).values(account_id="demo-travel", statement_date=close.isoformat(), balance=236.40,
                                                due_date=(close + timedelta(days=NO_STATEMENT_DUE_DAYS)).isoformat()))
    conn.execute(insert(Asset).values(name="Sample House", kind="home", value=415000, as_of=today.isoformat(), yearly_change=3,
                                      loan_account_id="demo-mortgage"))
    for item_id, acct, name, mask, made, synced, error in PLAID_LOGINS:
        conn.execute(insert(PlaidItem).values(item_id=item_id, access_token="demo-not-a-token", institution_name="Sample Card Co",
                                              env="production", created_at=f"{today - timedelta(days=made)} 14:00:00",
                                              last_sync=f"{today - timedelta(days=synced)} 11:00:00", error=error, products="liabilities"))
        conn.execute(insert(PlaidAccount).values(plaid_account_id=f"{item_id}-card", item_id=item_id, name=name, mask=mask, type="credit",
                                                 subtype="credit card", ignored=0))
        conn.execute(update(Account).where(Account.id == acct).values(plaid_account_id=f"{item_id}-card"))
    # The app shows its "connect your bank" screen until a bank is set up. This address never resolves (.invalid), so
    # a Sync in a preview just fails; nothing is ever fetched.
    db.set_setting(conn, sk.SIMPLEFIN_ACCESS_URL, "https://demo:demo@sample-bank.invalid/simplefin")
    conn.execute(insert(SyncLog).values(ok=1, message="Sample data"))
    return len(txs)


# The made-up Ollama server `seed_ai_buttons` sets up (.example: nobody's server).
DEMO_OLLAMA = "http://ollama.example:11434"


def seed_ai_buttons(conn, today: date | None = None) -> None:
    """Opt-in, on top of `seed` (`run.py demo --ai-buttons`, which `make verify` passes): what the AI buttons need to show in
    a screenshot, so a plain demo never looks AI-enabled. Something waiting in To review, an order whose items have no
    category (its store last imported by Runway for iPhone) and an Ollama address. The address is
    made up and nothing here sends anything: the flows only look at the buttons, never click them."""
    today = today or date.today()
    for i, (payee, amount) in enumerate([("Corner Market", -23.40), ("Lakeside Cafe", -8.75), ("Hardware Depot", -61.20)]):
        conn.execute(insert(Transaction).values(id=f"demo-card|demo-review-{i}", account_id="demo-card", amount=amount,
                                                posted=(today - timedelta(days=i + 1)).isoformat(), description=payee.upper(),
                                                payee=payee, needs_review=1))
    order, placed = "amazon:111-0000000-0000001", (today - timedelta(days=3)).isoformat()
    conn.execute(insert(RetailOrder).values(id=order, retailer="amazon", order_number="111-0000000-0000001", channel="online",
                                            placed=placed, total=53.97, details=1, payment="Visa 1234"))
    conn.execute(insert(RetailItem), [
        {"order_id": order, "position": 0, "title": "Bamboo cutting board", "quantity": 1, "amount": 24.99},
        {"order_id": order, "position": 1, "title": "Desk lamp with USB port", "quantity": 1, "amount": 28.98}])
    conn.execute(insert(RetailCharge).values(id=f"{order}|1", order_id=order, date=placed, amount=-53.97, payment="Visa 1234"))
    # Imported that morning by Runway for iPhone, so the store list under Settings shows that wording.
    db.set_setting(conn, sk.retail_last("amazon"), f"{placed}T09:00:00")
    db.set_setting(conn, sk.retail_last_via("amazon"), "app")
    db.set_setting(conn, sk.OLLAMA_URL, DEMO_OLLAMA)


def seed_receipt(conn, today: date | None = None) -> None:
    """Opt-in, on top of `seed` (`run.py demo --receipt`, which `make verify` passes): a store purchase on the card, matched
    to its receipt, so the Transactions page has a receipt to expand: a few items with categories (one bought twice, one
    with a long name) and one with none, and the order's subtotal and tax. And a Costco one a few days before with no
    transaction to match: the register's names (stock codes, one of them long), a warehouse receipt's 24-digit number, two
    items in one category and one with none."""
    today = today or date.today()
    order, day = "target:900-0000-0000001", today.isoformat()
    items = [("Whole milk, 1 gal", 1, 3.89, "Groceries"), ("Sparkling water 12-pack, assorted flavors", 2, 11.98, "Groceries"),
             ("Dark chocolate bar", 3, 8.97, "Coffee & Snacks"), ("Dish soap refill", 1, 4.49, "Shopping"),
             ("Allergy relief tablets, 24 ct", 1, 9.79, "Pharmacy"), ("LED bulbs, 4 pack", 1, 7.99, "Home Improvement"),
             ("Reusable shopping bag", 1, 1.99, None)]
    subtotal = round(sum(amount for _, _, amount, _ in items), 2)
    tax = round(subtotal * 0.07, 2)
    total = round(subtotal + tax, 2)
    conn.execute(insert(Transaction).values(id="demo-card|demo-receipt", account_id="demo-card", amount=-total, posted=day,
                                            description="TARGET STORE 0000", payee="Target", category="Shopping"))
    conn.execute(insert(RetailOrder).values(id=order, retailer="target", order_number="900-0000-0000001", channel="store",
                                            placed=day, total=total, subtotal=subtotal, tax=tax, details=1, payment="Visa 1234"))
    conn.execute(insert(RetailItem), [{"order_id": order, "position": n, "title": title, "quantity": qty, "amount": amount,
                                       "category": category, "category_source": "manual" if category else None}
                                      for n, (title, qty, amount, category) in enumerate(items)])
    conn.execute(insert(RetailCharge).values(id=f"{order}|1", order_id=order, date=day, amount=-total, payment="Visa 1234",
                                             tx_id="demo-card|demo-receipt", match_source="auto"))
    _seed_warehouse_receipt(conn, today)


def _seed_warehouse_receipt(conn, today: date) -> None:
    order, day = "costco:210000000000000000000017", (today - timedelta(days=2)).isoformat()
    items = [("KS ORGANIC EXTRA VIRGIN OLIVE OIL COLD PRESSED 2L P210 SL365", 1, 18.49, "Groceries"),
             ("SPARKLING WTR 35/12OZ T9H6P120", 1, 14.99, "Groceries"), ("KS PAPER TOWEL 12PK P24", 1, 22.99, "Shopping"),
             ("LED BULB 4PK C3", 2, 19.98, "Home Improvement"), ("SHELF BIN SET 3PC T12H4 P48", 1, 24.99, None)]
    subtotal = round(sum(amount for _, _, amount, _ in items), 2)
    tax = round(subtotal * 0.07, 2)
    total = round(subtotal + tax, 2)
    conn.execute(insert(RetailOrder).values(id=order, retailer="costco", order_number="210000000000000000000017", channel="store",
                                            placed=day, total=total, subtotal=subtotal, tax=tax, details=1, payment="Visa 1234"))
    conn.execute(insert(RetailItem), [{"order_id": order, "position": n, "title": title, "quantity": qty, "amount": amount,
                                       "category": category, "category_source": "manual" if category else None}
                                      for n, (title, qty, amount, category) in enumerate(items)])
    conn.execute(insert(RetailCharge).values(id=f"{order}|1", order_id=order, date=day, amount=-total, payment="Visa 1234"))


# The made-up Gmail mailbox `seed_mailbox` connects (example.com: nobody's address).
DEMO_MAILBOX = "receipts@example.com"
# The made-up Gmail message id of the receipt `seed_mailbox` finds there.
DEMO_MESSAGE = "18c0000000000001"


def seed_mailbox(conn, today: date | None = None) -> None:
    """Opt-in, on top of `seed` (`run.py demo --mailbox`, which `make verify` passes): Email receipts set up, with a
    made-up Google OAuth client and one Gmail mailbox connected, so Settings has a mailbox to show, and a purchase's
    receipt found in it, so Transactions has one to show. The client, the token and the receipt are made up and nothing
    here reaches Google: the row is on only with the demo's Ollama address (`seed_ai_buttons`), and Disconnect's revoke
    goes to make verify's dead proxy."""
    today = today or date.today()
    db.set_setting(conn, sk.GOOGLE_CLIENT_ID, "000000000000-demo.apps.googleusercontent.com")
    db.set_setting(conn, sk.GOOGLE_CLIENT_SECRET, "demo-not-a-secret")
    gmail.keep(conn, DEMO_MAILBOX, "demo-not-a-token", datetime.combine(today - timedelta(days=12), time(9)).timestamp())
    _seed_email_receipt(conn, today)


# The store lookup's made-up Team ID and Key ID (each 10 letters and digits, as Apple's are).
DEMO_TEAM_ID, DEMO_KEY_ID = "A1B2C3D4E5", "F6G7H8I9J0"


def seed_store_lookup(conn) -> None:
    """Opt-in, on top of `seed` (`run.py demo --store-lookup`, which `make verify` passes): the store lookup's credentials
    saved, made up, with its switch left off, so Which card? is as it is without the lookup until a flow switches it on
    in Settings. The private key is made afresh each time and signs nothing Apple would take; nothing here reaches Apple
    (make verify's flows stand in for MapKit JS)."""
    key = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                                serialization.NoEncryption()).decode()
    storelookup.save(conn, team_id=DEMO_TEAM_ID, key_id=DEMO_KEY_ID, key=key)


def _seed_email_receipt(conn, today: date) -> None:
    """The emailed receipt of the latest Online Store purchase on the card, found in the demo mailbox: two made-up items
    and the tax, already categorized, with the purchase categorized by them, so Transactions has one to expand."""
    tx = conn.execute(select(Transaction.id, Transaction.amount, Transaction.posted)
                      .where(Transaction.account_id == "demo-card", Transaction.payee == "Online Store",
                             Transaction.posted <= today.isoformat())
                      .order_by(Transaction.posted.desc(), Transaction.id).limit(1)).fetchone()
    if not tx:
        return
    total = round(-tx["amount"], 2)
    subtotal = round(total / 1.07, 2)
    socks = round(subtotal * 0.6, 2)
    order, charge = order_key(RECEIPT, DEMO_MESSAGE), f"{RECEIPT}|{DEMO_MESSAGE}"
    conn.execute(insert(RetailOrder).values(id=order, retailer=RECEIPT, order_number=DEMO_MESSAGE, channel="email",
                                            placed=tx["posted"], total=total, subtotal=subtotal, tax=round(total - subtotal, 2),
                                            details=1))
    conn.execute(insert(RetailItem), [
        {"order_id": order, "position": 0, "title": "Merino hiking socks, 3 pair", "quantity": 1, "amount": socks,
         "category": "Shopping", "category_source": "ai", "confidence": 0.92},
        {"order_id": order, "position": 1, "title": "Insulated water bottle", "quantity": 1, "amount": round(subtotal - socks, 2),
         "category": "Shopping", "category_source": "ai", "confidence": 0.88}])
    conn.execute(insert(RetailCharge).values(id=charge, order_id=order, date=tx["posted"], amount=tx["amount"], tx_id=tx["id"],
                                             match_source=RECEIPT))
    mailbox = conn.execute(select(Mailbox.id).where(Mailbox.address == DEMO_MAILBOX)).scalar()
    conn.execute(insert(ReceiptLookup).values(tx_id=tx["id"], tries=0, last_try=tx["posted"], outcome="found",
                                              mailbox_id=mailbox, message_id=DEMO_MESSAGE))
    apply(conn, charge)


# parent, name, emoji: subcategories for the screens that show a hierarchy (opt-in: `seed_subcategories`)
SUBCATEGORIES = [("Groceries", "Pantry", "🥫"), ("Groceries", "Snacks & Sweets", "🍪"), ("Restaurants", "Takeout", "🥡")]


def seed_subcategories(conn) -> None:
    """Opt-in, on top of `seed` (and `seed_receipt`, if that's used; `run.py demo --subcategories`, which `make verify`
    passes): Pantry and Snacks & Sweets under Groceries, Takeout under Restaurants, so the Transactions list, a receipt,
    the category picker and the Budget page have subcategories to show. Every other Green Grocer Market purchase and every
    Pizza Palace one go into them, the receipt's chocolate and sparkling water, and Snacks & Sweets has a budget."""
    from . import categories
    for parent, name, icon in SUBCATEGORIES:
        categories.add(conn, name, parent=parent)
        categories.set_look(conn, name, icon, None)
    grocer = [r["id"] for r in conn.execute(select(Transaction.id).where(Transaction.payee == "Green Grocer Market").order_by(Transaction.posted.desc()))]
    for i, tx_id in enumerate(grocer):
        if i % 2 == 0:
            conn.execute(update(Transaction).where(Transaction.id == tx_id).values(category="Pantry"))
    conn.execute(update(Transaction).where(Transaction.payee == "Pizza Palace").values(category="Takeout"))
    for title, category in (("Dark chocolate bar", "Snacks & Sweets"), ("Sparkling water 12-pack, assorted flavors", "Pantry")):
        conn.execute(update(RetailItem).where(RetailItem.title == title).values(category=category))
    conn.execute(insert(Budget).values(category="Snacks & Sweets", amount=40))


def seed_investments(conn, today: date) -> None:
    """A brokerage account with three holdings and a year of closes, so the Investments page has a day's gain, a day's
    loss and a nearly flat day to show."""
    total = 0.0
    conn.execute(insert(InvAccount).values(id="demo-brokerage", item_id="demo-item", name="Sample Brokerage", type="investment",
                                           subtype="brokerage", mask="0000", currency="USD", source="plaid",
                                           institution="Sample Brokerage Co", account_id="pl:demo-brokerage"))
    for ticker, name, kind, shares, paid, before, close in HOLDINGS:
        value = round(shares * close, 2)
        total += value
        conn.execute(insert(Security).values(id=f"demo-{ticker}", ticker=ticker, name=name, type=kind, is_cash=0, close_price=close,
                                             close_as_of=today.isoformat()))
        conn.execute(insert(Holding).values(account_id="demo-brokerage", security_id=f"demo-{ticker}", quantity=shares, price=close,
                                            price_as_of=today.isoformat(), value=value, cost_basis=round(shares * paid, 2)))
        # A year of closes before yesterday's: a steady climb with a wobble, so the page's charts have something to draw.
        closes = [(today - timedelta(days=k), round(before * (1 - 0.15 * k / 365) * (1 + 0.012 * math.sin(k / 5 + len(ticker))), 2))
                  for k in range(2, 366)]
        closes += [(today - timedelta(days=1), before), (today, close)]
        conn.execute(insert(Price), [{"ticker": ticker, "date": d.isoformat(), "close": c, "adjclose": c} for d, c in closes])
        conn.execute(insert(PriceMeta).values(ticker=ticker, fetched_at=f"{today.isoformat()}T00:00:00", ok=1, splits="[]"))
    conn.execute(update(InvAccount).where(InvAccount.id == "demo-brokerage").values(balance=round(total, 2)))
    # What a Plaid investments sync also writes: the account Net worth counts (see providers/plaid.py's match_investment).
    conn.execute(insert(Account).values(id="pl:demo-brokerage", name="Sample Brokerage", org="Sample Brokerage Co", kind="investment",
                                        balance=round(total, 2), balance_date=today.isoformat(), provider="plaid",
                                        provider_since=today.isoformat()))
