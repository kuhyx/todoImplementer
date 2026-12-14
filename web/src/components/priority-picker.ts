/** The priority glyphs (T2583): the Start confirm names a higher card's priority with them. */
import type { IconName } from "@/components/icons";

const GLYPH: Record<string, IconName> = { high: "prioHigh", low: "prioLow", medium: "prioMedium" };

export function priorityGlyph(priority: string): IconName {
  return GLYPH[priority] ?? "prioMedium";
}
