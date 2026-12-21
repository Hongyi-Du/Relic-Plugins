"""[Alpha rules: ours, not in Relic] One format for every protocol: text, check, alpha.

As released, a weak protocol carries words and no rules, a strong one carries rules and shows members no words of its
author. The two differ in what members read, in whether a violation is noticed at all, and in whether it is stopped.
With RELIC_ALPHA_RULES=1 they differ in one thing only:

  text    title, trigger and guidance: what members read. It does not say what alpha is.
  check   rules (deny, require_before, require_review, check): decides whether a call violates the protocol. It runs on
          every call it covers, whatever alpha is, and every violation is recorded (event protocol.violated, with a preview and
          a digest of the full input); a covered call that complies is recorded too (event protocol.complied).
  alpha   the probability, 0 to 1, that a call that violates the protocol is blocked. A call that complies never is.

The member who proposes a protocol chooses where its alpha starts: strength "strong" is 1, "weak" is 0.
RELIC_ALPHA=<number> sets one alpha for the whole book of a run (a test arm). Nothing members read changes with it.
Without RELIC_ALPHA_RULES=1 none of this is in force and the plugin behaves as released.

This module imports nothing of Relic: a host can load the file on its own for skill()."""
import hashlib
import json
import os
import re

STRENGTHS = {"weak": 0.0, "strong": 1.0}
INPUT_KEPT = 4000  # characters of a violating call kept in its event
BASH_SUMMARY_LIMIT = 4000  # command characters in recent, including examples


def on():
    return os.environ.get("RELIC_ALPHA_RULES") == "1"


def number(value):
    """value as an alpha, or an error that names what is wrong with it."""
    try:
        alpha = float(value)
    except (TypeError, ValueError):
        alpha = -1.0
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("alpha is a number from 0 to 1, not %r" % (value,))
    return alpha


def frozen():
    return on() and os.environ.get("RELIC_FROZEN") == "1"


def require_writable():
    if os.environ.get("RELIC_FROZEN") == "1":
        # Import lazily so skill() can still be loaded independently.
        from .store import OrgError
        raise OrgError(FIXED)


def of(protocol):
    """Overrides change only the draw threshold. Never repair an incomplete book."""
    own = number(protocol["alpha"])
    whole_book = os.environ.get("RELIC_ALPHA", "").strip()
    return number(whole_book) if whole_book else own


def binds(protocol):
    return on() or protocol.get("strength") == "strong"


def hidden(listed):
    """Only the active rule and its identity travel to a test member, never learning notes or votes."""
    if frozen():
        return {k: v for k, v in listed.items() if k in (
            "id", "ref", "org", "org_name", "title", "status", "version", "author", "supersedes",
            "scope", "trigger", "guidance", "rules", "check")}
    return listed


def values(data):
    """Search the actual argument values separately, with no JSON keys or escaping."""
    if isinstance(data, dict):
        data = data.values()
    elif not isinstance(data, list):
        yield str(data).casefold()
        return
    for item in data:
        yield from values(item)


def retry_input(tool, data):
    if tool != "Bash":
        return data
    # Collapse horizontal spacing between words. Preserve quoted and escaped spaces and newlines.
    def spaces(command):
        return re.sub(r"""'(?:[^']*)'|"(?:\\.|[^"\\])*"|\\.|[ \t]+""",
                      lambda m: " " if m[0][0] in " \t" else m[0], command).strip(" \t")
    return spaces(data["command"]) if isinstance(data.get("command"), str) else ""


def input_record(data):
    full = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"input": full[:INPUT_KEPT], "input_truncated": len(full) > INPUT_KEPT,
            "input_sha256": hashlib.sha256(full.encode("utf-8")).hexdigest()}


def draw(*key):
    """A number in [0, 1) that depends on the key alone: the same violation made again gets the same answer, so that
    trying again does not get a blocked call through. Blocked when it is below alpha (never at 0, always at 1)."""
    text = json.dumps([os.environ.get("RELIC_ALPHA_SEED", "0")] + list(key), sort_keys=True, ensure_ascii=False, default=str)
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:13], 16) / 16.0 ** 13


