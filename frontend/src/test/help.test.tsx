// The user guide inside the app (D-099).

import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Role } from "../api/types";
import { fakeApi, renderAt, signedInAs } from "./render";

afterEach(() => vi.unstubAllGlobals());

describe("the user guide in the app (D-099)", () => {
  it.each<[Role, string]>([
    ["clinician", "Guide for clinicians (doctors)"],
    ["lab_scientist", "Guide for lab scientists"],
    ["admin", "Guide for administrators"],
  ])("opens the %s's own guide from the rail", async (role, title) => {
    signedInAs(role);
    fakeApi({});
    renderAt("/patients-or-anywhere");

    await userEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "User guide" }));

    expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
    const guides = within(screen.getByRole("navigation", { name: "Guides" }));
    expect(guides.getByRole("link", { name: /yours/ })).toHaveAttribute("aria-current", "page");
  });

  it("follows a link from one guide to another inside the app", async () => {
    signedInAs("lab_scientist");
    fakeApi({});
    renderAt("/help/lab-scientist");

    await screen.findByRole("heading", { level: 1, name: "Guide for lab scientists" });
    await userEvent.click(screen.getAllByRole("link", { name: "the clinicians' guide" })[0]!);

    expect(await screen.findByRole("heading", { level: 1, name: "Guide for clinicians (doctors)" })).toBeInTheDocument();
  });

  it("lets anyone read every role's guide, and says so for an unknown one", async () => {
    signedInAs("clinician");
    fakeApi({});
    renderAt("/help/admin");
    expect(await screen.findByRole("heading", { level: 1, name: "Guide for administrators" })).toBeInTheDocument();

    renderAt("/help/nurses");
    expect(await screen.findByText("There is no guide at this address.")).toBeInTheDocument();
  });

  it("keeps the section when a link points into another guide (R41-01)", async () => {
    const { Guide } = await import("../help/guides");
    const { container } = render(<MemoryRouter><Guide text="See [comment rules](ADMIN.md#5-comment-rules)." /></MemoryRouter>);

    expect(within(container).getByRole("link", { name: "comment rules" })).toHaveAttribute("href", "/help/admin#5-comment-rules");
  });
});
