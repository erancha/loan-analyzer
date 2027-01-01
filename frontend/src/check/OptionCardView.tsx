import type { ReactNode } from 'react'
import type { OptionCard } from './card.ts'
import { Icon } from '../shell/Icon.tsx'
import { AskHint, WordsHint } from './AskHint.tsx'
import {
  ASK_METHODS_LINK,
  CHIP_EQUAL,
  CHIP_EXAMPLE,
  CHIP_PIN,
  CHIP_ENDED,
  CHIP_TAKEN,
  LABEL_NOT_CHOSEN,
  monthlyPayment,
  TAKE_OFFER,
  TAKEN_WITHDRAW,
  TO_OFFER,
  TO_SCHEDULE,
  TOTALS_HEADINGS,
  BALLOON_NAME,
  METHOD_WHOLE_BALLOON,
  WHOLE_BALLOON_MEANING,
} from './copy.ts'
import { withValues } from './emphasis.tsx'
import { RATE_CLASS } from './rateLevel.ts'

/** The chip that marks an option nobody can take, on its card and on its row of the totals. */
export function ExampleChip() {
  return <span className="chip chip-example">{CHIP_EXAMPLE}</span>
}

/** Asks for an option's repayment schedule in the chat; null while the check takes no request,
 * during a turn or once archived. */
export type ShowSchedule = ((option: OptionCard) => void) | null

/** An option's total today as a link that asks for its schedule. */
export function ScheduleTotal({
  option,
  total,
  onShowSchedule,
}: {
  option: OptionCard
  total: string
  onShowSchedule: ShowSchedule
}) {
  return (
    <button
      type="button"
      className="underline-link"
      title={TO_SCHEDULE}
      disabled={onShowSchedule === null}
      onClick={onShowSchedule === null ? undefined : () => onShowSchedule(option)}
    >
      {withValues(total)}
    </button>
  )
}

/** The id of an option's card on the page, which a lender's chip in the conversation leads to. */
export function optionCardId(optionId: string): string {
  return `option-${optionId}`
}

interface LenderProps {
  lender: string
  isExample: boolean
  /** Opens the offer's card; null where the chip already sits on or beside that card. */
  onOpen: (() => void) | null
}

/**
 * An option's lender: a real offer's as a chip, the same on its card, in the figures behind the
 * card and in a scenario's table, so one lender reads alike everywhere; an example's, named only
 * generically, as plain text. A chip that opens its offer's card is a button.
 */
export function OptionLender({ lender, isExample, onOpen }: LenderProps) {
  if (isExample) return lender
  if (onOpen === null) return <span className="chip chip-lender">{lender}</span>
  return (
    <button type="button" className="chip chip-lender chip-link" title={TO_OFFER} onClick={onOpen}>
      {lender}
    </button>
  )
}

/** An icon inside a chip with what it means: its own tooltip, and its text for a screen reader. */
function ChipMark({ icon, meaning }: { icon: 'pin' | 'equal'; meaning: string }) {
  return (
    <span className="chip-mark" title={meaning}>
      <Icon name={icon} />
      <span className="visually-hidden"> ({meaning}) </span>
    </span>
  )
}

interface Props {
  option: OptionCard
  /** Asks the conversation how the repayment methods differ; null while the check takes no
   * request, during a turn or once archived. */
  onAskMethods: (() => void) | null
  /** Where the card ends with the option's total today, the request for its schedule; undefined
   * where the card's fold holds the totals. */
  onShowSchedule?: ShowSchedule
  /** Reports the offer as the loan the person took; undefined on a card that offers no report,
   * null while the check takes no request. */
  onTake?: (() => void) | null
  /** How the card stands once the person confirmed the loan they took: the loan itself, with
   * what its offer stated when it was approved on other terms, whether every payment fell due,
   * which leaves no way to take the report back, and the request that takes it back (null while
   * the check takes no request), or an offer the person did not take. */
  standing?:
    | { taken: { differs: string | null; ended: boolean; onWithdraw: (() => void) | null } }
    | 'not-chosen'
}

/** The solid chip that marks the loan the person took, the same wherever the page draws it:
 * purple with one check mark, and once every payment fell due (ended), dark gray with two and
 * the words that say the loan ended. */
export function TakenChip({ ended }: { ended: boolean }) {
  return (
    <span className={ended ? 'chip chip-taken chip-ended' : 'chip chip-taken'}>
      <Icon name="check" />
      {ended && <Icon name="check" />}
      {ended ? CHIP_ENDED : CHIP_TAKEN}
    </span>
  )
}

/** A track's line as a card words it: a balloon of the whole loan goes by its name alone, whose
 * tooltip holds what the line's plain text says in brackets. */
export function trackWords(track: string): ReactNode {
  const at = track.indexOf(METHOD_WHOLE_BALLOON)
  if (at < 0) return withValues(track)
  return (
    <>
      {withValues(track.slice(0, at))}
      <WordsHint text={WHOLE_BALLOON_MEANING}>{BALLOON_NAME}</WordsHint>
      {withValues(track.slice(at + METHOD_WHOLE_BALLOON.length))}
    </>
  )
}

/** The track's line, with the method's name offering the question about the methods. */
function trackLine(option: OptionCard, onAskMethods: Props['onAskMethods']): ReactNode {
  const { name } = option.method
  if (name === null) return trackWords(option.track)
  const at = option.track.indexOf(name)
  if (at < 0) throw new Error(`the track "${option.track}" does not name its method "${name}"`)
  return (
    <>
      {withValues(option.track.slice(0, at))}
      <AskHint link={ASK_METHODS_LINK} onAsk={onAskMethods}>
        {name}
      </AskHint>
      {withValues(option.track.slice(at + name.length))}
    </>
  )
}