def problem(a):
    """What a proposal lacks in this format ('' when nothing)."""
    if a.get("strength") not in ("strong", "weak"):
        return "Say strength (weak or strong). " + CHOICE
    if not all(isinstance(a.get(k), str) and a[k].strip() for k in ("title", "rationale", "guidance", "trigger")):
        return "Every protocol, weak or strong, needs its text: guidance (what to do) and trigger (when it applies)."
    if not isinstance(a.get("rules"), list) or not a["rules"]:
        return ("Every protocol, weak or strong, needs its check: rules, at least one (deny, require_before, "
                "require_review or check), which decides whether a tool call violates the protocol.")
    return ""


def wanted(rule):
    """What the check looked for, for the member whose call it stopped: the author's words may not say it."""
    if rule.get("effect") != "require_before":
        return ""
    before = rule.get("before") or {}
    what = "/".join(before.get("tools") or [])
    if before.get("input_contains"):
        what += " containing " + ", ".join(before["input_contains"])
    return " (The check looks for a successful %s in this task with no later successful edit.)" % what


# ---------------- what members read about the format ----------------
CHOICE = ("Every protocol has text, checks and a probability of blocking a violation (alpha). "
          "Checks run on every covered call and reply and record every violation. "
          "You choose the strength when proposing. A weak protocol starts at alpha 0 (record only) and a "
          "strong one at alpha 1 (block violations).")
FIXED = "The protocol book is fixed. Checks run on covered calls and replies. Violations are recorded and may block."
_LOCK = ("- **Locked protocols.** The person can lock an organization's protocols, and your context then says so. "
         "While they are locked, `protocol op=propose` and `op=vote` are refused there; this also covers its subgroups, "
         "and with inherit every organization below. Keep working by the protocols in effect, record their use, "
         "and keep lessons in reflections or documents. Only the person locks and unlocks: never run the lock "
         "script or work around a lock yourself.")
_TEAM_LOCK = ("- **Locked protocols.** When the person locks the protocols, your context says so. Proposals and votes "
              "are refused. Keep following the active protocols and recording their use. Keep lessons in reflections "
              "or documents.")
BASH_SUMMARY = (f"For Bash, summary keeps the first {BASH_SUMMARY_LIMIT:,} characters of the command, "
                "including whitespace, in both examples and live calls.")


def replace_once(text, old, new):
    """Apply to source text only, before inserting member names, messages or other variable data."""
    count = text.count(old)
    if count != 1:
        raise ValueError("Expected one occurrence of %r in Relic instructions, found %d" % (old, count))
    return text.replace(old, new, 1)


# Keep the original Markdown, including wrapped lines and examples. Only these passages change.
_FORMAT = ("  - For either strength, supply `{title, rationale, guidance, trigger, scope?, rules, strength}` and "
           "`evidence` or the `episode_id` of a closed episode you reflected on. " + CHOICE + "\n")
_GOVERNANCE = """- **Governance.** Before voting on a proposal with a check rule, read its code and examples
  (`protocol op=list protocol_id=P3`) and say in your vote what you checked. It takes effect by the organization's
  vote alone; the person does not approve it. When it takes effect (a revision too) it is copied to the person with
  `summary_for_person`, in the Relic App's Copies next to the bell."""
_TRIGGER = """Say
  in `trigger` when a protocol applies (for example "when reporting to the person"); narrow rules by tool and
  input."""

