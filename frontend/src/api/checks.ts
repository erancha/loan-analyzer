/**
 * The agent API's routes for checks, one function per route: the account's data, the archived
 * checks, a check's lifecycle (create, clone, archive, restore, delete, make a mortgage folder),
 * the opening of a loan's check and of a rolling one, whose refusal RollingPlanRefused types, the
 * sends of the person's messages and of a request for an option's repayment schedule, and the
 * saves of a term, finances and an awaiting offer's answer.
 */
import {
  ApiException,
  apiDelete,
  apiGet,
  apiPost,
  apiPostFile,
  apiPut,
  isRecord,
} from './client.ts'
import type {
  AccountData,
  CheckSummary,
  CheckView,
  Finances,
  FormOffer,
  MortgageOffer,
  ReadingKind,
  RollingAmounts,
  StatementCorrection,
} from './types.ts'

/** The person's live checks, the count of their archived ones, and the market rates every
 * check's offers are set against. */
export function getAccountData(): Promise<AccountData> {
  return apiGet('/api/account-data')
}

/** The person's archived checks, newest first. */
export function getArchivedChecks(): Promise<CheckSummary[]> {
  return apiGet('/api/archived-checks')
}

export function createCheck(): Promise<{ id: string }> {
  return apiPost('/api/checks', {})
}

/** A copy of the check, its conversation and all it produced, under a new id. */
export function cloneCheck(id: string): Promise<{ id: string }> {
  return apiPost(`/api/checks/${id}/clone`, {})
}

/** Closes the check; it stays readable and can be restored. */
export function archiveCheck(id: string): Promise<void> {
  return apiPost(`/api/checks/${id}/archive`, {})
}

export function restoreCheck(id: string): Promise<void> {
  return apiPost(`/api/checks/${id}/restore`, {})
}

/** Removes the check and all it holds; the page offers it only for a check with nothing yet. */
export function deleteCheck(id: string): Promise<void> {
  return apiDelete(`/api/checks/${id}`)
}

/** The sample payoff statement among the page's own files, which an empty mortgage folder
 * offers to download; uploaded unchanged, the agent shows it with no model call. */
export const SAMPLE_STATEMENT_PATH = '/sample-payoff-statement.pdf'

/** Makes a new check a mortgage folder, which never holds a loan; a 409 when the check holds a
 * loan or a message, or is a folder already. */
export function makeFolder(id: string): Promise<void> {
  return apiPost(`/api/checks/${id}/folder`, {})
}

export function getCheck(id: string): Promise<CheckView> {
  return apiGet(`/api/checks/${id}`)
}

/** The server accepts the message with an empty 202; the answer arrives on the event stream. */
export function sendMessage(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/messages`, { text })
}

/**
 * An offer from the offer form, as its fields beside the line the chat shows: the server saves it
 * before the turn, so the model never reads it back from the line.
 */
export function sendOffer(id: string, line: string, offer: FormOffer): Promise<void> {
  return apiPost(`/api/checks/${id}/messages`, { offer: { line, ...offer } })
}

/** The folder's plan form: an amount, the largest percent of it at a prime rate, and what decides
 * the term. */
export type MortgagePlan = { amount: string; prime_share: string; offer?: MortgageOffer } & (
  | { term_months: number }
  | { payment_ceiling: string }
)

/** Sends the person's payoff statement, a PDF, to an empty folder: the server reads it as the
 * folder's turn and shows the tracks read for confirmation. Refused with 422 and a reason for a
 * file with no text to read, and with 413 for a file over the size limit. */
export function sendStatement(id: string, file: Blob): Promise<void> {
  return apiPostFile(`/api/checks/${id}/statement`, file)
}

/** Saves the tracks of the statement last read as the person corrected them on its card; the
 * server checks each track's payment again and sends them back on the event stream. */
export function correctStatement(id: string, tracks: StatementCorrection[]): Promise<void> {
  return apiPut(`/api/checks/${id}/statement`, { tracks })
}

/** Confirms the tracks last read from the person's statement: the server loads them. */
export function confirmStatement(id: string): Promise<void> {
  return apiPost(`/api/checks/${id}/statement-confirmation`, {})
}

/** Plans a new mortgage in an empty folder: the server loads the planned tracks as checks of
 * their own; refused (422) when the engine cannot plan it. */
export function sendMortgagePlan(id: string, plan: MortgagePlan): Promise<void> {
  return apiPost(`/api/checks/${id}/mortgage-plan`, plan)
}

/** A ceiling typed on the term card: the server saves it and shows a term card for it. */
export function sendTermCeiling(id: string, text: string, paymentCeiling: string): Promise<void> {
  return apiPost(`/api/checks/${id}/term-ceiling`, { text, payment_ceiling: paymentCeiling })
}

/**
 * Saves the term the person confirms on the term card, and the payment ceiling typed beside it
 * when one is given; refused outside 6 to 120 months.
 */
export function saveTerm(
  checkId: string,
  termMonths: number,
  paymentCeiling: string | null,
): Promise<void> {
  return apiPut(`/api/checks/${checkId}/term`, {
    term_months: termMonths,
    payment_ceiling: paymentCeiling,
  })
}

/** Sends the offer chip's sentence, which the server answers with the offer form and no model. */
export function sendOfferSample(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/offer-sample`, { text })
}

