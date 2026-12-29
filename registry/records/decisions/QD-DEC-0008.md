---
id: QD-DEC-0008
title: The refusal of a second entry on a later automatic night that was held to one entry is the owner's limit
status: ACCEPTED
date: "2026-12-26"
accepted_at: "2026-12-29T11:48:00+11:00"
explained_refusals:
- code: AUTO_FIRST_NIGHT_ONE_ENTRY
  why: "the owner keeps the limit of one entry on later automatic nights; only when the order service's own record of that night says so, and only after an earlier entry of that night"
---

## Context

QD-DEC-0007 explains the refusal of a second entry on the **first** automatic night only. The owner wants the limit of
one entry and one contract to stay on every automatic night until he lifts it. The order service then refuses a second
entry on a later night too, with the same code, `AUTO_FIRST_NIGHT_ONE_ENTRY`. The paper desk has no such limit.

Without this record the scorer reads that refusal as a fault, and a good night scores `fail`.

The order service keeps one record of the night's own automatic arming (`auto-arm-night`). Its field `capped` says
whether that night was held to the limit. The evening command stages four of its fields as `auto_night`: `ny_date`,
`status`, `issued_at` and `capped`.

## Decision

This record speaks only of an **automatic night after the first one**: a session with an automatic arming of its own day,
scored under QD-EXP-0005, where the order service's mark says that the first night had passed before that session closed.
It counts only when it is ACCEPTED and the owner accepted it **before that session opened** (09:30 New York), by its own
`accepted_at`, with its zone. The time GitHub shows for the merge checks it. Late, missing or unreadable: this record
changes nothing for that session.

**What the night's record says.** It is read as one of three:

| Read as | When |
|---|---|
| held to the limit | `capped` is the word true, and the record is this night's |
| not held | `capped` is the word false, and the record is this night's |
| not known | everything else |

The record is this night's only when all of these hold:

1. `status` is `taken` or `ended`. While the order service still writes `judging`, `capped` says true by default, so it
   proves nothing. `refused` and `dropped` are no night in force. One way round this is known: see "What `ended` can
   hide" below.
2. `ny_date` is the session's day, and `issued_at` is the time of the session's one automatic arming.

**A missing `capped` never counts as true.** The order service itself holds the limit when the field is missing. That is
the safe side for an order, but it is no proof for a score.

**What follows.**

| The night was | A second entry refused under the code | More than one contract or entry |
|---|---|---|
| held to the limit | explained, when QD-DEC-0007's points 2 and 4 hold too | fails the night |
| not held | unexplained: the night fails | not judged by this record |
| not known | unknown, when QD-DEC-0007's points 2 and 4 hold too | as before this record |

- QD-DEC-0007's point 2 is the earlier entry of that night in the order service's journal; its point 4 is that every other
  code of the same refusal is explained. Where one of them does not hold, the refusal is unexplained and the night
  fails, whatever the night's record says.
- **A night that is not known is at best `insufficient`**, also with no refusal. It never passes, and it never fails for
  that reason alone.
- "Held to the limit" is QD-EXP-0005's rule 8: one contract and one entry, counted over every engine, and at best
  `insufficient` where a quantity cannot be read.

**What `ended` can hide.** When the order service cannot write that it took the arming (a full disk), the file still says
`judging`, with `capped` true by default. If the service is then restarted before it wrote the night's end, its start
turns that record into `ended` and keeps the true that nobody asked for (`started()` in `auto_arm/chain.py`). The scorer
cannot tell this from a night that was held.

- **No second purchase is hidden by it.** "Held to the limit" still counts one entry and one contract in the order
  service's journal, and more of either fails the night.
- A night on which the owner had lifted the limit, with one entry of one contract, can then score `pass` and be shown as
  `held`.
- The harm is the other way: a night he had lifted, with two entries, then fails although he allowed them.

**A mixed night.** Where the owner disarms the automatic arming, arms again by hand, and each arming made an entry, a night
that was held to the limit fails: its entries are counted over the whole session, whoever armed.

