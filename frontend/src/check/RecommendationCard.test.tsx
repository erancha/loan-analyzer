import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, test, vi } from 'vitest'
import type { CheckEvent } from '../api/types.ts'
import { OFFER_SOURCES } from '../copy.ts'
import {
  awaitingAvis,
  offerAwaiting,
  ceilingSet,
  optionFixed36,
  optionGrace,
  optionOfferFixed,
  optionPrime36,
  takenConfirmed,
  loanSet,
  exampleBalloon,
  exampleRegular,
  optionBalloon,
  optionBalloonDearer,
  optionRegular,
  optionRegularDearer,
  recommendationPrime,
  REFERENCE_DECISION,
  rollingRecommended,
  rollingSet,
  withSeq,
} from '../test/fixtures.ts'
import { buildCard, buildRollingCard } from './card.ts'
import { initialState, reduce } from './events.ts'
import {
  RecommendationCard as Card,
  RollingRecommendationCard,
  revealNextStep,
} from './RecommendationCard.tsx'
import {
  AWAITING_ONLY,
  EMPTY_CARD,
  EXAMPLES_NOTE,
  RANGE_HINT,
  TO_SCHEDULE,
  awaitingNote,
} from './copy.ts'
import type { ComponentProps } from 'react'
import { restoreScrollIntoView, stubScrollIntoView } from '../test/scrollIntoView.ts'
import { wholeText } from '../test/wholeText.ts'

function modelOf(...events: CheckEvent[]) {
  return buildCard(events.reduce(reduce, initialState))
}

const reference = modelOf(optionPrime36, optionFixed36, recommendationPrime, optionOfferFixed)

type CardProps = ComponentProps<typeof Card>

/** The card with the requests of a taken loan closed, unless a test passes them. */
function RecommendationCard(
  props: Omit<CardProps, 'onTake' | 'onWithdraw'> & Partial<Pick<CardProps, 'onTake' | 'onWithdraw'>>,
) {
  return <Card onTake={null} onWithdraw={null} {...props} />
}

test('the reference model shows the decision and both labelled options', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.getByText(wholeText(REFERENCE_DECISION)).closest('.decision')).toHaveTextContent(
    'מה מחפשים',
  )

  const preferred = screen.getByText('מועדפת').closest('article')!
  expect(preferred).toHaveClass('option', 'option-preferred')
  expect(within(preferred).getByText(wholeText('904 ₪ בחודש'))).toBeInTheDocument()
  expect(within(preferred).getByText('עד ~955 ₪ אם הריבית תעלה כמו ב-2022–2025')).toHaveClass(
    'chip',
    'chip-amber',
  )

  const alternative = screen.getByText('חלופה').closest('article')!
  expect(alternative).not.toHaveClass('option-preferred')
  const fixed = within(alternative).getByText('תשלום חודשי שווה').closest('.chip')!
  expect(fixed).toHaveClass('chip-green')
  expect(fixed).not.toHaveAttribute('title')
  const [pin, equal] = fixed.querySelectorAll('.chip-mark')
  expect(pin.getAttribute('title')).toMatch(/^התשלום ידוע מראש לכל תקופת ההלוואה/)
  expect(equal).toHaveAttribute('title', 'אותו סכום בדיוק בכל חודש, מובטח לכל תקופת ההלוואה.')
  expect(fixed.querySelectorAll('svg')).toHaveLength(2)
  const moving = within(preferred).getByText('תשלום חודשי שווה').closest('.chip')!
  expect(moving).not.toHaveAttribute('title')
  expect(moving.querySelector('svg')).toBeNull()
})

test("a method's name and its chip's words each offer to ask how the methods differ", async () => {
  const onAskMethods = vi.fn()
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={onAskMethods} />)
  const preferred = screen.getByText('מועדפת').closest('article')!
  const link = 'מה ההבדל בין שפיצר לקרן שווה? לשאול בשיחה'
  expect(within(preferred).queryByRole('button', { name: link })).not.toBeInTheDocument()

  for (const words of ['שפיצר', 'תשלום חודשי שווה']) {
    await userEvent.click(within(preferred).getByRole('button', { name: words }))
    await userEvent.click(within(preferred).getByRole('button', { name: link }))
    expect(within(preferred).queryByRole('button', { name: link })).not.toBeInTheDocument()
  }
  expect(onAskMethods).toHaveBeenCalledTimes(2)
})

