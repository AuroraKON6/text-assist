import { describe, expect, it } from "vitest";
import { buildApiUrl } from "./url";

describe("buildApiUrl", () => {
  it("keeps relative path when base is empty", () => {
    expect(buildApiUrl("", "/api/ai/audit")).toBe("/api/ai/audit");
    expect(buildApiUrl(undefined, "/api/health")).toBe("/api/health");
  });

  it("joins base and path", () => {
    expect(buildApiUrl("http://127.0.0.1:8000", "/api/ai/audit")).toBe(
      "http://127.0.0.1:8000/api/ai/audit"
    );
  });

  it("does not produce duplicate slashes", () => {
    expect(buildApiUrl("http://127.0.0.1:8000/", "/api/ai/audit")).toBe(
      "http://127.0.0.1:8000/api/ai/audit"
    );
    expect(buildApiUrl("http://127.0.0.1:8000///", "api/ai/audit")).toBe(
      "http://127.0.0.1:8000/api/ai/audit"
    );
  });
});
