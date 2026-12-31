import type { Action, Entry, Sends } from './backend.ts'

// How many of the replay's own actions are running: their events are the replay's, not the
// visitor's, so the driven demo's guard lets them reach the page.
let acting = 0

/** Runs one of the replay's own actions on the page; replayActs is true while it runs. */
export function asReplay(act: () => void) {
  acting += 1
  try {
    act()
  } finally {
    acting -= 1
  }
}

/** Whether the event being handled comes from the replay's own action. */
export function replayActs(): boolean {
  return acting > 0
}

/** Sets a box's value the way typing does, so the page's own React state takes it. */
function type(box: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const prototype = box instanceof HTMLInputElement ? HTMLInputElement : HTMLTextAreaElement
  const setter = Object.getOwnPropertyDescriptor(prototype.prototype, 'value')?.set
  if (setter === undefined) throw new Error('the browser exposes no value setter')
  setter.call(box, value)
  asReplay(() => box.dispatchEvent(new Event('input', { bubbles: true })))
}

/** Chooses a list's option the way a pick does, so the page's own React state takes it. */
function choose(list: HTMLSelectElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')?.set
  if (setter === undefined) throw new Error('the browser exposes no value setter')
  setter.call(list, value)
  asReplay(() => list.dispatchEvent(new Event('change', { bubbles: true })))
}

/**
 * The page's control of that label, the latest one when a closed question left an older one
 * behind: by its aria-label, by the text of the label element that names it, or, for a date
 * box, by the text of the element its group of parts is labelled by.
 */
export function controlLabelled(label: string): Element {
  const named = [...document.querySelectorAll(`[aria-label="${CSS.escape(label)}"]`)]
  const labelled = [...document.querySelectorAll<HTMLLabelElement>('label[for]')]
    .filter((element) => element.textContent === label)
    .map((element) => document.getElementById(element.htmlFor))
  const groups = document.querySelectorAll('.date-box [role="group"][aria-labelledby]')
  const grouped = [...groups].filter(
    (group) => labelText(group) === label,
  )
  const control = [...named, ...labelled, ...grouped].filter((element) => element !== null).at(-1)
  if (control === undefined) throw new Error(`the page has no control labelled ${label}`)
  return control
}

/** The text of the element a control is labelled by. */
function labelText(control: Element): string | null {
  const id = control.getAttribute('aria-labelledby')
  if (id === null) throw new Error('the control names no label')
  const labelling = document.getElementById(id)
  if (labelling === null) throw new Error(`the page has no label ${id}`)
  return labelling.textContent
}

/** The box a typed value goes into: the control itself, or for a date box's group of parts the
 * browser's own date box kept unseen beside it, which takes an ISO day and sets the parts. */
function typedBox(control: Element): Element {
  const dateBox = control.closest('.date-box')
  if (dateBox === null) return control
  const native = dateBox.querySelector('input[type="date"]')
  if (native === null) throw new Error('the date box keeps no date input of the browser')
  return native
}

/** The latest element matching selector. */
function latest(selector: string): Element {
  const element = [...document.querySelectorAll(selector)].at(-1)
  if (element === undefined) throw new Error(`the page has no ${selector}`)
  return element
}

/** The latest button of that text in the latest element matching within. */
function buttonOf(text: string, within: string): HTMLButtonElement {
  const button = [...latest(within).querySelectorAll('button')].findLast(
    (element) => element.textContent === text,
  )
  if (button === undefined) throw new Error(`${within} has no button ${text}`)
  return button
}

// How long a tap's sign stays, the length of its animation in global.css: until the tap lands at
// 1×, and a little past it at 2×.
const TAP_SIGN_MS = 1000

/** Shows a sign over an element's middle for a moment, the way a screen recording marks a tap. */
export function showTap(element: Element) {
  const area = element.getBoundingClientRect()
  const sign = document.createElement('div')
  sign.className = 'demo-tap'
  sign.setAttribute('aria-hidden', 'true')
  sign.style.left = `${area.left + area.width / 2}px`
  sign.style.top = `${area.top + area.height / 2}px`
  document.body.append(sign)
  setTimeout(() => sign.remove(), TAP_SIGN_MS)
}

/** The page's list of that label. */
function listLabelled(label: string): HTMLSelectElement {
  const list = controlLabelled(label)
  if (!(list instanceof HTMLSelectElement)) throw new Error(`${label} is no list`)
  return list
}

type Tap = Exclude<Action, { box: string }> | Sends

/** The control a tap lands on, or null for a toggle that is open already and stays untouched. */
export function tapped(entry: Tap): HTMLElement | null {
  if ('tick' in entry) {
    const inputs = latest(entry.within).querySelectorAll<HTMLInputElement>(
      'input[type="radio"], input[type="checkbox"]',
    )
    const input = inputs.item(entry.tick)
    if (input === null) throw new Error(`${entry.within} has no choice ${entry.tick}`)
    return input
  }
  if ('press' in entry) return buttonOf(entry.press, entry.within)
  if ('expand' in entry) {
    const toggle = buttonOf(entry.expand, entry.within)
    if (toggle.getAttribute('aria-expanded') === null) {
      throw new Error(`${entry.expand} in ${entry.within} is no toggle`)
    }
    return toggle.getAttribute('aria-expanded') === 'false' ? toggle : null
  }
  if ('sends' in entry) {
    if (entry.button !== undefined) return buttonOf(entry.button, entry.sends)
    const button = latest(entry.sends).querySelector<HTMLElement>('button[type="submit"]')
    if (button === null) throw new Error(`${entry.sends} has no send button`)
    return button
  }
  return listLabelled(entry.choose)
}

/**
 * Does what the person did on the page: types a box's value, chooses a list's option, ticks a
 * radio or checkbox, presses a button, or opens a toggle that is closed; or shows the sign of a
 * tap on the control one of these is about to land on. The returned call empties a typed box
 * again, as sending does; the other entries stay until the conversation replaces their form.
 */
export function fillBox(entry: Entry): () => void {
  if ('points' in entry) {
    const control = tapped(entry.points)
    if (control !== null) showTap(control)
    return () => {}
  }
  if ('box' in entry) {
    const box = typedBox(controlLabelled(entry.box))
    if (!(box instanceof HTMLInputElement || box instanceof HTMLTextAreaElement)) {
      throw new Error(`${entry.box} is no box`)
    }
    type(box, entry.value)
    return () => {
      if (box.isConnected) type(box, '')
    }
  }
  if ('choose' in entry) choose(listLabelled(entry.choose), entry.value)
  else {
    const control = tapped(entry)
    if (control !== null) asReplay(() => control.click())
  }
  return () => {}
}
