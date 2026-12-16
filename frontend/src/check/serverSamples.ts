/**
 * Recognises the sentences the server answers without the model, so the page sends each to its
 * own route however the person sent it, by a chip, a link or typing: the market-data sample, the
 * offer chip's sentence, and the question on how the repayment methods differ.
 */
import { ASK_METHODS, MARKET_SAMPLE, OFFER_SAMPLE } from './copy.ts'

/** Spacing and the closing punctuation do not change what is asked. */
function normalised(text: string): string {
  return text.replace(/\s+/g, ' ').trim().replace(/[.?!\s]+$/, '')
}

const MARKET = normalised(MARKET_SAMPLE.text)
const OFFER = normalised(OFFER_SAMPLE.text)
const METHODS = normalised(ASK_METHODS)

/** Whether the person sends the market-data sample as given, apart from spacing and a closing
 * period, question mark or exclamation mark; any other wording goes to the model. */
export function isMarketSample(text: string): boolean {
  return normalised(text) === MARKET
}

/** Whether the text is the offer chip's sentence, by the same measure; an offer described in
 * any other words goes to the model, which opens the form itself. */
export function isOfferSample(text: string): boolean {
  return normalised(text) === OFFER
}

/** Whether the text is the question on how the repayment methods differ, by the same measure;
 * the question in any other words goes to the model. */
export function isMethodsQuestion(text: string): boolean {
  return normalised(text) === METHODS
}
