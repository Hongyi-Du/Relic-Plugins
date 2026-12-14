# Research collaboration (`research` tool) and organization templates

From Relic 0.9.0 (plugin 0.20.0) a research team's needs are part of Relic instead of custom scripts in its project.
Several models can divide one problem between them. Results keep their version, scope and source. A refutation marks
what builds on it for re-review. Relic verifies Lean itself. One-shot model calls have a ledger, a budget gate and
recovery. A new session starts from what the organization knows. The whole setup can be saved as a template that
others import.

- **Results** (F1, F2 …) have immutable versions (F3@2), each with:
  - statement, scope, body and evidence;
  - files with their sha256;
  - where the version came from: a member's tool call, or a model call and its output file.

  Kinds: claim, counterexample, gap, failure (an approach that does not work, and why), candidate, note.
- **Links**: depends_on, cites, revises, refutes (from a review and its counterexample), verifies (from a verification
  run, V#) and adopts. When a version is refuted, withdrawn or revised:
  - whatever depends on it, transitively, or adopted it is marked for re-review;
  - whatever cites it is marked as citing an invalid result;
  - the owners are told, and the history stays.
- **Two dimensions**: the review state (submitted, accepted, returned, refuted, superseded, withdrawn) and the
  verification level (none < counterexample < partial < target < external). Only a check Relic ran, or an external
  confirmation the leader records, raises the level.
- **Blind rounds** (B#) come in two kinds:
  - solve: members submit independently;
  - review: members review independently, and the verdicts count only at the reveal.

  Until the reveal, nobody but the author reads a sealed version through Relic, and the leader sees who submitted,
  not what. Relic cannot stop a member from reading files on disk or being told by message: separate folders, OS
  accounts or machines do that.
- **Verifiers** run a command only after the person trusted it; changing the command asks again. A Lean check records:
  - the frozen target and its digest;
  - the toolchain and dependency versions;
  - every file's sha256;
  - the command, its folder, return code and duration;
  - the unresolved items: sorry, admit, native_decide, axioms, unsafe, #exit, a kernel check turned off, and any axiom
    beyond propext, Classical.choice and Quot.sound.

  Verdicts: failed, rejected, statement_changed (the target or a definition it uses differs from the frozen
  statement), partial, target, counterexample, timeout. Checks run at lower priority on a few cores while the person
  is at the computer, and on the whole machine once they leave.
- **Call seats** run one-shot calls: `claude --print` without tools or a saved session, `codex exec` in a read-only
  sandbox, or `agy --print`. Each starts from the project's brief and its answer becomes the member's result. The
  ledger records:
  - the model asked for and the model that answered (unknown when the client does not say);
  - where the call ran and its output limit;
  - its activity and status;
  - errors in the client's own words, the recovery and the result.

  No call is replayed and none runs twice: one key per iteration and attempt, one runner per seat, and a dead runner's
  call is followed to its end, never restarted. Recovery by kind of failure:
  - an output-limit failure is kept, and the next call asks for one lemma;
  - sign-in and billing failures stop without a retry;
  - a lost call is retried once;
  - an empty answer waits for new input.

  A long or quiet call is never ended for it; only a hard timeout set for the seat ends one.
- **Budget**: the gate takes the tighter of the account's real allowance (from agy, Codex's own files, Claude's usage
  endpoint with the person's consent, or a reading by hand) and the person's limit. Calls stop:
  - at the ceiling;
  - at the weekly reset (a budget that names none, `{}` included, keeps the reset of the project's first
    reading that week);
  - without a fresh reading when a limit is set;
  - while extra billing is on.

  They wait for the five-hour window and for concurrency. Pauses stop new calls by project, member or account;
  stop_running ends the running ones. The person's pauses are the person's to lift.
- **Report**: verified and adopted results, correction chains, duplicates, failures and recoveries, human
  interventions and resources by account and purpose, with the overhead share. A JSON export holds every record for
  later comparisons at the same budget.
- **Templates** (`scripts/relic_template.py`):
  - list, answers, preview (writes, runs and spends nothing);
  - import (a new organization, no session, call or command);
  - trust (shows the command first; `--yes` once you have read it), export (an allow-list), copy, report;
  - research: the research tool in a terminal, as the person or as a member (`--as`), with `--wait` for a check's
    verdict; a result submitted there records that it came from the command line;
  - replay: a case file's steps by the members it names, compared with what the case expects (for example
    `replay goldbach-campaign/offline`).

  An agent session that has just installed Relic has no Relic tools until it restarts; research and replay let it
  submit, verify and review from the command line.

  Export leaves out accounts, credentials, sessions and ids, results, readings, strong rules and approvals. Local
  paths become blanks, and a package holding a local path, a credential, a session id or an organization id is
  refused. The bundled Goldbach template is in `plugins/relic/templates/goldbach-campaign`.

## The research workbench in the Relic App

The flask button in the toolbar opens the selected organization's research workbench (the same on Windows and macOS):

- **Members**: each seat's duties, where it runs (one-shot calls, desktop app, command line, in the App, not started;
  "unknown" when it cannot be told), the model asked for and the model that answered ("unknown" when the client did not
  say), the state of its last call (pending, started, returned, failed, empty, stopped, lost, blocked before it
  started), its runner, its latest activity and where it came from, how long it has been quiet, the output limit, the
  client's own error, the recovery chosen, and its answer and raw output files. A member whose client is missing or
  who has no session says why. A call seat can be run once or stopped.
- **Results**: the newest 100 with their state, verification level, why they are to be re-reviewed and whether they are
  sealed; opening one loads its versions, links, reviews and checks.
- **Correction chains, blind rounds** (with Reveal), **verification** (a verifier's command runs only after you trust
  it; each check shows its verdict, level, time, what is unresolved, the axioms used and the statement digest) and the
  **budget** (the week's use and reset, where the reading came from, the limit, concurrency, and whether calls may start
  now and why not).
- At the top, "Pause new calls" and "Pause and stop running calls" pause the whole project, and "Write the report"
  writes the report. Only you lift a pause you set.

It refreshes every 5 seconds and redraws only the rows that changed.