test('the link that asks about the methods takes no click while the check takes no request', async () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  const preferred = screen.getByText('מועדפת').closest('article')!
  await userEvent.click(within(preferred).getByRole('button', { name: 'שפיצר' }))
  expect(
    within(preferred).getByRole('button', { name: 'מה ההבדל בין שפיצר לקרן שווה? לשאול בשיחה' }),
  ).toBeDisabled()
})

test('a recommendation above the ceiling says so in red; one that fits has no such line', () => {
  const above = {
    ...recommendationPrime,
    data: { ...recommendationPrime.data, payment_ceiling: '900' },
  }
  const ceiling: CheckEvent = {
    type: 'ceiling.set',
    data: { payment_ceiling: '900', ceiling_source: 'stated' },
    seq: 9,
  }
  render(
    <RecommendationCard
      model={modelOf(optionPrime36, optionFixed36, above, ceiling)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  expect(screen.getByText('מעל התקרה שלך: 904 ₪ מול 900 ₪')).toHaveClass('ceiling-alert')
})

test('only a payment today above the ceiling is marked red', () => {
  const ceiling: CheckEvent = {
    type: 'ceiling.set',
    data: { payment_ceiling: '905', ceiling_source: 'stated' },
    seq: 9,
  }
  const { container } = render(
    <RecommendationCard
      model={modelOf(optionPrime36, optionFixed36, recommendationPrime, ceiling)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  const marked = [...container.querySelectorAll('.option-payment.above-ceiling')]
  expect(marked.map((payment) => [payment.textContent, payment.getAttribute('title')])).toEqual([
    ['907 ₪ בחודש', 'מעל התקרה שלך: 907 ₪ מול 905 ₪'],
  ])
})

test('a recommendation that fits its ceiling shows no red line', () => {
  const { container } = render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  expect(container.querySelector('.ceiling-alert')).toBeNull()
})

test('options outside the recommendation sit in their titled group', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  const group = screen.getByRole('region', { name: 'הצעות חדשות, עוד לא נכללו בהמלצה' })
  expect(within(group).getByText('הצעה מבנק הפועלים · 02.11.2026')).toHaveClass(
    'chip',
    'chip-lender',
  )
})

test('a real offer shows its price under its payment, and an example does not', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  const offer = screen.getByRole('region', { name: 'הצעות חדשות, עוד לא נכללו בהמלצה' })
  expect(within(offer).getByText(wholeText('ריבית: כ-3,040 ₪ על 29,000 ₪'))).toHaveClass(
    'option-price',
  )
  expect(
    within(offer).getByText(
      wholeText('6.9% היום — מתחת לריבית הממוצעת בבנקים להלוואה צרכנית, כ-7.9% (נכון ל-08/2026)'),
    ),
  ).toHaveClass('option-price')
  // The interest sum and both rates take the colour of interest; the loan amount stays a value.
  const purple = Array.from(offer.querySelectorAll('.option-price .interest-value'))
  expect(purple.map((value) => value.textContent)).toEqual(['3,040 ₪', '6.9%', '7.9%'])
  const example = screen.getByText('מועדפת').closest('article')!
  expect(example.querySelector('.option-price')).toBeNull()
})

test('the reasoning stands apart from the figures', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.getByText(recommendationPrime.data.reasoning)).toHaveClass('reasoning')
  expect(screen.getByText(recommendationPrime.data.reasoning)).toHaveTextContent(/^למה המועדפת: /)
})

