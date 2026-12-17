# Replay extraction: production's records into the golden-replay layout

P3 (QD-EXP-0001, QD-EXP-0002) replays each engine over production's own sessions and compares the trace with what
production decided. This page says, per engine and per input of `docs/replay-inputs.md`, what production actually
recorded, where it sits in the backups, what it did not record and how that gap is filled, and how the owner turns
a restored snapshot into `<replay-inputs>/<engine>/<date>/` with `scripts/extract_replay_inputs.py`.

The owner's order (2026-12-05): the options clone goes live first, so its extraction, replay inputs and QD-EXP-0002
verdict come first and must be complete; Gap Hunter (QD-EXP-0001) follows once the clone's result is recorded and
may stay documented but unrun in this phase. The sections keep that order.

Everything here is read-only against production. The backup bucket is read with a read-only token, nothing is
written to it, no order is placed, the host is not touched. No credential is read by any script in this repository:
the owner fetches with their own tools and the converter reads files.

Production is read at `origin/integration` of the paper lab as of 2026-12-05; the engines were ported at its commit
`96b66c09` (2026-11-28). "Writer" below names the production module that writes the record.

## 1. What production records, per input

### 1.1 Options clone (goes live first: its replay comes first)

| Harness input | Production record | Where | In the nightly backup | Converter source |
|---|---|---|---|---|
| `plan.names` | the `names` row: the focus names of the session's edition by rank (`source: focus`), or the fallback list (`source: fallback`), capped, with `dropped`, `topped_up`, `off_desk`, `standing` | `data/live/options_journal.jsonl` | yes | as recorded (sorted); `source` and `dropped` go in the manifest counts |
| `plan.expiry` | `expiries{root: date}` of the `names` row | journal | yes | as recorded |
| `plan.expiry_days` | names whose expiry is the session | derived | — | derived |
| `plan.half_day` | the broker calendar at run time | not recorded | — | `--calendar`; a half day is not a regular full session and is skipped (`half_day`), so the flag is always false in a converted session |
| `plan.macro`, `plan.earnings` | `config/events/macro_events.csv`, `earnings.csv` in git at the release that ran | git | n/a | `events/<date>/` = those two files at that release (`git show <release>:config/events/…`) |
| `plan.halts` | not recorded (no halt row exists) | — | — | none; a halt the engine would have seen is an open gap |
| `plan.marks` | the levels production read at arm time: per name, the dashboard's **options edition** for the session (`level_source[root] == "edition"`, the usual case since the desk's names began), else its own daily-bar levels (`tape`); the pre-market high and low are kept exactly (`premarket` row `high_low`); `level_diffs` records where the edition and the bars disagreed by more than 0.05 | the `names` row (which source) and the `premarket` row (PMKH/PMKL); the edition itself is **not in restic**: the dashboard keeps a copy of every edition it received, per session, in its private store (under `<blob-prefix>`, per session) | partly | `editions/<date>.json` = the session's edition copies; only the latest copy with a `received_at` at or before the `names` row's time (what the arm read) is used, read with the engine's `levels.names`/`strong` exactly as production read it (`--engine-config`); `marks/<date>.json` from the engine's helper (`scripts/replay_marks.py`) only for `tape` names, accepted only when its PMKH and PMKL equal the `premarket` row's high and low (1e-4), otherwise the session is refused |
| `plan.contracts` | the chain at decision time: **not persisted** | — | no | the lab tape's `volume` (max over the day) and `open_interest` parts |
| `plan.state_blocks` | the runner's state blocks per bar (an open position, a latch, a pause, the kill switch), named in each decision line's `gates` | `var/options/decisions/<date>.jsonl` | yes | lifted per (root, bar) where a block gate has `ok: false` |
| `bars/<ROOT>.jsonl`, `bars/SPY.jsonl` | 1-minute bars: **not persisted** | — | no | the owner's SIP fetch |
| `quotes/<OCC>.jsonl` | option quotes: **not persisted** by the clone. The lab tape records the focus names' option quotes (tier 1: strike within 3 %, ask ≤ 3.00, ≤ 5 sessions to expiry; a row per change, every 5 s) to a separate bucket. The clone keeps, per order it sent, `quoted_bid`, `quoted_ask`, `quote_age_s` (`entry_sent` row) and, per decision line, the chosen contract's expiry, delta and whether its greeks were modelled (`contract`) | `<tape-bucket>`, per session and part; journal | no (its own bucket, not in restic); yes | `tape/<date>/option-*.parquet`, filtered to the names' expiries; the `entry_sent` quotes are the cross-check of the tape at the entry times |
| reference signals | each decision line's `signals[]`: `setup`, `side`, `level`, `entry`, `gates`, `reason`; a line written again after a restart marks `already` | decision lines | yes | code `setup_side_level`, at = the bar end; `already` signals skipped |
| reference entries | the line's `action`: `entered`, `entry-refused` (the decision was to enter; the order was refused), `signal-refused`, `no-setup` | decision lines | yes | one per line with signals; `entered`/`entry-refused` enter |
| reference stop and target | only for an order it sent: `invalidation`, `next_level` of the plan file | `var/options/plans/plan_<date>-O-<n>.json` | yes | matched on (root, signal_bar, setup, side); none for a refused signal |

