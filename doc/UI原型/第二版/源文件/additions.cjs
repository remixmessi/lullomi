// 页码与作者的审核意见绑定，新增设计只在末尾追加。
module.exports = function additions({
  pages,
  setGroup,
  page,
  auth,
  head,
  top,
  globeNav,
  shell,
  studyHeader,
  studyCover,
  studyData,
  cover,
  face,
  landscape,
  bookBand,
  books,
  ch,
  cTitle,
  manuscript,
  oldletter,
  div,
  mut,
  bt,
  row,
  grid,
  box,
  stack,
  sub,
  h,
  t,
  p,
  quote,
  small,
  hr,
  gap,
  sp,
  push,
  f,
  tag,
  call,
  rail,
  tick,
  radio,
  mini,
  sect,
  steps,
  sel,
  field,
  sw,
  line,
  lines,
  stats,
  tabs,
  table,
  folio,
  para,
  arr,
  down,
  pad,
  more,
  I,
  jump,
  B,
  A,
}) {
  const section = setGroup;
  const check = (id, goal) => {
    const x = pages.at(-1);
    if (+x.id !== id) throw Error("页码错位 " + id);
    x.goal = goal;
  };
  const shot = (id, name, goal, content) => {
    page(name, content);
    check(id, goal);
  };
  const gate = (id, title, goal, desc, body) => {
    auth(title, desc, body);
    check(id, goal);
  };
  const nav = (id, label, icon = "") => jump(id, I(icon) + label);
  const btn = (id, label, icon = "", style = "") =>
    B(label, icon, style).replace("<div ", '<div data-goto="' + id + '" ');
  const act = (id, label, icon = "", style = "") =>
    btn(id, label, icon, "primary " + style);
  const back = (id, label) => nav(id, label, "arrow-left");
  const wide = (title, desc, tools, body, crumb = "作品书架/雾港") =>
    top(crumb) + div("shelf extension", head(title, tools, desc) + body);
  const pair = (a, b, w = "1.36fr 1fr") => grid(leaf(a), leaf(b, "tinted"), w);
  const leaf = (content, c = "") => div("box leaf " + c, content);
  const intro = (section, title, detail, action = "") =>
    div(
      "bookBand shortBand",
      landscape() +
        div(
          "bandtype",
          mini("bookmark", section) +
            "<h1>" +
            title +
            "</h1>" +
            p(detail) +
            action,
        ),
    );
  const passage = (...ps) => div("passage", para(ps));
  const warning = (text) => div("caution", I("circle-alert") + f(text));
  const finalRow = (...content) => div("leafFoot", bt(...content));
  const ref = (num, title, version) =>
    row(div("folio", pad(num)), f(t(title) + mut(version)));
  const form = (label, value, height = 86) => field(label, value, "", height);
  const creds =
    field("用户名", "author-example", "user-round") +
    field("密码", "••••••••••••", "eye-off") +
    field("确认密码", "••••••••••••", "eye-off");
  const login = back(1, "返回登录");
  section("注册与连接");
  gate(
    102,
    "用用户名注册",
    "没有邮箱时，是否知道如何找回密码？",
    "本站开放注册，不要求验证邮箱。",
    creds +
      call(
        "创建账号后请保存一次性恢复码。没有验证过的邮箱时，可用它重置密码。",
        "key-round",
      ) +
      gap +
      act(106, "创建账号", "", "full") +
      gap +
      login,
  );
  shot(
    103,
    "站点 · 邀请码",
    "能辨别哪些邀请码仍有效，以及谁能撤销吗？",
    shell(
      "注册与验证",
      head(
        "邀请码",
        back(61, "注册与验证"),
        "仅邀请码注册　·　每枚邀请码只能创建一个账号",
      ) +
        grid(
          box(
            sect("签发邀请码"),
            field("备注", "第二批试读作者"),
            sel("有效期", "7 天"),
            line("注册后验证邮箱", "跟随当前站点设置", tag("已关闭", 0)),
            gap,
            A("生成邀请码", "plus"),
          ),
          box(
            sect("新邀请码", tag("未使用")),
            div("codeStrip", "DEMO · READ · ONLY"),
            gap,
            mut("邀请码仅在签发后完整显示一次。请单独交给受邀作者。"),
            gap,
            bt(
              B("复制邀请码", "copy"),
              nav(104, "预览兑换页面", "arrow-up-right"),
            ),
          ),
        ) +
        gap +
        sect("最近签发", nav(105, "查看关闭注册时的提示")) +
        table("1.5fr 1fr 1fr 1fr .85fr", "备注|尾号|有效期|状态|操作", [
          ["第二批试读作者", "•••• ONLY", "7 天", tag("未使用"), B("撤销")],
          [
            "首批作者",
            "•••• DEMO",
            "已核销",
            tag("已兑换", 0),
            mut("不可重复使用"),
          ],
        ]),
      "admin",
    ),
  );
  gate(
    104,
    "凭邀请码注册",
    "能否确认邀请码的有效状态和核销时机？",
    "当前站点仅限受邀作者注册。",
    field("邀请码", "DEMO · READ · ONLY", "check") +
      creds +
      act(106, "兑换并创建账号", "", "full") +
      sp +
      small("注册成功后邀请码失效。本站未开启邮箱验证。") +
      gap +
      login,
  );
  gate(
    105,
    "本站已关闭注册",
    "关闭注册后，已有账号是否仍然容易登录？",
    "暂时无法自助创建新账号。",
    call(
      "已有账号仍可登录和找回密码。如需开通账号，请联系站点管理员。",
      "lock-keyhole",
    ) +
      gap +
      act(1, "前往登录", "arrow-right", "full") +
      gap +
      nav(107, "使用一次性恢复码", "key-round"),
  );
  gate(
    106,
    "保存一次性恢复码",
    "能看清恢复码的保存和失效提示吗？",
    "请把它保存在与登录密码分开的安全位置。",
    div("codeStrip", "DEMO – SAVE – ONCE") +
      sp +
      bt(small("示例 · 仅本次可见"), B("复制", "copy")) +
      gap +
      warning(
        "恢复码只能使用一次。用过或重新生成后，这一枚就会失效。请勿发送给他人。",
      ) +
      gap +
      row(tick(), "我已单独保存恢复码") +
      gap +
      act(6, "进入书架", "arrow-right", "full"),
  );
  gate(
    107,
    "使用恢复码找回",
    "恢复失败时，是否知道该怎样继续？",
    "通过用户名和一次性恢复码设置新密码。",
    field("用户名", "author-example", "user-round") +
      field("恢复码", "••••　••••　••••", "key-round") +
      field("新密码", "••••••••••••", "eye-off") +
      warning(
        "无法验证，请核对用户名和恢复码。用过或已换发的恢复码无法再次使用。",
      ) +
      gap +
      act(1, "重置密码并返回登录", "", "full") +
      sp +
      small("重置成功后，原恢复码与旧登录会话同时失效。") +
      gap +
      login,
  );
  shot(
    108,
    "私有模型 · 地址待核准",
    "能看出哪些内容尚未发送，以及恢复连接需要谁授权吗？",
    shell(
      "模型管理",
      head(
        "核对模型服务地址",
        back(35, "连接设置"),
        "本地服务　·　地址已变更",
      ) +
        grid(
          box(
            sect("新的连接目标", tag("等待核准", 0)),
            field("服务地址", "https://model.home.example/v1", "link"),
            grid(sel("协议", "OpenAI 兼容"), field("模型", "writer-local")),
            field("个人密钥", "••••••••••••••••", "eye-off"),
            warning(
              "站点尚未核准此私有服务。连接测试已暂停，没有向新地址发送密钥或书稿。",
            ),
            gap,
            bt(nav(35, "选择其他连接"), btn(35, "返回修改地址", "pencil")),
          ),
          leaf(
            sect("发送前检查") +
              lines([
                [
                  "站点允许访问",
                  "私有目标由部署者逐个核准",
                  tag("待核准", 0),
                  "server",
                ],
                [
                  "本人确认地址",
                  "更换目标后需要再次授权",
                  tag("待确认", 0),
                  "user-round",
                ],
                [
                  "作品允许外发",
                  "正式调用前按作品检查",
                  tag("尚未执行", 0),
                  "book-open",
                ],
              ]) +
              hr +
              call(
                "测试只使用示例文字。重试和备用连接也会检查目标，价格未知仍可使用。",
                "shield-check",
              ) +
              gap +
              nav(14, "返回写作台", "pen-line"),
            "tinted",
          ),
          "1.15fr 1fr",
        ),
    ),
  );

  section("恢复与稿件保护");
  const recovery = (id, title, goal, desc, cols) =>
    shot(
      id,
      title,
      goal,
      wide(
        title,
        desc,
        back(6, "返回书架"),
        steps("选择作品包|校验内容|恢复为新书", 1) + cols,
        "作品书架/恢复作品包",
      ),
    );
  recovery(
    109,
    "从作品包恢复为新书",
    "能区分新书恢复和回退已有书吗？",
    "从本机选择的完整作品包　·　雾港.zip",
    pair(
      row(
        cover(0, 95),
        f(
          h("雾港") +
            sp +
            mut("作者个人备份　·　13 章　·　32,486 字") +
            sp +
            tag("文件校验通过", 1, "check"),
        ),
      ) +
        hr +
        sect("包内内容") +
        lines([
          [
            "正文与版本",
            "13 章，含 11 章定稿和历史修订",
            tag("可恢复"),
            "book-open",
          ],
          ["人物、设定与大纲", "按新作品重建相互引用", tag("可恢复"), "users"],
          [
            "批注与记忆依据",
            "保留来源版本与段落位置",
            tag("可恢复"),
            "bookmark",
          ],
        ]) +
        finalRow(mut("仅写入当前账号"), btn(110, "重选作品包", "upload")),
      sect("创建独立副本") +
        field("恢复后的书名", "雾港") +
        call("若已有同名书，将保留原书并另建副本。也可以先改名。", "copy") +
        gap +
        t("恢复后需重新确认") +
        sp +
        mini("blocks", "模型连接与外发权限") +
        sp +
        mini("feather", "个人素材和文风授权") +
        gap +
        mut("不恢复凭据，不重启历史任务。") +
        finalRow(back(6, "取消"), act(7, "恢复为新书", "book-plus")),
    ),
  );
  recovery(
    110,
    "作品包校验失败",
    "校验失败时能确认原书无变化并重新选择文件吗？",
    "雾港.zip　·　文件不完整",
    pair(
      sect("有 2 项需要处理", tag("未写入", 0)) +
        lines([
          [
            "正文及章节目录",
            "清单中 13 章均可读取",
            tag("已通过"),
            "book-open",
          ],
          ["人物附件", "一张图片与清单校验值不符", tag("内容变化", 0), "image"],
          [
            "记忆来源",
            "缺少引用的第 11 章历史版本",
            tag("文件缺失", 0),
            "history",
          ],
        ]) +
        gap +
        warning("没有创建新作品。书架上原有的同名作品保持原样。"),
      sect("重新选择备份") +
        passage("请从原设备重新导出完整作品包，或选择一个较早的备份。") +
        hr +
        mut("如果只剩下 TXT 或 Markdown 原稿，可以从「导入旧稿」继续写作。") +
        finalRow(nav(11, "导入旧稿"), act(109, "另选作品包", "upload")),
    ),
  );
  const book = (id, title, goal, desc, actions, body) =>
    shot(id, title, goal, wide(title, desc, actions, body));
  book(
    111,
    "核对本机稿件",
    "回执丢失后，能否看出为什么只会出现一章？",
    "雾港　·　个人设备已重新连接",
    back(23, "离线写作"),
    intro(
      "本机保护",
      "第十三章　夜渡",
      "已找到上次提交的新章，正文核对通过。",
    ) +
      gap +
      pair(
        sect("刚刚同步", tag("1 章待处理", 0)) +
          lines([
            [
              ch(13),
              "首次回执丢失，服务端已找到同一章",
              tag("已同步"),
              "cloud-check",
            ],
            [
              ch(12),
              "另一台设备改过正文，两份稿件已保留",
              nav(22, "对照合并"),
              "columns-2",
            ],
          ]) +
          gap +
          call(
            "本机新章已对应到原来的章节，不会重复创建。同步不重发 AI 请求。",
            "check",
          ),
        sect("本机副本") +
          mut(
            "确认同步前请保留浏览器数据。若目标卷已删除，可重新选择分卷或单独导出。",
          ) +
          gap +
          nav(112, "目标卷已移除时", "folder-open") +
          finalRow(btn(57, "设备与离线"), act(14, "返回写作台", "pen-line")),
      ),
  );
  book(
    112,
    "离线新章 · 重新选卷",
    "原卷已删除时，能否保留本机稿并改选归属？",
    "雾港　·　新章尚未在服务器创建",
    back(111, "同步情况"),
    pair(
      bt(
        ref(13, "夜渡", "本机新章　·　296 字"),
        tag("仅本机", 0, "cloud-off"),
      ) +
        hr +
        passage(
          "林渊上船的时候，才发现那张票没有被收走。",
          "“留着吧。”沈岚说。",
          "船已经开了。水面上浮着两排灯，一排向他们迎过来，一排渐渐沉到水底。",
        ) +
        finalRow(mut("本机草稿已保留"), B("导出本机稿", "download")),
      sect("原分卷已被移除") +
        warning("无法写入原来的分卷。确认前不会新建卷，也不会清除本机内容。") +
        gap +
        sel("保存到", "第一卷　潮声") +
        sel("位置", "第 12 章「码头」之后") +
        call("再次提交会先查找同一章，确认未创建才写入。", "shield-check") +
        finalRow(nav(57, "暂留本机"), act(14, "确认并同步", "cloud-upload")),
    ),
  );
  book(
    113,
    "重新定位批注与书签",
    "原文重复或已删时，能否对照旧位置再重新关联？",
    "第 12 章　码头　·　修订稿 R9",
    back(83, "返回批注"),
    grid(
      leaf(
        sect("还需定位 2 处", tag("已跟随 1 处")) +
          line(
            "批注　·　旧制服",
            "原第 8 段 → 当前第 9 段",
            tag("已跟随"),
            "message-square",
          ) +
          line(
            "书签　·　电台杂音",
            "当前有 2 段相似文字",
            tag("待定位", 0),
            "bookmark",
          ) +
          line(
            "批注　·　栈桥的灯",
            "原段落已删除",
            nav(24, "查看原版"),
            "message-square",
          ) +
          hr +
          t("书签原文　·　R7 第 4 段") +
          quote(manuscript[3]) +
          mut("不确定时可暂时保留原位置。"),
        "tinted",
      ),
      leaf(
        sect("关联到当前版本", tag("R9")) +
          row(radio(1), t("第 5 段　·　栈桥")) +
          passage(
            "那声音隔着水面，忽远忽近，像从一台<mark>受潮的收音机</mark>里传出来的。",
          ) +
          hr +
          row(radio(0), t("第 10 段　·　长椅")) +
          passage("她怀里抱着一台<mark>受潮的收音机</mark>。") +
          gap +
          nav(14, "去正文重新选择一句", "text-cursor-input") +
          finalRow(nav(83, "保留原位置"), act(83, "关联到第 5 段", "link")),
      ),
      "1fr 1.36fr",
    ),
  );

  section("卷章整理与批量修改");
  const directory = back(114, "卷章管理");
  const guard = call(
    "提交时核对目录和稿件版本，创建快照。已发布版本、历史与锁定段落保留。",
    "shield-check",
  );
  const changes = (id, title, goal, desc, body) =>
    book(id, title, goal, desc, directory, body);
  book(
    114,
    "卷章管理",
    "拆合、批量调整与补导旧稿的入口是否好找？",
    "雾港　·　第一卷　潮声　/　13 章",
    row(
      btn(118, "追加旧稿", "file-plus-2"),
      btn(119, "跨章替换", "replace"),
      act(14, "返回写作台", "pen-line"),
    ),
    grid(
      leaf(
        bt(
          h("第一卷　潮声"),
          row(tag("已选 2 章"), B("调整顺序", "list-ordered")),
        ) +
          sp +
          [9, 10, 11, 12, 13]
            .map((n) =>
              div(
                "tocLine",
                I("grip-vertical") +
                  tick(n >= 12) +
                  div("folio", pad(n)) +
                  f(
                    t(cTitle[n - 1]) +
                      small(
                        n === 13
                          ? "296 字 · 草稿"
                          : n === 12
                            ? "1,274 字 · 修订稿"
                            : "已定稿",
                      ),
                  ) +
                  tag("正文", 0) +
                  more,
              ),
            )
            .join("") +
          finalRow(
            B("新建分卷", "folder-plus"),
            nav(121, "最近的修改", "history"),
          ),
      ),
      leaf(
        sect("整理选中章节") +
          bt(
            btn(115, "拆分「码头」", "scissors"),
            btn(116, "合并两章", "combine"),
          ) +
          hr +
          sel("移至分卷", "第二卷　回声") +
          grid(sel("章节类型", "正文"), sel("排列方式", "保持相对顺序")) +
          field("批量改名规则", "第 {卷内序号} 章　{原题}") +
          mut(
            "可切换为序章、正文、番外或后记。显示编号变化不会改动章节身份。",
          ) +
          finalRow(
            nav(24, "历史快照"),
            act(117, "预览批量调整", "arrow-right"),
          ),
        "tinted",
      ),
      "1.42fr 1fr",
    ),
  );
  changes(
    115,
    "拆分章节",
    "分界前后文字、新章标题和引用变化能否看清？",
    "第 12 章　码头　·　修订稿 R7",
    pair(
      ref(12, "码头", "原稿　·　1,274 字") +
        hr +
        passage(...manuscript.slice(3, 6)) +
        div("cutMark", I("scissors") + "在第 7 段前拆开") +
        passage(...manuscript.slice(6, 9)),
      sect("拆分后", tag("2 篇草稿")) +
        field("保留在原章　·　684 字", "码头") +
        field("新章　·　590 字", "长椅上的女人") +
        line(
          "原第 13 章「夜渡」",
          "顺延至第 14 章",
          tag("身份不变"),
          "list-ordered",
        ) +
        line(
          "1 条批注随段落移动",
          "另有 1 处书签需要核对",
          nav(113, "查看位置"),
          "bookmark",
        ) +
        gap +
        guard +
        finalRow(nav(114, "取消"), act(114, "保存快照并拆分", "scissors")),
    ),
  );
  changes(
    116,
    "合并章节",
    "合并顺序和两章原稿的保留方式明确吗？",
    "第一卷　潮声　·　相邻的两章",
    pair(
      ref(12, "码头", "修订稿 R7 · 末尾") +
        passage(...manuscript.slice(-3)) +
        div("cutMark", I("combine") + "保留一行空白") +
        ref(13, "夜渡", "草稿 R1 · 开头") +
        passage(
          "林渊上船的时候，才发现那张票没有被收走。",
          "“留着吧。”沈岚说。",
        ),
      sect("合并到第 12 章") +
        field("新标题", "码头夜渡") +
        sel("接续顺序", "码头在前，夜渡在后") +
        line(
          "合并后约 1,570 字",
          "两份原稿可从操作前快照找回",
          tag("修订稿", 0),
          "files",
        ) +
        line(
          "原章和段落引用",
          "保留旧版，建立新旧段落对应关系",
          nav(113, "核对"),
          "link",
        ) +
        gap +
        guard +
        finalRow(nav(114, "取消"), act(114, "保存快照并合并", "combine")),
    ),
  );
  changes(
    117,
    "批量调整预览",
    "能否预判跨卷后，章号和发布顺序有哪些变化？",
    "雾港　·　移动、排序与改名",
    steps("选择章节|预览变化|保存快照并应用", 1) +
      pair(
        sect("第一卷　潮声", tag("移出 2 章", 0)) +
          row(
            ref(12, "码头", "正文　·　R7"),
            push,
            ref(13, "夜渡", "正文　·　R1"),
          ) +
          hr +
          mini("arrow-down", "移到第二卷卷首，按原顺序重新编号") +
          gap +
          sect("第二卷　回声", tag("移入 2 章")) +
          line(
            "第 1 章　码头",
            "原第 12 章　·　正文",
            tag("改名"),
            "file-pen-line",
          ) +
          line(
            "第 2 章　夜渡",
            "原第 13 章　·　正文",
            tag("改名"),
            "file-pen-line",
          ) +
          gap +
          guard,
        sect("还需核对") +
          lines([
            [
              "伏笔和角色所知",
              "按新顺序核对 2 条引用",
              nav(29, "看来源"),
              "history",
            ],
            ["批注与书签", "随原章移动，保留原位置", tag("3 处"), "bookmark"],
            [
              "连载顺序",
              "需复核正文队列",
              nav(125, "查看队列"),
              "list-ordered",
            ],
          ]) +
          gap +
          mut("已发布章节不重新计入库存。") +
          finalRow(nav(114, "返回修改"), act(114, "应用到 2 章", "check")),
      ),
  );
  changes(
    118,
    "追加旧稿",
    "重名时能否自主选定目标修订稿，也能只补导两章？",
    "雾港 · 补稿.md　/　原书 13 章　·　本次文件 5 章",
    steps("选择文件|对照目录与正文|确认追加", 1) +
      table(
        "1.05fr 1.2fr 1.35fr 1fr .75fr",
        "文件章节|书中可能对应的章节|不同之处|本次处理|查看",
        [
          [
            "旧信",
            "第 11 章　旧信",
            "正文完全相同",
            row("跳过", down),
            nav(24, "看原稿"),
          ],
          [
            "码头",
            "第 12 章　码头",
            "同名，末段不同",
            row("仅对比", down),
            nav(18, "对照差异"),
          ],
          [
            "夜渡 · 修订",
            row("第 13 章　夜渡", down),
            "已手动指定目标",
            row("写入修订稿", down),
            nav(24, "看版本"),
          ],
          ["白雾", "未匹配", "新章节", row("新增", down), B("预览")],
          ["回声", "未匹配", "新章节", row("新增", down), B("预览")],
        ],
      ) +
      gap +
      call(
        "只想补导两章？将「夜渡 · 修订」改为跳过。重名不会自动覆盖，写入修订稿仍保留原定稿。",
        "info",
      ) +
      gap +
      bt(
        mut("新增 2 章　·　修订 1 章　·　不写入 2 章"),
        row(btn(114, "取消"), act(114, "备份并导入 3 章", "upload")),
      ),
  );
  const replacement = (n, context, chosen, locked = false) =>
    div(
      "matchRow",
      row(
        locked ? I("lock-keyhole") : tick(chosen),
        f(t(ch(n)) + quote(context)),
        locked
          ? tag("锁定 · 已排除", 0)
          : tag(chosen ? "将替换" : "保留原文", chosen),
      ),
    );
  changes(
    119,
    "跨章节查找与替换",
    "能逐项确认替换位置，并看出哪些原文受保护吗？",
    "第一卷　潮声　·　只检查当前草稿",
    grid(
      leaf(
        sect("替换范围") +
          sel("卷章", "第一卷　·　第 7 至 12 章") +
          field("查找", "船票", "search") +
          field("替换为", "旧船票") +
          bt("精确匹配", sw()) +
          hr +
          call(
            "排除历史、回收站、未采纳候选与锁定段。定稿和已发布稿保持原样。",
            "lock-keyhole",
          ) +
          finalRow(nav(84, "只替换本章"), nav(121, "操作记录", "history")),
        "tinted",
      ),
      leaf(
        sect("逐处核对", tag("4 处匹配　·　已选 2 处")) +
          replacement(
            7,
            "他把一张<del>船票</del><ins>旧船票</ins>夹进潮汐表。",
            1,
          ) +
          replacement(
            11,
            "信纸里还有半张<del>船票</del><ins>旧船票</ins>。",
            1,
          ) +
          replacement(12, "林渊把<mark>船票</mark>翻过来。", 0, true) +
          replacement(12, "膝盖上还压着一摞<mark>船票</mark>。", 0) +
          finalRow(mut("将创建操作前快照"), act(121, "确认替换 2 处", "check")),
      ),
      "1fr 1.66fr",
    ),
  );
  changes(
    120,
    "版本变化 · 整批暂停",
    "其中一章发生冲突时，能否判断其他章节有没有被改动？",
    "跨章替换　·　第 11 章在另一台设备上有修改",
    warning("本次未写入任何改动。第 7 章也保持原样，请重新核对第 11 章。") +
      gap +
      pair(
        sect("第十一章　旧信", tag("草稿变更", 0)) +
          t("上次预览　·　R7") +
          passage("信纸里还有半张<mark>船票</mark>。") +
          hr +
          t("服务器当前稿　·　R8") +
          passage("信纸里还夹着半张<mark>船票</mark>，日期这一栏被人撕掉了。") +
          finalRow(nav(24, "查看版本", "history"), mut("两版均保留")),
        sect("重新检查 2 章") +
          line(ch(7), "原位置未变化", tag("可保留选择"), "check") +
          line(ch(11), "旧选区失效", tag("待重选", 0), "file-pen-line") +
          gap +
          call(
            "重新预览只更新候选位置。再次确认前不会替换正文。",
            "scan-search",
          ) +
          finalRow(nav(114, "取消"), act(119, "重新预览", "refresh-cw")),
      ),
  );
  changes(
    121,
    "批量修改记录与撤销",
    "撤销范围、操作前快照和后续编辑保护是否清楚？",
    "雾港　·　最近一次跨章替换已完成",
    pair(
      sect("已替换 2 处", tag("已保存", 1, "cloud-check")) +
        ref(7, "潮汐表", "草稿 R3 → R4") +
        quote("他把一张<ins>旧船票</ins>夹进潮汐表。") +
        hr +
        ref(11, "旧信", "草稿 R7 → R8") +
        quote("信纸里还有半张<ins>旧船票</ins>。") +
        finalRow(nav(24, "查看操作前快照", "history"), nav(119, "继续查找")),
      sect("撤销这次替换") +
        line(
          "仅恢复选中的 2 处",
          "其他章节和历史版本保持原样",
          tag("可撤销"),
          "undo-2",
        ) +
        gap +
        mut("若有新的编辑，先比对版本。撤销不会直接覆盖后续手写内容。") +
        gap +
        nav(120, "查看此前的版本冲突", "columns-2") +
        finalRow(nav(114, "保留改动"), act(114, "撤销这次替换", "undo-2")),
    ),
  );

  section("章节交接");
  const handoffFacts = lines([
    [
      "林渊　·　栈桥尽头",
      "旧船票仍在手里，右手擦伤未处理",
      nav(29, "第 6 段"),
      "map-pin",
    ],
    ["沈岚　·　长椅旁", "把一张船票按在长椅上", nav(29, "第 10 段"), "ticket"],
    ["停航的年份", "林渊提到十七年前，日期还需核对", tag("未解", 0), "flag"],
  ]);
  book(
    122,
    "整理章节交接",
    "手填、复用同版拾遗和额外调用模型的区别清楚吗？",
    "第 12 章　码头　·　定稿 R8 已保存",
    row(back(67, "回看终审"), btn(7, "稍后再写")),
    pair(
      sect("本章回顾", tag("已复用拾遗 · R8")) +
        bt(
          row(radio(0), "手动填写", radio(1), "复用同版结果"),
          nav(29, "核对来源", "history"),
        ) +
        gap +
        form(
          "本章摘要",
          "林渊认出了船票上的笔迹。在旧码头，沈岚递来另一张票，提醒他看清日期。",
        ) +
        t("人物、物品与伏笔") +
        handoffFacts +
        gap +
        call(
          "复用已有结果不产生新调用。补写的事实需先送审，交接未完成也不影响定稿。",
          "book-open-check",
        ),
      sect("下章怎么写", tag("仅作计划", 0)) +
        form("章末悬念", "两张票的日期，究竟相差几年？", 70) +
        form("下一章的切入点", "先让林渊把两张票并排放在舷窗下。") +
        t("留给自己的待办") +
        sp +
        row(tick(0), "找回铜钥匙，回扣第七章") +
        sp +
        row(tick(0), "检查右手伤是否影响开锁") +
        hr +
        B("另外请 AI 提建议 · 先预览输入", "sparkles") +
        finalRow(nav(7, "只存手记"), act(123, "保存交接", "bookmark")),
    ),
  );
  book(
    123,
    "上章回顾",
    "能分清已经发生、尚未解决和准备写的内容吗？",
    "雾港　·　第 13 章「夜渡」写作前",
    row(nav(122, "编辑交接", "pencil"), btn(14, "返回写作台", "pen-line")),
    intro(
      "第十二章　·　码头　/　定稿 R8",
      "“你仔细看看日期。”",
      "沈岚把一张船票按在了长椅上。",
    ) +
      gap +
      pair(
        sect("已经发生", nav(29, "查看依据", "book-open")) +
          passage("林渊在码头遇见沈岚。她让他再看看日期。") +
          bt("已解决　·　岸上的人是谁", tag("沈岚")) +
          handoffFacts,
        sect("夜渡　·　作者手记", tag("计划", 0)) +
          quote("先让林渊把两张票并排放在舷窗下。") +
          sp +
          row(tick(0), "找回铜钥匙") +
          sp +
          row(tick(0), "检查右手伤是否影响开锁") +
          gap +
          call(
            "勾选待办只更新计划，不写入故事事实，也不会生成下一章。",
            "pen-line",
          ) +
          finalRow(
            nav(124, "检查版本", "history"),
            nav(122, "整理手记", "notebook-pen"),
          ),
      ),
  );
  book(
    124,
    "交接依据已换版",
    "能看出哪些旧事实会停用，哪些作者手记仍可保留吗？",
    "第 12 章　码头　·　生效定稿 R9",
    back(123, "回顾记录"),
    warning(
      "原交接来自定稿 R8。旧摘要和人物状态已停用，下一章不会引用这些内容。",
    ) +
      gap +
      pair(
        sect("变动的原文", nav(24, "对照两版", "columns-2")) +
          bt(t("原定稿　·　R8"), tag("只读", 0)) +
          passage("女人从那摞船票里抽出一张，轻轻按在长椅上。") +
          hr +
          bt(t("新定稿　·　R9"), tag("当前")) +
          passage("女人合上票夹，只把手里的<mark>铜钥匙</mark>递给他。") +
          finalRow(mut("原始版本保留"), nav(29, "核对物品去向")),
        sect("保留的作者手记") +
          quote("先让林渊把两张票并排放在舷窗下。") +
          line(
            "找回铜钥匙",
            "与新定稿可能重复",
            tag("待复核", 0),
            "key-round",
          ) +
          line(
            "检查右手伤是否影响开锁",
            "保留原待办",
            tag("手记"),
            "pen-line",
          ) +
          gap +
          mut("手动改写或复用新定稿的拾遗结果，不会自动重跑分析。") +
          finalRow(nav(7, "稍后处理"), act(122, "重新整理", "notebook-pen")),
      ),
  );
  section("连载与读者预览");
  const serial = (id, name, goal, content) =>
    shot(
      id,
      name,
      goal,
      globeNav("创作数据") + div("shelf extension", content),
    );
  serial(
    125,
    "正文发布队列",
    "能否一眼看出库存有 4 章却只能连续更新 1 天的原因？",
    head(
      "正文发布队列",
      row(
        back(49, "存稿管理"),
        btn(114, "调整章序", "list-ordered"),
        act(126, "读者预览", "book-open"),
      ),
      "雾港　·　第一卷　潮声　/　日更 2 章　·　已发第 1 至 4 章",
    ) +
      stats([
        ["下一应发", "第 5 章", "无风带"],
        ["总库存", "4 章", "库存折算 2 天"],
        ["连续可发", "2 章", "第 5、6 章"],
        ["可连续更新", "1 天", "第 7 章尚未定稿"],
      ]) +
      grid(
        leaf(
          sect("正文顺序", tag("番外单列", 0)) +
            [5, 6, 7, 8, 9]
              .map((n) =>
                div(
                  "tocLine" + (n === 7 ? " breakAt" : ""),
                  div("folio", pad(n)) +
                    f(
                      t(cTitle[n - 1]) +
                        small(
                          n === 7 ? "修订中　·　首个缺口" : "已定稿　·　未发布",
                        ),
                    ) +
                    (n === 7
                      ? nav(14, "继续写", "pen-line")
                      : n === 5
                        ? nav(126, "预览并复制", "book-open")
                        : tag(n === 6 ? "接续可发" : "缺口之后", n === 6)),
                ),
              )
              .join(""),
        ),
        leaf(
          sect("下一章", nav(127, "手动登记", "check")) +
            row(
              cover(0, 74),
              f(h("无风带") + sp + mut("第 5 章　·　定稿 R3")),
            ) +
            passage("海面一丝风也没有。码头上所有的旗，却同时朝西倒了下去。") +
            warning("第 7 章还在写。即使先发第 8 章，也不能补上这里的缺口。") +
            finalRow(
              nav(48, "修改日更目标"),
              act(126, "连读上章结尾", "arrow-right"),
            ),
          "tinted",
        ),
        "1.4fr 1fr",
      ),
  );
  const story5 = [
    "海面一丝风也没有。码头上所有的旗，却同时朝西倒了下去。",
    "林渊听见那台收音机又响了。",
    "这一次，里面没有人说话。只有浪头一下下撞着铁皮，撞了十二下，停了。",
    "他抬起头。信号塔上的钟正指着十一点五十九分。",
    "“还差一分钟。”值夜的人说。",
    "林渊把收音机贴到耳边。",
    "一分钟后，他听见自己的声音，从海上很远的地方传了回来。",
  ];
  serial(
    126,
    "读者预览 · 章节连读",
    "上章与本章的界限是否清楚？复制会带入哪些文字？",
    bt(
      row(back(125, "发布队列"), mut("雾港　·　读者预览")),
      row(B("复制本章纯正文", "copy"), act(127, "登记已发布", "check")),
    ) +
      gap +
      div(
        "readerSheet",
        bt(mini("book-open", "上章结尾　·　第四章　收音机"), mut("已发布版")) +
          quote("“风要停了。”值夜的人把收音机放在了窗台上。") +
          div("cutMark", "第五章") +
          h("无风带") +
          passage(...story5) +
          bt(
            small("定稿 R3　·　" + story5.join("").length + " 字"),
            small("复制仅包含本章正文，不含标题和上章结尾。"),
          ),
      ),
  );
  serial(
    127,
    "手动登记发布",
    "能否确认登记的是实际发布的版本，且不会向外投稿？",
    head("登记已发布", back(126, "读者预览"), "只记录你已在平台完成的发布") +
      pair(
        row(
          cover(0, 95),
          f(
            t("雾港　·　第一卷　潮声") +
              sp +
              h("第五章　无风带") +
              sp +
              tag("定稿 R3"),
          ),
        ) +
          hr +
          passage(story5[0], story5[1], story5[2]) +
          finalRow(
            nav(126, "核对完整正文", "book-open"),
            mut("复制正文不会改变发布状态"),
          ),
        sect("发布信息") +
          field("平台或渠道", "个人连载专栏") +
          sel("实际发布版本", "R3　·　已核对") +
          field("发布时间　·　站点时区", "2026-12-19　20:00", "calendar-days") +
          call(
            "保存后总库存剩 3 章，连续可发 1 章。不会登录平台或自动投稿。",
            "shield-check",
          ) +
          finalRow(nav(125, "取消"), A("保存发布记录", "check")),
      ),
  );
  section("全书问答");
  const q = "沈岚知道那封旧信是谁寄的吗？";
  const questionSource = (n) =>
    row(tag("截至第 " + n + " 章"), tag("沈岚所知", 0), tag("仅本书定稿", 0));
  book(
    128,
    "问这本书",
    "提问前能否控制截止章节、角色视角和实际发送范围？",
    "雾港　·　全书搜索",
    back(33, "原文搜索"),
    intro(
      "角色视角　·　沈岚",
      "她此时知道多少？",
      "检索范围截至所选章节，包含该章。",
    ) +
      gap +
      pair(
        sect("我的问题", tag("只读")) +
          form("向《雾港》提问", q, 85) +
          grid(sel("截止章节（含本章）", ch(11)), sel("谁知道的事", "沈岚")) +
          row(radio(1), "角色视角", radio(0), "读者视角") +
          finalRow(
            nav(33, "不使用模型，查原文"),
            act(129, "查找证据并提问", "messages-square"),
          ),
        sect("本次发送") +
          line(
            "第 1 至 11 章",
            "仅检索本角色可见的定稿与依据",
            tag("已限定"),
            "book-open",
          ) +
          line(
            "个人写作连接",
            "model.example.com　·　writer-example",
            nav(35, "更改"),
            "blocks",
          ) +
          gap +
          call(
            "只发送问题和命中片段。排除后文、其他作品与拆书原文。金额未知，用量照常记录。",
            "shield-check",
          ) +
          gap +
          nav(130, "改查截至第 12 章的结果", "history"),
      ),
  );
  for (const known of [false, true]) {
    const n = known ? 12 : 11;
    book(
      known ? 130 : 129,
      known ? "问答 · 原文证据" : "问答 · 暂时无法确认",
      "能否区分角色亲自听到的事实和读者掌握的信息？",
      "雾港　·　" + q,
      back(128, "调整提问范围"),
      questionSource(n) +
        gap +
        pair(
          sect(
            known ? "沈岚已经知道" : "暂时无法确认",
            tag(known ? "有直接证据" : "证据不足", known),
          ) +
            passage(
              known
                ? "在码头，林渊亲口告诉沈岚，寄信人是他父亲。沈岚复述了这个身份。"
                : "截至第十一章，能确认沈岚见过信封。没有找到她读过署名或听人说起寄信人的段落。",
            ) +
            hr +
            t(known ? "仍未确认的事" : "还缺什么证据") +
            passage(
              known
                ? "她是否在这段对话之前就已知道，现有依据无法说明。"
                : "需要她亲自看到落款，或有人当面向她说明。仅凭她见过信封，无法确定她知道寄信人。",
            ) +
            finalRow(
              nav(
                known ? 129 : 130,
                known ? "回看截至第 11 章" : "查看截至第 12 章的记录",
                "history",
              ),
              btn(34, "另存私人笔记", "notebook-pen"),
            ),
          sect("原文核对", tag("定稿 " + (known ? "R10" : "R7"))) +
            ref(n, cTitle[n - 1], known ? "第 12 至 14 段" : "第 18 至 19 段") +
            hr +
            passage(
              ...(known
                ? [
                    "林渊把信递给沈岚。",
                    "“<mark>是我父亲寄来的。</mark>”",
                    "“你父亲？”沈岚重复了一遍。",
                  ]
                : [
                    "柜台前，沈岚只看见一只<mark>封着红蜡的信封</mark>。",
                    "林渊把信揣回大衣，转身出了门。",
                  ]),
            ) +
            gap +
            call(
              "问答不更改正文和记忆。保存笔记后仅本人可见。",
              "lock-keyhole",
            ) +
            finalRow(nav(24, "核对版本"), nav(33, "继续搜原文", "search")),
          "1.12fr 1fr",
        ),
    );
  }

  section("拆书模板与写法复用");
  const research = (id, title, goal, actions, body) =>
    shot(
      id,
      "拆书 · " + title,
      goal,
      globeNav("创作资源") +
        div("shelf study", studyHeader(title, actions) + body),
    );
  const reports = back(131, "历次报告");
  research(
    131,
    "历次报告",
    "能否识别同一本书不同原稿版本、选章范围与未完成部分？",
    row(
      btn(132, "分析模板", "sliders-horizontal"),
      act(89, "新建分析", "plus"),
    ),
    bt(
      row(B("全部版本", "chevron-down"), B("全部范围", "chevron-down")),
      mini("history", "回看历史结果不调用模型"),
    ) +
      gap +
      table(
        "1.1fr .85fr 1.1fr 1.4fr 1fr .8fr 1fr",
        "分析时间|原书版本|选择范围|分析内容|完成章节|状态|报告",
        [
          [
            "12 月 19 日",
            "第 3 版",
            "第 1、5 章",
            "章末钩子 · v2",
            "2 / 2",
            tag("已完成"),
            nav(134, "看结论", "arrow-up-right"),
          ],
          [
            "12 月 18 日",
            "第 3 版",
            "全书",
            "六项基础分析",
            "6 / 6",
            tag("已完成"),
            nav(91, "报告总览", "arrow-up-right"),
          ],
          [
            "12 月 16 日",
            "第 2 版",
            "全书",
            "六项基础分析",
            "4 / 6",
            tag("有缺口", 0),
            nav(101, "部分报告", "arrow-up-right"),
          ],
          [
            "12 月 12 日",
            "第 1 版",
            "第 1、5 章",
            "写作手法",
            "2 / 2",
            tag("已完成"),
            nav(100, "选章报告", "arrow-up-right"),
          ],
        ],
      ) +
      gap +
      call(
        "每次分析都保留当时的分章和问题。回看旧报告不会改变当前版本，也不会自动补齐缺失的章节。",
        "book-open",
      ) +
      gap +
      back(87, "我的拆书"),
  );
  const hook = "每个章末提出了什么问题？在所选章节里，隔了几章才得到回答？";
  const method =
    "让人物在段尾做一件违反日常习惯的小事。下一次相遇时用一个反向动作回应，给读者留出自己猜测的时间。";
  research(
    132,
    "自定义分析模板",
    "可以同时选择常用维度、写自己的问题并保存后复用吗？",
    reports,
    grid(
      leaf(
        sect("选择研究角度", tag("可多选")) +
          ["章末钩子", "黄金三章", "爽点与情绪", "金手指", "升级节奏", "对白"]
            .map((a, i) =>
              row(
                tick(i === 0),
                f(
                  t(a) +
                    small(
                      [
                        "提问、延迟与兑现",
                        "开篇承诺与冲突",
                        "铺垫、释放与余韵",
                        "优势、限制与代价",
                        "成长节点的间隔",
                        "区分人物语气",
                      ][i],
                    ),
                ),
              ),
            )
            .join(hr) +
          sp +
          nav(89, "返回六项基础分析", "book-open"),
        "tinted",
      ),
      leaf(
        sect("编辑维度", tag("个人模板 · v2")) +
          grid(
            field("模板名称", "章末钩子"),
            sel("输出格式", "逐章对照　·　附原句"),
          ) +
          form("我想知道", hook) +
          form(
            "回答示例",
            "第一章抛出问题，第三章得到答案。若未选中对应章节，写明「范围内未见兑现」。",
            98,
          ) +
          row(tick(), "保存为新版本，保留旧版报告") +
          finalRow(nav(131, "取消"), act(133, "保存模板并选章", "arrow-right")),
      ),
      "0.8fr 1.5fr",
    ),
  );
  research(
    133,
    "自定义分析确认",
    "能看清模板版本、发送的章节、排除的内容及费用状态吗？",
    back(132, "编辑模板"),
    pair(
      sect("章末钩子　·　v2", tag("个人模板")) +
        passage(hook) +
        bt(t("手动选章　·　原书第 3 版"), nav(99, "更改章节", "list-ordered")) +
        gap +
        div(
          "pickChapters",
          ["问路", "听水", "青石桥", "借火", "认亲", "回山"]
            .map((s, i) =>
              div(
                "studyChapter" + ([0, 4].includes(i) ? " chosen" : ""),
                tick([0, 4].includes(i)) +
                  f(t(s) + small("第 " + (i + 1) + " 章")),
              ),
            )
            .join(""),
        ) +
        hr +
        call(
          "只判断所选两章。即使全书已有报告，也不会借用包含未选章节的摘要。",
          "shield-check",
        ),
      sect("发送前确认") +
        sel("个人模型", "阅读分析　·　reader-01") +
        mut("model.example.com") +
        hr +
        bt("发送原文", t("第 1、5 章　·　6,516 字")) +
        gap +
        bt("模型费用", t("未知")) +
        gap +
        mut(
          "发送所选章的正文、分章摘要、模板问题和回答示例。仅统计实际用量。",
        ) +
        finalRow(nav(131, "取消"), act(134, "确认分析 2 章", "book-open")),
    ),
  );
  research(
    134,
    "章末钩子 · 选章报告",
    "能把原文、推断和未覆盖的情节分开理解吗？",
    reports,
    grid(
      div(
        "studyPaper reading",
        bt(tag("只分析第 1、5 章"), mut("模板 v2　·　原书第 3 版")) +
          h("为什么不肯收船钱？") +
          p("第一章，艄公把她的船钱单独收进衣袋。第五章，他推回了船钱。") +
          warning("范围内未见兑现。中间三章未选，无法计算答案出现的间隔。") +
          gap +
          t("阅读推断") +
          p(
            "两次收钱的动作相反，暗示两人的关系可能发生了变化。仅凭动作还不能确认原因。",
          ) +
          finalRow(
            nav(98, "摘成笔记", "notebook-pen"),
            act(135, "整理成写法", "feather"),
          ),
      ),
      div(
        "studyPaper excerpt",
        bt(tag("原文证据", 0), mut("2 个片段")) +
          h("问路") +
          p(
            "旁人的铜钱都落进木匣。轮到阿照，他把那一枚<mark>单独收进了衣袋</mark>。",
          ) +
          hr +
          h("认亲") +
          p(
            "这回他把<mark>船钱推了回来</mark>。阿照盯着他手背上那块和自己一模一样的胎记。",
          ) +
          hr +
          t("练习建议") +
          sp +
          mut("写两次相似的见面，只改变交钱时的动作，观察读者能猜到什么。"),
      ),
    ),
  );
  research(
    135,
    "摘编为文风候选",
    "能否确认只保存自己整理的方法，且此时没有授权任何作品？",
    back(134, "返回报告"),
    pair(
      sect("用自己的话整理", tag("私人草稿")) +
        field("写法名称", "用反常动作留悬念") +
        form("我的写法", method, 136) +
        row(
          tag("场景收束"),
          tag("动作"),
          tag("留白"),
          nav(40, "我的文风", "feather"),
        ) +
        hr +
        mut("从空白开始撰写。右侧的原书信息只供核对，不会随写法一起保存。") +
        finalRow(
          btn(98, "只摘成笔记", "notebook-pen"),
          act(136, "存为待审偏好", "arrow-right"),
        ),
      sect("核对来源") +
        row(
          studyCover(76),
          f(h("渡山人") + sp + mut("第 1、5 章　·　章末钩子 v2")),
        ) +
        gap +
        quote("用一前一后的动作变化，让读者重新理解第一次见面。") +
        gap +
        t("哪些内容会被保留？") +
        sp +
        call(
          "仅保存左侧写法和私人来源标记。原文、人物、设定和报告留在拆书库。",
          "lock-keyhole",
        ) +
        gap +
        mut("待审偏好不会自动进入任何作品。"),
    ),
  );
  shot(
    136,
    "审核文风与适用范围",
    "可以逐字确认模型将收到的写法，以及它只在哪本书的哪些场景生效吗？",
    shell(
      "文风管理",
      head(
        "审核文风偏好",
        back(135, "继续编辑"),
        "用反常动作留悬念　·　来自个人摘编",
      ) +
        pair(
          sect("将用于写作的内容", tag("待审核", 0)) +
            passage(method) +
            hr +
            t("不随偏好发送") +
            line(
              "参考书正文与报告",
              "仅本人可以在拆书库中对读",
              tag("排除", 0),
              "book-open",
            ) +
            line(
              "角色、地名与世界观",
              "不写入作品设定与长期记忆",
              tag("排除", 0),
              "globe",
            ) +
            finalRow(nav(134, "回看来源"), nav(40, "保留待审")),
          sect("应用范围") +
            sel("指定作品", "雾港") +
            sel("文风档案", "克制叙事") +
            sel("适用场景", "章节收尾") +
            row(tick(), "仅允许在以上作品和场景使用") +
            gap +
            call("其他作品不生效。可以随时在文风管理中撤销。", "shield-check") +
            finalRow(nav(40, "拒绝"), act(40, "确认并授权", "check")),
          "1.22fr 1fr",
        ),
    ),
  );

  section("个人数据与任务");
  const personal = (id, title, goal, subtitle, actions, body) =>
    shot(
      id,
      title,
      goal,
      shell("账号资料", head(title, actions, subtitle) + body, "prefs"),
    );
  const account = back(137, "个人空间");
  personal(
    137,
    "个人空间与数据",
    "容量、迁移、恢复和注销入口是否容易找到？",
    "当前账号　·　服务器存储",
    back(54, "账号资料"),
    grid(
      leaf(
        sect("已用空间", tag("单个文件 ≤ 50 MB", 0)) +
          row(div("big", "2.4 GB"), mut("共 10 GB")) +
          rail(24) +
          gap +
          lines([
            ["作品与附件", "6 本作品，含稿件历史", "1.1 GB", "book-open"],
            ["素材与笔记", "图片、文档与个人摘编", "0.7 GB", "notebook-pen"],
            ["拆书库", "参考书、分章和分析报告", "0.5 GB", "book-marked"],
            ["其他资料", "个人资源与导出文件", "0.1 GB", "files"],
          ]) +
          finalRow(
            nav(142, "查看任务排队原因", "list-checks"),
            nav(58, "用量与费用"),
          ),
      ),
      leaf(
        sect("导出与恢复") +
          line(
            "导出个人空间",
            "选择作品包与个人资料包",
            nav(138, "选择内容"),
            "download",
          ) +
          line(
            "恢复个人资料",
            "先检查同名项和来源",
            nav(139, "选择文件"),
            "upload",
          ) +
          line(
            "恢复整本作品",
            "创建一本新书",
            nav(109, "选择作品包"),
            "book-plus",
          ) +
          hr +
          t("账号管理") +
          sp +
          mut("注销前可查看未同步稿件、受影响的数据和备份保留期。") +
          gap +
          btn(140, "查看注销影响", "user-round-minus") +
          finalRow(nav(57, "本机数据"), nav(54, "账号安全")),
        "tinted",
      ),
      "1.05fr 1fr",
    ),
  );
  personal(
    138,
    "导出个人空间",
    "能否辨别两种包的内容，以及哪些隐私数据默认排除？",
    "两种文件分开生成，可单独恢复",
    account,
    grid(
      leaf(
        sect("作品包", tag("已选 1 本")) +
          row(
            tick(),
            cover(0, 65),
            f(h("雾港") + small("正文、修订、批注、设定及引用")),
          ) +
          hr +
          row(tick(0), cover(1, 52), f(t("青山以北") + small("未选择"))) +
          gap +
          nav(5, "查看其他 4 本作品", "library") +
          hr +
          mut("每部作品单独打包，保留版本关系。作品包不含拆书库。") +
          gap +
          call(
            "所有包都排除模型密钥、会话、恢复码和账号权限。请妥善保存下载文件。",
            "lock-keyhole",
          ),
      ),
      leaf(
        sect("个人资料包", tick()) +
          [
            "个人素材与笔记",
            "拆书报告与分析模板",
            "文风与写作偏好",
            "智能体、技能和工作流",
            "私人审核记录",
          ]
            .map((a) => row(tick(), a))
            .join(sp) +
          hr +
          row(tick(0), t("另含拆书原件")) +
          sp +
          mut(
            "默认不附原件和完整分章。缺少原件时仍能阅读报告，无法进行原文对读。",
          ) +
          finalRow(nav(139, "恢复资料"), act(44, "生成 2 个文件", "download")),
        "tinted",
      ),
    ),
  );
  personal(
    139,
    "恢复个人资料",
    "能否理解缺少原件或遇到同名资料时会发生什么？",
    "个人资料包.zip　·　文件校验通过",
    account,
    steps("选择文件|检查依赖|恢复副本", 1) +
      table("1.3fr 1.1fr 1.85fr 1fr", "资料|检查结果|恢复后的状态|处理方式", [
        [
          "个人素材与笔记",
          tag("同名 1 项", 0),
          "原有笔记保留，增加带副本标记的新笔记",
          row("另存副本", down),
        ],
        [
          "渡山人 · 4 份报告",
          tag("缺少原件", 0),
          "可以阅读报告，原文对读停用",
          row("仅恢复报告", down),
        ],
        [
          "克制叙事 · 文风",
          tag("需授权", 0),
          "适用作品和场景需要重新确认",
          "恢复为待审",
        ],
        [
          "智能体、技能和工作流",
          tag("需重新绑定", 0),
          "不恢复密钥，不运行历史任务",
          "恢复配置",
        ],
        ["审核记录和偏好", tag("已通过"), "仅在当前账号内可见", "恢复副本"],
      ]) +
      gap +
      call(
        "不会覆盖现有资料或授予外发权限。需要恢复整本小说时，请另选作品包。",
        "shield-check",
      ) +
      gap +
      bt(
        nav(109, "去恢复作品包"),
        row(btn(137, "取消"), act(137, "确认恢复副本", "check")),
      ),
  );
  personal(
    140,
    "注销影响预览",
    "确认前能否知道该先保护哪些文件，以及哪些副本不会立刻消失？",
    "请先核对个人资料与设备，再决定是否注销。",
    account,
    warning(
      "本机还有 2 章未同步。请先导出或同步。本页只预览，尚未删除任何内容。",
    ) +
      gap +
      grid(
        leaf(
          sect("将失去访问权限") +
            lines([
              [
                "作品和全部稿件版本",
                "6 本作品，含回收站与附件",
                nav(138, "导出"),
                "book-open",
              ],
              [
                "个人素材、笔记和拆书",
                "含参考书原件与分析报告",
                nav(138, "导出"),
                "files",
              ],
              [
                "个人模型与创作工具",
                "密钥、文风、智能体、技能和工作流",
                tag("清除", 0),
                "blocks",
              ],
              [
                "后台任务和下载链接",
                "停止排队任务，撤销链接与会话",
                nav(44, "核对"),
                "list-checks",
              ],
            ]) +
            gap +
            nav(57, "处理本机稿件", "cloud-off"),
        ),
        leaf(
          sect("副本与保留期") +
            t("站点备份") +
            sp +
            mut(
              "当前策略保留日备份 14 天、周备份 8 周、月备份 6 个月。到期轮换，恢复时保持账号注销。",
            ) +
            hr +
            t("设备与已下载文件") +
            sp +
            mut(
              "请检查其他设备的离线稿件。服务器无法删除已下载的副本，已发给模型的请求无法撤回。",
            ) +
            finalRow(btn(137, "取消"), btn(141, "继续验证身份", "arrow-right")),
          "tinted",
        ),
        "1.2fr 1fr",
      ),
  );
  personal(
    141,
    "注销账号 · 二次验证",
    "能否区分取消和最终注销，并在操作前再次核对身份？",
    "当前账号　·　author-example",
    back(140, "返回影响预览"),
    pair(
      sect("重新验证身份") +
        field("当前登录密码", "••••••••••••", "eye-off") +
        field("输入用户名确认", "author-example", "user-round") +
        row(tick(), "我已核对设备，单独保存了需要保留的稿件。") +
        gap +
        row(tick(), "我理解注销后无法再登录或下载原有文件。") +
        gap +
        warning(
          "确认后立即撤销会话和下载权限，停止任务并开始清理。此操作无法撤销。",
        ) +
        finalRow(
          btn(137, "取消并保留账号"),
          B("确认注销账号", "user-round-minus", "lastAction"),
        ),
      sect("最后核对") +
        line("本机离线稿件", "已单独导出 2 章", nav(57, "检查"), "download") +
        line(
          "作品与个人资料",
          "6 本书及全部个人资源",
          nav(138, "再导出"),
          "book-open",
        ) +
        hr +
        mut(
          "若数据在验证期间发生变化，将返回影响预览。验证失败或取消不会删除数据。",
        ) +
        gap +
        nav(140, "查看备份保留期", "history"),
      "1.29fr 1fr",
    ),
  );
  shot(
    142,
    "排队原因与任务恢复",
    "能否分清等待并发、可以单项重试和必须先核对调用的情况？",
    shell(
      "任务中心",
      head(
        "排队与恢复",
        back(44, "全部任务"),
        "只显示本人任务　·　并发限制与 AI 费用独立",
      ) +
        grid(
          leaf(
            sect("等待执行", tag("已排队")) +
              ref(12, "码头", "雾港　·　人物一致性复核") +
              hr +
              t("为什么还没开始？") +
              passage(
                "站点的 3 个执行位置都在使用中。释放位置后，系统会继续这项已授权的检查。",
              ) +
              bt(mut("最近检查　14:32"), mini("clock", "暂未调用模型")) +
              gap +
              call("无需重复提交。费用未知不会影响排队或执行。", "info") +
              finalRow(B("取消排队"), btn(44, "回到任务中心", "list-checks")),
          ),
          leaf(
            sect("需要处理的任务") +
              t("渡山人　·　第 4 章分析失败") +
              sp +
              mut("读取分段时中断。保留已完成的结果，只补这一章。") +
              sp +
              btn(90, "只重试第 4 章", "refresh-cw") +
              hr +
              t("雾港　·　明鉴审核") +
              sp +
              mut(
                "请求已发出，服务中断，尚未收到回执。先检查调用状态，避免重复发送。",
              ) +
              sp +
              btn(46, "核对调用状态", "scan-search") +
              finalRow(nav(137, "服务器空间"), nav(58, "查看统计")),
            "tinted",
          ),
        ),
    ),
  );
};
