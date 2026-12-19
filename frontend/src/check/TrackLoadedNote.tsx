import { useEffect, useState } from 'react'
import { getCheck } from '../api/checks.ts'
import { ApiException } from '../api/client.ts'
import type { TrackLoaded } from '../api/types.ts'
import { listedTitle, loadedTrackText, TRACK_SOURCE_DELETED, TRACK_SOURCE_PREFIX } from './copy.ts'
import { withValues } from './emphasis.tsx'

interface Props {
  track: TrackLoaded
  onOpenCheck: (id: string) => void
}

/** The source check as its request answered; a failure other than a deleted check is kept to be
 * thrown from render. */
type Source =
  | { kind: 'found'; title: string }
  | { kind: 'deleted' }
  | { kind: 'failed'; error: unknown }

/**
 * The note that opens a check loaded from a track of the person's mortgage: what was loaded, then
 * a link back to the check the track was pasted into, titled as the checks list titles it.
 */
export function TrackLoadedNote({ track, onOpenCheck }: Props) {
  const sourceId = track.source_check_id
  const source = useSource(sourceId)
  if (source?.kind === 'failed') throw source.error
  return (
    <div className="bubble bubble-assistant check-note" role="note">
      <p>{withValues(loadedTrackText(track))}</p>
      {source?.kind === 'deleted' && <p>{TRACK_SOURCE_DELETED}</p>}
      {sourceId !== undefined && source?.kind === 'found' && (
        <p>
          {TRACK_SOURCE_PREFIX}
          <button type="button" className="underline-link" onClick={() => onOpenCheck(sourceId)}>
            {source.title}
          </button>
        </p>
      )}
    </div>
  )
}

/** Requests the source check once per id; null while in flight, and for a track loaded before
 * sources were kept, which has none. */
function useSource(sourceId: string | undefined): Source | null {
  const [source, setSource] = useState<Source | null>(null)
  useEffect(() => {
    if (sourceId === undefined) return
    let current = true
    getCheck(sourceId).then(
      (check) => current && setSource({ kind: 'found', title: listedTitle(check) }),
      (error: unknown) => {
        if (!current) return
        const deleted = error instanceof ApiException && error.status === 404
        setSource(deleted ? { kind: 'deleted' } : { kind: 'failed', error })
      },
    )
    return () => {
      current = false
    }
  }, [sourceId])
  return source
}