Production refuses with the first failing name of its REASON_ORDER (`kill, latch, off, open-position, loss-pause,
cooldown, stalled, event, trend, extension, room, reach, shock, contract`; `off` logs `entries-off`, `stalled` logs
`stock-feed-stalled`). The port's order has `entries-off-file` (its own switch), `halt` and `expiry-day` as well;
`kill` was added at the head by the engine's replay PR so recorded kill-switch refusals sort the same way.

### 1.2 Gap Hunter (stock engine; the next phase)

| Harness input | Production record | Where | In the nightly backup | Converter source |
|---|---|---|---|---|
| `plan.calendar` | the day's open and the `flatten` time of the `armed` row; close = flatten + 10 min | `data/live/smallcap_journal.jsonl` | yes | `--calendar` (the dashboard's `market-calendar.json`: sessions and half-day closes) |
| `plan.switched_on` | the `trial` of the `armed` row (a journal trial id) | journal | yes | `--trial <journal id>=gap\|rotation` |
| `plan.budget_usd` | `virtual.equity` of the `armed` row | journal | yes | as recorded |
| `plan.pool` rows | the 09:25 pool, saved since 2026-11-22 | `data/candidates_live/<date>.parquet` | **Fridays only** (`data/` is in the weekly snapshot, not the nightly one) | parquet → rows, NaN → null, dates → ISO |
| `plan.pool.pm_bars` | the pool names' pre-market minute bars | `data/pm_bars_live/<date>.parquet` | Fridays only | parquet → rows |
| `plan.funnel` | `load_spec("SPEC-0001")` at run time (RESTRICTED text) | not recorded | — | `--funnel` = the engine's `config/funnel.yaml` (the port of the generated ranking config) |
| `bars/<SYM>.jsonl` | 1-minute bars: **not persisted**; the runner holds them in memory | — | no | the owner's SIP fetch (`fetched/<date>/bars/`) |
| `quotes/<SYM>.jsonl` | the quote stream: **not persisted**; each gap row keeps `nbbo` and `quote_age_s` at its decision | journal | yes (the decision rows only) | the owner's SIP fetch (`fetched/<date>/quotes/`); else the journal's `nbbo` at `ts − quote_age_s`, and the manifest says so |
| reference candidates | `gap_names` row (rotation: `[[rank, symbol]]`) or `gap_primary` row (gap rule) | journal | yes | as recorded |
| reference signals and entries | `signal_blocked`, `entry_placed`, `entry_not_placed` rows with `code` e1–e4, `signal_t` (bar start), `trigger`, `stop`, `blockers`, `detail` | journal | yes | first row per (symbol, signal bar) wins, as the engine's trace builder does |

