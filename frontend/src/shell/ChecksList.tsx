import { useEffect, useId, useRef, useState } from 'react'
import type { CheckSummary } from '../api/types.ts'
import { CHIP_EXAMPLE, listedTitle, termText } from '../check/copy.ts'
import { withValues } from '../check/emphasis.tsx'
import {
  ARCHIVED,
  ARCHIVED_GROUP,
  CHECKS_HEADING,
  AWAITING_LIST_TITLE,
  CANCEL_NEW_CHECK,
  FINANCES_LINK,
  MORTGAGES_ONLY,
  NEW_CHECK,
  OFFER_EVALUATED,
  RECOMMENDATION_READY,
  SHOW_FEWER_CHECKS,
  archiveLabel,
  awaitingLabel,
  awaitingLink,
  cloneLabel,
  datesText,
  hideTracks,
  restoreLabel,
  showMoreChecks,
  showTracks,
  trackEndsLine,
  trackKindLine,
  trackNumber,
  TRACK_ENDS,
  FOLDER_OWED_HINT,
  FOLDER_REPAID_HINT,
  perMonth,
  trackAmount,
  tracksCount,
  trackSums,
} from './copy.ts'
import { Icon } from './Icon.tsx'
import { trackCells } from './trackCells.tsx'
import type { IconName } from './Icon.tsx'

/**
 * The yellow count of a check's offers awaiting their lenders, which opens their list. It flashes
 * for two seconds after each change of the count, so a person looking at the conversation notices
 * that an offer joined the list or left it. A check with none shows nothing; the count stays
 * mounted meanwhile, so the first offer flashes too, and a page that loads with offers does not.
 */
export function AwaitingCount({
  count,
  open,
  onToggle,
}: {
  count: number
  open: boolean
  onToggle: () => void
}) {
  const [shown, setShown] = useState(count)
  const [changes, setChanges] = useState(0)
  if (shown !== count) {
    setShown(count)
    setChanges(changes + 1)
  }
  if (count === 0) return null
  return (
    <button
      // A new element per change, so the flash plays again from its start.
      key={changes}
      type="button"
      className={changes > 0 ? 'check-awaiting check-awaiting-flash' : 'check-awaiting'}
      aria-label={awaitingLabel(count)}
      title={awaitingLabel(count)}
      aria-expanded={open}
      onClick={onToggle}
    >
      {count}
    </button>
  )
}

/** Whether the check holds the person's work: a message, a loan, as a loaded mortgage track
 * holds with no message of the person, or the folder mark, which a mortgage folder holds before
 * any message. */
function holdsWork(check: CheckSummary): boolean {
  return check.messages !== null || check.loan !== null || check.folder
}

/** A live check with no work and no finances: it shows the opening card and holds nothing. */
export function isUnused(check: CheckSummary): boolean {
  return !check.archived && !holdsWork(check) && !check.has_finances
}

/** The checks of group that are the tracks of folder, which the list nests under it by their
 * number, as the bank's statement lists them; a track with no number follows them. */
export function tracksOf(folder: CheckSummary, group: CheckSummary[]): CheckSummary[] {
  if (!folder.folder) return []
  const numberOf = (check: CheckSummary) => {
    const number = check.track === null ? '' : trackNumber(check.track)
    return number === '' ? Infinity : Number(number)
  }
  return group
    .filter((check) => check.folder_id === folder.id)
    .sort((a, b) => numberOf(a) - numberOf(b))
}

/** The checks of group that stand in the list on their own: every check but a track whose folder
 * is in the group with it. A track archived alone stands on its own among the archived checks,
 * since its folder is live. */
function standing(group: CheckSummary[]): CheckSummary[] {
  const folders = new Set(group.filter((check) => check.folder).map((check) => check.id))
  return group.filter((check) => check.folder_id === null || !folders.has(check.folder_id))
}

/**
 * The live checks that show whether or not the rest are folded away: the newest one the person
 * has used, and before or after it any check still unused, so a new check stands beside the
 * work it follows. A mortgage folder is pinned with its tracks, which never count on their own.
 */