/**
 * One saved option: its label when the card ranks it, a frame when it is the preferred one, a chip
 * when it is only an example, the track, its lender with the chip that says how the monthly
 * payment behaves, its payment (a grace option's grace payment in parentheses after it),
 * for a track whose rate changes to one not known today what it pays up to the change, a real
 * offer's price under it, for a payment the prime rate or the index can move, the amber chip of
 * its worst period, and a balloon's line. Its figures take the colour of a value, as in the
 * conversation; where the option's lasting payment is above the check's ceiling, that payment
 * is red, and its tooltip says so with both amounts. The method's name in the track and the words
 * of its chip each open a tooltip whose link asks the conversation how the repayment methods
 * differ. Where the card is given onShowSchedule, it ends with the option's total today, which
 * asks for its schedule. A real offer's card may end with the link that reports it as the loan the
 * person took. Once a loan is confirmed, its card carries the taken chip in a green frame, an
 * amber line with what the offer stated when the approval differed, and the link that takes the
 * report back; every other offer's card is dimmed under a label saying it was not chosen.
 */
export function OptionCardView({
  option,
  onAskMethods,
  onShowSchedule,
  onTake,
  standing,
}: Props) {
  const taken = standing === undefined || standing === 'not-chosen' ? null : standing.taken
  const className = [
    'option',
    ...(option.isPreferred ? ['option-preferred'] : []),
    ...(option.isExample ? ['option-example'] : []),
    ...(taken !== null ? ['option-taken'] : []),
    ...(standing === 'not-chosen' ? ['option-not-chosen'] : []),
  ].join(' ')
  return (
    <article id={optionCardId(option.id)} className={className}>
      {option.label !== null && <span className="option-label">{option.label}</span>}
      {taken !== null && <TakenChip ended={taken.ended} />}
      {standing === 'not-chosen' && <span className="option-label">{LABEL_NOT_CHOSEN}</span>}
      {option.isExample && <ExampleChip />}
      <p className="option-track">{trackLine(option, onAskMethods)}</p>
      <p className="option-lender">
        <OptionLender lender={option.lender} isExample={option.isExample} onOpen={null} />
        <span
          className={`chip chip-green option-method${option.method.falls ? ' chip-falling' : ''}`}
        >
          {option.method.pinned && <ChipMark icon="pin" meaning={CHIP_PIN} />}
          {option.method.exact && <ChipMark icon="equal" meaning={CHIP_EQUAL} />}
          {option.method.name === null ? (
            option.method.text
          ) : (
            <AskHint link={ASK_METHODS_LINK} onAsk={onAskMethods}>
              {option.method.text}
            </AskHint>
          )}
        </span>
      </p>
      <p
        className={option.aboveCeiling === null ? 'option-payment' : 'option-payment above-ceiling'}
        title={option.aboveCeiling ?? undefined}
      >
        {withValues(monthlyPayment(option.payment))}
        {option.graceNote !== null && (
          <span className="grace-note"> {withValues(option.graceNote)}</span>
        )}
      </p>
      {option.untilChange !== null && (
        <p className="option-price">{withValues(option.untilChange)}</p>
      )}
      {option.price !== null && option.price.interest !== null && (
        <p className="option-price offer-interest">
          {withValues(option.price.interest, undefined, [], 1)}
        </p>
      )}
      {option.price !== null && option.price.rate !== null && (
        <p className="option-price">
          {withValues(option.price.rate, RATE_CLASS[option.price.rateLevel], [], 'rates')}
        </p>
      )}
      {option.worst !== null && (
        <span className="chip chip-amber">
          {option.worst.bigJump
            ? boldAmount(option.worst.text, option.worst.amount)
            : option.worst.text}
        </span>
      )}
      {option.noWorstCase !== null && <p className="option-price">{option.noWorstCase}</p>}
      {option.balloon !== null && <p className="option-balloon">{option.balloon}</p>}
      {onShowSchedule !== undefined && option.totalToday !== null && (
        <p className="option-price">
          {TOTALS_HEADINGS.today}:{' '}
          <ScheduleTotal
            option={option}
            total={option.totalToday}
            onShowSchedule={onShowSchedule}
          />
        </p>
      )}
      {taken !== null && taken.differs !== null && (
        <p className="option-price taken-differs">{taken.differs}</p>
      )}
      {taken !== null && !taken.ended && (
        <p className="option-price">
          <button
            type="button"
            className="underline-link"
            disabled={taken.onWithdraw === null}
            onClick={taken.onWithdraw ?? undefined}
          >
            {TAKEN_WITHDRAW}
          </button>
        </p>
      )}
      {onTake !== undefined && !option.isExample && (
        <p className="option-price">
          <button
            type="button"
            className="underline-link"
            disabled={onTake === null}
            onClick={onTake ?? undefined}
          >
            {TAKE_OFFER}
          </button>
        </p>
      )}
    </article>
  )
}

/** The chip's text with its amount in bold, for a worst-period payment far above today's. */
function boldAmount(text: string, amount: string) {
  const [before, after] = text.split(amount)
  return (
    <>
      {before}
      <strong>{amount}</strong>
      {after}
    </>
  )
}
