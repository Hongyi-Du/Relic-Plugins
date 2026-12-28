# Changelog / 更新记录

## Unreleased

- **A member woken through another member's session no longer loses the wake-up.** When a member's session is not
  running, Relic has another member's session start it with a short message and delivers the wake-up after that. The
  Claude desktop app gives a started session that message some seconds after its process is up. Relic took the quiet
  before it for the end of the start turn and sent the wake-up first; the short message, which said to end the turn,
  came in the middle of the wake-up's turn and ended it. Relic now waits until the start turn has run (a minute at most
  when none comes), and the short message ends only a turn that it started itself.
  - **借别的成员会话叫醒成员时，叫醒不再白送。** 成员的会话没在运行时，Relic 请另一个成员的会话用一条短消息把它拉起来，
    然后再送叫醒。Claude 桌面版要在会话进程起来十几秒后，才把这条短消息交给它；Relic 把这段空闲当成启动那一轮已经结束，
    先送了叫醒。短消息随后在叫醒那一轮的中途才到，它说「结束这一轮」，那一轮就这样结束了。现在 Relic 等启动那一轮真的跑
    完再送（一分钟都没有动静就直接送），短消息也只结束它自己开始的那一轮。
- **A reply to a wake-up in the desktop app reaches its waker also when a background job ends during the turn.** The
  notice that such a job, a session the member started, or its pull request's checks send into the session was taken
  for the person's own prompt, and the reply that ended the turn was not passed on. Such a notice is now part of the
  turn it comes into.
  - **桌面版成员处理叫醒时，回合中途有后台任务结束，回复照样送到叫醒它的人。** 后台任务结束、它开的会话交回报告、它的 PR
    检查有结果时，会话里会进来一条通知。以前这条通知被当成人自己打的字，这一轮最后的回复就不转给叫醒它的人了。现在这类通知算作
    它所在那一轮的一部分。
- **Chats open faster.** The App builds the rows of a list in rounds, and every round waited for the next frame to be
  drawn. The rounds in between now run whenever the window has nothing else to do; clicks and keys still go first. In the
  same test on the same slow machines a chat opens in 11% less time, and the largest group chat, with 5,485 messages, in
  0.6 s instead of 0.7 s.
  - **打开聊天更快。** App 分几轮画列表里的行，以前每一轮都要等下一帧画完。现在窗口一有空就接着画下一轮，点击和键盘仍然优先。同样的
    测试、同样的慢机器上，打开一个聊天少用 11% 的时间；最大的群聊有 5485 条消息，从 0.7 秒降到 0.6 秒。
- **Reading back in a long chat no longer makes the window pause.** For every page of older messages, and for every
  refresh meanwhile, the App copied all messages it had already loaded and read them again. On the way back to the start
  of a chat with 5,935 messages that took 1.2 GB of temporary memory, and clearing it away stopped the window, on a slow
  machine for up to 0.4 s. The App now keeps the messages it has, and the whole way takes 0.1 GB.
  - **在长群聊里往上翻，窗口不再一顿一顿。** 以前每翻出一页旧消息，或者翻的过程中每刷新一次，App 都把已经加载的消息全部复制一遍、
    重新读一遍。5935 条的群聊翻到最开头，要用掉 1.2 GB 临时内存；清理这些内存时窗口会停住，慢机器上最长 0.4 秒。现在已加载的消息
    原样留着用，翻到头一共只用 0.1 GB。
- **The message you are reading stays put when older ones load above it.** The App noted its place when it asked for the
  older messages, while the rows above still had an estimated height, and put it back there after they had been drawn. In
  4 of 220 pages that moved the text, once by 12 pixels and once out of view. It now notes the place right before the
  older messages go in; in 237 pages nothing moved.
  - **往上翻出更早的消息时，正在读的那条不再跳动。** 以前 App 在请求旧消息时就记下它的位置，那时上面的行还是估出来的高度；等行画好
    了，又按旧位置放回去。220 页里有 4 页动了，一次偏 12 像素，一次整条跑出视野。现在改成旧消息插进来的前一刻才记，237 页一次没动。
- **A message that arrives while you scroll no longer takes the scroll back.** With every redraw of a chat the App put the
  message being read back in its place, also when nothing had moved it. A scroll that had just begun was undone that way: a
  jump to the top of a chat could end where it had started. The App now does so only when that message, or something above
  it, has changed.
  - **翻聊天时恰好来了新消息，不再被拉回去。** 以前每次重画聊天，App 都把正在读的那条放回原位，哪怕它根本没动过。刚开始的滚动
    就这样被撤销：往聊天开头跳，可能又回到原来的地方。现在只有这一条或它上面的内容变了，才会放回去。
- **A fast turn of the wheel moves a chat as far as it should.** A message drawn for the first time turns out higher or
  lower than the room kept for it, and the App moves the view along so that the text stays where it is. While the wheel was
  still turning, each of these moves also went back to where the first one had been. In a chat with many short messages in
  a row, thirty fast notches up moved the text by next to nothing. Such messages now get the room they need from the start,
  so turning slowly no longer makes the text jump either. A long message above no longer throws the chat back by several
  hundred pixels when its text is drawn.
  - **转滚轮往上翻，转多少就走多少。** 消息第一次画出来时，高度和预留的不一样，App 会把视图跟着挪一下，让文字不动。以前滚轮还在转的
    时候，每挪一次都会退回第一次挪到的地方：连着很多条短消息的聊天里，快速往上转三十格，文字几乎不动。现在这类消息一开始就按实际高度
    留位置，慢慢转也不再一跳一跳。翻到很长的消息时，聊天也不会再往回跳几百像素。
- **The right panel always shows the organization that is open.** Someone who opened an organization and at once clicked
  one of its members kept the panel of the organization before, or an empty one, until something in the new organization
  changed. The panel is drawn after the chat, and the second click dropped that drawing for good. It is now drawn once the
  member's chat is there. A new name, count or preview that arrived in the moment of a click is no longer missed either.
  - **右侧面板总是显示当前打开的组织。** 以前打开一个组织后马上点它的成员，右边会一直停在上一个组织，或者一直空着，等新组织里有变化
    才更新。原因是面板要等聊天画完才画，第二下点击把这次绘制丢掉了。现在等成员的聊天出来后会补画。恰好在点击那一刻到达的新名字、
    计数和消息预览，也不再漏掉。
- **The monitor opens without a pause.** Its rows, boxes and charts were built in rounds, but all rounds met in one
  frame, which took 0.29 s on a slow machine. It now fills a few rows in each frame and keeps its height meanwhile. The
  research panel does the same. The organization chart draws its cards once when it opens, not again for every size it is
  told.
  - **打开「运行监控」不再卡一下。** 列表、下拉框和图表以前虽然分几轮建，却都挤在同一帧里排版，慢机器上这一帧要 0.29 秒。现在每一帧
    只填几行，填的时候窗口高度不变。科研面板也改成这样。组织架构图打开时只画一次卡片，不再每收到一次尺寸就重画一遍。
- **What you close leaves the memory.** The App kept every settings screen, every overview, every form that was saved and
  the first research panel, with every row in it, until it was closed itself. The more of them had been open, the longer
  each cleaning of its memory took.
  - **关掉的界面就释放内存。** 以前每次打开的设置和总览、每张保存过的表单，还有第一次打开的科研面板（连同里面每一行），关掉后
    仍留在内存里，直到退出 App。开过的越多，每次清理内存越久。
- **The first clicks after a restart of the computer no longer wait for the disk.** Windows loads the code for the mouse
  wheel, for menus and for typing when each is first used, and .NET reads the time zones when it first shows a date. The
  window stood still meanwhile: on a slow disk up to 1.4 s in the first turn of the wheel, and once 2.3 s in the first
  menu. The App now has all of it read in the background while it starts.
  - **电脑重启后头几下操作不再等硬盘。** 滚轮、菜单和输入要用的代码，Windows 都是第一次用到时才去读；时区数据是第一次显示日期时才
    读。读的时候窗口停着不动：在慢硬盘上，第一次滚动滚轮最长停 1.4 秒，有一次第一次打开菜单停了 2.3 秒。现在 App 启动时就在后台把
    这些都读好。
- **Chinese names, headings and buttons are drawn in the right face, and no longer hold the window up.** Windows took
  Chinese text of medium weight from the light face of Microsoft YaHei and thickened it: thinner and set wider than in
  the design. Nothing had loaded that face, so the first time a character appeared the window waited for the disk; on a
  slow disk opening the About page for the first time stopped it for up to 0.9 s. Such text now comes from the bold
  face, which is loaded while the App starts.
  - **中文的名字、标题和按钮用对了字体，也不再因此卡住窗口。** 以前中等粗细的中文，Windows 是拿微软雅黑细体描粗来画的，比设计稿细，
    字距也更宽。这个细体没有预先加载，每个字第一次出现时，窗口都要等硬盘：在慢硬盘上，第一次打开「关于」页最长停 0.9 秒。现在改用
    App 启动时就加载好的粗体。
- **A long group chat shows all of its notices.** Scrolling back through a chat of more than 200 messages skipped the
  notices that fell between two pages, and never showed the first ones: who founded the organization and who joined it.
  - **长的群聊不再漏掉通知。** 群聊超过 200 条、往上翻旧消息时，夹在两页之间的通知以前不显示，最早那些（谁创建了组织、谁加入）也
    一直看不到。现在每条都在。
- **Relic stays quick as its history grows.** The store kept every message, event and tool call without an index, so each
  look at one organization went through all of them, and the App did so once a second only to see whether anything had
  changed. They are looked up now. With 100,000 tool calls and 56,000 events, about two months of work, opening a small
  organization reads its overview in 37 ms instead of 115 ms and its chat in 24 ms instead of 98 ms, the look for changes
  takes 3 ms instead of 120 ms, and what a rule looks up before a tool call 3 ms instead of 40 ms. The indexes are built
  once, in about half a second, the first time this version opens the store.
  - **历史记录多了也不变慢。** 以前消息、事件和工具调用都没有索引，每看一次某个组织都要把全部记录过一遍；App 还每秒这样过一遍，只为
    看有没有变化。现在直接查到要的那几条。按 10 万次工具调用、5.6 万条事件（约两个月的量）算：打开一个小组织，概况从 115 毫秒降到
    37 毫秒，群聊从 98 毫秒降到 24 毫秒；每秒那次检查从 120 毫秒降到 3 毫秒；工具调用前规则要查的记录从 40 毫秒降到 3 毫秒。索引在
    新版第一次打开数据时建一次，约半秒。
- **Large organizations open faster.** To show one page of a chat, Relic read the whole text of the last 5,000
  messages, and an organization's overview went through every read mark it has. It now reads the text only of the
  messages it shows and counts read marks together. In an organization with 42 members and 6,500 messages, the overview
  is ready in about 0.12 s instead of 0.56 s, and its group chat in 54 ms instead of 71 ms.
  - **大组织打开更快。** 以前显示一页聊天，要把最近 5000 条消息的正文全部读出来；取组织概况时，还要把每条已读记录都过一遍。
    现在只读要显示的那几条的正文，已读记录合在一起数。42 个成员、6500 条消息的组织，概况从 0.56 秒降到约 0.12 秒，群聊从 71
    毫秒降到 54 毫秒。
- **A small screen in the computer no longer passes for a person.** A full-screen window in front counts as somebody at
  the computer, as with a film or a game. The little screen on a graphics card, a cooler or a case is always filled by its
  own program, though. While that window was in front, Relic took you for being there however long you had been away, and
  members waited for you instead of going on. A full-screen window on a second screen with fewer than 900 pixels on its
  short side no longer counts. The main screen, a normal second screen and the games Relic knows count as before.
  - **机箱里的小屏不再被当成有人在。** 前台是全屏窗口时，Relic 认为你在电脑前，比如在看片、玩游戏。但是显卡、散热器或机箱上的小屏，
    一直被它自己的程序占满。那个窗口在前台时，不管你离开多久，Relic 都认为你还在，成员就一直等你，不会自己接着干。现在，副屏短边
    不到 900 像素时，上面的全屏窗口不再算数；主屏、正常大小的副屏，还有 Relic 认识的游戏，都和以前一样。
- **Relic tells you when a desktop member waits for you.** When a member's session in the Claude desktop app stopped on
  an approval or a question, Relic took it for one that could take a prompt, wrote the next wake-up in behind the prompt
  and told nobody. Now it counts as busy: messages to it are queued, and once it has waited a minute you get one message
  saying which session, since when and for what. For a Codex chat you got that message only when a later wake-up found it
  waiting; a turn Relic had started itself could wait for up to six hours without a word. Now you hear of that one too.
  - **桌面版成员等你处理时，Relic 会告诉你。** 成员在 Claude 桌面版里的会话停在等你批准或等你回答时，Relic 以前当它能收消息，把下一次
    叫醒塞到弹窗后面，也不告诉任何人。现在这样的会话算作在忙：发给它的消息先排队；等满一分钟，你会收到一条消息，说明是哪个会话、
    从什么时候起、在等什么。Codex 聊天以前只有后来的叫醒碰上它在等，你才会收到这条消息；Relic 自己开的回合停住了，最长六小时都没人
    告诉你，现在也会告诉你。
- **A sleeping Desktop member no longer waits for one busy session.** When a Claude Desktop seat's session is not running,
  a member's live Desktop session starts it, by preference the secretary-general's. While that one was in a turn, Relic
  waited for it however long the turn took, even with other members' sessions idle: on 2026-12-20 a member stayed asleep
  for 40 minutes that way. Now, five minutes after the message was written, any other member's idle session does it.
  - **没在运行的桌面版成员，不再只等一个忙着的会话。** Claude 桌面版席位的会话没在运行时，要请一个在运行的成员桌面会话把它拉起来，
    优先用秘书长的。以前秘书长的会话在忙，Relic 就一直等它，哪怕别的成员会话闲着：12-20 有个成员因此 40 分钟没醒。现在消息发出
    满五分钟还没等到，就改请其他闲着的成员会话来拉。
- **A seat's Desktop session titled otherwise can be started again.** When a Claude Desktop seat's session is not
  running, a member's live Desktop session starts it, and it was asked to find it by the title
  `<organization> · <member>`. A session that kept another title (one started for a task and seated afterwards) was
  never found, so the seat could not be woken until someone opened it. Relic now keeps the app's own id of each seat's
  Desktop session from the turns it runs, and the relay names that id first and the title only when no session has it.
  - **标题不一样的桌面会话也能重新拉起来。** Claude 桌面版席位的会话没在运行时，Relic 请一个在运行的成员桌面会话把它拉起来，
    以前只让它按「组织名 · 成员名」这个标题找。会话保留着别的标题时（比如先为某个任务开的会话，后来才坐上席位），就永远找不到，
    得等人自己打开它才能叫醒。现在会话每跑一轮，Relic 就记下桌面应用给它的编号；代为拉起时先按编号找，没有这个编号的会话才按标题找。
- **Rules on `Bash` cover PowerShell too.** Claude Code on Windows also runs commands with its `PowerShell` tool, and a
  strong rule on `Bash` (a disk gate, "run the tests before you commit") did not see them. PowerShell counts as `Bash`
  now, and its runs count where a rule asks for a command first. A rule written with a harness's own name for its shell
  or patch tool (`PowerShell`, `exec_command`, `apply_patch`) holds for every member, as `Bash` and `Edit` do.
  - **`Bash` 规则也管 PowerShell。** Windows 上的 Claude Code 还会用 `PowerShell` 工具跑命令，写给 `Bash` 的强规则（比如磁盘
    门禁、「提交前先跑测试」）以前看不到这些命令。现在 PowerShell 算作 `Bash`，规则要求「先跑某条命令」时，用 PowerShell 跑的
    也算。规则里直接写各家自己的工具名（`PowerShell`、`exec_command`、`apply_patch`）也一样管所有成员，和写 `Bash`、`Edit` 一样。
- **The organization chart fits one screen, or grows downwards.** It used to be one long strip (each organization
  without children took a column), shown at about 45% for 16 organizations. Now organizations below a depth hang their
  children in a column under them, top-level trees wrap into rows, and the App picks the layout that fits the window
  best; when nothing fits at 75%, the chart starts at the top and continues downwards. Cards are narrower and taller
  (176 × 124). Scroll moves the chart; Ctrl+scroll (Cmd+scroll on a Mac) or a pinch zooms.
  - **组织架构图尽量一屏放下，放不下就往下长。** 以前是一条长横条（每个没有下级的组织占一列），16 个组织只能缩到约 45%。现在
    较深一层的组织把下级竖着挂在自己下面，顶层的树会换行，App 按窗口挑最合适的排法；75% 也放不下时，从顶上开始往下排。卡片更窄
    更高（176 × 124）。滚动是移动，Ctrl+滚动（Mac 上 Cmd+滚动）或双指缩放。
