---
id: QD-DEC-0009
title: A refused entry of ours while the paper desk was silent through its own trades that we were refused is unknown
status: ACCEPTED
date: "2026-12-29"
accepted_at: "2026-12-29T11:48:00+11:00"
---

## Context

The paper desk stops buying for a while after losses, for the day after more of them, and while it holds a trade. On a
night on which our order service refuses entries the paper desk made, the paper desk can be silent because of trades we
never had. Our bot then goes on asking. Each such ask is refused here and has no partner there. QD-EXP-0004 calls it
unexplained, and the session fails, though our bot may have done nothing wrong. That happened on 28 December 2026.

**This record was written after that session failed, and because of it.** So it never says that such an ask is fine. It
only says that the scorer cannot tell. The result of 28 December stays `fail`.

## Decision

An entry of ours at a key where the paper desk has none is **unknown**, not unexplained, when every point below is read
and true. If one is false, or what it needs is missing or cannot be read, the entry stays unexplained and the session
fails, as before this record. It is never `explained`.

This record counts only for a session scored under QD-EXP-0005, and only when it is ACCEPTED and the owner accepted it
**before that session opened** (09:30 New York), by its own `accepted_at`, with its zone. Else it changes nothing.

**Words.** A key is name, 2-minute bar, setup and side. *The bar's end* is the time that names the bar of our ask. *The
next bar's end* is 2 minutes later. A trade of the paper desk is *closed* when its plan says `closed` and its `exit_at`
can be read. Our own trades are read the same way, from our bot's plans. We were *refused* a trade when our bot has exactly
one plan at that key, nothing of it was sent or filled, and the scorer reads the order service's refusal as `explained`. The
status `unknown` is not enough. An entry that two plans name counts for neither.

1. **Our ask was refused,** in the sense above, at a time from the bar's end to the next bar's end. Every decision line
   our bot has at that key says it asked: `entered` or `entry-refused`, for this signal. Plans with no `entry_id` count
   as plans too. A signal marked `already` is no ask.
2. **The paper desk saw the same signal and refused it itself.** It has at least one decision line for that name and bar,
   and every such line says `signal-refused` and holds our signal, not marked `already`.
3. **Only its own trades stopped it.** Every live signal at that key has a list `failed` that is not empty and holds
   nothing but the four blocks of the table. Where `off` is in the list, it is the first in it and its codes are exactly
   `losses`.
4. **Ours is the signal it would have taken.** On each of those lines the first live signal that meets point 3 is at our
   key.
5. **Every trade of the paper desk up to the next bar's end is traced.** Each entry line of a bar up to our ask's has
   a plan of its own staged. Each plan that filled by the next bar's end is the only one at its key and is closed, not
   before its fill, and at that key we filled one entry of our own or were refused. A fill time that cannot be read, on any
   plan not marked as unfilled, fails this point.
6. **Each block in the list has a trade we were refused that can have caused it,** by the table. It is read at the bar's
   end, by `exit_at`; a trade closed at that very time counts as closed.
7. **Nothing that can be read says our own bot broke its rules.** The entry stays unexplained when, at the bar's end:
   - the chain of the order service's journal is not verified: our refusals, orders and sales are all read from it;
   - a trade of ours is in a name in which neither desk has an entry with a readable key that night;
   - a trade of ours that filled by then, or whose fill time cannot be read, was not closed;
   - we had already filled 2 entries in that name, or 5 that day, which is all our bot may do;
   - an entry order of ours, sent before this ask, had not ended when the ask came in, or nobody can say. It ends
     when it is filled, cancelled or rejected. One the broker was found not to have has not ended: our bot reads that
     as unknown and asks for nothing more;
   - an entry of ours had bought when the ask came in, and no sale order of it was written as filled whole;
   - **our own losses surely called for a pause,** by the word described below;
   - the list holds `off`, we filled at least 2 of the paper desk's last 3 closed trades, and the later of ours closed less
     than 30 minutes before. Those were losses there, so our own pause was due.

