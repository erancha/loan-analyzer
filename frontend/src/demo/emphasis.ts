/**
 * The demo's circles around the figures a turn brought (showEmphasis): a red one around each total
 * that stands far above the cheapest, or a green one around the recommended offer's interest once
 * a shorter term lowered it, with a popup that says by how much.
 *
 * - Each circle is an ellipse drawn over the page, sized to its figure's box plus a margin, and
 *   placed again whenever the page or a pane scrolls, the window resizes or a click may have
 *   switched the pane; while its figure is hidden, so is the circle.
 * - The figures are brought into view first: on a phone, by pressing the recommendation's tab
 *   button, whose pane the page renders before the circles are placed.
 * - The popup stays as long as its circle; the call showEmphasis returns removes everything it
 *   added.
 */
import { DEMO_SAVING } from '../copy.ts'
import { formatAmount } from '../money.ts'
import type { Emphasis, ShowEmphasis } from './backend.ts'
import { asReplay } from './fillBox.ts'
import { tabTo } from './gate.ts'

const SVG = 'http://www.w3.org/2000/svg'
const MARGIN_PX = 12
const FIGURES = {
  gap: '.card .totals .total-gap-large',
  saving: '.card .option-preferred .offer-interest',
} as const

/** The figures of an emphasis, which the page shows once the turn that brought them ended. */
function figuresOf(emphasis: Emphasis): HTMLElement[] {
  const figures = [...document.querySelectorAll<HTMLElement>(FIGURES[emphasis.mark])]
  if (figures.length === 0) throw new Error(`the page shows no ${FIGURES[emphasis.mark]}`)
  return figures
}

/** An ellipse that fills its box, of the emphasis's colour. */
function circleFor(emphasis: Emphasis): SVGSVGElement {
  const svg = document.createElementNS(SVG, 'svg')
  svg.setAttribute('class', `demo-circle demo-circle-${emphasis.mark}`)
  svg.setAttribute('aria-hidden', 'true')
  svg.setAttribute('viewBox', '0 0 100 100')
  svg.setAttribute('preserveAspectRatio', 'none')
  const ellipse = document.createElementNS(SVG, 'ellipse')
  for (const [name, value] of Object.entries({ cx: 50, cy: 50, rx: 48, ry: 46 })) {
    ellipse.setAttribute(name, String(value))
  }
  ellipse.setAttribute('vector-effect', 'non-scaling-stroke')
  svg.append(ellipse)
  return svg
}

/** Puts an element over the figure's box, grown by MARGIN_PX on every side. */
function placeOver(element: HTMLElement | SVGSVGElement, figure: HTMLElement) {
  const box = figure.getBoundingClientRect()
  element.style.left = `${box.left + window.scrollX - MARGIN_PX}px`
  element.style.top = `${box.top + window.scrollY - MARGIN_PX}px`
  element.style.width = `${box.width + 2 * MARGIN_PX}px`
  element.style.height = `${box.height + 2 * MARGIN_PX}px`
}

/** The popup that says what the shorter term saved, under the figure. */
function popupFor(amount: string): HTMLElement {
  const popup = document.createElement('div')
  popup.className = 'demo-popup'
  popup.setAttribute('role', 'status')
  popup.textContent = DEMO_SAVING(formatAmount(amount))
  return popup
}

export const showEmphasis: ShowEmphasis = (emphasis) => {
  const added: Element[] = []
  let place = () => {}
  const first = figuresOf(emphasis)[0]
  const tab = tabTo(first)
  if (tab !== null) asReplay(() => tab.click())
  // The pressed tab's pane renders on the page's next turn, and only then has a box.
  const drawTimer = setTimeout(() => {
    const figures = figuresOf(emphasis)
    figures[0].scrollIntoView({ block: 'center', behavior: 'smooth' })
    const circles = figures.map(() => circleFor(emphasis))
    const popup = emphasis.mark === 'saving' ? popupFor(emphasis.amount) : null
    place = () => {
      circles.forEach((circle, index) => placeOver(circle, figures[index]))
      // A figure in a pane the tab bar left has no box; its circle waits hidden for it.
      const hidden = figures[0].getBoundingClientRect().width === 0
      for (const element of added)
        (element as HTMLElement).style.visibility = hidden ? 'hidden' : ''
      if (popup !== null) {
        const box = figures[0].getBoundingClientRect()
        // Under the figure, kept inside the screen however wide its text runs.
        const widest = window.innerWidth - popup.offsetWidth - MARGIN_PX
        const left = Math.max(MARGIN_PX, Math.min(box.left, widest))
        popup.style.left = `${left + window.scrollX}px`
        popup.style.top = `${box.bottom + window.scrollY + MARGIN_PX}px`
      }
    }
    added.push(...circles)
    if (popup !== null) added.push(popup)
    document.body.append(...added)
    place()
    // Capturing, so a pane's own scroll moves the circles too.
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    // A click may switch the pane, which the page renders on its next turn.
    document.addEventListener('click', placeLater, true)
  }, 0)
  const placeLater = () => setTimeout(place, 0)
  return () => {
    clearTimeout(drawTimer)
    window.removeEventListener('scroll', place, true)
    window.removeEventListener('resize', place)
    document.removeEventListener('click', placeLater, true)
    for (const element of added) element.remove()
  }
}
