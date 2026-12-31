#!/usr/bin/env bash
#
# Time the agent's turns on one fixed scenario, run several times against the local stack with the
# real model, and check the facts of each recommendation a run reaches. The logic is in
# turn_timing.py beside this script.
#
#   ./scripts/tools/turn-timing.sh [--scenario one-track|two-tracks|words-60|words-36|five-offers|
#                                  mortgage-folder|mortgage-changes|rolling|demo-car|
#                                  demo-mortgage|demo-mortgage-earlier]
#                                  [--ask TEXT] [--replies] [--runs N] [--pause S]
#                                  [--keep-as ACCOUNT_ID]
#
# Options:
#   --scenario S  one-track (default): a 40,000 ₪ car loan over 48 months and an offer from the
#                 offer form with one track, prime + 1.5%, and no ceiling; two-tracks: a 39,000 ₪
#                 car loan over 48 months, an offer with two tracks (prime + 1.4%, and fixed 3.4%
#                 linked to the CPI), then a ceiling of 1,000 ₪, then of 2,000 ₪; words-60: a
#                 30,000 ₪ car loan with a ceiling of 1,000 ₪ typed on the term card, then one
#                 offer described in words, 700 ₪ a month over 60 months, whose fixed, unlinked
#                 reading is confirmed on its card; words-36: the same with an offer of 950 ₪ a
#                 month over 36 months, the term the check confirms; five-offers: a 45,000 ₪
#                 car loan with a ceiling of 1,000 ₪ typed on the term card, which settles the
#                 term at 54 months, then five offers. Two come from the offer form: Bank ABGD at
#                 prime + 6% for up to 60 months, whose payment passes the ceiling, and Hadar
#                 with two tracks for up to 84. Three are typed in words: Bank A over 5
#                 years, Ofek over 5 years by its payment alone, and Nativ for 20,000 ₪ over 2
#                 years, first typed as a wish to borrow and then corrected. Each of the three
#                 waits on its lender, since none covers the check's loan for its term; Nativ and
#                 Ofek then answer yes on their cards, and Bank A no
#                 mortgage-folder: a mortgage folder loaded from the page's sample payoff
#                 statement of six tracks, uploaded and confirmed with no model call. The person
#                 then asks for the balance of the fixed-rate tracks, for the balance of the
#                 tracks that pay over 1,500 ₪ a month, and for the linkage differences of
#                 track 4, which only its statement lines hold; --ask does
#                 not combine with it
#                 mortgage-changes: the same folder, then what its chat alone may change: a
#                 payment ceiling just above the tracks' first payments together, a longer
#                 term for track 4 that stays within it, and a term of 60 months for track 8
#                 that passes it; the last message asks track 5's own chat for a shorter term;
#                 --ask does not combine with it
#                 rolling: a rolling check opened on its card, a car of 150,000 ₪ with 50,000 ₪ of
#                 own capital, sold for 90,000 ₪ after 4 years: a regular loan of 60,000 ₪ and a
#                 balloon of 40,000 ₪, for 48 months each. Two offers for the regular loan come
#                 from the offer form, a fixed 5% in equal payments and a fixed 5.1% in equal
#                 principal, cheaper in total from a higher first payment, and one for the
#                 balloon is typed in words, at a fixed 6%; then a ceiling of 1,500 ₪, which every
#                 pair of offers passes, so the lower payment is preferred in place of the
#                 cheaper total, and a wish to end with 45,000 ₪, less than the own capital;
#                 --ask does not combine with it
#                 demo-car: the demo's check, a 150,000 ₪ car loan with its term card left open;
#                 a dealer's offer typed as 60 payments of 3,190 ₪ with no rate, whose fixed,
#                 unlinked reading of 10.04% is confirmed on its card; a ceiling of 3,200 ₪ as
#                 the answer to the ceiling question; a pension fund's offer at prime + 1%
#                 on the form the offer chip opens, at the term the dealer's offer gave the
#                 check; then the shorter term of 54 months the recommendation suggests,
#                 confirmed on its card, which leaves the dealer's offer waiting on its lender;
#                 the pension fund's loan reported in words as taken from the coming 10th,
#                 confirmed on the card that shows it; and a question about prime falling a
#                 quarter of a percent every quarter for two years
#                 demo-mortgage: the mortgage demo's check, an empty folder planned on its form:
#                 1,000,000 ₪ under a ceiling of 7,500 ₪ a month, a third at prime, with the offer
#                 of "בנק א'" at each of the day's market averages plus 0.3. The agent answers in
#                 code with the tracks and their comparison with the averages, and the run checks
#                 that every track stands above its average; --ask does not combine with it
#                 demo-mortgage-earlier: the same plan under a ceiling of 5,000 ₪ a month, the
#                 folder the mortgage demo lists from its start
#   --ask TEXT    after the scenario's last turn, the person types TEXT in the chat, such as a
#                 question about the recommendation; the run prints the tools the model called in
#                 that turn and its answer, and flags each shekel amount in the answer that no
#                 stored figure explains (an option's figure, the loan, the ceiling, or the
#                 difference between two of them)
#   --replies     print under each turn the replies the person read in it
#   --runs N      how many times to run the scenario, each on a new check (default 3)
#   --pause S     seconds to wait between runs (default 0), to see whether the pace of requests
#                 slows the provider
#   --keep-as ID  sign in as the account with that ID and keep each run's check, so the person
#                 of that account opens the local page and reads the run as it was shown
#   -h, --help    show this help
#
# Each run prints every turn's time, each model call's seconds and reasoning tokens, and any
# request the provider refused, such as a 429 over a rate limit: the provider's client retries it
# inside the model call, so the call's seconds include it. It also checks the facts: every saved
# option runs for the check's term, one option is saved per track of each offer the check holds,
# the card is made for the check's ceiling, and each recommendation prefers the cheapest option in
# total among those that fit the ceiling. In five-offers, the Bank ABGD offer that passes the
# ceiling must end its turn with the card of longer terms, and an offer that never waited on its
# lender is reported in place of its answer. In rolling, the plan must keep the opening card's
# amounts to the last reply, every option must run 48 months at its part's amount, and each
# recommendation must name the pair of offers, one per part, that is cheapest in total among those
# whose payments together fit the ceiling, or the pair of the lowest payments when none fits. In
# mortgage-folder, each total must come through sum_tracks and state the sum of the balances the
# checks list shows for the tracks that fit, and the linkage differences must come through
# track_statement. In mortgage-changes, the ceiling must come through set_mortgage_ceiling and each
# term through set_track_terms, track 4 must end at 180 months, and tracks 8 and 5 must keep their
# terms. A summary gives each turn's median and slowest time across the runs.
#
# The script starts an agent of its own on this machine, at 127.0.0.1:8111, on the Compose stack's
# database and engine, so the stack must be up (./scripts/deploy.sh). That agent verifies sign-ins
# with a key the script makes for the run instead of Google's, and signs in as the account
# turn-timing, whose checks it deletes after each run, or as the account --keep-as names. It
# refuses to start while any check has a turn running, since a starting agent ends every turn
# left running in the database.
#
# A run makes real model calls on LLM_API_KEY: a one-track run 1 call, a two-tracks run about 5, a
# words-60 or words-36 run 2, a five-offers run about 12, a mortgage-folder run 6, a
# mortgage-changes run about 8, a rolling run about 6, a demo-car run 7, a demo-mortgage run none,
# and --ask adds 1 or 2.
# With gpt-6.1-terra a call costs under half a cent while the provider's cache holds the fixed
# instructions, and about 3 cents when it has to write them: a turn's first call and a later call
# of a turn keep an entry each, which lives 30 minutes after its last use.
#
# Examples:
#   ./scripts/tools/turn-timing.sh
#   ./scripts/tools/turn-timing.sh --scenario two-tracks --runs 5
#   ./scripts/tools/turn-timing.sh --scenario two-tracks --ask "למה דווקא זה?" --runs 5
#   ./scripts/tools/turn-timing.sh --scenario five-offers --runs 1 --replies
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../common.sh
source "$SCRIPT_DIR/common.sh"

