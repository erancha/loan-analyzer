import { useEffect, useRef, useState } from 'react'
import type { MortgagePlan } from '../api/checks.ts'
import type { MortgagePlanRates } from '../api/types.ts'
import {
  FOLDER_HELD_CHIP,
  FOLDER_NOTE,
  FOLDER_OWN_CHIP,
  FOLDER_PLAN_CHIP,
  FOLDER_SAMPLE_CHIP,
} from './copy.ts'
import { MortgagePlanForm } from './MortgagePlanForm.tsx'

/** What an empty folder's chips do in the chat around it. */
export interface FolderStarts {
  /** Sends the plan form's mortgage; resolves and rejects as the form's onSubmit does. */
  onPlan: (plan: MortgagePlan) => Promise<boolean>
  /** Fills the chat box with the sample mortgage. */
  onSampleChip: () => void
  /** Leaves the chat box empty, the cursor in it, with a placeholder that asks for the tracks. */
  onOwnChip: () => void
  /** Takes the sample mortgage back out of the chat box, unless the person has edited it. */
  onPlanChip: () => void
}

interface Props {
  starts: FolderStarts
  /** The amount the opening card gave the mortgage: the plan form opens with it, chosen. */
  planAmount: string | null
  /** The market's averages the plan form's empty rate boxes hint at. */
  planAverages: MortgagePlanRates
  /** False while a turn runs or the check is archived; the chips and the plan form are disabled
   * then. */
  live: boolean
}

/** The note that opens an empty mortgage folder's conversation: its sentence names the two ways
 * to start, and a chip opens each. The first opens a form that plans a new mortgage. The second
 * opens a menu of two existing mortgages, the person's own, pasted in the chat box, or a sample
 * filled into it; while the menu is open it stands alone, the plan chip and the form hidden. A
 * choice closes the menu and the form; Escape, the chip again, or a tap or a focus outside closes
 * the menu alone. The note opens on the form when the opening card gave an amount. The form stays
 * mounted while hidden, so a person who looks at the sample and comes back finds what they typed.
 */
export function FolderNote({ starts, planAmount, planAverages, live }: Props) {
  const [planning, setPlanning] = useState(planAmount !== null)
  const [menuOpen, setMenuOpen] = useState(false)
  const menu = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    if (!menuOpen) return
    const closeOutside = (event: Event) => {
      if (!menu.current?.contains(event.target as Node)) setMenuOpen(false)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('focusin', closeOutside)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('focusin', closeOutside)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [menuOpen])

  const choose = (start: () => void) => {
    setMenuOpen(false)
    setPlanning(false)
    start()
  }
  const items = [
    { label: FOLDER_OWN_CHIP, start: starts.onOwnChip },
    { label: FOLDER_SAMPLE_CHIP, start: starts.onSampleChip },
  ]

  return (
    <div className="bubble bubble-assistant check-note folder-note" role="note">
      <p>{FOLDER_NOTE}</p>
      <div className="chat-samples">
        {!menuOpen && (
          <button
            type="button"
            className="sample-chip"
            aria-pressed={planning}
            disabled={!live}
            onClick={() => {
              setPlanning(!planning)
              if (!planning) starts.onPlanChip()
            }}
          >
            {FOLDER_PLAN_CHIP}
          </button>
        )}
        <span className="chip-menu" ref={menu}>
          <button
            type="button"
            className="sample-chip"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            disabled={!live}
            onClick={() => setMenuOpen(!menuOpen)}
          >
            {FOLDER_HELD_CHIP}
          </button>
          {menuOpen && (
            <ul role="menu">
              {items.map(({ label, start }) => (
                <li key={label} role="none">
                  <button type="button" role="menuitem" onClick={() => choose(start)}>
                    {label}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </span>
      </div>
      <MortgagePlanForm
        hidden={!planning || menuOpen}
        live={live}
        initialAmount={planAmount}
        averages={planAverages}
        onSubmit={starts.onPlan}
      />
    </div>
  )
}
