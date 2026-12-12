import { describe, expect, it } from "vitest";
import { SECTIONS, resolveSection } from "./sections";

describe("Settings tabs", () => {
  it("lists Accounts first (which holds the bank connections and the optional services too), and Data last", () => {
    expect(SECTIONS.map((s) => s.id)).toEqual(["accounts", "categories", "rules", "notifications", "data"]);
    expect(SECTIONS.find((s) => s.id === "accounts")?.label).toBe("Accounts");
  });

  it("sends the old #setup/advanced and #setup/backup links to Data, and #setup/connections, #setup/extension and #setup/services to Accounts, and keeps the other ids", () => {
    expect(SECTIONS.find((s) => s.id === "data")?.label).toBe("Data");
    expect(resolveSection("advanced")).toBe("data");
    expect(resolveSection("backup")).toBe("data");
    expect(resolveSection("data")).toBe("data");
    expect(resolveSection("connections")).toBe("accounts");
    expect(resolveSection("extension")).toBe("accounts");
    expect(resolveSection("services")).toBe("accounts");
    expect(resolveSection("rules")).toBe("rules");
  });

  it("opens on Accounts, connected or not", () => {
    expect(resolveSection("")).toBe("accounts");
    expect(resolveSection("nonsense")).toBe("accounts");
  });
});