- **New members start in the desktop app.** On Windows, a new member that runs in Claude Code or Codex (**Command line
  or desktop** in Add member, or a template's session seat) opens in the Claude or Codex desktop app when it is
  installed, so you find it there instead of in a terminal. Members that run in the Relic App, and existing seats, stay
  as they are. Agents are told to bring members up in the desktop app too. Opening a Claude desktop seat's session
  works again (it failed with `claude --desktop`), and new Codex desktop chats open in the Codex app.
  - **新成员默认开在桌面版。** Windows 上装了 Claude 或 Codex 桌面版时，在 Claude Code、Codex 里运行的新成员（「添加成员」里的
    「命令行或桌面版」，或模板的「会话」席位）默认在桌面版里打开，不再开在终端里找不到。「在 App 里运行」的成员和已有席位不变。
    给 agent 的说明也改成在桌面版里拉起成员。Claude 桌面版席位的「打开会话」恢复可用（以前 `claude --desktop` 会失败），新的
    Codex 桌面版对话会在 Codex 里打开。
- **A desktop member is offered only the settings that hold.** The Claude or Codex app runs a desktop member's turns
  with its own settings, so a seat set to `workspace-write` could run with full access in the Codex app. Add member and
  Edit setup no longer offer a desktop member permission and environment variables (nor, in Claude, a model and
  effort); a line in their place says whose settings it follows. A new member given a permission or environment
  variables runs on the command line, where every turn uses them, and the answer says so; asking for either together
  with the desktop app is refused with the reason. An edit keeps every setting it does not name. A desktop member's
  card shows the model the app really used, and none until that is known, not the one stored on the seat.
  - **桌面版成员只给出真正起作用的设置。** 桌面版成员的回合由 Claude 或 Codex 应用按自己的设置跑，所以席位上写着
    `workspace-write`，在 Codex 应用里跑的却可能是完全访问。现在「添加成员」和「改配置」选桌面版时不再给出权限和环境变量
    （Claude 连模型和推理强度也不给），原位置写明它按哪里的设置走。给了权限或环境变量的新成员开在命令行，那里每一轮都用这些
    设置，返回结果里会写明原因；要了这两项又指定桌面版的会被拒绝，并说明原因。改配置时没提到的设置都原样保留。桌面版成员名片
    上的模型，改成应用实际用的那个（还不知道就不显示），不再是席位里存的那个。
- **Four protocol bugs fixed.**
  - **A failing hook no longer lets covered calls through.** When Relic's own hook failed, the call ran with one
    notice, so the protocols in effect silently stopped binding. Now a call a strong protocol covers is refused once
    with the error, and the same call made again within 10 minutes runs: the work is never blocked for good. A reply
    a rule on `Reply` judges is sent back once. Each failure is an event, announced in the group chat once a day and
    logged in `<RELIC_HOME>/logs/hook-errors.log`. When a check program fails under `on_error: allow`, the member is
    now told after the call that it ran unchecked.
  - **Rules on Relic's own tools are refused.** Relic never runs a rule on its own tools, so such a rule looked
    complete and never stopped a call. Proposing one is refused now, and so is a `require_before` only Relic's own
    calls could meet (they are not counted) and a check example that calls them. Rules already in effect that name
    them are marked "never enforced" in members' context. The `research` tool counts as one of Relic's own tools too:
    the hook names its caller, and rules no longer cover it.
  - **A long list of protocols no longer pushes out the rest of the context.** Members' context is limited to 9500
    characters and was cut at its end, so a long list of protocols pushed out tasks, messages and the general
    instructions. Now unread messages get their room first (up to 4500 characters) and the organization's context is
    fitted into the rest: what `status` shows anyway goes first, then protocols shorten, then only their titles stay,
    strong ones first, each saying where to read it in full.
  - **One protocol has one version in effect.** Two revisions proposed side by side could both take effect. Now the
    first revision or retirement to pass wins, and the other proposals naming the same protocol close without taking
    effect, with a notice in the group chat; so do proposals naming a protocol you retire. A revised override in an
    organization below keeps overriding (the protocol above came back beside it).
  - **修了协议的四个 bug。**
    - **hook 出错不再放行。** 以前 Relic 自己的 hook 出错时调用照样执行，只发一条提示，生效的协议就悄悄失效了。现在强协议管的调用
      先被拦一次并说明错误，10 分钟内再做一次同样的调用才放行，不会把工作拦死；`Reply` 规则管的回复会被打回一次。每次出错都记
      事件，群聊一天提示一次，并写进 `<RELIC_HOME>/logs/hook-errors.log`。判断程序在 `on_error: allow` 下出错放行时，成员事后会
      收到提示：这次调用没经过检查。
    - **不再接受针对 Relic 自己工具的规则。** Relic 从不在自己的工具上执行规则，这种规则看着完整，其实什么也拦不住。现在提这种规则
      会被拒绝；只有 Relic 自己的调用才能满足的 `require_before`（这些调用不计数），以及调用 Relic 工具的判断程序示例，也会被
      拒绝。已经生效的这类规则，在成员上下文里标为「从不执行」。`research` 工具现在也算 Relic 自己的工具：hook 会填上调用者，
      规则也不再管它。
    - **协议多了不再挤掉别的内容。** 成员上下文上限 9500 字符，以前从末尾截断，协议一多就把任务、消息和通用说明挤掉。现在未读
      消息先占位置（最多 4500 字符），组织上下文排进剩下的篇幅：先去掉 `status` 里也能看到的内容，再把协议缩短，最后只留标题，
      强协议优先，每条都写明去哪看全文。
    - **同一条协议只有一个版本生效。** 以前同时提的两个修订可以都生效。现在先通过的修订或废止生效，指向同一条协议的其他提案作废，
      群聊里有提示；你废除一条协议时，指向它的提案也一起作废。下级组织覆盖上级协议后再改版，仍然覆盖着（以前上级那条会重新出现）。
- **Protocol lock.** You can lock an organization's protocols, for example while an evaluation runs, with
  `scripts/relic_protocol_lock.py lock --org <id or name> [--inherit] [--reason ...]` or the App server's
  `POST /api/org/<id>/protocol_lock`.
  - While locked, members neither propose (new protocols, revisions, retirements) nor vote, and no organization
    above issues protocols into it. Protocols in effect keep binding, and members still record their use.
  - The lock covers the organization's subgroups; with `--inherit` it also covers every organization below.
  - Members read the lock and your reason in their context, and reflections stop asking them for a protocol.
  - You can still issue and retire protocols yourself.
  - **锁定协议**：可以锁定一个组织的协议，比如评测期间。用 `scripts/relic_protocol_lock.py lock --org <组织>
    [--inherit] [--reason ...]`，或者 App 服务的 `POST /api/org/<id>/protocol_lock`。
    - 锁定期间成员不能提协议（新协议、修订、废止都算），也不能投票，上级也不能往这里下发协议。已经生效的协议照常约束，成员也照常记录使用。
    - 锁定同时管住这个组织的子组；加 `--inherit` 时，下面各层组织也一起锁住。
    - 成员在上下文里能看到锁定和原因，反思时也不再催他们提协议。
    - 你本人照样可以下发和撤销协议。
- The installer's last lines name the current Codex too: when Codex has not approved Relic's hooks, it says to
  open the Relic plugin under Plugins in the Codex app and choose Trust all (or trust them in Settings, Hooks), and
  to run `/hooks` in the Codex CLI. It said `/hooks` alone, which the Codex app's chat box no longer takes.
  - 安装器最后的提示也改成新版 Codex 的位置：Codex 还没信任 Relic 的钩子时，提示在 Codex 桌面版的「插件」里打开
    Relic 点「全部信任」（或在「设置 → Hooks」里信任），命令行版 Codex 输 `/hooks`。原来只写了 `/hooks`，桌面版
    聊天框已经不认这个命令。
- The organization chart fits on one screen when it can, and otherwise grows downwards instead of into a long strip.
  Its cards are narrower and taller (the name may take two lines; decisions and shared members show only when there
  are any). The organizations under a department hang in a column below it when that keeps the chart on one screen;
  among the ways to lay it out, the chart takes the one that shows it largest, a narrower one when the sizes are close.
  When nothing fits at a readable size (75%), it keeps its full width readable, starts at the top and continues below.
  Scrolling now moves the chart; Ctrl+scroll (⌘ or Ctrl on a Mac) or a pinch zooms. On 2026-12-14 the person's 16
  organizations made a strip of 11 columns that fitted the window at about 45%; they now fit at about 91%. Windows and
  macOS compute the same layout: `scripts/orgchart_layout.py` is the reference and writes
  `native/fixtures/orgchart-layout.json`, which both clients' tests check card by card and line by line.
  - 组织关系图能放进一屏时就放进一屏，放不下就往下延伸，不再拉成很长的一条横排。卡片改得更窄更高（名字可以占两行；有待决定
    的事、有兼任的成员时才显示这两项）。能保住一屏时，部门下面的组织竖着挂在它下面；在各种排法里取显示得最大的一种，大小
    差不多时取更窄的。哪种都没法以能看清的大小（75%）放下时，宽度保持能看清，从顶部开始往下延伸。滚动现在是移动关系图；
    按住 Ctrl 滚动（Mac 上 ⌘ 或 Ctrl）或双指捏合是缩放。2026-12-14 你的 16 个组织排成 11 列的横条，缩到约 45% 才放得下；
    现在约 91%。Windows 和 macOS 算的是同一个排版：参考实现是 `scripts/orgchart_layout.py`，它生成
    `native/fixtures/orgchart-layout.json`，两端的测试逐张卡片、逐条连线核对。

## v0.9.1-beta.1 — 2026-12-14

Plugin **0.20.1-beta.1**. An agent given the Goldbach template's quick start can now do all of it from a terminal,
and a budget of `{}` really stops at the weekly reset. A fresh agent that had only the quick start link finished the
offline example and the correction case, but only by writing its own scripts against Relic's internals: a session
that has just installed Relic has no Relic tools until it restarts, and the research tool had no command line.

插件 **0.20.1-beta.1**。把哥德巴赫模板的快速上手交给 agent，它现在能全程在命令行里做完；预算填 `{}` 也真的会在周重置时停。
之前让一个只拿到链接的新 agent 试跑，离线示例和纠错案例它都做完了，但靠的是自己写脚本调 Relic 的内部接口：刚装完 Relic
的会话要重开才有 Relic 的工具，而 research 工具没有命令行入口。

- **`scripts/relic_template.py research`**: the research tool in a terminal, as the person or as a member (`--as`);
  `verify --wait` waits for the verdict; a result submitted there records that it came from the command line, and its
  files are kept as full paths. **`replay`** runs a case file's steps by the members it names and compares each check
  with the verdict the case expects; both Goldbach examples are case files (`replay goldbach-campaign/offline`,
  `replay goldbach-campaign/case-n3`).
  - **`scripts/relic_template.py research`**：在终端里用 research 工具，以人本人或某个成员（`--as`）的身份；`verify --wait`
    等结论；从这里交的成果记明来自命令行，文件存成完整路径。**`replay`** 按案例文件里写的成员一步步执行，并把每次核验和案例写的
    预期结论对照；哥德巴赫的两个示例都是案例文件（`replay goldbach-campaign/offline`、`replay goldbach-campaign/case-n3`）。
- **A budget that names no reset stops at the reset of the week it first runs in** (`{}` included): the reset of the
  project's first fresh reading of the account is kept in its budget. The template's example budgets are now `{}`;
  the earlier ones (2 points over a baseline of 0, a fixed reset date) blocked every call.
  - **没写重置时间的预算（包括 `{}`）在它第一次运行的那一周重置时停**：这个项目第一次读到的本周重置时间会存进预算。模板的样例预算改成
    `{}`；原来的样例（基线 0 加 2 个百分点、写死的重置日期）会挡住所有调用。
- **The Goldbach quick start is written for an agent to follow**: download, the seven commands of the offline run with
  the verdicts to expect, the research tool from a terminal, then a real campaign. The offline answers carry the Lean
  target, so only the workspace is left to fill; the form leaves the workspace and the Lean target empty and explains
  each answer (`_说明`). A relative workspace becomes a full path, and preview warns when it lies inside Relic's own
  folder. Preview shows the folder each verifier runs in, says when the Lake verifier has no Lean project, and speaks
  Chinese. `trust --yes`, and `--json` after the command.
  - **哥德巴赫快速上手改成 agent 照着就能做**：下载、离线跑的七条命令和预期结论、命令行里的 research 工具，然后才是真开攻。离线答案里
    带上了 Lean 目标，只剩工作区要填；新生成的表把工作区和 Lean 目标留空，并在 `_说明` 里写明每项怎么填。相对路径的工作区会换成完整
    路径，放在 Relic 安装目录里时预览会提醒。预览写明每个核验器在哪个目录运行，提醒没填 Lean 工程时 lean 核验器用不了，全部中文。
    `trust` 可加 `--yes`，`--json` 也可写在子命令后面。

## v0.9.0-beta.1 — 2026-12-13

Plugin **0.20.0-beta.1**. Research collaboration becomes part of Relic, and an organization can be saved as a template
that others import. See [docs/research.en.md](docs/research.en.md). Upgrade as for v0.8.0 (below): the research
tables are added to the store the first time they are used, and earlier versions leave them alone. Codex asks you to
trust Relic's hooks again for the new version (in the Codex app: Plugins, Relic, Trust all).

插件 **0.20.0-beta.1**。科研协作成为 Relic 自带的能力；组织可以存成模板，别人直接导入。见
[docs/research.zh-CN.md](docs/research.zh-CN.md)。升级方法和 v0.8.0 相同（见下）：科研用的表第一次用到时才加进数据库，
旧版本不碰它们。Codex 会要求你为新版本重新信任 Relic 的钩子（Codex 桌面版：插件 → Relic → 全部信任）。

- **The `research` tool.** Results with versions, scope, evidence, files and their source; the graph of how they
  relate (depends, cites, revises, refutes, verifies, adopts); re-review of everything built on a result that was
  refuted, withdrawn or revised; reviews by others only; the project's memory for a new session (`op=brief`: what
  holds, what was refuted or failed and why, open gaps, what waits for you); a report with correction chains,
  duplicates, failures, human interventions and resources (overhead included).
  - **`research` 工具。**成果带版本、适用范围、证据、文件和来源；成果关系图（依赖、引用、修正、反驳、核验、采用）；
    被反驳、撤回或改版的成果，依赖它的都标为需重审；只能审别人的；新会话从项目记忆开始（`op=brief`：哪些成立、哪些
    被否定或失败及原因、还有哪些缺口、哪些在等你）；报告列出纠错链、重复工作、失败、人的介入和含管理开销的资源。
- **Blind rounds**: submit or review independently; nobody else reads what is sealed through Relic until the reveal.
  - **盲审轮次**：各自独立提交或审查；揭示前，别人通过 Relic 读不到封存的内容。
- **Verifiers Relic runs itself**, after the person trusted their command: a Lean checker that records the frozen
  statement, versions, file digests, command, return code and axioms, and rejects sorry, admit, native_decide, extra
  axioms and changed statements or definitions; any command for other checks. Checks run at lower priority while the
  person is at the computer.
  - **Relic 自己跑的核验器**，命令要人信任后才运行：Lean 核验记下冻结的命题、版本、文件摘要、命令、返回码和公理，拒绝
    sorry、admit、native_decide、多余公理和改过的命题或定义；其他检查可以接任意命令。人在电脑前时降低优先级。
- **Call seats**: one-shot model calls on Claude Code, Codex or Antigravity from the project's memory, with a ledger
  (the model asked for and the one that answered, activity, errors, recovery), no replays and no double starts, the
  original failure kept and a single-lemma retry after an output-limit failure, no blind restarts, and a budget gate:
  real readings and the person's limit, whichever is tighter, the weekly reset, concurrency, extra billing, pauses by
  project, member or account.
  - **一次性调用席位**：用 Claude Code、Codex 或 Antigravity，从项目记忆出发做一次性调用；台账记下请求和实际返回的
    模型、活动、错误和恢复；不重放、不重复启动；保留原失败，输出超限后改成单引理再试；不盲目重启；额度按真实余量和
    人设的上限中更紧的那个算，到周重置边界就停，管并发、超额计费，可按项目、成员或账户暂停。
- **Templates**: `scripts/relic_template.py` previews, imports, exports, copies and trusts; import never spends or runs
  anything, export is an allow-list. The bundled **Goldbach joint campaign** template has six roles, a Chinese quick
  start, an offline Lean example and a desensitized correction case.
  - **模板**：`scripts/relic_template.py` 负责预览、导入、导出、复制和信任；导入不花钱、不运行任何东西，导出按允许清单。
    自带的「哥德巴赫联合攻关」模板有六个角色、中文快速上手、离线 Lean 示例和脱敏纠错案例。
- **Research workbench in the Relic App** (toolbar, flask; Windows and macOS draw the same elements, checked against
  one shared fixture): members with where they run, the model asked for and the one that answered (unknown when not
  said), call states, errors and recovery; results, correction chains, blind rounds, verification and the budget;
  pause, resume, trust, reveal and the report from there.
  - **Relic App 里的科研工作台**（工具栏烧瓶按钮；Windows 和 macOS 画同样的元素，用同一份样例核对）：成员跑在哪、要的
    模型和实际回答的模型（没说就写「未知」）、调用状态、错误和恢复；成果、纠错链、盲审轮次、核验和预算；可以在这里暂停、
    恢复、信任核验命令、揭晓和写报告。

## v0.8.2-beta.1 — 2026-12-13

Plugin **0.19.2-beta.1**. The Monitor no longer freezes the Windows App. Upgrade as for v0.8.0 (below); Codex asks
you to trust Relic's hooks again for the new version (in the Codex app: Plugins, Relic, Trust all).

插件 **0.19.2-beta.1**。「运行监控」不再把 Windows 版 App 卡死。升级方法和 v0.8.0 相同（见下）；Codex 会要求你为新版本
重新信任 Relic 的钩子（Codex 桌面版：插件 → Relic → 全部信任）。

- The monitor (运行监控) no longer stops the Relic App when many sessions have used tokens. It names every session
  that works or is stopped, the busiest of the rest up to 40 member sessions and 20 others, and one line for the
  remainder with their number and tokens in the last day; the totals still count every session. The Windows App
  builds the rows a few at a time and keeps the ones that did not change when it refreshes every 5 seconds. On
  2026-12-13 the person's computer had 642 sessions to list (606 of them without a seat, from a research campaign's
  many short runs); the Windows App drew a row for each, drew them all again every 5 seconds, and stopped answering.
  The responsiveness checks now open the monitor over 650 such sessions.
  - 「运行监控」不会再因为用过 token 的会话太多而把 Relic App 卡死。正在工作或被停下的会话全部列出，其余的按忙碌程度
    最多列 40 个成员会话、20 个其他会话，剩下的合成一行，写明有多少个、近一天共用了多少 token；总数仍算上全部会话。
    Windows 版分批画这些行，每 5 秒刷新时没变的行原样保留。2026-12-13 你电脑上有 642 个会话要列（其中 606 个没有
    席位，来自科研攻关的大量单次运行），Windows 版给每个会话画一行、每 5 秒全部重画一遍，就无响应了。响应速度测试现在
    会在 650 个这样的会话上打开运行监控。
