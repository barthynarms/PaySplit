/** Exact integer kobo <-> Naira helpers (never use floating-point math for money). */

export function formatNaira(kobo: number): string {
  const negative = kobo < 0;
  const abs = Math.abs(Math.trunc(kobo));
  const naira = Math.floor(abs / 100);
  const rem = abs % 100;
  const formatted = naira.toLocaleString("en-NG");
  return `${negative ? "-" : ""}₦${formatted}.${rem.toString().padStart(2, "0")}`;
}

export function formatNairaWholeOrDecimal(kobo: number): string {
  const abs = Math.abs(Math.trunc(kobo));
  if (abs % 100 === 0) {
    return `${kobo < 0 ? "-" : ""}₦${Math.floor(abs / 100).toLocaleString("en-NG")}`;
  }
  return formatNaira(kobo);
}

/** Parse a Naira decimal string like "100000" or "100,000.50" into integer kobo, or null if invalid. */
export function parseNairaToKobo(input: string): number | null {
  const cleaned = input.replace(/[,₦\s]/g, "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) {
    return null;
  }
  const [whole, frac = ""] = cleaned.split(".");
  const kobo = Number(whole) * 100 + Number(frac.padEnd(2, "0"));
  if (!Number.isSafeInteger(kobo) || kobo <= 0) {
    return null;
  }
  return kobo;
}

export function formatPercentFromBp(basisPoints: number): string {
  const whole = Math.floor(basisPoints / 100);
  const rem = basisPoints % 100;
  if (rem === 0) return `${whole}%`;
  return `${(basisPoints / 100).toFixed(2).replace(/\.?0+$/, "")}%`;
}

/** Parse a percentage string like "10" or "12.5" into integer basis points (1..10000). */
export function parsePercentToBp(input: string): number | null {
  const cleaned = input.replace(/[%\s]/g, "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) {
    return null;
  }
  const [whole, frac = ""] = cleaned.split(".");
  const bp = Number(whole) * 100 + Number(frac.padEnd(2, "0"));
  if (!Number.isInteger(bp) || bp < 1 || bp > 10_000) {
    return null;
  }
  return bp;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-NG", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDateOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-NG", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
