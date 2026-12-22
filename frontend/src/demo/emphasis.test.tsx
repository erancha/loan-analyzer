import { fireEvent, render } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { DEMO_SAVING } from '../copy.ts'
import { stubScrollIntoView, restoreScrollIntoView } from '../test/scrollIntoView.ts'
import type { Emphasis } from './backend.ts'
import { showEmphasis } from './emphasis.ts'

beforeEach(() => {
  stubScrollIntoView()
})
// The removal of each emphasis a test showed, since the circles live outside what it rendered.
let removals: (() => void)[] = []
afterEach(() => {
  for (const remove of removals) remove()
  removals = []
  restoreScrollIntoView()
  vi.useRealTimers()
})

/** Shows the emphasis, to be removed after the test. */
function show(emphasis: Emphasis) {
  const remove = showEmphasis(emphasis)
  removals.push(remove)
  return remove
}

/** Places the element at that box in the viewport. */
function placeAt(
  element: Element,
  box: { left: number; top: number; width: number; height: number },
) {
  element.getBoundingClientRect = () =>
    ({ ...box, right: box.left + box.width, bottom: box.top + box.height }) as DOMRect
}

/** The circle's box as the page places it. */
function boxOf(circle: Element) {
  const style = (circle as HTMLElement).style
  return [style.left, style.top, style.width, style.height]
}

/** The card's figures: two totals far above the cheapest and one near it, and the recommended
 * offer's interest, on the recommendation's tab; the tab bar shows when withTabs. */
function Page({ withTabs }: { withTabs: boolean }) {
  const [active, setActive] = useState(withTabs ? 'chat' : 'card')
  return (
    <>
      <div className="tab-bar" style={withTabs ? {} : { display: 'none' }}>
        <button type="button" onClick={() => setActive('chat')}>
          שיחה
        </button>
        <button type="button" onClick={() => setActive('card')}>
          המלצה
        </button>
      </div>
      <div className="check-page" data-active-pane={active}>
        <div className="pane-chat" />
        <div className="pane-card">
          <div className="card">
            <table className="totals">
              <tbody>
                <tr>
                  <td className="total-gap-large">191,401 ₪</td>
                  <td>170,874 ₪</td>
                  <td className="total-gap-large">185,000 ₪</td>
                </tr>
              </tbody>
            </table>
            <article className="option option-preferred">
              <p className="option-price offer-interest">ריבית 18,742 ₪</p>
            </article>
            <article className="option">
              <p className="option-price offer-interest">ריבית 41,401 ₪</p>
            </article>
          </div>
        </div>
      </div>
    </>
  )
}

/** Lets a tab's press render its pane, and the circles be placed. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0))

test('gap draws one circle per total marked as a large gap, sized to its cell plus a margin', async () => {
  render(<Page withTabs={false} />)
  const cells = document.querySelectorAll('.total-gap-large')
  placeAt(cells[0], { left: 100, top: 200, width: 80, height: 20 })
  placeAt(cells[1], { left: 300, top: 200, width: 80, height: 20 })
  show({ mark: 'gap' })
  await settle()
  const circles = document.querySelectorAll('.demo-circle-gap')
  expect(circles).toHaveLength(2)
  expect(boxOf(circles[0])).toEqual(['88px', '188px', '104px', '44px'])
  expect(boxOf(circles[1])).toEqual(['288px', '188px', '104px', '44px'])
})

test("saving circles the recommended offer's interest, with a popup that stays as long", async () => {
  vi.useFakeTimers()
  render(<Page withTabs={false} />)
  const remove = show({ mark: 'saving', amount: '2132' })
  await vi.advanceTimersByTimeAsync(0)
  expect(document.querySelectorAll('.demo-circle-saving')).toHaveLength(1)
  const popup = document.querySelector('.demo-popup')
  expect(popup).toHaveAttribute('role', 'status')
  expect(popup).toHaveTextContent(DEMO_SAVING('2,132'))
  await vi.advanceTimersByTimeAsync(60_000)
  expect(document.querySelector('.demo-popup')).not.toBeNull()
  remove()
  expect(document.querySelectorAll('.demo-circle-saving, .demo-popup')).toHaveLength(0)
})

test('a circle follows its figure when the page scrolls or resizes', async () => {
  render(<Page withTabs={false} />)
  const cell = document.querySelector('.total-gap-large') as HTMLElement
  placeAt(cell, { left: 100, top: 200, width: 80, height: 20 })
  show({ mark: 'gap' })
  await settle()
  const circle = document.querySelector('.demo-circle-gap') as Element
  placeAt(cell, { left: 100, top: 50, width: 80, height: 20 })
  fireEvent.scroll(document.querySelector('.pane-card') as Element)
  expect(boxOf(circle)[1]).toBe('38px')
  placeAt(cell, { left: 20, top: 50, width: 80, height: 20 })
  fireEvent(window, new Event('resize'))
  expect(boxOf(circle)[0]).toBe('8px')
})

test('a circle hides while its figure is hidden, and comes back with it after a click', async () => {
  render(<Page withTabs={false} />)
  const cell = document.querySelector('.total-gap-large') as HTMLElement
  placeAt(cell, { left: 100, top: 200, width: 80, height: 20 })
  show({ mark: 'gap' })
  await settle()
  const circle = document.querySelector('.demo-circle-gap') as HTMLElement

  // A pane the tab bar left shows nothing, so its figure has no box.
  placeAt(cell, { left: 0, top: 0, width: 0, height: 0 })
  fireEvent.click(document.body)
  await settle()
  expect(circle.style.visibility).toBe('hidden')
  placeAt(cell, { left: 100, top: 60, width: 80, height: 20 })
  fireEvent.click(document.body)
  await settle()
  expect(circle.style.visibility).toBe('')
  expect(boxOf(circle)[1]).toBe('48px')
})

test("on a phone, the figures are reached by pressing the recommendation's tab button", async () => {
  render(<Page withTabs />)
  show({ mark: 'gap' })
  await settle()
  expect(document.querySelector('.check-page')).toHaveAttribute('data-active-pane', 'card')
  expect(document.querySelectorAll('.demo-circle-gap')).toHaveLength(2)
})

test('the returned call removes every circle and popup it added', async () => {
  render(<Page withTabs={false} />)
  const removeGap = show({ mark: 'gap' })
  const removeSaving = show({ mark: 'saving', amount: '2132' })
  await settle()
  removeGap()
  removeSaving()
  expect(document.querySelectorAll('.demo-circle, .demo-popup')).toHaveLength(0)
})
