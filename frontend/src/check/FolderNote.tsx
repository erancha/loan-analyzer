import { useState } from 'react'
import type { MortgagePlan } from '../api/checks.ts'
import {
  FOLDER_NOTE,
  FOLDER_PLAN_CHIP,
  FOLDER_SAMPLE_CHIP,
  FOLDER_SAMPLE_INVITE,
} from './copy.ts'
import { MortgagePlanForm } from './MortgagePlanForm.tsx'

/** What an empty folder offers besides pasting. */
export interface FolderStarts {
  /** Sends the plan form's mortgage; resolves and rejects as the form's onSubmit does. */
  onPlan: (plan: MortgagePlan) => Promise<boolean>
  /** Fills the chat box with the sample mortgage. */
  onSampleChip: () => void
}

interface Props {
  /** Null once the folder holds a track. */
  starts: FolderStarts | null
  /** False while a turn runs or the check is archived; the chips and the plan form are disabled
   * then. */
  live: boolean
}

/** The note that opens a mortgage folder's conversation: where the person pastes their tracks,
 * and, until the folder holds one, two other ways to start: planning a new mortgage in a form
 * the first chip opens and closes, and trying a sample mortgage. */
export function FolderNote({ starts, live }: Props) {
  const [planning, setPlanning] = useState(false)
  return (
    <div className="bubble bubble-assistant check-note" role="note">
      <p>{FOLDER_NOTE}</p>
      {starts !== null && (
        <>
          <p>{FOLDER_SAMPLE_INVITE}</p>
          <div className="chat-samples">
            <button
              type="button"
              className="sample-chip"
              aria-expanded={planning}
              disabled={!live}
              onClick={() => setPlanning(!planning)}
            >
              {FOLDER_PLAN_CHIP}
            </button>
            <button
              type="button"
              className="sample-chip"
              disabled={!live}
              onClick={starts.onSampleChip}
            >
              {FOLDER_SAMPLE_CHIP}
            </button>
          </div>
          {planning && <MortgagePlanForm live={live} onSubmit={starts.onPlan} />}
        </>
      )}
    </div>
  )
}
