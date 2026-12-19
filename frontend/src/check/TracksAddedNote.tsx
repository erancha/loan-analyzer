import { Fragment } from 'react'
import type { MortgageTracksAdded } from '../api/types.ts'
import { formatShekels } from '../money.ts'
import {
  createdTrackTitle,
  skipReasonText,
  TRACK_LOADED_DEFAULT_NAME,
  TRACKS_ADDED,
  trackLabel,
  trackSkipped,
} from './copy.ts'

interface Props {
  added: MortgageTracksAdded
  onOpenCheck: (id: string) => void
}

/**
 * The note on the checks created for the tracks of the person's existing mortgage: a link per
 * check, labelled by trackLabel, then a line per track not loaded with why,
 * named by the person's name for it when they gave one.
 */
export function TracksAddedNote({ added, onOpenCheck }: Props) {
  return (
    <div className="bubble bubble-assistant check-note" role="note">
      {added.created.length > 0 && (
        <p className="question-label">
          {TRACKS_ADDED}{' '}
          {added.created.map((track, index) => (
            <Fragment key={track.check_id}>
              {index > 0 && ', '}
              <button
                type="button"
                className="underline-link"
                title={createdTrackTitle(
                  track.name ?? TRACK_LOADED_DEFAULT_NAME,
                  formatShekels(track.amount),
                  track.term_months,
                )}
                onClick={() => onOpenCheck(track.check_id)}
              >
                {trackLabel(track.name, track.position)}
              </button>
            </Fragment>
          ))}
        </p>
      )}
      {added.skipped.map((track) => (
        <p key={track.position}>
          {trackSkipped(track.name, track.position, skipReasonText(track))}
        </p>
      ))}
    </div>
  )
}
