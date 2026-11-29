import { render } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { ChartShown } from '../api/types.ts'
import { MarketChart } from './MarketChart.tsx'

function chartOf(series: ChartShown['series'], start: string, values: string[]): ChartShown {
  const [year, month] = start.split('-').map(Number)
  const points = values.map((value, index) => {
    const at = new Date(Date.UTC(year, month - 1 + index, 1))
    return { month: at.toISOString().slice(0, 10), value }
  })
  return { series, as_of: points[points.length - 1].month, points }
}

/** The texts of one kind in the chart's drawing, without the direction marks a locale adds. */
function texts(container: HTMLElement, selector: string): string[] {
  return [...container.querySelectorAll(selector)].map((node) =>
    node.textContent.replace(/[‎‏]/g, ''),
  )
}

const prime = chartOf('prime', '2025-11-01', ['1.6', '1.6', '4', '6.25', '6.25', '6.25', '4.75'])

test('the prime chart has a labelled line at every 1% and a labelled line at each January', () => {
  const { container } = render(<MarketChart chart={prime} />)

  expect(texts(container, '.axis-label.value')).toEqual(
    ['0%', '1%', '2%', '3%', '4%', '5%', '6%', '7%'],
  )
  expect(container.querySelectorAll('.grid.value')).toHaveLength(8)
  expect(texts(container, '.axis-label.year')).toEqual(['2026'])
  expect(container.querySelectorAll('.grid.year')).toHaveLength(1)
  expect(texts(container, '.axis-label.month')).toEqual(['11/2025', '05/2026'])
})

test('the prime chart prints its first value, its peak and its latest value', () => {
  const { container } = render(<MarketChart chart={prime} />)

  expect(texts(container, '.value-label')).toEqual(['1.6%', '6.25%', '4.75%'])
})

test('a peak the prime starts or ends at is printed once', () => {
  const { container } = render(
    <MarketChart chart={chartOf('prime', '2026-02-01', ['4', '4.5', '6', '6'])} />,
  )

  expect(texts(container, '.value-label')).toEqual(['4%', '6%'])
})

test('an end month whose label would run into a year is left unnamed', () => {
  const values = Array.from({ length: 24 }, () => '6')
  const { container } = render(<MarketChart chart={chartOf('prime', '2025-12-01', values)} />)

  expect(texts(container, '.axis-label.year')).toEqual(['2026', '2027'])
  expect(texts(container, '.axis-label.month')).toEqual(['11/2027'])
})

test('the prime chart marks only the months in which the rate changed', () => {
  const { container } = render(<MarketChart chart={prime} />)

  expect(texts(container, '.series-point title')).toEqual([
    '01/2026: 4%',
    '02/2026: 6.25%',
    '05/2026: 4.75%',
  ])
})

test('the CPI chart has a labelled line at every 0.5%, below zero included', () => {
  const { container } = render(
    <MarketChart chart={chartOf('cpi', '2026-06-01', ['0.3', '1.2', '-0.5', '0.1'])} />,
  )

  expect(texts(container, '.axis-label.value')).toEqual(['-0.5%', '0%', '0.5%', '1%', '1.5%'])
  expect(container.querySelectorAll('.series-bar')).toHaveLength(4)
  expect(container.querySelectorAll('.value-label')).toHaveLength(0)
})
