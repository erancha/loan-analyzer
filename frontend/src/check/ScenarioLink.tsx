import { SCENARIO_RECALLED, TO_SCENARIO } from './copy.ts'
import { highlight } from './highlight.ts'
import { scenarioTableId } from './ScenarioTable.tsx'

/**
 * Stands where a scenario's table would have been shown again: the conversation already holds
 * that table with the same rows, so one line says so and its link scrolls to the table and
 * highlights it for a moment.
 */
export function ScenarioLink({ tableId }: { tableId: string }) {
  function showTable() {
    const table = document.getElementById(scenarioTableId(tableId))
    if (table === null) throw new Error(`no scenario table ${tableId} on the page`)
    table.scrollIntoView({ behavior: 'smooth', block: 'center' })
    highlight(table)
  }
  return (
    <div className="bubble bubble-assistant" role="note">
      {SCENARIO_RECALLED}{' '}
      <button type="button" className="underline-link to-scenario" onClick={showTable}>
        {TO_SCENARIO}
      </button>
    </div>
  )
}
