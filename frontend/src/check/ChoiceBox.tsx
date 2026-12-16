import { type KeyboardEvent, useEffect, useRef, useState } from 'react'

interface Props<Value extends string> {
  id: string
  value: Value
  /** Every value the box offers, in the order listed, with the text the person reads. */
  choices: readonly Value[]
  textOf: (choice: Value) => string
  onChange: (choice: Value) => void
}

/**
 * A drop-down the page draws itself: one line that shows the chosen value and, on a tap, a list
 * of the choices under it. A phone draws the list of a native select in a dialog of its own, at
 * its own font size and in the phone's direction, where a long choice breaks over two lines;
 * this list takes the page's direction and font, with each choice on one line.
 *
 * The line is named by the label whose htmlFor is the id. The list closes on a choice, on
 * Escape, and on a tap or a focus outside the box. The arrow keys move the choice, opening the
 * list first.
 */
export function ChoiceBox<Value extends string>({
  id,
  value,
  choices,
  textOf,
  onChange,
}: Props<Value>) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLSpanElement>(null)
  const listId = `${id}-list`

  useEffect(() => {
    if (!open) return
    const closeOutside = (event: Event) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('focusin', closeOutside)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('focusin', closeOutside)
    }
  }, [open])

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Escape' && open) {
      event.stopPropagation()
      setOpen(false)
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    event.preventDefault()
    if (!open) {
      setOpen(true)
      return
    }
    const step = event.key === 'ArrowDown' ? 1 : -1
    const next = choices[choices.indexOf(value) + step]
    if (next !== undefined) onChange(next)
  }

  return (
    <span className="choice-box" ref={box}>
      <button
        type="button"
        id={id}
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen(!open)}
        onKeyDown={onKeyDown}
      >
        <span>{textOf(value)}</span>
      </button>
      {open && (
        <ul id={listId} role="listbox" aria-labelledby={id}>
          {choices.map((choice) => (
            <li
              key={choice}
              role="option"
              aria-selected={choice === value}
              onClick={() => {
                onChange(choice)
                setOpen(false)
              }}
            >
              {textOf(choice)}
            </li>
          ))}
        </ul>
      )}
    </span>
  )
}
