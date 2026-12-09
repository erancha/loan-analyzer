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

/**
 * A reply as withBold renders it, with every amount, percentage and number of months in the
 * colour of a value, so a person skimming a long reply finds its figures.
 *
 * rateClass, when given, also marks the text's first percentage, the rate the text is about:
 * a card passes the class of a rate above the market.
 *
 * links turns the first appearance of each phrase into a link; a phrase the text lacks is left
 * out, and of two phrases that overlap the longer one is linked.
 */
export function withValues(
  text: string,
  rateClass?: string,
  links: ReplyLink[] = [],
): ReactNode[] {
  let rateMarked = rateClass === undefined
  // split puts each captured value at an odd index, between the plain runs around it.
  const values = (run: string) =>
    run.split(VALUE).map((part, index) => {
      if (index % 2 === 0) return part
      const isRate = !rateMarked && part.endsWith('%')
      if (isRate) rateMarked = true
      return (
        <span key={index} className={isRate ? `reply-value ${rateClass}` : 'reply-value'}>
          {part}
        </span>
      )
    })
  if (links.length === 0) return withBold(text, values)
  const byLength = [...links].sort((a, b) => b.phrase.length - a.phrase.length)
  const phrases = new RegExp(`(${byLength.map((link) => escaped(link.phrase)).join('|')})`, 'g')
  const linked = new Set<string>()
  return withBold(text, (run) =>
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
    }),
  )
}
