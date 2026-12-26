# 0021. A class and a table per kind of check; finances per person

- Status: Accepted
- Date: 2026-12-25

## Context

A check began as one loan's check, and the mortgage work added two more kinds to the same class
and the same table: a mortgage folder, which holds no loan, and the check of a track loaded in
a folder. One `Check` class and one `checks` row carried every field of every kind, a loan and
a term that a folder never has beside a folder mark, a lender and a folder id that a loan's
check never has. Code told the kinds apart by testing those fields, and nothing stopped a
folder with a loan. Each check also stored the person's two monthly figures, so a new check
asked to reuse the figures of an earlier one, and a figure corrected in one check stayed wrong
in the others.

## Decision

A check is one of four classes: a new check, a loan's check, a track's check (a loan's check in
a folder) and a mortgage folder. Each holds only its own fields, and code picks behaviour by
class.

The tables follow the classes. `checks` holds what every check has. `loan_checks` holds the
loan, the term and the ceiling; `mortgage_folders` holds a folder's lender; `mortgage_tracks`
already places a track in its folder's plan. No column names a check's kind: the rows a check
has tell it, so no stored word can disagree with them. A new check gets a `loan_checks` row,
with no loan, when its ceiling is set.

The two monthly figures belong to the person, in `person_finances`. A ceiling stays the
check's: figures saved in one check derive that check's ceiling, and the person's other checks
keep theirs.

## Consequences

- Reading a check joins its kind's tables, as listing checks already joined a track's plan.
- A row of no kind cannot be written through the repository, and migration 0020 stops on one.
- The API keeps its one JSON shape for a check and adds a `kind` word, computed from the class.
- A check whose ceiling came from older figures shows the new figures beside that ceiling until
  the person asks for a new one there.
