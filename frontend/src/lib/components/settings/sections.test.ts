import { describe, expect, it } from "vitest";
import { SECTIONS, resolveSection } from "./sections";

describe("Settings tabs", () => {
  it("lists Services first (the optional services, which were on the old Accounts tab) and Data last, and no Accounts (now Accounts › Connections)", () => {
    expect(SECTIONS.map((s) => s.id)).toEqual(["services", "categories", "rules", "notifications", "data"]);
    expect(SECTIONS.find((s) => s.id === "services")?.label).toBe("Services");
    expect(SECTIONS.some((s) => s.label === "Accounts")).toBe(false);
  });

  it("sends the old #setup/advanced and #setup/backup links to Data, and #setup/extension to Services, and keeps the other ids", () => {
    expect(SECTIONS.find((s) => s.id === "data")?.label).toBe("Data");
    expect(resolveSection("advanced")).toBe("data");
    expect(resolveSection("backup")).toBe("data");
    expect(resolveSection("data")).toBe("data");
    expect(resolveSection("extension")).toBe("services");
    expect(resolveSection("services")).toBe("services");
    expect(resolveSection("rules")).toBe("rules");
  });

  it("opens on Services, connected or not", () => {
    expect(resolveSection("")).toBe("services");
    expect(resolveSection("nonsense")).toBe("services");
    expect(resolveSection("accounts")).toBe("services");   // the router sends #setup/accounts to Accounts › Connections first
  });
});
