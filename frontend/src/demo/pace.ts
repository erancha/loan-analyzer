import type { Pace } from './backend.ts'

/**
 * The pace of demo.html's replay at 1×: slow enough to read each bubble as it lands and follow
 * each answer as it is typed; the whole check plays in the seconds the landing page's demo link
 * promises (DEMO_SECONDS), and the playback bar's 2× halves them. A reply types at a pace a
 * person reads at, and what the person filled in stays long enough to read before it is sent. A
 * circle around a figure holds the replay long enough to read the figure and the popup beside it.
 */
export const PACE: Pace = {
  pauseMs: 1900,
  quietMs: 450,
  typingMs: 90,
  typedChars: 6,
  keyMs: 75,
  fastKeyMs: 15,
  fieldMs: 600,
  entryMs: 500,
  sendMs: 1500,
  tapMs: 1000,
  emphasisMs: 3000,
}

