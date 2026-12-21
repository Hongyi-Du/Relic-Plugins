# 哥德巴赫联合攻关：快速上手

这个模板给你一个现成的研究团队：几个模型分工攻一道数学题，互相纠错，成果都有版本和来源，Lean 证明由 Relic 自己核验，额度到上限或到周重置边界就停。题目、模型、工作区和预算由你自己填，不带任何人的账户、会话或研究数据。

**最省事的用法：**把这个页面的链接发给你的 Claude Code、Codex 或 Antigravity，告诉它「照这个页面装好 Relic，先把离线示例和纠错案例跑一遍」。下面每一步都是命令行，agent 照着执行就行。离线部分不调用模型，不花额度。

## 你需要

- Relic 0.9.1 或更新。从[下载页](https://hongyidu.ai/relic/zh/plugins)或 [GitHub Releases](https://github.com/Hongyi-Du/Relic-Plugins/releases) 下载：
  - Windows：`Relic-Windows-<版本>-Setup.exe`（装到 `%LOCALAPPDATA%\Programs\Relic`），或者 `relic-native-windows-v<版本>.zip`（解压到任意文件夹）。
  - macOS（Apple silicon，预览版）：`relic-native-macos-v<版本>.zip`。命令在 `Relic.app/Contents/Resources/engine` 里运行。
- Python 3.11 或更新（安装包里不带）。
- 要核验 Lean：Lean 4（用 elan 装，https://lean-lang.org/install ）。离线示例只用 Lean 核心库，不需要 Mathlib。
- 真开攻才需要的：至少一个已登录的客户端，Claude Code（`claude`）、Codex 或 Antigravity（`agy`）均可。

离线跑示例不需要运行 `install.py`：解压或安装好之后，直接用安装目录里的 `scripts/relic_template.py`。`install.py` 是让你自己开的 Claude Code、Codex 会话也能加入组织用的。刚装完 Relic 的会话里还没有 Relic 的工具，要重开会话才有；下面的步骤全走命令行，用不着这些工具。

## 给 agent 的步骤：离线跑一遍（约 2 分钟，不调用模型）

在 Relic 安装目录里打开终端，下面的命令都在这里运行。

数据写在哪：Relic 的数据目录，默认是你主目录下的 `.relic`。这样导入的示例组织会出现在你的 Relic App 里，能在科研工作台里看。想和已有的 Relic 数据分开、试完整个删掉，就先在这个终端里把环境变量 `RELIC_HOME` 设成一个新的空文件夹（PowerShell：`$env:RELIC_HOME = "<完整路径>"`；bash：`export RELIC_HOME="<完整路径>"`），下面每条命令都在这个终端里跑，试完删掉那个文件夹即可；这样 Relic App 里看不到这个组织。文件路径一律写完整路径；Windows 上用带盘符的写法（盘符、冒号、斜杠），Git Bash 里那种以 `/盘符/` 开头的写法 Python 不认。

1. 把填好的离线答案复制到任意位置（比如你的工作文件夹），只改一处：把 `workspace` 填成你自己的一个文件夹的完整路径（不要放在 Relic 安装目录里，升级会删掉）。这个文件夹不用先建，导入时会建好，每个席位一个子目录。

   ```
   plugins/relic/templates/goldbach-campaign/examples/offline/answers.json
   ```

   这份答案里题目、原命题、Lean 目标（`target.lean` 的全文）、席位和预算（`{}`）都填好了。

2. 预览。它会列出要建的组织、席位、核验命令和依赖检查，什么都不写、不运行、不花钱。输出里不应该出现「还没填的」那一行。

   ```
   python -X utf8 scripts/relic_template.py preview goldbach-campaign --answers <answers.json 的完整路径>
   ```

3. 导入。这一步会新建一个组织，不碰已有的组织，不启动会话，不调用模型。记下输出里的组织 id（`org_` 开头），加 `--json` 时它在 `org_id` 字段里。

   ```
   python -X utf8 scripts/relic_template.py import goldbach-campaign --answers <answers.json 的完整路径>
   ```

4. 信任 `lean-core` 核验器。命令是 `lean {file}`，在工作区里运行，第 2 步预览的「核验命令」那几行就是它。先给人看命令；人同意了再加 `--yes`，不加的话它会等人输入 yes。

   ```
   python -X utf8 scripts/relic_template.py trust --org <组织 id> --verifier lean-core --yes
   ```

5. 跑离线示例：以负责人身份交六个 Lean 文件，逐个核验，再和预期对照。每个核验行都应该以 ✓ 结尾，命令的退出码是 0。最后「结果」一段里，被拒绝或判为改题的成果等级仍是「未核验」：等级只会被通过的核验抬高，它们的结论看各行 → 后面的核验记录（V1、V2……）。

   ```
   python -X utf8 scripts/relic_template.py replay goldbach-campaign/offline --org <组织 id> --wait
   ```

   | 文件 | 核验结论 |
   |---|---|
   | `Proof.lean` | 完整目标通过 |
   | `Lemma.lean` | 局部通过 |
   | `ProofSorry.lean` | 拒绝（含 sorry） |
   | `ProofAxiom.lean` | 拒绝（多余公理） |
   | `ProofChanged.lean` | 改题（题目改小了） |
   | `ProofRedefined.lean` | 改题（`isPrime` 的定义被改） |

6. 跑纠错案例：prover 交一条过宽的估计，skeptic 交 N = 3 的反例，reviewer 反驳原稿，prover 交修正稿，最后核验反例。

   ```
   python -X utf8 scripts/relic_template.py replay goldbach-campaign/case-n3 --org <组织 id> --wait
   ```

   结果应该是：原稿「被反驳」，反例「反例已核验」，修正稿「已提交、未核验」，修正稿修正原稿、引用反例。用 `research --org <组织 id> graph` 能看到这条链。

7. 出报告：已验证的成果、纠错链、失败与恢复、资源记录。

   ```
   python -X utf8 scripts/relic_template.py report --org <组织 id>
   ```

打开 Relic App，工具栏上的「科研工作台」（烧瓶按钮）里能看到同样的成果、核验、纠错链和报告（没设 `RELIC_HOME` 时）。离线示例故意交了几份同一道题的坏证明，报告的「重复工作」会把它们列在完整证明那一项下面，这是预期的。

## 在命令行里交成果、核验、审查

成员在会话里用的 `research op=...` 工具，在命令行里就是 `research` 子命令。`--as` 以哪个成员的身份做，不写就是你本人。参数写成 `key=value`，写成 JSON 的值（`[...]`、`{...}`、`true`、`false`）按 JSON 读，`files` 会换成完整路径。从命令行交的成果会记明来源是命令行。

```
python -X utf8 scripts/relic_template.py research --org <id> --as prover submit kind=claim title=... statement=... scope=... files=<完整路径>/A.lean
python -X utf8 scripts/relic_template.py research --org <id> verify ref=F3 verifier=lean-core --wait
python -X utf8 scripts/relic_template.py research --org <id> --as reviewer review ref=F3@1 verdict=refute counterexample=F5 body=...
python -X utf8 scripts/relic_template.py research --org <id> brief
python -X utf8 scripts/relic_template.py research --org <id> help
```

结果按 JSON 打出来；`brief`、`graph` 在 JSON 后面还跟一段给人看的文字。常用的还有 `list`、`read ref=F3`、`graph`、`checks`。

## 真开攻

1. 生成一张新表：

   ```
   python -X utf8 scripts/relic_template.py answers goldbach-campaign --out <完整路径>/answers.json
   ```

   每一项怎么填写在表里的 `_说明` 中：题目、原命题、Lean 目标（`.lean` 文件的全文，证明留空）、工作区、每个角色用哪个客户端和模型、预算（第一次填 `{}`）。然后同样预览、导入、信任。用 Mathlib 时填 `lean_project`（带 lakefile 的 Lean 工程），用 `lean` 核验器；只用核心库就用 `lean-core`。

2. 开工。「会话」席位（项目负责人、Lean 验证、研究记录）用 `python -X utf8 scripts/relic_template.py start --org <id>` 开会话，每个席位先跑一轮开场，看一眼组织，然后等任务。Windows 上这些会话开在 Claude 或 Codex 桌面应用里，标题是「组织名 · 成员名」，和你自己的会话列在一起；macOS 上开在命令行。Codex 会话一直用表里填的模型和强度；Claude 桌面版的会话只有第一轮用，之后用 Claude 里选的模型，要一直用那个模型，就在 Claude 里给这个会话选同一个。不要自己在终端里起成员会话（`claude -p`、`codex exec`、带 `RELIC_ORG` 的终端）：人在 Claude、Codex 应用里找不到它们。在 Relic App 里点成员卡片上的「新会话」也一样。「一次性调用」席位（正向推导、反例搜索、独立审查）有两种开法：负责人在会话里运行 `research op=run member=prover`，或者在工作台里点「运行一次」。命令行里是 `research --org <id> run member=prover once=true`。从这一步起会调用模型、用你的额度。

## 角色

| 角色 | 席位 | 默认方式 | 做什么 |
|---|---|---|---|
| 项目负责人 | lead | 会话 | 拆题、分派、开盲审轮次、决定采用、管预算和暂停 |
| 正向推导 | prover | 一次性调用 | 每次只推进一个引理 |
| 反例搜索 | skeptic | 一次性调用 | 专找最可能失效的估计，查边界和小数值 |
| 独立审查 | reviewer | 一次性调用 | 逐行核查别人的成果：通过、退回或反驳 |
| Lean 验证 | formalizer | 会话 | 写不含 sorry、不改题、不加公理的 Lean，交给核验器 |
| 研究记录 | recorder | 会话 | 整理关系图、纠错链和失败记录，出报告 |

模型少时，可以在表里写 `"same_as": "lead"`，把角色并到一个席位。预览会说明哪些审查因此不再独立，例如审查和推导落在同一个席位或同一个模型上。`replay` 碰到案例里的成员被并到别的席位时，用 `--seat skeptic=prover` 指定由谁做。

## 一个成果怎么走

- 交：`research op=submit kind=claim title=... statement=... scope=...`。`scope` 写清适用范围，例如「N ≥ 5」。走不通的路写成 `kind=failure`，别人就不会再走一遍。
- 审：`research op=review ref=F3@1 verdict=refute counterexample=F5 body=...`。反驳会把依赖它的成果都标成「需重审」，历史全部保留。只能审别人的成果。
- 修：自己的用 `research op=revise ref=F3 note=改了什么`，别人的用 `research op=submit revises=F3 ...`。
- 核验：`research op=verify ref=F3 verifier=lean-core`。Relic 记下原命题、版本、文件摘要、命令、返回码和公理。结论分为编译失败、拒绝（含 sorry 或多余公理）、改题、局部通过、完整目标通过、反例已核验。只有核验和负责人记录的外部确认能提高等级。
- 采用：`research op=adopt ref=F3@2 into=project`（负责人）。
- 新会话开工先读 `research op=brief`：哪些成立，哪些被否定及原因，还有哪些缺口，哪些在等你。

以上在命令行里都写成 `scripts/relic_template.py research --org <id> [--as 成员] <操作> key=value ...`。

## 离线示例和纠错案例的文件

`examples/offline/` 是一道小题：60 以内每个不小于 4 的偶数都是两个素数之和。

- `target.lean`：冻结的定义和目标定理，已经填进 `answers.json` 的 `statement_lean`。
- `Proof.lean`、`Lemma.lean`、`ProofSorry.lean`、`ProofAxiom.lean`、`ProofChanged.lean`、`ProofRedefined.lean`：见上面的表。
- `case.json`：`replay goldbach-campaign/offline` 按它执行，每一步写明谁做、做什么、预期结论。

`examples/case-n3/` 是一个脱敏的真实纠错过程：一条适用范围过宽的辅助估计，被 N = 3 的反例否定，再由修正稿回应。数学内容是公开的初等事实，不含任何团队的数据。`case.json` 是步骤，`N3.lean` 是反例的 Lean 核查。修正稿在独立核验之前一直是「已提交、未核验」。

## 预算和停止

- 第一次用，预算填 `{}`：不另设上限，按账户真实余量走，同一账户一次一个调用，到本周重置就停，不会进入新一周。
- 要限额时，按账户写本周开始时已用多少（baseline）和本项目最多再用多少百分点（allow），例如 `{"codex": {"baseline": 10, "allow": 20}}`。调用按真实余量和你的上限中更紧的那个调度。
- 重置时间（reset）可以不写：Relic 用这个项目第一次读到的本周重置时间，过了就停；新的一周要你重新设一次预算。
- 到重置就停、按余量调度，都要 Relic 读得到这个账户的用量：Codex 和 Antigravity 直接读；Claude 要你在表里写 `"reader": "oauth"`，表示同意 Relic 用本机 Claude Code 的登录去查用量（只读，只发给 Anthropic 的用量接口）。读不到用量时，设了上限的调用会等着，工作台写明原因；没设上限的照常调用，但不会在重置时自己停。
- 暂停：`research op=pause scope=project|member|account reason=...`，加 `stop_running=true` 会立即停掉正在跑的调用。你设的暂停只有你能解除。
- Relic App 的「全部停止」也会停下这里的调用。

## 报告

`research op=report` 或 `python -X utf8 scripts/relic_template.py report --org <id>` 会写出一份报告和一份原始数据。报告列出已验证且被采用的成果、纠错链、重复工作、失败与恢复、人的介入，以及含管理开销的资源记录。原始数据留给以后做等预算对比。

## 能保证和不能保证的

- 能保证：通过 Relic 的工具，揭示前别人读不到封存的答案；核验命令在你信任前不会运行；导入不花钱、不运行命令；导出不带账户、凭据、会话、研究成果和本机路径。
- 不能保证：成员直接读磁盘上别人的文件，或通过消息互相透露答案。模板给每个席位分了单独的子目录；要真正隔离，需要分开的系统账户或机器。
- 读不到某个账户的真实用量时，它的上限无法执行，相关调用会停下等，工作台写明原因，不会假装在限额内。

## 缺东西时

- 预览里 `client:claude-code ✗`：装 Claude Code 并登录一次（`claude`）。Codex 装 Codex 应用或命令行；Antigravity 装好后用 `agy login` 登录。离线示例不需要客户端。
- 预览里 `lean ✗`：用 elan 装 Lean 4（https://lean-lang.org/install ）。没装 Lean 时核验会等着，其他工作照常。
- 预览里 `lean_project ✗`：Lean 工程目录要有 lakefile（`lake new <名字> math`）或 lean-toolchain 文件。
- `replay` 某一行是「核验命令还没信任」：先做第 4 步，等待中的核验会自动开始，再用 `research --org <id> checks` 看结论。
