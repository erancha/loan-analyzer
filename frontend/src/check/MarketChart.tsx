import type { ChartShown } from '../api/types.ts'
import { formatMonth } from '../money.ts'
import { CHART_MONTH, CHART_TITLE, CHART_VALUE, chartSource } from './copy.ts'

const WIDTH = 600
const HEIGHT = 220
const LEFT = 48
const RIGHT = 12
const TOP = 20
const BOTTOM = 28
// The distances between the horizontal grid lines, in percent, smallest first.
const GRID_STEPS = [0.5, 1, 2, 5]
const MOST_GRID_GAPS = 8
// The room a month's label at an end of the horizontal axis needs clear of a year's label.
const MONTH_LABEL_ROOM = 70

/** A percent for an axis label; the points' own labels keep the engine's decimal strings. */
function percent(value: number): string {
  return `${value.toLocaleString('he-IL', { maximumFractionDigits: 2 })}%`
}

/** The smallest grid step that covers the span in MOST_GRID_GAPS gaps or fewer. */
function gridStep(span: number): number {
  const step = GRID_STEPS.find((candidate) => span / candidate <= MOST_GRID_GAPS)
  if (step === undefined) throw new Error(`no grid step covers a span of ${span}%`)
  return step
}

interface PrintedPoint {
  index: number
  anchor: 'start' | 'middle' | 'end'
  /** Whether the text sits under the line, which leaves or reaches the point from above. */
  below: boolean
}

/**
 * The points of the prime whose values the chart prints: the first, the latest, and between them
 * the middle of the first run at the highest value, unless that run holds the first or the
 * latest point.
 */
function printedPoints(values: number[]): PrintedPoint[] {
  const last = values.length - 1
  const peak = Math.max(...values)
  const from = values.indexOf(peak)
  let to = from
  while (values[to + 1] === peak) to += 1
  const next = values.find((value) => value !== values[0])
  const previous = values.findLast((value) => value !== values[last])
  const printed: PrintedPoint[] = [
    { index: 0, anchor: 'start', below: next !== undefined && next > values[0] },
  ]
  if (from > 0 && to < last) {
    printed.push({ index: (from + to) / 2, anchor: 'middle', below: false })
  }
  if (last > 0) {
    printed.push({
      index: last,
      anchor: 'end',
      below: previous !== undefined && previous > values[last],
    })
  }
  return printed
}

/**
 * Draws a market series in the conversation: the prime as steps, with a dot at each month the
 * rate changed and its first, highest and latest values printed; the CPI's monthly change as
 * bars around zero. A labelled grid line crosses the chart at every round value, zero included,
 * so a bar's height is its size, and one stands at each January over its year; the first and the
 * latest month are named at the axis's ends where a year's label leaves room. Each dot and bar
 * names its month and value on hover, and a hidden table carries the values for screen readers.
 */
export function MarketChart({ chart }: { chart: ChartShown }) {
  const { series, points } = chart
  const values = points.map((point) => Number(point.value))
  const step = gridStep(Math.max(0, ...values) - Math.min(0, ...values))
  const lowLine = Math.floor(Math.min(0, ...values) / step)
  const highLine = Math.max(Math.ceil(Math.max(0, ...values) / step), lowLine + 1)
  const gridValues = Array.from(
    { length: highLine - lowLine + 1 },
    (_, line) => (lowLine + line) * step,
  )
  const low = lowLine * step
  const high = highLine * step
  const span = high - low
  const plotWidth = WIDTH - LEFT - RIGHT
  const plotHeight = HEIGHT - TOP - BOTTOM
  const slot = plotWidth / points.length
  const x = (index: number) => LEFT + slot * (index + 0.5)
  const y = (value: number) => TOP + ((high - value) / span) * plotHeight
  const hover = (index: number) => `${formatMonth(points[index].month)}: ${points[index].value}%`
  const januaries = points.flatMap((point, index) =>
    point.month.slice(5, 7) === '01' ? [{ index, year: point.month.slice(0, 4) }] : [],
  )
  const yearLine = (index: number) => x(index) - slot / 2
  const ends = [
    { month: points[0].month, at: LEFT, anchor: 'start' as const },
    { month: points[points.length - 1].month, at: WIDTH - RIGHT, anchor: 'end' as const },
  ].filter(({ at }) =>
    januaries.every(({ index }) => Math.abs(yearLine(index) - at) >= MONTH_LABEL_ROOM),
  )
  const changes = values.flatMap((value, index) =>
    index > 0 && value !== values[index - 1] ? [index] : [],
  )

  return (
    <figure className="market-chart" aria-label={CHART_TITLE[series]}>
      <figcaption>
        <strong>{CHART_TITLE[series]}</strong>
        <span className="market-chart-source">{chartSource(series, chart.as_of)}</span>
      </figcaption>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} aria-hidden="true">
        {gridValues.map((value) => (
          <g key={value}>
            <line
              className={value === 0 ? 'grid value axis' : 'grid value'}
              x1={LEFT}
              x2={WIDTH - RIGHT}
              y1={y(value)}
              y2={y(value)}
            />
            <text className="axis-label value" x={LEFT - 6} y={y(value) + 4} textAnchor="end">
              {percent(value)}
            </text>
          </g>
        ))}
        {januaries.map(({ index, year }) => (
          <g key={year}>
            <line
              className="grid year"
              x1={yearLine(index)}
              x2={yearLine(index)}
              y1={TOP}
              y2={HEIGHT - BOTTOM}
            />
            <text className="axis-label year" x={yearLine(index)} y={HEIGHT - 8}>
              {year}
            </text>
          </g>
        ))}
        {ends.map(({ month, at, anchor }) => (
          <text key={month} className="axis-label month" x={at} y={HEIGHT - 8} textAnchor={anchor}>
            {formatMonth(month)}
          </text>
        ))}
        {series === 'prime' ? (
          <>
            <polyline
              className="series-line"
              points={values
                .flatMap((value, i) =>
                  changes.includes(i)
                    ? [`${x(i)},${y(values[i - 1])}`, `${x(i)},${y(value)}`]
                    : [`${x(i)},${y(value)}`],
                )
                .join(' ')}
            />
            {changes.map((i) => (
              <circle
                key={points[i].month}
                className="series-point"
                cx={x(i)}
                cy={y(values[i])}
                r={3}
              >
                <title>{hover(i)}</title>
              </circle>
            ))}
            {printedPoints(values).map(({ index, anchor, below }) => (
              <text
                key={anchor}
                className="value-label"
                x={x(index)}
                y={y(values[Math.floor(index)]) + (below ? 17 : -8)}
                textAnchor={anchor}
              >
                {`${points[Math.floor(index)].value}%`}
              </text>
            ))}
          </>
        ) : (
          values.map((value, i) => (
            <rect
              key={points[i].month}
              className={value < 0 ? 'series-bar negative' : 'series-bar'}
              x={x(i) - slot * 0.35}
              width={slot * 0.7}
              y={Math.min(y(value), y(0))}
              height={Math.abs(y(value) - y(0))}
            >
              <title>{hover(i)}</title>
            </rect>
          ))
        )}
      </svg>
      {/* A table ignores a height smaller than its rows, so the hidden box wraps it. */}
      <div className="visually-hidden">
        <table>
          <thead>
            <tr>
              <th>{CHART_MONTH}</th>
              <th>{CHART_VALUE[series]}</th>
            </tr>
          </thead>
          <tbody>
            {points.map((point) => (
              <tr key={point.month}>
                <td>{formatMonth(point.month)}</td>
                <td>{`${point.value}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  )
}
