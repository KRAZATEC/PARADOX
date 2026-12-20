import { test, expect } from "vitest";
import { verdict } from "./model";
const nodes = Array.from({ length: 5 }, () => ({ online: true }));
test("live complete observations", () => {
  expect(verdict("VERIFIED", true, nodes)).toBe("VERIFIED");
  expect(verdict("VIOLATED", true, nodes)).toBe("VIOLATED");
});
test("no verification from stale, partial or offline data", () => {
  expect(verdict("VERIFIED", false, nodes)).toBe("UNKNOWN/STALE");
  expect(verdict("VERIFIED", true, nodes.slice(1))).toBe("UNKNOWN/STALE");
  expect(
    verdict("VERIFIED", true, [...nodes.slice(1), { online: false }]),
  ).toBe("UNKNOWN/STALE");
});
