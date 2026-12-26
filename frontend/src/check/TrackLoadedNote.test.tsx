import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Component, type ReactNode } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import type { CheckView, LoanRequest } from '../api/types.ts'
import { trackLoaded } from '../test/fixtures.ts'
import { checkTitle, FOLDER_TITLE, TRACK_SOURCE_DELETED, trackSourceLine } from './copy.ts'
import { TrackLoadedNote } from './TrackLoadedNote.tsx'

const SOURCE = 'c-source'

const TRACK_LOAN: LoanRequest = { purpose: null, amount: '617517', mortgage: true }

const AT = '2026-12-18T09:00:00Z'
const FOLDER: CheckView = { id: SOURCE, created_at: AT, archived: false, kind: 'folder', lender: null }
const TRACK: CheckView = {
  id: SOURCE,
  created_at: AT,
  archived: false,
  kind: 'loan',
  loan: TRACK_LOAN,
  term_months: null,
  payment_ceiling: null,
  ceiling_source: null,
  finances: { net_fixed_income: null, fixed_expenses: null },
  options: [],
  recommendation: null,
}

function stubSource(status: number, body: unknown) {
  const fetchStub = vi.fn(() =>
    Promise.resolve(new Response(JSON.stringify(body), { status })),
  )
  vi.stubGlobal('fetch', fetchStub)
  return fetchStub
}

function renderNote(sourceCheckId: string | undefined) {
  const onOpenCheck = vi.fn()
  const track = { ...trackLoaded.data, source_check_id: sourceCheckId }
  render(
    <Caught>
      <TrackLoadedNote track={track} onOpenCheck={onOpenCheck} />
    </Caught>,
  )
  return onOpenCheck
}

/** Shows the error a child throws, so a test can tell a thrown failure from a rendered line. */
class Caught extends Component<{ children: ReactNode }, { error: unknown }> {
  state = { error: null as unknown }

  static getDerivedStateFromError(error: unknown) {
    return { error }
  }

  render() {
    return this.state.error === null ? (
      this.props.children
    ) : (
      <p role="alert">{String(this.state.error)}</p>
    )
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('a folder source shows the folder title as a link to the folder', async () => {
  const fetchStub = stubSource(200, FOLDER)
  const onOpenCheck = renderNote(SOURCE)

  const link = await screen.findByRole('button', { name: FOLDER_TITLE })
  expect(link.closest('p')?.textContent).toBe(trackSourceLine(FOLDER_TITLE))
  expect(fetchStub).toHaveBeenCalledWith(`/api/checks/${SOURCE}`, undefined)
  await userEvent.click(link)
  expect(onOpenCheck).toHaveBeenCalledWith(SOURCE)
})

test("a track source shows that check's own title", async () => {
  stubSource(200, TRACK)
  renderNote(SOURCE)

  const link = await screen.findByRole('button', { name: checkTitle(TRACK_LOAN) })
  expect(link.closest('p')?.textContent).toBe(trackSourceLine(checkTitle(TRACK_LOAN)))
})

test('an archived source still links', async () => {
  stubSource(200, { ...FOLDER, archived: true })
  const onOpenCheck = renderNote(SOURCE)

  await userEvent.click(await screen.findByRole('button', { name: FOLDER_TITLE }))
  expect(onOpenCheck).toHaveBeenCalledWith(SOURCE)
})

test('a deleted source shows the deleted line with no link', async () => {
  stubSource(404, { detail: 'check not found' })
  renderNote(SOURCE)

  expect(await screen.findByText(TRACK_SOURCE_DELETED)).toBeInTheDocument()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

test('any other failure of the source request is thrown', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  stubSource(500, { detail: 'boom' })
  renderNote(SOURCE)

  expect(await screen.findByRole('alert')).toHaveTextContent('boom')
})

test('a track with no source shows no source line and sends no request', () => {
  const fetchStub = stubSource(200, FOLDER)
  renderNote(undefined)

  expect(screen.queryByText(/^מתוך/)).not.toBeInTheDocument()
  expect(fetchStub).not.toHaveBeenCalled()
})

test('the note shows no source line while the source request is in flight', () => {
  vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
  renderNote(SOURCE)

  expect(screen.queryByText(/^מתוך/)).not.toBeInTheDocument()
  expect(screen.getByRole('note')).toBeInTheDocument()
})
