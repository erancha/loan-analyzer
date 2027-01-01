import { withOffers } from '../api/kinds.ts'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  archiveCheck,
  cloneCheck,
  createCheck,
  deleteCheck,
  getAccountData,
  getArchivedChecks,
  restoreCheck,
  sendMessage,
} from '../api/checks.ts'
import { ApiException, errorText } from '../api/client.ts'
import type { CheckSummary, Finances, MarketRatesByKind, User } from '../api/types.ts'
import type { AwaitingFocus } from '../check/Chat.tsx'
import { CheckPage } from '../check/CheckPage.tsx'
import { hasFinances } from '../check/FinancesPanel.tsx'
import { AccountMenu } from './AccountMenu.tsx'
import { ChecksList, isUnused, pinnedChecks, tracksOf } from './ChecksList.tsx'
import { APP_HEADER } from '../copy.ts'
import { useLatest } from '../latest.ts'
import {
  ARCHIVE_WHILE_ANSWERING,
  NEW_CHECK,
  archiveFailed,
  cancelFailed,
  cloneFailed,
  createFailed,
  loadFailed,
  restoreFailed,
  signOutFailed,
} from './copy.ts'
import { TabBar } from './TabBar.tsx'
import type { Pane } from './TabBar.tsx'
import { useMessageStatusRefresh } from './useMessageStatusRefresh.ts'
import { useTabSwipe } from './useTabSwipe.ts'

const HASH_PREFIX = '#check='

function hashedId(): string | null {
  return location.hash.startsWith(HASH_PREFIX) ? location.hash.slice(HASH_PREFIX.length) : null
}

/** When the check last moved: its latest message, or its creation while it has none. */
function lastMovedAt(check: CheckSummary): number {
  return Date.parse(check.messages === null ? check.created_at : check.messages.last_at)
}

function newestFirst(checks: CheckSummary[]): CheckSummary[] {
  return [...checks].sort((a, b) => lastMovedAt(b) - lastMovedAt(a))
}

/** A check as the list holds it between its creation's answer and the next load of the list.
 * The server gives a new check no payment ceiling, so it has finances only when the person told a
 * figure. */
function createdCheck(id: string, personHasFinances: boolean): CheckSummary {
  return {
    kind: 'new',
    id,
    created_at: new Date().toISOString(),
    archived: false,
    messages: null,
    has_finances: personHasFinances,
  }
}

interface Props {
  user: User
  /** Rejects when the server did not end the session. */
  onSignOut: () => Promise<void>
  /** The person's message status may have changed: asks the server for it again. */
  onMessagesChanged: () => void
}

/**
 * The signed-in page: header, the person's checks, and the open check laid out by CSS as three
 * columns or, on a phone, as the pane the tab bar or a sideways swipe picks. The open check is
 * kept in the URL hash.
 */
