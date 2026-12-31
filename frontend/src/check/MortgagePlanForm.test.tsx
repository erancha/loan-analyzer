import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { ApiException } from '../api/client.ts'
import type { MortgagePlanRates } from '../api/types.ts'
import {
  CEILING_LABEL,
  CONTINUE,
  DEFAULT_PRIME_SHARE,
  MORTGAGE_PLAN_FORM,
  OPENING_AMOUNT_INVALID,
  TERM_BOX_LABEL,
  termOutOfRange,
  termRange,
} from './copy.ts'
import { MortgagePlanForm } from './MortgagePlanForm.tsx'

const AVERAGES: MortgagePlanRates = {
  fixed_rate: '4.62',
  linked_rate: '3.29',
  prime_margin: '-0.59',
}

function show(onSubmit = vi.fn().mockResolvedValue(true), live = true, averages = AVERAGES) {
  render(
    <MortgagePlanForm
      hidden={false}
      live={live}
      averages={averages}
      onSubmit={onSubmit}
    />,
  )
  return onSubmit
}

const amountBox = () => screen.getByLabelText(MORTGAGE_PLAN_FORM.amount)
const shareBox = () => screen.getByLabelText(MORTGAGE_PLAN_FORM.primeShare)
const send = () => screen.getByRole('button', { name: MORTGAGE_PLAN_FORM.submit })
const save = () => screen.getByRole('button', { name: MORTGAGE_PLAN_FORM.offer.submit })
const next = () => screen.getByRole('button', { name: CONTINUE })

/** Fills the first step, the amount and the prime share, and moves on. */
async function stepOne(amount: string, share = DEFAULT_PRIME_SHARE) {
  await userEvent.type(amountBox(), amount)
  if (share !== DEFAULT_PRIME_SHARE) {
    await userEvent.clear(shareBox())
    await userEvent.type(shareBox(), share)
  }
  await userEvent.click(next())
}

async function chooseTerm(months: string) {
  await userEvent.click(screen.getByRole('radio', { name: TERM_BOX_LABEL }))
  await userEvent.type(screen.getByRole('textbox', { name: TERM_BOX_LABEL }), months)
}

test('the form starts at a third in prime and sends the amount, share and term', async () => {
  const onSubmit = show()
  expect(shareBox()).toHaveValue(DEFAULT_PRIME_SHARE)
  expect(next()).toBeDisabled()
  expect(screen.queryByRole('button', { name: MORTGAGE_PLAN_FORM.submit })).toBeNull()

  await stepOne('900000')
  await chooseTerm('240')
  await userEvent.click(next())
  await userEvent.click(send())

  expect(onSubmit).toHaveBeenCalledWith({
    amount: '900000',
    prime_share: '33.33',
    term_months: 240,
  })
})

test('a largest payment is sent in place of a term', async () => {
  const onSubmit = show()

  await stepOne('900000', '0')
  expect(next()).toBeDisabled()
  await userEvent.type(screen.getByRole('textbox', { name: CEILING_LABEL }), '6000')
  await userEvent.click(next())
  await userEvent.click(send())

  expect(onSubmit).toHaveBeenCalledWith({
    amount: '900000',
    prime_share: '0',
    payment_ceiling: '6000',
  })
})

test('each finished step folds into a line that opens it again', async () => {
  show()

  await stepOne('1000000')
  expect(screen.queryByLabelText(MORTGAGE_PLAN_FORM.amount)).toBeNull()
  const first = screen.getByRole('button', { name: 'משכנתא 1,000,000 ₪ · עד 33.33% בפריים' })
  expect(first).toHaveAttribute('aria-expanded', 'false')
  await userEvent.type(screen.getByRole('textbox', { name: CEILING_LABEL }), '6500')
  await userEvent.click(next())
  expect(screen.getByRole('button', { name: 'החזר חודשי עד 6,500 ₪' })).toBeInTheDocument()
  expect(send()).toBeEnabled()

  await userEvent.click(first)
  expect(amountBox()).toHaveValue('1,000,000')
  expect(screen.queryByRole('button', { name: MORTGAGE_PLAN_FORM.submit })).toBeNull()
  expect(screen.getByRole('button', { name: 'החזר חודשי עד 6,500 ₪' })).toBeInTheDocument()
  await userEvent.click(next())
  expect(send()).toBeEnabled()
})