The journal is hash-chained (`prev_sha256` per row) and written with `json.dumps(default=str)`, so pandas stamps
read like `2026-11-25 14:35:00+00:00` (a space, an offset); the converter reads both that and the `T`/`Z` form.

Rows the port does not know: the momentum rules (`code` m1, m2; `mom_scan` rows) that production added on
2026-12-03 and 2026-12-04. They are counted (`momentum_rows`) and left out of the reference.

### 1.3 The backups themselves

`wt.ops.backup` runs restic nightly over `var`, `data/live` and `logs` of `<host-checkout>` with the owner's
backup tags and host id; on Fridays `data/` as a whole is added, which is where the pool and pre-market parquet
files live. The restic repository is `<backup-repository>` (the bucket `<backup-bucket>`) with `RESTIC_PASSWORD` and
the bucket keys as `AWS_*`. The lab tape is uploaded write-once to the bucket `<tape-bucket>` with its own token and
is not in restic. Nothing in either bucket is written by this procedure.

The owner's concrete values (host checkout, tags, host id, bucket names, endpoint, Blob prefix) live in the private
handbook.

## 2. Which sessions can be replayed at all

The experiments select "the 20 most recent regular full sessions before the cut date for which production's
backups hold every input". Read literally against §1, **no session qualifies for either engine**: minute bars,
quote streams, option chains and the clone's marks are not in the backups. QD-DEC-0003 (accepted 2026-12-17) declares the
substitutes: the owner's vendor re-fetch of SIP bars and quotes, the lab tape for option quotes, the engine's marks
helper checked against the recorded pre-market high and low, and the recorded state blocks as plan input. With
those, the sessions whose production logic the port matches are:

| Engine | Comparable from | Why not earlier | Why not later | Full sessions to 2026-12-04 |
|---|---|---|---|---|
| Options clone | 2026-11-19 | SIP-only stock feed from 2026-11-19; finished 2-minute bars from 2026-11-17; the desk's names from 2026-11-23 | — | 10 (11-19, 11-20, 11-23, 11-24, 11-25, 11-30, 12-01 to 12-04; 11-26 closed, 11-27 a half day) |
| Gap Hunter | 2026-11-23 (gap rule), 2026-11-25 (rotation rule) | the gap rule armed on 2026-11-22 for the next session; rotation on 2026-11-25; the pool files exist from 2026-11-22 | production switched to its momentum rules on 2026-12-03 (v2) and 2026-12-04 (v3), which the port does not have | at most 6 (11-23, 11-24 gap; 11-25, 11-30, 12-01, 12-02 rotation; 11-26 closed, 11-27 a half day) |

So both experiments are `insufficient` under the pre-registered 20-session rule today. The clone reaches 20 full
sessions on 2026-12-18 (ten more sessions from 12-07) if the port keeps matching production. Gap Hunter cannot reach 20 under the ported
rules; following production's later rules is a registered decision for the owner, not a replay matter.

## 3. The owner's procedure

All paths below are on the owner's Mac. `ENGINE` is `gap_hunter` or `options_clone`. Nothing below needs a
production host login.

### 3.1 Tokens (owner only)

Create, in the Cloudflare account that holds the buckets, an R2 API token with **Object Read only** on `<backup-bucket>`
(and a second one on `<tape-bucket>` for the clone). Put them in the shell as `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`, plus `RESTIC_REPOSITORY` and `RESTIC_PASSWORD` from the owner's Passwords. Revoke both
tokens when the extraction is done. `restic` is not installed on the Mac (`brew install restic`); `rclone` is.

### 3.2 Restore the production paths (read-only)

```bash
export RAW=~/Code/quantdesk/replay-inputs/raw/$ENGINE
mkdir -p "$RAW"
```

