import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, expect, test } from 'vitest'
import {
  CardResizer,
  DEFAULT_CARD_WIDTH,
  FOLDER_CARD_WIDTH,
  MIN_CARD_WIDTH,
  useCardWidth,
} from './CardResizer.tsx'

function Page({ folder }: { folder: boolean }) {
  const card = useCardWidth(folder)
  return (
    <div data-testid="page" style={card.style}>
      <CardResizer width={card.width} resize={card.resize} />
    </div>
  )
}

function renderPage(pageWidth: number, folder = false) {
  render(<Page folder={folder} />)
  const page = screen.getByTestId('page')
  page.getBoundingClientRect = () => ({ left: 0, width: pageWidth }) as DOMRect
  return { page, border: screen.getByRole('separator', { name: 'שינוי רוחב חלונית ההמלצה' }) }
}

beforeEach(() => localStorage.clear())

test('the card starts at its default width', () => {
  const { page } = renderPage(1600)
  expect(page.style.getPropertyValue('--card-width')).toBe(`${DEFAULT_CARD_WIDTH}px`)
})

test("a mortgage folder's card starts wider, for its table's columns", () => {
  const { page } = renderPage(1600, true)
  expect(FOLDER_CARD_WIDTH).toBeGreaterThan(DEFAULT_CARD_WIDTH)
  expect(page.style.getPropertyValue('--card-width')).toBe(`${FOLDER_CARD_WIDTH}px`)
})

test('a width the person set holds in a folder too', () => {
  localStorage.setItem('card-width', String(MIN_CARD_WIDTH))
  const { page } = renderPage(1600, true)
  expect(page.style.getPropertyValue('--card-width')).toBe(`${MIN_CARD_WIDTH}px`)
})

test('the arrow keys widen and narrow the card, never below its narrowest', () => {
  const { page, border } = renderPage(1600)

  fireEvent.keyDown(border, { key: 'ArrowRight' })
  expect(page.style.getPropertyValue('--card-width')).toBe(`${DEFAULT_CARD_WIDTH + 20}px`)
  for (let i = 0; i < 10; i++) fireEvent.keyDown(border, { key: 'ArrowLeft' })
  expect(page.style.getPropertyValue('--card-width')).toBe(`${MIN_CARD_WIDTH}px`)
})

test('a card narrowed to its minimum stays there on the next visit', () => {
  localStorage.setItem('card-width', String(MIN_CARD_WIDTH))
  const { page } = renderPage(1600)
  expect(page.style.getPropertyValue('--card-width')).toBe(`${MIN_CARD_WIDTH}px`)
})

test('the card never takes the room the sidebar and the chat need', () => {
  const { page, border } = renderPage(1200)

  for (let i = 0; i < 40; i++) fireEvent.keyDown(border, { key: 'ArrowRight' })
  expect(page.style.getPropertyValue('--card-width')).toBe(`${1200 - 320 - 360}px`)
})

test('the chosen width is kept for the next visit', () => {
  const { border } = renderPage(1600)
  fireEvent.keyDown(border, { key: 'ArrowRight' })

  expect(localStorage.getItem('card-width')).toBe(String(DEFAULT_CARD_WIDTH + 20))
})
