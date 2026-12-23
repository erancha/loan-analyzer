import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { stubScrollIntoView, restoreScrollIntoView } from '../test/scrollIntoView.ts'
import { INPUT_LABEL } from '../check/copy.ts'
import { fillBox } from './fillBox.ts'
import { awaitGesture, releasePage } from './gate.ts'

beforeEach(() => {
  stubScrollIntoView()
  vi.stubGlobal('matchMedia', () => ({ matches: false }))
})
afterEach(() => {
  releasePage()
  // A wait a test leaves open keeps what it laid over the page.
  for (const laid of document.querySelectorAll('.demo-tap, .demo-type-line, .demo-card-note')) {
    laid.remove()
  }
  restoreScrollIntoView()
  vi.unstubAllGlobals()
})

/** A gesture the demo waits on, with whether it has been made. */
function waiting(target: Parameters<typeof awaitGesture>[0], first = false) {
  const state = { made: false }
  const gesture = awaitGesture(target, first).then(() => {
    state.made = true
  })
  return { state, gesture }
}

/** Lets the gate find its control and settle a made gesture. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0))

function Form({ onSubmit, onOther }: { onSubmit: () => void; onOther?: () => void }) {
  return (
    <form
      className="offer-form"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit()
      }}
    >
      <input aria-label="שם" defaultValue="" />
      <input aria-label="אחר" defaultValue="" />
      <button type="button" onClick={onOther}>
        הוספה
      </button>
      <button type="button" aria-expanded="false">
        פרטים
      </button>
      <button type="submit">שליחה</button>
    </form>
  )
}

test('a click on the marked send button makes the gesture and never reaches the page', async () => {
  const onSubmit = vi.fn()
  render(<Form onSubmit={onSubmit} />)
  const { state, gesture } = waiting({ sends: '.offer-form' })
  await settle()
  const send = screen.getByRole('button', { name: 'שליחה' })
  expect(send).toHaveClass('demo-marked')

  fireEvent.click(send)
  await gesture

  expect(state.made).toBe(true)
  expect(onSubmit).not.toHaveBeenCalled()
  expect(send).not.toHaveClass('demo-marked')
})

test('the marked control waits under the yellow tap sign, which leaves with the gesture', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ sends: '.offer-form' })
  await settle()
  expect(document.querySelectorAll('.demo-tap.demo-tap-waiting')).toHaveLength(1)

  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  await gesture
  expect(document.querySelector('.demo-tap-waiting')).toBeNull()
})

test('the first key in the marked box makes the gesture and types nothing', async () => {
  render(<Form onSubmit={() => {}} />)
  const { state, gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  const box = screen.getByLabelText('שם')
  expect(box).toHaveClass('demo-marked')

  expect(fireEvent.keyDown(box, { key: 'a' })).toBe(false)
  await gesture
  expect(state.made).toBe(true)
})

test('once its first key is taken, the marked box loses focus, so later keys reach nothing', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  const box = screen.getByLabelText('שם')
  box.focus()

  fireEvent.keyDown(box, { key: 'a' })
  await gesture
  expect(box).not.toHaveFocus()
})

test('focus on another box while one is marked leaves it, and marks the marked one again', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  const other = screen.getByLabelText('אחר')

  other.focus()
  expect(other).not.toHaveFocus()
  expect(screen.getByLabelText('שם')).toHaveClass('demo-marked-again')
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('a paste into the marked box makes the gesture and pastes nothing', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()

  expect(fireEvent.paste(screen.getByLabelText('שם'))).toBe(false)
  await gesture
})

test('Enter in the marked box sends nothing and is no gesture', async () => {
  const onSubmit = vi.fn()
  render(<Form onSubmit={onSubmit} />)
  const { state, gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  const box = screen.getByLabelText('שם')

  expect(fireEvent.keyDown(box, { key: 'Enter' })).toBe(false)
  fireEvent.submit(box.closest('form') as HTMLFormElement)
  await settle()

  expect(onSubmit).not.toHaveBeenCalled()
  expect(state.made).toBe(false)
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('a gesture on another control changes nothing and marks the control again', async () => {
  const onOther = vi.fn()
  const onSubmit = vi.fn()
  render(<Form onSubmit={onSubmit} onOther={onOther} />)
  const { state, gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()

  fireEvent.click(screen.getByRole('button', { name: 'הוספה' }))
  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  expect(fireEvent.keyDown(screen.getByLabelText('אחר'), { key: 'a' })).toBe(false)
  await settle()

  expect(onOther).not.toHaveBeenCalled()
  expect(onSubmit).not.toHaveBeenCalled()
  expect(state.made).toBe(false)
  expect(screen.getByLabelText('שם')).toHaveClass('demo-marked-again')
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('what only shows more of the page stays free while the demo waits', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()

  expect(fireEvent.click(screen.getByRole('button', { name: 'פרטים' }))).toBe(true)
  expect(fireEvent.keyDown(screen.getByLabelText('אחר'), { key: 'Tab' })).toBe(true)
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('a tap that already holds its recorded state asks for no gesture', async () => {
  render(
    <div className="card">
      <input type="radio" name="reading" defaultChecked />
      <input type="radio" name="reading" />
    </div>,
  )
  const { gesture } = waiting({ tick: 0, within: '.card' })
  await gesture
})

test('a choice drawn as its label is marked on the label, whose click makes the gesture', async () => {
  const onChange = vi.fn()
  render(
    <div className="opening-card">
      <label className="opening-choice">
        <input type="radio" name="purpose" onChange={onChange} />
        רכב
      </label>
    </div>,
  )
  const { state, gesture } = waiting({ tick: 0, within: '.opening-card' })
  await settle()
  const label = screen.getByText('רכב')
  expect(label).toHaveClass('demo-marked')
  expect(screen.getByRole('radio')).not.toHaveClass('demo-marked')

  fireEvent.click(label)
  await gesture
  expect(state.made).toBe(true)
  // The replay ticks it, as when watched; the visitor's click never does.
  expect(onChange).not.toHaveBeenCalled()
  expect(label).not.toHaveClass('demo-marked')
})

test('a label that shows its checkbox waits under a sign over the checkbox, not its own middle', async () => {
  render(
    <div className="plan-form">
      <label className="plan-offer-toggle">
        <input type="checkbox" readOnly />
        יש לי הצעה מבנק
      </label>
    </div>,
  )
  const box = screen.getByRole<HTMLInputElement>('checkbox')
  const area = (left: number, width: number) => () => new DOMRect(left, 100, width, 16)
  box.getBoundingClientRect = area(300, 16)
  box.labels![0].getBoundingClientRect = area(0, 320)
  waiting({ tick: 0, within: '.plan-form' })
  await settle()
  expect(box.labels![0]).toHaveClass('demo-marked')
  expect(document.querySelector<HTMLElement>('.demo-tap-waiting')!.style.left).toBe('308px')
})

test('a marked box says a key types into it, or on a touch screen a tap, until the gesture', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  expect(screen.getByText('לחצו על מקש כלשהו כדי להקליד')).toHaveClass('demo-type-line')

  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
  expect(document.querySelector('.demo-type-line')).toBeNull()

  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }))
  const tapped = waiting({ box: 'שם', value: 'קרן' }).gesture
  await settle()
  expect(screen.getByText('הקישו כאן כדי להקליד')).toBeInTheDocument()
  fireEvent.click(screen.getByLabelText('שם'))
  await tapped
})

test('a marked button has no line, since the sign on it says to click', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ sends: '.offer-form' })
  await settle()
  expect(document.querySelector('.demo-type-line')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  await gesture
})

test('the first click of the replay says above its control that a click goes on', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ sends: '.offer-form' }, true)
  await settle()
  expect(screen.getByText('לחצו כאן כדי להמשיך')).toHaveClass('demo-type-line')

  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  await gesture
  expect(document.querySelector('.demo-type-line')).toBeNull()
})

test('a first gesture on a box keeps the line that a key types into it', async () => {
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' }, true)
  await settle()
  expect(screen.getByText('לחצו על מקש כלשהו כדי להקליד')).toBeInTheDocument()
  expect(screen.queryByText('לחצו כאן כדי להמשיך')).toBeNull()
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('on a computer the marked box holds the cursor, so a key needs no click first', async () => {
  render(<Form onSubmit={() => {}} />)
  const focus = vi.spyOn(screen.getByLabelText('שם'), 'focus')
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  expect(focus).toHaveBeenCalled()
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('on a touch screen the marked box takes no cursor, which would open the keyboard', async () => {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }))
  render(<Form onSubmit={() => {}} />)
  const focus = vi.spyOn(screen.getByLabelText('שם'), 'focus')
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  expect(focus).not.toHaveBeenCalled()
  fireEvent.click(screen.getByLabelText('שם'))
  await gesture
})

test('a click in the marked box makes the gesture, as its first key does', async () => {
  render(<Form onSubmit={() => {}} />)
  const { state, gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  fireEvent.click(screen.getByLabelText('שם'))
  await gesture
  expect(state.made).toBe(true)
})

function WithList({ onChange }: { onChange: () => void }) {
  return (
    <>
      <Form onSubmit={() => {}} />
      <select aria-label="איך מחזירים" defaultValue="שפיצר" onChange={onChange}>
        <option>שפיצר</option>
        <option>קרן שווה</option>
      </select>
    </>
  )
}

test("between waits a picker's change goes back too, while the replay's own choice holds", async () => {
  const onChange = vi.fn()
  render(<WithList onChange={onChange} />)
  const { gesture } = waiting({ sends: '.offer-form' })
  await settle()
  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  await gesture
  const list = screen.getByLabelText<HTMLSelectElement>('איך מחזירים')

  fireEvent.pointerDown(list)
  list.value = 'קרן שווה'
  fireEvent.change(list)
  expect(list.value).toBe('שפיצר')
  expect(onChange).not.toHaveBeenCalled()

  fillBox({ choose: 'איך מחזירים', value: 'קרן שווה' })
  expect(list.value).toBe('קרן שווה')
  expect(onChange).toHaveBeenCalledOnce()
  fireEvent.pointerDown(list)
  list.value = 'שפיצר'
  fireEvent.change(list)
  expect(list.value).toBe('קרן שווה')
})

test("between waits a click that would send is taken, while the replay's own click lands", async () => {
  const onSubmit = vi.fn()
  render(<Form onSubmit={onSubmit} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture

  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  expect(onSubmit).not.toHaveBeenCalled()
  fillBox({ press: 'שליחה', within: '.offer-form' })
  expect(onSubmit).toHaveBeenCalledOnce()
})

function WithChoiceBox({ onOpen, onPick }: { onOpen: () => void; onPick: () => void }) {
  return (
    <>
      <Form onSubmit={() => {}} />
      <span className="choice-box">
        <button type="button" role="combobox" aria-expanded="true" onClick={onOpen}>
          שפיצר
        </button>
        <ul role="listbox">
          <li role="option" aria-selected="false" onClick={onPick}>
            קרן שווה
          </li>
        </ul>
      </span>
    </>
  )
}

test('a box that opens a list of choices stays shut, and its choices change nothing', async () => {
  const onOpen = vi.fn()
  const onPick = vi.fn()
  render(<WithChoiceBox onOpen={onOpen} onPick={onPick} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  const opener = screen.getByRole('combobox')

  fireEvent.click(opener)
  fireEvent.click(screen.getByRole('option'))
  expect(fireEvent.keyDown(opener, { key: 'Enter' })).toBe(false)
  expect(onOpen).not.toHaveBeenCalled()
  expect(onPick).not.toHaveBeenCalled()
  expect(screen.getByLabelText('שם')).toHaveClass('demo-marked-again')

  fireEvent.keyDown(screen.getByLabelText('שם'), { key: 'a' })
  await gesture
})

test('a list changed by a picker the demo could not stop goes back to its value', async () => {
  const onChange = vi.fn()
  render(<WithList onChange={onChange} />)
  const { state, gesture } = waiting({ sends: '.offer-form' })
  await settle()
  const list = screen.getByLabelText<HTMLSelectElement>('איך מחזירים')

  fireEvent.pointerDown(list)
  list.value = 'קרן שווה'
  fireEvent.change(list)
  expect(list.value).toBe('שפיצר')
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'שליחה' })).toHaveClass('demo-marked-again')
  expect(state.made).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  await gesture
})

function ChatUnderTermCard() {
  return (
    <>
      <div className="bubble term-card">
        <input aria-label="החזר חודשי מרבי" />
      </div>
      <form className="chat-input">
        <textarea aria-label={INPUT_LABEL} />
        <button type="submit">שליחה</button>
      </form>
    </>
  )
}

test('from the chat box through its send, a note over an open term card says it can be left', async () => {
  render(<ChatUnderTermCard />)
  const note = () => document.querySelector('.demo-card-note')
  const typed = waiting({ box: INPUT_LABEL, value: 'הצעה' }).gesture
  await settle()
  expect(note()).toHaveTextContent(
    'אפשר להתעלם מהטופס בינתיים: כל עוד ההחזר המרבי או מספר החודשים עדיין לא הוחלטו',
  )
  fireEvent.keyDown(screen.getByLabelText(INPUT_LABEL), { key: 'a' })
  await typed
  expect(note()).not.toBeNull()

  const sent = waiting({ sends: '.chat-input' }).gesture
  await settle()
  expect(document.querySelectorAll('.demo-card-note')).toHaveLength(1)
  fireEvent.click(screen.getByRole('button', { name: 'שליחה' }))
  await sent
  expect(note()).not.toBeNull()

  const answered = waiting({ box: 'החזר חודשי מרבי', value: '3200' }).gesture
  await settle()
  expect(note()).toBeNull()
  fireEvent.keyDown(screen.getByLabelText('החזר חודשי מרבי'), { key: '3' })
  await answered
})

test('waiting on a box of the term card itself, no note covers the card', async () => {
  render(<ChatUnderTermCard />)
  const { gesture } = waiting({ box: 'החזר חודשי מרבי', value: '3200' })
  await settle()
  expect(document.querySelector('.demo-card-note')).toBeNull()
  fireEvent.keyDown(screen.getByLabelText('החזר חודשי מרבי'), { key: '3' })
  await gesture
})

test('on a touch screen a tap on the marked box keeps the keyboard closed', async () => {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }))
  render(<Form onSubmit={() => {}} />)
  const { gesture } = waiting({ box: 'שם', value: 'קרן' })
  await settle()
  const box = screen.getByLabelText('שם')
  expect(box).toHaveAttribute('inputmode', 'none')

  fireEvent.click(box)
  await gesture
  expect(box).not.toHaveAttribute('inputmode')
})

function Panes({ active }: { active: 'chat' | 'card' }) {
  return (
    <>
      <div className="tab-bar">
        <button type="button" role="tab">
          שיחה
        </button>
        <button type="button" role="tab">
          המלצה
        </button>
      </div>
      <div className="check-page" data-active-pane={active}>
        <section className="pane-chat">
          <div className="term-form">
            <button type="submit">אישור</button>
          </div>
        </section>
        <section className="pane-card" />
      </div>
    </>
  )
}

test('a control on another tab is reached through its marked tab button', async () => {
  const { rerender } = render(<Panes active="card" />)
  const { state, gesture } = waiting({ sends: '.term-form' })
  await settle()
  const tab = screen.getByRole('tab', { name: 'שיחה' })
  const send = screen.getByRole('button', { name: 'אישור' })
  expect(tab).toHaveClass('demo-marked')
  expect(send).not.toHaveClass('demo-marked')

  expect(fireEvent.click(tab)).toBe(true)
  rerender(<Panes active="chat" />)
  await vi.waitFor(() => expect(send).toHaveClass('demo-marked'))
  expect(tab).not.toHaveClass('demo-marked')
  expect(state.made).toBe(false)

  fireEvent.click(send)
  await gesture
})

test('a tab the demo does not wait on stays shut, and the waiting control is marked again', async () => {
  render(<Panes active="chat" />)
  const { state, gesture } = waiting({ sends: '.term-form' })
  await settle()
  const send = screen.getByRole('button', { name: 'אישור' })

  expect(fireEvent.click(screen.getByRole('tab', { name: 'המלצה' }))).toBe(false)
  expect(send).toHaveClass('demo-marked-again')
  expect(state.made).toBe(false)

  fireEvent.click(send)
  await gesture
})

test('on a wide screen, where the tab bar is hidden, a tab press asks for no gesture', async () => {
  render(<Panes active="card" />)
  ;(document.querySelector('.tab-bar') as HTMLElement).style.display = 'none'

  await waiting({ press: 'שיחה', within: '.tab-bar' }).gesture
  const { gesture } = waiting({ sends: '.term-form' })
  await settle()
  expect(screen.getByRole('button', { name: 'אישור' })).toHaveClass('demo-marked')
  fireEvent.click(screen.getByRole('button', { name: 'אישור' }))
  await gesture
})
