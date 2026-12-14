// @vitest-environment jsdom
import { render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: { ai_configured: true }, version: 0 }, refreshState: vi.fn() }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { toast } from "svelte-sonner";
import ReceiptsCard from "./ReceiptsCard.svelte";
import type { Mailbox, MailboxList } from "./types";

const empty: MailboxList = { configured: false, client_id: null, has_secret: false, redirect_uri: null, mailboxes: [] };
const box = (over: Partial<Mailbox> = {}): Mailbox => ({ id: 1, address: "sample@example.com", status: "connected", last_error: null, ...over });
const set = (over: Partial<MailboxList>): MailboxList => ({ ...empty, configured: true, client_id: "client.example", has_secret: true, ...over });
const details = () => document.querySelector("details")!;

function serve(list: MailboxList, other: (path: string, init?: { method?: string; body?: unknown }) => unknown = () => ({ ok: true })) {
  vi.mocked(api).mockImplementation((async (path: string, init?: { method?: string; body?: unknown }) =>
    path === "/api/mailboxes" && !init ? list : other(path, init)) as never);
}

beforeEach(() => {
  vi.mocked(api).mockReset();
  for (const f of [toast.success, toast.error, toast.warning]) vi.mocked(f).mockReset();
  app.state = { ai_configured: true } as never;
  history.replaceState(null, "", "/#setup/accounts");
});
afterEach(() => history.replaceState(null, "", "/"));

