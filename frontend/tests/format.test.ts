import { describe, expect, it } from "vitest";
import { formatLatency, formatMicroUsd, formatUsdToMicro } from "../src/lib/format";

describe("format helpers", () => {
  it("formats micro-USD accurately across sub-cent and dollar values", () => {
    expect(formatMicroUsd(516)).toBe("$0.0005");
    expect(formatMicroUsd(1_250_000)).toBe("$1.25");
    expect(formatMicroUsd(0)).toBe("$0.0000");
    expect(formatUsdToMicro("25.50")).toBe(25_500_000);
  });

  it("formats latencies cleanly in ms and seconds", () => {
    expect(formatLatency(145)).toBe("145 ms");
    expect(formatLatency(2450)).toBe("2.45 s");
    expect(formatLatency(0)).toBe("0 ms");
  });
});