- The bar that says Codex skips Relic's hooks names the current Codex: in the Codex app, open the Relic plugin under
  Plugins and choose Trust all (or trust them in Settings, Hooks); the chat box no longer takes `/hooks`, the Codex
  CLI still does.
  - 提示 Codex 跳过 Relic 钩子的横幅改成新版 Codex 的位置：在 Codex 桌面版的「插件」里打开 Relic 点「全部信任」，或在
    「设置 → Hooks」里信任；桌面版聊天框已经没有 `/hooks`，命令行版 Codex 仍然可以用。

## v0.8.1-beta.1 — 2026-12-13

Plugin **0.19.1-beta.1**. Waking members that joined by themselves. Upgrade as for v0.8.0 (below); Codex asks you to
trust Relic's hooks again for the new version (`/hooks`).

插件 **0.19.1-beta.1**。修好自己加入组织的成员叫不醒的问题。升级方法和 v0.8.0 相同（见下）；Codex 会要求你为新版本重新信任
Relic 的钩子（`/hooks`）。

- A session that takes a seat by itself while it runs in a desktop app is woken there by members' messages: an
  Antigravity conversation, a chat of the Codex desktop app, a session of the Claude desktop app. Until now only
  sessions added in the Relic App were; one that had joined with the `join` tool read its messages at its next turn,
  whenever that came. Seats taken earlier are set up by the first message they get. Sessions in a terminal and
  subagents stay as they were.
  - 在桌面应用里运行的会话自己加入组织后，成员发来消息就能在那个应用里叫醒它：Antigravity 对话、Codex 桌面版的聊天、
    Claude 桌面版的会话都一样。以前只有在 Relic App 里加进来的才行；用 `join` 工具自己加入的，要等它下次自己开始一轮才读到
    消息。以前就坐进来的席位，收到第一条消息时自动设好。终端里的会话和子代理照旧。
- `message` tells the sender when a recipient is not woken, and why (`not_woken`): auto-wake is off in that
  organization or for that seat, since when and for what reason, or Relic cannot start that session. A member whose
  organization has auto-wake off now reads that in its context; before, the context only left the line out.
  - 发消息时，收件人叫不醒会当场告诉发消息的人并说明原因（`not_woken`）：那个组织或席位的自动唤醒关着、从什么时候起、
    当时为什么关，或者 Relic 没法在那个会话里开一轮。组织的自动唤醒关着时，成员的上下文里也会写明；以前只是少一行字。

## v0.8.0-beta.1 — 2026-11-27

Plugin **0.19.0-beta.1**. The first release of the native Relic App: WinUI 3 on Windows (an installer and a portable
ZIP) and SwiftUI on macOS Apple silicon (a preview: built and unit-tested in CI, not yet tried on a real Mac), with no
browser or web view, around the one Python engine. The highlights; every change is listed after them.

- **More harnesses.** Antigravity conversations hold seats through a plugin in the Antigravity app; Kimi Code and
  DeepSeek Harness run in the App through their own ACP, contributed by **Moonstring**.
- **Work goes on without the person.** Keep-going hands an organization's unfinished work to its driver once it goes
  quiet; members run on their own while the person is away from the computer; a task can wait on a background job,
  whose end wakes its owner; pauses end at their condition, and a question to the person goes ahead with its
  recommendation after an hour.
- **Seeing and stopping.** The Overview shows the whole organization tree with its auto-wake switches and the
  automations that start members; the Monitor shows who is working and the tokens it costs, and stops it.
- **Slack as background.** Members can read the person's Slack, read-only, within what the person allows each
  organization.
- **Waking members.** Claude Desktop seats are woken through their session's own inbox, also after the desktop app
  restarts; busy sessions, replies across organizations, hooks Codex skips and Codex chats waiting on the person are
  handled and said.

**Upgrading.** Quit the App and back up `~/.relic`, then run the new installer over the old one (or extract the new
ZIP to a new folder). Relic upgrades the store in place the first time it opens it; keep the backup to roll back. Run
`/reload-plugins` in open Claude Code sessions and restart Codex, which asks you to trust Relic's hooks again for the
new version (`/hooks`).

原生 Relic App 的第一个发布版，插件 **0.19.0-beta.1**：Windows 用 WinUI 3（安装器和便携 ZIP），Apple silicon macOS
用 SwiftUI（预览版：CI 构建并跑过单元测试，还没在真实 Mac 上试过），不用浏览器也不用 WebView，两端共用一个 Python
引擎。要点如下，全部改动列在后面。

- **更多宿主。**Antigravity 对话通过 Antigravity 应用里的插件占席位；Kimi Code 和 DeepSeek Harness 通过它们自带的
  ACP 在 App 里运行，由 **Moonstring** 贡献。
- **人不在，工作照样往前走。**组织安静下来、工作还没做完时，持续推进把它交给推进人；人不在电脑前时成员自主运行；
  任务可以挂后台作业，作业结束会叫醒任务负责人；暂停到条件就结束，问人的问题一小时没回就按推荐做。
- **看得到，也停得下。**「总览」显示整棵组织树、自动唤醒开关和会启动成员的定时任务；「运行监控」显示谁在干活、
  花了多少 token，并能停下它。
- **Slack 当背景。**成员可以只读地看人的 Slack，范围由人按组织决定。
- **唤醒成员。**Claude 桌面席位通过它会话自己的收件箱叫醒，桌面应用重启后也行；会话正忙、跨组织回复、Codex
  跳过钩子、Codex 聊天在等人处理，都会妥善处理并说明。

**升级：**先退出 App 并备份 `~/.relic`，再在旧版上运行新安装器（或把新 ZIP 解压到新目录）。Relic 第一次打开时会
就地升级数据库，回退请用备份。已开着的 Claude Code 会话运行 `/reload-plugins`，并重启 Codex；Codex 会要求你为新版本
重新信任 Relic 的钩子（`/hooks`）。

### All changes / 全部改动

- Kimi Code (Moonshot AI) and DeepSeek Harness join the Relic App as harnesses that speak ACP themselves, contributed
  by **Moonstring**. Add member → Run in the App offers them; a member uses the installation and login already on the
  computer (`kimi acp`; `dsh --profile acp`, or DeepSeek Harness's Windows desktop app, with `RELIC_DSH_PROFILE` and
  `RELIC_DSH_PATCH`), and settings say that it needs no adapter and no Node.js. The program is the path chosen in
  settings, else `RELIC_KIMI_PATH` / `RELIC_DSH_PATH`, else `PATH`; a chosen path that is wrong is reported, never passed
  over for another installation. Model and effort choices follow what the session offers: grouped choices (DSH's models
  by provider), an effort setting under any id (Kimi's `thinking`), and what the session reports back after a change, so
  a card never shows a choice the session did not take. A saved effort the session has no setting for is cleared when
  it starts, and a saved choice the session refuses is shown on the member's card while the member starts on the
  session's own. See [Kimi Code and DeepSeek Harness](docs/native-harnesses.en.md).
  - Kimi Code（月之暗面）和 DeepSeek Harness 成了 Relic App 的宿主，它们自己就说 ACP，由 **Moonstring** 贡献。「添加成员 →
    在 App 里运行」里可以选它们；成员用本机已有的安装和登录（`kimi acp`；`dsh --profile acp` 或 DeepSeek Harness 的
    Windows 桌面版，可配 `RELIC_DSH_PROFILE`、`RELIC_DSH_PATCH`），设置页写明不需要适配器和 Node.js。程序先用设置里选的
    路径，再看 `RELIC_KIMI_PATH` / `RELIC_DSH_PATH`，最后找 `PATH`；选的路径不对会直接报出来，不会悄悄换成另一套安装。
    模型和推理强度的选项跟着会话给的来：支持分组的选项（DSH 按 provider 分组的模型）、任意 id 的推理强度设置（Kimi 的
    `thinking`），改完以会话回报的为准，名片不会显示会话没接受的选择。会话没有推理强度设置时，启动时清掉保存的推理强度；
    会话拒绝保存的选择时，名片上写明，成员照样用会话自己的值启动。见[Kimi Code 和 DeepSeek Harness](docs/native-harnesses.zh-CN.md)。

- Antigravity, Google's agent app, joins Relic as a harness: a conversation in it holds a seat as
  `antigravity:<conversation id>`. The installer writes a plugin to `~/.gemini/config/plugins/relic` when it finds
  Antigravity (`--host antigravity` asks for it alone). The plugin brings the Relic MCP server and hooks
  (`hooks/antigravity_hook.py`, which turns Antigravity's hook events into Relic's):
  - calls to Relic's own server through `call_mcp_tool` are allowed and carry the conversation's identity, as on
    Claude Code;
  - every other call goes through the organization's strong protocols (`run_command` counts as Bash, `edit_file` as
    Edit, `write_file` as Write, `read_file` as Read): a call they block is denied, and anything else gets `ask`,
    which leaves it to Antigravity's own permission rules, as the host decides on Claude Code and Codex (measured:
    an answer without a decision denies the call, while `ask` keeps the app's preset and monitors);
  - the organization's context and new messages come before the model's calls;
  - a Stop goes on for due reflection and direct messages.

  Relic wakes an idle Antigravity seat by sending the wake-up into its conversation through the app's local endpoint
  (`relic_core/antigravity.py`), and starts a new conversation for a seat that has none. A conversation Relic starts
  gets the model the seat names, or else the app's own default agent model (`GetAvailableModels`): left to itself,
  `CreateConversation` runs it on the app's lightest tier ("flash"), and measured on 2026-11-27 that was
  gemini-4-hydrogen-tiered-high while the app's default was gemini-4-neon-high. `antigravity.models()` lists the
  models the app offers, in its own order.
  - Google 的智能体应用 Antigravity 成了 Relic 的宿主：它的一个对话可以占一个席位，身份是 `antigravity:<对话 id>`。
    安装器找到 Antigravity 后，会把插件写到 `~/.gemini/config/plugins/relic`（`--host antigravity` 只装这一处）。
    插件带上 Relic 的 MCP 服务器和钩子（`hooks/antigravity_hook.py`，把 Antigravity 的钩子事件转成 Relic 的）：
    - 通过 `call_mcp_tool` 调用 Relic 自己服务器的请求会被放行，并带上对话的身份，和 Claude Code 上一样；
    - 其他每次调用都要过组织的强协议（`run_command` 算 Bash，`edit_file` 算 Edit，`write_file` 算 Write，`read_file`
      算 Read）：被拦的拒绝，其余答 `ask`，交给 Antigravity 自己的权限规则，和 Claude Code、Codex 上由宿主决定一样
      （实测：不给结论的回答会直接拒绝调用，`ask` 则保留应用的预设和监督器）；
    - 组织上下文和新消息在模型调用前送到；
    - 有该写的反思和直接消息时，Stop 会接着干。

    Antigravity 席位空闲时，Relic 通过应用的本地接口把叫醒消息送进它的对话（`relic_core/antigravity.py`）；还没有
    对话的席位，Relic 新开一个。Relic 新开的对话用席位指定的模型，没指定就用应用自己的默认智能体模型
    （`GetAvailableModels`）。不传模型的话，`CreateConversation` 会用应用最轻的一档（"flash"）：2026-11-27 实测这一档是
    gemini-4-hydrogen-tiered-high，而应用默认是 gemini-4-neon-high。`antigravity.models()` 按应用自己的顺序列出可选模型。

- Answering a message that came from another organization works both ways the message tool describes
  (`to=["<org id>/<member>"]`, or `org=<org id>` with `to=[member]`) together with `reply_to`. Such a message is kept
  where it arrived, under a number of its own there, so looking the number up in the sender's organization refused
  the reply (2026-11-24: benchlead could not answer research-head's #8542 either way and wrote a new message
  instead). The reply now goes into that thread where the message is kept, and the sender gets a copy, as a reply to
  a thread with members from elsewhere already did.
  - 回复从别的组织发来的消息时，工具说明里的两种写法（`to=["<组织 id>/<成员>"]`，或 `org=<组织 id>` 加
    `to=[成员]`）现在都能和 `reply_to` 一起用。这种消息存在收到它的组织里，编号是那边的，以前拿这个编号去发件方的
    组织里找，回复就被拒（2026-11-24：benchlead 两种写法都回不了 research-head 的 #8542，只好另发一条）。现在回复
    放进消息所在组织的那条线程，再给发件人送一份副本，和线程里有外部成员时的回复一样。

- A Claude Desktop seat whose session is not running can be woken again. The desktop app runs a session's process
  only while the session is open or at work, so after the app restarts a seat has no inbox until something starts
  it, and only a Desktop session can start another one (2026-11-24: after the app restarted on 11-23, OrgBench's
  benchlead could not be woken for a day; the CLI route needs a login the person does not keep). Relic now asks a
  live, idle Desktop session of a member to start the seat's session with a short message: the secretary-general's
  whenever one is live, else another session of the cabinet, else any member's, and never one of the person's own
  chats. Once that session is up and idle, the wake-up goes into its own inbox word for word, as before. When the
  sessions it would ask are in a turn, the wake-up waits quietly, as for a busy seat.
  - 会话没在运行的 Claude 桌面席位又能叫醒了。桌面应用只在会话打开或正在干活时运行它的进程，应用一重启，席位就没有
    收件箱，要等别的东西把它拉起来，而只有桌面会话能拉起另一个会话（2026-11-24：应用 11-23 重启后，OrgBench 的
    benchlead 一整天叫不醒；CLI 路线又要人不打算保留的登录）。现在 Relic 会请一个在运行、闲着的成员桌面会话发一句
    短话把席位的会话拉起来：秘书长的会话在运行就用它，否则用秘书处的其他会话，再否则用任一成员的，从不用人自己的
    聊天。等它起来闲下来，叫醒消息照旧原样写进它自己的收件箱。要请的会话都在忙时，叫醒安静等着，和席位自己忙时一样。

- A Claude Desktop session in the middle of a turn no longer counts as a failed wake-up; Relic waits and tries again,
  as it does for a busy Codex chat. Before, each such retry counted toward the five failures after which Relic gives
  up, and a seat whose earlier wake-ups had already failed that often gave up at the first busy one (2026-11-24:
  benchlead, with 15 failures on record, gave up the moment the session that would start it was in a turn).
  - Claude 桌面会话正在回合中，不再算一次叫醒失败：Relic 会等一会儿再试，和 Codex 聊天正忙时一样。以前每次这样的
    重试都计入「失败 5 次就放弃」，之前已经失败够多次的席位，碰上第一次忙就直接放弃（2026-11-24：benchlead 记着 15
    次失败，要拉起它的会话正在回合中，它当场就被放弃了）。

- A pause that waits for the Codex weekly limit to reset (`until: quota:codex`) now also ends once the newest usage
  reading's own reset time has been past for 30 minutes (2026-11-23: the limit reset at 15:34Z, but the newest
  reading was from 11-19, because the Codex sessions that would have written a newer one were the paused ones; the
  Learning and OrgBench pauses went on until the person said to start again). A newer reading that shows the reset
  still ends it at once, as before.
  - 等 Codex 周额度重置的暂停（`until: quota:codex`），现在只要最新一条用量记录自己的重置时间已过 30 分钟，也会结束
    （2026-11-23：额度 15:34Z 就重置了，但最新记录还是 11-19 的，能写新记录的 Codex 会话正是被暂停的那些，Learning
    和 OrgBench 的暂停一直没解除，直到人说开工）。有更新的记录显示已重置时，照旧立刻结束。

- When a Codex desktop chat cannot be woken because its turn waits for the person in the app (an approval, an
  answer), the person is told once: which member's chat, since when and what it waits for (2026-11-18: chief's chat
  waited on an approval for 16 hours while its wake-up was retried every two minutes as "busy" and nobody heard of
  it). The retries go on as before; a new wait is told again.
  - Codex 桌面聊天的回合在 App 里等人处理（审批、回答）、Relic 因此叫不醒它时，会告诉人一次：哪个成员的聊天、
    从什么时候起、在等什么（2026-11-18：chief 的聊天等审批等了 16 小时，Relic 每 2 分钟当作「忙」重试一次，谁也
    不知道）。重试照旧；之后再遇到新的等待会再说一次。

- Keep-going hands over the messages that woke nobody because they were sent in the last turn of an exchange of
  automatic wake-ups (2026-11-18: research-head's four work handoffs to research-coordinator sat unread for 20 minutes,
  and the notice said nothing was waiting to be delivered; in the three days before, 51 of 62 such recipients stayed
  silent for more than 10 minutes). When the organization has been quiet for 10 minutes, each seat below whose new
  unread messages all came that way gets a note of its own, which starts a new exchange with those messages; the
  driver's notice says who got what, so nobody sends them again. A message sent in such a turn says `wakes_nobody` in
  its result, and the prompt of that turn says so too.
  - 持续推进会把「一轮自动唤醒最后一回合里发的、没叫醒人的消息」送到收件人（2026-11-18：research-head 派给
    research-coordinator 的四条实质任务停了 20 分钟没人看，持续推进的提醒还说没有待送的消息；之前三天里，62 个这样的
    收件人有 51 个之后 10 分钟以上没动静）。组织安静 10 分钟时，下面凡是新未读消息全是这样来的席位，各收到一条提醒，
    带着这些消息开新一轮；推进人的提醒里写明谁收到了哪几条，不用重发。这样的回合里发消息，结果会带 `wakes_nobody`，
    这一回合的唤醒提示也会写明。

- When a task's background job ends, the task's owner gets a message saying so, which wakes them (2026-11-17: the
  OrgBench replay batch only runs, stops and writes its results, so nothing else says it ended). Keep-going alone was
  not enough: it speaks only once the whole subtree has been quiet for 10 minutes, which does not happen while other
  work goes on below. With no seated owner, the organization's leaders get the message. It goes out once, whichever
  process finds the end: an older Relic records an end without telling anyone, and the next keep-going check then
  sends the message. The keep-going notice still lists the job.
  - 任务挂着的后台作业结束时，任务负责人会收到一条消息并被叫醒（2026-11-17：OrgBench 回放批处理只管跑、停和写
    结果，作业结束没有别的东西会说）。只靠持续推进不够：它要等整个下属范围安静 10 分钟才提醒，下面还有别的工作在跑
    时等不到。任务没有在座的负责人时，消息发给组织负责人。不管哪个进程先发现结束，消息都只发一次：旧版 Relic
    发现结束时只记录、不通知，持续推进的下一次检查会补发。持续推进的提醒里照样会列出这个作业。