export function Shell({ user, onSignOut, onMessagesChanged }: Props) {
  useMessageStatusRefresh(user.messages, onMessagesChanged)
  // The live checks, and the archived ones once archivedShown has asked for them.
  const [checks, setChecks] = useState<CheckSummary[] | null>(null)
  const [archivedCount, setArchivedCount] = useState(0)
  // Arrives with the checks, so it is set whenever a check is open.
  const [marketRates, setMarketRates] = useState<MarketRatesByKind | null>(null)
  const [finances, setFinances] = useState<Finances | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [createError, setCreateError] = useState<string | null>(null)
  const [signOutError, setSignOutError] = useState<string | null>(null)
  const [wantedId, setWantedId] = useState(hashedId)
  // The wanted check as refresh reads it, to tell whether that check is live. It is set before
  // a refresh whose answer decides on a check the state does not name yet.
  const wantedRef = useRef(wantedId)
  // Whether a refresh also brings the archived checks. It turns on, and stays on, the first time
  // the page shows them: the group unfolded, a wanted check that is not live, or no live check.
  const archivedShown = useRef(false)
  const [pane, setPane] = useState<Pane>('chat')
  // Whether the open check holds an option or an offer awaiting its lender; until it does, its
  // recommendation pane has nothing to show, so its tab is disabled.
  const [cardReady, setCardReady] = useState(false)
  const disabledPanes: readonly Pane[] = cardReady ? [] : ['card']
  const tabSwipe = useTabSwipe(pane, setPane, disabledPanes)
  // The awaiting offer whose card the open check brings into view: the list link that opened it.
  const [focusAwaiting, setFocusAwaiting] = useState<AwaitingFocus | null>(null)
  const focusRequests = useRef(0)
  // What the checks list unfolds: the archived checks, and the live checks that are not pinned.
  // Kept here because the list is rebuilt with the check page on every switch of checks.
  const [archivedOpen, setArchivedOpen] = useState(false)
  // Whether the list shows only the mortgage checks; it lasts until the page reloads.
  const [mortgagesTicked, setMortgagesTicked] = useState(false)
  const [openFolders, setOpenFolders] = useState<ReadonlySet<string>>(new Set())
  const [moreOpen, setMoreOpen] = useState(true)
  // Whether the open check shows its finances line; each check opens with it hidden.
  const [showFinances, setShowFinances] = useState(false)
  // Whether the open check's term card takes an answer; its finances link is hidden meanwhile.
  const [termCardLive, setTermCardLive] = useState(false)
  const listedOnce = useRef(false)
  // Whether a check is being created: one creation runs at a time, so clicks that come before
  // its answer add no other check. The ref refuses them; the state disables the button during a
  // creation the button started.
  const creating = useRef(false)
  const [createPending, setCreatePending] = useState(false)
  // The type of loan the newest check was opened for, which its opening card starts on.
  const [openingType, setOpeningType] = useState<{ id: string; type: string | null } | null>(null)
  // How many archive requests wait for their answer. A load answered meanwhile may still list such
  // a check as live, so it is dropped; the load after the answer lists what the server holds.
  const archiving = useRef(0)

  const latest = useLatest()
  const refresh = useCallback(() => {
    const request = latest.begin()
    const load = async () => {
      const { checks: live, archived_count, finances, ...rates } = await getAccountData()
      const wanted = wantedRef.current
      const wantedIsLive = wanted === null || live.some((check) => check.id === wanted)
      if (archived_count > 0 && (live.length === 0 || !wantedIsLive)) archivedShown.current = true
      const archived =
        archivedShown.current && archived_count > 0 ? await getArchivedChecks() : []
      return { live, archived, archived_count, finances, rates }
    }
    return load().then(
      ({ live, archived, archived_count, finances, rates }) => {
        if (archiving.current > 0 || !latest.accept(request)) return
        setMarketRates(rates)
        setFinances(finances)
        // On the page's load the archived group starts folded, unless it holds every check: a
        // folded group would then show the person an empty list.
        if (!listedOnce.current) {
          listedOnce.current = true
          if (live.length === 0 && archived_count > 0) setArchivedOpen(true)
        }
        setChecks(newestFirst([...live, ...archived]))
        setArchivedCount(archived_count)
        setLoadError(null)
      },
      (error: unknown) => {
        if (latest.accept(request)) setLoadError(errorText(error))
      },
    )
  }, [latest])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // With no check wanted, or one that is gone, the newest live check opens, or, for a track, its
  // folder while live, so a mortgage opens folded; an archived check only when every check is.
  const newestLive = checks?.find((check) => !check.archived)
  const selected =
    checks === null
      ? null
      : (checks.find((check) => check.id === wantedId) ??
        checks.find(
          (check) =>
            newestLive?.kind === 'track' && check.id === newestLive.folder_id && !check.archived,
        ) ??
        newestLive ??
        checks[0] ??
        null)

  const select = useCallback((id: string, opening: Pane) => {
    wantedRef.current = id
    setWantedId(id)
    setCreateError(null)
    setPane(opening)
    setFocusAwaiting(null)
    setShowFinances(false)
  }, [])

  // Null until the list arrives, which brings the person's finances with the checks.
  const personHasFinances = finances === null ? null : hasFinances(finances)
  // The new check is listed and opened as soon as its creation answers, ahead of the list's next
  // load, whose answer then replaces it. A load sent before the creation would list the checks
  // without it, so its answer is dropped.
  const createAndOpen = useCallback((type: string | null = null) => {
    if (personHasFinances === null) throw new Error('a check is created once the list arrived')
    if (creating.current) return Promise.resolve()
    creating.current = true
    return createCheck().then(
      ({ id }) => {
        creating.current = false
        latest.accept(latest.begin())
        setChecks((listed) => {
          if (listed === null) throw new Error('a check is created once the list arrived')
          return newestFirst([createdCheck(id, personHasFinances), ...listed])
        })
        setOpeningType({ id, type })
        select(id, 'chat')
        return refresh()
      },
      (error: unknown) => {
        creating.current = false
        setCreateError(createFailed(errorText(error)))
      },
    )
  }, [latest, personHasFinances, refresh, select])

  // A person with no check starts in a new one, whose opening card says what a check does; the
  // page has nothing else to show them. A failed creation leaves the button to try again.
  const noChecks = checks?.length === 0
  useEffect(() => {
    if (noChecks) void createAndOpen()
  }, [noChecks, createAndOpen])
  const selectedId = selected?.id ?? null

  useEffect(() => {
    if (selectedId !== null && hashedId() !== selectedId) {
      history.replaceState(null, '', `${HASH_PREFIX}${selectedId}`)
    }
  }, [selectedId])

  // A check with a recommendation opens on its card, the answer the person comes back for; any
  // other check opens on its conversation.
  function open(id: string) {
    const check = checks?.find((listed) => listed.id === id)
    if (check === undefined) throw new Error(`check ${id} is not in the list it was picked from`)
    const held = withOffers(check)
    select(id, held === null || held.recommendation === null ? 'chat' : 'card')
  }

  // An awaiting offer is answered on its card in the conversation, so its check opens there.
  function openAwaiting(checkId: string, awaitingId: string) {
    select(checkId, 'chat')
    focusRequests.current += 1
    setFocusAwaiting({ id: awaitingId, request: focusRequests.current })
  }

  // The finances line sits above the conversation, so the link that shows it opens its check there.
  function toggleFinances(id: string) {
    if (id === selectedId && showFinances) {
      setShowFinances(false)
      return
    }
    if (id === selectedId) setPane('chat')
    else select(id, 'chat')
    setShowFinances(true)
  }

  // Fetches the archived checks on the first call; every later refresh brings them too.
  function fetchArchived() {
    if (archivedShown.current) return
    archivedShown.current = true
    void refresh()
  }

  // Folding the archived group would hide the open check when it is archived, so the newest
  // live check opens in its place; with no live check, the archived one stays open. The first
  // unfolding fetches the archived checks, which fill the open group when they arrive.
  function toggleArchived(unfolded: boolean) {
    if (checks === null || selected === null) {
      throw new Error('the archived group renders only with checks, one of them open')
    }
    setArchivedOpen(unfolded)
    if (unfolded) fetchArchived()
    if (unfolded || !selected.archived) return
    const newestLive = checks.find((check) => !check.archived)
    if (newestLive !== undefined) open(newestLive.id)
  }

  // Folding the live checks that are not pinned would hide the open check when it is one of
  // them, so the newest pinned check opens in its place.
  function toggleMore(unfolded: boolean) {
    if (checks === null || selected === null) {
      throw new Error('the fold chevron renders only with checks, one of them open')
    }
    setMoreOpen(unfolded)
    if (unfolded || selected.archived) return
    const pinned = pinnedChecks(checks.filter((check) => !check.archived))
    if (!pinned.includes(selected)) open(pinned[0].id)
  }

  // Hiding a folder's tracks would hide the open check when it is one of them, so the folder
  // opens in its place.
  function toggleFolder(id: string, shown: boolean) {
    const shownFolders = new Set(openFolders)
    if (shown) shownFolders.add(id)
    else shownFolders.delete(id)
    setOpenFolders(shownFolders)
    if (!shown && selected?.kind === 'track' && selected.folder_id === id) open(id)
  }

  // An unused check is already a new one, so it is opened instead of adding another.
  async function create(type: string | null = null) {
    const unused = checks?.find(isUnused)
    if (unused !== undefined) {
      setOpeningType({ id: unused.id, type })
      select(unused.id, 'chat')
      return
    }
    setCreatePending(true)
    try {
      await createAndOpen(type)
    } finally {
      setCreatePending(false)
    }
  }

  // A check the list does not show yet, such as a clone, is listed before it opens.
  async function openCheck(id: string) {
    if (checks === null) throw new Error(`check ${id} opened before the list arrived`)
    if (!checks.some((check) => check.id === id)) {
      wantedRef.current = id
      await refresh()
    }
    select(id, 'chat')
  }

  /** Clones a check and opens the copy, first sending it the line when one is given. */
  async function duplicate(id: string, line: string | null) {
    setCreateError(null)
    try {
      const { id: cloneId } = await cloneCheck(id)
      if (line !== null) {
        try {
          await sendMessage(cloneId, line)
        } finally {
          onMessagesChanged()
        }
      }
      await openCheck(cloneId)
    } catch (error) {
      setCreateError(cloneFailed(errorText(error)))
    }
  }

  // The archive icon: the check, and a folder's tracks with it, moves to the archived group at
  // the click, ahead of the server's answer. The group may be folded, so archiving the open check
  // opens another in its place at once: the newest live one, or a new check when none is left. A
  // refused archive brings the check back and reopens it; a new check opened meanwhile stays,
  // unused, with its cancel icon.
  async function archive(id: string) {
    if (checks === null) throw new Error(`check ${id} archived before the list arrived`)
    setCreateError(null)
    const wasOpen = id === selectedId
    const gone = new Set(
      checks
        .filter((check) => !check.archived)
        .filter((check) => check.id === id || (check.kind === 'track' && check.folder_id === id))
        .map((check) => check.id),
    )
    const place = (archived: boolean) => {
      setChecks((listed) => {
        if (listed === null) throw new Error(`check ${id} archived before the list arrived`)
        return listed.map((check) => (gone.has(check.id) ? { ...check, archived } : check))
      })
      setArchivedCount((count) => count + (archived ? gone.size : -gone.size))
    }
    archiving.current += 1
    place(true)
    let creation: Promise<void> | null = null
    if (wasOpen) {
      const newestLive = checks.find((check) => !check.archived && !gone.has(check.id))
      if (newestLive === undefined) creation = create()
      else open(newestLive.id)
    }
    // The answer drops every load sent before it, which may list the check as it was.
    const answered = () => {
      archiving.current -= 1
      latest.accept(latest.begin())
    }
    try {
      await archiveCheck(id)
      answered()
    } catch (error) {
      // A creation that answers after the reopening would open the new check over this one.
      await creation
      answered()
      place(false)
      if (wasOpen) open(id)
      setCreateError(
        error instanceof ApiException && error.status === 409
          ? ARCHIVE_WHILE_ANSWERING
          : archiveFailed(errorText(error)),
      )
    }
    await creation
    await refresh()
  }

  // The cancel icon of an unused check: the check leaves the list at the click, ahead of the
  // server's answer, and the newest live check opens. A load sent before the click would list the
  // check again, so its answer is dropped; the load after the server's answer lists what the
  // server holds, the check included when its deletion failed. A deleted check stops being the
  // wanted one, so that load does not look for it among the archived.
  async function cancel(id: string) {
    if (checks === null) throw new Error(`check ${id} cancelled before the list arrived`)
    setCreateError(null)
    latest.accept(latest.begin())
    setChecks(checks.filter((check) => check.id !== id))
    if (wantedRef.current === id) {
      wantedRef.current = null
      setWantedId(null)
    }
    try {
      await deleteCheck(id)
    } catch (error) {
      setCreateError(cancelFailed(errorText(error)))
    }
    await refresh()
  }

  async function restore(id: string) {
    setCreateError(null)
    try {
      await restoreCheck(id)
      await refresh()
    } catch (error) {
      setCreateError(restoreFailed(errorText(error)))
    }
  }

  async function signOut() {
    try {
      await onSignOut()
      history.replaceState(null, '', location.pathname + location.search)
    } catch (error) {
      setSignOutError(signOutFailed(errorText(error)))
    }
  }

  const list =
    checks === null ? null : (
      <ChecksList
        checks={checks}
        archivedCount={archivedCount}
        selectedId={selectedId}
        onSelect={open}
        onCreate={() => void create()}
        createPending={createPending}
        moreOpen={moreOpen}
        onMoreToggle={toggleMore}
        onCancel={(id) => void cancel(id)}
        archivedOpen={archivedOpen}
        onArchivedToggle={toggleArchived}
        onArchivedWanted={fetchArchived}
        mortgagesTicked={mortgagesTicked}
        onMortgagesTick={setMortgagesTicked}
        openFolders={openFolders}
        onFolderToggle={toggleFolder}
        onClone={(id) => void duplicate(id, null)}
        onArchive={(id) => void archive(id)}
        onRestore={(id) => void restore(id)}
        onOpenAwaiting={openAwaiting}
        financesShown={showFinances}
        financesLocked={termCardLive}
        onFinancesToggle={toggleFinances}
      />
    )

  return (
    <div className="shell">
      <header className="shell-header">
        <h1>{APP_HEADER}</h1>
        <AccountMenu user={user} onSignOut={() => void signOut()} />
      </header>
      {loadError !== null && (
        <p role="alert" className="error">
          {loadFailed(loadError)}
        </p>
      )}
      {[createError, signOutError].map(
        (error) =>
          error !== null && (
            <p key={error} role="alert" className="error">
              {error}
            </p>
          ),
      )}
      {selected !== null && checks !== null && marketRates !== null && finances !== null && (
        <main className="shell-main" {...tabSwipe}>
          <TabBar active={pane} onChange={setPane} disabled={disabledPanes} />
          <CheckPage
            key={selected.id}
            checkId={selected.id}
            listed={selected}
            tracks={tracksOf(selected, checks)}
            marketRates={marketRates}
            finances={finances}
            sidebar={list}
            activePane={pane}
            onChecksChanged={refresh}
            onClone={(line) => duplicate(selected.id, line)}
            onOpenCheck={(id) => void openCheck(id)}
            focusAwaiting={focusAwaiting}
            showFinances={showFinances}
            firstCheck={
              checks !== null &&
              checks.filter((check) => !check.archived).length + archivedCount === 1
            }
            onTermCardLive={setTermCardLive}
            onCardReady={setCardReady}
            onShowCard={() => setPane('card')}
            onShowChat={() => setPane('chat')}
            onShowList={() => setPane('side')}
            onNewCheck={(type) => void create(type)}
            openingType={openingType?.id === selected.id ? openingType.type : null}
            messages={user.messages}
            onMessagesChanged={onMessagesChanged}
          />
        </main>
      )}
      {noChecks && createError !== null && (
        <main className="landing empty-checks">
          <div className="landing-card">
            <button type="button" className="primary" onClick={() => void create()}>
              {NEW_CHECK}
            </button>
          </div>
        </main>
      )}
    </div>
  )
}
