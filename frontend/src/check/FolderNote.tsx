import { useState } from 'react'
import { type MortgagePlan, SAMPLE_STATEMENT_PATH } from '../api/checks.ts'
import type { MortgagePlanRates } from '../api/types.ts'
import { FOLDER_NOTE, FOLDER_PLAN_LINK } from './copy.ts'
import { MortgagePlanForm } from './MortgagePlanForm.tsx'

interface Props {
  /** Sends the plan form's mortgage; resolves and rejects as the form's onSubmit does. */
  onPlan: (plan: MortgagePlan) => Promise<boolean>
  /** The amount the opening card gave the mortgage: the plan form opens with it, chosen. */
  planAmount: string | null
  /** The market's averages the plan form's empty rate boxes hint at. */
  planAverages: MortgagePlanRates
  /** False while a turn runs or the check is archived; the plan link and its form are disabled
   * then. */
  live: boolean
}

/** The note that opens an empty mortgage folder's conversation: one sentence that names the two
 * ways to start, with a link in each. The first opens and closes a form that plans a new
 * mortgage; the second downloads the sample payoff statement, for a person with no statement of
 * their own to upload in the chat box. The note opens on the form when the opening card gave an
 * amount. The form stays mounted while hidden, so it keeps what the person typed.
 */
export function FolderNote({ onPlan, planAmount, planAverages, live }: Props) {
  const [planning, setPlanning] = useState(planAmount !== null)

  return (
    <div className="bubble bubble-assistant check-note folder-note" role="note">
      <p>
        {FOLDER_NOTE.lead}
        <button
          type="button"
          className="link-button"
          aria-expanded={planning}
          disabled={!live}
          onClick={() => setPlanning(!planning)}
        >
          {FOLDER_PLAN_LINK}
        </button>
        {FOLDER_NOTE.held}
        <a href={SAMPLE_STATEMENT_PATH} download>
          {FOLDER_NOTE.sample}
        </a>
        {FOLDER_NOTE.end}
      </p>
      <MortgagePlanForm
        hidden={!planning}
        live={live}
        initialAmount={planAmount}
        averages={planAverages}
        onSubmit={onPlan}
      />
    </div>
  )
}