```bash
restic --no-lock snapshots --tag <backup-tag> --json | python3 -I -c 'import json,sys; [print(s["short_id"], s["time"][:10], ",".join(s["tags"])) for s in json.load(sys.stdin)]' | tail -30
```

Pick the newest snapshot `SNAP` taken after the last session in the window (nightly snapshots hold every earlier
session's journal rows and decision lines; the pool parquet files need a **Friday** snapshot). List before you
restore, so nothing unexpected comes back:

```bash
restic --no-lock ls "$SNAP" <host-checkout>/data/live <host-checkout>/var/options | head -50
```

```bash
restic --no-lock restore "$SNAP" --target "$RAW/restore" --include <host-checkout>/data/live/smallcap_journal.jsonl --include <host-checkout>/data/live/options_journal.jsonl --include <host-checkout>/var/options/decisions --include <host-checkout>/var/options/plans --include <host-checkout>/var/options/names --include <host-checkout>/data/candidates_live --include <host-checkout>/data/pm_bars_live
```

```bash
ln -s restore<host-checkout>/data "$RAW/data" && ln -s restore<host-checkout>/var "$RAW/var"
```

Do not open the restored folders in Finder before converting: a `.DS_Store` placed inside a session directory
later would make the harness refuse the session (`unlisted_file`); the converter writes the session directories
itself and only hashes what it wrote.

### 3.3 Clone first: the edition copies production read (owner only)

The dashboard keeps every options edition it received, per session, in its private Blob store under
`<blob-prefix>/<session>/`. The clone read the latest one up at its arm (about 09:00–09:25 New York); the converter
picks that copy by the `names` row's time. The store's token is the dashboard project's `BLOB_READ_WRITE_TOKEN`
(a read-write token: use it on your Mac only, for this listing and these downloads, nothing else):

```bash
mkdir -p "$RAW/editions" && vercel blob list --prefix "<blob-prefix>/$D/" --rw-token "$BLOB_TOKEN" --limit 100
```

Download every listed copy of the session (the private store wants the token as a bearer header) into one folder,
then wrap them in one JSON list for the converter:

```bash
mkdir -p "$RAW/editions/$D.copies" && for u in <the listed URLs>; do curl -sS -H "Authorization: Bearer $BLOB_TOKEN" "$u" -o "$RAW/editions/$D.copies/$(basename "$u")"; done
```

```bash
python3 -I -c 'import glob, json, sys; print(json.dumps([json.load(open(p)) for p in sorted(glob.glob(sys.argv[1] + "/*.json"))]))' "$RAW/editions/$D.copies" > "$RAW/editions/$D.json"
```

QD-DEC-0003 names one edition: the latest copy received at or before the arm. The converter therefore refuses,
never patches: a session with an `edition` name and no copy (`edition_missing`), whose copies were all received after
the `names` row (`edition_after_arm`) or carry no readable `received_at` (`edition_unstamped`; a bare edition counts
as unstamped), or whose chosen copy names another session (`edition_wrong_session`, the check the live runner makes);
and one whose `names` row has no time (`arm_missing`). There is no fallback to the marks helper for an `edition`
name. The manifest counts the copies, the unstamped ones and those received after the arm.

### 3.4 Fetch the SIP bars and quotes (owner only, the key stays in the owner's shell)

For each session `D` and each name the session needs (Gap Hunter: the `gap_names`/`gap_primary` names; clone: the
`names` row plus `SPY`), 1-minute SIP bars over the session and, for Gap Hunter, SIP quotes 09:30–11:00 New York.
The converter accepts the vendor's JSON answer as is, one file per symbol, several pages concatenated as a JSON list.

```bash
fetch() { # fetch <bars|quotes> <SYMBOL> <start-utc> <end-utc> <outfile>
  local kind=$1 sym=$2 start=$3 end=$4 out=$5 token="" page
  echo "[" > "$out"
  while :; do
    page=$(curl -sS -H "APCA-API-KEY-ID: $ALPACA_KEY" -H "APCA-API-SECRET-KEY: $ALPACA_SECRET" \
      "https://data.alpaca.markets/v2/stocks/$kind?symbols=$sym&feed=sip&limit=10000&start=$start&end=$end&timeframe=1Min&adjustment=raw${token:+&page_token=$token}")
    printf '%s' "$page" >> "$out"
    token=$(printf '%s' "$page" | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("next_page_token") or "")')
    [ -z "$token" ] && break
    echo "," >> "$out"
  done
  echo "]" >> "$out"
}
```

```bash
D=2026-11-25; mkdir -p "$RAW/fetched/$D/bars" "$RAW/fetched/$D/quotes"
for S in AAA BBB; do fetch bars "$S" "${D}T09:00:00Z" "${D}T21:05:00Z" "$RAW/fetched/$D/bars/$S.json"; done
for S in AAA BBB; do fetch quotes "$S" "${D}T14:30:00Z" "${D}T16:00:00Z" "$RAW/fetched/$D/quotes/$S.json"; done
```

For the clone, `scripts/replay_fetch_list.py --raw "$RAW" --session D …` reads each session's `names` row from the
restored journal and writes `$RAW/fetch-list.json`: per session, the names plus `SPY` for the 1-minute bars, and the
names that need daily bars for the marks helper (the `tape` names) with production's 420-day window. Run it after the
edition copies are downloaded. A session with `edition` names and no edition copy is flagged
(`edition_names_without_copy`): the converter refuses it (`edition_missing`), since QD-DEC-0003 declares no fallback
for those names (§3.3). It prints counts only; the file holds symbols
and stays in the owner's folder.

(`timeframe` is ignored by the quotes endpoint. Replace the symbols with the session's names; the converter reads
them from the journal and only converts what it finds under `fetched/`.)

### 3.5 Clone: the lab tape, the event files and the marks of `tape` names

```bash
rclone copy "<tape-remote>:<tape-bucket>/<tape-prefix>/$D" "$RAW/tape/$D" --include "option-*.parquet" --include "open_interest-*.parquet" --include manifest.json
```

The event files at the release that ran the session (the `armed` row's `release_commit`, or the production `main`
history for that date):

```bash
mkdir -p "$RAW/events/$D" && for f in macro_events.csv earnings.csv; do git -C <production-checkout> show "<release-commit>:config/events/$f" > "$RAW/events/$D/$f"; done
```

Marks of names whose `level_source` is `tape` (production built them from daily bars itself): `marks/<D>.json` as
`{root: [{"name", "price", "strong"}]}` from the engine repository's marks helper, `scripts/replay_marks.py` in
`quantdesk-options-clone` (its docstring gives the daily-bar window it needs). The converter accepts a `tape` name's
marks only when the file has exactly one PMKH and one PMKL and they equal the `premarket` row's high and low within
1e-4 (`marks_mismatch` otherwise), and refuses a `tape` name the `premarket` row does not cover
(`premarket_missing`). A `level_source` other than `edition` or `tape` is refused (`unknown_level_source`). Names
read from the edition need no helper.

### 3.6 Convert

```bash
cd ~/Code/quantdesk/quantdesk-research && ../.venv/bin/python scripts/extract_replay_inputs.py options_clone --raw "$RAW" --out ~/Code/quantdesk/replay-inputs --cut-date "$CUT" --calendar <production-checkout>/dashboard/src/lib/market-calendar.json --bars-feed sip --engine-config ../quantdesk-options-clone/config/options_clone.yaml $(for d in $SESSIONS; do printf -- '--session %s ' "$d"; done)
```

```bash
cd ~/Code/quantdesk/quantdesk-research && ../.venv/bin/python scripts/extract_replay_inputs.py gap_hunter --raw "$RAW" --out ~/Code/quantdesk/replay-inputs --cut-date 2026-12-05 --calendar <production-checkout>/dashboard/src/lib/market-calendar.json --bars-feed sip --funnel ../quantdesk-gap-hunter/config/funnel.yaml --trial <gap-trial-id>=gap --trial <rotation-trial-id>=rotation --session 2026-11-23 --session 2026-11-24 --session 2026-11-25 --session 2026-11-30 --session 2026-12-01 --session 2026-12-02
```

`CUT` is the experiment's cut date, written `YYYY-MM-DD` exactly (`20261219` is refused): for this QD-EXP-0002 run,
`2026-12-19`. It goes into every manifest before any replay runs, and the replay command checks it.

The trial ids are the `trial` values of the `armed` rows (the production hypothesis ids of the gap and rotation
trials); they are passed here and recorded nowhere in this repository. The converter prints one JSON line per
session: `session_extracted` with counts, or `session_skipped` with a code (`no_bars`, `marks_missing`,
`no_option_quotes`, `trial_not_ported`, `feed_not_allowed`, `not_a_session`, `half_day`, `after_cut_date`,
`already_extracted`, `edition_missing`, `edition_after_arm`, `edition_unstamped`, `edition_wrong_session`,
`arm_missing`, `unknown_level_source`, `premarket_missing`, `premarket_inverted`, `marks_mismatch`, `plan_unmatched`,
`plan_incomplete`, …). An entered decision (`entered` or `entry-refused`) takes its stop and target from its plan
file; with no plan (the runner can refuse an entry before writing one) or a plan with no stop, the session is refused
(`plan_unmatched`, `plan_incomplete`), because parity compares every entry's levels. Option quotes
come from the lab tape only: a session without tape quotes for its names is `no_option_quotes`, whatever was fetched.
Lines of a journal or of the decision file that are not JSON objects (a torn write) are read past and counted
(`journal_torn_lines`, `decision_torn_lines`), never dropped silently. A skipped session leaves nothing behind; an extracted one is never overwritten. The
manifest records the converter's commit, the declared source of every input and the counts; a counts-only copy
sits at `<out>/<engine>/extraction/<date>.json`.

### 3.7 Replay

`qd-research` is the harness's console script. The copy in the shared venv is the pinned install the engine
repositories require (`requirements-dev-extra.txt`), so `src` goes first on `PYTHONPATH` to run this checkout's
commit; the engine's package follows. `python -m quantdesk_research.jobs.cli` has no entry point and does nothing.
The owner runs each engine from its merged commit.

The clone's decider factory is `quantdesk_options_clone.replay:factory` (quantdesk-options-clone#4); it reads the
package's `config/options_clone.yaml` once, before any decision:

```bash
cd ~/Code/quantdesk/quantdesk-research && PYTHONPATH=src:../quantdesk-options-clone/src:../quantdesk-core/src ../.venv/bin/qd-research --data ~/Code/quantdesk/replay-inputs --out ~/Code/quantdesk/replay-reports --root . replay --engine options_clone --decider quantdesk_options_clone.replay:factory --cut-date "$CUT"
```

Gap Hunter, in the next phase:

```bash
cd ~/Code/quantdesk/quantdesk-research && PYTHONPATH=src:../quantdesk-gap-hunter/src:../quantdesk-core/src ../.venv/bin/qd-research --data ~/Code/quantdesk/replay-inputs --out ~/Code/quantdesk/replay-reports --root . replay --engine gap_hunter --decider quantdesk_gap_hunter.decider:factory --cut-date "$CUT"
```
Before the decider runs, the command reads every session's manifest and refuses the run (exit 2, a `replay_refused`
line with a code, no report) when a manifest's `cut_date` is not `--cut-date` (`manifest_cut_date_differs`), a
session is on or after the cut (`session_not_before_cut_date`), or there are more session directories than the
required 20 (`sessions_more_than_required`: QD-EXP-0002 fixes the sample in advance, and no session is dropped or added
to fit). Fewer than 20 are replayed and reported with the verdict `insufficient` (rule 4). An unreadable manifest
exits 4.

