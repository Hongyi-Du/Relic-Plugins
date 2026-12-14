"""Relic organization templates from the command line: list, preview, import, export, copy, trust a verifier, report;
and the research tool itself, for an agent or a person working in a terminal (a session that has just installed Relic
does not have Relic's tools until it restarts).

  python -X utf8 relic_template.py list
  python -X utf8 relic_template.py answers goldbach-campaign --out answers.json      # a form to fill in
  python -X utf8 relic_template.py preview goldbach-campaign --answers answers.json   # nothing is written or run
  python -X utf8 relic_template.py import goldbach-campaign --answers answers.json
  python -X utf8 relic_template.py trust --org <id> --verifier lean-core --yes        # after reading the command
  python -X utf8 relic_template.py replay goldbach-campaign/offline --org <id> --wait # an example, step by step
  python -X utf8 relic_template.py research --org <id> --as prover submit kind=claim title=... statement=... files=A.lean
  python -X utf8 relic_template.py research --org <id> verify ref=F1 verifier=lean-core --wait
  python -X utf8 relic_template.py export --org <id> --out my-template                # an allow-list, nothing private
  python -X utf8 relic_template.py copy --org <id> --out copy-pkg --answers answers.json
  python -X utf8 relic_template.py report --org <id>
  python -X utf8 relic_template.py start --org <id>     # the session seats' sessions, in the desktop app by default

Import starts no session and no model call and runs no command. start does: each session seat's session runs one
introduction turn, in the Claude or Codex desktop app wherever Relic can start it there (Windows), so the person finds
it next to their own sessions; never start members as terminal sessions of your own. A template's verifier commands run only after you
trust them here (or in the Relic App); trusting shows you the command first. Run it in your own terminal: it acts as
you, the person. research and replay act as you too, or as the member named with --as (the result records that it
came from the command line). Their arguments are key=value; a value written as JSON ([...], {...}, true, false) is
read as JSON, and files are made absolute.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core import research, research_report, research_tool, research_verify, template  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store  # noqa: E402

VERDICTS = {"target": "完整目标通过", "partial": "局部通过", "rejected": "拒绝", "statement_changed": "改题",
            "failed": "编译失败", "counterexample": "反例已核验", "timeout": "超时", "untrusted": "核验命令未信任",
            "external": "外部确认", "error": "出错"}
STATES = {"submitted": "已提交", "accepted": "已通过审查", "returned": "已退回", "refuted": "被反驳",
          "superseded": "已被新版本取代", "withdrawn": "已撤回"}
LEVELS = {"none": "未核验", "counterexample": "反例已核验", "partial": "局部通过", "target": "完整目标通过",
          "external": "外部确认"}
# what the engine says in English, as the Chinese command line shows it
ZH_TEXT = {
    "found": "找到了", "not found": "没找到",
    "Install Claude Code (https://claude.com/claude-code) and sign in once: claude":
        "装 Claude Code（https://claude.com/claude-code）并登录一次：claude",
    "Install the Codex app or CLI (https://developers.openai.com/codex) and sign in":
        "装 Codex 应用或命令行（https://developers.openai.com/codex）并登录",
    "Install Antigravity and its command-line client (agy), then sign in: agy login":
        "装 Antigravity 和它的命令行（agy），再登录：agy login",
    "Install Lean 4 with elan (https://lean-lang.org/install), or name the folder of a toolchain you have; checks wait "
    "until Lean is there": "用 elan 装 Lean 4（https://lean-lang.org/install），或填你已有的工具链目录；装好之前核验会等着",
    "The Lean project folder needs a lakefile (lake new <name> math) or a lean-toolchain file":
        "Lean 工程目录要有 lakefile（lake new <名字> math）或 lean-toolchain 文件",
    "Choose a folder you can write to": "换一个你能写入的文件夹",
}
ZH_PATTERNS = [
    (r"^(\S+) and (\S+) are held by one seat \((\S+)\): (\S+) is not independent of (\S+)$",
     "{0} 和 {1} 由同一个席位（{2}）担任：{3} 的判断不独立于 {4}"),
    (r"^(\S+) and (\S+) run on the same model \((.+)\): their judgments are not independent$",
     "{0} 和 {1} 用同一个模型（{2}）：两者的判断不独立"),
    (r"^(.+) is kept as data and never opened by Relic$", "{0} 只当数据保存，Relic 不会打开它"),
    (r"^the workspace (.+) is inside Relic's own folder: an upgrade or uninstall removes it$",
     "工作区 {0} 在 Relic 自己的安装目录里，升级或卸载时会被删掉：换一个你自己的文件夹"),
    (r"^verifier (\S+) runs in the Lean project folder, which is not filled in: with core Lean only, use (\S+)$",
     "核验器 {0} 要在 Lean 工程目录里跑，表里没填：只用 Lean 核心库就用 {1}"),
]


def zh(text):
    if text in ZH_TEXT:
        return ZH_TEXT[text]
    for pattern, out in ZH_PATTERNS:
        m = re.match(pattern, text)
        if m:
            return out.format(*m.groups())
    return text


def resolve(ref):
    path = Path(ref)
    if path.exists():
        return path
    for t in template.bundled():
        if t["id"] == ref:
            return Path(t["path"])
    raise SystemExit("找不到模板 %s：给一个模板文件夹或 zip 的路径，或 Relic 自带模板的 id（list 列出）。" % ref)


def org_of(store, ref):
    return store.find_org(ref)


def show(value, as_json):
    if as_json:
        print(json.dumps(value, ensure_ascii=False, indent=1, default=str))


def cmd_list(store, a):
    rows = template.bundled()
    show(rows, a.json)
    if not a.json:
        for t in rows:
            name = t["name"].get("zh-CN") if isinstance(t["name"], dict) else t["name"]
            print("%s  v%s  %s\n    %s" % (t["id"], t["version"], name, t["path"]))


def cmd_answers(store, a):
    manifest, _ = template.load(resolve(a.template))
    example, notes = {}, {}
    for setup in manifest.get("setup") or []:
        example[setup["key"]] = setup.get("example", "")
        help_text = template._local(setup.get("help"), "zh-CN")
        if help_text:
            notes[setup["key"]] = ("（必填）" if setup.get("required") else "（可不填）") + help_text
    example["_说明"] = notes  # read by whoever fills the form; import ignores it
    Path(a.out).write_text(json.dumps(example, ensure_ascii=False, indent=1), encoding="utf-8")
    print("已写出要填的表：%s（按 _说明 填好后用 preview 看，再 import）" % a.out)


def _answers(path):
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def cmd_preview(store, a):
    p = template.preview(resolve(a.template), _answers(a.answers))
    show(p, a.json)
    if a.json:
        return
    print("模板：%s v%s（%s）" % (p["template"]["name"], p["template"]["version"], p["template"]["id"]))
    print("将新建组织：%s\n宗旨：%s" % (p["organization"]["name"], p["organization"]["purpose"][:300]))
    print("席位：")
    for s in p["seats"]:
        print("  - %s：%s（%s %s，%s）" % (s["member"], "、".join(s["roles"]), s["harness"], s["model"] or "默认模型",
                                        "一次性调用" if s["mode"] == "calls" else "会话"))
    print("协议：%s" % ("；".join(p["protocols"]) or "无"))
    print("文档：%s；起始任务：%s" % ("、".join(p["documents"]) or "无", len(p["tasks"])))
    for v in p["verifiers"]:
        print("核验命令（导入后不信任，不会运行）：%s：%s（目录 %s）" % (v["name"], " ".join(v["command"]),
                                                       v["cwd"] or "核验时的工作区"))
    print("依赖检查：")
    for d in p["dependencies"]:
        print("  %s %s：%s%s" % ("✓" if d["ok"] else "✗", d["what"], zh(d["detail"]),
                                ("；修复：" + zh(d["fix"])) if d["fix"] else ""))
    if p["missing"]:
        print("还没填的：%s" % "、".join(p["missing"]))
    for w in p["warnings"]:
        print("注意：%s" % zh(w))
    for problem in p["problems"]:
        print("不能导入：%s" % problem)
    print("花费：导入不启动会话、不调用模型、不运行命令。")


def cmd_import(store, a):
    result = template.import_template(store, resolve(a.template), _answers(a.answers), by=HUMAN,
                                      trust_verifiers=a.trust_verifiers)
    show(result, a.json)
    if not a.json:
        print("已新建组织：%s（%s），席位：%s" % (result["name"], result["org_id"],
                                           "、".join(s["member"] for s in result["seats"])))
        for w in result["warnings"]:
            print("注意：%s" % zh(w))
        print("下一步：看过核验命令后用 trust 信任它（加 --yes 不再追问）；用 replay 跑自带的例子，用 research 交成果、"
              "核验；「会话」席位用 start 开会话（Windows 上开在 Claude 或 Codex 桌面应用里），一次性调用席位用 research run。")


WHERE = {"gui": "桌面版", "cli": "命令行", "app": "Antigravity 应用"}


def cmd_start(store, a):
    """Start the session seats' sessions, as 新会话 in the App does: each runs one introduction turn and waits for its
    task. A Claude Code or Codex seat configured for the desktop app (the default where Relic can start it there)
    opens in the Claude or Codex desktop app, where the person finds it next to their own sessions."""
    from relic_core import runner
    org = org_of(store, a.org)
    started, skipped = [], []
    for member in a.member or list(org["members"]):
        seat = org["members"].get(member)
        config = (seat or {}).get("config") or {}
        if seat is None:
            raise OrgError("Unknown member %s" % member)
        if seat.get("ex_officio") or not config.get("harness") or config.get("surface") in ("chat", "acp"):
            skipped.append({"member": member, "why": "no session of its own to start here"})
        elif seat.get("carrier") and not a.new:
            skipped.append({"member": member, "why": "it has a session (--new starts another)"})
        else:
            runner.start_turn(org["id"], member, runner.introduction(org, member), new_session=True, open_after=True)
            started.append({"member": member, "harness": config["harness"], "surface": config.get("surface")})
    result = {"org_id": org["id"], "started": started, "skipped": skipped}
    show(result, a.json)
    if not a.json:
        for s in started:
            print("已开会话：%s（%s · %s），它先跑一轮开场（看一眼组织，然后等任务）。" % (
                s["member"], s["harness"], WHERE.get(s["surface"], s["surface"] or "")))
        for s in skipped:
            print("没开：%s（%s）" % (s["member"], "已有会话，加 --new 另开" if "has a session" in s["why"] else "这个席位不在这里开会话"))
        if any(s["surface"] == "gui" for s in started):
            print("桌面版的会话出现在 Claude 或 Codex 桌面应用的会话列表里，标题是「组织名 · 成员名」。")
        print("从这一步起会调用模型、用你的额度。")


def cmd_trust(store, a):
    org = org_of(store, a.org)
    proj = research.get_project(store, org["id"], a.project) or {}
    spec = (proj.get("verifiers") or {}).get(a.verifier)
    if not spec:
        raise SystemExit("项目 %s 没有核验器 %s。" % (a.project, a.verifier))
    print("核验器 %s 的命令：%s\n运行目录：%s\n超时：%s 秒" % (a.verifier, " ".join(spec["command"]), spec.get("cwd") or "-",
                                                     spec.get("timeout")))
    if not a.yes:
        try:
            reply = input("信任这条命令吗？输入 yes 确认：").strip().lower()
        except EOFError:
            reply = ""
        if reply != "yes":
            print("没有改动。看过命令、确认信任的话，加 --yes 再运行一次。")
            return
    result = research_verify.trust(store, org["id"], a.project, a.verifier, by=HUMAN, on=not a.off)
    show(result, a.json)
    if not a.json:
        print("已%s信任 %s；等待中的核验已开始 %d 个。" % ("取消" if a.off else "", a.verifier, result.get("checks_started", 0)))


def cmd_export(store, a):
    org = org_of(store, a.org)
    result = template.export(store, org["id"], a.out, documents=[d for d in (a.documents or "").split(",") if d],
                             template_id=a.id, version=a.version, scrub=a.scrub, name=a.name,
                             keep_purpose=a.keep_purpose)
    show(result, a.json)
    if not a.json:
        print("已导出：%s（%s v%s，摘要 %s）" % (result["path"], result["id"], result["version"], result["digest"][:12]))


def cmd_copy(store, a):
    org = org_of(store, a.org)
    result = template.copy(store, org["id"], _answers(a.answers), a.out)
    show(result, a.json)
    if not a.json:
        print("已复制为新组织 %s（%s）" % (result["imported"]["name"], result["imported"]["org_id"]))


def cmd_report(store, a):
    org = org_of(store, a.org)
    result = research_report.write(store, org, a.project)
    show(result, a.json)
    if not a.json:
        print("报告：%s\n导出数据：%s" % (result["report"], result["export"]))


# ---------------------------------------------------------------- the research tool from a terminal
def pairs(items, base=None):
    """key=value arguments as the research tool takes them: a value written as JSON ([...], {...}, true, false, null)
    is read as JSON, any other value is text; files are made absolute against base (default: here)."""
    out = {}
    for item in items or []:
        key, sep, raw = item.partition("=")
        if not sep or not key.strip():
            raise SystemExit("参数写成 key=value：%s" % item)
        value = raw
        if raw[:1] in "[{" or raw in ("true", "false", "null"):
            try:
                value = json.loads(raw)
            except ValueError:
                value = raw
        out[key.strip()] = value
    return absolute_files(out, base)


def absolute_files(args, base=None):
    """Files named relative to a folder (here, or a case file's folder) as full paths: Relic checks them later, from
    another folder."""
    if args.get("files") not in (None, "", []):
        files = args["files"] if isinstance(args["files"], list) else [args["files"]]
        root = Path(base) if base else Path.cwd()
        args["files"] = [os.path.abspath(root / Path(str(f)).expanduser()) for f in files]
    return args


def member_of(org, name):
    if not name or name in (HUMAN, "person"):
        return HUMAN
    if name in org["members"]:
        return name
    raise SystemExit("组织 %s 没有成员 %s。成员有：%s。并到别的席位的角色，用那个席位的名字。" % (
        org["id"], name, "、".join(sorted(org["members"]))))


def run_op(store, org, member, op, args):
    """One research op as a member (or the person); a result submitted from here says it came from the command line."""
    if op not in research_tool.OPS:
        raise SystemExit("research 的操作有：%s。" % "、".join(research_tool.OPS))
    if op in ("submit", "revise"):
        return getattr(research, op)(store, org, member, args, source={"via": "command line"})
    return research_tool.handle(store, org, member, op, args)


def wait_check(store, org_id, check_id, seconds):
    """The check once it has finished (or what it is when the time is up)."""
    end = time.time() + seconds
    while True:
        row = next((c for c in research_verify.checks(store, org_id, limit=500) if c["id"] == check_id), None)
        if not row or row["status"] in ("done", "error", "untrusted") or time.time() >= end:
            return row
        time.sleep(1.5)


def check_line(c):
    verdict = c.get("verdict") or c.get("status")
    unresolved = [u.get("what") for u in ((c.get("record") or {}).get("unresolved") or [])][:4]
    seconds = (c.get("record") or {}).get("seconds")
    return "%s：%s%s%s" % (c["id"], VERDICTS.get(verdict, verdict or "?"),
                          ("（" + "、".join(str(u) for u in unresolved) + "）") if unresolved else "",
                          "，%s 秒" % seconds if seconds is not None else "")


def cmd_research(store, a):
    org = org_of(store, a.org)
    if a.op == "help":
        print(research_tool.HELP)
        return
    member = member_of(org, a.member)
    result = run_op(store, org, member, a.op, pairs(a.args))
    if a.op == "verify" and a.wait and isinstance(result, dict) and result.get("status") == "queued":
        row = wait_check(store, org["id"], result["check"], a.wait_seconds)
        if row:
            result.update(status=row["status"], verdict=row["verdict"], level=row["level"],
                          verdict_zh=VERDICTS.get(row["verdict"] or "", row["verdict"]),
                          unresolved=[u.get("what") for u in (row["record"].get("unresolved") or [])][:8])
    text = result.pop("text", None) if isinstance(result, dict) else None
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    if text:
        print(text)


def find_case(ref):
    path = Path(ref)
    if path.is_file():
        return path
    if path.is_dir() and (path / "case.json").is_file():
        return path / "case.json"
    tid, _, example = ref.replace("\\", "/").partition("/")
    for t in template.bundled():
        if t["id"] == tid and example and (Path(t["path"]) / "examples" / example / "case.json").is_file():
            return Path(t["path"]) / "examples" / example / "case.json"
    raise SystemExit("找不到案例 %s：给 case.json 的路径，或写成 <模板 id>/<示例名>，例如 goldbach-campaign/offline、"
                     "goldbach-campaign/case-n3。" % ref)


def fill(value, refs):
    """A step's arguments with the results named earlier ({F_claim}) put in."""
    if isinstance(value, str):
        return re.sub(r"\{(\w+)\}", lambda m: refs.get(m.group(1), m.group(0)), value)
    if isinstance(value, list):
        return [fill(v, refs) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, refs) for k, v in value.items()}
    return value


