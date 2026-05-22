// Beat trackers (librosa included) sometimes lock onto half- or double-time.
// For typical dance-music tempos we can flag a detected BPM that looks halved
// or doubled and suggest the likely real value. It's a hint, not a correction —
// the tooltip says "might".
export function suggestedBpm(bpm) {
  if (bpm == null) return null
  if (bpm < 95 && bpm * 2 <= 185) return Math.round(bpm * 2)
  if (bpm > 180 && bpm / 2 >= 90) return Math.round(bpm / 2)
  return null
}

export function bpmWarning(bpm) {
  const suggestion = suggestedBpm(bpm)
  if (suggestion == null) return null
  const dir = suggestion > bpm ? 'half' : 'double'
  return `Beat detection sometimes locks onto ${dir} the tempo — this might really be about ${suggestion} BPM.`
}
