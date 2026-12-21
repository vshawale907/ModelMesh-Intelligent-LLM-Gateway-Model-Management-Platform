export function formatMicroUsd(microUsd: number): string {
  const safe = Number.isFinite(microUsd) ? Math.round(microUsd) : 0;
  const negative = safe < 0;
  const abs = Math.abs(safe);
  const dollars = Math.floor(abs / 1_000_000);
  const frac = abs % 1_000_000;
  const fracStr = frac.toString().padStart(6, "0");
  const decimals = dollars >= 1 ? fracStr.slice(0, 2) : fracStr.slice(0, 4);
  return `${negative ? "-" : ""}$${dollars.toLocaleString("en-US")}.${decimals}`;
}

export function formatUsdToMicro(usd: string): number {
  const parsed = Number.parseFloat(usd);
  if (!Number.isFinite(parsed) || parsed < 0) return 0;
  return Math.round(parsed * 1_000_000);
}

export function formatNumber(value: number): string {
  return value.toLocaleString("en-US");
}

export function formatLatency(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0 ms";
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  return `${Math.round(ms)} ms`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