Reports go to `<out>/replay_parity/<engine>/<run-date>.json` (counts and codes only). A result is written once: if
that file exists the run is refused (exit 2, `report_exists`) and the report is left as it was. The report's schema is
a published contract, so the cut date and the session dates are in the `replay_done` log line. Reports are not
committed; the experiment's Results section takes the verdict and the counts. Exit code 0 means `pass`, 1 `fail`
(the report says which sessions). The command never writes `insufficient`: with fewer than 20 sessions it refuses
the run instead, so no early count is read. `insufficient` remains the library verdict (`ParityReport`) for fewer
sessions than required, even when a session failed (QD-EXP-0002 rule 4).

On 2026-12-05 both engines' own test fixtures were taken through this whole chain (production-shaped files →
converter → loader → decider → parity → `qd-research replay --required-sessions 1`) with verdict `pass`. Since #10 and
#12 the command line refuses any `--required-sessions` below the pre-registered 20, so a synthetic round trip now
needs 20 sessions; `docs/p3-readiness-2026-12.md` records the clone's. Either way it proves the mapping and the
commands, not production parity.

## 4. Normalisation rules the converter applies

- Every timestamp is written with an offset in UTC; a row outside 04:00–20:00 New York on the session date is
  dropped and counted (`rows_outside_session`); series are sorted by time.