RUNS=3
SCENARIO=one-track
PAUSE=0
ASK=()
REPLIES=()
KEEP_AS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --runs)
      [[ "${2:-}" =~ ^[1-9][0-9]*$ ]] || { print_help >&2; exit 2; }
      RUNS="$2"
      shift 2
      ;;
    --pause)
      [[ "${2:-}" =~ ^[0-9]+$ ]] || { print_help >&2; exit 2; }
      PAUSE="$2"
      shift 2
      ;;
    --scenario)
      scenarios='one-track|two-tracks|words-60|words-36|five-offers|mortgage-folder|demo-car'
      scenarios+='|mortgage-changes|rolling|demo-mortgage|demo-mortgage-earlier'
      [[ "${2:-}" =~ ^($scenarios)$ ]] || { print_help >&2; exit 2; }
      SCENARIO="$2"
      shift 2
      ;;
    --replies)
      REPLIES=(--replies)
      shift
      ;;
    --keep-as)
      [[ -n "${2:-}" ]] || { print_help >&2; exit 2; }
      KEEP_AS=(--keep-as "$2")
      shift 2
      ;;
    --ask)
      [[ -n "${2:-}" ]] || { print_help >&2; exit 2; }
      ASK=(--ask "$2")
      shift 2
      ;;
    -h|--help) print_help; exit 0 ;;
    *) print_help >&2; exit 2 ;;
  esac
done

load_settings
RUNNING_TURNS_SQL="SELECT count(*) FROM check_events e
  JOIN (SELECT check_id, max(seq) seq FROM check_events WHERE type = 'turn.status'
        GROUP BY check_id) latest USING (check_id, seq)
  WHERE e.data->>'status' = 'running'"
running="$("$SCRIPT_DIR/tools/sql-helper.sh" -At -c "$RUNNING_TURNS_SQL")" || {
  echo "The local database does not answer; start the stack first: ./scripts/deploy.sh" >&2
  exit 1
}
if [[ "$running" != 0 ]]; then
  echo "$running check(s) have a turn running; wait until they end, then run this again" >&2
  exit 1
fi
ensure_backend_venv
cd "$ROOT"
exec "$BACKEND_VENV/bin/python" -I "$SCRIPT_DIR/tools/turn_timing.py" \
  --scenario "$SCENARIO" --runs "$RUNS" --pause "$PAUSE" "${ASK[@]}" "${REPLIES[@]}" \
  "${KEEP_AS[@]}"
