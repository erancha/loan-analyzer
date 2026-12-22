/**
 * The demo's wait for the visitor, when they drive the replay: awaitGesture marks the control an
 * action or a send lands on and resolves once the visitor makes that gesture on it.
 *
 * - The gesture is taken by the demo and never reaches the page: the replay then does the
 *   recorded action itself, so the page behaves as it does when the visitor only watches.
 * - On a box the gesture is the first key, a paste or a click, the box holding the cursor so the
 *   key needs no click first; where the pointer is a finger it is a tap, with the on-screen
 *   keyboard kept closed. On anything else it is a click.
 * - The marked control waits under the yellow sign a watched replay shows over a tap; a marked box
 *   adds a line above it saying a key, or on a touch screen a tap, types into it, and the first
 *   click of the whole replay a line saying a click moves the demo on.
 * - Waiting on the chat box while a term card is open, a note over the card says it can be left
 *   for the chat, as the person did.
 * - While the demo waits, a gesture that would change another control or send something is taken
 *   too, and the marked control is marked again; another box loses focus as it gains it, and a
 *   list a phone's picker changed gets its value back. What only shows more of the page stays
 *   free: the tab bar, a toggle, a link, the demo's own bar.
 * - A control on a tab the visitor is not on is reached through that tab's button, marked first.
 * - A choice the page draws as its label is marked, and clicked, on the label.
 * - A tap whose control already holds the recorded state asks for no gesture.
 */
import { INPUT_LABEL } from '../check/copy.ts'
import { DEMO_CLICK_LINE, DEMO_TERM_CARD_NOTE, DEMO_TYPE_LINE } from '../copy.ts'
import { TABS } from '../shell/copy.ts'
import type { Action, AwaitGesture, Sends } from './backend.ts'
import { controlLabelled, tapped } from './fillBox.ts'

// How long the demo looks for a control the page is still rendering, before it fails.
const FIND_EVERY_MS = 50
const FIND_TRIES = 60
// What a gesture changes or sends through, unless it is one of FREE.
const CHANGING = 'button, input, textarea, select, [role="button"]'
// What only shows more of the page, or belongs to the demo itself.
const FREE =
  '.tab-bar, .shell-header, .demo-controls, .demo-start, .demo-banner, .demo-notice, ' +
  '.demo-ended, button[aria-expanded], a, summary'
const TYPED_INTO = 'input, textarea, select'

type Target = Action | Sends

/** The control a target lands on, or null for a toggle that is open already. */
function controlOf(target: Target): HTMLElement | null {
  return 'box' in target ? (controlLabelled(target.box) as HTMLElement) : tapped(target)
}

/** The target's control once the page has rendered it. */
async function found(target: Target): Promise<HTMLElement | null> {
  for (let tries = 1; ; tries += 1) {
    try {
      return controlOf(target)
    } catch (error) {
      if (tries === FIND_TRIES) throw error
      await new Promise((resolve) => setTimeout(resolve, FIND_EVERY_MS))
    }
  }
}

/** The tab bar, when the screen is narrow enough to show it. */
function shownTabBar(): HTMLElement | null {
  const bar = document.querySelector<HTMLElement>('.tab-bar')
  return bar !== null && getComputedStyle(bar).display !== 'none' ? bar : null
}

/** Whether the control already holds what the recorded tap gives it. */
function holds(target: Target, control: HTMLElement): boolean {
  if ('tick' in target) return (control as HTMLInputElement).checked
  if ('press' in target && control.closest('.tab-bar') !== null) {
    return shownTabBar() === null || control.getAttribute('aria-selected') === 'true'
  }
  return false
}

/** What the visitor sees of a control: a choice's label, which the page draws in place of the
 * radio or checkbox it holds, or the control itself. */
function shownOf(control: HTMLElement): HTMLElement {
  if (
    control instanceof HTMLInputElement &&
    (control.type === 'radio' || control.type === 'checkbox')
  ) {
    const label = control.labels?.[0]
    if (label !== undefined) return label
  }
  return control
}

