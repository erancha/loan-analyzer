# 0022. A rolling check is one check of two parts

- Status: Accepted
- Date: 2026-12-28

## Context

A person who replaces a car every few years can finance it with two loans of the same years: a
regular loan that repays the value the car loses, and a balloon repaid whole from its sale. A
check held one loan ([ADR 0021](0021-a-table-per-kind-of-check.md)), so this person opened two
checks, worked out both amounts by hand and added the payments themselves, and nothing tested the
two payments together against the monthly ceiling. Three other shapes were weighed. Two linked
checks split one purchase over two conversations, and the ceiling is on the sum. A mortgage folder
of two tracks is one lender's plan and holds no competing offers for a track. One loan with a
partial balloon has one lender and one rate, while the two loans often come from different lenders.

## Decision

A rolling check is a kind of its own, one check of one purchase. It stores four figures the person
gives (the price, the own capital, the years, the expected sale price), and code derives the two
loans, its parts, from them. The sale always repays the balloon and leaves the own capital the
person started with; the assistant never lowers a figure.

Each part is seen as a loan's check of its amount and the plan's months, so the code that prices,
holds and saves a loan's offer serves a part too. An offer is one lender's, for one part,
which its repayment method tells. Code recommends the pair of one offer per part that is cheapest
in total among those whose two payments together fit the one ceiling.

The plan and the ceiling are in `rolling_checks`, the recommendation in `rolling_recommendations`.

## Consequences

- The two parts may come from different lenders, chosen in one card and one conversation.
- `RollingCheck` is no subclass of a loan's check, so what a loan alone has (the term card, the
  shorter and longer terms) does not reach it, and code that handles every kind names it.
- A rolling turn reads instructions and gets tools of its own, so other turns' prompts do not grow.
- An offer that repays part of a balloon along the way is refused, since it belongs to neither part.
- A rolling check is not cloned from the page, and the demo has no recording of one.
