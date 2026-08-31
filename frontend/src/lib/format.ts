export function daysUntil(isoDate: string | null): number | null {
  if (!isoDate) return null;
  const diffMs = new Date(isoDate).getTime() - Date.now();
  return Math.max(0, Math.ceil(diffMs / (1000 * 60 * 60 * 24)));
}

export function formatPrice(cents: number, planKey: string): string {
  if (cents === 0) return planKey === "enterprise" ? "Custom" : "Free";
  return `$${(cents / 100).toFixed(0)}/mo`;
}
