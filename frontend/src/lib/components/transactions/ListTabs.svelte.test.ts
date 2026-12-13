// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import ListTabs from "./ListTabs.svelte";

describe("ListTabs", () => {
  it("moves the selection and the focus together with the arrow keys, Home and End", async () => {
    render(ListTabs, { view: "posted" });
    screen.getByRole("tab", { name: "Posted" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Scheduled" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Scheduled" })).toHaveFocus();
    await userEvent.keyboard("{End}");
    expect(screen.getByRole("tab", { name: "All activity" })).toHaveFocus();
    await userEvent.keyboard("{Home}");
    expect(screen.getByRole("tab", { name: "Posted" })).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "All activity" })).toHaveFocus();
  });
});
