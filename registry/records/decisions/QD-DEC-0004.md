---
id: QD-DEC-0004
title: A lost critical page turns the options clone's entries off for the day
status: ACCEPTED
date: '2026-12-19'
decision_changes:
- code: page_lost_fail_closed
  heading: A lost critical page stops entries
  definition: When a priority-5 page can be neither delivered nor spooled (the api's relay answers 503 PAGE_LOST, and core's pager raises it from `check()`), the options clone turns entries off for the rest of the day under its `off["pages-lost"]` reason and writes a `page_lost` journal row; exits go on and the page is raised locally. The clone may therefore skip an entry the paper desk took.
  reference: quantdesk-options-clone docs/differences.md lists Pages as unregistered (item 5), and QD-DEC-0001 registers no page or pager code; the paper desk has no relay, so no lost page can block its entries.
---

## Context

From core v0.3.1, which the options clone moves to before the armed paper account (Wed 2026-12-23), core's pager
raises `PageLostError` from `check()` when a priority-5 page could be neither delivered through the api's relay (503
`PAGE_LOST`) nor spooled. Core's contract is that the caller fails closed. The clone's runner already has that path:
`check_pages` catches the error, sets `off["pages-lost"]` and journals `page_lost`. Entries are off for the day; exits,
stops and the flat deadline are managed as before.

That is a way an entry can be blocked that the paper desk does not have. QD-DEC-0001 registers the clone's other
fail-closed rules (`journal_fail_closed`, `macro_row_fail_closed`, `calendar_mismatch_off`, `skew_enforced`), but
no page or pager code, so a lost page that blocks an entry would be read as an unexplained difference.

## Decision

`page_lost_fail_closed` is registered as a safety difference: deliberate, and kept, because an engine that cannot
reach the owner with a critical page must not open new risk. It changes no figure, limit or sizing rule.

How it is read:

- **QD-EXP-0003 (the disarmed rehearsal).** A would-be entry the paper desk took that the clone refused with `failed`
  `["off"]` and `why.codes` holding `pages-lost` (with or without `not-armed`) is explained by `page_lost_fail_closed`
  once this record is ACCEPTED, and only then; until then it is unexplained. This record is its own registration, so
  QD-EXP-0003's `explain_with_decision_changes` switch (its departure from QD-DEC-0001 rule 2) does not strike it.
  Any other code in `why.codes` is read as before: one with no registered code leaves the signal unexplained.
- **Replay and parity (QD-EXP-0001, QD-EXP-0002).** Unchanged: the code is not added to their registered sets.

## A lost critical page stops entries

The clone's decision line for every bar after the loss carries `failed: ["off"]` and `why: {"codes": [..., "pages-lost",
...]}`, and its journal holds one `page_lost` row for the day. A day with a lost page is not otherwise changed: it
is scored as any other full session, and the explanation names the code in the session's result.

## Consequences

- The owner accepts this record together with QD-EXP-0003. If it is not ACCEPTED, a skipped entry on a day with a
  lost page counts as unexplained, so the code cannot help a session pass before the owner has read it.
- A lost page is also paged locally and journaled; this record does not change how often pages are sent or which
  keys are priority 5.
