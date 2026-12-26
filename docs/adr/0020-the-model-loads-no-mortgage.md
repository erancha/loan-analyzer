# 0020. The model loads no mortgage; a turn gets its kind's tools

- Status: Accepted
- Date: 2026-12-25

## Context

[ADR 0019](0019-a-chat-tool-may-create-the-persons-checks.md) let the chat model's
`add_mortgage_tracks` tool create a check per track of a mortgage a person typed or pasted into
a folder's chat. Reading the figures was the model's work, guided by a long part of its
instructions, and a figure it read wrong was saved with nothing for the person to correct. A
payoff statement uploaded as a PDF has since had a reader of its own, with a card on which the
person corrects and confirms the tracks before anything is saved. Two ways to load one mortgage
meant two sets of reading rules, and the typed one was the weaker.

Every model call also read the whole instructions and was offered every tool. A folder's turn
read the rules for loans, offers and recommendations; a tool of the other kind was refused only
when the model called it.

## Decision

- A held mortgage loads from its payoff statement alone. The model has no tool that creates a
  check, and its instructions tell it how a person uploads a statement. Code creates the
  tracks' checks, through `CheckTools.add_mortgage_tracks`, for a confirmed statement and for
  the plan form.
- A turn is a mortgage folder's or a loan's. Its model calls get that kind's instructions, cut
  from the one file by marker lines, and that kind's tools with the shared ones.

## Consequences

- No tool of the model reaches a check other than the current one, the rule 0019 made an
  exception to.
- A mortgage with no PDF statement cannot be loaded; the person plans it from the form instead,
  or asks the bank for the statement.
- A folder's turn sends about a third of the instructions, so it costs less and reads no rule
  that cannot apply.
- A passage moved between the shared part and a kind's part changes what one kind's model
  reads, so such an edit is checked with that kind's scenario of `turn-timing.sh`.