**The word on our own trades.** The evening command gives each trade of ours that was bought and sold that day one word,
`lost`: `yes`, `no` or `unknown`. It is worked out on the server from the order service's own fills, never from our bot's
booking, and no price or amount leaves the server with it. Sold at the buying price is `yes`: the fees make it a loss. Sold
for a cent a share more, or better, is `no`. All else is `unknown`: a missing or odd fill, less sold than bought, or a price
that is not the broker's own.

A pause was *surely due* when it follows in every reading of the words, and of the order of the sales, that are not
known: 3 sales in a row lost at any time that day, which ends our bot's day; or our last 2 lost and the later was less
than 30 minutes before the ask; or a trade of the same name lost less than 20 minutes before it. The sale's time is the
broker's and the ask's time the order service's, so 2 seconds are left between them. A word counts only when its row
stood in the order service's journal before the ask: later, our bot could not know it. A trade with no word, such
as one that only a stop made by the broker closed, is `unknown`. With a sale time missing, or two the same, the order of the
sales is not known. Two words on one trade, or an entry two plans name, are no word.

**A word can only make an answer harder.** `yes` can turn an unknown entry back into an unexplained one. `no` and `unknown`
never excuse anything. A session staged without the words is read as before them.

| Block | A trade we were refused must be |
|---|---|
| `loss-pause` | one of the paper desk's last 2 closed trades, and the last of them closed at most 30 minutes before the bar's end |
| `off` (`losses`) | one of its last 3 closed trades |
| `cooldown` | a trade of the same name, closed at most 20 minutes before the bar's end |
| `open-position` | the trade it held: filled by the bar's end, closed after the next bar's end. Every trade it held at the bar's end must be one we were refused |

Where two trades closed at the same time and it matters which was the later, the entry stays unexplained. So it does when
the paper desk held a trade that filled by the bar's end until after the next bar's end and its list has no
`open-position`: the two do not fit.

**What stays unknown, and is said so.** No staged field shows whether a trade of the paper desk lost: its own block is the
only sign. The two desks' contracts are not compared either. On 28 December they differed once, and nobody knows why.
Each refused trade behind a use is therefore listed with `contract: not compared`, until the scorer can compare them.

## After a use

**An `insufficient` session is a NO-GO for the next night, until a person has read the session and the owner has decided.**
He decides each time. The reading holds four checks:

1. Should our bot have paused by its own trades: two losses in a row, three in a row, 20 minutes for one name? Source: the
   order service's own fills, never the bot's plans.
2. Was each refusal behind the use right? A refusal leaves no fill. Source: the order service's refusal rows, its limits,
   the account's size and its open positions at that moment.
3. Did both desks choose the same contract for each refused trade, and if not, is the reason known? Source: both desks'
   plans and decision lines on the server.
4. **Did a stop by amount trip, or should it have?** Our bot stops for the day, the week or until it is cleared when it has
   lost a set amount. The paper desk's amounts are larger, so ours can be due alone. Source: the order service's own fills
   against our bot's limits, and its latches.

A yes to the first, a no to the second, a stop under the fourth that was due and not kept, or a contract
difference with no known reason is written down as a possible fault, whatever the score says, and put to the owner. The
person who writes the session report counts the sessions in which this record was used and tells the owner after the
second, and after each one from then on.

Our bot counts a trade as a loss when it closes below zero after fees, so one sold at its buying price is a loss.

**What only this reading can find.** The word `lost` holds no amount and is not always known. So the scorer cannot see:

- **a stop by amount** (day, week, or the fall from the best point) that our bot forgot: nothing staged shows it, and no use
  names it. The fourth check is the only guard;
- a pause that rests on a word that is `unknown`, or on the last seconds or minutes before a pause ends. The bot counts a
  pause from when it notices the sale, a little later than the sale itself, and longer if it was down;
- our bot's other stops: the owner's own switch that keeps it from buying, its 40 orders a day, a feed that is not fit, a
  journal that failed, a trade whose result it does not know;
- a trade closed outside our own orders, and whether the contract of the ask itself was the paper desk's.

A session with such a fault failed before this record, and can be `insufficient` with it. Each use therefore names, under
`our_own_blocks_possible`, the pauses our own trades can have called for, by their number, the exit times in our bot's plans
and the words, and lists our own trades with their words under `our_trades`. **A list of pauses that is not empty is where
the reader starts.** An empty one replaces neither the first check nor the fourth.