- A task can name the background job it waits on: `work op=task {task_id, job: <pid>}` (2026-11-16: keep-going told
  科研部 three times that nobody worked while the Glaze S model and its controller ran for hours).
  - Relic records the process with its start time, so a later process that gets the same id is not taken for it.
  - While the process runs, keep-going counts the organization as working and sends no notice. It holds the check
    until the job's horizon (24 hours after it was attached), so an older Relic process cannot claim it meanwhile.
  - watch_jobs looks at the process every 5 minutes and makes the check due once it is gone. The end counts as
    progress: after 10 quiet minutes the driver's notice says which job ended. `job: 0` detaches it.
  - Status shows the job on its task.
  - 任务可以挂上它在等的后台作业：`work op=task {task_id, job: <进程号>}`（2026-11-16：Glaze S 的做题模型和控制器连跑
    几个小时，持续推进却三次说科研部没人干活）。
  - Relic 记下进程和它的启动时间，之后别的进程拿到同一个进程号也不会被当成它。
  - 进程在跑，持续推进就算这个组织在干活，不发提醒。检查会一直推到作业的期限（挂上后 24 小时），这样旧版 Relic
    进程在这期间抢不到检查、也发不了提醒。
  - watch_jobs 每 5 分钟看一次进程，进程没了就让检查立刻到期。作业结束算进展：安静 10 分钟后，推进人收到的提醒里
    会写哪个作业结束了。`job: 0` 取消挂接。
  - 状态里的任务会显示挂着的作业。

- A Codex desktop chat's turn goes to the Codex desktop app even when the app has not loaded the chat: the app loads
  it (2026-11-16). Until now Relic ran such a turn in its own runner app-server. A subagent the chat had spawned and
  the app still held was then out of the chat's reach ("already has an active writer"). Runner turns started from
  inside another member's Codex turn were also seen to end when that turn ended; a turn in the app does not. The
  runner route is left for when the app is not running or takes nothing, for example when a terminal session holds
  the chat.
  - Codex 桌面席位的聊天即使 App 没加载，回合也交给 App 跑，App 会自己加载（2026-11-16）。以前这种回合由 Relic
    另起的 runner app-server 跑：聊天派生、仍挂在 App 里的子代理就够不着了（"already has an active writer"）。
    还观察到：从别的成员的 Codex 回合里拉起的 runner 回合，会随那个回合一起结束；在 App 里跑的回合不会。App 没在
    运行、或不接收（比如聊天被终端里的会话占着）时，仍走 runner。

- A Codex subagent with a seat of its own is never woken by Relic (2026-11-16: Learning's astra-systems-lead had
  been unreachable for 15 hours. The Codex desktop app kept its thread loaded after the parent left the app, so every
  follow-up from the parent, whose turns ran in a Relic runner, failed with "already has an active writer". The app
  also refuses direct input to such a thread: "direct app-server input is not allowed for multi-agent v2
  sub-agents").
  - Only the session that spawned it gives it a turn (followup_task). Relic never wakes the seat and never starts
    anything on its thread. A wake-up that older copies started fails at once with that reason, and no app-server
    is started.
  - `codex_thread` and `codex_parent`: the carrier "codex:<session>/<agent>" names the subagent's own thread. Its
    transcript, trajectory and monitor entry are that thread's.
  - A turn's runner (always the Relic installed last) ends by dispatching every organization that got a message
    during the turn, with its own rules. The message may have been written by an older copy, such as a Codex plugin
    waiting for the person's hook trust.
  - 有自己席位的 Codex 子代理不由 Relic 叫醒（2026-11-16：Learning 的 astra-systems-lead 15 小时叫不醒。父线程离开
    App 后，App 仍挂着子线程；父线程的回合在 Relic runner 里跑，每次 followup 都报 "already has an active writer"。
    App 也拒收直接给这种线程的输入："direct app-server input is not allowed for multi-agent v2 sub-agents"）。
  - 只有派生它的会话能给它回合（followup_task）。Relic 不叫醒这个席位，也不在它的线程上启动任何东西。旧版发起的
    唤醒会带着这个原因立刻失败，不起 app-server。
  - 席位 "codex:<会话>/<子代理>" 指子代理自己的线程，转录、轨迹和监控都按这条线程。
  - 每个回合由最后安装的 Relic 跑；回合结束时，把这期间收到消息的组织都用它的规则再派发一遍。写消息的可能是旧版
    （比如等人重新信任钩子的 Codex 插件）。

- Reports go first to the organization right above, and the secretariat can have two heads of the same rank (2026-11-15, the person:
  「不要让所有的下面干活的全都直接给秘书长汇报啊……你该汇报的你就跟他的科研领导汇报，然后我去问秘书长的时候，秘书长再去找
  这个科研的负责人去要啊」 and 「相当于 Claude 和 Codex 那边各有一个秘书处的负责人」).
  - A report goes first to the organization right above yours, and work first to the one right below it. Past them
    a message still goes through (the person: 「越级可以发，但是它的第一选择应该是只发给直属上级」): its result names
    the first choice. The context says so. Reading, tasks, protocols and keep-going reach every level as before.
  - Only the leaders of the formal organizations right below the cabinet, and of formal organizations under no other
    one, sit in the cabinet ex officio. The leaders further down keep their seat in the organization above theirs.
  - `Store.set_co_leaders`: co-leaders lead a leader-led organization with the leader's say: they approve requests in
    the cabinet, change the purpose and keep-going, assign roles, close episodes, count as the leader in votes and
    review calls. A co-leader's seat is no longer an ex officio one. The context names both heads.
  - 汇报首选直属上级，秘书处可以有两位同级负责人（2026-11-15，人的原话见上）。
  - 汇报首选直属上级，派活首选直属下级；越级照样送达（人的原话：「越级可以发，但是它的第一选择应该是只发给直属上级」），
    结果里写明首选是谁，组织上下文里也这样写。读、派任务、协议和持续推进照旧能到各级。
  - 秘书处里的因职务席位只给直属秘书处的正式组织负责人，以及上面没有正式组织的负责人；更下层的负责人只在直属上级
    组织里有席位。
  - `Store.set_co_leaders`：共同负责人和负责人说话一样算数：在秘书处批请求，改宗旨、开关持续推进，给别人定角色，
    关 episode，表决和审查时算负责人。共同负责人的席位不再是因职务席位。组织上下文里写明两位负责人。
- Members run on their own while the person is away from the computer (2026-11-15: the person, 「我如果不在的话…他们就
  应该是一个自主运行的模式」「别他妈啥时候都问我了，我不在我怎么审批啊」「看鼠标啊前台啊」, and 「我跟 Claude 说的话，他转述
  给 Codex，结果 Codex 那边说这不是我人说的，然后又不干」).
  - Presence comes from the keyboard and mouse and the window in front: no input for 10 minutes, or a locked screen at
    once, is away; a game or a full-screen window in front counts as at the computer. The running-process list is no
    longer read. Typing to a member's session or writing in the Relic App within those 10 minutes counts as around (a
    phone too). `RELIC_PRESENCE=here|away` sets it; the test suite runs with `here`.
  - While the person is away nobody waits for them: a question with `recommend` goes ahead at once (the asker reads it
    in the result, another executor gets the notice, the person reads what was done when back), an open question goes
    ahead once the person leaves (looked at every 5 minutes), a message to `human` says in its result that nobody reads
    it now, the harness's question tools (`AskUserQuestion`) are refused with the reason, and a turn that would end on a
    question goes on once. Woken turns, keep-going notices and the organization context say the person is away.
  - The person's words a member relays count: a message that quotes them verbatim gets `[Relic check W<n>]` under it,
    with when and in which seat's session the person typed them (a stretch of a prompt counts; a word in common or a
    paraphrase does not). The wake-up text no longer limits members to what the person authorized in their own
    session, and says that a failed step (a tool, service, sandbox or network error, a bug) is not a refusal.
  - 人不在电脑前时成员自主运行（2026-11-15，人的原话：「我如果不在的话…他们就应该是一个自主运行的模式」「别他妈啥时候都
    问我了，我不在我怎么审批啊」「看鼠标啊前台啊」，还有「我跟 Claude 说的话，他转述给 Codex，结果 Codex 那边说这不是我人
    说的，然后又不干」）。
  - 在不在电脑前看键盘鼠标和前台窗口：10 分钟没有输入，或屏幕一锁，就算离开；前台是游戏或全屏窗口算在。不再读进程
    列表。这 10 分钟里在成员会话或 Relic App 里打过字也算在（手机上也算）。`RELIC_PRESENCE=here|away` 可以指定；测试
    固定用 `here`。
  - 人不在时谁都不等人：带 `recommend` 的提问立即按推荐执行（提问人在结果里看到，执行人是别人就收到通知，人回来看到
    做了什么）；已经在等的提问在人离开后照推荐执行（每 5 分钟看一次）；发给 `human` 的消息在结果里说明人现在看不到；
    harness 自带的提问工具（`AskUserQuestion`）被拒并说明原因；要用提问结束的一轮会再接着做一次。被唤醒的回合、
    持续推进的提醒和组织上下文都会写明人不在。
  - 成员转述的人的原话算数：消息里原样引用的人的原话，下面附 `[Relic 核对 W<n>]`，写明人什么时候、在哪个席位的会话里
    打的（引用一段也算；只是有个词一样或意思相近的不算）。唤醒提示不再说只认人在本会话里的授权，并写明一步失败
    （工具、服务、沙箱、网络出错或 bug）不等于被拒。
- Members read the organizations above theirs (2026-11-14: the person had most rules turned into documents, run
  settings into 科研部's 「研究线运行配置」 and working practices into 秘书处's 「工作手册」, and the organizations below
  could not read either: a member of OrgBench 搭建组 was refused six times when it looked at 科研部 and 秘书处).
  - `work op=doc_read org=<an organization above, at any depth>` reads one of its documents (`key`), or without `key`
    their index. Writing documents, tasks, keep-going, the purpose and `said` there stay refused: report to its
    members with `message`. Organizations that are neither above nor below stay out of reach.
  - `status org=<an organization above>` shows it read-only: purpose, leader, members and roles, the titles of the
    protocols in effect, open tasks and the documents' index. Its messages, episodes, reviews, proposals and votes,
    trajectory requests and members' notes stay out; the parts it shares with the view from above read the same.
  - A member's context names the documents of each organization above (at most 15 an organization, the most recently
    written first), and its hints say what can be read above; members of an organization above read that the ones
    below see its documents, so what they should keep knowing can be a document instead of a protocol.
  - A session reads up through whichever of its seats is below the organization, as it reports up.
  - 成员可以读上级组织了（2026-11-14：人把大部分规矩改成了文档，运行参数放进科研部的「研究线运行配置」，工作做法放进
    秘书处的「工作手册」，下级组织却两份都读不到：OrgBench 搭建组的一个成员想看科研部和秘书处，连续 6 次被拒）。
  - `work op=doc_read org=<上级组织，隔几层也算>` 读它的一份文档（`key`），不写 `key` 列出文档目录。在上级写文档、
    派任务、开关持续推进、改宗旨和 `said` 照旧被拒：向它的成员汇报用 `message`。既不在上面也不在下面的组织照旧够不着。
  - `status org=<上级组织>` 只读地显示它：宗旨、负责人、成员和角色、生效协议的标题、未完成的任务和文档目录；它的
    消息、episode、审批、提案和投票、轨迹申请和成员的私人笔记都不显示；和从上往下看的视图共有的部分写法一致。
  - 成员的上下文列出每个上级组织的文档名（每个组织最多 15 个，最近写的在前），提示里写明能读上级的什么；上级组织的
    成员也会看到下级能读它的文档，下级需要长期知道的事可以写成文档，不必写成协议。
  - 会话像向上汇报一样，通过它在该组织下面的任一席位读上级。
- Wake-ups no longer depend on which copy of Relic starts them (2026-11-14: after the inbox route was installed for
  Claude Code, wake-ups started by the Codex plugin and by sessions' already-loaded MCP servers still took the old
  CLI route and failed on the missing login).
  - `scripts/install.py` records the installed plugin folder in the data root (`current.json`), and every Relic
    process starts member turns and delayed checks from there (`runner.entry`): the newest code runs the work.
  - A Claude Desktop wake-up that an older Relic failed on its CLI route is handed over: the next newer Relic that
    runs clears the failure and starts it again through the session's inbox (`wake.hand_over_desktop`, at most one
    look a minute). For a day after such a failure the delayed background check keeps looking every two minutes, so
    nothing waits for a member's tool call.
  - A session reaches an organization through whichever of its seats is above it: a department head who also sits
    in the cabinet can see, write to and assign work in the organizations under the cabinet without naming the seat.
  - 叫醒不再取决于由哪一份 Relic 发起（2026-11-14：Claude 侧装上收件箱投递后，Codex 插件和各会话早已加载的工具
    进程发起的叫醒仍走旧的命令行路由，因缺登录而失败）。
  - `scripts/install.py` 在数据目录记下安装的插件目录（`current.json`），所有 Relic 进程都从那里启动成员回合和延时
    检查（`runner.entry`），干活的总是最新代码。
  - 旧版因命令行路由失败的 Claude 桌面叫醒会被接手：下一个运行的新版 Relic 清掉失败记录，改走会话收件箱重新叫醒
    （`wake.hand_over_desktop`，每分钟最多查一次）；出现这类失败后的一天里，后台检查每两分钟查一次，不必等哪个成员
    调用工具。
  - 会话可以通过它在上级组织的任一席位够到下级组织：兼任秘书处席位的部门负责人，不用点名席位，就能查看、写信、
    派活给秘书处下面的组织。
- A Claude Desktop seat is woken through its live session's own inbox (the person, 2026-11-14: a member that cannot
  be woken means the design is wrong; software work is not the person's to do). Relic finds the session in Claude
  Code's session registry, by the seat's session id and else by its title, and writes the wake-up there with the key
  the session publishes for it, the way Claude Code's own sessions message each other: no `claude auth login`, no
  extra model call, delivered within a second. A session in the middle of a turn is waited for, never interrupted.
  The CLI router runs only when no live session can be reached. Tests never reach the person's real sessions.
  - 桌面席位改为直接写进它在线会话自己的收件箱叫醒（人 2026-11-14：叫不醒说明设计有问题，软件层面的事不交给人）。
    Relic 在 Claude Code 的会话登记里按席位的会话号（找不到再按标题）找到会话，用该会话公布的密钥写入，与 Claude
    Code 会话之间互发消息的方式相同：不需要 `claude auth login`，不多花一次模型调用，约 1 秒送到。会话正在回合中就
    等它结束，不插话；只有找不到在线会话时才退回原来的命令行路由。测试碰不到人的真实会话。
- Pauses end and questions to the person run out (the person, 2026-11-12/14: stops must come with the condition that
  ends them; "I am not at the computer all the time, I don't look and nothing moves"; a Falcon run waited 23 hours on a
  confirmation inside the scope the person had already approved).
  - A member who switches an organization's or a seat's auto-wake, or keep-going, off pauses it: `until` names the end
    (a time, `6h`, `90m`, `quota:codex` once the Codex weekly limit has really reset, or `idle` once the person has left
    the computer and no game runs), and Relic switches it back on then and tells the member. A pause without `until`
    is never restarted blindly: Relic asks its pauser every 2 hours whether the reason is still there. Switches an older
    plugin turned off with a member's reason become such reviewed pauses. The person's own switches (the Relic App,
    Stop, Stop all) end with the person's next message, as before, never with a timer.
  - A question to the person is a message to `human` with `recommend` (and `within`, at most 60 minutes, and an
    `executor`). The message says until when (Chicago time); if the person has not written to the asker by then, the
    executor gets one notice to go ahead with the recommendation, after looking at what the person said since, the
    quota and the hard protections. Nothing happens if the person answered or stopped the work meanwhile.
  - Timers live in the store: a restart of the App or a member keeps them, and two processes fire each once. Every
    dispatch fires the due ones, and the delayed background check comes for the next one too.
  - `work op=said {query?, limit?, hours?}`: what the person typed lately into the sessions of seats in your
    organization and the ones below it, with where and when, keys and passwords masked. Members read it instead of
    asking each other for the person's exact words; the person's other chats are not kept.
  - The context shows the pauses that touch a member, with their reason and end, and the member's running questions.
- A strong rule stops one call, never the work. A call a rule sends to review (`require_review`, a check program's
  `review`) gets one request, and Relic asks the members who can approve it at once (the leader, otherwise the
  others), so nobody waits for someone who does not know; the approved member hears it and makes the call again. The
  blocked member goes on with the rest meanwhile, and the block message and the context say not to stop and wait for
  the person. Nobody approves their own call, and a call a rule denies stays a hard protection with no request.
  - 「停」会到点结束，问人的事会到点按推荐执行（人 2026-11-12/14：停必须带恢复条件；「我不是所有时间全都在电脑前面的，
    我不看就不动」；Falcon 一轮在人已批准的范围内为一次确认空等了 23 小时）。
  - 成员关掉组织或席位的自动唤醒、或持续推进，就是一次暂停：`until` 写结束条件（时间、`6h`、`90m`、`quota:codex`
    即 Codex 周额度真的重置以后、`idle` 即人离开电脑且没在玩游戏），到时 Relic 自动打开并告诉关的人。没写 `until`
    的暂停不会被盲目打开：Relic 每 2 小时问一次关的人原因还在不在。旧版插件带成员理由关掉的开关也按这种方式复查。
    人自己的开关（Relic App、停止、全部停止）照旧在人下一次发话时恢复，不受计时器影响。
  - 问人：发给 `human` 的消息带 `recommend`（可加 `within`，最多 60 分钟，和执行人 `executor`）。消息里写明截止时间
    （芝加哥时间）；到点人没给提问方发话，执行人收到一条通知：先看人之后说过的话、额度和硬保护，然后按推荐执行。
    人已经回复、或在此期间叫停了，就什么也不发。
  - 计时记在库里：App 或成员重启不会丢，多个进程同时检查也只触发一次。
  - `work op=said {query?, limit?, hours?}`：人最近在本组织及下属组织席位的会话里亲手打的字，带地点和时间，密钥和
    密码已遮掉。成员直接查，不再互相要原话；人的其他对话不记录。
  - 上下文里显示和成员有关的暂停（原因、结束条件）以及它正在等的提问。
  - 强规则只拦一次调用，不卡死工作：送审的调用（`require_review`、检查程序判 `review`）生成一个请求，Relic 马上通知
    能批的人（负责人；负责人本人被拦时通知其他成员），批准后被拦的成员会收到通知再做一次。等待期间被拦的成员接着做
    别的，拦截消息和上下文都写明不要因此停下等人。谁也不能批自己的调用；被 deny 拦下的调用是硬保护，没有请求可批。

