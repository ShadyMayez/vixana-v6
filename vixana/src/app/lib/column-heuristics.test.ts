import { describe, expect, it } from "vitest";

import { analyzeColumn } from "./column-heuristics";

describe("analyzeColumn", () => {
  it("does not mark acidity-style feature names as id-like", () => {
    const preview = analyzeColumn(
      "fixed acidity",
      Array.from({ length: 40 }, (_, index) => `${5 + index * 0.1}`),
    );

    expect(preview.badges).not.toContain("id-like");
    expect(preview.badges).not.toContain("avoid");
  });

  it("marks real identifier columns as id-like", () => {
    const preview = analyzeColumn(
      "player_id",
      Array.from({ length: 40 }, (_, index) => `${index + 1}`),
    );

    expect(preview.badges).toContain("id-like");
    expect(preview.badges).toContain("avoid");
  });
});
