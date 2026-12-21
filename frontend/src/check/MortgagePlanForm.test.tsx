import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { ApiException } from '../api/client.ts'
import {
  CEILING_LABEL,
  DEFAULT_PRIME_SHARE,
  MORTGAGE_PLAN_FORM,
  OPENING_AMOUNT_INVALID,
  TERM_BOX_LABEL,
  termOutOfRange,
  termRange,
} from './copy.ts'
import { MortgagePlanForm } from './MortgagePlanForm.tsx'

function show(onSubmit = vi.fn().mockResolvedValue(true)) {
  render(<MortgagePlanForm hidden={false} live initialAmount={null} onSubmit={onSubmit} />)
  return onSubmit
}

const amountBox = () => screen.getByLabelText(MORTGAGE_PLAN_FORM.amount)
const shareBox = () => screen.getByLabelText(MORTGAGE_PLAN_FORM.primeShare)
const send = () => screen.getByRole('button', { name: MORTGAGE_PLAN_FORM.submit })

async function chooseTerm(months: string) {
  await userEvent.click(screen.getByRole('radio', { name: TERM_BOX_LABEL }))
  await userEvent.type(screen.getByRole('textbox', { name: TERM_BOX_LABEL }), months)
}

test('the form starts at a third in prime and sends the amount, share and term', async () => {
  const onSubmit = show()
  expect(shareBox()).toHaveValue(DEFAULT_PRIME_SHARE)
  expect(send()).toBeDisabled()

  await userEvent.type(amountBox(), '900000')
  await chooseTerm('240')
  await userEvent.click(send())

  expect(amountBox()).toHaveValue('900,000')
  expect(onSubmit).toHaveBeenCalledWith({
    amount: '900000',
    prime_share: '33.33',
    term_months: 240,
  })
})

test('a largest payment is sent in place of a term', async () => {
  const onSubmit = show()

  await userEvent.type(amountBox(), '900000')
  expect(send()).toBeDisabled()
  await userEvent.type(screen.getByRole('textbox', { name: CEILING_LABEL }), '6000')
  await userEvent.clear(shareBox())
  await userEvent.type(shareBox(), '0')
  await userEvent.click(send())

  expect(onSubmit).toHaveBeenCalledWith({
    amount: '900000',
    prime_share: '0',
    payment_limit: '6000',
  })
})

test.each(['66.67', '33.333', '-1', '', 'שליש'])(
  'a prime share of "%s" is refused and nothing is sent',
  async (share) => {
    const onSubmit = show()
    await userEvent.type(amountBox(), '900000')
    await chooseTerm('240')
    await userEvent.clear(shareBox())
    if (share !== '') await userEvent.type(shareBox(), share)

    await userEvent.click(send())

    expect(screen.getByText(MORTGAGE_PLAN_FORM.primeShareInvalid)).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  },
)

test('the largest prime share the Bank of Israel allows is sent', async () => {
  const onSubmit = show()
  await userEvent.type(amountBox(), '900000')
  await chooseTerm('240')
  await userEvent.clear(shareBox())
  await userEvent.type(shareBox(), '66.66')

  await userEvent.click(send())

  expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ prime_share: '66.66' }))
})

test('a term outside a mortgage track’s is refused and nothing is sent', async () => {
  const onSubmit = show()
  await userEvent.type(amountBox(), '900000')
  await chooseTerm('361')

  await userEvent.click(send())

  expect(screen.getByText(termOutOfRange(termRange(true)))).toBeInTheDocument()
  expect(onSubmit).not.toHaveBeenCalled()
})

test('an amount out of range is marked once its box is left, and cannot be sent', async () => {
  show()

  await userEvent.type(amountBox(), '5000')
  await userEvent.tab()

  expect(screen.getByText(OPENING_AMOUNT_INVALID)).toBeInTheDocument()
  expect(send()).toBeDisabled()
})

test('a plan the server refuses says why in the form, which stays open', async () => {
  const onSubmit = show(vi.fn().mockRejectedValue(new ApiException(422, 'a track under 1,000')))
  await userEvent.type(amountBox(), '10000')
  await chooseTerm('240')
  await userEvent.clear(shareBox())
  await userEvent.type(shareBox(), '5')

  await userEvent.click(send())

  expect(await screen.findByText(MORTGAGE_PLAN_FORM.refused)).toBeInTheDocument()
  expect(onSubmit).toHaveBeenCalled()
  expect(send()).toBeEnabled()
})

test('the form is disabled while it is not live', () => {
  render(<MortgagePlanForm hidden={false} live={false} initialAmount={null} onSubmit={vi.fn()} />)

  expect(amountBox()).toBeDisabled()
  expect(send()).toBeDisabled()
})
