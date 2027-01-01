import { useId } from 'react'
import type { CardModel, OptionCard, RollingCard, TakenCard, TotalGap } from './card.ts'
import {
  AWAITING_ONLY,
  DECISION_TITLE,
  EMPTY_CARD,
  EXAMPLE_LENDER,
  EXAMPLES_NOTE,
  FOLD_TITLE,
  NEXT_STEP,
  NEXT_STEP_TITLE,
  NO_FIGURE,
  OFFER_DETAILS,
  PREFERRED_TOGETHER,
  RANGE_HINT,
  REASONING_LEAD,
  ROLLING_NEXT_STEP_TITLE,
  TAKEN_OTHERS_NOTE,
  TAKEN_TITLE,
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
  trackWords,
} from './OptionCardView.tsx'

/** Reports an offer as the loan the person took; undefined on a card that offers no report, null
 * while the check takes no request. */
type TakeOffer = ((option: OptionCard) => void) | null | undefined

/** The request of one option's card, from the card's. */
function takeOf(onTake: TakeOffer, option: OptionCard): (() => void) | null | undefined {
  return onTake === undefined || onTake === null ? onTake : () => onTake(option)
}

function OthersGroup({
  title,
  options,
  onAskMethods,
  onShowSchedule,
  onTake,
}: NonNullable<CardModel['others']> & {
  onAskMethods: AskMethods
  onShowSchedule: ShowSchedule | undefined
  onTake: TakeOffer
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
          onTake={takeOf(onTake, option)}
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
  /** The total of a rolling check's two preferred offers, the table's last row; null for none. */
  together?: string | null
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

/** The id of the decision that opens a rolling check's card, which its replies lead to. */
const DECISION_ID = 'recommendation-decision'

/** Scrolls the decision of a rolling check's card into view and highlights it for a moment. Runs
 * after the pane that holds it is shown, as revealFigures does. */
export function revealDecision() {
  window.setTimeout(() => {
    const decision = document.getElementById(DECISION_ID)
    if (decision === null) throw new Error('the page shows no decision of a rolling check')
    decision.scrollIntoView({ behavior: 'smooth', block: 'center' })
    highlight(decision)
  }, 0)
}

/** The id of the card's next step, which a rolling check's opening reply leads to. */
const NEXT_STEP_ID = 'recommendation-next-step'

/** Scrolls the next step of a rolling check's card into view and highlights it for a moment. The
 * card shows a next step only while every option is an example; once an offer is saved, the
 * opening reply's sentence leads to the decision, which states what the lenders are asked for. */
export function revealNextStep() {
  window.setTimeout(() => {
    const nextStep = document.getElementById(NEXT_STEP_ID)
    if (nextStep === null) return revealDecision()
    nextStep.scrollIntoView({ behavior: 'smooth', block: 'center' })
    highlight(nextStep)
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
function Fold({ fold, options, together = null, onShowSchedule }: FoldProps) {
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
                {trackWords(option.track)}
                {/* The example chip already says what the bank average's name would. */}
                {option.lender !== EXAMPLE_LENDER.bankAverage && (
                  <span className="option-lender totals-lender">
                    <OptionLender
                      lender={option.lender}
                      isExample={option.isExample}
                      onOpen={null}
                    />
                  </span>
                )}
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
          {together !== null && (
            <tr className="totals-together">
              <th scope="row">{PREFERRED_TOGETHER}</th>
              <td>{withValues(together, undefined, [], 1)}</td>
              <td>{NO_FIGURE}</td>
            </tr>
          )}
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

/** The lines under a decision: what the ceiling check found, and the ceiling itself. */
function CeilingLines({
  check,
  checkNote,
  ceiling,
}: Pick<CardModel, 'check' | 'checkNote' | 'ceiling'>) {
  return (
    <>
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
    </>
  )
}

function AwaitingNotes({ notes }: { notes: string[] }) {
  return notes.map((note, i) => (
    <p key={`${i}-${note}`} className="awaiting-note">
      {withValues(note)}
    </p>
  ))
}

/** Why the preferred option is recommended, opened by its lead where the card labels options. */
function Reasoning({ text, options }: { text: string; options: OptionCard[] }) {
  return (
    <p className="reasoning">
      {options.some((option) => option.label !== null) && (
        <>
          <strong>{REASONING_LEAD}</strong>{' '}
        </>
      )}
      {withValues(text)}
    </p>
  )
}

/** Where to bring real offers from, with what to ask of each. */
function NextStep({ title, text }: { title: string; text: string }) {
  return (
    <section id={NEXT_STEP_ID} className="next-step">
      <h3 className="decision-title attention-flash">
        {title}
      </h3>
      <p>{withValues(text)}</p>
      <p>{OFFER_DETAILS}</p>
    </section>
  )
}

/** The card of a check whose person confirmed the loan they took: the loan and where it stands
 * today, its card, and the other offers dimmed under a note that they can no longer be taken. */
function TakenView({
  taken,
  comparison,
  onShowSchedule,
  onAskMethods,
  onWithdraw,
}: {
  taken: TakenCard
  /** The comparison the check held when the loan was taken, whose fold stays under the loan. */
  comparison: Pick<CardModel, 'recommended' | 'others' | 'fold'>
  onShowSchedule: ShowSchedule
  onAskMethods: AskMethods
  onWithdraw: (() => void) | null
}) {
  const { recommended, others, fold } = comparison
  const compared = others === null ? recommended : [...recommended, ...others.options]
  return (
    <div className="card">
      <section className="decision">
        <h3 className="decision-title">{TAKEN_TITLE}</h3>
        <p>{withValues(taken.decision)}</p>
        {taken.standing !== null && (
          <p className="ceiling-line">{withValues(taken.standing)}</p>
        )}
      </section>
      <OptionCardView
        option={taken.option}
        onAskMethods={onAskMethods}
        standing={{ taken: { differs: taken.differs, ended: taken.ended, onWithdraw } }}
      />
      {taken.notChosen.length > 0 && <p className="awaiting-note">{TAKEN_OTHERS_NOTE}</p>}
      {taken.notChosen.map((option) => (
        <OptionCardView key={option.id} option={option} onAskMethods={null} standing="not-chosen" />
      ))}
      {fold !== null && <Fold fold={fold} options={compared} onShowSchedule={onShowSchedule} />}
    </div>
  )
}

/**
 * The recommendation card: the decision with its ceiling check, the options grouped by the latest
 * recommendation, a note per offer still awaiting its lender, the sentence on why the preferred
 * option is recommended and the fold with the figures behind them; on a mortgage track each
 * option's card ends with its total in place of the sentence and the fold. While every option is
 * an example, a flashing next step says where to bring real offers from. A check holding only
 * awaiting offers shows a line saying the recommendation follows the lender's answer. Each real
 * offer of a loan that is no mortgage ends with the link that reports it as taken, and once the
 * person confirmed the loan they took, the card shows that loan in place of the comparison's
 * options, over the same fold, so the offers' totals and their schedules stay at hand.
 */
export function RecommendationCard({
  model,
  onShowSchedule,
  onAskMethods,
  onTake,
  onWithdraw,
}: {
  model: CardModel
  onShowSchedule: ShowSchedule
  onAskMethods: AskMethods
  /** Reports an offer as the loan the person took; null as ShowSchedule is. */
  onTake: ((option: OptionCard) => void) | null
  /** Takes back the report of the loan the person took; null as ShowSchedule is. */
  onWithdraw: (() => void) | null
}) {
  if (model.taken !== null) {
    return (
      <TakenView
        taken={model.taken}
        comparison={model}
        onShowSchedule={onShowSchedule}
        onAskMethods={onAskMethods}
        onWithdraw={onWithdraw}
      />
    )
  }
  const take = model.totalOnOptions ? undefined : onTake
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
          <CeilingLines check={check} checkNote={checkNote} ceiling={ceiling} />
        </section>
      )}
      {showsExamples && <p className="examples-note">{EXAMPLES_NOTE}</p>}
      {recommended.map((option) => (
        <OptionCardView
          key={option.id}
          option={option}
          onAskMethods={onAskMethods}
          onShowSchedule={cardSchedule}
          onTake={takeOf(take, option)}
        />
      ))}
      {others !== null && (
        <OthersGroup
          title={others.title}
          options={others.options}
          onAskMethods={onAskMethods}
          onShowSchedule={cardSchedule}
          onTake={take}
        />
      )}
      <AwaitingNotes notes={awaiting} />
      {reasoning !== null && <Reasoning text={reasoning} options={recommended} />}
      {decision !== null && examplesOnly && <NextStep title={NEXT_STEP_TITLE} text={NEXT_STEP} />}
      {fold !== null && <Fold fold={fold} options={shown} onShowSchedule={onShowSchedule} />}
    </div>
  )
}

/**
 * The recommendation card of a rolling check, a loan's card around one plan of two loans: the
 * decision with the whole plan, the two payments together and the ceiling check on that sum; the
 * options under a heading per part, each part with the notes of its offers that await their
 * lender; why the preferred offers are recommended; before any offer, what to ask lenders for; and
 * the fold, whose last row sums the two preferred offers.
 */
export function RollingRecommendationCard({
  model,
  onShowSchedule,
  onAskMethods,
}: {
  model: RollingCard
  onShowSchedule: ShowSchedule
  onAskMethods: AskMethods
}) {
  const { decision, groups, reasoning, nextStep, fold } = model
  const titleId = useId()
  const shown = groups.flatMap(({ options }) => options)
  return (
    <div className="card">
      <section id={DECISION_ID} className="decision">
        <h3 className="decision-title">{DECISION_TITLE}</h3>
        <p>{withValues(decision.title)}</p>
        <p className="rolling-plan">{withValues(decision.plan)}</p>
        {decision.together !== null && <p>{withValues(decision.together)}</p>}
        <CeilingLines {...decision} />
      </section>
      {shown.some((option) => option.isExample) && <p className="examples-note">{EXAMPLES_NOTE}</p>}
      {groups.map(({ part, heading, options, awaiting }) => (
        <section
          key={part}
          className="option-group"
          aria-labelledby={`${titleId}-${part}`}
        >
          <h3 id={`${titleId}-${part}`} className="option-group-title">
            {withValues(heading)}
          </h3>
          {options.map((option) => (
            <OptionCardView key={option.id} option={option} onAskMethods={onAskMethods} />
          ))}
          <AwaitingNotes notes={awaiting} />
        </section>
      ))}
      {reasoning !== null && <Reasoning text={reasoning} options={shown} />}
      {nextStep !== null && <NextStep title={ROLLING_NEXT_STEP_TITLE} text={nextStep} />}
      {fold !== null && (
        <Fold
          fold={fold}
          options={shown}
          together={fold.together}
          onShowSchedule={onShowSchedule}
        />
      )}
    </div>
  )
}