test('Enter in a step moves on as its button does', async () => {
  show()

  await userEvent.type(amountBox(), '1000000{Enter}')

  expect(screen.getByRole('textbox', { name: CEILING_LABEL })).toBeInTheDocument()
})

test('a term in months folds into its own line', async () => {
  show()
  await stepOne('900000')
  await chooseTerm('240')
  await userEvent.click(next())

  expect(screen.getByRole('button', { name: '240 חודשים' })).toBeInTheDocument()
})

const shareHint = () => screen.getByText(MORTGAGE_PLAN_FORM.primeShareHint)

test.each(['66.67', '33.333', '-1', 'שליש'])(
  'a prime share of "%s" turns the hint red and holds the step, with no other message',
  async (share) => {
    const onSubmit = show()
    await userEvent.type(amountBox(), '900000')
    await userEvent.clear(shareBox())
    await userEvent.type(shareBox(), share)

    expect(shareHint()).toHaveClass('refused')
    expect(next()).toBeDisabled()
    expect(document.querySelector('.field-error')).toBeNull()
    expect(onSubmit).not.toHaveBeenCalled()
  },
)

test('an empty prime share holds the step with the hint as it is', async () => {
  show()
  await userEvent.type(amountBox(), '900000')
  await userEvent.clear(shareBox())

  expect(shareHint()).not.toHaveClass('refused')
  expect(next()).toBeDisabled()
})

test('the largest prime share the Bank of Israel allows is sent', async () => {
  const onSubmit = show()
  await userEvent.clear(shareBox())
  await userEvent.type(shareBox(), '66.66')
  expect(shareHint()).not.toHaveClass('refused')
  await stepOne('900000', '66.66')
  await chooseTerm('240')
  await userEvent.click(next())

  await userEvent.click(send())

  expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ prime_share: '66.66' }))
})

test('a term outside a mortgage track’s is refused and the step stays open', async () => {
  show()
  await stepOne('900000')
  await chooseTerm('361')

  await userEvent.click(next())

  expect(screen.getByText(termOutOfRange(termRange(true)))).toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: TERM_BOX_LABEL })).toBeInTheDocument()
})

test('an amount out of range is marked once its box is left, and cannot move on', async () => {
  show()

  await userEvent.type(amountBox(), '5000')
  await userEvent.tab()

  expect(screen.getByText(OPENING_AMOUNT_INVALID)).toBeInTheDocument()
  expect(next()).toBeDisabled()
})

test('a plan the server refuses says why in the form, which stays open', async () => {
  const onSubmit = show(vi.fn().mockRejectedValue(new ApiException(422, 'a track under 1,000')))
  await stepOne('10000', '5')
  await chooseTerm('240')
  await userEvent.click(next())

  await userEvent.click(send())

  expect(await screen.findByText(MORTGAGE_PLAN_FORM.refused)).toBeInTheDocument()
  expect(onSubmit).toHaveBeenCalled()
  expect(send()).toBeEnabled()
})

test('the form is disabled while it is not live', () => {
  show(vi.fn(), false)

  expect(amountBox()).toBeDisabled()
  expect(next()).toBeDisabled()
})

const offerToggle = () => screen.getByRole('checkbox', { name: MORTGAGE_PLAN_FORM.offer.toggle })
const offerBox = (label: string) => screen.getByRole('textbox', { name: label })

/** Fills the first two steps, a largest payment deciding the term, and opens the last. */
async function planByPayment() {
  await stepOne('1000000')
  await userEvent.type(screen.getByRole('textbox', { name: CEILING_LABEL }), '6500')
  await userEvent.click(next())
}

test('the offer panel starts closed, saying the tracks are priced at the averages', async () => {
  show()
  await planByPayment()

  expect(offerToggle()).not.toBeChecked()
  expect(screen.getByText(MORTGAGE_PLAN_FORM.offer.closedHint)).toBeInTheDocument()
  expect(screen.queryByRole('textbox', { name: MORTGAGE_PLAN_FORM.offer.lender })).toBeNull()
})