/** Asks for an option's repayment schedule with the person's line; the server answers with the
 * schedule table and no model. */
export function sendSchedule(id: string, text: string, optionId: string): Promise<void> {
  return apiPost(`/api/checks/${id}/schedule`, { text, option_id: optionId })
}

/** Confirms the loan the person reported taking, with the day of its first payment and, when
 * the person gave it, the day its money was received; the server records it and answers with a
 * fixed line and no model. */
export function sendTaken(
  id: string,
  text: string,
  startedOn: string,
  paidOutOn: string | null,
): Promise<void> {
  return apiPost(`/api/checks/${id}/taken`, {
    text,
    started_on: startedOn,
    paid_out_on: paidOutOn,
  })
}

/** Takes back the check's report of a taken loan, confirmed or awaiting confirmation. */
export function withdrawTaken(id: string): Promise<void> {
  return apiDelete(`/api/checks/${id}/taken`)
}

/** Sends the market-data sample, which the server answers from the market data with no model. */
export function sendMarketSample(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/market-sample`, { text })
}

/** Sends the question on how the repayment methods differ, which the server answers with a fixed
 * text and no model. */
export function sendMethodsQuestion(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/methods-question`, { text })
}

/**
 * Replaces the figures named; one left out keeps its value. The server derives the check's
 * payment ceiling from the two figures once both are known, and answers with the saved check.
 */
export function saveFinances(checkId: string, update: Partial<Finances>): Promise<CheckView> {
  return apiPut(`/api/checks/${checkId}/finances`, update)
}

/** The opening card's loan: the purpose, the amount and whether it is a track of a mortgage are
 * saved and the line is the person's message; refused with 422 when the loan is. */
export function sendOpening(
  id: string,
  text: string,
  purpose: string | null,
  amount: string,
  mortgage: boolean,
): Promise<void> {
  return apiPost(`/api/checks/${id}/opening`, { text, purpose, amount, mortgage })
}

const ROLLING_FIELDS: readonly string[] = [
  'price',
  'own_capital',
  'sale_price',
  'years',
] satisfies (keyof RollingAmounts)[]

function isRollingField(field: unknown): field is keyof RollingAmounts {
  return typeof field === 'string' && ROLLING_FIELDS.includes(field)
}

/** Amounts that make no rolling plan, with the one at fault. The message is the server's English
 * reason. */
export class RollingPlanRefused extends ApiException {
  readonly field: keyof RollingAmounts

  constructor(refusal: ApiException, field: keyof RollingAmounts) {
    super(refusal.status, refusal.detail)
    this.field = field
  }
}

/** The opening card's rolling plan: its amounts and its goal, null for none, are saved and the
 * line is the person's message. Rejects with RollingPlanRefused when the amounts make no plan;
 * any other refusal, such as an engine that cannot price them, stays an ApiException. */
export async function sendRolling(
  id: string,
  text: string,
  plan: RollingAmounts,
  purpose: string | null,
): Promise<void> {
  try {
    await apiPost(`/api/checks/${id}/rolling`, { text, ...plan, purpose })
  } catch (error) {
    if (error instanceof ApiException && error.status === 422 && isRecord(error.detail)) {
      const { field } = error.detail
      if (isRollingField(field)) throw new RollingPlanRefused(error, field)
    }
    throw error
  }
}

/** Asks to build a rolling plan in the chat of a new check, which the server answers with the
 * plan's first question and no model. */
export function sendRollingChat(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/rolling-chat`, { text })
}

/** The average margin on mortgage prime tracks an admin entered on its form, in percentage
 * points over prime, with the first day of its month; the server refuses anyone else (403). */
export function sendPrimeAverage(
  id: string,
  text: string,
  margin: string,
  month: string,
): Promise<void> {
  return apiPost(`/api/checks/${id}/prime-average`, { text, margin, month })
}

/** A line nothing answers (a skip of the ceiling question, the offer form's no-offer choice), as
 * the person's message; the server stores it and answers nothing. */
export function sendUnanswered(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/unanswered`, { text })
}

/** The term confirmed on the term card, as the person's message. */
export function sendTermConfirmation(id: string, text: string): Promise<void> {
  return apiPost(`/api/checks/${id}/term-confirmation`, { text })
}


/** Turns an awaiting offer into a saved offer by the reading the person confirms. */
export function confirmReading(id: string, awaitingId: string, kind: ReadingKind): Promise<void> {
  return apiPut(`/api/checks/${id}/awaiting-offers/${awaitingId}`, { reading: kind })
}

/** The lender's answer to an offer whose quote does not cover the check's loan amount or term:
 * whether it lends them on the same terms, with the reading the person chose; the offer is saved
 * at them, or dropped. */
export function answerAmount(
  id: string,
  awaitingId: string,
  covers: boolean,
  kind: ReadingKind | null,
): Promise<void> {
  return apiPut(`/api/checks/${id}/awaiting-offers/${awaitingId}/amount`, {
    covers,
    reading: kind,
  })
}