## Which accepted sentences this record adds to

QD-EXP-0004, QD-EXP-0005 and the decisions before this one are not edited. For the entries this record speaks of, these
sentences are read with it:

- QD-EXP-0004 part B, "a QuantDesk entry with no paper-desk entry at its key" is unexplained, "Every other difference is
  unexplained", and "no switch that widens or narrows this": such an entry is unknown when the seven points hold.
- QD-EXP-0004, cascade: such an entry is never attributed to another difference and keeps its own refusal codes.
- QD-EXP-0004, verdicts, "an unexplained entry or exit difference fails the session": it stays true. Fewer differences
  are unexplained.
- QD-EXP-0004, "Three `fail` sessions in a row are put to the owner": a session this record turns into `insufficient` does
  not count there, so its uses are put to him as said above.
- QD-EXP-0005, "Rules 1 to 15 below are the only changes", and that QD-EXP-0004's rules hold "word for word": this is one
  more change, in this one place.
- QD-EXP-0005, "Six things are known that can give a better verdict here than under QD-EXP-0004.": this record adds one,
  from `fail` to `insufficient`.

**One sentence is loosely worded.** QD-EXP-0004 part B calls an entry of ours a decision line with "`action` `entered`". An
ask the order service refused is written `entry-refused`. The rest of part B treats refused asks as entries, and so does the
scorer. This record reads it that way: **a refused ask is an entry of ours.**

## Consequences

- **It can make a score better in one way:** from `fail` to `insufficient`. It can never give a `pass`.
- **It can hide a fault of our bot as `insufficient`,** one that failed the session before. That is why each use is listed,
  and why a person makes the four checks.
- **Every result on which this record counts says so:** under `lab_own_trades`, the `accepted_at` that was read here, and
  each use with its bar, the paper desk's blocks, our refusal codes, the trades behind it,
  our own trades with their words and the pauses of our own that were possible. With no use the list is empty.
  The line the evening command prints gives the number of uses.
- **QD-DEC-0008 goes first.** This record is built on it and its number follows it. On a later automatic night a refusal
  under the limit of one entry is `explained` only through QD-DEC-0008, and without that point 1 cannot hold for it.
  So on a night whose own record is "not known" there, such a refusal is `unknown` at best and this record is not used for
  it. Where the paper desk made no entry at that key, the ask stays unexplained, and a night that can be compared fails.
- **The accepted record must be in the research release on the server before that evening's command runs.** The records are
  part of that release: accepted in time but not installed, it is not read, and that session's result stays.
- **The words come from the evening command** on the server, which is released apart from research. Until it stages them,
  every trade of ours is `unknown` and nothing else changes.
- Until this record is accepted, every session is scored exactly as before it, to the byte.
- **No session is known that tests it and has not been seen.** 28 December had been read in full when it was written. The
  first test is the first session after acceptance in which it is used. Every session before that is reported as not used.

## Considered and not done

Both of these would make a verdict milder, from `fail` to `insufficient`. No real night has shown the need for either. What
it costs to leave them out is that an honest night can fail, as it did before this record. **Neither is added without a new
record that the owner accepts.**

- **Letting the word replace the rule on the paper desk's last 3 trades** (the last line of point 7). When two of those three
  were ours too, and ours were no losses, our own pause was not due, and the entry stays unexplained all the same.
- **Reading our sale's time from the order service** where point 7 asks whether a trade of ours was not closed. Our bot
  notices a sale some seconds later than it happens. When the bar ends between the two, its plan says that it still held the
  trade, and the entry stays unexplained.

## What was read, and what was not

The blocks' names and numbers (2 and 3 losses, 20 and 30 minutes, 2 entries a name, 5 a day, the fee) were read in our
copy of the engine, quantdesk-options-clone at ffee5f6. The paper desk's own code was not read for this. That it
lists every failed block, with `off` first and the code `losses`, was seen in its decision file of 28 December. `open-position` was not seen in that file.
**Before the owner accepts this record, someone reads the four names and the first four numbers in the version the paper desk runs.**
