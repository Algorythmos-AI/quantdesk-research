---
id: QD-DEC-0005
title: Execution verifies the broker account at start and sends nothing until it does
status: PROPOSED
date: "2026-12-19"
---

## Context

D-032 lets QuantDesk trade the owner's own paper account before the live key. The environment now comes from the
owner's account policy, so a wrong key, a wrong host or a wrong account is possible in a way it was not when only one
environment existed. Execution checks the account at arming, at 09:20 and before every entry, but never at start, and
exits, stops and flattens are sent without any account check.

The owner's answers of 2026-12-19 (D-032, infra `docs/decisions/D-032-paper-account.md`) that this record builds on:
the options level is exactly 2 on both the paper and the live account; the egress proxy drops the paper trading host
at the swap to live; D-032's reworded items 3, 6, 9 and 11 are accepted. Infra `docs/design/paper-account.md`
section 20 drafted this record as QD-DEC-0004; the id went to the lost-page record (QD-DEC-0004), so it is
QD-DEC-0005.

## Decision

1. At start, before the lease and the trade stream, execution reads the broker account with the policy's key on the
   policy's host (at most 3 tries in about 30 s).
2. A read whose account number violates the policy (`ACCOUNT_MISMATCH`, `ACCOUNT_DENYLISTED`, `ACCOUNT_IS_PAPER`,
   `ACCOUNT_NOT_PAPER`, `ACCOUNT_REF_NOT_ALLOWED`) refuses to start, pages URGENT with the codes, and sends nothing.
3. Until **the process that sends** has verified the account, the broker adapter refuses **every** send: entries,
   exits, stops, cancels, flattens and **do-not-exercise instructions**, from `serve` or from any job
   (`ACCOUNT_UNVERIFIED`). A serve that cannot read the account at start stays up unverified (entries off, arming
   refused) until a poll's own read passes; a job that sends (the expiry sweep) verifies first and exits refused if it
   cannot. A failing read refuses as in 2.
4. Under `env: paper` an account number without the paper prefix is `ACCOUNT_NOT_PAPER`, refused at arming, at 09:20,
   before every entry and at start.
5. The journal header's `account_ref` must equal the policy's (`JOURNAL_ACCOUNT_MISMATCH`, no start).
6. F5 requires both of the account's options levels to **equal** execution's `Limits.account_options_level` (2)
   (today: at least 2) on the paper and on the live account alike, so an account with a higher level than planned
   refuses arming and entries (`ACCOUNT_FACTS_MISMATCH`).
7. No trading number, dollar limit, sizing rule, stop rule or exit rule changes.

## Consequences

- While the broker cannot be read after a restart, nothing is sent; the broker-resting stops keep protecting open
  positions, as they do in any broker outage. Once the broker answers, the check rides the poll's existing read and
  adds no delay to exits.
- A key that opens another account can never send an order, an exit included.
- Measured by the daily paper robustness report (infra `docs/design/paper-account.md` section 19) and by named
  red/green tests in core and execution.