def cmd_replay(store, a):
    """A case file's steps, in order, by the members it names: what a team did, done again in this organization."""
    case_path = find_case(a.case)
    case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    org = org_of(store, a.org)
    seats = dict(item.split("=", 1) for item in a.seat or [] if "=" in item)
    refs, checks, mismatches = {}, [], 0
    print("案例：%s" % template._local(case.get("title"), "zh-CN"))
    note = template._local(case.get("note"), "zh-CN")
    if note:
        print(note)
    for i, step in enumerate(case.get("steps") or [], 1):
        member = member_of(org, seats.get(step["member"], step["member"]))
        args = absolute_files(fill(dict(step.get("args") or {}), refs), case_path.parent)
        try:
            out = run_op(store, org, member, step["op"], args)
        except OrgError as error:
            print("%d. %s %s：没做成：%s" % (i, member, step["op"], error))
            mismatches += 1
            continue
        if step.get("as"):
            refs[step["as"]] = out.get("ref") or out.get("id") or ""
        line = "%d. %s %s" % (i, member, step["op"])
        if step["op"] in ("submit", "revise"):
            line += " → %s %s" % (out.get("ref"), step["args"].get("title") or "")
        elif step["op"] == "review":
            line += " %s：%s" % (args.get("ref"), args.get("verdict"))
        elif step["op"] == "verify":
            line += " %s（%s）" % (args.get("ref"), args.get("verifier") or "lean")
            if out.get("status") == "untrusted":
                line += "：核验命令还没信任。看过命令后运行 trust --org %s --verifier %s --yes，等待中的核验会自动开始。" % (
                    org["id"], args.get("verifier") or "lean")
            elif a.wait:
                row = wait_check(store, org["id"], out["check"], a.wait_seconds)
                if row:
                    line += " → " + check_line(row)
                    want = (step.get("expect") or {}).get("verdict")
                    if want:
                        ok = row["verdict"] == want
                        mismatches += not ok
                        line += "  %s 预期：%s" % ("✓" if ok else "✗", VERDICTS.get(want, want))
                    checks.append(row)
            else:
                line += " → 已排队 %s（加 --wait 等结论，或之后用 research checks 看）" % out.get("check")
        print(line)
    if refs:
        print("结果：")
        for name, ref in refs.items():
            if not ref:
                continue
            r = research.read(store, org, HUMAN, {"ref": ref})
            print("  %s = %s：%s，等级：%s" % (name, ref, STATES.get(r.get("state"), r.get("state")),
                                         LEVELS.get(r.get("level"), r.get("level"))))
    expect = case.get("expect") or {}
    if expect:
        print("案例说应当看到：")
        for name, text in expect.items():
            print("  %s（%s）：%s" % (name, refs.get(name, "?"), template._local(text, "zh-CN")))
    if mismatches:
        print("有 %d 处和预期不一致或没做成，见上面带 ✗ 或「没做成」的行。" % mismatches)
        return 1
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print the result as JSON")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", parents=[common])
    p = sub.add_parser("answers", parents=[common])
    p.add_argument("template")
    p.add_argument("--out", required=True)
    for name in ("preview", "import"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("template")
        p.add_argument("--answers")
        if name == "import":
            p.add_argument("--trust-verifiers", action="store_true",
                           help="trust the template's verifier commands now (you have read them in preview)")
    p = sub.add_parser("trust", parents=[common])
    p.add_argument("--org", required=True)
    p.add_argument("--project", default="main")
    p.add_argument("--verifier", required=True, help="lean-core for core Lean, lean for a Lake project (Mathlib)")
    p.add_argument("--off", action="store_true")
    p.add_argument("--yes", action="store_true", help="do not ask again (you have read the command)")
    p = sub.add_parser("research", parents=[common], help="one research op, as you or as a member (--as)")
    p.add_argument("--org", required=True)
    p.add_argument("--as", dest="member", help="act as this member (default: you, the person)")
    p.add_argument("--wait", action="store_true", help="verify: wait for the verdict")
    p.add_argument("--wait-seconds", type=int, default=900, help="how long --wait waits (default 900)")
    p.add_argument("op", help="help, brief, submit, review, verify, checks, read, list, graph, ... (research op=help)")
    p.add_argument("args", nargs="*", help="key=value ...")
    p = sub.add_parser("replay", parents=[common], help="run a case file's steps by the members it names")
    p.add_argument("case", help="a case.json, or <template id>/<example>, e.g. goldbach-campaign/offline")
    p.add_argument("--org", required=True)
    p.add_argument("--wait", action="store_true", help="wait for each check's verdict and compare it with the case")
    p.add_argument("--wait-seconds", type=int, default=900, help="how long to wait for one check (default 900)")
    p.add_argument("--seat", action="append", help="member=seat: a member of the case held by another seat here")
    p = sub.add_parser("export", parents=[common])
    p.add_argument("--org", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--documents", default="")
    p.add_argument("--id")
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--scrub", action="store_true")
    p.add_argument("--name", help="the template's display name")
    p.add_argument("--keep-purpose", action="store_true", help="carry the organization's purpose (it may name the problem)")
    p = sub.add_parser("copy", parents=[common])
    p.add_argument("--org", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--answers", required=True)
    p = sub.add_parser("report", parents=[common])
    p.add_argument("--org", required=True)
    p.add_argument("--project")
    p = sub.add_parser("start", parents=[common], help="start the session seats' sessions (desktop app by default)")
    p.add_argument("--org", required=True)
    p.add_argument("--member", action="append", help="only this seat (repeat for more; default: every session seat)")
    p.add_argument("--new", action="store_true", help="also seats that have a session: start a new one")
    a = parser.parse_args(argv)
    handler = {"list": cmd_list, "answers": cmd_answers, "preview": cmd_preview, "import": cmd_import,
               "trust": cmd_trust, "export": cmd_export, "copy": cmd_copy, "report": cmd_report,
               "research": cmd_research, "replay": cmd_replay, "start": cmd_start}[a.command]
    # list, answers and preview write nothing: not even an empty Relic data folder
    store = None if a.command in ("list", "answers", "preview") else Store()
    try:
        return handler(store, a) or 0
    except OrgError as error:
        print("Relic: %s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
