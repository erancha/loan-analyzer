import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, test, vi } from 'vitest'
import { DateBox } from './DateBox.tsx'

function Held({ start, onChange }: { start: string; onChange: (value: string) => void }) {
  const [value, setValue] = useState(start)
  return (
    <DateBox
      label="תאריך"
      value={value}
      disabled={false}
      onChange={(next) => {
        setValue(next)
        onChange(next)
      }}
    />
  )
}

const parts = () => screen.getAllByRole('spinbutton').map((part) => part.textContent)

test('a day is typed as day, month and year, and given as an ISO date once whole', async () => {
  const onChange = vi.fn()
  render(<Held start="" onChange={onChange} />)
  const [day] = screen.getAllByRole('spinbutton')
  expect(day).toHaveAccessibleName(/יום/)

  await userEvent.click(day)
  await userEvent.keyboard('14')
  expect(onChange).not.toHaveBeenCalled()
  await userEvent.keyboard('022022')

  expect(onChange).toHaveBeenLastCalledWith('2022-02-14')
  expect(parts()).toEqual(['14', '02', '2022'])
})

test('a held day shows day first, and a day its month lacks is not taken', async () => {
  const onChange = vi.fn()
  render(<Held start="2023-02-14" onChange={onChange} />)
  expect(parts()).toEqual(['14', '02', '2023'])

  await userEvent.click(screen.getAllByRole('spinbutton')[0])
  await userEvent.keyboard('30')

  expect(onChange).not.toHaveBeenCalledWith('2023-02-30')
  for (const [value] of onChange.mock.calls) expect(value).toMatch(/^(2023-02-(0\d|1\d|2[0-8]))?$/)
})

test('an empty box shows the order of its parts in digits, read left to right', () => {
  render(<Held start="" onChange={vi.fn()} />)

  expect(parts()).toEqual(['dd', 'mm', 'yyyy'])
  expect(screen.getAllByRole('spinbutton')[0].parentElement).toHaveAttribute('dir', 'ltr')
})

test('the calendar button opens a month to pick the day from', async () => {
  const onChange = vi.fn()
  render(<Held start="2026-12-14" onChange={onChange} />)

  await userEvent.click(screen.getByRole('button', { name: /לוח שנה/ }))
  const month = screen.getByRole('grid', { name: /דצמבר 2026/ })
  await userEvent.click(within(month).getByRole('button', { name: /19/ }))

  expect(onChange).toHaveBeenLastCalledWith('2026-12-19')
  expect(parts()).toEqual(['19', '12', '2026'])
})
