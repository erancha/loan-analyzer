import { useState, type FormEvent } from 'react'
import type { Question } from '../api/types.ts'
import { PRIME_AVERAGE_FORM, primeAverageLine } from './copy.ts'
import type { QuestionEntry } from './events.ts'
import type { Answer } from './QuestionBubble.tsx'

// A margin over prime as the engine takes it: at most two digits after the point.
const MARGIN = /^-?\d+(\.\d{1,2})?$/

interface Props {
  entry: QuestionEntry
  question: Extract<Question, { kind: 'prime_average' }>
  live: boolean
  onAnswer: (answer: Answer) => Promise<boolean>
}

/**
 * The form an admin enters the Bank of Israel's average margin on mortgage prime tracks in: the
 * margin and the month of the report, starting at the stored ones. The server records them from
 * the form's own request and refuses anyone but an admin. A closed form keeps only its title.
 */
export function PrimeAverageForm({ entry, question, live, onAnswer }: Props) {
  const [margin, setMargin] = useState(question.margin ?? '')
  // The month box holds a year and a month; the stored month names its first day.
  const [month, setMonth] = useState(question.month === null ? '' : question.month.slice(0, 7))
  const [refused, setRefused] = useState<'margin' | 'month' | null>(null)
  const [busy, setBusy] = useState(false)
  const marginId = `${entry.id}-margin`
  const monthId = `${entry.id}-month`

  async function submit(event: FormEvent) {
    event.preventDefault()
    const typed = margin.trim()
    if (!MARGIN.test(typed)) {
      setRefused('margin')
      return
    }
    if (month === '') {
      setRefused('month')
      return
    }
    setRefused(null)
    setBusy(true)
    try {
      await onAnswer({
        line: primeAverageLine(typed, month),
        primeAverage: { margin: typed, month: `${month}-01` },
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="bubble bubble-assistant bubble-question">
      <p className="question-label">{PRIME_AVERAGE_FORM.title}</p>
      {live && <p className="card-note">{PRIME_AVERAGE_FORM.intro}</p>}
      {live && (
        <form className="scenario-form" onSubmit={(event) => void submit(event)}>
          <label htmlFor={marginId}>{PRIME_AVERAGE_FORM.margin}</label>
          <span className="scenario-rise">
            <input
              id={marginId}
              type="text"
              inputMode="decimal"
              dir="ltr"
              value={margin}
              onChange={(event) => setMargin(event.target.value)}
              aria-invalid={refused === 'margin'}
            />
            %
          </span>
          <label htmlFor={monthId}>{PRIME_AVERAGE_FORM.month}</label>
          <input
            id={monthId}
            type="month"
            value={month}
            onChange={(event) => setMonth(event.target.value)}
            aria-invalid={refused === 'month'}
          />
          {refused !== null && (
            <p className="field-error" role="alert">
              {refused === 'margin'
                ? PRIME_AVERAGE_FORM.marginRefused
                : PRIME_AVERAGE_FORM.monthRefused}
            </p>
          )}
          <button type="submit" className="primary" disabled={busy}>
            {PRIME_AVERAGE_FORM.save}
          </button>
        </form>
      )}
    </div>
  )
}
