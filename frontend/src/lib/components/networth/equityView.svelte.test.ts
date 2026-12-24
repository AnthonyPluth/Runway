// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
const phone = vi.hoisted(() => ({ phone: false }));
vi.mock("$lib/phone.svelte", () => ({ viewport: phone, isPhone: () => phone.phone, PHONE_QUERY: "" }));
vi.mock("$lib/app.svelte", () => ({ app: { state: { brands: {}, connected: true }, version: 0 }, refreshState: vi.fn(), reload: vi.fn(), syncNow: vi.fn() }));

import { api } from "$lib/api";
import { toast } from "svelte-sonner";
import Accounts from "../../../pages/Accounts.svelte";
import Investments from "../../../pages/Investments.svelte";

const calls = (path: string) => vi.mocked(api).mock.calls.filter((c) => c[0] === path);

const grant = {
  id: "g1", company_id: "c1", kind: "iso", label: "ES-1", granted_on: "2023-03-01", quantity: 40000, strike: 0.85, vest_start: "2023-03-01",
  vest_months: 48, cliff_months: 12, vest_every: 1, exercised: null, expires_on: "2033-03-01", vested: 20000, fully_vested_on: "2027-03-01",
  schedule: [], vested_value: 66000, unvested_value: 66000,
};
const equity = {
  companies: [{ id: "c1", name: "Acme Robotics", share_price: 4.2, price_as_of: "2026-09-01", in_networth: 1, source: "manual", grants: [grant], vested_value: 66000, unvested_value: 66000 }],
  vested_value: 66000, unvested_value: 66000, in_networth: 66000,
  carta: { env: "mock", client_id: null, has_secret: false, connected: true, last_sync: null, last_error: null, web_last: null, web_error: null, web_capture: false },
};
const nw = {
  today: "2026-09-30", net: 66000, assets: 66000, liabilities: 0, history: [], first_snapshot: null, change: { "30d": null, "90d": null, "1y": null },
  assets_list: [], loan_accounts: [], realie: { configured: false, used: 0, limit: 0 }, excluded: [],
  groups: [{ key: "equity", label: "Equity (vested)", side: "asset", total: 66000, items: [{ type: "equity", id: "c1", name: "Acme Robotics", value: 66000, as_of: "2026-09-01" }] }],
};

beforeEach(() => {
  phone.phone = false;
  vi.mocked(toast).mockClear();
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation((async (path: string) => {
    if (path === "/api/networth") return nw;
    if (path === "/api/equity") return equity;
    return { ok: true };
  }) as never);
});

describe("Accounts", () => {
  it("has no Equity view, and its Equity (vested) card links to the equity view", async () => {
    render(Accounts);
    const link = await screen.findByRole("link", { name: "Equity (vested)" });
    expect(link).toHaveAttribute("href", "#investments/equity");
    expect(screen.queryByRole("heading", { name: "Equity" })).not.toBeInTheDocument();
    expect(calls("/api/equity")).toHaveLength(0);
  });
});

describe("Investments › Equity vesting chart", () => {
  const withSchedule = { ...grant, schedule: [["2026-01-01", 10000], ["2027-01-01", 20000], ["2028-01-01", 40000]] };
  const serve = () => vi.mocked(api).mockImplementation((async (path: string) => {
    if (path === "/api/networth") return nw;
    if (path === "/api/equity") return { ...equity, companies: [{ ...equity.companies[0], grants: [withSchedule] }] };
    return { ok: true };
  }) as never);
  afterEach(() => vi.useRealTimers());

  it("marks today on the chart, so it's clear what has vested", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 8, 30, 12));
    serve();
    render(Investments, { sub: "equity" });
    const line = await screen.findByTestId("mark-line");
    expect(screen.getByText("Today")).toBeInTheDocument();
    const x = Number(line.getAttribute("x1"));
    expect(x).toBeGreaterThan(56);
    expect(x).toBeLessThan(320 - 110 + 1);
  });

  it("leaves the marker off when today is past the last vesting date", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2030, 0, 15));
    serve();
    render(Investments, { sub: "equity" });
    expect(await screen.findByText("Vesting over time")).toBeInTheDocument();
    expect(screen.queryByTestId("mark-line")).not.toBeInTheDocument();
  });
});

