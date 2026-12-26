import { type FormEvent, Fragment, useId, useState } from 'react'
import type { StatementCorrection, StatementRead, StatementTrack } from '../api/types.ts'
import {
  MINUS,
  formatDate,
  formatMonth,
  formatShekels,
  groupTypedAmount,
  sumAmounts,
} from '../money.ts'
import { STATEMENT_CARD, statementKind, trackLabel } from './copy.ts'
import { Icon } from '../shell/Icon.tsx'
import { FieldHint } from './FieldHint.tsx'
import { GroupedAmountInput } from './GroupedAmountInput.tsx'

/** What the person may do with a statement that waits for their confirmation. */
export interface StatementActions {
  /** Loads the tracks; a refusal rejects. */
  onConfirm: () => Promise<void>
  /** Saves the tracks as the person corrected them, all of them; a refusal rejects. */
  onCorrect: (tracks: StatementCorrection[]) => Promise<void>
}

interface Props {
  statement: StatementRead
  /** Null once the statement's tracks are loaded or a later statement was read. */
  actions: StatementActions | null
  /** False while a turn runs or the check is archived; the card's controls are disabled then. */
  live: boolean
}

/** What a track still owes: its principal with the linkage accrued on it. */
function owed(track: StatementTrack): string {
  return track.linkage === null ? track.amount : sumAmounts([track.amount, track.linkage])
}

/** A prime track's margin with its sign before its digits, so the minus is never read as a
 * hyphen after the word. */
function marginText(margin: string): string {
  return margin.startsWith('-') ? `${MINUS}${margin.slice(1)}%` : `+${margin}%`
}

function nameOf(track: StatementTrack, index: number): string {
  return track.name ?? STATEMENT_CARD.unnamed(index + 1)
}

function correctionOf(track: StatementTrack): StatementCorrection {
  return {
    name: track.name,
    rate_kind: track.rate_kind,
    rate: track.rate,
    cpi_linked: track.cpi_linked,
    amount: track.amount,
    end: track.end,
    linkage: track.linkage,
    next_payment: track.next_payment,
    next_change: track.next_change,
    payoff: track.payoff ?? null,
    edited: track.edited ?? false,
  }
}

/** The edit form's boxes, as text. */
interface Draft {
  kind: StatementTrack['rate_kind']
  linked: boolean
  amount: string
  rate: string
  end: string
  nextChange: string
  payment: string
}

/** "2044-12" gives "12/2044". */
const monthText = (month: string | null) => (month === null ? '' : formatMonth(`${month}-01`))

function draftOf(track: StatementCorrection): Draft {
  return {
    kind: track.rate_kind,
    linked: track.cpi_linked,
    amount: groupTypedAmount(track.amount),
    rate: track.rate,
    end: monthText(track.end),
    nextChange: monthText(track.next_change),
    payment: track.next_payment === null ? '' : groupTypedAmount(track.next_payment),
  }
}

/** A typed shekel amount above zero, as a decimal string; null for any other text. */
function typedAmount(text: string): string | null {
  const digits = text.replace(/[\s,₪]/g, '')
  return /^\d+(\.\d{1,2})?$/.test(digits) && /[1-9]/.test(digits) ? digits : null
}

/** "6/2040" gives "2040-06"; null for any other text. */
function typedMonth(text: string): string | null {
  const match = /^(0?[1-9]|1[0-2])\/(\d{4})$/.exec(text.trim())
  return match === null ? null : `${match[2]}-${match[1].padStart(2, '0')}`
}

type Invalid = keyof typeof STATEMENT_CARD.invalid

/** The track as the draft states it, or the box typed wrong. A margin may be under prime; a
 * rate may not be under zero. A track not linked holds no linkage. */
