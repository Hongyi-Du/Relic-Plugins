# Goldbach joint campaign: quick start

A research team ready to use: several models work one mathematical problem, correct each other, keep every result
with its version and source, have their Lean checked by Relic itself, and stop at your budget and the weekly reset.
You fill in the problem, the models, the workspace and the budget; nobody else's accounts, sessions or results come
with it.

1. `python -X utf8 scripts/relic_template.py answers goldbach-campaign --out answers.json` and fill it in
   (`examples/offline/answers.json` is a filled example).
2. `python -X utf8 scripts/relic_template.py preview goldbach-campaign --answers answers.json`: what will be
   created, what this computer lacks (clients, Lean) and how to fix it, which reviews are no longer independent.
   Nothing is written, run or spent.
3. `python -X utf8 scripts/relic_template.py import goldbach-campaign --answers answers.json`: a new organization;
   no session starts, no model is called, no command runs.
4. `python -X utf8 scripts/relic_template.py trust --org <id> --verifier lean-core` once you have read the command.
5. Start the session seats in the Relic App; the lead starts call seats with `research op=run member=prover`, or
   with Run once in the Relic App's research workbench (the flask in the toolbar), which also shows where each member
   runs, the model asked for and the one that answered, calls, errors and recovery, results, correction chains, blind
   rounds, checks and the budget. An empty budget (`{}`) sets no limit of its own: the real allowance, stopping at the
   weekly reset, one call at a time per account.

`examples/offline` holds a small problem in core Lean with a correct proof and proofs that compile but must be
rejected (sorry, an extra axiom, a changed statement, a changed definition). `examples/case-n3` replays a
desensitized correction: an over-broad estimate, refuted at N = 3, and the revision that stays pending until it is
verified. See README.zh-CN.md for the full guide.