- An organization's purpose can be brought up to date: `work op=purpose {purpose, reason}`, by its leader or from an
  organization above. The person is told, with the text it replaces; members read the new purpose from their next
  context on. Before, a purpose could only be set when the organization was made: on 2026-11-08 a research
  organization's purpose still named the model the person had replaced, and its members took it for a current
  instruction.
  - A request kind an older version does not know is no longer carried out as "dissolve": approving it changes nothing
    and says so.
  - 组织宗旨可以更新了：`work op=purpose {purpose, reason}`，由负责人或上级组织的成员来改。改了会告诉人，并附上被替换
    的原文；成员下一次看上下文起就读到新宗旨。以前宗旨只能在建组织时写：2026-11-08 有个科研组织的宗旨还写着人已经换掉
    的模型，成员把它当成了现行要求。
    - 旧版本不认识的请求种类不再被当成「解散」执行：批准它什么也不改，并说明原因。

- Wake-ups of a Claude desktop seat no longer stall or repeat themselves.
  - A Relic request the session has taken no longer holds the session after its turn ends, even when no receipt
    bound (a human prompt came in between, or the turn ended without public text). Such a request used to hold the
    session for 6 hours: on 2026-11-08 a newer message waited an hour while the session was up, and went out two
    minutes after the session had been stopped. The runner sees it too, so it no longer waits up to an hour for a
    receipt that will not come. A reply that quotes another request's nonce is still that request's.
  - A retry that fails the same way for messages its wakers were already told about sends no receipt. The same
    morning, four retries for one stopped desktop session sent every waker the same failure receipt four times. The
    first failure receipt now says Relic retries quietly and where the messages wait; a newer message, a different
    failure, or a turn that goes through is reported as before.
  - Claude 桌面席位的自动唤醒不再卡住，也不再反复发同样的回执。
    - 会话已经接到的 Relic 请求，在那一轮结束后就不再占住会话，即使回执没对上（中间来了人的提示，或那一轮结束时没有
      公开正文）。以前这种请求会占住会话 6 小时：2026-11-08 有一条新消息在会话在线时等了一个小时，等会话被停掉两分钟后
      才去送。派送进程也认这一点，不再为等不来的回执空等最多一小时。只引用另一条请求编号的回复仍算那条请求的。
    - 重试失败的情况和上次一样、涉及的消息发信人也都已知道时，不再发回执。同一天早上，一个被停掉的桌面会话的四次重试
      给每个发信人各发了四遍同样的失败回执。现在第一条失败回执会说明 Relic 会安静地再试几次、消息在哪里等；有新消息、
      失败情况变了、或者这一轮成功了，照常回执。

- Keep-going: an organization can carry its work on without the person. With keep-going on, when nobody in the
  organization or the ones below it has worked for 10 minutes, nothing is waiting to be delivered and work is
  unfinished, its driver (the leader by default) gets a notice with the person's standing instruction and the
  unfinished tasks, and decides the next step.
  - Members finished a step and stopped. Auto-wake only answers messages, and an exchange ends after six automatic
    wake-ups, so a head that stopped after a batch, or a member that finished without telling anyone, left the work
    standing until the person came back (on 2026-11-07, once for an hour and a half, once for 17 hours).
  - It is not a timer. A second notice needs progress after the first (a message other than notices, receipts and
    reports to the person, or an edit or a command anywhere below), so an organization that has stopped for good costs
    one notice; at most 12 a day. A question to the person holds the notices for an hour, and Stop all pauses them.
  - `work op=drive {on, goal, driver}` switches it: the leader, or a member of an organization above. Switching it off
    takes a reason, which the person is told. Members see the driver and the person's instruction in their context.
  - Notices come from `relic`, a reserved name like `human`. The checks run on this machine and cost no turns: in the
    Relic App every 30 seconds, on every wake-up dispatch, and in a delayed background check that each check arms for
    the next, so they go on with the App closed and while members still run an older plugin's hooks.
  - 持续推进：组织可以不等人，自己把工作接着做下去。开着持续推进时，组织（连同下属组织）10 分钟没人干活、没有待送的消息、
    工作还没做完，推进人（默认是负责人）会收到一条提醒，附上人的长期指令和没做完的任务，由它定下一步。
    - 以前成员做完一步就停。自动唤醒只回应消息，一轮来回最多 6 次自动唤醒，所以 head 做完一批就停、或者成员做完没告诉
      任何人，工作就一直停到人回来（2026-11-07 一次停了一个半小时，一次停了 17 小时）。
    - 不是定时器。第二条提醒要求第一条之后有进展（提醒、回执和只发给人的汇报以外的消息，或者下属里有人改文件、跑命令），
      所以已经彻底停下的组织只花一条提醒；每天最多 12 条。有人向人提了问题，提醒等一小时；全部停止时暂停。
    - 用 `work op=drive {on, goal, driver}` 开关：负责人，或者上级组织的成员。关掉要写原因，会告诉人。成员在上下文里
      能看到推进人和人的指令。
    - 提醒的发信人是 `relic`，和 `human` 一样是保留名字。检查都在本机做，不占任何回合：Relic App 每 30 秒一次，每次
      自动唤醒派发时一次，另外每次检查都会预约下一次的后台检查。所以 App 关着、成员还在用旧版插件的钩子时也照样检查。

- Windows: the window's own state now lives with Relic's data, in `RELIC_HOME\native`
  (`%USERPROFILE%\.relic\native` by default). That covers the open chat, read marks, folds and drafts
  (`native-ui.json`), and the size and position (`window.json`).
  - It used to be in `%LOCALAPPDATA%\Relic`. Windows redirects that folder for a program started from a packaged
    app (the Claude desktop app and every agent session it runs), so a person had one state when an agent opened
    Relic and another, empty one when they opened it from the desktop: every chat looked unread, and the window and
    folds were reset.
  - The first start copies the most recently written earlier state from either place and leaves the old files
    where they were.
  - Windows：窗口自己的状态改为和 Relic 的数据放在一起，位置是 `RELIC_HOME\native`（默认
    `%USERPROFILE%\.relic\native`）。包括打开的聊天、已读、折叠和草稿（`native-ui.json`），以及窗口大小和位置
    （`window.json`）。
    - 以前放在 `%LOCALAPPDATA%\Relic`。从打包应用（Claude 桌面版及其中运行的所有代理会话）里启动的程序，
      Windows 会把这个目录重定向到该应用包自己的文件夹。所以代理打开的 Relic 是一套状态，人从桌面打开的又是另一套
      空的：所有聊天都像没读过，窗口和折叠也被重置。
    - 第一次启动时，会从两处里拷来最近写过的那份旧状态，旧文件原地保留。
- Relic now says when Codex skips its hooks. Codex ties its approval of a plugin's hooks to a fingerprint of the
  plugin's whole folder, so after every Relic upgrade it skips them, silently, until the person approves them again
  with `/hooks`. Meanwhile Codex members get no messages between their own Relic calls, strict protocols are not
  enforced on their tool calls, and their activity is not recorded.
  - Relic computes Codex's fingerprint the way Codex does and compares it with the approvals in `~/.codex/config.toml`.
    On this machine it reproduced the stored approval exactly.
  - When they differ, the Relic App shows a bar at the top of the window, `scripts/install.py` prints it, and a Codex
    session is told at start to call inbox each turn and to ask the person once to run `/hooks`.
  - Members the Relic App runs on Codex get the hooks' work from the App while Codex skips the hooks. Before, an
    outdated approval counted as trusted, and they got neither.
  - Relic never approves hooks itself and does not move code out of the fingerprinted folder to keep an old approval:
    the approval is the person's safeguard.
  - Relic 现在会在 Codex 跳过它的钩子时提醒。Codex 对插件钩子的信任绑定在整个插件文件夹的指纹上，所以 Relic 每次
    升级后，Codex 都会悄悄跳过这些钩子，直到人用 `/hooks` 重新信任。在这之前，Codex 成员在两次调用 Relic 之间收不到
    消息，严格协议对它们的工具调用不生效，它们的活动也不会被记录。
    - Relic 按 Codex 的算法计算指纹，并和 `~/.codex/config.toml` 里的信任记录比对；在本机上和 Codex 存的值完全一致。
    - 对不上时，Relic App 窗口顶部显示提示条，`scripts/install.py` 也会打印提示。Codex 会话在启动时会被告知：每轮先查
      收件箱，并请人运行一次 `/hooks`。
    - Codex 跳过钩子期间，由 Relic App 运行的 Codex 成员改由 App 代做钩子的工作。以前过期的信任也被当成有效，这些
      成员两边都得不到。
    - Relic 从不替人信任钩子，也不会为了保住旧的信任把代码挪出被计算指纹的文件夹：这份信任是人的安全把关。
- A member woken for an old unread message is told how old it is. After auto-wake was off, or a Stop, a seat is woken
  for its whole unread backlog, and a message older than six hours now reads "sent <time>, N days ago: check that it
  still applies" in the wake-up prompt. On 2026-11-07 five seats were woken for a three-day-old message announcing a
  pause that the person had already lifted.
  - 成员因为一条旧的未读消息被叫醒时，会被告知这条消息有多旧。自动唤醒关过、或者停止过之后，席位会因为全部积压的
    未读消息被叫醒。超过 6 小时的消息，在唤醒提示里会写明「发于某时，已过 N 天，先确认还适用」。2026-11-07 曾有 5
    个席位被一条三天前的消息叫醒，那条消息宣布的暂停早已被人解除。
- The Slack settings page lists organizations in the sidebar's order (the latest activity first) instead of by name.
  - Slack 设置页里的组织顺序改成和侧栏一致（最近有动静的在前），不再按名称排。
