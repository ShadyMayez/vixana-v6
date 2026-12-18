import { describe, expect, it } from "vitest";
import { ENGINE_UNREACHABLE, failureMessage } from "./lib/api";

describe("failureMessage", () => {
  it("keeps the server's own sentence", () => {
    expect(failureMessage({ detail: "Dataset not found" }, 404)).toBe("Dataset not found");
  });
  it("turns validation lists into one readable line", () => {
    const body = { detail: [{ loc: ["body", "target"], msg: "Field required" }, { loc: ["body"], msg: "Bad shape" }] };
    expect(failureMessage(body, 422)).toBe("Please check the input. target: Field required; Bad shape");
  });
  it("says what to do on a server error with no detail", () => {
    expect(failureMessage("<html>Bad gateway</html>", 502)).toContain("Try again");
  });
  it("explains common statuses in plain words", () => {
    expect(failureMessage(null, 401)).toContain("signed out");
    expect(failureMessage(null, 403)).toContain("not allowed");
    expect(failureMessage(null, 404)).toContain("no longer exists");
  });
  it("names the engine when it cannot be reached", () => {
    expect(ENGINE_UNREACHABLE).toContain("engine");
  });
});
