# 哥德巴赫联合攻关：快速上手

这个模板给你一个现成的研究团队：几个模型分工攻一道数学题，互相纠错，成果都有版本和来源，Lean 证明由 Relic 自己核验，额度到上限或到周重置边界就停。题目、模型、工作区和预算由你自己填，不带任何人的账户、会话或研究数据。

## 你需要

- Relic 0.9.0 或更新（装好插件和 Relic App）。
- 至少一个已登录的客户端：Claude Code（`claude`）、Codex 或 Antigravity（`agy`）。
- 要核验 Lean 时：Lean 4（用 elan 装）。用 Mathlib 时还要一个带 lakefile 的 Lean 工程。没有 Lean 也能导入和协作，只是核验会等着。

## 五步用起来

在 Relic 的安装目录里打开终端：

1. 看自带模板：

   ```
   python -X utf8 scripts/relic_template.py list
   ```

2. 生成要填的表，按说明填好（题目、原命题、Lean 目标、工作区、每个角色用哪个模型、预算）：

   ```
   python -X utf8 scripts/relic_template.py answers goldbach-campaign --out answers.json
   ```

   `examples/offline/answers.json` 是一份填好的离线示例，可以照着改。

3. 预览：会列出要建的组织、席位、协议、文档、起始任务、核验命令，检查本机有没有客户端和 Lean，指出还没填的项和哪些审查不再独立。预览什么都不写、不运行、不花钱。

   ```
   python -X utf8 scripts/relic_template.py preview goldbach-campaign --answers answers.json
   ```

4. 导入：新建一个组织（不碰你已有的任何组织，不接手别人的任务），准备好席位但不启动会话，不调用模型，不运行命令。

   ```
   python -X utf8 scripts/relic_template.py import goldbach-campaign --answers answers.json
   ```

5. 看过核验命令后再信任它（会先把命令给你看，输入 yes 才生效）：

   ```
   python -X utf8 scripts/relic_template.py trust --org <导入后给出的组织 id> --verifier lean-core
   ```

然后在 Relic App 里给「会话」席位（项目负责人、Lean 验证、研究记录）开会话；「一次性调用」席位（正向推导、反例搜索、独立审查）由负责人在会话里用 `research op=run member=prover` 启动，也可以在 Relic App 工具栏的「科研工作台」（烧瓶按钮）里点「运行一次」。工作台里能看到每个成员跑在哪、要的模型和实际回答的模型、调用状态、错误和恢复、成果、纠错链、盲审、核验和预算，也能在那里暂停、恢复、信任核验命令和写报告。

## 角色

| 角色 | 席位 | 默认方式 | 做什么 |
|---|---|---|---|
| 项目负责人 | lead | 会话 | 拆题、分派、开盲审轮次、决定采用、管预算和暂停 |
| 正向推导 | prover | 一次性调用 | 每次只推进一个引理 |
| 反例搜索 | skeptic | 一次性调用 | 专找最可能失效的估计，查边界和小数值 |
| 独立审查 | reviewer | 一次性调用 | 逐行核查别人的成果：通过、退回或反驳 |
| Lean 验证 | formalizer | 会话 | 写不含 sorry、不改题、不加公理的 Lean，交给核验器 |
| 研究记录 | recorder | 会话 | 整理关系图、纠错链和失败记录，出报告 |

模型少时可以把角色并到一个席位（表里写 `"same_as": "lead"`）。预览会说明哪些审查因此不再独立，例如审查和推导由同一个席位或同一个模型来做。

## 一个成果怎么走