/** The button of the tab that holds the control, when the visitor is on another tab. */
export function tabTo(control: HTMLElement): HTMLElement | null {
  const bar = shownTabBar()
  const page = control.closest('.check-page')
  if (bar === null || page === null) return null
  const tab = TABS.find(({ pane }) => control.closest(`.pane-${pane}`) !== null)
  if (tab === undefined || page.getAttribute('data-active-pane') === tab.pane) return null
  const button = [...bar.querySelectorAll('button')].find(
    (element) => element.textContent.trim() === tab.label,
  )
  if (button === undefined) throw new Error(`the tab bar has no ${tab.label}`)
  return button
}

/**
 * Keeps an element laid over the page in place as the page scrolls or resizes: place puts it,
 * from the rect of what it points at. The returned call removes it.
 */
function laidOver(element: HTMLElement, place: () => void): () => void {
  place()
  document.body.append(element)
  window.addEventListener('scroll', place, true)
  window.addEventListener('resize', place)
  return () => {
    window.removeEventListener('scroll', place, true)
    window.removeEventListener('resize', place)
    element.remove()
  }
}

/**
 * The yellow sign a watched replay shows for a moment over a tap, held over the control while the
 * demo waits on it, with the line above the control when one is given. The returned remove takes
 * both away.
 */
function waitingSign(
  control: HTMLElement,
  line: string | null,
): { again: () => void; remove: () => void } {
  const sign = document.createElement('div')
  sign.className = 'demo-tap demo-tap-waiting'
  sign.setAttribute('aria-hidden', 'true')
  const removals = [
    laidOver(sign, () => {
      const area = control.getBoundingClientRect()
      sign.style.left = `${area.left + area.width / 2}px`
      sign.style.top = `${area.top + area.height / 2}px`
    }),
  ]
  if (line !== null) {
    const words = document.createElement('div')
    words.className = 'demo-type-line'
    words.textContent = line
    removals.push(
      laidOver(words, () => {
        const area = control.getBoundingClientRect()
        words.style.left = `${area.left + area.width / 2}px`
        words.style.top = `${area.top}px`
      }),
    )
  }
  return {
    again: () => {
      sign.classList.remove('demo-tap-again')
      // Reading the width restarts the animation the class plays.
      void sign.offsetWidth
      sign.classList.add('demo-tap-again')
    },
    remove: () => {
      for (const remove of removals) remove()
    },
  }
}

/**
 * The note over the term card open on the page, while the demo waits on the chat box; hidden
 * while the card is (on another tab). The returned call removes it.
 */
function termCardNote(card: HTMLElement): () => void {
  const note = document.createElement('div')
  note.className = 'demo-card-note'
  const words = document.createElement('p')
  words.textContent = DEMO_TERM_CARD_NOTE
  note.append(words)
  return laidOver(note, () => {
    const area = card.getBoundingClientRect()
    note.hidden = area.width === 0
    Object.assign(note.style, {
      left: `${area.left}px`,
      top: `${area.top}px`,
      width: `${area.width}px`,
      height: `${area.height}px`,
    })
  })
}

/** Whether a gesture on the element would change a control or send something. */
function changes(element: Element): boolean {
  return element.closest(CHANGING) !== null && element.closest(FREE) === null
}

/**
 * Marks the control and resolves on the visitor's gesture on it: a click, or for a typed box
 * (typed) its first key, a paste, or a finger's tap. taken says whether the demo keeps the
 * gesture from the page; a tab's click goes through.
 */