SKILL_LEARN = (
    ("weak (guidance) or strong (enforced) protocols", "protocols with text, checks and a blocking probability"),
    ("""  - **weak**: `{title, rationale, guidance, trigger, scope, evidence}`. Shared guidance; not enforced.
  - **strong**: `{title, rationale, episode_id, rules}`, proposed from a closed episode you reflected on. Rules are enforced on every member's tool calls by the hook:
""", _FORMAT),
    (_LOCK, _TEAM_LOCK),
    ("## Strong rules with a check program", "## Rules with a check program"),
    ("`deny` blocks the call; the member reads `reason`", "`deny` marks a violation. If blocked, the member reads `reason`"),
    ("`review` works like `require_review`: the member gets a review request",
     "`review` works like `require_review`: if blocked for review, the member gets a review request"),
    ("the member's latest 20 tool calls in this organization", "the member's latest 20 non-Relic tool calls in this task"),
    ("its latest edit here (or null); `now` / `now_ts`.",
     "its latest successful edit in this task (or null); `now` / `now_ts`.\n  " + BASH_SUMMARY),
    ("from the edits in `recent`", "from successful edits in `recent`"),
    ("""and changed code is never run). Under `allow` the member whose call ran
  unchecked is told after the call.""",
     "and changed code is never run). A failure with `deny` uses the same blocking probability. "
     "Check failures are recorded."),
    ("judges, when it blocks or sends a call for review.", "judges, when it returns `deny` or `review`."),
    ("""Allowed calls are only counted. A deny, a review and a failure are events of the organization;
  a failure is also announced in the group chat, once a day per protocol and kind of failure, and your status names a
  check program that failed lately.""",
     "The organization records compliance, violations, approvals and check errors separately."),
    (""" The person may retire it there at once, without a
  vote: it stops binding here and in the organizations below that inherit it, and your status lists it as retired by
  the person. Do not propose it again unchanged.""", ""),
    ("""When
  your reply breaks it, you are sent back once with the reason:""",
     "Each rewrite is checked. If blocked, you are sent back with the reason up to three times per turn:"),
    ("""- **Protocols the person issues.** The person can put a protocol into effect in any organization at once, with no
  vote: what the person asks for is final. Your status shows it as issued by the person; it binds the organizations
  below when it is inherited, and no organization can revise, override or retire it. Only the person retires it.
""", ""),
    ("""write to you, assign your tasks and issue
  protocols that take effect here directly; only an organization above can revise or retire such a protocol.""",
     "write to you and assign your tasks."),
    ("""  - `protocol {org, op: "propose", ...}` issues a protocol there: it takes effect directly, without a vote. Revise or
    retire it the same way (`supersedes`, `retire_target`).
""", ""),
    ("""- **inherit** (older name: `downward`): a protocol binds its own organization only. `protocol op=propose` with
  `inherit: true` makes the organizations below inherit it, at any depth; strong rules are enforced on their members'
  tool calls too. A member below records its use with `protocol op=use org=<the organization above>`.
- **Inheritance works like classes.** An organization below can override an inherited protocol for itself and the
  organizations below it (`supersedes: "<org id>/<P#>"`, the id `protocol op=list` shows) or stop it there
  (`retire_target: "<org id>/<P#>"`); both go through its own vote. A protocol issued from above stays as issued. Say
  in `trigger` when a protocol applies (for example "when reporting to the person"); narrow strong rules by tool and
  input.""", "- A protocol binds its own organization only. " + _TRIGGER),
    ("Write strong rules once", "Write rules once"),
    ("strong protocols are not enforced on its tool calls", "protocols do not check its tool calls"),
    ("each with its note for the person, which the person can retire.", "each with its note for the person."),
)

SKILL_FREEZE = (
    (", and turn recurring friction into organization-owned protocols with text, checks and a blocking probability",
     ", and follow the fixed protocol book"),
    ("The organization starts with no protocols; protocols come from friction the members actually ran into.", FIXED),
    (" The Stop hook reminds you once if a reflection is due.", ""),
    ("- When the same friction shows up again (in your work or in others' reflections), propose a protocol so the "
     "lesson belongs to the organization rather than to one carrier:\n" + _FORMAT,
     "- Read the active protocols with `protocol op=list`. The checks can include these effects:\n"),
    ("""- Others vote (`protocol op=vote`). A proposal activates at the threshold: leader plus one more member under `leader` governance, a majority under `peer`.
- Revise with `supersedes`, retire with `retire_target`; both go through the same vote. A protocol has one version
  in effect: when one revision or retirement of it passes, the other proposals naming it close without taking
  effect (`protocol op=list` says why); propose against what is in effect now if yours still applies.
""", ""),
    ("""When the friction depends on more than a tool name and some words in its input (who did what before, in which order,
how long ago), write the judgment as a small program. Use it only when `deny`, `require_review` or `require_before`
cannot carry the lesson.

""", ""),
    (""" Every
  example runs when you propose; if one does not come out as expected, nothing is proposed and the answer names it.""", ""),
    ("""the code that was proposed
  (its sha256 is recorded when you propose, and changed code is never run)""",
     "the code in the fixed book (changed code is never run)"),
    ("""- **`summary_for_person`** (on the protocol, needed with a check rule): a short note for the person, in the person's
  language (your context names it; for Chinese it must be in Chinese): what the protocol is for, what the program
  judges, when it returns `deny` or `review`.
""", ""),
    (" Fix a broken one with a revision (`supersedes`).", ""),
    (_GOVERNANCE + "\n", ""),
    (_TEAM_LOCK + "\n", ""),
    (" " + _TRIGGER, ""),
    ("episodes, votes, reviews and protocols", "episodes, reviews and protocols"),
    ("Write rules once with", "Rules use"),
    ("A rule proposed by a Claude Code member binds Codex members and the other way round.",
     "The same rules apply to Claude Code and Codex members."),
)