## The code and where it comes from

| Code | Emission sites | Why it is explained |
|---|---|---|
| `AUTO_FIRST_NIGHT_ONE_ENTRY` | `auto_arm/chain.py`, while armed by itself and after that arming is gone, both through `one_entry_used` in `auto_arm/first_night.py` | the owner's limit of one entry, when one was made. The same function also says "used" when the folder of trade files cannot be read: a fault |

This was read in quantdesk-execution at 9270c7e, a proposal that was not merged when this was written. Nothing was run.
**Before the owner accepts this record, someone compares it with the version that is put on the server:** the file's name,
its four fields, the words of `status`, and when `capped` is written. That version is the one of quantdesk-execution pull
request 215 that ships, whatever commit it has by then.

## Which accepted sentences this record adds to

QD-EXP-0005 and QD-DEC-0007 are not edited, and nothing in them changes for a session this record does not speak of. For the
nights it speaks of, five of their sentences are read with it:

- QD-EXP-0005 rule 8, "The refusal of a further entry under `AUTO_FIRST_NIGHT_ONE_ENTRY` is explained only by
  QD-DEC-0007, only as it says, and only when it was accepted before that session opened, by its own `accepted_at`.
  Otherwise such a refusal fails the night, and that result stays." Both halves: it is explained by this record too, and
  where the night's record is not known the refusal is unknown, so it no longer fails the night by itself.
- QD-EXP-0005 rule 8, "Every automatic night needs the order service's own first-night mark. Not staged or not readable: at
  best `insufficient`." A later automatic night needs the order service's record of that night as well.
- QD-EXP-0005 rule 8, "Whether the next night is still held to one contract is the order service's to say, by its mark": by
  its record of the night. The mark says only that the first night has passed.
- QD-EXP-0005, "Six things are known that can give a better verdict here than under QD-EXP-0004." This record adds two more,
  the two numbered points under Consequences.
- QD-DEC-0007, that the order service never sends the code once the first night has passed, and that there it is a fault:
  it does send it on a later night that is held to the limit.

## Consequences

- **It can make a score better in two ways,** both on a later automatic night with a refused second entry, where QD-DEC-0007's
  points 2 and 4 hold:
  1. the night was held to the limit: from `fail` to `pass` when everything else is good, or to `insufficient` where
     something else is not known;
  2. the night's record is not known: from `fail` to `insufficient`, when nothing else fails it.
- **It makes scores stricter in two ways:** a night held to the limit fails with more than one contract or entry, and a
  night whose record is not known cannot pass, also with no refusal.
- **The order of the parts matters.** quantdesk-execution pull request 215 is on the server before the first later automatic
  night. It is never installed between a night's arming and that night's evening command: the new version writes a record
  that has no `capped` back with the word true (`read` and `_put` in `auto_arm/night.py`), though nobody asked. The
  evening command and the scorer each read the old form and the new one, so between those two the order is free.
- **From the acceptance on, a later automatic night is at best `insufficient`** until the order service writes `capped` and
  the evening command stages it.
- **The accepted record must be in the research release on the server before that evening's command runs.** Accepted in time
  but not on the server, it is not read: that night is scored without it, once, and the result stays.
- **The evening command must run before the next automatic arming.** That arming writes over the record. A session staged
  after it is `insufficient`, and a result is written once.
- **The owner changes his file that lifts the limit only outside a session.** Taken away during a night, the limit holds at
  once, but the night's record keeps saying `capped: false`. A second entry refused after that fails the night. Put there
  during a night, it counts from the next arming on.
- Until this record is accepted, every session is scored exactly as before it. A later night with a refused second entry
  scores `fail`, and that result stays. Accepted later, this record does not count for that night.
- If the first night was not clean, or had no trade, the order service does not mark it as passed. Then QD-DEC-0007 still
  speaks for the next automatic night, and this record is not needed for it.
- Every result this record speaks of says so: under `later_night`, how the night's record was read, and the `accepted_at`
  that was read here.