test('the reasoning of a single option has no lead naming a preferred one', () => {
  const only: CheckEvent = {
    ...recommendationPrime,
    seq: 9,
    data: { ...recommendationPrime.data, preferred: optionOfferFixed.data, alternative: null },
  }
  render(
    <RecommendationCard
      model={modelOf(optionOfferFixed, only)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  const reasoning = screen.getByText(recommendationPrime.data.reasoning)
  expect(reasoning).toHaveClass('reasoning')
  expect(reasoning.textContent).toBe(recommendationPrime.data.reasoning)
})

test('the fold is open and lists totals; it can be closed', async () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  const fold = screen.getByText('סך התשלומים לכל אפשרות').closest('details')!
  expect(fold).toHaveAttribute('open')
  const rows = within(fold).getAllByRole('row').map((row) => row.textContent)
  expect(rows).toHaveLength(4)
  expect(within(fold).getByRole('columnheader', { name: 'סה"כ תשלומים בתנאי היום' }))
    .toBeInTheDocument()
  expect(within(fold).getByRole('columnheader', { name: 'טווח בתרחישים' })).toBeInTheDocument()
  expect(rows[1]).toContain('32,547 ₪')
  expect(rows[1]).toContain('32,432 עד 34,026 ₪')
  expect(rows[1]).not.toContain('תקופות מהעבר')
  expect(within(fold).getByTitle('לפי 85 תקופות מהעבר')).toHaveTextContent('32,432 עד 34,026 ₪')
  expect(within(fold).getByRole('columnheader', { name: 'טווח בתרחישים' })).toHaveAttribute(
    'title',
    RANGE_HINT,
  )
  expect(rows[2]).toContain('32,667 ₪—')
  const rowHeaders = within(fold).getAllByRole('rowheader')
  expect(rowHeaders[0]).toHaveTextContent('דוגמא')
  expect(rowHeaders[0]).not.toHaveTextContent('לפי ריבית ממוצעת בבנקים')
  expect(rowHeaders[2]).toHaveTextContent('הצעה מבנק הפועלים · 02.11.2026')

  await userEvent.click(screen.getByText('סך התשלומים לכל אפשרות'))
  expect(fold).not.toHaveAttribute('open')
})

test("the fold names a pension fund's example by its terms, unlike a bank average one", () => {
  const track = { ...optionFixed36.data.loan.tracks[0], annual_rate: 4, cpi_linked: true }
  const pension = {
    ...optionFixed36,
    data: { ...optionFixed36.data, loan: { tracks: [track] } },
  }
  const model = modelOf(optionPrime36, pension, recommendationPrime, optionOfferFixed)
  render(<RecommendationCard model={model} onShowSchedule={null} onAskMethods={null} />)
  const fold = screen.getByText('סך התשלומים לכל אפשרות').closest('details')!
  const named = within(fold)
    .getAllByRole('rowheader')
    .filter((header) => header.textContent.includes('לפי תנאים שקרן פנסיה מפרסמת לעמיתיה'))
  expect(named).toHaveLength(1)
})

test("a regular loan's whole balloon is named the same way", async () => {
  render(
    <RecommendationCard
      model={modelOf(optionBalloon)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  const track = document.querySelector<HTMLElement>('.option-track')!
  expect(track).toHaveTextContent(/בלון, 48 חודשים$/)
  await userEvent.click(within(track).getByRole('button', { name: 'בלון' }))
  expect(screen.getByRole('tooltip')).toHaveTextContent('תשלום הקרן כולה נדחה לסוף ההלוואה')
})

test('a total today past 5% above the cheapest one is marked, with its gap in words', () => {
  const dear = { ...optionFixed36, data: { ...optionFixed36.data } }
  dear.data.figures = { ...dear.data.figures, total_paid: '34200.00' }
  const model = modelOf(optionPrime36, dear, recommendationPrime)
  render(<RecommendationCard model={model} onShowSchedule={vi.fn()} onAskMethods={null} />)
  const [, prime, fixed] = screen.getAllByRole('row')
  const fixedToday = within(fixed).getAllByRole('cell')[0]
  expect(fixedToday).toHaveClass('total-gap-large')
  expect(fixedToday).toHaveAttribute('title', 'יקר ביותר מ-5% מסך התשלומים הזול ביותר בתנאי היום')
  for (const cell of within(prime).getAllByRole('cell')) {
    expect(cell.className).not.toMatch(/total-gap/)
  }
})

test('a recommendation on examples names every source of real offers and what to ask them', () => {
  render(
    <RecommendationCard
      model={modelOf(optionPrime36, optionFixed36, recommendationPrime)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  const next = screen.getByRole('heading', { name: 'מה הלאה' }).closest('section')
  expect(next).toHaveTextContent(OFFER_SOURCES)
  expect(next).toHaveTextContent('"קיבלתי הצעה"')
  expect(next).toHaveTextContent('בכל הצעה כדאי לבקש')
})

test('options before a recommendation show without a decision or fold', () => {
  render(<RecommendationCard model={modelOf(optionPrime36)} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.getByRole('region', { name: 'האפשרויות שנבדקו' })).toBeInTheDocument()
  expect(screen.queryByText('סך התשלומים לכל אפשרות')).not.toBeInTheDocument()
  expect(screen.queryByText('מועדפת')).not.toBeInTheDocument()
})

test('no options: the empty line', () => {
  render(<RecommendationCard model={modelOf()} onShowSchedule={null} onAskMethods={null} />)
  expect(
    screen.getByText('ההמלצה תופיע כאן אחרי שנכיר את ההלוואה.'),
  ).toBeInTheDocument()
})

test('a sample option carries a chip saying so and a real offer does not', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)

  const offer = screen.getAllByText('הצעה מבנק הפועלים · 02.11.2026')[0].closest('article')!
  expect(within(offer).queryByText('דוגמא')).not.toBeInTheDocument()
  const chips = screen.getAllByText('דוגמא').filter((chip) => chip.closest('article') !== null)
  expect(chips).toHaveLength(2)
  expect(chips[0]).toHaveClass('chip', 'chip-example')
  expect(chips[0].closest('article')).toHaveClass('option-example')
  expect(offer).not.toHaveClass('option-example')
})

test('a sample carries its chip in the totals table too, and a real offer does not', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  const rowHeaders = within(screen.getByRole('table')).getAllByRole('rowheader')

  expect(rowHeaders.map((header) => within(header).queryByText('דוגמא') !== null)).toEqual([
    true,
    true,
    false,
  ])
  expect(within(rowHeaders[0]).getByText('דוגמא')).toHaveClass('chip', 'chip-example')
})

test('a line above the options says what a sample is, once, only when one is shown', () => {
  const { unmount } = render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.getAllByText(EXAMPLES_NOTE)).toHaveLength(1)
  unmount()

  render(<RecommendationCard model={modelOf(optionOfferFixed)} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.queryByText(EXAMPLES_NOTE)).not.toBeInTheDocument()
})

test('the card names no cushion, down payment or safety margin', () => {
  const { container } = render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  expect(container.textContent).not.toMatch(/כרית|מקדמה|בטחון/)
})

test('the next-step title flashes while the recommendation rests on examples', () => {
  render(
    <RecommendationCard
      model={modelOf(optionPrime36, optionFixed36, recommendationPrime)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  expect(screen.getByRole('heading', { name: 'מה הלאה' })).toHaveClass('attention-flash')
})

test('no next step once the card shows a real offer', () => {
  const recommendationOffer = withSeq(
    {
      ...recommendationPrime,
      data: { ...recommendationPrime.data, preferred: optionOfferFixed.data, alternative: null },
    },
    8,
  )
  const { unmount } = render(
    <RecommendationCard
      model={modelOf(optionOfferFixed, recommendationOffer)}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  expect(screen.queryByRole('heading', { name: 'מה הלאה' })).not.toBeInTheDocument()
  unmount()

  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.queryByRole('heading', { name: 'מה הלאה' })).not.toBeInTheDocument()
})

test('a check whose only offers await shows the awaiting line in place of a recommendation', () => {
  render(
    <RecommendationCard
      model={modelOf(offerAwaiting(1, awaitingAvis))}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  expect(screen.getByText(AWAITING_ONLY)).toBeInTheDocument()
  expect(screen.queryByText(EMPTY_CARD)).not.toBeInTheDocument()
})

test('awaiting offers are noted under the options of a recommendation', () => {
  render(
    <RecommendationCard
      model={modelOf(
        optionPrime36,
        optionFixed36,
        recommendationPrime,
        offerAwaiting(20, awaitingAvis),
      )}
      onShowSchedule={null}
      onAskMethods={null}
    />,
  )
  const note = screen.getByText(awaitingNote(awaitingAvis.lender))
  expect(note).toHaveClass('awaiting-note')
  expect(screen.queryByText(AWAITING_ONLY)).not.toBeInTheDocument()
  expect(
    screen.getByText('חלופה').closest('article')!.compareDocumentPosition(note) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy()
  expect(
    note.compareDocumentPosition(screen.getByText(recommendationPrime.data.reasoning)) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy()
})

test('a check with nothing shows the empty card', () => {
  render(<RecommendationCard model={modelOf()} onShowSchedule={null} onAskMethods={null} />)
  expect(screen.getByText(EMPTY_CARD)).toBeInTheDocument()
})

test("each option's total in the table is a link that asks for that option's schedule", async () => {
  const onShowSchedule = vi.fn()
  render(<RecommendationCard model={reference} onShowSchedule={onShowSchedule} onAskMethods={null} />)
  const totals = screen.getAllByTitle(TO_SCHEDULE)

  await userEvent.click(totals[1])

  expect(totals).toHaveLength(3)
  for (const total of totals) expect(total).toHaveClass('underline-link')
  expect(onShowSchedule).toHaveBeenCalledWith(expect.objectContaining({ id: 'fixed-36' }))
})

test("a mortgage track's option cards each end with a total that opens the schedule", async () => {
  const onShowSchedule = vi.fn()
  const model = { ...reference, reasoning: null, fold: null, totalOnOptions: true }
  render(<RecommendationCard model={model} onShowSchedule={onShowSchedule} onAskMethods={null} />)
  const totals = screen.getAllByTitle(TO_SCHEDULE)

  await userEvent.click(totals[1])

  expect(totals).toHaveLength(3)
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  expect(totals[0].closest('article')).not.toBeNull()
  expect(totals[0].parentElement).toHaveTextContent(/^סה"כ תשלומים בתנאי היום: /)
  expect(onShowSchedule).toHaveBeenCalledWith(expect.objectContaining({ id: 'fixed-36' }))
})

test('the totals take no click while the check takes no request', () => {
  render(<RecommendationCard model={reference} onShowSchedule={null} onAskMethods={null} />)

  for (const total of screen.getAllByTitle(TO_SCHEDULE)) expect(total).toBeDisabled()
})

describe("a grace option's payment line", () => {
  // A prime loan of 60,000 with 12 grace months, by the figures of its two payments.
  const option = {
    ...optionGrace,
    data: {
      ...optionGrace.data,
      figures: {
        ...optionGrace.data.figures,
        first_payment: '287.50',
        payment_after_grace: '2651.70',
      },
    },
  }

  const paymentLine = (payment_ceiling: string) => {
    const ceiling: CheckEvent = {
      ...ceilingSet,
      seq: 11,
      data: { ...ceilingSet.data, payment_ceiling },
    }
    const { container } = render(
      <RecommendationCard
        model={modelOf(option, ceiling)}
        onShowSchedule={null}
        onAskMethods={null}
      />,
    )
    return container.querySelector('.option-payment')!
  }

  // The values the red rule of global.css reaches.
  const redValues = (line: Element) =>
    line.matches('.above-ceiling')
      ? [...line.querySelectorAll(':scope > .reply-value')].map((value) => value.textContent)
      : []

  test('reads the later payment, then the grace payment in parentheses', () => {
    const line = paymentLine('3000')
    expect(line.textContent).toBe('2,652 ₪ בחודש (288 ₪ ב-12 החודשים הראשונים)')
    expect(redValues(line)).toEqual([])
    expect(screen.queryByText(/ומהחודש/)).not.toBeInTheDocument()
  })

  test('marks the later payment alone when it is above the ceiling', () => {
    const line = paymentLine('2000')
    expect(redValues(line)).toEqual(['2,652 ₪'])
    expect(line).toHaveAttribute('title', 'מעל התקרה שלך: 2,652 ₪ מול 2,000 ₪')
  })
})

describe("a rolling check's card", () => {
  function renderRolling(events: CheckEvent[], onShowSchedule = vi.fn()) {
    const state = [rollingSet, ...events].reduce(reduce, initialState)
    const { container } = render(
      <RollingRecommendationCard
        model={buildRollingCard(state)}
        onShowSchedule={onShowSchedule}
        onAskMethods={null}
      />,
    )
    return container.querySelector<HTMLElement>('.card')!
  }

  const recommended: CheckEvent = {
    ...rollingRecommended,
    data: {
      ...rollingRecommended.data,
      regular: { preferred: 'rolling-regular', alternative: 'rolling-regular-2' },
      balloon: { preferred: 'rolling-balloon', alternative: 'rolling-balloon-2' },
      payment_ceiling: '1500',
    },
    seq: 10,
  }
  const ceiling: CheckEvent = {
    ...ceilingSet,
    data: { ...ceilingSet.data, payment_ceiling: '1500' },
    seq: 9,
  }
  const compared = [
    optionRegular,
    optionBalloon,
    optionRegularDearer,
    optionBalloonDearer,
    ceiling,
    recommended,
  ]

  test('opens with the plan, the sum in the colour of values and the ceiling line in red', () => {
    const decision = renderRolling(compared).querySelector<HTMLElement>('.decision')!
    expect(decision).toHaveTextContent('מה מחפשים')
    expect(decision).toHaveTextContent('נשארים בידך 50,000 ₪, ההון העצמי איתו התחלת.')
    const sum = within(decision).getByText(wholeText('ביחד: 1,582 ₪ בחודש.'))
    expect(within(sum).getByText('1,582 ₪')).toHaveClass('reply-value')
    const note = within(decision).getByText('מעל התקרה שלך: 1,582 ₪ מול 1,500 ₪')
    expect(note).toHaveClass('ceiling-alert')
    expect(note.querySelector('.reply-value')).toBeNull()
    expect(decision).toHaveTextContent('החזר חודשי מרבי: 1,500 ₪')
  })

  test('shows the offers of each part in its own named group, then why they are preferred', () => {
    const card = renderRolling(compared)
    for (const name of ['הלוואה רגילה · 60,000 ₪', 'הלוואת בלון · 40,000 ₪']) {
      const options = within(screen.getByRole('region', { name })).getAllByRole('article')
      expect(options.map((o) => o.querySelector('.option-label')!.textContent)).toEqual([
        'מועדפת',
        'חלופה',
      ])
      expect(options[0]).toHaveClass('option-preferred')
      expect(options[1]).not.toHaveClass('option-preferred')
    }
    expect(card.querySelector('.reasoning')).toHaveTextContent(
      `למה המועדפת: ${rollingRecommended.data.reasoning}`,
    )
    expect(card.querySelector('.next-step')).toBeNull()
    expect(card).not.toHaveTextContent('דוגמא')
  })

  test('ends its figures with the two preferred offers together', async () => {
    const onShowSchedule = vi.fn()
    renderRolling(compared, onShowSchedule)
    const rows = within(screen.getByRole('table')).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(5)
    const last = rows.at(-1)!
    expect(last).toHaveClass('totals-together')
    expect(last).toHaveTextContent('שתי המועדפות יחד')
    expect(within(last).getByText('115,924 ₪')).toHaveClass('interest-value')
    expect(within(last).queryByRole('button')).not.toBeInTheDocument()

    await userEvent.click(within(rows[2]).getByTitle(TO_SCHEDULE))
    expect(onShowSchedule).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ id: 'rolling-balloon' }),
    )
  })

  test("says what a whole balloon defers in a tooltip on its word, on the card and in the fold", async () => {
    renderRolling(compared)
    const card = within(screen.getByRole('region', { name: 'הלוואת בלון · 40,000 ₪' }))
    const [option] = card.getAllByRole('article')
    const table = within(screen.getByRole('table'))
    expect(option.querySelector('.option-track')).toHaveTextContent(/בלון, 48 חודשים$/)
    expect(table.getAllByRole('button', { name: 'בלון' })).toHaveLength(2)

    for (const words of [option, table.getAllByRole('row')[3]]) {
      expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()
      await userEvent.click(within(words).getByRole('button', { name: 'בלון' }))
      expect(screen.getByRole('tooltip')).toHaveTextContent('תשלום הקרן כולה נדחה לסוף ההלוואה')
      await userEvent.keyboard('{Escape}')
    }
    expect(document.body).not.toHaveTextContent('(הקרן כולה')
  })

  test('the opening reply leads to the next step, and once an offer hides it to the decision', async () => {
    const scrolled = stubScrollIntoView()
    try {
      const shown = renderRolling([exampleRegular, exampleBalloon])
      revealNextStep()
      await vi.waitFor(() => expect(scrolled).toHaveBeenCalledOnce())
      expect(scrolled.mock.contexts[0]).toBe(shown.querySelector('.next-step'))
      cleanup()

      const offered = renderRolling(compared)
      expect(offered.querySelector('.next-step')).toBeNull()
      revealNextStep()
      await vi.waitFor(() => expect(scrolled).toHaveBeenCalledTimes(2))
      const decision = offered.querySelector('.decision')
      expect(scrolled.mock.contexts[1]).toBe(decision)
      expect(decision).toHaveClass('card-focus')
    } finally {
      restoreScrollIntoView()
    }
  })

  test('before any offer, shows an example per part and the next step', () => {
    const card = renderRolling([exampleRegular, exampleBalloon])
    const options = within(card).getAllByRole('article')
    expect(options).toHaveLength(2)
    for (const option of options) {
      expect(option).toHaveClass('option-example')
      expect(option).not.toHaveClass('option-preferred')
      expect(within(option).getByText('דוגמא')).toHaveClass('chip-example')
    }
    expect(card).toHaveTextContent(EXAMPLES_NOTE)
    const step = card.querySelector('.next-step')!
    expect(step).toHaveTextContent('הצעד הבא')
    expect(step).toHaveTextContent('לבקש מגורמים מממנים שתי הצעות ל-48 חודשים')
    expect(card.querySelector('.reasoning')).toBeNull()
    expect(card.querySelector('.totals-together')).toBeNull()
  })
})

describe('the loan the person took', () => {
  const offers = [loanSet, optionOfferFixed] as CheckEvent[]

  test('a real offer ends with the link that reports it as taken, an example with none', async () => {
    const onTake = vi.fn()
    const model = buildCard([...offers, optionPrime36].reduce(reduce, initialState))
    render(
      <RecommendationCard model={model} onShowSchedule={null} onAskMethods={null} onTake={onTake} />,
    )

    const links = screen.getAllByRole('button', { name: 'סימון כהלוואה שנלקחה' })
    expect(links).toHaveLength(1)
    await userEvent.click(links[0])
    expect(onTake).toHaveBeenCalledWith(expect.objectContaining({ id: 'offer-hapoalim' }))
  })

  test('a taken loan keeps the comparison table, with the way to each schedule', async () => {
    const onShowSchedule = vi.fn()
    const model = modelOf(
      optionPrime36,
      optionFixed36,
      recommendationPrime,
      optionOfferFixed,
      takenConfirmed(9, '2026-10-01', false),
    )
    render(
      <RecommendationCard
        model={model}
        onShowSchedule={onShowSchedule}
        onAskMethods={null}
        onWithdraw={null}
      />,
    )

    const table = document.querySelector('table.totals') as HTMLElement
    expect(within(table).getAllByRole('row')).toHaveLength(4)
    await userEvent.click(within(table).getAllByRole('button')[0])
    expect(onShowSchedule).toHaveBeenCalledOnce()
  })

  test('once confirmed, the card shows the loan under its chip and takes the report back', async () => {
    const onWithdraw = vi.fn()
    const model = buildCard(
      [...offers, takenConfirmed(9, '2026-10-01', true)].reduce(reduce, initialState),
    )
    render(
      <RecommendationCard
        model={model}
        onShowSchedule={null}
        onAskMethods={null}
        onWithdraw={onWithdraw}
      />,
    )

    expect(screen.getByRole('heading', { name: 'ההלוואה שלי' })).toBeInTheDocument()
    expect(screen.getByText('הלוואה נלקחה').closest('.option')).toHaveClass('option-taken')
    expect(screen.getByText(/אושרה בתנאים אחרים/)).toHaveClass('taken-differs')
    expect(screen.queryByRole('button', { name: 'סימון כהלוואה שנלקחה' })).not.toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('button', { name: 'ביטול הסימון "הלוואה נלקחה": חזרה להשוואה' }),
    )
    expect(onWithdraw).toHaveBeenCalledOnce()
  })

  test('a loan whose payments all fell due carries the ended mark and no way back', () => {
    const model = buildCard(
      [...offers, takenConfirmed(9, '2010-10-01', true)].reduce(reduce, initialState),
    )
    render(
      <RecommendationCard
        model={model}
        onShowSchedule={null}
        onAskMethods={null}
        onWithdraw={vi.fn()}
      />,
    )

    const mark = screen.getByText('הלוואה הסתיימה')
    expect(mark).toHaveClass('chip-taken', 'chip-ended')
    expect(mark.querySelectorAll('.icon')).toHaveLength(2)
    expect(screen.queryByText('הלוואה נלקחה')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /ביטול הסימון/ })).not.toBeInTheDocument()
  })
})
