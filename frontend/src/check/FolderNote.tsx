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
  /** Takes the sample mortgage back out of the chat box, unless the person has edited it. */
  onPlanChip: () => void
}

type Start = 'plan' | 'sample'

interface Props {
  starts: FolderStarts
  /** The amount the opening card gave the mortgage: the plan form opens with it, chosen. */
  planAmount: string | null
  /** False while a turn runs or the check is archived; the chips and the plan form are disabled
   * then. */
  live: boolean
}

/** The note that opens an empty mortgage folder's conversation: where the person pastes their
 * tracks, and two other ways to start, chosen one at a time by two chips: planning a new mortgage
 * in a form, and trying a sample mortgage in the chat box. The note opens on the form when the
 * opening card gave an amount. The form stays mounted while hidden, so a person who looks at the
 * sample and comes back finds what they typed. */
export function FolderNote({ starts, planAmount, live }: Props) {
  const [chosen, setChosen] = useState<Start | null>(planAmount === null ? null : 'plan')
  return (
    <div className="bubble bubble-assistant check-note folder-note" role="note">
      <p>{FOLDER_NOTE}</p>
      <p>{FOLDER_SAMPLE_INVITE}</p>
      <div className="chat-samples">
        <button
          type="button"
          className="sample-chip"
          aria-pressed={chosen === 'plan'}
          disabled={!live}
          onClick={() => {
            if (chosen === 'plan') {
              setChosen(null)
              return
            }
            setChosen('plan')
            starts.onPlanChip()
          }}
        >
          {FOLDER_PLAN_CHIP}
        </button>
        <button
          type="button"
          className="sample-chip"
          aria-pressed={chosen === 'sample'}
          disabled={!live}
          onClick={() => {
            setChosen('sample')
            starts.onSampleChip()
          }}
        >
          {FOLDER_SAMPLE_CHIP}
        </button>
      </div>
      <MortgagePlanForm
        hidden={chosen !== 'plan'}
        live={live}
        initialAmount={planAmount}
        onSubmit={starts.onPlan}
      />
    </div>
  )
}
