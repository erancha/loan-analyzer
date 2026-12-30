import type { ReactNode } from 'react'
import type { OptionCard } from './card.ts'
import { Icon } from '../shell/Icon.tsx'
import { AskHint, WordsHint } from './AskHint.tsx'
import {
  ASK_METHODS_LINK,
  CHIP_EQUAL,
  CHIP_EXAMPLE,
  CHIP_PIN,
  monthlyPayment,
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
 * asks for its schedule.
 */
export function OptionCardView({ option, onAskMethods, onShowSchedule }: Props) {
  const className = [
    'option',
    ...(option.isPreferred ? ['option-preferred'] : []),
    ...(option.isExample ? ['option-example'] : []),
  ].join(' ')
  return (
    <article id={optionCardId(option.id)} className={className}>
      {option.label !== null && <span className="option-label">{option.label}</span>}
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