function corrected(track: StatementCorrection, draft: Draft): StatementCorrection | Invalid {
  const prime = draft.kind === 'prime'
  const amount = typedAmount(draft.amount)
  if (amount === null) return 'amount'
  const rate = draft.rate.trim()
  if (!(prime ? /^-?\d+(\.\d+)?$/ : /^\d+(\.\d+)?$/).test(rate)) return prime ? 'margin' : 'rate'
  const end = typedMonth(draft.end)
  if (end === null) return 'month'
  const nextChange = draft.kind === 'changing' ? typedMonth(draft.nextChange) : null
  if (draft.kind === 'changing' && nextChange === null) return 'month'
  const payment = draft.payment.trim() === '' ? null : typedAmount(draft.payment)
  if (draft.payment.trim() !== '' && payment === null) return 'payment'
  return {
    ...track,
    rate_kind: draft.kind,
    cpi_linked: draft.linked,
    amount,
    rate,
    end,
    next_change: nextChange,
    next_payment: payment,
    linkage: draft.linked ? track.linkage : null,
  }
}

function sameFigures(a: StatementCorrection, b: StatementCorrection): boolean {
  return (Object.keys(a) as (keyof StatementCorrection)[]).every((key) => a[key] === b[key])
}

interface EditProps {
  track: StatementCorrection
  disabled: boolean
  /** Removes the track, and rejects on a refusal; null where the track is the only one left. */
  onRemove: (() => Promise<void>) | null
  onCancel: () => void
  /** Takes the track as corrected; a refusal rejects. */
  onDone: (track: StatementCorrection) => Promise<void>
}

/** One track's figures as boxes the person may correct, under the track's row. */
function TrackEdit({ track, disabled, onRemove, onCancel, onDone }: EditProps) {
  const id = useId()
  const [draft, setDraft] = useState(() => draftOf(track))
  const [error, setError] = useState<string | null>(null)
  const form = STATEMENT_CARD.form
  const set = (changed: Partial<Draft>) => setDraft((held) => ({ ...held, ...changed }))

  async function submit(event: FormEvent) {
    event.preventDefault()
    const result = corrected(track, draft)
    if (typeof result === 'string') {
      setError(STATEMENT_CARD.invalid[result])
      return
    }
    await saved(() => onDone(result))
  }

  /** Runs a request that saves the tracks, and says so under the boxes when it is refused. */
  async function saved(request: () => Promise<void>) {
    setError(null)
    try {
      await request()
    } catch {
      setError(form.failed)
    }
  }

  const box = (
    key: 'rate' | 'end' | 'nextChange',
    label: string,
    attributes: { placeholder?: string; signed?: boolean } = {},
  ) => (
    <label htmlFor={`${id}-${key}`}>
      {label}
      <input
        id={`${id}-${key}`}
        type="text"
        inputMode={key === 'rate' ? 'decimal' : undefined}
        // A margin's minus sign and a month's slash stay where they were typed.
        dir="ltr"
        className={attributes.signed ? 'signed-rate' : undefined}
        placeholder={attributes.placeholder}
        value={draft[key]}
        disabled={disabled}
        onChange={(event) => set({ [key]: event.target.value })}
      />
    </label>
  )
  const amountBox = (key: 'amount' | 'payment', label: string) => (
    <label htmlFor={`${id}-${key}`}>
      {label}
      <GroupedAmountInput
        id={`${id}-${key}`}
        type="text"
        inputMode="decimal"
        value={draft[key]}
        disabled={disabled}
        onChange={(text) => set({ [key]: text })}
      />
    </label>
  )

  return (
    <form className="statement-edit" onSubmit={(event) => void submit(event)} noValidate>
      <label htmlFor={`${id}-kind`}>
        {form.kind}
        <select
          id={`${id}-kind`}
          value={draft.kind}
          disabled={disabled}
          onChange={(event) => set({ kind: event.target.value as Draft['kind'] })}
        >
          {(Object.keys(form.kinds) as Draft['kind'][]).map((kind) => (
            <option key={kind} value={kind}>
              {form.kinds[kind]}
            </option>
          ))}
        </select>
      </label>
      <label htmlFor={`${id}-linked`}>
        {form.linked}
        <select
          id={`${id}-linked`}
          value={draft.linked ? 'yes' : 'no'}
          disabled={disabled}
          onChange={(event) => set({ linked: event.target.value === 'yes' })}
        >
          <option value="no">{form.no}</option>
          <option value="yes">{form.yes}</option>
        </select>
      </label>
      {amountBox('amount', form.amount)}
      {box('rate', draft.kind === 'prime' ? form.margin : form.rate, {
        signed: draft.kind === 'prime',
      })}
      {box('end', form.end, { placeholder: form.month })}
      {draft.kind === 'changing' && box('nextChange', form.nextChange, { placeholder: form.month })}
      {amountBox('payment', form.payment)}
      {error !== null && (
        <p className="statement-edit-error" role="status">
          {error}
        </p>
      )}
      <div className="statement-edit-actions">
        <button type="submit" className="primary" disabled={disabled}>
          {form.done}
        </button>
        <button type="button" className="link-button" disabled={disabled} onClick={onCancel}>
          {form.cancel}
        </button>
        {onRemove !== null && (
          <button
            type="button"
            className="link-button statement-edit-remove"
            disabled={disabled}
            onClick={() => void saved(onRemove)}
          >
            {form.remove}
          </button>
        )}
      </div>
    </form>
  )
}