export function pinnedChecks(live: CheckSummary[]): CheckSummary[] {
  const alone = standing(live)
  const newestUsed = alone.find((check) => !isUnused(check))
  const pinned = alone.filter((check) => check === newestUsed || isUnused(check))
  return [...pinned, ...pinned.flatMap((check) => tracksOf(check, live))]
}

interface Props {
  /** The live checks, and the archived ones once they are fetched. */
  checks: CheckSummary[]
  /** How many archived checks the person holds, fetched or not. */
  archivedCount: number
  selectedId: string | null
  onSelect: (id: string) => void
  onCreate: () => void
  /** Whether the live checks that are not pinned show. Its owner keeps this, and the same for
   * the archived group, across a switch of checks. */
  moreOpen: boolean
  onMoreToggle: (open: boolean) => void
  /** Removes an unused check. */
  onCancel: (id: string) => void
  /** Whether the archived group is unfolded. */
  archivedOpen: boolean
  onArchivedToggle: (open: boolean) => void
  /** Asks for the archived checks before their group is unfolded. */
  onArchivedWanted: () => void
  /** Whether only the mortgage checks are listed. Its owner keeps the tick across a switch of
   * checks. */
  mortgagesTicked: boolean
  onMortgagesTick: (ticked: boolean) => void
  /** The mortgage folders whose tracks the person shows; every other folder is folded. Its owner
   * keeps them across a switch of checks. */
  openFolders: ReadonlySet<string>
  onFolderToggle: (id: string, open: boolean) => void
  onClone: (id: string) => void
  onArchive: (id: string) => void
  onRestore: (id: string) => void
  onOpenAwaiting: (checkId: string, awaitingId: string) => void
  /** Whether the open check shows its finances line. */
  financesShown: boolean
  /** The open check's term card takes the ceiling, so its finances link is not offered. */
  financesLocked: boolean
  onFinancesToggle: (id: string) => void
}

/**
 * The person's checks, newest first, with the one open marked, and a plus icon beside the heading
 * that opens a new one. The pinned live checks always show (pinnedChecks); the others show too
 * until the person folds them away with the chevron under the live checks, to shorten a long list,
 * and the chevron appears only when there are others. A check with a recommendation has a ready
 * chip when it compares more than one option, an evaluated chip when its card holds one real offer
 * alone, or only an example chip while it rests on examples, which nobody can take, so there is
 * nothing to recommend yet. The archived checks follow the live ones in their own group, folded
 * until the person opens it or jumps to one of them, or unfolded on load when every check is
 * archived, so they neither mix with the live checks nor fill the sidebar. The group's heading
 * counts them from archivedCount, since its items arrive only once the group is shown. A check the
 * person has written to has a duplicate icon, and when live an archive icon; one showing only the
 * opening card has neither, since it has nothing to copy or keep. While it also holds no finances
 * it has a cancel icon that deletes it, unless it is the person's only check, which a new one would
 * replace at once. An archived check has a restore icon. Archiving is the only way a used check
 * leaves the live list: deleting one would delete its events and so shrink the dashboard's past
 * days, while an unused check has no events. A live check with offers awaiting the lender's answer
 * has a yellow bubble counting them, which unfolds under the check a list of links, one per offer,
 * each opening the check on its conversation; the list is gone with the bubble once no offer waits.
 * A check with a payment ceiling or a finances figure has a finances link on its months row, which
 * opens the check on its conversation with the finances line shown, and hides the line again on a
 * second tap; the open check has no such link while its term card takes an answer. A check's item
 * in the list is a container rather than one button so the finances link can sit inside it: the
 * select button holds the title, its click area stretches over the item, and it takes the item's
 * text as its name. A person who holds both mortgage checks and others has a checkbox beside the
 * heading that leaves only the mortgage checks in the list, live and archived; a live check with no
 * loan yet stays, since a new check may become either. The archived group then shows only when an
 * archived check is a mortgage check. The tick lasts until the page reloads. A mortgage folder is
 * titled as one and counts as a mortgage check; it has the archive icon and no cancel icon. The
 * checks of the tracks loaded in it are listed under it by their numbers, each on one line of five
 * columns that never wraps: its number, its kind as banks abbreviate it, with the full words in a
 * tooltip, its rate, its amount and the month it ends, with its months in a tooltip; a row of the
 * folder totals what they owe and, after an arrow, what they repay with their interest, each with a
 * tooltip, and its last row counts them and gives what they pay a month under that total. The track
 * that is open shows in place as a check's usual item, with a row for its kind in full and its
 * rate, and a months row that gives the month it ends with the months after it, so one track at
 * most is unfolded. A folder starts with its tracks hidden; a chevron before that count shows them
 * and hides them again, and the open track's folder always shows them. Archiving a folder archives
 * its tracks with it and restoring it restores them, so a track under an archived folder has no
 * restore icon of its own, while a track under a live folder has the archive icon. Neither a folder
 * nor a track loaded in one has the duplicate icon: a copy of a folder would hold none of its
 * tracks, and a track's terms come from the bank.
 */
