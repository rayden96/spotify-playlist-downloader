// Helpers for the Camelot wheel (the key notation DJs use for harmonic mixing).

const CAMELOT_RE = /^(\d+)([AB])$/

// Sortable rank so 8A < 10A < 11B order correctly.
export function camelotRank(c) {
  if (!c) return Number.POSITIVE_INFINITY
  const m = CAMELOT_RE.exec(c)
  return m ? parseInt(m[1], 10) * 2 + (m[2] === 'B' ? 1 : 0) : Number.POSITIVE_INFINITY
}

// A color derived from the wheel position, so harmonically-related keys (which
// sit next to each other on the wheel) get visually similar colors.
export function camelotColor(c) {
  const m = c && CAMELOT_RE.exec(c)
  if (!m) return null
  const n = parseInt(m[1], 10) // 1..12
  const hue = ((n - 1) / 12) * 360
  const sat = m[2] === 'B' ? 72 : 55
  return {
    color: `hsl(${hue} ${sat}% 75%)`,
    background: `hsl(${hue} ${sat}% 50% / 0.16)`,
    borderColor: `hsl(${hue} ${sat}% 55% / 0.45)`,
  }
}
