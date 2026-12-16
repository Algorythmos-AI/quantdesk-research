# Replay inputs

A golden replay drives an engine's decision function over recorded sessions and compares what it decides with what
production decided on the same inputs. This page defines the directory the replay reads. The inputs are copies of
production's backups, taken read-only by the owner and arranged by the converter
`scripts/extract_replay_inputs.py` (owner-run; its output stays outside this repository). The procedure is in
`docs/replay-extraction.md`. This repository never reaches production and never holds a credential.

## Layout

```
<root>/<engine>/<YYYY-MM-DD>/
    manifest.json
    plan.json
    bars/<SYMBOL>.jsonl
    quotes/<SYMBOL>.jsonl
    reference_trace.json
```

`<engine>` is `gap_hunter` or `options_clone`. `<YYYY-MM-DD>` is the New York session date. `<SYMBOL>` matches
`[A-Z0-9][A-Z0-9._-]{0,20}` (an option contract symbol fits).

### manifest.json

```json
{
  "schema": "quantdesk/replay-session",
  "schema_version": 1,
  "engine": "gap_hunter",
  "session": "2026-11-20",
  "cut_date": "2026-11-27",
  "feeds": { "stocks": "sip" },
  "files": { "plan.json": "<sha256>", "bars/ABC.jsonl": "<sha256>", "reference_trace.json": "<sha256>" }
}
```

- `engine` and `session` must equal the directory names.
- `feeds`: `stocks` must be `sip`. `options` must be `opra`, and is required for `options_clone`. Any other feed (IEX,
  an indicative feed, a delayed feed) is refused, with no fallback.
- `files` lists every other file in the directory with its sha256. A file that is not listed, or whose hash differs,
  refuses the session. The loader reads nothing it was not told about.
- `cut_date` is the date the session list was fixed (see QD-EXP-0001 and QD-EXP-0002), written before any replay runs.

### plan.json

The day's plan as the engine recorded it: a JSON object, passed to the engine unchanged in `SessionInputs.plan`.
Its content belongs to the engine.

### bars/<SYMBOL>.jsonl

One JSON object per line, in time order:

```json
{"t": "2026-11-20T14:31:00+00:00", "o": "10.40", "h": "10.60", "l": "10.30", "c": "10.55", "v": 1200}
```

`t` is the bar start with an offset. Prices are exact decimals, as strings or JSON numbers; `NaN` and infinities are
refused.

### quotes/<SYMBOL>.jsonl

```json
{"t": "2026-11-20T14:31:00+00:00", "bp": "10.49", "ap": "10.51", "bs": 3, "as": 4}
```

### Timestamps

Every timestamp carries an offset (a naive time is refused) and falls on the session date in New York between 04:00
and 20:00. A quote dated outside its session fails closed, so future-dated data never reaches an engine.

### reference_trace.json

What production decided, in the `DecisionTrace` shape (`quantdesk_research.replay.protocol`):

```json
{
  "schema": "quantdesk/decision-trace",
  "schema_version": 1,
  "engine": "gap_hunter",
  "session": "2026-11-20",
  "candidates":  [{"key": "<opaque>", "rank": 1}],
  "signals":     [{"key": "<opaque>", "code": "<code>", "at": "2026-11-20T14:31:00+00:00"}],
  "entries":     [{"key": "<opaque>", "at": "2026-11-20T14:31:00+00:00", "enter": true, "reason": "<code>", "side": "long",
                   "entry_level": "10.50", "stop_level": "10.20", "target_level": "11.10"}],
  "execution_notes": []
}
```

A name may have several signals and several entry decisions in one session (a refused signal, a later attempt). A
signal is identified by `(key, code, at)` and an entry decision by `(key, at)`, where `at` is the bar time of the
signal it answers (the decision time when there was none). Each identity is unique within a trace; a repeat is refused.
Codes are lowercase snake case. `key` is opaque and stable; it may embed a symbol, so it stays inside this file and
is never printed. `execution_notes` in the reference is empty: production had none of the live gateway's behaviours.

#### Where each field comes from in production

The extraction reads production's append-only journals and plans. It maps rows to the trace as follows; the extraction
job and the exact row fields live with the owner's backups, not here.

| Trace field | Source rows in the production journal |
|---|---|
| candidates | the day's name-list row for the stock desk, the day's levels row for the options clone, in rank order |
| signals | the fresh-signal rows, with the bar time |
| entries | an entry row per placed order, and a blocked, missed or not-placed row (with its reason code) per refused signal |
| levels | the entry, stop and target the placed order carried |

If a field is not recorded for a session, the session is not usable and is left out of the sample by the selection
rule in the experiment record, not by what it would show.

## What the engine implements

```python
class SessionDecider(Protocol):
    def decide(self, inputs: SessionInputs) -> DecisionTrace: ...
```

`decide` is pure: the same inputs give the same trace. The harness calls it twice per session and refuses an engine
whose traces differ. The trace's `execution_notes` name where the live gateway differs from the paper desk, using
only the codes registered in QD-DEC-0001.

Run: `qd-research --data <root> --out <out> replay --engine gap_hunter --decider <module>:<factory> --cut-date YYYY-MM-DD`.
The run is refused before any replay unless every manifest carries that cut date, every session is before it, and
there are exactly the pre-registered 20 sessions (more or fewer is refused); a report is written once and never
overwritten. Exit 0 only when the verdict is `pass` (every session identical in its four decision fields and every
execution difference under a registered code); exit 1 on `fail`. The 20 is a floor that neither
`--required-sessions` nor a library caller can lower; a library caller with fewer gets `insufficient`.

## Parity rules

- Candidates, signals, entry decisions, and the entry, stop and target levels must be identical. A difference in any of
  them fails the session, whatever code an engine attaches.
- A decision-change code (the second list in QD-DEC-0001) on a key labels that key's decision-field differences: they
  are counted apart as `excused` in each category and listed per code, and they still fail the session (QD-EXP-0001/0002:
  a decision-field difference is a failure whatever its code; the candidate writes its own notes).
- Execution notes are counted per code from QD-DEC-0001 and are never failures. A code not registered there fails the
  session.
- Fewer sessions than required is `insufficient`, not a pass (the `replay` command refuses such a run before it starts).
- Quantity is not part of a trace.

## Job inputs (TCA, attribution, drift)

The nightly jobs read, under `--data`:

| Path | Rows |
|---|---|
| `events/<engine>/<YYYY-MM-DD>.jsonl` | core `order_event` documents |
| `intents/<engine>/<YYYY-MM-DD>.jsonl` | core `intent` documents, joined to events by `intent_id` (symbol, side, quantity, decision price) |
| `arrivals/<engine>/<YYYY-MM-DD>.jsonl` | optional `{"intent_id", "bid", "ask"}`: the quote at arrival (from market-data's recorder) |
| `decisions/live/<engine>/<YYYY-MM-DD>.jsonl` | `{"day", "key", "decision", "execution_code"?}` |
| `decisions/paper/<engine>/<YYYY-MM-DD>.jsonl` | `{"day", "key", "decision"}` from the same engine's paper production |
| `trades/<engine>/<YYYY-MM-DD>.jsonl` | `{"trade_id", "day", "side", "qty", "entry_decision", "entry_fill", "exit_decision", "exit_fill", "fees", "reference_price"?, "multiplier"?}` |

In the container `--data` is `/data/research/in` and `--out` is `/data/research/reports` (see `jobs.yaml`). Reports are written to `<out>/<kind>/<engine>/<YYYY-MM-DD>.json` and match
`src/quantdesk_research/schemas/report.schema.json`.
