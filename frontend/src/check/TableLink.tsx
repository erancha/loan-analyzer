import { highlight } from './highlight.ts'

interface Props {
  /** The id of the table's element on the page. */
  targetId: string
  /** The line that says the table is already in the conversation. */
  note: string
  /** The link's text. */
  label: string
}

/**
 * Stands where a table would have been shown again: the conversation already holds that table
 * with the same figures, so one line says so and its link scrolls to the table and highlights it
 * for a moment. It moves nothing until clicked, so the reply beside it stays in view.
 */
export function TableLink({ targetId, note, label }: Props) {
  function showTable() {
    const table = document.getElementById(targetId)
    if (table === null) throw new Error(`no table ${targetId} on the page`)
    table.scrollIntoView({ behavior: 'smooth', block: 'center' })
    highlight(table)
  }
  return (
    <div className="bubble bubble-assistant" role="note">
      {note}{' '}
      <button type="button" className="underline-link to-table" onClick={showTable}>
        {label}
      </button>
    </div>
  )
}
