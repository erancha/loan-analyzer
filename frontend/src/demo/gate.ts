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
 * - Waiting on the chat box or its send while a term card is open, a note over the card says it
 *   can be left for the chat, as the person did; it stays until the demo waits on anything else.
 * - From the first wait to the end of the replay, between waits as well, a gesture that would
 *   change another control or send something is taken, and a waiting control is marked again;
 *   another box loses focus as it gains it, and a list a phone's picker changed gets its value
 *   back. A tab other than the one waited on is taken too, since it would hide the marked
 *   control. What only shows more of the page stays free: a toggle, a link, the demo's own bar.
 *   The replay's own actions (asReplay of fillBox.ts) reach the page.
 * - A control on a tab the visitor is not on is reached through that tab's button, marked first.
 * - A choice the page draws as its label is marked, and clicked, on the label.
 * - A tap whose control already holds the recorded state asks for no gesture.
 */
import { INPUT_LABEL } from '../check/copy.ts'
import { DEMO_CLICK_LINE, DEMO_TERM_CARD_NOTE, DEMO_TYPE_LINE } from '../copy.ts'
import { TABS } from '../shell/copy.ts'
import type { Action, AwaitGesture, Sends } from './backend.ts'
import { controlLabelled, replayActs, tapped } from './fillBox.ts'
import { CHAT_SENDS } from './fills.ts'

// How long the demo looks for a control the page is still rendering, before it fails.
export const FIND_EVERY_MS = 50
export const FIND_TRIES = 60
// What a gesture changes or sends through, unless it is one of FREE.
// A box that opens a list of choices (role combobox) changes a value as a list does.
const CHANGING = 'button, input, textarea, select, [role="button"], [role="option"]'
// What only shows more of the page, or belongs to the demo itself.
const FREE =
  '.shell-header, .demo-controls, .demo-start, .demo-banner, .demo-notice, ' +
  '.demo-ended, button[aria-expanded]:not([role="combobox"]), a, summary'
const TYPED_INTO = 'input, textarea, select, [role="combobox"]'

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

/** Where the sign of a tap on a shown control goes: the checkbox or radio a label shows beside its
 * text, since such a label may span its row, or the control itself. */
function tapPointOf(shown: HTMLElement): HTMLElement {
  const held = shown instanceof HTMLLabelElement ? shown.control : null
  return held !== null && held.getBoundingClientRect().width > 0 ? held : shown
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
export function waitingSign(
  control: HTMLElement,
  line: string | null,
): { again: () => void; remove: () => void } {
  const sign = document.createElement('div')
  sign.className = 'demo-tap demo-tap-waiting'
  sign.setAttribute('aria-hidden', 'true')
  const removals = [
    laidOver(sign, () => {
      const area = tapPointOf(control).getBoundingClientRect()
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

/** The wait open now: the control it marked, and what the visitor's gesture on it does. */
interface Wait {
  control: HTMLElement
  /** A box, whose gesture is a key, a paste or a click (a finger's tap) in it. */
  typed: boolean
  /** Whether the demo keeps the gesture from the page; a tab's click goes through. */
  taken: boolean
  made: () => void
  markAgain: () => void
}

let open: Wait | null = null
let guarded = false
// The note over the open term card, kept from the wait on the chat box through the wait on its
// send, so the card never looks as if it asks for the visitor's gesture meanwhile.
let cardNote: { card: HTMLElement; remove: () => void } | null = null
// Each list's value before the visitor reached it: a phone's picker changes a list with no press
// the demo can cancel, so the change itself is taken and the value put back. The replay's own
// choices update it.
const listValues = new Map<HTMLSelectElement, string>()

function inside(event: Event): boolean {
  return open !== null && event.target instanceof Node && open.control.contains(event.target)
}

function take(event: Event) {
  event.preventDefault()
  event.stopPropagation()
}

function remember(event: Event) {
  const list = event.target
  if (list instanceof HTMLSelectElement && !listValues.has(list)) listValues.set(list, list.value)
}

function putBack(event: Event) {
  const list = event.target
  if (!(list instanceof HTMLSelectElement)) return
  if (replayActs()) {
    listValues.set(list, list.value)
    return
  }
  if (inside(event) || !changes(list)) return
  const value = listValues.get(list)
  if (value === undefined) throw new Error('A list changed before any press or focus on it')
  take(event)
  list.value = value
  open?.markAgain()
}

// The visitor's gestures, from the first wait to the end of the driven replay: on the open
// wait's control they make its gesture; anywhere else, one that would change or send something
// is taken, and the waiting control, if any, is marked again.
const GUARD = [
  [
    'click',
    (event: MouseEvent) => {
      if (replayActs()) return
      if (open !== null && inside(event)) {
        if (open.taken) take(event)
        open.made()
      } else if (event.target instanceof Element && changes(event.target)) {
        take(event)
        open?.markAgain()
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
      if (open !== null && inside(event)) {
        if (open.typed && event.key.length === 1) open.made()
      } else open?.markAgain()
    },
  ],
  [
    'paste',
    (event: ClipboardEvent) => {
      if (!(event.target instanceof Element) || !changes(event.target)) return
      take(event)
      if (open !== null && inside(event) && open.typed) open.made()
    },
  ],
  [
    'submit',
    (event: SubmitEvent) => {
      if (!replayActs()) take(event)
    },
  ],
  ['pointerdown', remember],
  ['input', putBack],
  ['change', putBack],
  [
    'focusin',
    (event: FocusEvent) => {
      remember(event)
      // A finger's tap focuses a box before any click, and an on-screen keyboard's keys cannot
      // be taken, so a box that is not marked loses focus as it gains it.
      const target = event.target
      if (!(target instanceof HTMLElement) || inside(event)) return
      if (!target.matches(TYPED_INTO) || !changes(target)) return
      target.blur()
      open?.markAgain()
    },
  ],
] as [string, EventListener][]

/** Starts guarding the page against the visitor's gestures, once per driven replay. */
function guardPage() {
  if (guarded) return
  guarded = true
  for (const list of document.querySelectorAll('select')) listValues.set(list, list.value)
  for (const [type, listener] of GUARD) document.addEventListener(type, listener, true)
}

/** Stops guarding the page, for a test that renders a new one. */
export function releasePage() {
  for (const [type, listener] of GUARD) document.removeEventListener(type, listener, true)
  guarded = false
  open = null
  listValues.clear()
  cardNote?.remove()
  cardNote = null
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
  guardPage()
  return new Promise((resolve) => {
    const finger = typed && window.matchMedia('(pointer: coarse)').matches
    const line = typed ? DEMO_TYPE_LINE[finger ? 'finger' : 'key'] : first ? DEMO_CLICK_LINE : null
    const sign = waitingSign(control, line)
    open = {
      control,
      typed,
      taken,
      made: () => {
        open = null
        control.classList.remove('demo-marked', 'demo-marked-again')
        sign.remove()
        if (finger) control.removeAttribute('inputmode')
        // The replay types the recorded value; a key the visitor goes on typing reaches nothing.
        if (typed) control.blur()
        resolve()
      },
      markAgain: () => {
        control.classList.add('demo-marked-again')
        sign.again()
      },
    }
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
  const onChat =
    ('box' in target && target.box === INPUT_LABEL) ||
    ('sends' in target && target.sends === CHAT_SENDS)
  if (!onChat || card !== cardNote?.card) {
    cardNote?.remove()
    cardNote = onChat && card !== null ? { card, remove: termCardNote(card) } : null
  }
  await gestureOn(shown, 'box' in target, true, clickFirst)
}
