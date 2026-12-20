import { CALCULATE_BY, CEILING_LABEL, TERM_BOX_LABEL } from './copy.ts'

interface Props {
  /** The radio group's name, unique on the page. */
  name: string
  byCeiling: boolean
  disabled: boolean
  onChoose: (byCeiling: boolean) => void
}

/** The choice of what a term is worked out from: a maximum payment, offered first, or the
 * number of months itself. */
export function CalculateBy({ name, byCeiling, disabled, onChoose }: Props) {
  return (
    <fieldset className="calculate-by">
      <legend>{CALCULATE_BY}</legend>
      <span className="opening-choices">
        {[true, false].map((ceilingChosen) => (
          <label key={String(ceilingChosen)} className="opening-choice">
            <input
              type="radio"
              name={name}
              checked={byCeiling === ceilingChosen}
              disabled={disabled}
              onChange={() => onChoose(ceilingChosen)}
            />
            {ceilingChosen ? CEILING_LABEL : TERM_BOX_LABEL}
          </label>
        ))}
      </span>
    </fieldset>
  )
}
