# Goldbach joint campaign: quick start

A research team ready to use: several models work one mathematical problem, correct each other, keep every result
with its version and source, have their Lean checked by Relic itself, and stop at your budget and the weekly reset.
You fill in the problem, the models, the workspace and the budget; nobody else's accounts, sessions or results come
with it.

**The easy way:** give this page to your Claude Code, Codex or Antigravity and say "install Relic as this page says
and run the offline example and the correction case". Every step below is a command; the offline part calls no model.

You need Relic 0.9.1 or later ([download page](https://hongyidu.ai/relic/en/plugins) or
[GitHub Releases](https://github.com/Hongyi-Du/Relic-Plugins/releases); on macOS the commands run in
`Relic.app/Contents/Resources/engine`), Python 3.11+, and Lean 4 (elan) for the checks. The offline example needs no
`install.py`, no Mathlib and no model client. A session that has just installed Relic has no Relic tools until it
restarts, so everything below goes through `scripts/relic_template.py`. Run it in the Relic folder and give full paths.
Relic keeps its data in `.relic` in your home folder, so the example organization shows in your Relic App; to keep
a trial apart and delete it afterwards, set `RELIC_HOME` to a new empty folder in that terminal first.

1. Copy `plugins/relic/templates/goldbach-campaign/examples/offline/answers.json` and set `workspace` to the full path
   of a folder of your own (not inside Relic's folder). Everything else is filled in, the budget is `{}`.
2. `python -X utf8 scripts/relic_template.py preview goldbach-campaign --answers <answers.json>`: what will be
   created and what this computer lacks; nothing is written, run or spent. No line should list missing answers.
3. `python -X utf8 scripts/relic_template.py import goldbach-campaign --answers <answers.json>`: a new organization
   (its id starts with `org_`); no session starts, no model is called, no command runs.
4. `python -X utf8 scripts/relic_template.py trust --org <id> --verifier lean-core --yes` once the person has read the
   command (`lean {file}`, run in the workspace).
5. `python -X utf8 scripts/relic_template.py replay goldbach-campaign/offline --org <id> --wait`: six Lean files are
   submitted and checked; every line ends with ✓ (Proof: target; Lemma: partial; sorry and an extra axiom: rejected;
   a smaller statement and a changed definition: statement changed).
6. `python -X utf8 scripts/relic_template.py replay goldbach-campaign/case-n3 --org <id> --wait`: an over-broad
   estimate, refuted at N = 3 by a verified counterexample, and the revision that stays unverified.
7. `python -X utf8 scripts/relic_template.py report --org <id>`.

The research tool works the same from a terminal: `scripts/relic_template.py research --org <id> [--as member] <op>
key=value ...` (submit, review, verify with `--wait`, brief, list, read, graph, checks, run; `research --org <id>
help` lists them). For a real campaign, write a new form with `answers goldbach-campaign --out <answers.json>` (its
`_说明` key explains each answer), start the session seats with `python -X utf8 scripts/relic_template.py start --org
<id>` and the call seats with `research op=run member=prover` or Run once in the App's research workbench (the flask
in the toolbar). On Windows the sessions open in the Claude or Codex desktop app, titled "<organization> · <member>"
next to your own sessions (on macOS, on the command line); New session on a member's card in the App does the same.
A Codex session keeps the model and effort from the form. A session in the Claude desktop app uses them for its first
turn only and then the model picked in Claude, so to keep that model, pick it for the session there.
Do not start members as terminal sessions of your own (`claude -p`, `codex exec`, a terminal with `RELIC_ORG`): the
person cannot find those in Claude or Codex. From then on calls use your allowance.

Start with an empty budget (`{}`): no limit of its own, the real allowance, one call at a time per account, stopping
at this week's reset. A limit is `{"codex": {"baseline": 10, "allow": 20}}` (used at the start of the week, points
this project may add); without a `reset`, the reset of the project's first reading this week is kept. Stopping at the
reset needs a reading of the account: Codex and Antigravity are read directly, Claude with `"reader": "oauth"` (your
consent to ask with Claude Code's login); a limit Relic cannot read holds its calls.

See README.zh-CN.md for the full guide: roles, how a result moves, the files of both examples, the budget, the report
and what is and is not guaranteed.