test('ticked, every box opens empty, each rate box hinting at its average', async () => {
  show()
  await planByPayment()

  await userEvent.click(offerToggle())

  const hints = {
    [MORTGAGE_PLAN_FORM.offer.fixed]: '4.62',
    [MORTGAGE_PLAN_FORM.offer.primeMargin]: '-0.59',
    [MORTGAGE_PLAN_FORM.offer.linked]: '3.29',
  }
  for (const [label, average] of Object.entries(hints)) {
    expect(offerBox(label)).toHaveValue('')
    expect(offerBox(label)).toHaveAttribute('placeholder', average)
  }
  expect(offerBox(MORTGAGE_PLAN_FORM.offer.lender)).toHaveValue('')
  expect(offerBox(MORTGAGE_PLAN_FORM.offer.lender)).not.toHaveAttribute('placeholder')
  expect(document.querySelector('.opening-panel .opening-hint')).toBeNull()
  expect(save()).toBeDisabled()
})

test('with no average margin entered, the prime box hints at nothing', async () => {
  show(undefined, true, { ...AVERAGES, prime_margin: null })
  await planByPayment()

  await userEvent.click(offerToggle())

  expect(offerBox(MORTGAGE_PLAN_FORM.offer.primeMargin)).not.toHaveAttribute('placeholder')
})

test('an offer is sent with its bank and rates, and waits for the bank and every rate', async () => {
  const onSubmit = show()
  await planByPayment()
  await userEvent.click(offerToggle())

  expect(save()).toBeDisabled()
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.lender), "בנק א'")
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.fixed), '4.92')
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.primeMargin), '\u22120.29')
  expect(save()).toBeDisabled()
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.linked), '3.59')
  await userEvent.click(save())

  expect(onSubmit).toHaveBeenCalledWith({
    amount: '1000000',
    prime_share: '33.33',
    payment_ceiling: '6500',
    offer: { lender: "בנק א'", fixed_rate: '4.92', prime_margin: '-0.29', linked_rate: '3.59' },
  })
})

test.each(['-1.6', '20.01', '0.295', 'abc'])(
  'a margin of %s shows its error and sends nothing',
  async (margin) => {
    const onSubmit = show()
    await planByPayment()
    await userEvent.click(offerToggle())
    await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.lender), "בנק א'")
    await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.fixed), '4.92')
    await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.linked), '3.59')
    await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.primeMargin), margin)
    await userEvent.click(save())

    expect(screen.getByText(MORTGAGE_PLAN_FORM.offer.marginInvalid)).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  },
)

test('a fixed rate over 30 shows its error and sends nothing', async () => {
  const onSubmit = show()
  await planByPayment()
  await userEvent.click(offerToggle())
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.lender), "בנק א'")
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.fixed), '31')
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.primeMargin), '-0.29')
  await userEvent.type(offerBox(MORTGAGE_PLAN_FORM.offer.linked), '3.59')
  await userEvent.click(save())

  expect(screen.getByText(MORTGAGE_PLAN_FORM.offer.rateInvalid)).toBeInTheDocument()
  expect(onSubmit).not.toHaveBeenCalled()
})

test('the button plans without an offer and saves with one', async () => {
  show()
  await planByPayment()
  expect(send()).toBeInTheDocument()

  await userEvent.click(offerToggle())
  expect(screen.queryByRole('button', { name: MORTGAGE_PLAN_FORM.submit })).toBeNull()
  expect(save()).toBeDisabled()

  await userEvent.click(offerToggle())
  expect(send()).toBeEnabled()
})

test('unticked again, the plan is sent with no offer', async () => {
  const onSubmit = show()
  await planByPayment()
  await userEvent.click(offerToggle())
  await userEvent.click(offerToggle())
  await userEvent.click(send())

  expect(onSubmit).toHaveBeenCalledWith({
    amount: '1000000',
    prime_share: '33.33',
    payment_ceiling: '6500',
  })
})
