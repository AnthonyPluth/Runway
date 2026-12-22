// @vitest-environment jsdom
import { render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn().mockResolvedValue({}), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { viewport } from "$lib/phone.svelte";
import { categories } from "$lib/categories.svelte";
import { category, tx, txSplit, txOrder } from "../../../test/fixtures";
import TxRow from "./TxRow.svelte";
import { pickCategory, pickedValue } from "../../../test/pick";
import type { Tx } from "./types";

const props = (t: Tx, extra: Record<string, unknown> = {}) => ({
  t, review: false, selected: false, selecting: false, recurring: [], onselect: vi.fn(), onsave: vi.fn().mockResolvedValue(undefined), onchanged: vi.fn(), ...extra,
});
const row = () => screen.getByRole("listitem");

beforeEach(() => {
  categories.list = [category("Coffee", { icon: "☕" }), category("Groceries", { icon: "🛒" }), category("Salary", { is_income: true })];
  app.state = null;
  vi.mocked(api).mockClear();
});

describe("TxRow delete button", () => {
  afterEach(() => { viewport.phone = false; });
  it("shows the trash button off a phone", () => {
    render(TxRow, props(tx()));
    expect(screen.getByRole("button", { name: "Delete Blue Bottle" })).toBeInTheDocument();
  });
  it("does not render the trash button on a phone", () => {
    viewport.phone = true;
    render(TxRow, props(tx()));
    expect(screen.queryByRole("button", { name: /^Delete / })).not.toBeInTheDocument();
  });
});

describe("TxRow", () => {
  it("shows a subcategory as plain text of its own name, no emoji, the whole path as the tooltip, and names it with its parent", () => {
    categories.list = [...categories.list, category("Dining", { icon: "🍽️" }),
      category("Takeout", { icon: "🥡", parent: "Dining", path: ["Dining", "Takeout"], depth: 1, top: "Dining" })];
    render(TxRow, props(tx({ category: "Takeout" })));
    const button = screen.getByRole("combobox", { name: "Category for Blue Bottle: Takeout, in Dining" });
    expect(button).toHaveTextContent(/^Takeout$/);
    expect(within(button).getByText("Takeout")).toHaveAttribute("title", "Dining > Takeout");
    expect(button.querySelector("svg")).toBeNull();
    expect(button).toHaveClass("phone:h-11");   // a 44 px tap target on a phone
  });

  it("keeps an amber 'Choose category' for an uncategorized row", () => {
    render(TxRow, props(tx({ category: null })));
    const button = screen.getByRole("combobox", { name: "Category for Blue Bottle" });
    expect(within(button).getByText("Choose category")).toHaveClass("text-warning");
    expect(button.querySelector("svg")).toBeNull();
  });

  it("shows the merchant, the formatted amount and the category", () => {
    render(TxRow, props(tx()));
    expect(within(row()).getByText("Blue Bottle")).toBeInTheDocument();
    expect(within(row()).getByText("−$12.50")).toBeInTheDocument();
    expect(within(row()).getByText("Coffee")).toBeInTheDocument();
  });

  it("under a category filter, shows a split one's part: its amount of the whole, and a picker for just that part", async () => {
    const p = props(tx({ amount: -100, is_split: 1, splits: [txSplit("Groceries", -60), txSplit("Coffee", -40)],
      match: { amount: -60, categories: ["Groceries"] } }), { family: ["Groceries"] });
    render(TxRow, p);
    expect(within(row()).getByText("−$60.00")).toBeInTheDocument();
    expect(within(row()).getByText("of $100.00")).toBeInTheDocument();
    expect(within(row()).queryByText(/\$40\.00/)).not.toBeInTheDocument();
    await pickCategory(screen.getByRole("combobox", { name: /^Category for the Groceries part of Blue Bottle(:|$)/ }), "Coffee");
    expect(p.onsave).toHaveBeenCalledWith("Coffee");
  });

  it("leaves the account out of the row when the list is filtered to it", () => {
    render(TxRow, props(tx(), { oneAccount: true }));
    expect(within(row()).queryByTitle("Checking")).not.toBeInTheDocument();
  });

  it("gives whatever can truncate a title with its full text", () => {
    render(TxRow, props(tx()));
    expect(within(row()).getByText("Blue Bottle")).toHaveAttribute("title", "Blue Bottle");
    expect(within(row()).getByText("Coffee")).toHaveAttribute("title", "Coffee");
  });

  it("makes money coming in green and bold, and leaves spending plain", () => {
    const { unmount } = render(TxRow, props(tx({ amount: 2500 })));
    expect(screen.getByText("+$2,500.00")).toHaveClass("text-good", "font-semibold");
    unmount();
    render(TxRow, props(tx()));
    expect(screen.getByText("−$12.50")).not.toHaveClass("text-good");
  });

  it("falls back to the description when there's no merchant name", () => {
    render(TxRow, props(tx({ payee: null, description: "ACH TRANSFER" })));
    expect(within(row()).getByText("ACH TRANSFER")).toBeInTheDocument();
  });

  it("opens the details (the sheet) from the name, which is stretched over the row; there is no chevron", async () => {
    const onopen = vi.fn();
    render(TxRow, props(tx(), { onopen }));
    await userEvent.click(within(row()).getByRole("button", { name: "Blue Bottle" }));
    expect(onopen).toHaveBeenCalledTimes(1);
    expect(within(row()).getByRole("button", { name: "Blue Bottle" })).toHaveClass("after:absolute", "after:inset-0");
    expect(within(row()).queryByRole("button", { name: /^Details for/ })).not.toBeInTheDocument();
  });

  it("keeps the stretched details overlay to the summary line, so an open split editor's controls stay clickable", async () => {
    render(TxRow, props(tx()));
    await userEvent.click(screen.getByRole("button", { name: "Split" }));
    const editor = screen.getByText("Split $12.50");
    const summary = within(row()).getByRole("button", { name: "Blue Bottle" }).closest(".relative")!;
    expect(summary.contains(editor)).toBe(false);
  });

  it("leaves a posted row unmarked: no Projected label or italic", () => {
    const { container } = render(TxRow, props(tx()));
    expect(screen.queryByText("Projected")).not.toBeInTheDocument();
    expect(container.querySelector(".italic, [data-projected]")).toBeNull();
  });

  it("dims a pending amount as well as badging it", () => {
    render(TxRow, props(tx({ pending: 1 })));
    expect(within(row()).getByText("−$12.50")).toHaveClass("opacity-70");
  });

  it("marks a transfer with a small ⇄ before its category, but not what's ignored", () => {
    categories.list.push(category("Transfer", { is_transfer: 1 }), category("Ignore", { is_transfer: 1 }));
    const { unmount } = render(TxRow, props(tx({ category: "Transfer" })));
    expect(within(row()).getByLabelText("Transfer")).toBeInTheDocument();
    unmount();
    render(TxRow, props(tx({ category: "Ignore" })));
    expect(within(row()).queryByLabelText("Transfer")).not.toBeInTheDocument();
  });

  it("keeps the transfer cue in the button's accessible name, which hides the ⇄ icon's own label", () => {
    categories.list.push(category("Transfer", { is_transfer: 1 }), category("Ignore", { is_transfer: 1 }));
    const { unmount } = render(TxRow, props(tx({ category: "Transfer" })));
    expect(screen.getByRole("combobox", { name: "Category for Blue Bottle, a transfer: Transfer" })).toBeInTheDocument();
    unmount();
    render(TxRow, props(tx({ category: "Ignore" })));
    expect(screen.getByRole("combobox", { name: "Category for Blue Bottle: Ignore" })).toBeInTheDocument();
  });

  it("shows the saved category again when a pick couldn't be saved", async () => {
    render(TxRow, props(tx(), { onsave: vi.fn().mockResolvedValue(false) }));
    const select = screen.getByRole("combobox", { name: /^Category for Blue Bottle(:|$)/ });
    await pickCategory(select, "Groceries");
    await vi.waitFor(() => expect(pickedValue(select)).toBe("Coffee"));
  });

  describe("logo", () => {
    it("shows the merchant's logo when it has one", () => {
      const { container } = render(TxRow, props(tx({ logo: "/logos/bb.png" })));
      expect(container.querySelector("img")).toHaveAttribute("src", "/logos/bb.png");
    });

    it("shows a card payment's card's bank's logo, or that bank's letter, unless it has a logo of its own", () => {
      app.state = { connected: true, brands: { card: { institution: "Contoso Bank", initial: "C", src: "/logos/contoso.png" },
        plain: { institution: "Fabrikam", initial: "F", src: null } } };
      const pay = { payee: "Payment To Northwind Visa", category: null };
      let r = render(TxRow, props(tx({ ...pay, logo: null, logo_account: "card" }), { oneAccount: true }));
      expect(r.container.querySelector("img")).toHaveAttribute("src", "/logos/contoso.png");
      r.unmount();
      r = render(TxRow, props(tx({ ...pay, logo: null, logo_account: "plain" }), { oneAccount: true }));
      expect(r.container.querySelector("img")).toBeNull();
      expect(screen.getByText("F", { selector: "span[aria-hidden=true]" })).toBeInTheDocument();
      r.unmount();
      r = render(TxRow, props(tx({ ...pay, logo: "/logos/chosen.png", logo_account: "card" }), { oneAccount: true }));
      expect(r.container.querySelector("img")).toHaveAttribute("src", "/logos/chosen.png");
    });

    it("shows the merchant's first letter when it doesn't", () => {
      const { container } = render(TxRow, props(tx({ logo: null })));
      expect(container.querySelector("img")).toBeNull();
      expect(screen.getByText("B", { selector: "span[aria-hidden=true]" })).toBeInTheDocument();
    });

    it("skips leading punctuation when picking the letter, and uses ? if there's nothing", () => {
      const { unmount } = render(TxRow, props(tx({ payee: "*sq Joe's" })));
      expect(screen.getByText("S", { selector: "span[aria-hidden=true]" })).toBeInTheDocument();
      unmount();
      render(TxRow, props(tx({ payee: null, description: null })));
      expect(screen.getByText("?", { selector: "span[aria-hidden=true]" })).toBeInTheDocument();
    });
  });

  describe("badges", () => {
    it("says Pending first in the muted line", () => {
      render(TxRow, props(tx({ pending: 1 })));
      expect(screen.getByText("Pending")).toBeInTheDocument();
    });

    it("says Needs review under the amount, except on the Review tab where everything does", () => {
      const { unmount } = render(TxRow, props(tx({ needs_review: 1 })));
      expect(screen.getByText("Needs review")).toBeInTheDocument();
      unmount();
      render(TxRow, props(tx({ needs_review: 1 }), { review: true }));
      expect(screen.queryByText("Needs review")).not.toBeInTheDocument();
    });
  });

  describe("category", () => {
    it("asks for one when there is none", () => {
      render(TxRow, props(tx({ category: null })));
      expect(within(row()).getByText("Choose category")).toBeInTheDocument();
    });

    it("saves as soon as you pick another", async () => {
      const p = props(tx());
      render(TxRow, p);
      await pickCategory(screen.getByRole("combobox", { name: /^Category for Blue Bottle(:|$)/ }), "Groceries");
      expect(p.onsave).toHaveBeenCalledWith("Groceries");
    });

    it("doesn't save when the blank option is picked", async () => {
      const p = props(tx());
      render(TxRow, p);
      await pickCategory(screen.getByRole("combobox", { name: /^Category for Blue Bottle(:|$)/ }), "");
      expect(p.onsave).not.toHaveBeenCalled();
    });

    it("shows the AI's confidence and lets you accept its suggestion with a ✓", async () => {
      const onaccept = vi.fn();
      const p = props(tx({ needs_review: 1, category_source: "ai", confidence: 0.87 }), { onaccept });
      render(TxRow, p);
      expect(screen.getByText("87%")).toBeInTheDocument();
      const check = screen.getByRole("button", { name: "Accept Coffee for Blue Bottle" });
      expect(check).toHaveClass("phone:size-11");
      expect(check).toHaveAttribute("title", "Accept Coffee · set by the AI (87%)");
      await userEvent.click(check);
      expect(onaccept).toHaveBeenCalledTimes(1);
      expect(p.onsave).not.toHaveBeenCalled();
    });

    it("offers Accept for whatever set it: a rule or past choices as well as the AI", () => {
      const { unmount } = render(TxRow, props(tx({ needs_review: 1, category_source: "rule" }), { onaccept: vi.fn() }));
      expect(screen.getByRole("button", { name: "Accept Coffee for Blue Bottle" })).toHaveAttribute("title", "Accept Coffee · set by a rule");
      unmount();
      render(TxRow, props(tx({ needs_review: 1, category_source: "history" }), { onaccept: vi.fn() }));
      expect(screen.getByRole("button", { name: "Accept Coffee for Blue Bottle" })).toHaveAttribute("title", "Accept Coffee · set by your past choices");
    });

    it("has nothing to accept without a category, or once reviewed", () => {
      const { unmount } = render(TxRow, props(tx({ needs_review: 1, category: null }), { onaccept: vi.fn() }));
      expect(screen.queryByRole("button", { name: /^Accept/ })).not.toBeInTheDocument();
      unmount();
      render(TxRow, props(tx({ needs_review: 0 }), { onaccept: vi.fn() }));
      expect(screen.queryByRole("button", { name: /^Accept/ })).not.toBeInTheDocument();
    });

    it("keeps a category picked again on a row waiting for review (that accepts it)", async () => {
      const p = props(tx({ needs_review: 1, category_source: "ai" }));
      render(TxRow, p);
      await pickCategory(screen.getByRole("combobox", { name: /^Category for Blue Bottle(:|$)/ }), "Coffee");
      expect(p.onsave).toHaveBeenCalledWith("Coffee");
    });

    it("tells a screen reader which cell is the account and which the amount", () => {
      render(TxRow, props(tx()));
      expect(within(row()).getByText("Account:")).toHaveClass("sr-only");
      expect(within(row()).getByText("Amount:")).toHaveClass("sr-only");
    });
  });

  describe("split", () => {
    const split = tx({ is_split: 1, category: null, amount: -30, splits: [txSplit("Groceries", -20), txSplit("Coffee", -10, { note: "beans" })] });

    it("says Split · N parts, with each part's category and amount as its tooltip, instead of a category", () => {
      render(TxRow, props(split));
      expect(screen.queryByText("split")).not.toBeInTheDocument();
      const button = screen.getByRole("button", { name: "Split · 2 parts" });
      expect(button).toHaveAttribute("title", "Groceries $20.00, Coffee $10.00");
      expect(screen.queryByRole("combobox", { name: /Category for/ })).not.toBeInTheDocument();
    });

    it("opens the split editor when clicked", async () => {
      render(TxRow, props(split));
      await userEvent.click(screen.getByRole("button", { name: "Split · 2 parts" }));
      expect(screen.getByText("Split $30.00")).toBeInTheDocument();
    });

    it("offers to split an ordinary transaction, and closes the editor on Cancel", async () => {
      render(TxRow, props(tx()));
      await userEvent.click(screen.getByRole("button", { name: "Split" }));
      expect(screen.getByText("Split $12.50")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(screen.queryByText("Split $12.50")).not.toBeInTheDocument();
    });
  });

  describe("selecting", () => {
    it("in Select mode, a tap anywhere on the row ticks it instead of opening anything", async () => {
      const onopen = vi.fn();
      const p = props(tx(), { selecting: true, onopen });
      render(TxRow, p);
      await userEvent.click(within(row()).getByRole("button", { name: "Blue Bottle" }));
      expect(p.onselect).toHaveBeenCalledWith(expect.any(MouseEvent), true);
      expect(onopen).not.toHaveBeenCalled();
      expect(screen.getByRole("checkbox")).toHaveClass("max-md:size-5");
    });

    it("rings the row the keyboard is on", () => {
      render(TxRow, props(tx(), { focused: true }));
      expect(row()).toHaveClass("ring-2");
      expect(row()).toHaveAttribute("data-focused");
    });

    it("reports a checked box along with the click, so shift-click ranges can work", async () => {
      const p = props(tx());
      render(TxRow, p);
      await userEvent.click(screen.getByRole("checkbox", { name: "Select Blue Bottle" }));
      expect(p.onselect).toHaveBeenCalledWith(expect.any(MouseEvent), true);
    });

    it("highlights a selected row", () => {
      render(TxRow, props(tx(), { selected: true }));
      expect(row()).toHaveClass("bg-primary/15");
      expect(screen.getByRole("checkbox")).toBeChecked();
    });
  });

  describe("recurring link", () => {
    it("names the recurring item a transaction is linked to", () => {
      render(TxRow, props(tx({ recurring_id: 5, recurring_name: "Coffee club" })));
      const link = screen.getByRole("button", { name: "Recurring: Coffee club (click to change)" });
      expect(link).toHaveClass("text-primary");
      expect(link).toHaveAttribute("title", "Recurring: Coffee club (click to change)");
    });

    it("opens the picker to link one, and saves the choice", async () => {
      const p = props(tx(), { recurring: [{ id: 5, name: "Coffee club", frequency: "monthly", account_id: "a1" }] });
      render(TxRow, p);
      await userEvent.click(screen.getByRole("button", { name: "Link to a recurring item" }));
      await userEvent.selectOptions(screen.getByRole("combobox", { name: "Recurring item for this transaction" }), "5");
      expect(api).toHaveBeenCalledWith("/api/transactions/t1/recurring", { method: "POST", body: { recurring_id: 5 } });
      expect(p.onchanged).toHaveBeenCalled();
    });
  });

  describe("retail order", () => {
    const withOrder = tx({ retail: txOrder({ items: 3 }) });

    it("shows a receipt badge, labelled with the order, and only loads its items when you open it", async () => {
      vi.mocked(api).mockResolvedValue({ id: "o1", retailer: "amazon", order_number: "111", items: [], charges: [], url: "" });
      render(TxRow, props(withOrder));
      const toggle = screen.getByRole("button", { name: "Receipt: Amazon · 3 items" });
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(api).not.toHaveBeenCalled();
      await userEvent.click(toggle);
      expect(toggle).toHaveAttribute("aria-expanded", "true");
      expect(api).toHaveBeenCalledWith("/api/retail/orders/o1", { keep: true });
      await userEvent.click(toggle);
      expect(toggle).toHaveAttribute("aria-expanded", "false");
    });

    it("shows the order under the row as its charges and categories, with no store header", async () => {
      vi.mocked(api).mockResolvedValue({ id: "o1", retailer: "target", channel: "store", order_number: "900-1", placed: "2026-09-26", total: 10, details: 1, url: "https://www.target.com/orders",
        items: [{ id: 1, title: "Tea", quantity: 1, amount: 10, category: "Coffee" }],
        charges: [{ id: "c1", amount: -10, date: "2026-09-26", tx_id: "t1", payee: "Target", posted: "2026-09-26", account_name: "Visa", applied: "category" }] });
      render(TxRow, props(withOrder));
      await userEvent.click(screen.getByRole("button", { name: "Receipt: Amazon · 3 items" }));
      expect(await screen.findByRole("link", { name: /Matched to Target/ })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /^Coffee/ })).toHaveAttribute("aria-expanded", "false");
      expect(screen.getByText("Receipt 900-1")).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "Target" })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Receipt: Amazon · 3 items" }));
    });

    it("titles a store order's button by its store", () => {
      render(TxRow, props(withOrder));
      expect(screen.getByRole("button", { name: "Receipt: Amazon · 3 items" })).toHaveAttribute("title", "Show what was in this Amazon order");
    });

    it("labels an emailed receipt's button by the payee, and says it's a receipt", async () => {
      vi.mocked(api).mockResolvedValue({ id: "receipt:m1", retailer: "receipt", order_number: "m1", items: [], charges: [], url: null, payee: "Fernhill Outfitters" });
      render(TxRow, props(tx({ payee: "Fernhill Outfitters", retail: txOrder({ order_id: "receipt:m1", retailer: "receipt", items: 2 }) })));
      const toggle = screen.getByRole("button", { name: "Receipt: Fernhill Outfitters" });
      expect(toggle).toHaveAttribute("title", "Show what was on this receipt");
      await userEvent.click(toggle);
      expect(toggle).toHaveAttribute("title", "Hide the receipt");
    });

    it("says a category its receipt's items set came from the receipt, and a store order's as before", () => {
      const { unmount } = render(TxRow, props(tx({ needs_review: 1, category_source: "retail", retail: txOrder({ retailer: "receipt" }) }), { onaccept: vi.fn() }));
      expect(screen.getByRole("button", { name: "Accept Coffee for Blue Bottle" })).toHaveAttribute("title", "Accept Coffee · set from receipt");
      unmount();
      render(TxRow, props(tx({ needs_review: 1, category_source: "retail", retail: txOrder() }), { onaccept: vi.fn() }));
      expect(screen.getByRole("button", { name: "Accept Coffee for Blue Bottle" })).toHaveAttribute("title", "Accept Coffee · set by the store order");
    });
  });

  describe("quiet row", () => {
    it("puts date · account · category on one muted line, with the year only when it isn't this year's", () => {
      const { unmount } = render(TxRow, props(tx({ posted: "2026-12-08", account_name: "Shared Checking" }), { today: "2026-12-09" }));
      const line = screen.getByText("Shared Checking").closest("div")!;
      expect(line).toHaveTextContent(/Dec 8 ·\s*Account:\s*Shared Checking · Coffee/);
      expect(line).toHaveClass("text-muted-foreground");
      unmount();
      render(TxRow, props(tx({ posted: "2025-12-08" }), { today: "2026-12-09" }));
      expect(screen.getByText("Dec 8, 2025")).toBeInTheDocument();
    });

    it("has no bank badge, chevron or category emoji", () => {
      app.state = { connected: true, brands: { a1: { institution: "SimpleFIN Bridge", initial: "S" } } };
      render(TxRow, props(tx({ account_name: "Shared Checking" })));
      expect(row().querySelector("[data-account-badge]")).toBeNull();
      expect(within(row()).queryByText("☕")).not.toBeInTheDocument();
      expect(row().querySelector("svg.lucide-chevron-right")).toBeNull();
    });

    it("has no badge when the list is filtered to one account", () => {
      render(TxRow, props(tx(), { oneAccount: true }));
      expect(row().querySelector("[data-account-badge]")).toBeNull();
    });

    it("on a touch screen, shows the repeat icon only once it's linked (linking is in the sheet)", () => {
      render(TxRow, props(tx()));
      expect(within(row()).getByRole("button", { name: "Link to a recurring item" })).toHaveClass("[@media(hover:none)]:hidden");
    });

    it("hides row actions until hover only where the device can hover, so a touch screen always shows them", () => {
      render(TxRow, props(tx()));
      const split = within(row()).getByRole("button", { name: "Split" });
      expect(split).toHaveClass("hoverable:opacity-0", "hoverable:group-hover:opacity-100", "hoverable:group-focus-within:opacity-100");
      expect(split).not.toHaveClass("opacity-0");
      expect(screen.getByRole("checkbox", { name: "Select Blue Bottle" }).closest("label")).toHaveClass("hoverable:md:opacity-0");
    });
  });
});
