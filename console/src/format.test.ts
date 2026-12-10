import { describe, expect, it } from "vitest";
import { evidenceRows, reviewError, usd } from "./format";

describe("reviewError", () => {
  it("requires a reason", () => expect(reviewError("approve_hold", " ", "")).toMatch(/reason/));
  it("requires a section to release", () => expect(reviewError("reject_hold", "ok", "")).toMatch(/cite/));
  it("accepts a cited release", () => expect(reviewError("reject_hold", "verified", "POL-ORD-v3")).toBeNull());
});

describe("evidenceRows", () => {
  it("renders missing values as a dash, not 'null'", () => {
    const rows = Object.fromEntries(evidenceRows({ action_type: "device_order", delivery_to_action_h: null }, 0));
    expect(rows["delivery → action"]).toBe("—");
    expect(rows["action"]).toBe("device_order");
  });
  it("formats money", () => expect(usd(1234.6)).toBe("$1,235"));
});
