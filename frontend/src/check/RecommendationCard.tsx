import { useId } from 'react'
import type { CardModel, OptionCard, TotalGap } from './card.ts'
import {
  AWAITING_ONLY,
  DECISION_TITLE,
  EMPTY_CARD,
  EXAMPLES_NOTE,
  FOLD_TITLE,
  NEXT_STEP,
  NEXT_STEP_TITLE,
  NO_FIGURE,
  OFFER_DETAILS,
  RANGE_HINT,
  REASONING_LEAD,
  TOTALS_HEADINGS,
} from './copy.ts'
import { withValues } from './emphasis.tsx'
import { highlight } from './highlight.ts'
import {
  ExampleChip,
  optionCardId,
  OptionCardView,
  OptionLender,
  ScheduleTotal,
  type ShowSchedule,
} from './OptionCardView.tsx'

function OthersGroup({
  title,
  options,
  onAskMethods,
  onShowSchedule,
}: NonNullable<CardModel['others']> & {
  onAskMethods: AskMethods
  onShowSchedule: ShowSchedule | undefined
}) {
  const titleId = useId()
  return (
    <section className="option-group" aria-labelledby={titleId}>
      <h3 id={titleId} className="option-group-title">
        {title}
      </h3>
      {options.map((option) => (
        <OptionCardView
          key={option.id}
          option={option}
          onAskMethods={onAskMethods}
          onShowSchedule={onShowSchedule}
        />
      ))}
    </section>
  )
}

/** Asks the conversation how the repayment methods differ; null as ShowSchedule is. */
type AskMethods = (() => void) | null

interface FoldProps {
  fold: NonNullable<CardModel['fold']>
  options: OptionCard[]
  onShowSchedule: ShowSchedule
}

// The card's one table of every option's figures, which a reply's link brings into view.
export const FOLD_ID = 'recommendation-figures'

/**
 * Opens the table of the figures behind the recommendation, scrolls it into view and highlights it
 * for a moment. Runs after the pane that holds it is shown, so on a narrow screen it scrolls a
 * visible pane.
 */
export function revealFigures() {
  window.setTimeout(() => {
    const fold = document.getElementById(FOLD_ID)
    if (!(fold instanceof HTMLDetailsElement)) {
      throw new Error('the recommendation card shows no table of figures')
    }
    fold.open = true
    fold.scrollIntoView({ behavior: 'smooth', block: 'start' })
    fold.classList.remove('fold-flash')
    fold.classList.add('fold-flash')
    fold.addEventListener('animationend', () => fold.classList.remove('fold-flash'), {
      once: true,
    })
  }, 0)
}

/**
 * Scrolls an option's card into view and highlights it for a moment. Runs after the pane that
 * holds it is shown, as revealFigures does. The card shows the options of its latest
 * recommendation, so a scenario's table may name an offer it does not show: the pane is then
 * left as it opened.
 */
export function revealOption(optionId: string) {
  window.setTimeout(() => {
    const card = document.getElementById(optionCardId(optionId))
    if (card === null) return
    card.scrollIntoView({ behavior: 'smooth', block: 'center' })
    highlight(card)
  }, 0)
}

/** A total today's cell props: its class by its gap, and the gap in words as its title, so a
 * marked total says what its color shows. */
function gapProps(gap: TotalGap) {
  return gap === null ? {} : { className: `total-gap-${gap.level}`, title: gap.hint }
}

/**
 * The figures behind the recommendation; open when it first renders, closable by the person. Each
 * option's total today is a link to its repayment schedule, which the chat shows; a track whose
 * rate changes to one not known today has no total, since its card says what it pays up to then.
 */
