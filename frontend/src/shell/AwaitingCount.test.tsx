import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { AwaitingCount } from './ChecksList.tsx'

const count = (n: number) => <AwaitingCount count={n} open={false} onToggle={() => {}} />

test('the count a page loads with does not flash; each change of it flashes anew', () => {
  const { rerender } = render(count(2))
  const loaded = screen.getByRole('button')
  expect(loaded).toHaveTextContent('2')
  expect(loaded).not.toHaveClass('check-awaiting-flash')

  rerender(count(3))
  const added = screen.getByRole('button')
  expect(added).toHaveTextContent('3')
  expect(added).toHaveClass('check-awaiting-flash')

  rerender(count(2))
  const handled = screen.getByRole('button')
  expect(handled).toHaveClass('check-awaiting-flash')
  // A new element, so the animation starts over.
  expect(handled).not.toBe(added)
})

test('a check with no awaiting offer shows no count, and its first offer flashes', () => {
  const { rerender } = render(count(0))
  expect(screen.queryByRole('button')).toBeNull()

  rerender(count(1))
  expect(screen.getByRole('button')).toHaveClass('check-awaiting-flash')
})