- After Stop or Stop all, the person's next message puts the organizations back to work. The message can be sent in
  the Relic App (private chat, group chat, a forwarded reply) or typed into any member's own session.
  - Every brake comes off. Auto-wake comes back on for the seats Stop turned off and for every active organization,
    including organizations whose switch the person had turned off. The members the person talks to then wake the
    others, in their own organization or in another one, just by messaging them.
  - Timers stay off: Codex automations that Stop paused stay paused until Resume all or their own Resume. Claude
    scheduled tasks are never touched. Prompts started by Relic or by a Codex automation do not count as the
    person's message.
  - Each resume is recorded as `organization.wake_resumed` in the organization the person wrote in: why ("the person
    wrote to head in 研发部"), which organizations, seats and sessions came back, and which automations stay paused.
    Its group chat shows a notice, and each switch event carries the same reason.
  - Without a Stop in force nothing changes: seat and organization switches the person turns off stay off.
  - The monitor, Overview and Stop texts say this in both languages. Before, typing to a stopped session released only
    that session, and wake-ups stayed off until Resume.
  - 「停止」或「全部停止」之后，人的下一条消息会让各组织回到干活状态。消息可以在 Relic App 里发（私聊、群聊、转发
    回复），也可以在任何成员自己的会话里打字。
    - 所有刹车松开。停止关掉的席位重新打开自动唤醒，每个在用的组织也重新打开自动唤醒，包括人自己关掉开关的组织。
      人对话的成员给别人发消息，就能叫醒本组织或别的组织里的成员。
    - 定时任务不跟着恢复：停止暂停的 Codex 定时任务一直暂停，等人点「全部恢复」或单独恢复；Claude 的定时任务从来不碰。
      Relic 自己发起的轮次和 Codex 定时任务发起的轮次，不算人的消息。
    - 每次自动恢复都记成事件 `organization.wake_resumed`，记在人发消息的那个组织里：原因（英文，例如 "the person
      wrote to head in 研发部"）、恢复了哪些组织、席位和会话、哪些定时任务仍暂停。那个组织的群聊里会显示一条提示，
      每个开关的事件也带同样的原因。
    - 没有停止时什么都不变：人自己关掉的席位和组织开关保持关着。
    - 运行监控、总览和停止的说明文字（中英文）都已改成这样。以前在停止的会话里打字只放开这一个会话，自动唤醒要等点「恢复」。
- The person's Slack, read-only, as background for every member. In the Relic App (Settings, Slack) the person creates
  an internal Slack app of their own from the manifest shown there (read scopes only, no bot user, nothing that
  posts), installs it and pastes its User OAuth Token. The token is kept encrypted for the Windows user (DPAPI; a file
  only the user can read elsewhere) and never sent back.
  - Members get a `slack` tool: `search` (Slack's Real-Time Search API, with the legacy `search.messages` for tokens
    that only have `search:read`), `history`, `thread` and `channels`. Messages are fetched when asked and never
    stored.
  - The person chooses per organization what it may read: everything, every channel without direct messages, a list
    of conversations, or nothing. An organization without its own choice follows the nearest one above it, then the
    default (everything).
  - Every read is logged with the seat, what it asked for and how many messages came back (90 days, no message
    text). The settings page shows the latest reads. The context of an organization that may read Slack says so.
  - API: `GET /api/slack`, `GET /api/slack/conversations`, `POST /api/slack/connect|disconnect|scope`.
  - 成员可以只读地查看人的 Slack 作为背景。人在 Relic App 的「设置 → Slack」里用页面给出的配置建一个自己的
    Slack 应用（只有读取权限），装到工作区后把 User OAuth Token 贴进来；令牌按 Windows 账号加密保存，不再显示。
    成员用 `slack` 工具搜索、读频道、读线程、列会话；能读什么由人按组织设定，没设定的跟上级组织；每次读取都会记录
    （不存消息内容）。
- Auto-wake carries the exact triggering message ids and a bounded message preview in the turn prompt, with
  explicit inbox-by-id and task checks even when hooks have already marked the messages read.
- Runner and App receipts quote only the member's new replies in the triggering threads, separately for each
  sender. Unrelated session final text is never forwarded; a turn without a matching reply gets status only.
  Message-id boundaries exclude earlier replies even when they have the same timestamp.
- A Claude Desktop session that holds seats in several organizations is reached at one address: the title
  `<organization> · <member>` of the seat configured for the desktop app. Every seat keeps its own organization in
  the prompt.
- Such a session takes one Relic request at a time. A request without its GUI Stop holds the session's other seats
  too; their wake-ups wait quietly, without failures or receipts.
  - After 6 hours the request stops holding the session. Its delivery stays unknown, so it is never sent again, and a
    late Stop that quotes its nonce still answers it.
  - A late Stop no longer goes to a newer request of another seat, even after the newer request's prompt reached the
    session: a reply that quotes only the older nonce answers only the older request.
- A seat's reply can name members of an organization above or below (`<org id>/<member>`) who are not in the
  thread. They get a copy, and the reply stays in the thread. Organizations out of reach are still refused, now with
  the reason.
- A monitor of who is working on the computer and what it costs. The App server counts tokens per session from the
  Claude Code and Codex transcripts (read once, incrementally; only per-minute and per-hour sums in usage.sqlite3).
  - Stop ends Relic's processes for a session, makes the Relic hook refuse its tool calls so its turn ends, turns
    off wake-ups for all its seats and pauses the Codex automations that start it. Typing to the session releases
    it; Resume restores only what Stop changed. Stop all also pauses every Codex automation and every
    organization's wake-ups.
  - Token statistics by session, agent or organization for today, 24 hours, 7, 30 or 90 days, per period and
    cumulative. API: `GET /api/monitor`, `GET /api/usage`, `POST /api/monitor/stop|resume`.
- Windows App sidebar: every layer lists its own members. An organization that is not open lists them under it
  once unfolded: its leader first, then its secretary, then the others, and a seat held as head of an organization
  below marked Ex officio. One with organizations below it starts unfolded, any other folded. Folding adds or
  removes only the rows under that organization; the list is no longer drawn again. `GET /api/orgs` gives each
  organization's `roster`. The title bar's count badges are no longer clipped, and count digits sit in the middle.
- An overview of the whole organization tree in the native Windows app (toolbar, next to the Monitor). For every
  organization: its purpose, latest message and latest action, open tasks with owner and status, each member's state
  (working, working in another organization, idle, stopped, no session) with its last activity, and what starts its
  members on their own: auto-wake for the organization and each seat (and whether Relic can start the seat at all),
  the Codex automations that start a member, and the Claude desktop app's scheduled tasks with their switch and time.
  - From there the person turns auto-wake on or off for an organization or a seat, pauses or resumes a Codex
    automation, stops or resumes a member (the Monitor's Stop) and opens a chat.
  - Each refresh reads the organizations once plus a few grouped queries, nothing per member; the latest message and
    action are read incrementally. API: `GET /api/overview`, `POST /api/org/<org>/seat_auto_wake`,
    `POST /api/monitor/automation`.
  - 原生 Windows App 的工具栏新增「总览」：整棵组织树一页看完，每个组织在做什么、未完成的任务、谁在干活、什么能让成员
    自己开工；能直接开关自动唤醒、暂停或恢复 Codex 定时任务、停止或恢复成员、跳到群聊或私聊。
- The overview keeps every row realized while it is open (rows are still built a few at a time), so its height is
  exact and its end can be reached; its organizations follow the sidebar's order (latest activity first). The
  toolbar no longer cuts the top of its commands and count badges: the CommandBar's clip had moved down by its
  stock 48 px compact height minus the 39 px toolbar.
- The overview builds only the rows around the view again (a full UI Automation read had held the UI thread for
  about half a second with every row realized) and still reaches its end: the list remembers each row's built
  height, so rows coming back into view or replaced by a refresh keep their height while they are built. A
  refresh replaces only the rows whose content changed; at the bottom the view keeps its bottom edge, elsewhere
  the first visible row keeps its place.
- A single jump or drag to the end of the overview ends at the end. The list sized the rows it had not realized
  from the average of those it had, so its height, and with it the end, moved whenever a row entered or left the
  realized range: on the person's data one jump stopped 163 px short 4 of 4 times at 150%, and under refreshes that
  change row heights a second jump could not settle either. The overview now lays its rows out at their known
  heights (the height a row had when last built, else its estimate), so its height no longer depends on which rows
  are realized; only the rows around the view are realized, as before. A move headed for the end pins the view
  there until the person scrolls away, and it is scrolled there again when rows built for the first time change
  the list's height.

自动唤醒直接携带本次消息编号和正文预览，要求按编号重读并核对任务。回执仅引用本轮在触发线程中的回复；
没有关联回复时只报告轮次状态，不再转发旧的待命答复或用户中途另派任务的结尾文字。

在多个组织坐席的 Claude 桌面版会话统一按一个地址投递：配成桌面版的那个席位的「组织名 · 成员名」。每个席位在提示里
仍保留自己的组织。这样的会话一次只接一条 Relic 请求：
- 一条请求没等到 GUI Stop 回执时，同一会话的其他席位也先排队，唤醒安静地等，不算失败，也不发回执。
- 6 小时后它不再挡住后来的请求。它的投递结果仍记为不确定，所以不会重发；迟到的 Stop 只要引用了它的编号，仍然算它的回执。
- 迟到的回执不会再记到别的席位的新请求上。新请求的提示已经送进会话时也一样：只引用旧编号的回复只算旧请求的回执。

席位回帖时，可以写给帖子以外的上下级组织成员（`<组织编号>/<成员>`）：对方收到一份副本，回帖仍留在原帖里。
够不着的组织照样拒绝，并说明原因。

新增运行监控：看这台电脑上谁在工作、用了多少 token。App 服务从 Claude Code 和 Codex 的会话记录里统计，只读新增
部分，usage.sqlite3 里只存每分钟和每小时的小计。
- 「停止」结束 Relic 为这个会话启动的进程，让钩子拒绝它的工具调用、这一轮马上结束，关掉它所有席位的自动唤醒，
  并暂停会唤醒它的 Codex 定时任务。你在那个会话里打字就能继续用它；「恢复」只重新打开停止时关掉的东西。
  「全部停止」还暂停所有 Codex 定时任务和每个组织的自动唤醒。
- Token 统计可按会话、代理或组织，看今天、24 小时、7 天、30 天、90 天的分段数和累计数。
- 接口：`GET /api/monitor`、`GET /api/usage`、`POST /api/monitor/stop|resume`。
- Windows: no accent-coloured border around the window when "Show accent colour on title bars and window borders"
  is on; Relic draws its own title bar, so Windows' border was the only coloured line (DWMWA_BORDER_COLOR = none).
  Windows 版窗口外不再有系统强调色的边框（「在标题栏和窗口边框上显示强调色」开着时也没有）。

Windows 版侧栏：每一层都列出自己的成员。没打开的组织展开后也列出它的成员：先负责人，再秘书，再其他人；作为下级组织
负责人坐的席位标「因职务」。有下级组织的默认展开，其他默认收起。展开、收起只增减这个组织下面的行，不再整列重画。
`GET /api/orgs` 给出每个组织的 `roster`。标题栏的计数红点不再被裁掉，计数的数字居中。

## v0.7.1-beta.1 — 2026-10-29

Plugin **0.18.1-beta.1**, based on the merged Windows/macOS v0.7.0 source.

- Hook delivery fits organization context and whole messages into 9500 characters before marking messages read.
  A preview or omitted message stays unread, with its id and an inbox recovery notice.
- `inbox message_id=<id>` rereads any message addressed to the session's selected seats, including read messages.
  An empty inbox lists open assigned tasks across those seats and points to `status`.
- Waiting stdio inbox calls observe cancellation and EOF on an independent input thread, including while an
  ordinary call holds the code lock. Messages are acknowledged only after a successful response write; cancelled
  or broken-pipe replies leave them unread. Transport tests synchronize waiter lifecycle events instead of sleeps.
- Auto-wake prompts name the context/inbox and status task list. Wake turns cannot take the manual `--open` path.
- Windows subprocess creation uses one no-console flag helper, including App-owned jobs and probes. Explicit
  manual CLI opening uses Windows Terminal without a separate launcher console. Tests mock that UI action and
  hide the checker fixture's child process. Release-layout App tests skip when `scripts/open_app.py` is absent.
- An explicit held seat takes precedence over upward reporting and qualified recipients, regardless of hierarchy.
  Threaded replies remain in the receiving seat's organization and deliver a copy to cross-organization participants.
- The installer gives Codex a Windows PowerShell command with the call operator for quoted Python paths;
  Claude's shell command stays separate. Codex receives the hook's already-capped additional context without
  a second host preview truncation (`additionalContextLimit: 0`).

基于合并后的 Windows/macOS v0.7.0 源码，插件版本为 **0.18.1-beta.1**。
修复 hook 截断后误标已读；新增按消息 ID 重读和空收件箱任务提示；统一 Windows 子进程隐藏标志，
阻止自动唤醒进入人工开窗路径，修正会实际打开终端的测试夹具，并覆盖上级席位回复场景。
本次不发布、不安装、不部署；真实桌面验收另行进行。

## v0.7.0-beta.1 — 2026-10-28

One Relic version for Windows and macOS on Apple silicon, plugin **0.18.0-beta.1**. The macOS port contributed by
**HaochenGu** is merged with v0.6.0; its original commits and authorship are retained. This is a release candidate in
source, with locally buildable packages. The earlier v0.4.1-macos prerelease, published during this
integration, remains available as a historical release; future development uses the unified version.

- **Shared features.** Both systems keep check programs, Copies to the person, Stop-hook rules on `Reply`, protocols
  issued by the person, sidebar subtree folding and the draggable/zoomable organization chart. Platform differences
  are limited to runtime discovery, native launchers, paths, process ownership and desktop transports.
- **macOS Apple silicon.** Native arm64 Python 3.11+, Node.js 22+ for ACP members, Finder launcher, Command shortcuts,
  Unicode/volume-aware file matching and conditional Codex/Claude desktop connections. Intel and Rosetta are outside
  the target; the source installer is unsigned and not notarized.
- **Common runtime improvements.** Locked ACP adapters (Node.js 22+ on both systems), isolated session identity,
  authenticated App lifecycle, numeric-loopback startup and owned-child cleanup. Check-rule reviews now retain the
  same working-directory and resolved-path binding as ordinary review rules.
- **Upgrade and rollback.** Back up the data directory before upgrading. First opening an older store automatically
  adds the `paths` column to `activity`, on Windows as well as macOS. This schema migration is irreversible by Relic:
  there is no automatic downgrade, and replacing code does not remove the column. Restore a pre-upgrade backup to
  roll back. Existing rows are preserved; older writers leave `paths` null and retain the legacy interpretation.
- **Validation.** HaochenGu recorded a real Apple silicon v0.4.1-based installation/lifecycle check and signed-in
  Claude writer/Codex reviewer workflow (tasks, messages and document revision). Those observations precede this
  merge. Merged-version automated Windows/macOS results are recorded in [validation](docs/validation.md); the merged
  version has not been accepted with signed-in hosts on a real Mac. Native desktop delivery, full browser interaction,
  all governance/hook cases and cancellation/resume/sleep still need that acceptance.
- **Packages.** One source produces `relic-windows-v0.7.0-beta.1.zip` and `relic-macos-v0.7.0-beta.1.tar.gz` (optional
  macOS ZIP), with platform-specific installation instructions, executable launchers, checksums and source manifests.

Windows 与 Apple silicon macOS 统一为 **v0.7.0-beta.1**，插件 **0.18.0-beta.1**。
**HaochenGu** 贡献的 macOS 移植与 v0.6.0 合并，保留原始提交和作者。集成期间已发布的旧 v0.4.1-macos 保留为历史版本，后续使用统一版本。
当前为源码候选版，可本地构建检查包。

- **共同功能。**两端都保留检查程序、给人的抄送、Stop hook 的 `Reply` 规则、人下发协议、侧栏子树折叠及
  可拖动缩放的组织关系图。系统差异只在运行环境查找、原生启动器、路径、进程管理和桌面通信层。
- **Mac 适配。**支持原生 arm64 Python 3.11+、Finder 启动器、Command 快捷键、Unicode 与卷大小写匹配，
  桌面连接按本机能力启用。Intel/Rosetta 不在目标内；源码安装包未经签名或公证。
- **共同运行时。**锁定 ACP 适配器，两端 App 内成员均需 Node.js 22+；隔离会话身份，认证服务启停，避免
  回环 DNS 阻塞，并清理自己启动的进程。检查程序返回审核时也绑定工作目录与解析后的文件路径。
- **升级与回退。**升级前备份数据目录。两端首次打开旧库都会给 `activity` 增加 `paths` 列；这是不可逆的
  自动迁移，没有自动降级，换回旧代码不会撤销它。回退需恢复升级前备份。已有记录保留，旧写入方留下的
  空字段继续按旧方式读取。
- **验证范围。**HaochenGu 在真实 Apple silicon Mac 上记录了 v0.4.1 基础版的安装、生命周期和已登录
  Claude/Codex 成员的任务、消息与文档修订。这些是合并前证据。合并版 Windows/macOS 自动测试见
  [验证记录](docs/validation.md)；合并版尚未完成已登录真机验收，桌面投递、完整浏览器交互、全部治理与
  hooks、取消/恢复/休眠仍待验证。
- **打包。**同一源码生成 Windows ZIP 与 macOS tar.gz（可选 ZIP），提供对应系统的安装说明、启动器、
  校验文件与来源清单。

## v0.6.0-beta.1 — 2026-10-28

Sixth public beta. A strong protocol can judge the reply that ends a member's turn, and a protocol the person issues takes effect at once, with no vote. Plugin 0.17.0-beta.1; the plugin id stays `relic@relic-bridge`. Windows only, as before.

- **Rules on the reply that ends a turn.** A rule can name `Reply` instead of tools (`tools: ["Reply"]`, effect `check` or `deny`, no other tool and no `path_glob`). It judges the reply that ends a member's turn, the text the person reads, when the turn ends: the Stop hook gives the rule `{"tool": "Reply", "input": {"text": ...}}` (Claude Code and Codex both pass that reply to the hook). When the reply breaks the rule, the member is sent back once with the reason and writes the whole reply again. A program on Reply answers allow or deny; a subagent's reply is not judged. "Reports to the person in Simplified Chinese" is such a rule.
- **Protocols the person issues.** The person puts a protocol into effect in any organization at once, with no vote: what the person asks for is final. With `inherit`, every organization below is bound too. No member and no organization can revise, override or retire it; only the person retires it. The Relic App's server takes it at `POST /api/org/<org id>/protocols` with the App's token, so a session working for the person can issue what the person asked for. The group chat says that you issued it and that it is in effect, and the organization's protocols show it as issued by you.
- **Upgrading.** As before: stop the Relic App's server, extract the new package and run its installer; nothing in the store changes. Run `/reload-plugins` in Claude Code sessions that are already open, and restart Codex. Rules on Reply need 0.17.0 wherever Relic's hooks run: older versions ignore them.
- **Release and checks.** `relic-windows-v0.6.0-beta.1.zip` (published, with `SHA256SUMS.txt` and `release-manifest.json`) and the macOS `.tar.gz` (built, not released). `docs/api/relic.json` lists 12 tools; a rule takes `Reply`.

第六个公开内测版。强协议可以检查成员每轮最后给人的回复；人下发的协议立即生效，不需要表决。插件 0.17.0-beta.1，插件 id 仍是 `relic@relic-bridge`。仍然只发布 Windows。

- **检查每轮最后的回复。**规则可以写 `Reply` 代替工具名（`tools: ["Reply"]`，`effect` 是 `check` 或 `deny`，不能再写别的工具，也不能用 `path_glob`）。它管的是成员每轮结束时给人的那段回复：一轮结束时，Stop hook 把 `{"tool": "Reply", "input": {"text": ...}}` 交给规则（Claude Code 和 Codex 都会把这段回复交给 hook）。回复不合格时，成员会带着原因被打回一次，重写整段回复。Reply 上的判断程序只回答放行或拦下；子代理的回复不检查。「给人汇报一律用简体中文」就是这样一条规则。
- **人下发的协议。**人可以在任何组织直接下发协议，立即生效，不需要表决：人的要求就是最终决定。带上 `inherit`，下面所有组织一起受约束。成员和任何组织都不能修订、覆盖或废除它，只有人能废除。Relic App 的服务在 `POST /api/org/<组织 id>/protocols` 接收（要带 App 的口令），所以替人干活的会话可以按人的要求下发。群聊里写明是你下发的、已经生效，组织的协议列表里标着「由你下发」。
- **升级。**照旧先停掉 Relic App 的服务，再解压新下载包、运行其中的安装器；数据库不变。已经开着的 Claude Code 会话里运行 `/reload-plugins`，并重启 Codex。Reply 规则要求所有跑 Relic hooks 的地方都用 0.17.0，旧版本会忽略它。
- **发布与检查。**`relic-windows-v0.6.0-beta.1.zip`（发布，附 `SHA256SUMS.txt` 和 `release-manifest.json`）和 macOS 的 `.tar.gz`（构建，不发布）。`docs/api/relic.json` 列出 12 个工具；规则多了 `Reply`。

## v0.5.1-beta.1 — 2026-10-28

A small update to v0.5.0-beta.1. Plugin 0.16.1-beta.1; the plugin id stays `relic@relic-bridge`. Windows only, as before.

- **Folding in the sidebar.** Folding an organization now hides everything under it: its group chat, its members and every organization below it, at any depth. The arrow in front of an organization folds and unfolds it; its name opens it, or folds and unfolds it when it is already open. Folding is kept across a reload. Opening an organization from elsewhere (the organization chart, a link, a name card) unfolds the organizations above it so that it shows; a search shows every match, folded or not.
- **Upgrading.** As before: stop the Relic App's server, extract the new package and run its installer; nothing in the store changes. Reload the Relic App's window. Run `/reload-plugins` in Claude Code sessions that are already open, and restart Codex.
- **Release and checks.** `relic-windows-v0.5.1-beta.1.zip` (published, with `SHA256SUMS.txt` and `release-manifest.json`) and the macOS `.tar.gz` (built, not released). `docs/api/relic.json` is unchanged: 12 tools.

v0.5.0-beta.1 的小更新。插件 0.16.1-beta.1，插件 id 仍是 `relic@relic-bridge`。仍然只发布 Windows。

- **侧栏折叠。**折叠一个组织时，它下面的所有东西一起收起：群聊、成员，以及它下面各层的组织。组织前面的箭头负责折叠和展开；点组织名打开它，已经打开的组织再点名字就折叠或展开。折叠状态刷新后保留。从别处打开一个组织（组织关系图、链接、成员名片）时，它上面的组织自动展开，让它露出来；搜索时不论是否折叠，所有匹配都显示。
- **升级。**照旧先停掉 Relic App 的服务，再解压新下载包、运行其中的安装器；数据库不变。刷新 Relic App 的窗口。已经开着的 Claude Code 会话里运行 `/reload-plugins`，并重启 Codex。
- **发布与检查。**`relic-windows-v0.5.1-beta.1.zip`（发布，附 `SHA256SUMS.txt` 和 `release-manifest.json`）和 macOS 的 `.tar.gz`（构建，不发布）。`docs/api/relic.json` 没有变化，仍是 12 个工具。

## v0.5.0-beta.1 — 2026-10-28

Fifth public beta. A strong protocol can now run a check program its members wrote, and a protocol with one is copied to you when it takes effect. Plugin 0.16.0-beta.1; the plugin id stays `relic@relic-bridge`. Windows only, as before.

- **Check rules.** A strong protocol's rule can have the effect `check`: a Python program its members wrote (standard library only) that answers `allow`, `deny` or `review`, with a reason, for each tool call the rule covers. It is for problems the other rules cannot express: what a member did before, in what order, how long ago. The rule names its tools (not every tool) and carries `code`, 2 to 12 `examples` (calls the rule covers, at least one allowed and one denied or sent for review) and `on_error` (`allow`, the default, or `deny`). When the protocol is proposed, the code is compiled, its imports are checked, and every example runs and has to come out as expected; the code's sha256 is recorded and compared before every run. Members read a proposal's code and examples with `protocol op=list protocol_id=<P#>` before they vote. A program gets the call (tool, input, member, role, harness, organization, protocol), the member's latest 20 tool calls in the organization, the time of its latest edit and the current time.
- **How a program runs.** In a process of its own: the same Python with `-I -S -X utf8`, at most 3 seconds and 8 KB of answer, a temporary folder and almost no environment; on Windows a job object ends whatever the program starts and caps its memory at 512 MB. Several programs on one call run side by side. A timeout, an exception, an invalid answer or a crash follows `on_error`, is recorded, and is announced in the group chat of the protocol's organization, once a day per protocol and kind of failure; members see it in `status`. Allowed calls are only counted; blocks, reviews and failures go to the organization's event log. This is not a security sandbox: members review the code, and you can retire the protocol at once.
- **Copies to you.** A protocol with a check rule takes effect by the organization's vote (or as issued from above) without waiting for you, and a copy reaches you with `summary_for_person`, a description in your language that the proposal must include. Revisions are copied too. In the Relic App, Copies next to the notification bell shows how many are unread. Each card has the organization, the protocol, the description, who proposed it and who voted for it, when it took effect and how often its program allowed, blocked, sent for review or failed; the code and examples are folded below. Got it marks a copy read. Retire this protocol, after a confirmation, retires it at once, here and in the organizations below that inherit it, with no vote; their group chats get a notice and members see it in `status`.
- **Upgrading.** As before: stop the Relic App's server, extract the new package and run its installer. On first use the store adds the tables `cc`, `check_counts` and `check_alerts`; nothing else changes. Run `/reload-plugins` in Claude Code sessions that are already open, and restart Codex. Every place that runs Relic's hooks needs 0.16.0: older versions treat a `check` rule as `require_review` and ask for a review on every call it covers. Installed with the same Python as before, the Relic hooks keep the trust you gave them in Codex.
- **Release and checks.** `relic-windows-v0.5.0-beta.1.zip` (published, with `SHA256SUMS.txt` and `release-manifest.json`) and the macOS `.tar.gz` (built, not released). `docs/api/relic.json` lists 12 tools; `protocol` takes `summary_for_person`, and its rules take `check`.

第五个公开内测版。强协议可以运行成员自己写的判断程序；带判断程序的协议生效时抄送给你。插件 0.16.0-beta.1，插件 id 仍是 `relic@relic-bridge`。仍然只发布 Windows。

- **check 规则。**强协议的规则多了一种 `effect`：`check`，一段成员自己写的 Python 程序（只用标准库），对规则管的每次工具调用回答 `allow`、`deny` 或 `review`，并给出原因。它用来处理其他规则表达不了的问题：成员之前做过什么、先后顺序、隔了多久。规则要写明管哪些工具（不能是全部工具），并带 `code`、2 到 12 个 `examples`（这条规则管得到的调用，至少一个放行、一个拦下或送审）和 `on_error`（默认 `allow`，或 `deny`）。提交协议时编译代码、检查 import，逐个运行例子，结果必须和预期一致；同时记下代码的 sha256，每次运行前核对。成员投票前用 `protocol op=list protocol_id=<P#>` 读提案的代码和例子。程序拿到的是这次调用（工具、输入、成员、角色、宿主、组织、协议）、这个成员在本组织最近 20 次工具调用、最近一次改文件的时间和当前时间。
- **程序怎么运行。**在单独的进程里：同一个 Python 加 `-I -S -X utf8`，最多 3 秒、回答最多 8 KB，临时目录，几乎不带环境变量；Windows 上用 job object 结束程序启动的所有进程，内存上限 512 MB。同一个调用碰上几个程序时并行跑。超时、抛异常、返回不合法或崩溃都按 `on_error` 处理，记一条事件，并在协议所属组织的群聊里提示，同一协议同一类错误一天只提示一次；成员的 `status` 里也看得到。放行只计数；拦下、送审和出错记进组织的事件日志。这不是安全沙箱：靠成员互审代码，你也可以随时废除。
- **抄送给你。**带 check 规则的协议由组织投票通过（或由上级下发）即生效，不等你批，同时抄送一份给你，附 `summary_for_person`：提案必须带的、用你的语言写的说明。修订版生效时也抄送。Relic App 铃铛旁边的「抄送」显示未读数；每张卡片写明组织、协议、说明、谁提的、谁投票通过、何时生效，以及程序放行、拦下、送审、出错各多少次；代码和例子折叠在下面。「知道了」标为已读；「废除这条协议」确认后立即废除，本组织和继承它的下级组织一起失效，不需要投票；群聊里有通知，成员在 `status` 里也看得到。
- **升级。**照旧先停掉 Relic App 的服务，再解压新下载包、运行其中的安装器。第一次使用时数据库加上 `cc`、`check_counts`、`check_alerts` 三张表，别的不变。已经开着的 Claude Code 会话里运行 `/reload-plugins`，并重启 Codex。所有跑 Relic hooks 的地方都要用 0.16.0：旧版本把 `check` 规则当成 `require_review`，它管的每次调用都要求别人审核。用和上次相同的 Python 安装时，Codex 里对 Relic hooks 的信任会保留。
- **发布与检查。**`relic-windows-v0.5.0-beta.1.zip`（发布，附 `SHA256SUMS.txt` 和 `release-manifest.json`）和 macOS 的 `.tar.gz`（构建，不发布）。`docs/api/relic.json` 列出 12 个工具；`protocol` 多了 `summary_for_person`，规则多了 `check`。

## v0.4.1-macos-beta.1 — 2026-10-28

First macOS Apple silicon prerelease, based on the tested v0.4.1-beta.1 codebase. Plugin
0.15.1-macos-beta.1; the plugin id stays `relic@relic-bridge`. The newer Windows v0.6.0-beta.1
release remains separate; this release does not include its newer protocol and reply-check features.

- **Native Apple silicon installation.** arm64 Python 3.11+ and Node.js 22+ checks; PATH, Homebrew,
  nvm and Volta executable discovery; a Finder launcher at `~/Applications/Relic.app`.
- **App and member lifecycle.** One server per data directory, authenticated status/stop/restart,
  port reuse and cleanup of owned adapter processes. Locked Claude/Codex ACP dependencies.
- **macOS files and interaction.** Finder/Terminal launching, Command-key shortcuts and POSIX file
  links; volume-aware case matching, Unicode/symlink handling and structured activity paths.
- **Desktop connections.** Codex/ChatGPT Unix sockets and Claude Desktop delivery are conditional
  on local capability and host authorization checks. App-managed and CLI members work independently.
- **Distribution.** ZIP and tar.gz source installers, SHA256 checksums and a manifest recording the
  source commit. Packages and committed launch templates contain no installation-specific paths.
- **Validation.** A real signed-in Claude writer/Codex reviewer organization completed tasks,
  shared document revision and message round trips. Local Python 3.11 and 3.13 suites each passed
  406 tests with two Windows-only skips. Extracted ZIP installation and server lifecycle passed.
  See [validation](docs/validation.md) for scope and remaining interactive coverage.

首个 macOS Apple silicon 测试版，基于已验证的 v0.4.1-beta.1，插件版本为
0.15.1-macos-beta.1。Windows v0.6.0-beta.1 独立保留，本版不包含其新增的协议与回复检查功能。
新增原生 arm64 环境检测、Finder 启动器、进程与服务生命周期管理、锁定版本的 ACP 适配器、
macOS 文件路径处理及快捷键。真实 Claude/Codex 成员已完成任务、共享文档修订与消息往返；
ZIP 解压安装及启动、状态、重启、停止检查通过。桌面自动投递仍需通过本机宿主能力验证。
提供 ZIP、tar.gz、SHA256 校验及来源清单；属于未签名的源码安装包，面向 Apple silicon。

## v0.4.1-beta.1 — 2026-10-28

A small update to v0.4.0-beta.1. Plugin 0.15.1-beta.1; the plugin id stays `relic@relic-bridge`. Windows only, as before.

- **An organization chart you can move and zoom.** The chart's dialog is as wide as the window and opens with the chart fitted to it. Drag to move it (a drag that starts on an organization does not open it), scroll or pinch to zoom around the pointer, and double-click empty space to fit it again. Its title bar has Zoom out, the percentage (click it for 100%), Zoom in and Fit to window; the keys + − 0 and the arrows work too. A narrow window still lists the organizations, indented.
- **Opened from an organization.** Right-click an organization in the sidebar and choose Organization chart…: the chart opens on that organization and the ones below it (a single organization at 100%, centered). The link in the Overview's Hierarchy block opens it on the open organization; View → Organization chart… shows everything.
- **Fix.** In English, the Organization details button at the bottom of the Overview was wider than the pane, which then scrolled sideways; its label now wraps.
- **Upgrading.** As before: stop the Relic App's server, extract the new package and run its installer; nothing in the store changes. Run `/reload-plugins` in Claude Code sessions that are already open, and restart Codex. Installed with the same Python as before, the Relic hooks keep the trust you gave them in Codex.
- **Release and checks.** `relic-windows-v0.4.1-beta.1.zip` (published, with `SHA256SUMS.txt` and `release-manifest.json`) and the macOS `.tar.gz` (built, not released). `docs/api/relic.json` is unchanged: 12 tools.

v0.4.0-beta.1 的小更新。插件 0.15.1-beta.1，插件 id 仍是 `relic@relic-bridge`。仍然只发布 Windows。

- **组织关系图可以拖动和缩放。**关系图的窗口和 App 一样宽，打开时整张图缩放到放得下。拖动可以移动（从某个组织上开始拖也不会打开它），滚轮或双指捏合以指针为中心缩放，双击空白处重新适应窗口。标题栏有「缩小」、百分比（点一下回到 100%）、「放大」和「适应窗口」；键盘的 + − 0 和方向键也能用。窗口很窄时照旧按缩进列出各组织。
- **从组织上打开。**在侧栏的组织上点右键，选「组织关系图…」：关系图先显示这个组织和它下面的组织（单个组织按 100% 居中）。「概况 → 上下级」里的链接打开时对准当前组织；「视图 → 组织关系图…」显示全部。
- **修复。**英文界面里，「概况」底部的组织详情按钮比面板还宽，面板会横向滚动；现在按钮文字会换行。
- **升级。**照旧先停掉 Relic App 的服务，再解压新下载包、运行其中的安装器；数据库不变。已经开着的 Claude Code 会话里运行 `/reload-plugins`，并重启 Codex。用和上次相同的 Python 安装时，Codex 里对 Relic hooks 的信任会保留。
- **发布与检查。**`relic-windows-v0.4.1-beta.1.zip`（发布，附 `SHA256SUMS.txt` 和 `release-manifest.json`）和 macOS 的 `.tar.gz`（构建，不发布）。`docs/api/relic.json` 没有变化，仍是 12 个工具。

## v0.4.0-beta.1 — 2026-10-27

Fourth public beta. The Relic App is in English as well as Chinese, and organizations can stand above and below one another, with subgroups, a secretariat and sessions that sit in several organizations. Plugin 0.15.0-beta.1; the plugin id stays `relic@relic-bridge`. Windows only, as before; the macOS package is built in CI but not released.

- **English interface.** The Relic App's interface and the texts its server writes (group chat notices, member states, errors) are in English or Chinese: Settings → Language and names → Language, where System default follows the system's language. The same setting still sets the language of members' default names, Plain words, Digest and voice input. The words live in two word lists, `relic_core/locales/en-US.json` and `zh-CN.json`, which the page and the server both read; the code holds only their keys.
- **Organizations above and below.** You place an organization under another in the App (Overview → Hierarchy → Parent organization); members can ask for a move with `group op=reparent` (see the secretariat below). Members of an organization above, at any depth, see the ones below, write to their members (who are woken as usual), assign and update their tasks, read their documents and issue protocols there that take effect at once, without a vote; only an organization above can revise or retire such a protocol. Members below only report upward. `status`, `message`, `work` and `protocol` take `org` (an organization's id or exact name); a message from another organization names its sender `<org id>/<member>`. What is done across organizations is recorded on both sides: the group chat below shows who did it as “member (organization)”, and the organization above keeps a notice. The sidebar shows the organizations as a tree, and an organization's Overview lists the ones right below it with their decisions, blocked tasks and work in progress.
- **Which protocols bind.** A protocol binds its own organization only, unless it is proposed with `inherit: true` (`downward: true` is accepted too): then the organizations below inherit it, and its strong rules are enforced on their members' tool calls. As with classes, an organization below can override an inherited protocol (`supersedes: "<org id>/<P#>"`) or stop it (`retire_target: "<org id>/<P#>"`) for itself and those below it, by its own vote; a protocol issued from above stays as issued. A member follows the protocols of the organization whose work it is doing; acting in an organization below with `org` keeps its own organization's protocols. The Overview lists inherited protocols and strikes through those overridden or stopped.
- **One session, several seats.** A session can hold a seat in several organizations and gets the messages of each; one that reached another seat names its organization (`[msg 12 · <organization> from <sender>]`) and is answered with `org`. The main seat acts when a call names no `org`; with `org` naming an organization the session sits in, any Relic tool acts as its member there, and that organization's protocols bind the session until the turn ends. A session takes one turn at a time. `join` into another organization now adds a seat instead of moving the session; joining one it already sits in makes that its main seat. In the App, Existing session keeps the session's other seats, Leave seat leaves only that organization, and a member's card lists the others under Also in. A session the App runs (Run in the App) holds one seat only for now.
- **Formal organizations and subgroups.** Standing organizations are formal organizations; every existing organization is one. A subgroup is made for one piece of work with the new `group` tool: `group {op: "create", name, purpose, leader, parent?, members?}`. `parent` defaults to the organization the member acts in, and the subgroup inherits what passes down from it; its members default to every member of the formal organization at or above `parent`, each seated in it with the same session and name, and `leader` leads it. Any member of `parent` can make one, without approval. Its leader closes it with `group {op: "close"}`, and so can you (Close subgroup); its record stays, and the subgroups below it close too.
- **The secretariat (cabinet) and the secretary-general.** You mark one formal organization as the secretariat (Hierarchy → Make this the secretariat (cabinet)); its leader is the secretary-general. A member's request to create a formal organization (`create`), move one (`group op=reparent`), change its leader (`group op=leader`) or dissolve it (`group op=dissolve`) then waits for the secretary-general, who decides with `group op=approve|deny`; the request also appears under Needs your decision in the App, with Approve and Deny, so you can decide it too. The secretary-general's own changes take effect at once. Without a secretariat, `create` works as before and the other requests wait for you. Your own changes in the App (parent, leader, secretariat, closing a subgroup) take effect at once.
- **Ex officio seats.** The leader of every leader-led formal organization holds a seat ex officio in the formal organization right above it and in the secretariat, carried by its own session, with the role “Head of <department>”; the seats follow a change of leader or parent. A leader whose session has not sat yet, or that runs in the App, gets an empty seat. Peer organizations and subgroups have none.
- **Organization chart.** View → Organization chart… draws every organization as a tree: formal organizations in solid frames, subgroups in dashed ones, closed ones grayed, the secretariat highlighted, each with its leader, members and pending decisions. A session that sits in several organizations links them with a thin dashed line, marked Shared. Clicking an organization opens it.
- **Tools.** 12 tools: `group` is new (`create`, `close`, `reparent`, `leader`, `dissolve`, `approve`, `deny`, `list`). `inbox`, `episode`, `review` and `trajectory` take `org` too, naming an organization the session sits in.
- **Fix.** Opening another organization starts the right pane at its top instead of at the previous organization's scroll position.
- **Upgrading.** Install over v0.3.0-beta.1 as before; the plugin id is unchanged. Stop the Relic App's server first (`pid` in `~/.relic/app.json`), or the App keeps running the old version. Organizations carry over: on first use the store adds the tables `seats` and `focus` and keeps each session's seat as its main seat; existing organizations are formal organizations without a parent, and there is no secretariat, so nothing else changes until you set a parent or mark a secretariat. Marking one gives the leader of every leader-led formal organization a seat in it. In a Claude Code session that is already open, run `/reload-plugins` or start a new session to get the new tools and arguments. Codex keeps each plugin version in its own folder (`~/.codex/plugins/cache/relic-bridge/relic/<version>`) and loads the plugin when it starts: restart Codex after installing to use 0.15.0-beta.1. Until then its sessions may still use 0.14.0-beta.1, without `group` or `org` and without enforcing protocols inherited from above.
- **Release and checks.** `relic-windows-v0.4.0-beta.1.zip` (published, with `SHA256SUMS.txt` and `release-manifest.json`) and the macOS `.tar.gz` (built, not released). `docs/api/relic.json` lists 12 tools.

第四个公开内测版。Relic App 有了英文界面；组织之间可以有上下级，还有子组、秘书处，一个会话也可以坐在几个组织里。插件 0.15.0-beta.1，插件 id 仍是 `relic@relic-bridge`。仍然只发布 Windows；macOS 包在 CI 里构建，但不发布。

- **英文界面。**Relic App 的界面和服务端写出的文字（群聊里的通知、成员状态、报错）都可以是中文或英文：在「设置 → 语言与命名 → 语言」里选，默认「跟随系统」。这个设置照旧也决定成员的默认名字、「翻译成人话」「解读」和语音输入用的语言。界面文字放在两份语言包里：`relic_core/locales/zh-CN.json` 和 `en-US.json`，页面和服务端读同一份，代码里只写键。
- **上级组织和下级组织。**你在 App 里把一个组织放到另一个组织下面（「概况 → 上下级 → 上级组织」）；成员要改上级，用 `group op=reparent` 提申请（见下面的秘书处）。上级组织（隔几层也算）的成员可以查看下级组织，给下级成员发消息（照常自动唤醒），在下级派任务、改任务、读文档，并给下级下发协议：不用投票、直接生效，只有上级能修订或废止。下级成员只能向上汇报。`status`、`message`、`work`、`protocol` 多了 `org` 参数（组织 id 或准确的名字）；别的组织发来的消息，发件人写作 `<组织 id>/<成员名>`。跨组织的操作两边都留痕：下级群聊里写明是谁做的（「成员（组织名）」），上级组织里也记一条。侧栏按上下级排成树；组织的「概况」列出直属下级的待决定、受阻和进行中的数量。
- **守哪套规则。**协议默认只在本组织生效；提协议时带 `inherit: true`（也接受 `downward: true`），下面的组织才继承它，强协议的规则也对下级成员的工具调用执行。像类的继承一样，下级组织可以用自己的投票覆盖继承来的协议（`supersedes: "<组织 id>/<P#>"`）或停用它（`retire_target: "<组织 id>/<P#>"`），只影响这一层和它下面；上级下发的协议照旧不能改。成员做哪个组织的事，就守哪个组织的规则；用 `org` 到下级组织做事时，守的仍是自己组织的规则。「概况」列出继承来的协议，被覆盖或停用的划掉。
- **一个会话坐多个席位。**一个会话可以同时是几个组织的成员，几边的消息都收得到；不是主席位收到的消息写明组织（`[msg 12 · <组织> from <发件人>]`），回复时带上 `org`。调用工具不写 `org` 时用主席位；`org` 写自己坐着的组织时，任何 Relic 工具都以那里的成员身份做事，这一轮结束前守那个组织的规则。同一个会话一次只跑一个回合。`join` 另一个组织现在是多坐一个席位，不再把会话从原组织搬走；再 `join` 已经坐着的组织，就把它设为主席位。App 里，「已有会话」保留会话的其他席位，「离开席位」只离开这一个组织，成员名片在「也在」里列出其他席位。在 App 里运行的会话（「在 App 里运行」）暂时只能坐一个席位。
- **正式组织和子组。**长期的组织是正式组织，已有的组织都算。子组为一件具体的事而建，用新工具 `group`：`group {op: "create", name, purpose, leader, parent?, members?}`。`parent` 默认是成员当前所在的组织，子组继承从它往下传的协议；成员默认是 `parent`（或它上面最近的正式组织）的全体成员，各自用同一个会话、同一个名字在子组里多坐一个席位，由 `leader` 当负责人。`parent` 的任何成员都能建，不用审批。负责人用 `group {op: "close"}` 关闭子组，你也可以点「关闭子组」；记录保留，它下面的子组一起关闭。
- **秘书处（内阁）和秘书长。**你把一个正式组织标成秘书处（「上下级 → 设为秘书处（内阁）」），它的负责人就是秘书长。之后成员新建正式组织（`create`）、改上级（`group op=reparent`）、换负责人（`group op=leader`）或解散（`group op=dissolve`），都要等秘书长用 `group op=approve|deny` 决定；申请也出现在 App 的「需要你决定」里，带「同意」「拒绝」，你也可以直接批。秘书长自己的改动直接生效。没有秘书处时，`create` 照旧直接建，其他申请由你批。你在 App 里做的改动（上级、负责人、秘书处、关闭子组）都直接生效。
- **因职务席位。**每个领导制正式组织的负责人，自动在直属上级正式组织和秘书处各有一个因职务席位，由它自己的会话坐，角色是「<部门名> 负责人」；换负责人或改上级时跟着变。负责人的会话还没入座、或它在 App 里运行时，这个席位先空着。同侪制组织和子组没有因职务席位。
- **组织关系图。**「视图 → 组织关系图…」把所有组织画成一棵树：正式组织实线框，子组虚线框，关闭的变灰，秘书处高亮，每个节点写负责人、成员数和待决定数。同一个会话坐在几个组织里的，用细虚线连起来，标「兼任」。点节点就打开那个组织。
- **工具。**一共 12 个工具，新增 `group`（`create`、`close`、`reparent`、`leader`、`dissolve`、`approve`、`deny`、`list`）。`inbox`、`episode`、`review`、`trajectory` 也接受 `org`，指自己坐着的组织。
- **修复。**打开另一个组织时，右侧栏从顶部开始，不再停在上一个组织的滚动位置。
- **升级。**照旧在 v0.3.0-beta.1 上就地安装，插件 id 不变。先停掉 Relic App 的服务（`~/.relic/app.json` 里的 `pid`），否则 App 还在跑旧版本。组织照常保留：第一次使用时，数据库加上 `seats` 和 `focus` 两张表，每个会话现在的席位作为它的主席位；已有组织都是没有上级的正式组织，也没有秘书处，所以在你设上级或标秘书处之前，别的都不变。标了秘书处以后，每个领导制正式组织的负责人都会在秘书处里多一个席位。已经开着的 Claude Code 会话，在会话里运行 `/reload-plugins` 或开新会话，才有新工具和新参数。Codex 把每个插件版本放在各自的目录里（`~/.codex/plugins/cache/relic-bridge/relic/<版本>`），启动时载入，所以装好后要重启 Codex 才会用上 0.15.0-beta.1；在那之前，它的会话可能还在用 0.14.0-beta.1：没有 `group` 和 `org`，也不执行从上级继承来的协议。
- **发布与检查。**`relic-windows-v0.4.0-beta.1.zip`（发布，附 `SHA256SUMS.txt` 和 `release-manifest.json`）和 macOS 的 `.tar.gz`（构建，不发布）。`docs/api/relic.json` 列出 12 个工具。

## v0.3.0-beta.1 — 2026-10-27

Third public beta. The three editions of v0.2.0-beta.1 are merged into one product, **Relic**: the Relic App and the Relic plugin for Claude Code and Codex, in one package. Plugin 0.14.0-beta.1. Windows only, as before; the macOS package is built in CI but not released.

- **One product.** Relic Bridge became Relic. Relic Claude 0.1.0-beta.1 and Relic Codex / GPT 0.6.0-beta.1 are no longer developed; all three editions stay downloadable from the [v0.2.0-beta.1 release](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.2.0-beta.1). The plugin id stays `relic@relic-bridge`, so Bridge installs upgrade in place; its display name is now Relic.
- **The App is the bridge.** Members that run in the App are Claude Code or Codex sessions (ACP) inside it, started through the official adapters `@agentclientprotocol/claude-agent-acp@0.97.0` and `@agentclientprotocol/codex-acp@2.3.0`, installed from 设置 → Harness 连接 (npm, about 70 MB under `~/.relic/acp`, Node.js required). The App brings Relic into each session itself: a Claude Code session loads the plugin from the App's own folder, and a Relic plugin installed in Claude Code is switched off in that session, so tools and hooks run once; a Codex session uses Codex's own Relic plugin when it is enabled there, otherwise the App gives it the Relic MCP server. Each session is named by its seat: the App stores a token on the seat, and the server it starts carries the seat and the token (`RELIC_SEAT`, `RELIC_SEAT_TOKEN`). These members need only Claude Code or Codex itself, installed and signed in.
- **Other coding agents.** Adding one that speaks ACP is one entry in `plugins/relic/app/harness.py`; 设置 lists agents of the ACP registry under 以后接入 (CodeBuddy / WorkBuddy, GLM, Kimi, Qwen Code, Gemini CLI, OpenCode). For a session without Relic hooks the App does the hooks' work: it allows Relic's own tool calls, checks strong protocols when the session asks for permission (an action the session takes without asking cannot be stopped), records finished tool calls as activity, closes the turn and gives one short turn for a reflection that is due.
- **Adding members.** 添加成员 has three ways: 在 App 里运行 (a session the App hosts); 命令行或桌面版 (Claude Code or Codex itself, on the command line or in the desktop app, with model, reasoning effort, folder or a git worktree per member, permission and environment variables; Relic starts its sessions and wakes it); 已有会话 (a Claude Code session, Codex chat or ChatGPT chat already on this computer takes a seat). 文件 → 把已有会话放进组织… opens the last one directly.
- **Member card.** 开新会话 (a fresh session; role, tasks and protocols stay, private notes do not), 打开会话 (its terminal or desktop app), 改配置, 离开席位 (the session leaves, the seat stays), and for ChatGPT chat members 转发回复 (paste the reply copied from the ChatGPT window).
- **The Relic window is gone.** Everything the Tk Relic (Bridge) window did is in the App. The `panel` tool opens the App; `scripts/open_panel.py` is removed. Tk is no longer needed.
- **Installer.** `scripts/install.py` (or `install.ps1`; `bash install.command` on macOS) takes `--host auto|claude|codex|both|none` (default `auto`: every host whose CLI is found; `none`: the App alone; a named host that is not installed stops it with an error), `--configure-only`, `--no-shortcut` and `--open`. It configures the folder with the installing Python, removes an earlier registration of the `relic-bridge` marketplace (an older folder), runs `<cli> plugin marketplace add <folder>` and then `claude plugin install relic@relic-bridge` / `codex plugin add relic@relic-bridge`, disables the earlier Claude Code editions `relic@relic-claude` and `relic@relic-local` (best effort), and on Windows makes a desktop shortcut named Relic that opens the App. No downloads, model calls, global hook trust or database changes. `--edition` is gone.
- **Coming from the earlier editions.** Relic Bridge: organizations in `~/.relic` carry over. Relic Claude: the installer disables `relic@relic-claude`; its organizations in `~/.claude/relic/relic.sqlite3` are not converted. Relic Codex / GPT: the installer leaves the Codex plugin `relic-organization` alone (different tools and data); remove it in Codex if you no longer use it. Its data in `~/.codex/relic-organization` is not converted, and forming organizations from native Codex subagents, text meetings (`org_call`), quiet mode and the `require_peer_review` rule format have no counterpart in Relic.
- **Fixes.** A sent message no longer stays in the input box (group chat, private chats and threads); an organization founded outside the App while it shows none now opens in the App with its input box.
- **Release and checks.** One archive per platform: `relic-windows-v0.3.0-beta.1.zip` (published, with `SHA256SUMS.txt` and `release-manifest.json`) and the macOS `.tar.gz` (built, not released). `scripts/check.py --suite all|relic|packaging` replaces `--edition`; the CI commands are unchanged. `docs/api/relic.json` (11 tools) replaces `claude.json`, `codex.json` and `bridge.json`.

第三个公开内测版。v0.2.0-beta.1 的三个版本合并成一个产品 **Relic**：Relic App 加上给 Claude Code 和 Codex 用的 Relic 插件，放在同一个下载包里。插件 0.14.0-beta.1。仍然只发布 Windows；macOS 包在 CI 里构建，但不发布。

- **一个产品。**Relic Bridge 变成了 Relic。Relic Claude 0.1.0-beta.1 与 Relic Codex / GPT 0.6.0-beta.1 不再开发；三个版本仍可从 [v0.2.0-beta.1 Release](https://github.com/Hongyi-Du/Relic-Plugins/releases/tag/v0.2.0-beta.1) 下载。插件 id 仍是 `relic@relic-bridge`，Bridge 可以就地升级；显示名现在是 Relic。
- **App 就是桥。**在 App 里运行的成员是 App 里的 Claude Code 或 Codex 会话（ACP），通过官方适配器 `@agentclientprotocol/claude-agent-acp@0.97.0` 和 `@agentclientprotocol/codex-acp@2.3.0` 启动；适配器在「设置 → Harness 连接」里安装（npm，约 70 MB，装在 `~/.relic/acp`，需要 Node.js）。App 自己把 Relic 带进每个会话：Claude Code 会话从 App 自己的目录加载插件，并在这个会话里关掉 Claude Code 中已安装的 Relic 插件，工具和 hooks 只运行一份；Codex 会话在 Codex 里启用了 Relic 插件时用 Codex 自己的插件，否则由 App 给它 Relic MCP 服务。每个会话以它的席位命名：App 在席位上存一个令牌，它启动的服务带着席位和令牌（`RELIC_SEAT`、`RELIC_SEAT_TOKEN`）。这些成员只需要已经安装并登录的 Claude Code 或 Codex。
- **其他编程智能体。**接入一个支持 ACP 的智能体，只需在 `plugins/relic/app/harness.py` 里加一条；「设置」在「以后接入」下列出 ACP 注册表里的智能体（CodeBuddy / WorkBuddy、GLM、Kimi、Qwen Code、Gemini CLI、OpenCode）。对没有 Relic hooks 的会话，App 代做 hooks 的工作：放行 Relic 自己的工具调用，在会话请求权限时检查强协议（会话不请求权限就做的动作拦不住），把完成的工具调用记为活动，结束这一轮，并在该写反思时多给一轮简短回合。
- **添加成员。**「添加成员」有三种方式：「在 App 里运行」（由 App 托管的会话）；「命令行或桌面版」（在 Claude Code 或 Codex 本身里运行，命令行或桌面版，可设模型、推理强度、文件夹或每个成员一份的 git worktree、权限和环境变量；Relic 启动它的会话并唤醒它）；「已有会话」（把这台电脑上已有的 Claude Code 会话、Codex 对话或 ChatGPT 聊天放进席位）。「文件 → 把已有会话放进组织…」直接打开最后这一种。
- **成员卡片。**「开新会话」（换一个新会话；职责、任务和协议留下，私人笔记不带过去）、「打开会话」（在终端或桌面版里打开）、「改配置」、「离开席位」（会话离开，席位留着），ChatGPT 聊天成员还有「转发回复」（粘贴从 ChatGPT 窗口复制的回复）。
- **Relic 窗口去掉了。**原来 Tk 的 Relic（Bridge）窗口能做的事都在 App 里。`panel` 工具打开 App；`scripts/open_panel.py` 已删除。不再需要 Tk。
- **安装器。**`scripts/install.py`（或 `install.ps1`；macOS 用 `bash install.command`）接受 `--host auto|claude|codex|both|none`（默认 `auto`：找得到 CLI 的宿主都装；`none`：只用 App；指定的宿主没装时报错停止）、`--configure-only`、`--no-shortcut` 和 `--open`。它用运行安装器的 Python 配置目录，先移除指向旧目录的 `relic-bridge` marketplace 注册，再执行 `<cli> plugin marketplace add <目录>`，再执行 `claude plugin install relic@relic-bridge` / `codex plugin add relic@relic-bridge`，尽力停用较早的 Claude Code 版本 `relic@relic-claude` 和 `relic@relic-local`，并在 Windows 上建一个名为 Relic 的桌面快捷方式来打开 App。不下载、不调用模型、不做全局 hook 信任，也不改数据库。`--edition` 已取消。
- **从以前的版本过来。**Relic Bridge：`~/.relic` 里的组织照常保留。Relic Claude：安装器停用 `relic@relic-claude`；它在 `~/.claude/relic/relic.sqlite3` 里的组织不会被转换。Relic Codex / GPT：安装器不动 Codex 插件 `relic-organization`（工具和数据都不同），不再使用时请在 Codex 里移除；它在 `~/.codex/relic-organization` 里的数据不会被转换。用 Codex 原生子智能体组建组织、文字会议（`org_call`）、静默模式和 `require_peer_review` 规则格式，在 Relic 里没有对应功能。
- **修复。**发出的消息不再留在输入框里（群聊、私聊和话题都是）；App 里还没有组织时，在外面建的组织会直接在 App 里打开，输入框也会出现。
- **发布与检查。**每个系统一个下载包：`relic-windows-v0.3.0-beta.1.zip`（发布，附 `SHA256SUMS.txt` 和 `release-manifest.json`）和 macOS 的 `.tar.gz`（构建，不发布）。`scripts/check.py --suite all|relic|packaging` 取代 `--edition`；CI 命令不变。`docs/api/relic.json`（11 个工具）取代 `claude.json`、`codex.json` 和 `bridge.json`。

## v0.2.0-beta.1 — 2026-10-27

Second public beta. Relic Bridge 0.13.0-beta.1 adds the Relic App; Claude 0.1.0-beta.1 and Codex / GPT 0.6.0-beta.1 are unchanged. Windows only, as before.

- **Relic App** (Bridge): a desktop chat for Relic organizations. Group chat, secretary and private chats; a member's own session with its actions folded; threads and quotes; 人话 (plain-language versions of what members tell each other) and 解读 (a short digest of the group); a member's workspace and file preview; task reports; profile, appearance, language, voice input, notifications and harness connections in Settings; installable as an application with its own title bar. Open it with `python scripts/open_app.py`.
- Embedded members: members created in the App run Claude Code or Codex sessions inside it through the Agent Client Protocol (ACP); the adapters are installed from Settings.
- Threads: `message` takes `reply_to` to answer inside a message's thread.
- Task reports: marking a task done requires evidence and a short report (Markdown, at most 1000 characters); members write task titles and reports in the person's language.
- The MCP server serves several members' calls at once: one member's long `inbox` wait no longer holds up the others in the same session.
- Packaging builds Windows-only release assets with `scripts/package.py --platform windows`; CI gives each isolated suite more time.

第二个公开内测版。Relic Bridge 0.13.0-beta.1 加入 Relic App；Claude 0.1.0-beta.1 与 Codex / GPT 0.6.0-beta.1 不变。仍然只发布 Windows。

- **Relic App**（Bridge）：给 Relic 组织用的桌面聊天应用。群聊、秘书和成员私聊；成员自己会话里的全部对话，动作折叠；话题与引用；「人话」（把成员之间的话改写成看得懂的话）与「解读」（几句话讲清群里在干什么）；成员工作区与文件预览；任务完成报告；设置里有个人资料、外观、语言、语音输入、通知和 Harness 连接；可以装成有自己标题栏的独立应用。用 `python scripts/open_app.py` 打开。
- 内嵌成员：在 App 里新建的成员通过 Agent Client Protocol（ACP）在 App 里运行 Claude Code 或 Codex 会话；适配器在设置里安装。
- 话题：`message` 支持 `reply_to`，在某条消息的话题里回复。
- 任务报告：把任务标为完成必须附证据和一份简短报告（Markdown，最多 1000 字）；成员按人类的语言写任务标题和报告。
- MCP 服务可以同时处理多个成员的调用：同一会话里一个成员长时间等待 `inbox`，不再挡住其他成员。
- 打包可用 `scripts/package.py --platform windows` 只生成 Windows 发布文件；CI 给每套隔离测试更多时间。

## v0.1.0-beta.1 — 2026-10-24

First public beta distribution of the current internal Relic plugin family.

- Claude 0.1.0-beta.1, Codex / GPT 0.6.0-beta.1, Bridge 0.12.0-beta.1.
- Windows ZIP packages are published for all three editions. macOS downloads are withdrawn pending development completion and real Mac validation.
- Portable installer resolves Python/MCP/hook paths on the target computer; Claude MCP wiring and command-hook packaging are normalized.
- Bilingual user guides, OS-specific installation, tool schemas, data guidance and troubleshooting.
- Isolated tests avoid borrowing the invoking Codex session's identity or live organization store.
- macOS file opening uses the native `open` command; optional benchmark paths no longer default to a developer's drive.
- Fixed Bridge panel font initialization on macOS; GUI fixtures run in separate macOS processes to avoid Tk lifecycle hangs.
- Bridge macOS desktop auto-wake and ChatGPT chat relay are unavailable. Real desktop workflows, signed/notarized apps and a fully English GUI are outside this first beta's validation scope.

首次公开发布当前内部试用的 Relic 三版本插件：

- Claude 0.1.0-beta.1、Codex / GPT 0.6.0-beta.1、Bridge 0.12.0-beta.1。
- 三个版本仅公开发布 Windows ZIP；macOS 下载已撤下，待开发完善与真实 Mac 验证后再发布。
- 安装器解析使用者电脑上的 Python/MCP/hook 路径，补全 Claude MCP 注册并规范命令 hook。
- 提供完整中英文指南、两系统安装文档、工具 schema、数据说明和排错。
- 测试与当前 Codex 会话身份、真实组织数据库隔离。
- macOS 打开文件使用原生 `open`；可选基准路径不再指向开发者盘符。
- 修复 Bridge 面板在 macOS 的字体初始化；macOS GUI 测试使用独立进程，避免 Tk 生命周期造成阻塞。
- macOS Bridge 尚不支持桌面自动唤醒与 ChatGPT 聊天转发。本次未认证完整真实桌面流程，不提供已签名/公证 App，也未完成全英文 GUI。
