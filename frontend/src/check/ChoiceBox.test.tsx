import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { ChoiceBox } from './ChoiceBox.tsx'

afterEach(cleanup)

const TEXT = { a: 'ראשון', b: 'שני' } as const
type Choice = keyof typeof TEXT

function renderBox(onChange = vi.fn<(choice: Choice) => void>()) {
  render(
    <>
      <label htmlFor="box">בחירה</label>
      <ChoiceBox
        id="box"
        value="a"
        choices={['a', 'b']}
        textOf={(choice: Choice) => TEXT[choice]}
        onChange={onChange}
      />
      <button type="button">אחר</button>
    </>,
  )
  return onChange
}

const box = () => screen.getByRole('combobox', { name: 'בחירה' })

test('the line shows the chosen value; a tap lists the choices and a tap on one reports it', async () => {
  const onChange = renderBox()
  expect(box()).toHaveTextContent('ראשון')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()

  await userEvent.click(box())
  expect(screen.getByRole('option', { name: 'ראשון' })).toHaveAttribute('aria-selected', 'true')
  await userEvent.click(screen.getByRole('option', { name: 'שני' }))

  expect(onChange).toHaveBeenCalledWith('b')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

test('Escape and a tap outside close the list with no choice', async () => {
  const onChange = renderBox()
  await userEvent.click(box())
  await userEvent.keyboard('{Escape}')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()

  await userEvent.click(box())
  await userEvent.click(screen.getByRole('button', { name: 'אחר' }))
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  expect(onChange).not.toHaveBeenCalled()
})

test('the down arrow opens the list, then moves the choice', async () => {
  const onChange = renderBox()
  box().focus()
  await userEvent.keyboard('{ArrowDown}')
  expect(screen.getByRole('listbox')).toBeInTheDocument()
  await userEvent.keyboard('{ArrowDown}')
  expect(onChange).toHaveBeenCalledWith('b')
})
