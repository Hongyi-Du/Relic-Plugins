"""Relic organization templates from the command line: list, preview, import, export, copy, trust a verifier, report.

  python -X utf8 relic_template.py list
  python -X utf8 relic_template.py answers goldbach-campaign --out answers.json      # a form to fill in
  python -X utf8 relic_template.py preview goldbach-campaign --answers answers.json   # nothing is written or run
  python -X utf8 relic_template.py import goldbach-campaign --answers answers.json
  python -X utf8 relic_template.py trust --org <id> --verifier lean                   # you read the command first
  python -X utf8 relic_template.py export --org <id> --out my-template                # an allow-list, nothing private
  python -X utf8 relic_template.py copy --org <id> --out copy-pkg --answers answers.json
  python -X utf8 relic_template.py report --org <id>

Import starts no session and no model call and runs no command. A template's verifier commands run only after you
trust them here (or in the Relic App); trusting shows you the command first. Run it in your own terminal: it acts as
you, the person.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relic_core import research, research_report, research_verify, template  # noqa: E402
from relic_core.store import HUMAN, OrgError, Store  # noqa: E402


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
        print(json.dumps(value, ensure_ascii=False, indent=1))


def cmd_list(store, a):
    rows = template.bundled()
    show(rows, a.json)
    if not a.json:
        for t in rows:
            name = t["name"].get("zh-CN") if isinstance(t["name"], dict) else t["name"]
            print("%s  v%s  %s\n    %s" % (t["id"], t["version"], name, t["path"]))


def cmd_answers(store, a):
    manifest, _ = template.load(resolve(a.template))
    example = {}
    for setup in manifest.get("setup") or []:
        example[setup["key"]] = setup.get("example", "")
    Path(a.out).write_text(json.dumps(example, ensure_ascii=False, indent=1), encoding="utf-8")
    print("已写出要填的表：%s（按模板的说明填好后用 preview 看，再 import）" % a.out)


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
        print("核验命令（导入后不信任，不会运行）：%s：%s（目录 %s）" % (v["name"], " ".join(v["command"]), v["cwd"] or "-"))
    print("依赖检查：")
    for d in p["dependencies"]:
        print("  %s %s：%s%s" % ("✓" if d["ok"] else "✗", d["what"], d["detail"], ("；修复：" + d["fix"]) if d["fix"] else ""))
    if p["missing"]:
        print("还没填的：%s" % "、".join(p["missing"]))
    for w in p["warnings"]:
        print("注意：%s" % w)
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
            print("注意：%s" % w)
        print("下一步：在 Relic App 里启动成员的会话，或用 research op=run 跑一次性调用席位；核验命令看过后用 trust 信任。")


def cmd_trust(store, a):
    org = org_of(store, a.org)
    proj = research.get_project(store, org["id"], a.project) or {}
    spec = (proj.get("verifiers") or {}).get(a.verifier)
    if not spec:
        raise SystemExit("项目 %s 没有核验器 %s。" % (a.project, a.verifier))
    print("核验器 %s 的命令：%s\n运行目录：%s\n超时：%s 秒" % (a.verifier, " ".join(spec["command"]), spec.get("cwd") or "-",
                                                     spec.get("timeout")))
    if not a.yes:
        reply = input("信任这条命令吗？输入 yes 确认：").strip().lower()
        if reply != "yes":
            print("没有改动。")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("answers")
    p.add_argument("template")
    p.add_argument("--out", required=True)
    for name in ("preview", "import"):
        p = sub.add_parser(name)
        p.add_argument("template")
        p.add_argument("--answers")
        if name == "import":
            p.add_argument("--trust-verifiers", action="store_true",
                           help="trust the template's verifier commands now (you have read them in preview)")
    p = sub.add_parser("trust")
    p.add_argument("--org", required=True)
    p.add_argument("--project", default="main")
    p.add_argument("--verifier", required=True)
    p.add_argument("--off", action="store_true")
    p.add_argument("--yes", action="store_true", help="do not ask again (you have read the command)")
    p = sub.add_parser("export")
    p.add_argument("--org", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--documents", default="")
    p.add_argument("--id")
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--scrub", action="store_true")
    p.add_argument("--name", help="the template's display name")
    p.add_argument("--keep-purpose", action="store_true", help="carry the organization's purpose (it may name the problem)")
    p = sub.add_parser("copy")
    p.add_argument("--org", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--answers", required=True)
    p = sub.add_parser("report")
    p.add_argument("--org", required=True)
    p.add_argument("--project")
    a = parser.parse_args(argv)
    for name in ("json",):
        setattr(a, name, getattr(a, name, False))
    handler = {"list": cmd_list, "answers": cmd_answers, "preview": cmd_preview, "import": cmd_import,
               "trust": cmd_trust, "export": cmd_export, "copy": cmd_copy, "report": cmd_report}[a.command]
    # list, answers and preview write nothing: not even an empty Relic data folder
    store = None if a.command in ("list", "answers", "preview") else Store()
    try:
        handler(store, a)
    except OrgError as error:
        print("Relic: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