function Fold({ fold, options, onShowSchedule }: FoldProps) {
  return (
    <details id={FOLD_ID} className="fold" open>
      <summary>{FOLD_TITLE}</summary>
      <table className="totals">
        <thead>
          <tr>
            <th scope="col">{TOTALS_HEADINGS.option}</th>
            <th scope="col">{TOTALS_HEADINGS.today}</th>
            <th scope="col" className="hinted" title={RANGE_HINT}>
              {TOTALS_HEADINGS.range}
            </th>
          </tr>
        </thead>
        <tbody>
          {options.map((option) => (
            <tr key={option.id}>
              <th scope="row">
                {option.isExample && <ExampleChip />}
                {withValues(option.track)}
                <span className="option-lender totals-lender">
                  <OptionLender lender={option.lender} isExample={option.isExample} onOpen={null} />
                </span>
              </th>
              {option.totalToday === null ? (
                <td>{NO_FIGURE}</td>
              ) : (
                <td {...gapProps(fold.gaps[option.id])}>
                  <ScheduleTotal
                    option={option}
                    total={option.totalToday}
                    onShowSchedule={onShowSchedule}
                  />
                </td>
              )}
              {option.totalRange === null ? (
                <td>{NO_FIGURE}</td>
              ) : (
                <td title={option.totalRange.basis}>{withValues(option.totalRange.range)}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="assumptions">
        {fold.assumptions.map((line) => (
          <li key={line}>{withValues(line)}</li>
        ))}
      </ul>
    </details>
  )
}

/**
 * The recommendation card: the decision with its ceiling check, the options grouped by the latest
 * recommendation, a note per offer still awaiting its lender, the sentence on why the preferred
 * option is recommended and the fold with the figures behind them; on a mortgage track each
 * option's card ends with its total in place of the sentence and the fold. While every option is
 * an example, a flashing next step says where to bring real offers from. A check holding only
 * awaiting offers shows a line saying the recommendation follows the lender's answer.
 */
export function RecommendationCard({
  model,
  onShowSchedule,
  onAskMethods,
}: {
  model: CardModel
  onShowSchedule: ShowSchedule
  onAskMethods: AskMethods
}) {
  const { decision, check, checkNote, ceiling, recommended, others, awaiting, reasoning, fold } =
    model
  const cardSchedule = model.totalOnOptions ? onShowSchedule : undefined
  if (recommended.length === 0 && others === null) {
    if (awaiting.length > 0) return <p className="card-empty">{AWAITING_ONLY}</p>
    return <p className="card-empty">{EMPTY_CARD}</p>
  }
  const shown = others === null ? recommended : [...recommended, ...others.options]
  const showsExamples = shown.some((option) => option.isExample)
  const examplesOnly = shown.every((option) => option.isExample)
  return (
    <div className="card">
      {decision !== null && (
        <section className="decision">
          <h3 className="decision-title">{DECISION_TITLE}</h3>
          <p>{withValues(decision)}</p>
          {/* Above the ceiling the note is one red line: its values take no color of their own. */}
          {checkNote !== null && (
            <p className={check === 'above' ? 'check-note ceiling-alert' : 'check-note'}>
              {check === 'above' ? checkNote : withValues(checkNote)}
            </p>
          )}
          {ceiling !== null && (
            <p className="ceiling-line">
              {ceiling.label}: {withValues(ceiling.amount)}
              {ceiling.source !== null && ` · ${ceiling.source}`}
            </p>
          )}
        </section>
      )}
      {showsExamples && <p className="examples-note">{EXAMPLES_NOTE}</p>}
      {recommended.map((option) => (
        <OptionCardView
          key={option.id}
          option={option}
          onAskMethods={onAskMethods}
          onShowSchedule={cardSchedule}
        />
      ))}
      {others !== null && (
        <OthersGroup
          title={others.title}
          options={others.options}
          onAskMethods={onAskMethods}
          onShowSchedule={cardSchedule}
        />
      )}
      {awaiting.map((note, i) => (
        <p key={`${i}-${note}`} className="awaiting-note">
          {withValues(note)}
        </p>
      ))}
      {reasoning !== null && (
        <p className="reasoning">
          {recommended.some((option) => option.label !== null) && (
            <>
              <strong>{REASONING_LEAD}</strong>{' '}
            </>
          )}
          {withValues(reasoning)}
        </p>
      )}
      {decision !== null && examplesOnly && (
        <section className="next-step">
          <h3 className="decision-title attention-flash">
            {NEXT_STEP_TITLE}
          </h3>
          <p>{NEXT_STEP}</p>
          <p>{OFFER_DETAILS}</p>
        </section>
      )}
      {fold !== null && <Fold fold={fold} options={shown} onShowSchedule={onShowSchedule} />}
    </div>
  )
}