- 交：`research op=submit kind=claim title=... statement=... scope=...`。`scope` 写清适用范围，例如「N ≥ 5」。走不通的路写成 `kind=failure`，别人就不会再走一遍。
- 审：`research op=review ref=F3@1 verdict=refute counterexample=F5 body=...`。反驳会把依赖它的成果都标成「需重审」，历史全部保留。
- 修：自己的用 `research op=revise ref=F3 note=改了什么`，别人的用 `research op=submit revises=F3 ...`。
- 核验：`research op=verify ref=F3 verifier=lean-core`。Relic 记下原命题、版本、文件摘要、命令、返回码和公理，结论分为编译失败、拒绝（含 sorry 或多余公理）、改题、局部通过、完整目标通过、反例已核验。只有核验和负责人记录的外部确认能提高等级。
- 采用：`research op=adopt ref=F3@2 into=project`（负责人）。
- 新会话开工先读 `research op=brief`：哪些成立、哪些被否定及原因、还有哪些缺口、哪些在等你。

## 离线示例（只用 Lean 核心库）

`examples/offline/` 是一道小题：60 以内每个不小于 4 的偶数都是两个素数之和。

- `target.lean`：冻结的定义和目标定理，填进表里的「Lean 目标」。
- `Proof.lean`：正确的证明，核验结论是「完整目标通过」，本机约 20 秒。
- `Lemma.lean`：只证了一部分，结论是「局部通过」。
- `ProofSorry.lean`、`ProofAxiom.lean`：能编译，但含 sorry 或多余公理，结论是「拒绝」。
- `ProofChanged.lean`、`ProofRedefined.lean`：能编译，但把题目改小了或改了 `isPrime` 的定义，结论是「改题」。

把这几个文件当成果交上去再核验，就能看到核验器怎么拒绝误报。

## 纠错案例

`examples/case-n3/case.json` 是一个脱敏的真实过程：一条适用范围过宽的辅助估计，被 N = 3 的反例否定，再由修正稿回应。数学内容是公开的初等事实，不含任何团队的数据。按顺序执行里面的四步，就能从修正稿一路追到反例和原稿。修正稿在独立核验之前一直是「已提交、未核验」。

## 预算和停止

- 表里每个账户写本周开始时已用多少（baseline）、本项目最多再用多少百分点（allow）、本周重置时间（reset）。调用按真实余量和你的上限中更紧的那个调度，到周重置边界就停，不会进入新一周。
- 预算填 `{}` 表示不另设上限：按真实额度走，到周重置就停，同一账户一次一个调用。
- 读不到用量时，设了上限的调用会等着，工作台写明原因。读 Claude 的用量要你在表里写 `"reader": "oauth"`，表示同意 Relic 用本机 Claude Code 的登录去查用量（只读，只发给 Anthropic 的用量接口）。
- 暂停：`research op=pause scope=project|member|account reason=...`，加 `stop_running=true` 会立即停掉正在跑的调用。你设的暂停只有你能解除。
- Relic App 的「全部停止」也会停下这里的调用。

## 报告

`research op=report` 或 `python -X utf8 scripts/relic_template.py report --org <id>` 会写出一份报告和一份原始数据。报告列出已验证且被采用的成果、纠错链、重复工作、失败与恢复、人的介入，以及含管理开销的资源记录。原始数据留给以后做等预算对比。

## 能保证和不能保证的

- 能保证：通过 Relic 的工具，揭示前别人读不到封存的答案；核验命令在你信任前不会运行；导入不花钱、不运行命令；导出不带账户、凭据、会话、研究成果和本机路径。
- 不能保证：成员直接读磁盘上别人的文件，或通过消息互相透露答案。模板给每个席位分了单独的子目录；要真正隔离，需要分开的系统账户或机器。
- 读不到某个账户的真实用量时，它的上限无法执行，相关调用会停下等，工作台写明原因，不会假装在限额内。

## 缺东西时

- 预览里 `client:claude-code ✗`：装 Claude Code 并登录一次（`claude`）。Codex 装 Codex 应用或命令行；Antigravity 装好后用 `agy login` 登录。
- 预览里 `lean ✗`：用 elan 装 Lean 4（https://lean-lang.org/install）。没装 Lean 时核验会等着，其他工作照常。
- 预览里 `lean_project ✗`：Lean 工程目录要有 lakefile（`lake new <名字> math`）或 lean-toolchain 文件。
