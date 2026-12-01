import React from "react";
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import CivicGuide from "../components/ChatAgent";
import { askGuide, getGuideRemaining } from "../api/guide";

vi.mock("../api/guide", () => ({ askGuide: vi.fn(), getGuideRemaining: vi.fn() }));

const originalScroll = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");
const scroll = vi.fn();

beforeAll(() => Object.defineProperty(Element.prototype, "scrollIntoView", { configurable: true, value: scroll }));
afterAll(() => {
  if (originalScroll) Object.defineProperty(Element.prototype, "scrollIntoView", originalScroll);
  else Reflect.deleteProperty(Element.prototype, "scrollIntoView");
});
beforeEach(() => {
  vi.mocked(getGuideRemaining).mockResolvedValue({ limit: 100, remaining: 99 });
  vi.mocked(askGuide).mockResolvedValue({ answer: "Here is your guide.", cached: false, suggestions: [], sources: [] });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

async function askWithReplyHeight(height: number) {
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(height);
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(400);
  render(<MemoryRouter><CivicGuide /></MemoryRouter>);
  fireEvent.click(screen.getByRole("button", { name: "Open Civic Guide" }));
  const input = screen.getByRole("textbox") as HTMLInputElement;
  fireEvent.change(input, { target: { value: "How do I read the data?" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await screen.findByText("Here is your guide.");
  return input;
}

it("opens an overflowing answer at its start and preserves the conversation and draft when resized", async () => {
  const input = await askWithReplyHeight(700);
  expect(screen.getByRole("button", { name: "Shrink Civic Guide" })).toBeTruthy();
  expect(scroll).toHaveBeenLastCalledWith({ block: "start" });
  fireEvent.change(input, { target: { value: "My follow-up" } });
  fireEvent.keyDown(input, { key: "Escape" });
  fireEvent.click(screen.getByRole("button", { name: "Expand Civic Guide" }));
  expect(input.value).toBe("My follow-up");
  expect(screen.getByText("How do I read the data?")).toBeTruthy();
  expect(screen.getByText("Here is your guide.")).toBeTruthy();
  expect(askGuide).toHaveBeenCalledTimes(1);
});

it("keeps a short answer compact and lets the reader enlarge it", async () => {
  await askWithReplyHeight(80);
  fireEvent.click(screen.getByRole("button", { name: "Expand Civic Guide" }));
  expect(screen.getByRole("button", { name: "Shrink Civic Guide" })).toBeTruthy();
});