- Prices are written as decimal strings with the digits the source had; the loader parses them as `Decimal`.
  Parity compares numerically, so `10.25` and `10.2500` match.
- A reason code is the lowercase snake form of the production text, cut to 41 characters: the first blocker's name
  before its colon (Gap Hunter), or the first signal's `reason` with `-` → `_` (clone); `placed`/`entered` when the
  decision was to enter.
- The first row per (name, signal bar) wins; later rows of the same bar are counted (`repeat_rows`,
  `repeat_bars`), as the engines' own trace builders do.
- `plan.state_blocks` holds only block gates that failed (`ok: false`), with the recorded value as a string.
- Marks from an edition copy are read as production read them: the levels whose `name` is in the engine's
  `levels.names`, `strong` when the name is in `levels.strong` or in a big zone's members, plus PMKH/PMKL from the
  `premarket` row; only the latest stamped copy received at or before the `names` row's time, of the session itself.
- The gap rows of trials that are not in the trial map are counted (`rows_other_trial`) and left out.

## 5. What a replay cannot show, even with every file

- **Decision-change codes label, they never excuse.** The clone's decider emits the QD-DEC-0001 decision-change
  codes `shock_pause`, `halt_pause`, `expiry_cutoff` and `quote_max_age` on the name and bar where its own rule
  differs from production's (`macro_row_fail_closed` is being added in the engine repository). The parity report
  counts a difference on such a name as `excused`; the session still fails (QD-EXP-0002). Gap Hunter's decider emits
  none.

- **Quote visibility timing.** Production saw one quote at one instant; the replay sees the vendor's full history
  and takes the latest at or before the decision time. A quote that reached production late shows up early here.
- **Contract volume at decision time.** The tape's `volume` is the day's running total at each quote; the plan
  carries one number per contract (the maximum), so the clone's volume floor can differ near the floor.
- **Tape coverage.** Tier limits (strike band, ask cap, expiry window, cap per name) can leave a contract production
  priced without a tape row; that session's `contracts` and `quotes` are then short, and the clone's `contract`
  gate can refuse where production entered. The manifest's `contracts` count and the parity report's `missing`
  make this visible; it is not a port bug.
- **Rules after the port.** Production's momentum rules (Gap Hunter, from 2026-12-03) are not in the port and
  cannot be replayed by it.
