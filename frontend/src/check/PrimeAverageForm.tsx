import { useState, type FormEvent } from 'react'
import type { Question } from '../api/types.ts'
import { PRIME_AVERAGE_FORM, primeAverageLine } from './copy.ts'
import type { QuestionEntry } from './events.ts'
import type { Answer } from './QuestionBubble.tsx'

// A margin over prime as the engine takes it: at most two digits after the point.
const MARGIN = /^-?\d+(\.\d{1,2})?$/

/** The month before today's as the month box holds it, YYYY-MM: the latest month whose report
 * the Bank of Israel can have published. */
function previousMonth(): string {
  const today = new Date()
  const first = new Date(today.getFullYear(), today.getMonth() - 1, 1)
  return `${first.getFullYear()}-${String(first.getMonth() + 1).padStart(2, '0')}`
}

interface Props {
  entry: QuestionEntry
  question: Extract<Question, { kind: 'prime_average' }>
  live: boolean
  onAnswer: (answer: Answer) => Promise<boolean>
}

/**
 * The form an admin enters the Bank of Israel's average margin on mortgage prime tracks in: the
 * margin and the month the report describes, starting at the question's ones (the margin the
 * admin wrote, else the stored one), or with no stored month at the month before today's. The
 * month box offers no month after the latest one the server records a margin for, when the
 * question names it. The server records them from the form's own request and refuses anyone but
 * an admin. A closed form keeps only its title.
 */
export function PrimeAverageForm({ entry, question, live, onAnswer }: Props) {
  const [margin, setMargin] = useState(question.margin ?? '')
  // The month box holds a year and a month; the stored month names its first day.
  const latestMonth =
    question.latest_month === undefined ? undefined : question.latest_month.slice(0, 7)
  const [month, setMonth] = useState(() => {
    if (question.month !== null) return question.month.slice(0, 7)
    const previous = previousMonth()
    return latestMonth === undefined || previous < latestMonth ? previous : latestMonth
  })
  const [refused, setRefused] = useState<'margin' | 'month' | null>(null)
  const [busy, setBusy] = useState(false)
  const marginId = `${entry.id}-margin`
  const monthId = `${entry.id}-month`
  const monthHintId = `${entry.id}-month-hint`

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
        <p id={monthHintId} className="card-note">
          {PRIME_AVERAGE_FORM.monthHint}
        </p>
      )}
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
            max={latestMonth}
            value={month}
            onChange={(event) => setMonth(event.target.value)}
            aria-invalid={refused === 'month'}
            aria-describedby={monthHintId}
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