def skill(text, testing=None):
    """Transform the installed skill for OrgBench's Read tool. Never edit the installation."""
    if testing is None:
        if not on():
            return text
        testing = frozen()
    for old, new in SKILL_LEARN:
        text = replace_once(text, old, new)
    if testing:
        for old, new in SKILL_FREEZE:
            text = replace_once(text, old, new)
    return text


def tool_description(text):
    if not on():
        return text
    propose = ("op=propose {title, rationale, strength, guidance, trigger, scope?, rules: [rule], evidence or "
               "episode_id (closed, reflected)}. " + CHOICE)
    text = replace_once(text, "op=propose: weak {title, rationale, guidance, trigger, scope?, evidence} is "
                        "shared guidance; strong {title, rationale, episode_id (closed, reflected), rules: [rule]} "
                        "is enforced on tool calls by the hook.", propose)
    text = replace_once(text, "A strong protocol with a check rule", "A protocol with a check rule")
    text = replace_once(text, ", who can retire it at once.", ".")
    text = replace_once(text, ", unless inherit is true: then the organizations below inherit it, like a class, "
                        "and each can override one (supersedes=<org id>/<P#>) or stop it for itself and those below "
                        "(retire_target=<org id>/<P#>) by its own vote; one issued from above stays as issued.", ".")
    text = replace_once(text, "(P3, or <org id>/P3 from above)", "(P3)")
    if frozen():
        text = replace_once(text, propose, FIXED)
        text = replace_once(text, " Where the person has locked the protocols, propose and vote are refused "
                            "(use and list still work).", "")
        text = replace_once(text, " A protocol with a check rule (a judgment program of yours) also needs "
                            "summary_for_person; it takes effect by the organization's vote alone and is then copied "
                            "to the person. Revise with supersedes, retire with retire_target. A proposal becomes "
                            "active when the organization's approval threshold is reached; one version of a protocol "
                            "is in effect, so once one revision or retirement of it passes, the other proposals naming "
                            "it close.", "")
        text = replace_once(text, " Say in trigger when it applies (e.g. when reporting to the person). "
                            "op=vote {protocol_id, vote: approve|reject, reason}: before voting on a check rule, "
                            "read its code and examples and say what you checked.", "")
        text = replace_once(text, "that protocol in full: its rules' code and examples, its note for the person, votes.",
                            "that protocol's text, rules, code and examples.")
    return text


def rule_description(text):
    text = replace_once(text, "review: another member approves the exact action",
                        "review: if blocked for review, another member approves the exact action")
    text = replace_once(text, "the member's latest 20 tool calls here", "the member's latest 20 non-Relic tool calls in this task")
    text = replace_once(text, "its latest edit, or null", "its latest successful edit in this task, or null")
    text = replace_once(text, "so examples hold).", "so examples hold). " + BASH_SUMMARY)
    text = replace_once(text, "after it was proposed.", "after it was proposed. "
                        "A failure with deny uses the same blocking probability.")
    return replace_once(text, "a deny sends the member back once to write the reply again",
                        "a blocked reply is rewritten and checked again up to three times per turn")