describe("#investments/equity", () => {
  it("says why a grant's vesting couldn't be worked out, instead of a silent zero", async () => {
    const broken = { ...grant, id: "g2", label: "ES-2", vested: 0, fully_vested_on: null, vested_value: 0, unvested_value: 0,
                     problem: "This grant’s vesting can’t be worked out: check its dates and vesting length." };
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/networth") return nw;
      if (path === "/api/equity") return { ...equity, companies: [{ ...equity.companies[0], grants: [grant, broken] }] };
      return { ok: true };
    }) as never);
    render(Investments, { sub: "equity" });
    expect(await screen.findByText("This grant’s vesting can’t be worked out: check its dates and vesting length.")).toBeInTheDocument();
    expect(screen.getAllByText(/of 40,000/)).toHaveLength(2);
  });

  it("shows vested and still-to-vest figures, the companies and the tabs of Investments", async () => {
    render(Investments, { sub: "equity" });
    expect(await screen.findByRole("button", { name: "Add a company" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Equity" })).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Investments" });
    expect(Array.from(tabs.querySelectorAll("a")).map((a) => [a.textContent!.trim(), a.getAttribute("href")])).toEqual([
      ["Holdings", "#investments"], ["Equity", "#investments/equity"], ["Retirement", "#investments/retirement"]]);
    expect(screen.getByRole("link", { name: "Equity" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByText("Vested now")).toBeInTheDocument();
    expect(screen.getAllByText("Still to vest").length).toBeGreaterThan(0);
    expect(screen.getByText("Acme Robotics")).toBeInTheDocument();
    expect(screen.queryByText("How is this valued?")).not.toBeInTheDocument();
    expect(screen.queryByText(/Only what has vested counts/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sync from Carta" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("edits a grant in a side panel, then saves and closes it", async () => {
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit ES-1" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit grant" });
    const shares = within(dialog).getByLabelText("Shares");
    expect(shares).toHaveValue(40000);
    await user.clear(shares);
    await user.type(shares, "50000");
    await user.click(within(dialog).getByRole("button", { name: "Save grant" }));
    await waitFor(() => expect(calls("/api/equity/grants/g1")).toHaveLength(1));
    expect((calls("/api/equity/grants/g1")[0][1] as { body: Record<string, string> }).body).toMatchObject({ kind: "iso", quantity: "50000", strike: "0.85" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(calls("/api/equity")).toHaveLength(2);
  });

  it("adds a grant to a company from the same panel, and cancel leaves nothing behind", async () => {
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add a grant" }));
    let dialog = await screen.findByRole("dialog", { name: "Add a grant" });
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(calls("/api/equity/companies/c1/grants")).toHaveLength(0);
    await waitFor(() => expect(document.body.style.pointerEvents).not.toBe("none"));

    await user.click(screen.getByRole("button", { name: "Add a grant" }));
    dialog = await screen.findByRole("dialog", { name: "Add a grant" });
    await user.type(within(dialog).getByLabelText("Shares"), "1000");
    await user.click(within(dialog).getByRole("button", { name: "Add grant" }));
    await waitFor(() => expect(calls("/api/equity/companies/c1/grants")).toHaveLength(1));
    expect((calls("/api/equity/companies/c1/grants")[0][1] as { body: Record<string, string> }).body).toMatchObject({ quantity: "1000", kind: "iso" });
  });

  it("still saves the in-net-worth toggle", async () => {
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("checkbox", { name: /Count in net worth/ }));
    await waitFor(() => expect(calls("/api/equity/companies/c1")).toHaveLength(1));
    expect((calls("/api/equity/companies/c1")[0][1] as { body: unknown }).body).toEqual({ in_networth: false });
  });
});

describe("Investments › Equity when it can't load", () => {
  it("says something went wrong with a way to try again, not bare red text", async () => {
    let fail = true;
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/networth") return nw;
      if (path === "/api/equity") { if (fail) throw new Error("Server down"); return equity; }
      return { ok: true };
    }) as never);
    render(Investments, { sub: "equity" });
    expect(await screen.findByText("Couldn’t load your equity.")).toBeInTheDocument();
    expect(screen.getByText("Server down")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Vested now")).toBeInTheDocument();
  });
});