describe("Email receipts", () => {
  it("is a closed row with its name and what it's for", async () => {
    serve(empty);
    render(ReceiptsCard);
    expect(screen.getByText("Email receipts")).toBeInTheDocument();
    expect(screen.getByText("Gmail, read-only · finds the receipt for an online purchase")).toBeInTheDocument();
    expect(details().open).toBe(false);
    expect(document.querySelector("[data-status]")).toHaveTextContent("Not set");
  });

  it("while Ollama isn't set up, says only how to turn it on", async () => {
    app.state = { ai_configured: false } as never;
    serve(set({}));
    render(ReceiptsCard);
    await vi.waitFor(() => expect(api).toHaveBeenCalledWith("/api/mailboxes"));
    const body = details().querySelector("div")!;
    expect(body.textContent!.trim()).toBe("Receipts are read only by your own Ollama server. Set it up under AI categorization to turn this on.");
    expect(screen.queryByRole("button", { name: "Connect Gmail" })).toBeNull();
    expect(screen.queryByLabelText("Client id")).toBeNull();
  });

  it("opens to the client id and secret, the redirect address to copy and Connect Gmail", async () => {
    serve(empty);
    render(ReceiptsCard);
    expect(await screen.findByLabelText("Client id")).toHaveValue("");
    expect(screen.getByLabelText("Client secret")).toHaveAttribute("type", "password");
    expect(screen.getByLabelText("Redirect URI")).toHaveValue(`${location.origin}/api/mailboxes/callback`);
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect Gmail" })).toBeDisabled();   // until the client is entered
    expect(document.querySelector("[data-mailbox]")).toBeNull();
  });

  it("uses the public address when Runway has one, and never shows the saved secret", async () => {
    serve(set({ redirect_uri: "https://runway.example.com/api/mailboxes/callback" }));
    render(ReceiptsCard);
    expect(await screen.findByLabelText("Redirect URI")).toHaveValue("https://runway.example.com/api/mailboxes/callback");
    expect(screen.getByLabelText("Client id")).toHaveValue("client.example");
    expect(screen.getByLabelText("Client secret")).toHaveValue("");
    expect(screen.getByLabelText("Client secret")).toHaveAttribute("placeholder", "Secret saved");
    expect(screen.getByRole("button", { name: "Connect Gmail" })).toBeEnabled();
  });

  it("saves the client id and secret", async () => {
    serve(empty);
    render(ReceiptsCard);
    await userEvent.type(await screen.findByLabelText("Client id"), "client.example{Enter}");
    expect(api).toHaveBeenCalledWith("/api/mailboxes/settings", { method: "POST", body: { client_id: "client.example", client_secret: "" } });
    await userEvent.type(screen.getByLabelText("Client secret"), "made-up-secret{Enter}");
    expect(api).toHaveBeenCalledWith("/api/mailboxes/settings", { method: "POST", body: { client_id: "client.example", client_secret: "made-up-secret" } });
  });

  it("connects by sending you to Google", async () => {
    serve(set({}), (path) => (path === "/api/mailboxes/connect" ? { url: "#at-google" } : { ok: true }));
    render(ReceiptsCard);
    await userEvent.click(await screen.findByRole("button", { name: "Connect Gmail" }));
    expect(api).toHaveBeenCalledWith("/api/mailboxes/connect", { method: "POST", body: { origin: location.origin } });
    await vi.waitFor(() => expect(location.hash).toBe("#at-google"));
  });

  it("lists each mailbox with Disconnect, which asks first and says whether Google was told", async () => {
    let list = set({ mailboxes: [box(), box({ id: 2, address: "other@example.com" })] });
    vi.mocked(api).mockImplementation((async (path: string, init?: { method?: string }) => {
      if (path === "/api/mailboxes" && !init) return list;
      list = { ...list, mailboxes: list.mailboxes.filter((m) => `/api/mailboxes/${m.id}` !== path) };
      return { ok: true, revoked: path.endsWith("/1") };
    }) as never);
    render(ReceiptsCard);
    const rows = await vi.waitFor(() => { const r = document.querySelectorAll("[data-mailbox]"); expect(r).toHaveLength(2); return r; });
    expect(rows[0]).toHaveTextContent("sample@example.com");
    expect(document.querySelector("[data-status]")).toHaveTextContent("On");
    const disconnect = within(rows[0] as HTMLElement).getByRole("button", { name: /Disconnect/ });
    await userEvent.click(disconnect);
    expect(api).not.toHaveBeenCalledWith("/api/mailboxes/1", expect.anything());
    await userEvent.click(disconnect);
    expect(api).toHaveBeenCalledWith("/api/mailboxes/1", { method: "DELETE" });
    await vi.waitFor(() => expect(toast.success).toHaveBeenCalledWith("Disconnected"));
    await vi.waitFor(() => expect(document.querySelectorAll("[data-mailbox]")).toHaveLength(1));
    const other = within(document.querySelector("[data-mailbox]") as HTMLElement).getByRole("button", { name: /Disconnect/ });
    await userEvent.click(other);
    await userEvent.click(other);
    await vi.waitFor(() => expect(toast.warning).toHaveBeenCalledWith(
      "Disconnected, but Runway couldn’t tell Google. Remove Runway at myaccount.google.com/permissions."));
  });

  it("a mailbox that needs reconnecting shows Reconnect, says why, and the row needs attention", async () => {
    serve(set({ mailboxes: [box({ status: "reconnect", last_error: "Google no longer lets Runway read this mailbox." })] }));
    render(ReceiptsCard);
    expect(await screen.findByRole("button", { name: "Reconnect" })).toBeInTheDocument();
    expect(screen.getByText("Google no longer lets Runway read this mailbox.")).toBeInTheDocument();
    expect(document.querySelector("[data-status]")).toHaveAttribute("data-status", "warn");
    expect(details().open).toBe(true);
  });

  it("while Ollama isn't set up, a mailbox that needs reconnecting can still be disconnected, and isn't a problem", async () => {
    app.state = { ai_configured: false } as never;
    serve(set({ mailboxes: [box({ status: "reconnect", last_error: "Google no longer lets Runway read this mailbox." })] }));
    render(ReceiptsCard);
    expect(await screen.findByRole("button", { name: /Disconnect/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reconnect" })).toBeNull();
    expect(screen.queryByText("Google no longer lets Runway read this mailbox.")).toBeNull();
    expect(document.querySelector("[data-status]")).toHaveTextContent("Off");
    expect(document.querySelector("[data-status]")).toHaveAttribute("data-status", "off");
  });

  it("is On only with a mailbox connected and Ollama set up: without its address, the mailbox stays listed with Disconnect, Off", async () => {
    app.state = { ai_configured: false } as never;
    serve(set({ mailboxes: [box()] }));
    render(ReceiptsCard);
    const row = await vi.waitFor(() => { const r = document.querySelector("[data-mailbox]"); expect(r).not.toBeNull(); return r as HTMLElement; });
    expect(row).toHaveTextContent("sample@example.com");
    expect(within(row).getByRole("button", { name: /Disconnect/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect Gmail" })).toBeNull();
    expect(document.querySelector("[data-status]")).toHaveTextContent("Off");
    expect(document.querySelector("[data-status]")).toHaveAttribute("data-status", "off");
  });

  it("with Ollama set up but no mailbox, isn't On", async () => {
    serve(set({}));
    render(ReceiptsCard);
    expect(await screen.findByRole("button", { name: "Connect Gmail" })).toBeInTheDocument();
    expect(document.querySelector("[data-status]")).toHaveTextContent("Not set");
  });

  for (const [code, said, ok] of [
    ["connected", "Gmail connected.", true],
    ["denied", "Google didn’t connect it: access wasn’t allowed.", false],
    ["scope", "Runway needs permission to read your email, and Google didn’t give it. Connect again and leave the box ticked.", false],
    ["refused", "That connection didn’t start here, or took too long. Choose Connect again.", false],
    ["failed", "Google couldn’t connect it. Try again in a moment.", false],
  ] as const) {
    it(`back from Google (${code}): says how it went, opens the row and tidies the address`, async () => {
      history.replaceState(null, "", `/?gmail=${code}#setup/accounts`);
      serve(set({}));
      render(ReceiptsCard);
      await vi.waitFor(() => expect(ok ? toast.success : toast.error).toHaveBeenCalledWith(said));
      expect(details().open).toBe(true);
      expect(location.search).toBe("");
      expect(location.hash).toBe("#setup/accounts");
    });
  }

  it("ignores a ?gmail= it doesn't know", async () => {
    history.replaceState(null, "", "/?gmail=<b>hi</b>#setup/accounts");
    serve(set({}));
    render(ReceiptsCard);
    await vi.waitFor(() => expect(api).toHaveBeenCalled());
    expect(toast.success).not.toHaveBeenCalled();
    expect(toast.error).not.toHaveBeenCalled();
    expect(details().open).toBe(false);
  });
});