function gestureOn(
  control: HTMLElement,
  typed: boolean,
  taken: boolean,
  first: boolean,
): Promise<void> {
  return new Promise((resolve) => {
    const finger = typed && window.matchMedia('(pointer: coarse)').matches
    const inside = (event: Event) => event.target instanceof Node && control.contains(event.target)
    const take = (event: Event) => {
      event.preventDefault()
      event.stopPropagation()
    }
    const line = typed ? DEMO_TYPE_LINE[finger ? 'finger' : 'key'] : first ? DEMO_CLICK_LINE : null
    const sign = waitingSign(control, line)
    const markAgain = () => {
      control.classList.add('demo-marked-again')
      sign.again()
    }
    // Each list's value before the visitor reached it: a phone's picker changes a list with no
    // press the demo can cancel, so the change itself is taken and the value put back.
    const listValues = new Map<HTMLSelectElement, string>()
    const remember = (event: Event) => {
      const list = event.target
      if (list instanceof HTMLSelectElement && !listValues.has(list)) {
        listValues.set(list, list.value)
      }
    }
    for (const list of document.querySelectorAll('select')) listValues.set(list, list.value)
    const putBack = (event: Event) => {
      const list = event.target
      if (!(list instanceof HTMLSelectElement) || inside(event) || !changes(list)) return
      const value = listValues.get(list)
      if (value === undefined) throw new Error('A list changed before any press or focus on it')
      take(event)
      list.value = value
      markAgain()
    }
    const listeners = [
      [
        'click',
        (event: MouseEvent) => {
          if (inside(event)) {
            if (taken) take(event)
            made()
          } else if (event.target instanceof Element && changes(event.target)) {
            take(event)
            markAgain()
          }
        },
      ],
      [
        'mousedown',
        (event: MouseEvent) => {
          // A list opens on the press, before any click: the recorded choice needs no list.
          if (event.target instanceof HTMLSelectElement && changes(event.target)) {
            event.preventDefault()
          }
        },
      ],
      [
        'keydown',
        (event: KeyboardEvent) => {
          const shortcut = event.ctrlKey || event.metaKey || event.key === 'Tab'
          if (shortcut || !(event.target instanceof Element)) return
          if (!event.target.matches(TYPED_INTO) || !changes(event.target)) return
          take(event)
          if (inside(event) && typed && event.key.length === 1) made()
          else if (!inside(event)) markAgain()
        },
      ],
      [
        'paste',
        (event: ClipboardEvent) => {
          if (!(event.target instanceof Element) || !changes(event.target)) return
          take(event)
          if (inside(event) && typed) made()
        },
      ],
      ['submit', take],
      ['pointerdown', remember],
      ['input', putBack],
      ['change', putBack],
      [
        'focusin',
        (event: FocusEvent) => {
          remember(event)
          // A finger's tap focuses a box before any click, and an on-screen keyboard's keys
          // cannot be taken, so a box that is not marked loses focus as it gains it.
          const target = event.target
          if (!(target instanceof HTMLElement) || inside(event)) return
          if (!target.matches(TYPED_INTO) || !changes(target)) return
          target.blur()
          markAgain()
        },
      ],
    ] as [string, EventListener][]
    function made() {
      for (const [type, listener] of listeners) document.removeEventListener(type, listener, true)
      control.classList.remove('demo-marked', 'demo-marked-again')
      sign.remove()
      if (finger) control.removeAttribute('inputmode')
      // The replay types the recorded value; a key the visitor goes on typing reaches nothing.
      if (typed) control.blur()
      resolve()
    }
    for (const [type, listener] of listeners) document.addEventListener(type, listener, true)
    control.classList.add('demo-marked')
    if (finger) control.setAttribute('inputmode', 'none')
    control.scrollIntoView({ block: 'center', behavior: 'smooth' })
    // A box holds the cursor, so its first key needs no click; a finger's would open the keyboard.
    if (typed && !finger) control.focus({ preventScroll: true })
  })
}

export const awaitGesture: AwaitGesture = async (target, first) => {
  const control = await found(target)
  if (control === null || holds(target, control)) return
  const shown = shownOf(control)
  let clickFirst = first
  for (let tab = tabTo(shown); tab !== null; tab = tabTo(shown)) {
    await gestureOn(tab, false, false, clickFirst)
    clickFirst = false
    // The page shows the tab's pane on its next render.
    await new Promise((resolve) => setTimeout(resolve, 0))
  }
  const card = document.querySelector<HTMLElement>('.term-card')
  const note = 'box' in target && target.box === INPUT_LABEL && card !== null
  const removeNote = note ? termCardNote(card) : null
  await gestureOn(shown, 'box' in target, true, clickFirst)
  removeNote?.()
}
