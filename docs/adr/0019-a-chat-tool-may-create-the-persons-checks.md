# 0019. A chat tool may create the person's checks

- Status: Superseded by 0020
- Date: 2026-12-18

## Context

Each check has one conversation, its own checkpoint thread, and every tool of a turn holds that
one check's id. The person and the check come from the run's configuration, never from the
model's arguments, so no tool could reach any check but the current one. A person who pastes
their existing mortgage's tracks into a check's chat wants each track compared as a check of its
own, and nothing in a turn could make a check.

## Decision

- `add_mortgage_tracks` creates the person's new checks itself, one per track, in code: the
  loan, the months left as the confirmed term, the track as the existing loan's offer, and code's
  recommendation, with no model call. The model passes only the figures the text states.
- The person still comes from the run's configuration. A tool may create new checks of that
  person; no tool touches an existing check other than the current one.

## Consequences

- After the turn, the runner seeds each created check's conversation with the track's line and
  the save recorded as the model's own call, so that check's first turn reads it as saved.
- A created check makes no model call until the person writes in it.
- The pasted message counts once against the person's message cap, however many checks it
  creates.
- Pasting the same text again creates the same checks again; nothing matches them to earlier
  ones.