describe("Investments › Equity's states", () => {
  const serve = (eq: object, over: (path: string) => unknown = () => undefined) => vi.mocked(api).mockImplementation((async (path: string) => {
    const r = over(path);
    if (r !== undefined) return r;
    if (path === "/api/networth") return nw;
    if (path === "/api/equity") return eq;
    return { ok: true };
  }) as never);
  afterEach(() => vi.useRealTimers());

  it("says what the figures are, under them", async () => {
    serve(equity);
    render(Investments, { sub: "equity" });
    expect(await screen.findByText("Vested value at the last price you entered, before tax")).toBeInTheDocument();
  });

  it("warns, in the warning color, when a share price is months old", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 8, 30, 12));
    serve({ ...equity, companies: [{ ...equity.companies[0], price_as_of: "2026-02-15" }] });
    const { unmount } = render(Investments, { sub: "equity" });
    const warn = await screen.findByTestId("stale-price");
    expect(warn).toHaveTextContent("price from 7 months ago");
    expect(warn).toHaveClass("text-warning");
    unmount();
    serve(equity);
    render(Investments, { sub: "equity" });
    await screen.findByText("Vested now");
    expect(screen.queryByTestId("stale-price")).toBeNull();
  });

  it("moves the share price's age on with the clock while the page stays open", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    vi.setSystemTime(new Date(2026, 8, 30, 12));
    serve({ ...equity, companies: [{ ...equity.companies[0], price_as_of: "2026-07-15" }] });
    render(Investments, { sub: "equity" });
    await screen.findByText("Vested now");
    expect(screen.queryByTestId("stale-price")).toBeNull();   // two and a half months
    vi.setSystemTime(new Date(2026, 9, 20, 12));
    vi.advanceTimersByTime(60_000);
    expect(await screen.findByTestId("stale-price")).toHaveTextContent("price from 3 months ago");
  });

  it("dims what's on screen while a save reloads it, and drops an answer that comes after a newer one", async () => {
    let calls = 0;
    const late: ((r: unknown) => void)[] = [];
    serve(equity, (path) => {
      if (path !== "/api/equity") return undefined;
      calls += 1;
      return calls === 2 ? new Promise((done) => late.push(done)) : calls === 3 ? { ...equity, vested_value: 99000 } : undefined;
    });
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    const box = await screen.findByRole("checkbox", { name: /Count in net worth/ });
    await user.click(box);   // the second load: slow
    expect(screen.getByTestId("equity-summary")).toHaveClass("opacity-60");
    expect(screen.getByTestId("equity-summary")).toHaveAttribute("aria-busy", "true");
    await user.click(box);   // the third: answers at once
    await waitFor(() => expect(screen.getByTestId("equity-summary")).toHaveTextContent("$99,000"));
    late[0]({ ...equity, vested_value: 11000 });
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByTestId("equity-summary")).toHaveTextContent("$99,000");
    expect(screen.getByTestId("equity-summary")).not.toHaveClass("opacity-60");
  });

  it("explains Carta's errors in a first line, with the way to Settings", async () => {
    serve({ ...equity, carta: { ...equity.carta, last_error: "Carta answered 500 for /portfolios", web_error: "Runway didn’t find any grants in what it read from Carta." } });
    render(Investments, { sub: "equity" });
    const problems = await screen.findAllByTestId("carta-problem");
    expect(problems).toHaveLength(2);
    expect(problems[0]).toHaveTextContent("Couldn’t sync from Carta · Fix in Settings");
    expect(problems[0]).toHaveTextContent("Carta answered 500 for /portfolios");
    expect(problems[1]).toHaveTextContent("Couldn’t read Carta through Runway for iPhone");
    for (const p of problems) expect(within(p).getByRole("link", { name: "Fix in Settings" })).toHaveAttribute("href", "#setup/services");
  });

  describe("Sync from Carta", () => {
    const syncing = (reply: object) => vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/networth") return nw;
      if (path === "/api/equity") return equity;
      if (path === "/api/carta/sync") return reply;
      return { ok: true };
    }) as never);

    it("counts what was read and saved", async () => {
      syncing({ companies: 1, grants: 2, saved: true });
      render(Investments, { sub: "equity" });
      await userEvent.setup().click(await screen.findByRole("button", { name: "Sync from Carta" }));
      await waitFor(() => expect(toast).toHaveBeenCalledWith("Carta: 1 company, 2 grants"));
    });

    it("says a read that saved nothing was a test read", async () => {
      syncing({ companies: 1, grants: 2, saved: false });
      render(Investments, { sub: "equity" });
      await userEvent.setup().click(await screen.findByRole("button", { name: "Sync from Carta" }));
      await waitFor(() => expect(toast).toHaveBeenCalledWith("Carta test read: 1 company, 2 grants (not saved)"));
      expect(toast).not.toHaveBeenCalledWith("Carta: 1 company, 2 grants");
    });
  });

  it("draws every company: past four, the smaller ones as Other", async () => {
    const co = (id: string, name: string, n: number) => ({ ...equity.companies[0], id, name, share_price: 1,
      grants: [{ ...grant, id: `g-${id}`, kind: "rsu", schedule: [["2026-01-01", n], ["2027-01-01", n * 2]] }] });
    serve({ ...equity, companies: [co("a", "Alpha", 100), co("b", "Beta", 400), co("c", "Gamma", 300), co("d", "Delta", 200), co("e", "Epsilon", 50)] });
    const { container } = render(Investments, { sub: "equity" });
    await screen.findByText("Vesting over time");
    const svg = container.querySelector("svg[role=slider]")!;
    expect(svg.textContent).toContain("Other");
    expect(svg.textContent).not.toContain("Epsilon");
    expect(svg.textContent).not.toContain("Alpha");
    expect(svg.textContent).toContain("Beta");
  });

  it("keeps the figures when loading them again fails, under a Couldn't refresh line", async () => {
    let fail = false;
    serve(equity, (path) => { if (path === "/api/equity" && fail) throw new Error("Server down"); });
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("checkbox", { name: /Count in net worth/ }));
    fail = true;
    await user.click(screen.getByRole("checkbox", { name: /Count in net worth/ }));
    expect(await screen.findByTestId("refresh-failed")).toHaveTextContent("Couldn’t refresh");
    expect(screen.getByText("Vested now")).toBeInTheDocument();
    expect(screen.getByText("Acme Robotics")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByTestId("refresh-failed")).toBeNull());
  });

  it("adds a company with Enter, once, and says what's missing", async () => {
    let finish: () => void = () => {};
    serve(equity, (path) => path === "/api/equity/companies" ? new Promise((r) => { finish = () => r({ ok: true }); }) : undefined);
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add a company" }));
    const name = screen.getByPlaceholderText("Acme, Inc.");
    await user.type(name, "{Enter}");
    expect(screen.getByRole("alert")).toHaveTextContent("Give the company a name");
    expect(calls("/api/equity/companies")).toHaveLength(0);
    await user.type(name, "Initech{Enter}");
    expect(screen.getByRole("button", { name: "Adding…" })).toBeDisabled();
    await user.type(name, "{Enter}");
    expect(calls("/api/equity/companies")).toHaveLength(1);
    expect((calls("/api/equity/companies")[0][1] as { body: unknown }).body).toEqual({ name: "Initech", share_price: "" });
    finish();
    await waitFor(() => expect(screen.queryByPlaceholderText("Acme, Inc.")).toBeNull());
  });

  it("previews the vesting in a line as you fill in the grant, and wants the shares", async () => {
    serve(equity, (path) => path === "/api/equity/companies/c1/grants" ? Promise.reject(new Error("Shares must be a number")) : undefined);
    render(Investments, { sub: "equity" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add a grant" }));
    const dialog = await screen.findByRole("dialog", { name: "Add a grant" });
    expect(within(dialog).queryByTestId("vesting-preview")).toBeNull();
    await fireEvent.input(within(dialog).getByLabelText("Vesting starts"), { target: { value: "2026-01-15" } });
    expect(within(dialog).getByTestId("vesting-preview").textContent!.replace(/\u00a0/g, " ")).toBe("25% on Jan 2027, then monthly until Jan 2030");
    await user.selectOptions(within(dialog).getByLabelText("Every"), "quarter");
    expect(within(dialog).getByTestId("vesting-preview")).toHaveTextContent(/then quarterly/);

    await user.click(within(dialog).getByRole("button", { name: "Add grant" }));
    expect(within(dialog).getByText("Enter how many shares")).toBeInTheDocument();
    expect(calls("/api/equity/companies/c1/grants")).toHaveLength(0);
    await user.type(within(dialog).getByLabelText("Shares"), "1000");
    await user.click(within(dialog).getByRole("button", { name: "Add grant" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Shares must be a number");
    expect(screen.getByRole("dialog", { name: "Add a grant" })).toBeInTheDocument();
  });

  it("on a phone, shows each grant as a card with every figure, and actions to tap", async () => {
    phone.phone = true;
    serve(equity);
    render(Investments, { sub: "equity" });
    const cards = await screen.findByTestId("grant-cards");
    expect(screen.queryByRole("table")).toBeNull();
    const card = within(cards).getAllByRole("listitem")[0];
    for (const label of ["Granted", "Shares", "Strike", "Still to vest"]) expect(within(card).getByText(label)).toBeInTheDocument();
    expect(card).toHaveTextContent("$0.85");
    expect(within(card).getByRole("button", { name: "Edit ES-1" })).toHaveClass("min-h-11");
  });
});