/**
 * A payoff statement the person uploaded, as read, in the conversation: the bank and the
 * statement's date, a row per track, under its short label, with what it owes, its rate, its
 * last month and its monthly payment, and the tracks' totals. A track whose computed payment is
 * far from the statement's, or that cannot load, is marked and said under the table, as is a
 * total the statement prints that the tracks do not add up to. While the statement waits, each row opens a form that
 * corrects the track's figures or removes it; the corrected tracks go to the server, which
 * checks them again. Nothing is loaded until the person presses the button, which shows only
 * while the statement waits.
 */
export function StatementCard({ statement, actions, live }: Props) {
  const titleId = useId()
  const [sending, setSending] = useState(false)
  const [editing, setEditing] = useState<number | null>(null)
  const { tracks } = statement
  const disabled = !live || sending
  const about = [
    statement.bank,
    statement.issued === null ? null : STATEMENT_CARD.issued(formatDate(statement.issued)),
    STATEMENT_CARD.tracks(tracks.length),
  ].filter((part) => part !== null)
  const payments = tracks.map((track) => track.next_payment)
  const printed = { payment: statement.total_payment, payoff: statement.total_payoff }
  const waiting = actions !== null
  const columns = STATEMENT_CARD.headings.length + (waiting ? 1 : 0)
  const allMatch = tracks.every(
    (track) =>
      track.computed_payment != null && track.next_payment !== null && track.differs === false,
  )

  async function sendWhile(request: () => Promise<void>) {
    setSending(true)
    try {
      await request()
    } finally {
      setSending(false)
    }
  }

  /** Sends every track, the one at index replaced by its correction or, for null, left out. */
  async function correct(
    onCorrect: StatementActions['onCorrect'],
    index: number,
    track: StatementCorrection | null,
  ) {
    const held = tracks.map(correctionOf)
    if (track !== null && sameFigures(held[index], track)) {
      setEditing(null)
      return
    }
    const sent =
      track === null
        ? held.filter((_, at) => at !== index)
        : held.map((kept, at) => (at === index ? { ...track, edited: true } : kept))
    await sendWhile(() => onCorrect(sent))
    setEditing(null)
  }

  return (
    <div className="bubble bubble-assistant scenario statement-card">
      <p className="scenario-title statement-hinted">
        <span id={titleId}>{STATEMENT_CARD.title}</span>
        <span className="statement-title-hint">
          <FieldHint id={`${titleId}-balance`} text={STATEMENT_CARD.boldBalanceHint} />
        </span>
      </p>
      <p className="refinance-basis">{about.join(' · ')}</p>
      <table className="totals statement-table" aria-labelledby={titleId}>
        <thead>
          <tr>
            {STATEMENT_CARD.headings.map((heading) => {
              const hint = STATEMENT_CARD.headingHints[heading]
              return hint === undefined ? (
                <th key={heading} scope="col">
                  {heading}
                </th>
              ) : (
                <th key={heading} scope="col" className="statement-hinted">
                  {heading}
                  <FieldHint id={`${titleId}-${heading}`} text={hint} />
                </th>
              )
            })}
            {waiting && <td />}
          </tr>
        </thead>
        <tbody>
          {tracks.map((track, index) => (
            <Fragment key={index}>
              <tr
                className={
                  track.differs === true || track.problem != null ? 'statement-flagged' : undefined
                }
              >
                <th scope="row">
                  {trackLabel(track.name, index + 1)}
                  {' · '}
                  {statementKind(track.rate_kind, track.cpi_linked)}
                  {track.edited === true && ` ${STATEMENT_CARD.edited}`}
                </th>
                <td>{formatShekels(owed(track))}</td>
                <td>
                  {track.rate_kind !== 'prime' ? (
                    `${track.rate}%`
                  ) : (
                    <>
                      פריים
                      {!/^-?0(\.0+)?$/.test(track.rate) && (
                        <>
                          {' '}
                          <bdi dir="ltr">{marginText(track.rate)}</bdi>
                        </>
                      )}
                    </>
                  )}
                </td>
                <td>{formatMonth(`${track.end}-01`)}</td>
                <td data-unit={STATEMENT_CARD.perMonth}>
                  {track.next_payment === null ? '' : formatShekels(track.next_payment)}
                </td>
                {actions !== null && (
                  <td>
                    {editing !== index && (
                      <button
                        type="button"
                        className="link-button"
                        aria-label={STATEMENT_CARD.editOf(nameOf(track, index))}
                        disabled={disabled}
                        onClick={() => setEditing(index)}
                      >
                        <Icon name="pencil" />
                        <span>{STATEMENT_CARD.edit}</span>
                      </button>
                    )}
                  </td>
                )}
              </tr>
              {actions !== null && editing === index && (
                <tr className="statement-edit-row">
                  <td colSpan={columns}>
                    <TrackEdit
                      track={correctionOf(track)}
                      disabled={disabled}
                      onRemove={
                        tracks.length > 1 ? () => correct(actions.onCorrect, index, null) : null
                      }
                      onCancel={() => setEditing(null)}
                      onDone={(changed) => correct(actions.onCorrect, index, changed)}
                    />
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">{STATEMENT_CARD.total}</th>
            <td>{formatShekels(sumAmounts(tracks.map(owed)))}</td>
            <td />
            <td />
            <td data-unit={STATEMENT_CARD.perMonth}>
              {payments.every((payment) => payment !== null)
                ? formatShekels(sumAmounts(payments))
                : ''}
            </td>
            {waiting && <td />}
          </tr>
        </tfoot>
      </table>
      {tracks.map((track, index) => {
        const name = nameOf(track, index)
        if (track.problem != null) {
          return (
            <p key={index} className="statement-missed" role="alert">
              {STATEMENT_CARD.problem(name, STATEMENT_CARD.problems[track.problem])}
            </p>
          )
        }
        if (track.differs !== true) return null
        if (track.computed_payment == null || track.next_payment === null) {
          throw new Error(`track ${index + 1} differs from a payment it does not hold`)
        }
        return (
          <p key={index} className="statement-missed" role="alert">
            {STATEMENT_CARD.differs(
              name,
              formatShekels(track.computed_payment),
              formatShekels(track.next_payment),
            )}
          </p>
        )
      })}
      {statement.missed.map((total) => {
        const amount = printed[total]
        if (amount === null) throw new Error(`a statement misses a ${total} total it does not print`)
        return (
          <p key={total} className="statement-missed" role="alert">
            {STATEMENT_CARD.missed[total](formatShekels(amount))}
          </p>
        )
      })}
      {allMatch && <p className="statement-match">{STATEMENT_CARD.allMatch}</p>}
      {actions !== null && (
        <button
          type="button"
          className="primary statement-confirm"
          disabled={disabled || editing !== null}
          onClick={() => void sendWhile(actions.onConfirm)}
        >
          {STATEMENT_CARD.confirm}
        </button>
      )}
    </div>
  )
}
