import { Fragment, type ReactNode } from 'react'

/** A span the model wrapped in double asterisks, as Markdown marks bold. */
const BOLD = /\*\*(.+?)\*\*/gs

/**
 * An amount in shekels, a percentage or a number of months, as the model writes them: "38,610 ₪",
 * "7.9%", the 60 of "60 חודשים" and of "מספר החודשים: 60".
 */
const VALUE = /(\d[\d,.]*\s?₪|\d[\d.]*%|\d+(?= חודשים)|(?<=החודשים: )\d+)/g

/**
 * A reply's text with its **marked** spans in bold. Only this one mark is read: the reply stays
 * plain text otherwise, and an unclosed mark (a reply still streaming) shows as typed.
 *
 * A marked span alone on its line is a section heading: it renders as a block whose own margin
 * replaces the line breaks after it, so a heading sits half a line above its text rather than a
 * whole empty line.
 *
 * run renders each run of text between and inside the marks; by default the text itself.
 */
export function withBold(
  text: string,
  run: (text: string) => ReactNode = (text) => text,
): ReactNode[] {
  // split puts each captured span at an odd index, between the plain runs around it.
  const parts = text.split(BOLD)
  const isHeading = (index: number) => {
    const before = parts[index - 1]
    const after = parts[index + 1]
    return (before === '' || before.endsWith('\n')) && (after === '' || after.startsWith('\n'))
  }
  return parts.map((part, index) => {
    if (index % 2 === 0) {
      const plain = index > 0 && isHeading(index - 1) ? part.replace(/^\n+/, '') : part
      return <Fragment key={index}>{run(plain)}</Fragment>
    }
    return isHeading(index) ? (
      <strong key={index} className="reply-heading">
        {run(part)}
      </strong>
    ) : (
      <strong key={index}>{run(part)}</strong>
    )
  })
}

/** A table of a reply: its heading cells, then the cells of each row. */
interface ReplyTable {
  head: string[]
  rows: string[][]
}

/** A line of a Markdown table, "| a | b |"; under the headings, a line of dashes and colons. */
const TABLE_ROW = /^\s*\|.*\|\s*$/
const TABLE_RULE = /^\s*\|[\s:|-]*-[\s:|-]*\|\s*$/

function cellsOf(line: string): string[] {
  return line
    .trim()
    .slice(1, -1)
    .split('|')
    .map((cell) => cell.trim())
}

/**
 * A reply's text cut into its runs of plain text and its tables, in order. A table is a heading
 * line, a line of dashes under it and the rows that follow, as Markdown writes one; the empty
 * lines around it are dropped, since the table's own margin sets it apart.
 */
function tablesIn(text: string): (string | ReplyTable)[] {
  const lines = text.split('\n')
  const blocks: (string | ReplyTable)[] = []
  let plain: string[] = []
  const closePlain = () => {
    if (plain.length > 0) blocks.push(plain.join('\n'))
    plain = []
  }
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index]
    const ruled = index + 1 < lines.length && TABLE_RULE.test(lines[index + 1])
    if (!TABLE_ROW.test(line) || !ruled) {
      const underTable = plain.length === 0 && blocks.length > 0
      if (line !== '' || !underTable) plain.push(line)
      continue
    }
    while (plain.at(-1) === '') plain.pop()
    closePlain()
    const table: ReplyTable = { head: cellsOf(line), rows: [] }
    for (index += 2; index < lines.length && TABLE_ROW.test(lines[index]); index++) {
      table.rows.push(cellsOf(lines[index]))
    }
    index -= 1
    blocks.push(table)
  }
  closePlain()
  return blocks
}

/** Words of a reply that lead somewhere: the phrase as the reply writes it, what the link says
 * it opens, and what a tap on it does. */
export interface ReplyLink {
  phrase: string
  title: string
  onOpen: () => void
}

function escaped(phrase: string): string {
  return phrase.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** The class of a value that is interest or holds it: a rate, an interest sum, a total paid. */
export const INTEREST_VALUE = 'interest-value'

/** Which values of a text are interest: every percentage, or the value at this place, from 1. */
export type InterestValues = 'rates' | number

/**
 * A reply as withBold renders it, with every amount, percentage and number of months in the
 * colour of a value, so a person skimming a long reply finds its figures.
 *
 * rateClass, when given, also marks the text's first percentage, the rate the text is about:
 * a card passes the class of a rate above the market.
 *
 * interest names the values that take the colour of interest instead: a card's rates, or the
 * interest sum that opens its interest line.
 *
 * links turns the first appearance of each phrase into a link; a phrase the text lacks is left
 * out, and of two phrases that overlap the longer one is linked.
 *
 * A table the reply wrote in Markdown renders as a table, its cells marked the same way.
 */
export function withValues(
  text: string,
  rateClass?: string,
  links: ReplyLink[] = [],
  interest?: InterestValues,
): ReactNode[] {
  let rateMarked = rateClass === undefined
  let valuesSeen = 0
  // split puts each captured value at an odd index, between the plain runs around it.
  const values = (run: string) =>
    run.split(VALUE).map((part, index) => {
      if (index % 2 === 0) return part
      const isRate = !rateMarked && part.endsWith('%')
      if (isRate) rateMarked = true
      valuesSeen += 1
      const isInterest = interest === 'rates' ? part.endsWith('%') : valuesSeen === interest
      const classes = ['reply-value', isInterest && INTEREST_VALUE, isRate && rateClass]
      return (
        <span key={index} className={classes.filter(Boolean).join(' ')}>
          {part}
        </span>
      )
    })
  const byLength = [...links].sort((a, b) => b.phrase.length - a.phrase.length)
  const phrases = new RegExp(`(${byLength.map((link) => escaped(link.phrase)).join('|')})`, 'g')
  const linked = new Set<string>()
  const linkedRun = (run: string) =>
    run.split(phrases).map((part, index) => {
      const first = index % 2 === 1 && !linked.has(part)
      const link = first ? links.find((l) => l.phrase === part) : undefined
      if (link === undefined) return <Fragment key={index}>{values(part)}</Fragment>
      linked.add(part)
      return (
        <button
          key={index}
          type="button"
          className="underline-link reply-link"
          title={link.title}
          onClick={link.onOpen}
        >
          {part}
        </button>
      )
    })
  const marked = (run: string) => withBold(run, links.length === 0 ? values : linkedRun)
  const blocks = tablesIn(text)
  if (blocks.every((block) => typeof block === 'string')) return marked(text)
  return blocks.map((block, index) =>
    typeof block === 'string' ? (
      <Fragment key={index}>{marked(block)}</Fragment>
    ) : (
      <div key={index} className="reply-table">
        <table>
          <thead>
            <tr>
              {block.head.map((cell, column) => (
                <th key={column} scope="col">
                  {marked(cell)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, line) => (
              <tr key={line}>
                {row.map((cell, column) => (
                  <td key={column}>{marked(cell)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    ),
  )
}
