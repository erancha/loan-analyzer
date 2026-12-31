import { parseDate } from '@internationalized/date'
import {
  Button,
  Calendar,
  CalendarCell,
  CalendarGrid,
  DateInput,
  DatePicker,
  DateSegment,
  Dialog,
  Group,
  Heading,
  I18nProvider,
  Label,
  Popover,
} from 'react-aria-components'
import { Icon } from '../shell/Icon.tsx'
import { DATE_CALENDAR, DATE_PARTS } from './copy.ts'

// Israel's order of a date, day.month.year, with a Hebrew calendar of weeks that start on Sunday,
// whatever language the browser itself is set to; the browser's own date box follows the
// browser's language and ignores the page's.
const DATE_LOCALE = 'he-IL'

interface Props {
  label: string
  /** The day as an ISO date, or empty while the box holds no whole day. */
  value: string
  disabled: boolean
  /** Receives the day as an ISO date once it is typed whole or picked, and empty when a part is
   * cleared. */
  onChange: (value: string) => void
}

/**
 * A box that takes a day: typed as day, month and year, part by part, or picked from the month
 * its calendar button opens. The day reads left to right as the page writes dates, 14.02.2022,
 * on a page that reads right to left. Only a day the calendar holds can be typed: a part past
 * its range is not taken, and a month's length follows the month and year.
 */
export function DateBox({ label, value, disabled, onChange }: Props) {
  return (
    <I18nProvider locale={DATE_LOCALE}>
      {/* React Aria keeps the browser's own date box, unseen, beside the picker; the wrapper
          holds the two together, so the demo's replay finds that box from the picker. */}
      <div className="date-box">
        <DatePicker
          value={value === '' ? null : parseDate(value)}
          isDisabled={disabled}
          shouldForceLeadingZeros
          onChange={(day) => onChange(day === null ? '' : day.toString())}
        >
          <Label className="date-box-label">{label}</Label>
          <Group className="date-box-input">
            <DateInput className="date-box-parts" dir="ltr">
              {(segment) => (
                <DateSegment segment={segment} className="date-box-part">
                  {({ isPlaceholder, text, type }) =>
                    isPlaceholder && type in DATE_PARTS
                      ? DATE_PARTS[type as keyof typeof DATE_PARTS]
                      : text
                  }
                </DateSegment>
              )}
            </DateInput>
            <Button className="date-box-open" aria-label={DATE_CALENDAR}>
              <Icon name="calendar" />
            </Button>
          </Group>
          <Popover className="date-box-popover">
            <Dialog className="date-box-dialog">
              <Calendar>
                <header className="date-box-month">
                  <Button slot="previous">
                    <Icon name="chevronRight" />
                  </Button>
                  <Heading className="date-box-heading" />
                  <Button slot="next">
                    <Icon name="chevronLeft" />
                  </Button>
                </header>
                <CalendarGrid className="date-box-grid">
                  {(date) => <CalendarCell date={date} className="date-box-day" />}
                </CalendarGrid>
              </Calendar>
            </Dialog>
          </Popover>
        </DatePicker>
      </div>
    </I18nProvider>
  )
}
