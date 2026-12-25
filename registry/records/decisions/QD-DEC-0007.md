---
id: QD-DEC-0007
title: The refusal of a second entry on the first automatic night is the owner's limit
status: ACCEPTED
date: "2026-12-26"
accepted_at: "2026-12-27T18:05:00-05:00"
explained_refusals:
- code: AUTO_FIRST_NIGHT_ONE_ENTRY
  why: "the first automatic night takes one entry, by the owner's rule; only after an earlier entry of that night"
---

## Context

The first night the system arms by itself is a test with one contract and one trade at most (infra decision record
D-035). The order service refuses every further entry of that night with the code `AUTO_FIRST_NIGHT_ONE_ENTRY`. The
paper desk has no such limit, so it may take trades QuantDesk is not allowed to take.

QD-DEC-0005 holds the list of refusals that count as explained. It is accepted and is not edited. The code is not in it,
so a good first night with a second signal would score `fail`.

## Decision

`AUTO_FIRST_NIGHT_ONE_ENTRY` is an explained refusal for sessions scored under QD-EXP-0005, and only when all of these
hold. Otherwise the refusal is **unexplained** and fails the session.

1. This record is ACCEPTED when the session is scored, and the owner accepted it **before that session opened** (09:30 New
   York). He writes the time in `accepted_at`, with its zone; the time GitHub shows for the merge checks it. A
   time that is late, missing or cannot be read: not explained. This is the record's own time; QD-EXP-0005's does not
   stand in for it.
2. **An earlier entry of that night is in the order service's journal:** a `sent` row of an entry leg, of another intent
   and of any engine but the order service itself, written before the refusal. A row that cannot be read is no proof.
3. The night is an automatic one, and the order service's own mark does not say that the first night had already passed.
4. Every other code of the same refusal is explained too (QD-DEC-0005's rule).

## Why it is limited

QD-DEC-0005 says that a code with one emission site that is a fault is unexplained. This code has one:

| Code | Emission sites | Why it is explained |
|---|---|---|
| `AUTO_FIRST_NIGHT_ONE_ENTRY` | `auto_arm/chain.py:800` to 803 (while armed by itself) and 816 to 819 (after that arming is gone), both through `auto_arm/first_night.py` `one_entry_used` | the owner's limit of one entry, when one was made. The same function also says "used" when the folder of trade files cannot be listed, or holds a file it cannot place on a day: a fault |

Lines are those of quantdesk-execution `join/order-service` at 545d6f5. They were read, not run.

With an earlier entry in the journal the limit really was reached, whatever the folder said. Without one the scorer
cannot tell the owner's limit from the fault, so it does not explain it. The order service never sends the code under an
arming by hand, or once the first night has passed; there it is a fault as well.

## Consequences

- QD-DEC-0005's list and text stay as they are. No session before QD-EXP-0005's first one is read differently.
- The order service writes its trade file just before it sends. If it stops between the two, the journal holds no sent
  entry, and a later refusal fails the night. That is accepted: the night was not clean.
- Until this record is accepted, a first night with a refused second entry scores `fail`, and that result is written
  once. If the owner wants the code explained, he accepts this record before the session opens. Accepted later, it does
  not count for that night.
- The first draft said "before that night is scored". An independent review changed it on 2026-12-26: a record accepted
  after a night was held could have been chosen for its result.
- A clearer way is a second code in the order service for the folder it cannot list. That needs its own change there.