export function ChecksList({
  checks,
  archivedCount,
  selectedId,
  onSelect,
  onCreate,
  moreOpen,
  onMoreToggle,
  onCancel,
  archivedOpen,
  onArchivedToggle,
  onArchivedWanted,
  mortgagesTicked,
  onMortgagesTick,
  openFolders,
  onFolderToggle,
  onClone,
  onArchive,
  onRestore,
  onOpenAwaiting,
  financesShown,
  financesLocked,
  onFinancesToggle,
}: Props) {
  const idPrefix = useId()
  const [awaitingOpenId, setAwaitingOpenId] = useState<string | null>(null)
  const nav = useRef<HTMLElement>(null)
  // The check last brought into view, so a list drawn anew does not pull the person's own
  // scrolling back to the open check.
  const shownId = useRef<string | null>(null)

  // A check opened from a link in the chat may sit far down the list, so its item scrolls into
  // view. A check created in this turn joins the list on its next fetch, and scrolls then.
  useEffect(() => {
    if (selectedId === null || selectedId === shownId.current) return
    const selected = nav.current!.querySelector('.check-select[aria-current="true"]')
    if (selected === null) return
    shownId.current = selectedId
    selected.scrollIntoView({ block: 'nearest' })
  }, [selectedId, checks])
  const isMortgage = (check: CheckSummary) =>
    check.folder || (check.loan !== null && check.loan.mortgage)
  const isOtherLoan = (check: CheckSummary) => check.loan !== null && !check.loan.mortgage
  const canFilter = checks.some(isMortgage) && checks.some(isOtherLoan)
  const mortgagesOnly = canFilter && mortgagesTicked
  const listed = mortgagesOnly ? checks.filter((check) => !isOtherLoan(check)) : checks
  const live = listed.filter((check) => !check.archived)
  const archived = checks.filter((check) => check.archived && (!mortgagesOnly || isMortgage(check)))
  // Ticking the checkbox fetches the archived checks, so until they arrive the filtered list
  // holds none and its group stays hidden.
  const archivedShown = mortgagesOnly ? archived.length : archivedCount
  const liveStanding = standing(live)
  const pinned = standing(pinnedChecks(live))
  const folded = liveStanding.length - pinned.length

  /** One icon of a check's actions, named for a screen reader and on hover by what it does. */
  const action = (
    icon: IconName,
    kind: 'check-primary' | 'check-archive' | 'check-cancel',
    label: (title: string) => string,
    run: () => void,
    check: CheckSummary,
  ) => {
    const name = label(listedTitle(check))
    return (
      <button
        type="button"
        className={`check-action ${kind}`}
        aria-label={name}
        title={name}
        onClick={run}
      >
        <Icon name={icon} />
      </button>
    )
  }

  /** A track that is not open, on one line under its folder: its figures, its last month after
   * "עד". */
  const line = (track: CheckSummary) => (
    <li key={track.id}>
      <button type="button" className="check-line" onClick={() => onSelect(track.id)}>
        {trackCells(track).map(({ key, title, content }) => (
          <span
            key={key}
            className={key === 'ends' ? 'check-term' : `check-line-${key}`}
            title={title}
          >
            {key === 'ends' && content !== null ? <>{TRACK_ENDS} {content}</> : content}
          </span>
        ))}
      </button>
    </li>
  )

  /** group holds the checks listed with check, live or archived, among them its tracks when it
   * is a folder; inFolder marks a track listed under its folder. */
  const item = (check: CheckSummary, group: CheckSummary[], inFolder = false) => {
    const id = (part: string) => `${idPrefix}${check.id}-${part}`
    const tracks = tracksOf(check, group)
    const tracksOpen =
      openFolders.has(check.id) || tracks.some((track) => track.id === selectedId)
    const sums = tracks.length > 0 ? trackSums(tracks) : null
    const loadedInFolder = check.folder_id !== null
    const hasTerm = check.term_months !== null
    const financesLink = check.has_finances && !(financesLocked && check.id === selectedId)
    const ready = check.recommendation !== null && !check.archived
    const nameParts = [
      'title',
      ...(check.track !== null ? ['kind'] : []),
      ...(hasTerm ? ['term'] : []),
      ...(sums !== null && sums.owed !== null ? ['owed'] : []),
      ...(sums !== null && sums.repaid !== null ? ['repaid'] : []),
      ...(sums !== null ? ['tracks'] : []),
      ...(sums !== null && sums.monthly !== null ? ['monthly'] : []),
      ...(ready ? ['chips'] : []),
      ...(check.archived ? ['archived'] : []),
    ]
    return (
      <li key={check.id} className="check-entry">
        <div className="check-item">
          <button
            type="button"
            className="check-select"
            aria-current={check.id === selectedId ? 'true' : undefined}
            aria-labelledby={nameParts.map(id).join(' ')}
            onClick={() => onSelect(check.id)}
          >
            <span id={id('title')} className="check-title">
              {withValues(listedTitle(check))}
            </span>
          </button>
          {check.track !== null && (
            <span id={id('kind')} className="check-term-row">
              {withValues(trackKindLine(check.track))}
            </span>
          )}
          {(hasTerm || financesLink) && (
            <span className="check-term-row">
              {check.term_months !== null && (
                <span id={id('term')} className="check-term">
                  {withValues(
                    check.track === null
                      ? termText(check.term_months)
                      : trackEndsLine(check.created_at, check.term_months),
                  )}
                </span>
              )}
              {hasTerm && financesLink && <span aria-hidden="true"> · </span>}
              {financesLink && (
                <button
                  type="button"
                  className="underline-link check-finances"
                  aria-expanded={financesShown && check.id === selectedId}
                  onClick={() => onFinancesToggle(check.id)}
                >
                  {FINANCES_LINK}
                </button>
              )}
            </span>
          )}
          {sums !== null && (
            <span className="check-sums">
              <span>
                {sums.owed !== null && (
                  <span id={id('owed')} className="check-sum" title={FOLDER_OWED_HINT}>
                    {withValues(trackAmount(sums.owed))}
                  </span>
                )}
              </span>
              <span aria-hidden="true">{sums.owed !== null && sums.repaid !== null && '←'}</span>
              <span>
                {sums.repaid !== null && (
                  <span id={id('repaid')} className="check-sum" title={FOLDER_REPAID_HINT}>
                    {withValues(trackAmount(sums.repaid))}
                  </span>
                )}
              </span>
              <span>
                <button
                  type="button"
                  className="check-fold"
                  aria-expanded={tracksOpen}
                  aria-label={(tracksOpen ? hideTracks : showTracks)(listedTitle(check))}
                  title={(tracksOpen ? hideTracks : showTracks)(listedTitle(check))}
                  onClick={() => onFolderToggle(check.id, !tracksOpen)}
                >
                  <Icon name={tracksOpen ? 'chevronDown' : 'chevronLeft'} />
                </button>
                <span id={id('tracks')}>{tracksCount(tracks.length)}</span>
              </span>
              <span />
              <span id={id('monthly')}>
                {sums.monthly !== null && withValues(perMonth(sums.monthly))}
              </span>
            </span>
          )}
          {ready && (
            <span id={id('chips')} className="check-chips">
              {check.recommends_examples_only ? (
                <span className="chip chip-example">{CHIP_EXAMPLE}</span>
              ) : (
                <span className="chip chip-green">
                  {check.compares_options ? RECOMMENDATION_READY : OFFER_EVALUATED}
                </span>
              )}
            </span>
          )}
          {check.archived && (
            <span id={id('archived')} className="chip chip-gray">
              {ARCHIVED}
            </span>
          )}
        </div>
        <div className="check-foot">
          {check.messages !== null && (
            <p className="check-dates">
              {datesText(check.messages.first_at, check.messages.last_at)}
            </p>
          )}
          <div className="check-actions">
            {!check.archived && (
              <AwaitingCount
                count={check.awaiting_offers.length}
                open={awaitingOpenId === check.id}
                onToggle={() => setAwaitingOpenId(awaitingOpenId === check.id ? null : check.id)}
              />
            )}
            {holdsWork(check) &&
              !check.folder &&
              !loadedInFolder &&
              action('copy', 'check-primary', cloneLabel, () => onClone(check.id), check)}
            {check.archived &&
              !inFolder &&
              action('restore', 'check-primary', restoreLabel, () => onRestore(check.id), check)}
            {!check.archived &&
              holdsWork(check) &&
              action('archive', 'check-archive', archiveLabel, () => onArchive(check.id), check)}
            {isUnused(check) &&
              checks.filter((each) => !each.archived).length + archivedCount > 1 &&
              action(
                'close',
                'check-cancel',
                () => CANCEL_NEW_CHECK,
                () => onCancel(check.id),
                check,
              )}
          </div>
        </div>
        {awaitingOpenId === check.id && !check.archived && check.awaiting_offers.length > 0 && (
          <div className="check-awaiting-list">
            <p>{AWAITING_LIST_TITLE}</p>
            <ul>
              {check.awaiting_offers.map((offer) => (
                <li key={offer.id}>
                  <button type="button" onClick={() => onOpenAwaiting(check.id, offer.id)}>
                    {awaitingLink(offer.lender, offer.monthly_payment)}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {tracksOpen && tracks.length > 0 && (
          <ul className="check-tracks">
            {tracks.map((track) =>
              track.id === selectedId ? item(track, group, true) : line(track),
            )}
          </ul>
        )}
      </li>
    )
  }

  return (
    <nav ref={nav} className="checks-list" aria-label={CHECKS_HEADING}>
      <div className="checks-heading">
        <h2 className="panel-title">{CHECKS_HEADING}</h2>
        {canFilter && (
          <label className="checks-mortgages">
            {MORTGAGES_ONLY}
            <input
              type="checkbox"
              checked={mortgagesTicked}
              onChange={(event) => {
                onMortgagesTick(event.target.checked)
                if (event.target.checked) onArchivedWanted()
              }}
            />
          </label>
        )}
        {/* An unused check is already a new one, and its own item opens it. */}
        <button
          type="button"
          className="primary checks-new"
          aria-label={NEW_CHECK}
          title={NEW_CHECK}
          onClick={onCreate}
          disabled={live.some(isUnused)}
        >
          <Icon name="plus" />
        </button>
      </div>
      <ul>{(moreOpen ? liveStanding : pinned).map((check) => item(check, live))}</ul>
      {folded > 0 && (
        <button
          type="button"
          className="checks-more"
          aria-expanded={moreOpen}
          aria-label={moreOpen ? SHOW_FEWER_CHECKS : showMoreChecks(folded)}
          title={moreOpen ? SHOW_FEWER_CHECKS : showMoreChecks(folded)}
          onClick={() => onMoreToggle(!moreOpen)}
        >
          <Icon name={moreOpen ? 'chevronUp' : 'chevronDown'} />
        </button>
      )}
      {archivedShown !== 0 && (
        <details
          className="checks-archived"
          open={archivedOpen}
          onToggle={(event) => onArchivedToggle(event.currentTarget.open)}
        >
          <summary>{ARCHIVED_GROUP(archivedShown)}</summary>
          <ul>{standing(archived).map((check) => item(check, archived))}</ul>
        </details>
      )}
    </nav>
  )
}
