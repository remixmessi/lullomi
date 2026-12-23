const fs = require("fs"),
  { chromium } = require("playwright-core"),
  path = require("path");
const out = path.resolve(__dirname, ".."),
  img = out + "/设计图";
fs.mkdirSync(img, { recursive: true });
const icons = {};
function I(n) {
  if (!n) return "";
  if (!icons[n]) {
    let f = require.resolve("lucide-static/icons/" + n + ".svg");
    icons[n] = fs
      .readFileSync(f, "utf8")
      .split("<svg")
      .pop()
      .replace(/^/, "<svg");
  }
  return icons[n];
}
const B = (s, i = "", c = "") => `<div class="btn ${c}">${I(i)}${s}</div>`,
  A = (s, i = "", c = "") => B(s, i, "primary " + c),
  l = (s, i = "") => `<a>${I(i)}${s}</a>`,
  div = (c, s, sty = "") => `<div class="${c}" style="${sty}">${s}</div>`,
  row = (...s) => div("row", s.join("")),
  bt = (...s) => div("between", s.join("")),
  stack = (...s) => div("stack", s.join("")),
  grid = (a, b, w = "1fr 1fr") =>
    div("grid", a + b, `grid-template-columns:${w}`),
  box = (...s) => div("box", s.join("")),
  sub = (...s) => div("sub", s.join("")),
  tag = (s, on = 1, i = "") =>
    `<span class="tag ${on ? "live" : ""}">${I(i)}${s}</span>`,
  small = (s) => `<small>${s}</small>`,
  mut = (s) => div("mut", s),
  h = (s) => `<h2>${s}</h2>`,
  t = (s) => `<h3>${s}</h3>`,
  p = (s) => `<p>${s}</p>`,
  quote = (s) => div("quote", s),
  gap = div("gap", ""),
  hr = div("hr", ""),
  sp = div("blank", ""),
  push = div("push", ""),
  vr = div("vr", ""),
  sq = (i) => div("sq", I(i)),
  sw = (on = 1) => div("switch " + (on ? "on" : ""), ""),
  tick = (on = 1) => div("tick " + (on ? "on" : ""), on ? I("check") : ""),
  radio = (on) => div("radio " + (on ? "on" : ""), ""),
  tool = (i, s) => div("tool", I(i) + s),
  mini = (i, s) => div("mini", I(i) + s),
  call = (s, i = "info", g = 0) =>
    div("call " + (g ? "gray" : ""), I(i) + div("fill", s)),
  tabs = (s, n = 0, r = "") =>
    div(
      "tabs",
      s
        .split("|")
        .map((x, i) => div("tab " + (n == i ? "on" : ""), x))
        .join("") + (r ? div("push", r) : ""),
    ),
  search = (s, w = 245) => div("field search", I("search") + s, `width:${w}px`),
  rail = (w) => div("rail", `<i style="width:${w}%"></i>`),
  field = (s, v, i = "", height = 0) =>
    div(
      "formrow",
      (s ? div("label", s) : "") +
        div(
          "field " + (height ? "area" : ""),
          div("fill", v) + I(i),
          height ? `height:${height}px` : "",
        ),
    ),
  sel = (s, v) => field(s, v, "chevron-down"),
  line = (a, b = "", c = "", i = "", e = 0) =>
    div(
      e ? "entry " + (e === 2 ? "selected" : "") : "line",
      (i ? sq(i) : "") + div("fill", `<b>${a}</b>` + (b ? small(b) : "")) + c,
    ),
  lines = (a) => a.map((z) => line(...z)).join(""),
  stats = (a) =>
    div(
      "stats",
      a
        .map(([x, y, z], i) =>
          div(
            "stat",
            mut(x) + div("big " + (!i ? "blue" : ""), y) + (z ? small(z) : ""),
          ),
        )
        .join(""),
    ),
  table = (w, heads, rows) =>
    div(
      "list",
      [heads.split("|"), ...rows]
        .map((r, i) =>
          div(
            "tr " + (i ? "" : "th"),
            r.map((c) => div("", c)).join(""),
            `grid-template-columns:${w}`,
          ),
        )
        .join(""),
    ),
  cap = (s) => div("caption", s),
  nav = (i, s, on = 0, tail = "") =>
    div("nav " + (on ? "on" : ""), I(i) + s + (tail ? div("push", tail) : "")),
  steps = (s, n) =>
    div(
      "steps",
      s
        .split("|")
        .map((x, i) =>
          div(
            "step " + (i <= n ? "on" : ""),
            div("ball", i < n ? I("check") : i + 1) + x,
          ),
        )
        .join("<i></i>"),
    ),
  sect = (s, r = "") => bt(h(s), r) + sp,
  folio = (n, text, info) =>
    div(
      "chapter",
      div("folio", n) + div("fill", t(text) + (info ? mut(info) : "")),
    ),
  more = I("ellipsis"),
  arr = I("chevron-right"),
  down = I("chevron-down"),
  pad = (n) => String(n).padStart(2, "0"),
  num = (n) => div("num", n),
  f = (s) => div("fill", s),
  para = (a) => a.map(p).join(""),
  many = (n, fn) => Array.from({ length: n }, (_, i) => fn(i)).join("");

const stamp = `<svg viewBox="0 0 44 44" fill="currentColor"><path d="M21 36C19 26 11 18 3 17L4 31C11 31 17 33 21 36ZM23 36C29 32 34 31 40 31L42 16C32 17 24 26 23 36Z"/><path d="M21 31Q21 19 34 12Q32 7 35 3Q22 6 20 17Q17 11 10 9L11 17Q19 22 21 31"/><circle cx="12" cy="4.8" r="2.7" fill="#c66b3d"/></svg>`;
const logo = () => div("logo", stamp + "Lullomi");
const books = [
  "雾港",
  "青山以北",
  "第九次潮汐",
  "冬日来信",
  "盲区",
  "远航日志",
];
function cover(i = 0, w = 126, txt = 1) {
  return div(
    "cover edition c" + i,
    txt ? `<span>${books[i]}</span>` : "",
    `width:${w}px;height:${w * 1.48}px;background-position:${[0, 50, 100][i % 3]}% ${i < 3 ? 0 : 100}%;font-size:${w * (i === 0 ? 0.212 : i === 4 ? 0.196 : i === 2 ? 0.123 : 0.144)}px`,
  );
}
const landscape = () => div("landscape", "");
const globeNav = (active = "作品书架") =>
  div(
    "top global",
    logo() +
      div(
        "globalLinks",
        [
          [5, "作品书架"],
          [34, "创作资源"],
          [48, "创作数据"],
          [35, "AI 工具"],
        ]
          .map(
            ([n, label]) =>
              `<a class="${active === label ? "current" : ""}" data-goto="${n}">${label}</a>`,
          )
          .join(""),
      ) +
      push +
      tool("search", "搜索") +
      vr +
      tool("list-checks", "任务") +
      I("bell") +
      div("av portrait", ""),
  );
const tocBook = () =>
  div("book", cover(0, 39, 0) + f(t("雾港") + small("悬疑 · 连载中")) + down);
const gauge = (a = "950") =>
  div(
    "gauge row",
    div("meter", I("feather")) +
      div("", small("今日写作") + div("daily", `<b>${a}</b> / 2,000 字`)),
  );

const pages = [];
let group = "账号与书架";
function page(name, s, goal = "") {
  pages.push({ id: pad(pages.length + 1), name, group, goal, s });
}
const menu = [
    "library 作品书架",
    "files 创作资源",
    "chart-no-axes-combined 创作数据",
    "list-checks 任务中心",
    "bell 通知",
    "@AI 工具",
    "blocks 模型管理",
    "bot 智能体",
    "sparkles 技能中心",
    "workflow 工作流",
    "feather 文风管理",
    "@个人",
    "trash-2 回收站",
    "settings 个人设置",
  ],
  story = [
    "layout-dashboard 作品概览",
    "square-pen 写作台",
    "@故事资料",
    "list-tree 故事大纲",
    "users 人物档案",
    "globe 世界观",
    "flag 伏笔管理",
    "history 记忆与来源",
    "@稿件",
    "book-open-check 审稿中心",
    "scan-text 旧稿分析",
    "git-branch 版本与快照",
    "download 导出与备份",
    "settings 作品设置",
  ],
  admin = [
    "layout-dashboard 运行概览",
    "users 账号管理",
    "shield-check 注册与验证",
    "package-check 公共资源审核",
    "database-backup 备份与恢复",
    "settings-2 运行配置",
    "scroll-text 操作日志",
  ],
  prefs = [
    "user-round 账号资料",
    "sliders-horizontal 写作偏好",
    "sparkles AI 自动调用",
    "monitor-smartphone 设备与离线",
    "calculator 用量与费用",
  ];
const navs = (a, on) =>
  a
    .map((x) =>
      x[0] == "@"
        ? cap(x.slice(1))
        : nav(
            ...[x.split(" ")[0], x.slice(x.indexOf(" ") + 1)],
            x.endsWith(" " + on),
          ),
    )
    .join("");

function top(path = "", tools = "") {
  const parts = path.split("/");
  return div(
    "top",
    logo() +
      div(
        "row crumbs",
        parts
          .map((x, i) =>
            i === 0 && x === "雾港" ? '<a data-goto="7">雾港</a>' : x,
          )
          .join(I("chevron-right")),
      ) +
      push +
      (tools ||
        tool("search", "搜索") +
          vr +
          tool("list-checks", "任务") +
          I("bell") +
          div("av portrait", "")),
  );
}
function shell(active, content, type = "") {
  const is = story.some((x) => x.endsWith(" " + active)),
    home = active === "作品书架",
    sys = type === "admin",
    pref = type === "prefs",
    ai = menu.slice(6, 11).some((x) => x.endsWith(" " + active));
  const section = sys
    ? "站点管理"
    : pref
      ? "个人设置"
      : is
        ? "雾港"
        : ai
          ? "AI 工具"
          : active;
  if (home) return globeNav() + div("main foyer", content);
  const choices = sys
    ? admin
    : pref
      ? prefs
      : is
        ? story
        : ai
          ? menu.slice(6, 11)
          : menu.slice(0, 5).concat(menu.slice(11, 13));
  const side =
    (is
      ? tocBook()
      : div(
          "sidehead",
          section === "AI 工具"
            ? "AI 工具"
            : sys || pref
              ? section
              : "个人空间",
        )) +
    navs(choices, active) +
    push +
    (is || sys || pref
      ? nav("arrow-left", "返回书架")
      : nav("settings", "个人设置") + nav("shield", "站点管理"));
  return (
    (is
      ? top("作品书架/雾港")
      : sys || pref
        ? top(section)
        : globeNav(section)) +
    div("body", div("side newside", side) + div("main", content))
  );
}

const head = (s, tools = "", desc = "") =>
    div(
      "heading between",
      div("", `<h1>${s}</h1>` + (desc ? p(desc) : "")) + row(tools),
    ),
  screen = (name, active, content, type = "", goal = "") =>
    page(name, shell(active, content, type), goal);

function auth(title, desc, content) {
  page(
    title,
    div(
      "auth",
      div(
        "authArt",
        logo() +
          div(
            "frontispiece",
            `<h1>AI 小说创作工作台</h1>` + p("从第一章，到下一卷。"),
          ),
      ) + div("authForm", `<h1>${title}</h1>` + sp + mut(desc) + gap + content),
    ),
  );
}

const devices =
  bt(row(radio(1), "个人设备"), row(radio(0), "共享设备")) +
  sp +
  small("共享设备退出后会清除本机书稿。") +
  gap;
auth(
  "登录",
  "继续创作，或从旧稿接着写。",
  field("用户名或邮箱", mut("输入用户名或邮箱"), "user-round") +
    field("密码", mut("输入密码"), "eye-off") +
    devices +
    bt(row(tick(0), "保持登录"), l("忘记密码？")) +
    gap +
    A("登录", "", "full") +
    gap +
    row("还没有账号？", l("注册账号", "arrow-right")),
);
auth(
  "注册账号",
  "在当前站点创建个人写作空间。",
  field("用户名", "") +
    field("邮箱", mut("用于验证和找回密码")) +
    field("密码", "", "eye-off") +
    field("确认密码", "", "eye-off") +
    A("注册并验证邮箱", "", "full") +
    gap +
    l("返回登录", "arrow-left"),
);
auth(
  "验证邮箱",
  "验证邮件已发送至你的邮箱。打开邮件中的链接完成验证。",
  call("未收到邮件？请检查垃圾邮件，或修改注册邮箱。", "mail") +
    gap +
    A("重新发送验证邮件", "", "full") +
    gap +
    bt(l("修改邮箱"), l("返回登录")),
);
auth(
  "找回密码",
  "输入注册时已验证的邮箱，接收密码重置链接。",
  field("邮箱", mut("输入邮箱地址"), "mail") +
    A("发送重置链接", "", "full") +
    gap +
    bt(l("返回登录", "arrow-left"), l("使用恢复码", "key-round")),
);

const lib = "作品书架",
  write = A("继续写作", "pen-line"),
  newbook = A("新建作品", "plus"),
  imports = B("导入旧稿", "upload");
const bookBand = () =>
  div(
    "bookBand",
    landscape() +
      div(
        "bandtype",
        mini("bookmark", "上次写到") +
          row("<h1>雾港</h1>", vr, "第十二章　码头") +
          p("“这班船，十七年前就停了。”他说。") +
          row(write, l("作品概览", "arrow-up-right")),
      ),
  );
const shelfBooks = books
  .map(
    (book, i) =>
      `<article ${i === 0 ? 'data-goto="7"' : ""}>${cover(i, 166)}${bt(t(book), more)}${mut(["第 12 章 · 码头", "第 08 章 · 月台", "第 21 章 · 余震", "第一卷 · 待细化", "第 01 章 · 走廊", "第 36 章 · 陆地"][i])}</article>`,
  )
  .join("");
page(
  "作品书架",
  globeNav() +
    div(
      "shelf",
      bookBand() +
        div(
          "shelfTop",
          row(
            "<h2>我的作品</h2>",
            div("filterBooks", "全部 6" + down),
            tool("arrow-down-wide-narrow", "最近编辑"),
          ) + row(imports, newbook),
        ) +
        div("bookgrid", shelfBooks) +
        div(
          "shelffoot",
          tool("cloud-check", "当前设备已同步") +
            vr +
            l("管理备份", "database") +
            vr +
            l("回收站", "trash-2") +
            push +
            mini("feather", "今日写作　950 / 2,000 字") +
            rail(47.5),
        ),
    ),
  "上次停笔的位置是否清楚？新书和旧稿入口是否容易找到？",
);
page(
  "空书架",
  globeNav() +
    div(
      "shelf",
      div(
        "bookBand vacant",
        landscape() +
          div(
            "bandtype",
            mini("library", "作品书架") +
              "<h1>从一本书开始</h1>" +
              p("写下第一章，或把以前的书稿带到这里。") +
              row(newbook, imports, l("恢复作品包", "archive-restore")),
          ),
      ) +
        gap +
        gap +
        h("选择起点") +
        gap +
        div(
          "grid three",
          [
            ["pen-line", "自由创作", "只填书名，打开第一章。", 8],
            [
              "messages-square",
              "灵感策划",
              "从一句想法开始，整理人物与大纲。",
              10,
            ],
            ["file-text", "接续旧稿", "预览分章结果，导入后即可修改。", 11],
          ]
            .map(
              ([i, s, d, n]) =>
                `<div data-goto="${n}" class="box">${sq(i) + gap + h(s) + sp + mut(d) + gap + l("开始", "arrow-right")}</div>`,
            )
            .join(""),
        ),
    ),
);

const cTitle = [
    "旧航线",
    "灯塔的影子",
    "来客",
    "收音机",
    "无风带",
    "迟到的船",
    "潮汐表",
    "缺口",
    "空船",
    "夜班",
    "旧信",
    "码头",
    "夜渡",
  ],
  ch = (n) => `第 ${n} 章　${cTitle[n - 1]}`;

screen(
  "作品概览",
  "作品概览",
  div(
    "bookBand bookHome",
    landscape() +
      div(
        "bandtype",
        mini("bookmark", "第一卷 · 潮声") +
          "<h1>第十二章　码头</h1>" +
          p("“这班船，十七年前就停了。”他说。") +
          row(write, l("上章回顾", "book-open"), mini("cloud-check", "已同步")),
      ),
  ) +
    gap +
    grid(
      div(
        "recent",
        bt(
          h("章节手稿"),
          row(l("卷章管理", "list-ordered"), l("查看大纲", "list-tree")),
        ) +
          sp +
          [
            ["12", "码头", "雨刚停，栈桥上只剩一盏灯。", "修订稿"],
            [
              "11",
              "旧信",
              "拆信时，林渊才发现封口用的不是胶水，是一层很薄的蜡。",
              "已定稿",
            ],
            ["10", "夜班", "凌晨两点，信号台的玻璃上映出第二张脸。", "已定稿"],
            [
              "09",
              "空船",
              "等最后一艘船靠岸，他们才看清甲板上一个人也没有。",
              "已定稿",
            ],
          ]
            .map(
              ([n, s, m, z]) =>
                `<div class="leafrow" ${n === "12" ? 'data-goto="14"' : ""}>${num(n) + f(t(s) + mut(m)) + tag(z, n === "12") + arr}</div>`,
            )
            .join("") +
          sp +
          bt(mut("全书 32,486 字　·　11 章已定稿"), l("作品设置", "settings")),
      ),
      box(
        sect("写作进度"),
        gauge(),
        sp,
        bt(t("本卷已定稿"), mut("11 / 20 章")),
        rail(55),
        sp,
        bt("存稿 3 章", small("可更新 3 天")),
        hr,
        bt(h("写作提醒"), l("查看任务")),
        line("确认第 12 章章纲", "等待你的决定", arr, "list-tree"),
        line("待审记忆 8 条", "含 1 条重要变化", arr, "history"),
        line("铜钥匙", "预计第 13 章回收", arr, "flag"),
      ),
      "1.54fr 1fr",
    ),
);

group = "新书与旧稿";
const newhead = head("新建作品", l("保存并退出")),
  newtabs = (n) => tabs("自由创作|引导策划|AI 对话", n);
screen(
  "新书 · 自由创作",
  lib,
  newhead +
    newtabs(0) +
    grid(
      box(
        h("基本信息"),
        gap,
        field("书名", "雾港"),
        grid(sel("题材", "悬疑"), sel("创作语言", "简体中文")),
        field(
          "作品简介（选填）",
          "封港的第七天，港口收到一封来自失踪船只的信。",
          "",
          125,
        ),
        bt(l("添加更多设定", "plus"), A("创建并写第一章", "arrow-right")),
      ),
      stack(
        box(
          sect("封面", l("更换封面")),
          row(
            cover(0, 112),
            f(
              mut("使用默认封面。可在作品设置中替换。") +
                sp +
                B("上传图片", "upload", "compact"),
            ),
          ),
        ),
        call("未配置模型也可以建书、写作与导出。", "pen-line", 1),
      ),
      "1.7fr 1fr",
    ),
);
screen(
  "新书 · 引导策划",
  lib,
  newhead +
    newtabs(1) +
    steps("灵感|题材定位|世界与人物|剧情线|章节大纲", 2) +
    grid(
      box(
        sect("世界与人物", tag("已保存", 0, "check")),
        field(
          "故事发生在哪里？",
          "雾港。一座每逢冬至就会断航的海边小城。",
          "",
          92,
        ),
        field(
          "主角与目标",
          "林渊，港口信号员。他要在潮水退去前找到父亲的船。",
          "",
          92,
        ),
        field("不可改动的设定", "每夜零点，旧灯塔会亮三次。", "lock-keyhole"),
        bt(
          B("上一步", "arrow-left"),
          row(l("跳过"), A("下一步", "arrow-right")),
        ),
      ),
      box(
        sect("已确认的内容"),
        folio("01", "故事起点", "失踪的船寄回一封信"),
        hr,
        folio("02", "题材定位", "悬疑 · 海滨小城 · 双线叙事"),
        hr,
        mut("前两步的内容已保存。随时可以回到自由创作。"),
        gap,
        l("直接进入写作台", "pen-line"),
      ),
      "1.6fr 1fr",
    ),
);
const compose = (s, label = "发送") =>
  div(
    "compose",
    mut(s) +
      bt(
        row(tool("at-sign", "引用"), tool("slash", "技能")),
        A(label, "arrow-up", "compact"),
      ),
  );
screen(
  "新书 · AI 对话",
  lib,
  newhead +
    newtabs(2) +
    grid(
      box(
        stack(
          bt(row(sq("sparkles"), t("星衍 · 剧情策划")), l("切换模型")),
          div(
            "chat me",
            "从一封来路不明的信开始。港口已经封了七天，谁把信送到了这里？",
          ),
          div("chat", "可以把送信人藏在第一章里。这里有两个走向。"),
          div(
            "entry selected",
            tick() +
              f(
                t("让信号员成为送信人") +
                  mut("他每天都检查信箱，却不知道自己在梦游。"),
              ),
          ),
          div(
            "entry",
            tick(0) +
              f(
                t("让旧船票代替邮戳") +
                  mut("背面的日期指向十七年前，寄信人是失踪的父亲。"),
              ),
          ),
          row(l("采纳选中方案", "check"), l("重新构思", "refresh-cw")),
          compose("继续讨论，或指定只重写一处…"),
        ),
      ),
      box(
        sect("策划草案", tag("雾港")),
        line("主角", "林渊 · 港口信号员", I("lock-keyhole")),
        line("故事规则", "零点，旧灯塔亮三次", I("lock-keyhole")),
        line("核心悬念", "谁从海上寄来了信？", I("pencil")),
        hr,
        small("只有采纳的内容会写入作品设定。"),
        gap,
        A("进入章节策划", "arrow-right", "full"),
      ),
      "1.55fr 1fr",
    ),
);
const importH = (n, s) =>
  head(s, B("取消导入")) + steps("选择文件|核对分章|确认导入", n);
screen(
  "导入旧稿 · 选择文件",
  lib,
  importH(0, "导入旧稿") +
    div(
      "box",
      div("blue", I("file-up") + "　TXT / Markdown") +
        gap +
        h("拖放旧稿文件到这里") +
        sp +
        mut("保留原文件，下一步可以手动调整章节边界。") +
        gap +
        A("选择文件", "folder-open"),
      "padding:62px;border:1px dashed #91a187;background:#eaeddd",
    ) +
    gap +
    grid(
      box(
        sect("导入到"),
        sel("目标作品", "创建新作品"),
        small("文件名将作为默认书名。"),
      ),
      box(
        sect("导入后可以做什么？"),
        line("立即编辑、检索和导出", "", "", "pen-line"),
        line("按需选择章节或全书分析", "", "", "scan-text"),
      ),
    ),
);
const manuscript = [
  "雨刚停，栈桥上只剩一盏灯。",
  "林渊把船票翻过来，背面的字迹已经被雨水洇开了。他认得那两个字，跟信封上的落款一模一样。",
  "远处有人喊他的名字。",
  "他没回头。那声音隔着水面，一会儿近，一会儿远，像从一台受潮的收音机里传出来的。",
  "“你再往前走一步，船就开了。”",
  "脚下的木板轻轻一颤。林渊低头去看，木板之间露出一条细缝，海水正从缝里往上涌。",
  "他终于转过身。",
  "长椅上坐着一个穿旧制服的女人。她低头拆着一只信封，膝盖上还压着一摞船票。",
  "“这班船，十七年前就停了。”他说。",
  "女人从那摞船票里抽出一张，轻轻按在长椅上。",
  "“你仔细看看日期。”",
];
screen(
  "导入旧稿 · 核对分章",
  lib,
  importH(1, "核对分章") +
    grid(
      box(
        sect("雾港.txt", tag("13 章")),
        mut("第一卷　潮声") +
          sp +
          many(8, (i) => nav("file-text", ch(i + 6), i === 6)) +
          hr +
          l("合并选中章节", "combine"),
      ),
      box(
        sect(
          "原文预览",
          row(
            B("在此分章", "scissors", "compact"),
            B("编辑标题", "pencil", "compact"),
          ),
        ),
        hr,
        folio("12", "码头", "1,274 字"),
        gap,
        div("", para(manuscript.slice(0, 5)), "font-size:16px;line-height:2.1"),
        gap,
        call("本章末尾出现「第十三章」字样，已保留为正文。", "info", 1),
      ),
      "330px 1fr",
    ) +
    gap +
    bt(B("上一步", "arrow-left"), A("确认章节边界", "arrow-right")),
);
screen(
  "导入旧稿 · 确认",
  lib,
  importH(2, "确认导入") +
    grid(
      box(
        sect("章节状态"),
        field("作品名称", "雾港"),
        sel("历史定稿截止", "第 11 章　旧信"),
        line("第 1 至 11 章", "11 章，将作为已发生的历史", tag("定稿")),
        line("第 12 至 13 章", "2 章，可继续修改", tag("草稿", 0)),
        gap,
        l("逐章调整", "list-ordered"),
      ),
      box(
        sect("导入摘要"),
        line("原文件", "", "雾港.txt"),
        line("识别结果", "", "1 卷 · 13 章"),
        line("正文", "", "32,486 字"),
        line("原文件备份", "", tag("保留")),
        gap,
        call("本次只导入书稿。AI 分析需在导入后手动启动。", "shield-check"),
      ),
      "1.35fr 1fr",
    ) +
    gap +
    bt(B("返回分章"), A("导入作品", "check")),
);

group = "写作台与版本";

const stat = (s = "已同步", i = "cloud-check") => div("status", I(i) + s),
  bar = (mode = "辅助", offline = false) =>
    div(
      "top writeTop",
      logo() +
        vr +
        `<a data-goto="7">雾港${down}</a>` +
        stat(...(offline ? ["仅本机 · 网络已断开", "cloud-off"] : [])) +
        div(
          "pens",
          `<a data-goto="14" class="${mode !== "主笔" ? "ink" : ""}">${I("feather")}手写</a><a data-goto="16" class="${mode === "主笔" ? "ink" : ""}">${I("sparkles")}AI 主笔</a>`,
        ) +
        push +
        tool("columns-2", "分屏") +
        tool("maximize", "专注") +
        tool("history", "历史") +
        A("定稿", "check", "compact"),
    ),
  dirs = div(
    "editSide journal",
    tocBook() +
      tabs("目录|大纲", 0, row(I("search"), I("panel-left-close"))) +
      bt(mini("chevron-down", "第一卷　潮声"), row(l("整理"), I("plus"))) +
      div(
        "chapters",
        many(13, (i) =>
          div(
            "nav " + (i === 11 ? "on" : ""),
            div("ordinal", pad(i + 1)) +
              f(cTitle[i]) +
              (i < 11 ? I("check") : i === 11 ? I("bookmark") : ""),
          ),
        ),
      ) +
      B("新建章节", "plus", "full") +
      gauge(),
  ),
  editorTabs = div(
    "tabbar row",
    row("旧信", I("x")) +
      div("row on", I("pen-line") + "码头" + I("x")) +
      I("plus") +
      push +
      tool("search", "查找") +
      I("message-square-plus") +
      I("bookmark") +
      I("settings-2"),
  ),
  tools = "",
  footer = div(
    "footer between",
    row("本章 1,274 字", vr, "全书 32,486 字") +
      row("第一卷 · 潮声", vr, "18 px", I("type")),
  ),
  title12 = div(
    "chapterHead",
    div("eyebrow", "第 十 二 章") +
      `<h1>码头</h1>` +
      div("draft", tag("修订稿", 0) + more),
  );

function editor(mode, content, right = "", o = {}) {
  return (
    bar(mode, o.offline) +
    div(
      "body",
      (o.hide ? "" : dirs) +
        div(
          "editor",
          (o.noTabs ? "" : editorTabs) +
            (o.noTools ? "" : tools) +
            content +
            footer,
        ) +
        (right ? div("editRight", right) : ""),
    )
  );
}
const textBody = (ps, clazz = "") => div("text " + clazz, para(ps)),
  paper = (ps = manuscript.slice(0, 9), extra = "") =>
    div("paper", title12 + gap + textBody(ps) + extra),
  assistTabs = (n) => tabs("AI 助手|本章资料|审稿", n, I("panel-right-close"));

const helpSide =
  assistTabs(0) +
  div(
    "dialogue",
    div("question", "保留悬念，下一段先写谁？") +
      div(
        "writerName",
        div("penIcon", I("feather")) +
          t("执笔") +
          small("创作助手") +
          push +
          more,
      ) +
      p("先写长椅上的女人。让她认出船票，却不直接说出林渊父亲的下落。") +
      div(
        "scrap",
        mini("quote", "续写片段") +
          p(
            "她用手指在日期上轻轻抹了一下。那一行数字，竟和他离家那天一模一样。",
          ) +
          bt(l("插入为候选", "plus"), l("换个方向", "refresh-cw")),
      ) +
      bt(t("本次引用"), l("查看全部")) +
      line("第 11 章　旧信", "", "", "book-open") +
      line("人物　林渊", "", "", "user-round"),
  ) +
  compose("输入要求，@ 引用资料或 / 调用技能") +
  div("footnote", bt("执笔 · 写作模型", l("切换为主笔", "arrow-right")));

page(
  "写作台 · 辅助",
  editor(
    "辅助",
    paper(
      manuscript
        .slice(0, 8)
        .concat(manuscript[8] + '<span class="cursor"></span>'),
    ),
    helpSide,
  ),
  "目录、正文和 AI 面板的宽度是否顺手？",
);
page(
  "写作台 · 专注",
  top(
    "雾港/第 12 章　码头",
    stat() +
      vr +
      tool("settings-2", "排版") +
      B("退出专注", "minimize", "compact"),
  ) + div("editor", paper(manuscript) + footer),
);
const aiRight =
  tabs("AI 主笔|本章资料|审稿", 0, I("panel-right-close")) +
  bt(h("生成第 12 章"), tag("仅本章")) +
  gap +
  field(
    "本章要求",
    "从码头长椅处续写，让林渊发现船票上的日期。保留父亲下落的悬念。",
    "",
    115,
  ) +
  bt(t("引用与锁定"), l("预览输入", "scan-eye")) +
  line("第 11 章　旧信", "前文依据", I("x"), "book-open") +
  line("本章开头 2 段", "禁止改写", I("lock-keyhole"), "lock-keyhole") +
  gap +
  grid(sel("执行模式", "标准"), sel("候选数量", "1 版")) +
  sel("主笔模型", "执笔 · 个人写作连接") +
  bt("自动修订上限", l("1 轮" + down)) +
  sp +
  call("生成完成后等待你审核。", "user-round-check") +
  div("", "", "flex:1") +
  bt(small("预计输入 3,240 Token"), small("费用未知")) +
  sp +
  A("生成第 12 章候选稿", "sparkles", "full");
page(
  "写作台 · AI 主笔",
  editor(
    "主笔",
    paper(
      manuscript.slice(0, 8),
      gap + call("前两段已锁定，候选稿将从当前段落后续写。", "lock-keyhole", 1),
    ),
    aiRight,
  ),
  "启动前能否看清章节、引用、模型和修订次数？",
);
const reviewRight =
  assistTabs(2) +
  bt(h("本章审稿"), B("复查", "refresh-cw", "compact")) +
  sp +
  mut("1 项待核实 · 2 条表达建议") +
  gap +
  div(
    "box selected",
    bt(tag("待核实"), small("第 9 段")) +
      sp +
      t("停航时间可能不一致") +
      sp +
      p("这里写的是十七年前停航，旧信里却说十六年前还见过这班船。") +
      hr +
      folio("11", "旧信", "第 6 段 · 定稿") +
      quote("十六年前的冬至，我还见过这班船。") +
      l("打开原文", "arrow-up-right") +
      gap +
      row(A("查看改法", "", "compact"), B("合理例外", "", "compact")),
  ) +
  sp +
  line("重复使用「一会儿」", "文风建议 · 第 4 段", arr) +
  line("核对制服的颜色", "人物一致性 · 第 8 段", arr) +
  div("", "", "flex:1") +
  B("打开审稿中心", "book-open-check", "full");
page(
  "写作台 · 审稿",
  editor(
    "审稿",
    paper([
      ...manuscript.slice(0, 8),
      "<mark>“这班船，十七年前就停了。”</mark>他说。",
    ]),
    reviewRight,
  ),
);
const cmp = (s, ps, actions = "", r = "") =>
  div(
    "compare",
    div("panelhead", t(s) + r) +
      textBody(ps, "small") +
      (actions ? div("", actions, "padding:0 28px 24px") : ""),
  );
const revision = [
  "<mark>雨停了。栈桥尽头，最后一盏灯还亮着。</mark>",
  manuscript[1],
  "<mark>“林渊。”</mark>",
  "<mark>那声音贴着水面过来，短促，带着一点电流声。</mark>",
  "“你再往前走一步，船就开了。”",
];
const compareMain = (label, info, s1, s2, a, b, btn) =>
  div(
    "main",
    head(
      label,
      row(B("上一处", "chevron-up"), B("下一处", "chevron-down")),
      info,
    ) +
      grid(
        cmp(s1, a, "", tag("原稿", 0)),
        cmp(s2, b, "", tag("已选中", 1, "check")),
      ) +
      gap +
      bt(l("逐段选择", "list-checks"), btn),
  );
page(
  "写作台 · 精修比稿",
  editor(
    "精修",
    compareMain(
      "第 12 章　码头",
      "候选 2 / 2　 ·　 3 处修改　 ·　 原稿已保存",
      "当前草稿 · R7",
      "候选二 · 压缩描写",
      manuscript.slice(0, 5),
      revision,
      row(
        B("退回重写", "rotate-ccw"),
        B("采纳并定稿"),
        A("采纳到草稿", "check"),
      ),
    ),
    "",
    { hide: true, noTabs: true, noTools: true },
  ),
);
const outlineRight =
  assistTabs(1) +
  bt(h("第 12 章细纲"), I("pen-line")) +
  sp +
  tag("第一卷 · 潮声") +
  gap +
  stack(
    ...[
      ["雨后的栈桥", "林渊发现船票和信封上的落款一致。"],
      ["陌生的声音", "听见有人从水面喊他，诱使他转身。"],
      ["长椅上的女人", "在最后一句揭开日期疑点，隐藏寄信人。"],
    ].map(([s, m], i) =>
      div("chapter", div("folio", pad(i + 1)) + f(t(s) + sp + mut(m))),
    ),
  ) +
  hr +
  sect("出场人物") +
  row(tag("林渊", 1, "user-round"), tag("沈岚", 0, "user-round")) +
  gap +
  sect("关联伏笔") +
  line("十七年前的船票", "第 07 章埋设", arr, "flag") +
  div("", "", "flex:1") +
  B("编辑故事大纲", "list-tree", "full");
page("写作台 · 策划", editor("策划", paper(), outlineRight));
const oldletter = [
  "拆信时，林渊才发现封口用的不是胶水，是一层很薄的蜡。",
  "他把信纸举到台灯底下。字是父亲的，墨水洇得厉害，唯独最后两行写得用力，纸背上都有了凹痕。",
  "信上写道：",
  "“你若是回了雾港，就去旧码头等一等。别去问值夜的人，他们已经不记得那艘船了。”",
  "窗外起了风。",
  "“十六年前的冬至，我还见过这班船。”",
  "林渊放下信，指腹上沾了一点红蜡。",
];
page(
  "写作台 · 分屏对照",
  editor(
    "辅助",
    div(
      "grid two",
      div(
        "",
        bt(folio("11", "旧信"), tag("只读", 0, "lock-keyhole")) +
          gap +
          textBody(oldletter),
        "padding:40px 46px;border-right:1px solid var(--l);background:var(--g)",
      ) +
        div(
          "",
          bt(folio("12", "码头"), tag("编辑中")) +
            gap +
            textBody(manuscript.slice(0, 9)),
          "padding:40px 46px",
        ),
      "flex:1;gap:0",
    ),
    "",
    { hide: true },
  ),
);
const selected = [
  ...manuscript.slice(0, 3),
  "<mark>" + manuscript[3] + "</mark>",
  ...manuscript.slice(4, 9),
];
page(
  "写作台 · 选区改写",
  editor(
    "辅助",
    paper(selected) +
      div(
        "solid row",
        mini("sparkles", "润色") +
          mini("expand", "扩写") +
          mini("shrink", "缩写") +
          mini("pen-line", "改写") +
          I("ellipsis"),
        "top:343px;left:359px",
      ),
    assistTabs(0) +
      sect("改写选区") +
      quote(manuscript[3]) +
      gap +
      field("改写要求", "压缩描写，保留收音机的意象。", "", 120) +
      sel("文风", "雾港 · 克制叙事") +
      A("生成改写建议", "sparkles", "full") +
      gap +
      small("只影响选中的段落，原稿将保留。"),
  ),
);
page(
  "保存冲突 · 双端合并",
  top(
    "雾港/第 12 章　码头",
    tag("版本冲突", 1, "git-pull-request") + B("导出本机副本", "download"),
  ) +
    compareMain(
      "两端都修改过",
      "双方副本已保留。选定修改后再同步到服务器。",
      "本机 · 离线编辑",
      "服务器 · 更新版本",
      manuscript.slice(0, 5),
      revision,
      row(B("保留服务器版本"), B("保留本机版本"), A("逐段合并", "git-merge")),
    ),
);
page(
  "断网与未同步保护",
  editor(
    "辅助",
    paper(),
    assistTabs(1) +
      sect("离线写作") +
      call(
        "网络连接已断开。当前修改保存在本机，连接恢复后再同步。",
        "cloud-off",
      ) +
      gap +
      t("未同步的章节") +
      line(ch(12), "本机修订", tag("仅本机", 0), "file-pen-line") +
      line(ch(13), "新建章节", tag("仅本机", 0), "file-plus-2") +
      gap +
      B("导出未同步稿件", "download", "full") +
      gap +
      mut("离线期间无法调用 AI。清理浏览器数据可能丢失本机修改。") +
      div("", "", "flex:1") +
      A("检查连接", "refresh-cw", "full"),
    { offline: true },
  ),
);
const version = "版本与快照";
screen(
  "版本历史与恢复",
  version,
  head("版本与快照", A("创建整书快照", "camera")) +
    tabs("章节版本|整书快照|大纲历史|记忆版本") +
    grid(
      box(
        sel("比较章节", ch(12)),
        stack(
          ...[
            "R8　当前草稿",
            "R7　生效定稿",
            "R6　修改前快照",
            "R5　作者手动保存",
            "R4　首次导入",
          ].map((s, i) =>
            line(
              s,
              [
                "今天 14:21",
                "今天 13:50",
                "昨天 21:16",
                "昨天 18:00",
                "12 月 12 日",
              ][i],
              radio(i == 2),
              "",
              i == 2 ? 2 : 1,
            ),
          ),
        ),
      ),
      box(
        sect("恢复预览", tag("R6 对比 R8")),
        quote("雨刚停，栈桥上只剩一盏灯。") +
          p("林渊把船票翻过来，<del>谁也没看见他手上的字。</del>") +
          sp +
          p("<mark>背面的字迹已经被雨水洇开了。</mark>") +
          gap +
          call(
            "恢复会生成新的修订稿。当前定稿仍生效，直到你重新定稿。",
            "history",
          ) +
          gap +
          A("恢复为新修订稿", "rotate-ccw"),
      ),
      "360px 1fr",
    ),
);

group = "故事资料与审稿";
const add = (s) => A(s, "plus"),
  edit = (s = "编辑") => B(s, "pencil"),
  save = A("保存修改", "check"),
  view = (s = "查看") => l(s, "arrow-up-right"),
  brief = (s, m) => `<b>${s}</b>` + small(m),
  rowTitle = (i, s, m) => row(sq(i), div("", brief(s, m))),
  rec = (s, m) => div("item", f(t(s) + sp + mut(m))),
  chiplist = (names, n = 0, i = "file-text") =>
    stack(
      ...names.map((s, k) =>
        line(s[0], s[1], k === n ? arr : "", i, k === n ? 2 : 1),
      ),
    ),
  liblist = (title, arr, n = 0, i = "file-text") =>
    box(
      sect(title, I("plus")),
      search("搜索" + title, 250),
      sp,
      chiplist(arr, n, i),
    ),
  split = (left, right) => grid(left, right, "310px 1fr"),
  storypage = (name, body, action = "", title = name) =>
    screen(title, name, head(name, action) + body),
  detail = (a, b, i = "") =>
    div("line", div("mut", a, "min-width:105px") + f(b) + I(i)),
  facts = (arr) => arr.map((z) => detail(...z)).join(""),
  chapterPick = B("第 12 章　码头", "book-open"),
  pin = (n) => tag("第 " + n + " 章", 1, "bookmark");
const plotList = div(
  "plot",
  [
    ["抵达栈桥", "林渊对照船票与旧信上的落款。"],
    ["有人叫他的名字", "只听见声音，先不揭开寄信人的身份。"],
    ["十七年前的船票", "沈岚从一摞旧票里抽出一张。"],
  ]
    .map(([a, b], i) =>
      div(
        "scene",
        div("pin", pad(i + 1)) + f(t(a) + mut(b)) + I("grip-vertical"),
      ),
    )
    .join(""),
);
const vignette = div(
  "vignette",
  landscape() +
    mini("book-open", "第一卷 · 潮声") +
    "<h1>第十二章　码头</h1>" +
    row(tag("主线"), tag("已锁定", 0, "lock-keyhole")),
);
storypage(
  "故事大纲",
  tabs("树形大纲|剧情卡片|剧情线", 0, B("滚动细化", "sparkles", "compact")) +
    split(
      box(
        bt(t("第一卷　潮声"), down),
        sp,
        ...cTitle
          .slice(4)
          .map((s, i) =>
            nav(
              i === 7 ? "pen-line" : "file-text",
              pad(i + 5) + "　" + s,
              i === 7,
            ),
          ),
        sp,
        l("新建章节", "plus"),
      ),
      div(
        "outline box",
        vignette +
          gap +
          bt(h("场景安排"), l("对照当前正文", "columns-2")) +
          plotList +
          hr +
          bt(
            row(face(0, 36), "林渊", face(1, 36), "沈岚"),
            A("编辑细纲", "pen-line"),
          ),
      ),
    ),
  row(B("版本历史", "history"), add("新建剧情卡")),
);

const persons = [
  ["林渊", "主角 · 信号员"],
  ["沈岚", "核心配角 · 售票员"],
  ["林远舟", "父亲 · 失踪"],
  ["周叔", "配角 · 守塔人"],
];
function face(n, w = 54) {
  return div("face f" + n, "", "width:" + w + "px;height:" + w + "px");
}
const cast = persons
  .map(([a, b], n) =>
    div(
      "person row " + (n ? "" : "picked"),
      face(n) + f(t(a) + small(b)) + (n ? "" : arr),
    ),
  )
  .join("");
const relatives = [1, 2, 3].map((i) =>
  row(
    face(i, 46),
    div("", t(persons[i][0]) + small(["初次相遇", "父子", "同在港口"][i - 1])),
  ),
);
const profile = div(
  "profile",
  face(0, 152) +
    div(
      "identity",
      row("<h1>林渊</h1>", tag("主角")) +
        mut("港口信号员　·　别名　阿渊") +
        p("“这班船，十七年前就停了。”他说。"),
    ) +
    push +
    edit("编辑人物"),
);
const profileBody = div(
  "profileBody",
  h("核心动机") +
    p("查清父亲失踪的原因，在封港前找到旧渡轮。") +
    h("行为底线") +
    p("不会在有人遇险时关闭信号灯。") +
    hr +
    h("人物关系") +
    sp +
    row(...relatives) +
    hr +
    bt(
      mini("book-open", "最近出场　 第 12 章　码头"),
      l("查看原文", "arrow-up-right"),
    ),
);
storypage(
  "人物档案",
  grid(
    div(
      "castIndex",
      search("搜索人物或别名", 276) +
        gap +
        bt(t("本书人物　4"), I("sliders-horizontal")) +
        sp +
        cast,
    ),
    div(
      "dossier",
      profile + tabs("人物档案|历史状态|角色所知|对白样本") + profileBody,
    ),
    "300px 1fr",
  ),
  row(chapterPick, add("新建人物")),
);

storypage(
  "世界观",
  tabs(
    "全部设定|地点|组织|物品|世界规则",
    0,
    B("管理字段", "sliders-horizontal", "compact"),
  ) +
    split(
      liblist(
        "设定",
        [
          ["旧灯塔", "地点 · 北岸"],
          ["铜钥匙", "物品 · 保管室"],
          ["雾港", "地点 · 海滨城市"],
          ["最后一班船", "世界规则"],
        ],
        0,
        "map-pin",
      ),
      box(
        bt(folio("01", "旧灯塔", "主世界 · 雾港北岸"), edit("编辑设定")),
        hr,
        facts([
          ["所属区域", "雾港北岸 · 栈桥尽头"],
          ["相关人物", row(tag("周叔 · 守塔人"), tag("林渊 · 信号员", 0))],
          ["生效规则", "每夜零点，塔灯亮三次。"],
          ["适用例外", "大雾封航时，白天也可点亮信号灯。"],
        ]),
        gap,
        call("第 12 章正在引用这条规则。修改前可查看现有版本。", "link"),
        gap,
        l("查看 4 条引用", "book-open"),
      ),
    ),
  row(B("题材模板", "layers"), add("新建设定")),
);
storypage(
  "伏笔管理",
  stats([
    ["待回收", "4", "含 1 条已延期"],
    ["已强化", "2", "最近在第 11 章"],
    ["已回收", "3", "本卷累计"],
    ["计划回收", "第 13 章", "下一条 · 铜钥匙"],
  ]) +
    tabs("未回收  4|已回收  3|全部  7", 0, tool("list-filter", "筛选")) +
    table(
      "2fr 1fr 1fr 1fr 1fr .6fr",
      "伏笔与线索|埋设|最近出现|预计回收|状态|操作",
      [
        ["铜钥匙", "03", "11", "13", "已强化"],
        ["票根背面的日期", "07", "12", "15", "已强化"],
        ["收音机里的女声", "04", "08", "18", "延期"],
        ["码头上的红蜡", "11", "11", "待定", "已埋设"],
      ].map(([s, a, b, c, d]) => [
        row(I("flag"), s),
        pin(a),
        pin(b),
        c === "待定" ? c : "第 " + c + " 章",
        tag(d, d === "已强化"),
        l("更新"),
      ]),
    ) +
    gap +
    call("更新伏笔只改变计划。对应事件需要在正文定稿后确认。", "info", 1),
  add("记录伏笔"),
);
storypage(
  "记忆与来源",
  tabs(
    "待确认  8|已生效|已驳回|历史变化",
    0,
    tool("sliders-horizontal", "平衡模式"),
  ) +
    grid(
      box(
        sect("记忆候选", l("批量确认普通项")),
        chiplist(
          [
            ["林远舟曾在停航后登船", "重要变化 · 时间存在冲突"],
            ["林渊抵达旧码头", "地点变化 · 原文明确"],
            ["沈岚持有一摞旧船票", "物品归属 · 原文明确"],
            ["林渊收到父亲寄来的信", "事件 · 寄信人待核实"],
            ["旧灯塔恢复照明", "状态变化 · 原文明确"],
          ],
          0,
          "history",
        ),
      ),
      box(
        bt(h("核对登船时间"), tag("须逐条确认")),
        sp,
        p("候选事实与现有时间记录有出入。请核对两处来源。"),
        hr,
        folio("11", "旧信", "定稿 R7 · 第 6 段"),
        quote("十六年前的冬至，我还见过这班船。"),
        folio("12", "码头", "修订稿 R8 · 第 9 段"),
        quote("“这班船，十七年前就停了。”他说。"),
        call("修订稿只供对照，不能作为生效事实的依据。", "info", 1),
        gap,
        bt(
          l("查看原文", "book-open"),
          row(B("驳回"), A("修改后确认", "check")),
        ),
      ),
      "1fr 1.2fr",
    ),
  row(B("审核策略", "settings"), add("手记事实")),
);
const checks = [
  "基础校对",
  "AI 痕迹",
  "文风一致性",
  "人物一致性",
  "剧情逻辑",
  "世界观",
  "时间与空间",
  "角色认知",
  "伏笔管理",
  "网文商业性",
  "情绪与节奏",
  "读者模拟",
];
storypage(
  "审稿中心",
  tabs("审核范围|审核结果|例外记录") +
    grid(
      box(
        sect("审核对象"),
        sel("范围", "指定多章"),
        bt(t("第一卷 · 潮声"), l("全选本卷")),
        sp,
        ...cTitle
          .slice(7)
          .map((s, i) =>
            line(
              row(tick(i > 1 && i < 5), ch(i + 8)),
              "",
              tag(i < 4 ? "定稿" : "草稿", 0),
            ),
          ),
      ),
      box(
        sect("审核项", l("恢复默认")),
        div(
          "grid two",
          checks
            .map((x, i) =>
              div(
                "line",
                tick([0, 2, 3, 4, 5, 6, 7, 8].includes(i)) + x,
                "min-height:56px",
              ),
            )
            .join(""),
        ),
        gap,
        bt("已选 3 章 · 8 项审核", A("开始审稿", "play")),
        sp,
        small("手动发起检查，不改写正文。"),
      ),
      "1fr 1.22fr",
    ),
  B("审核历史", "history"),
);
const analysis = "旧稿分析";
storypage(
  analysis,
  bt(t("分析范围"), l("查看已分析章节", "history")) +
    sp +
    grid(
      div(
        "entry",
        radio(0) + f(t("全书分析") + mut("全部 13 章，已完成的有效版本可复用")),
      ),
      div(
        "entry selected",
        radio(1) + f(t("手动选章") + mut("按卷、章节范围或不连续多选")),
      ),
    ) +
    gap +
    grid(
      box(
        bt(h("第一卷 · 潮声"), l("全选本卷")),
        sp,
        ...cTitle
          .slice(5, 11)
          .map((s, i) =>
            line(
              row(tick([0, 3, 5].includes(i)), ch(i + 6)),
              "",
              tag(i == 0 ? "可复用" : "未分析", i === 0),
            ),
          ),
      ),
      box(
        sect("本次分析"),
        facts([
          ["所选章节", "3 章 · 可复用 1 章"],
          ["实际处理", "2 章 · 5,820 字"],
          ["分析模型", "明鉴 · 个人连接"],
          ["服务地址", "model.example.com"],
          ["预计用量", "约 8,300 Token"],
          ["预计费用", "未知"],
        ]),
        sp,
        A("开始分析 2 章", "play", "full"),
        sp,
        small("仅提取已有正文中的候选事实。"),
      ),
      "1.15fr 1fr",
    ),
  B("查看任务", "list-checks"),
);
const tasks = "任务中心",
  review = "审稿中心";
screen(
  "审稿结果与证据",
  review,
  head("审稿中心", B("导出记录", "download")) +
    tabs("审核范围|审核结果|例外记录", 1) +
    stats([
      ["待处理", "3", "第 10 至 12 章"],
      ["证据不足", "1", "需要作者核对"],
      ["风格建议", "2", "可逐项忽略"],
      ["已处理", "4", "含 1 条合理例外"],
    ]) +
    table(
      "1.9fr 1fr 1fr 1fr .7fr",
      "发现的问题|所在章节|检查项|状态|操作",
      [
        ["停航年份可能不一致", "12", "时间与空间", "待核实"],
        ["「一会儿」连续出现", "12", "文风一致性", "建议"],
        ["灯塔方位缺少参照", "10", "世界观", "建议"],
        ["父亲的姓名写法不同", "11", "人物一致性", "已处理"],
        ["值班表日期晚了一天", "10", "剧情逻辑", "合理例外"],
      ].map(([a, b, c, d], i) => [a, pin(b), c, tag(d, i === 0), view("定位")]),
    ) +
    gap +
    bt(small("主观建议不会阻止定稿。"), A("逐项审阅", "book-open-check")),
);
screen(
  "全书搜索",
  "写作台",
  head(
    "搜索原文",
    row(
      B("跨章替换", "replace"),
      B("返回写作台", "arrow-left"),
      A("问这本书", "messages-square"),
    ),
  ) +
    row(
      f(div("field", I("search") + f("船票") + I("x"))),
      B("全部章节", "chevron-down"),
      A("搜索"),
    ) +
    tabs("正文  3|人物  0|设定  1|素材  2") +
    grid(
      stack(
        ...[6, 10, 11].map((i, j) =>
          box(
            bt(folio(pad(i + 1), cTitle[i]), view("定位")),
            sp,
            p(
              [
                "他把一张旧<mark>船票</mark>夹进潮汐表，票根的边角已经磨平了。",
                "信纸里还有半张<mark>船票</mark>，日期这一栏被人撕掉了。",
                manuscript[1].replace("船票", "<mark>船票</mark>"),
              ][j],
            ),
            sp,
            bt(small("第一卷 · 潮声"), l("引用到本章", "at-sign")),
          ),
        ),
      ),
      div(
        "",
        box(
          sect("查找范围"),
          sel("作品", "雾港"),
          sel("卷", "全部分卷"),
          line("包含草稿", "", sw()),
          line("精确匹配", "", sw(0)),
        ),
      ),
      "1.85fr 1fr",
    ),
);

group = "资源与 AI 工具";
const resource = "创作资源",
  agent = "智能体",
  skill = "技能中心",
  flow = "工作流",
  model = "模型管理",
  style = "文风管理",
  present = (s, actions, body, name = s) =>
    screen(name, s, head(s, actions) + body),
  resources = [
    ["雾港航道资料", "参考文档 · PDF"],
    ["旧式信号灯", "世界观 · 笔记"],
    ["海边对白片段", "描写 · 片段"],
    ["轮渡时刻表", "参考文档 · DOCX"],
  ];
present(
  resource,
  row(B("导入文档", "upload"), add("新建素材")),
  tabs("个人素材|灵感收集箱|收藏夹|模板|拆书", 0, search("搜索素材与标签")) +
    split(
      liblist("资料", resources, 0, "file-text"),
      box(
        bt(folio("01", "雾港航道资料", "文字 PDF · 第 3 页"), more),
        gap,
        row(tag("港口"), tag("航线"), tag("历史资料", 0)),
        hr,
        div(
          "",
          p(
            "北岸的旧码头位于防波堤内侧。退潮时，渡船只能从东边的航道绕行，靠岸要比平常多花半个小时。",
          ) +
            sp +
            p("旧灯塔熄灯之后，船只须等到下一轮信号才能通过狭窄水道。"),
          "font-size:16px;line-height:2",
        ),
        hr,
        bt(t("作品授权"), l("更改授权", "shield")),
        line("雾港", "当前作品可在写作时引用", sw(), "book-open"),
        line("青山以北", "未授权", sw(0), "book"),
        gap,
        bt(l("查看引用历史", "history"), A("转为剧情候选", "sparkles")),
      ),
    ),
);
const cfg = (s, b, acts = save, name = s) => present(s, acts, b, name);
cfg(
  model,
  tabs("模型连接|参数模板|任务绑定", 0, B("测试连接", "plug-zap", "compact")) +
    split(
      liblist(
        "连接",
        [
          ["个人写作连接", "主笔 · 默认"],
          ["审稿连接", "明鉴 · 清辞"],
          ["本地服务", "仅限私有网络"],
        ],
        0,
        "blocks",
      ),
      box(
        sect(
          "个人写作连接",
          row(l("检查连接权限", "shield-check"), tag("默认主笔")),
        ),
        grid(field("显示名称", "个人写作连接"), sel("协议", "OpenAI 兼容")),
        field("服务地址", "https://model.example.com/v1", "link"),
        field("个人密钥", "••••••••••••••••••••", "eye-off"),
        grid(
          field("模型名称", "writer-example"),
          field("上下文窗口", "32,768 Token"),
        ),
        bt(t("费用统计"), l("选填单价", "plus")),
        sp,
        mut("价格未知时仍可使用模型，用量照常记录。"),
        gap,
        call("测试连接会发送一段示例文字，不包含你的书稿。", "shield-check"),
      ),
    ),
  row(add("添加连接"), save),
);
const people = [
  ["星衍", "剧情策划", "list-tree", "将章纲展开为场景与转折。"],
  ["执笔", "正文创作", "pen-line", "根据已授权材料生成本章候选。"],
  ["明鉴", "记忆核对", "scan-search", "对照历史依据，标出矛盾与缺口。"],
  ["清辞", "文风审核", "feather", "逐段检查对白、措辞与叙事节奏。"],
  ["拾遗", "记忆提取", "history", "从生效定稿中提取候选事实。"],
  [
    "对白检查",
    "自定义角色",
    "messages-square",
    "对照人物样本，找出雷同的说话方式。",
  ],
];
cfg(
  agent,
  tabs("我的智能体  6|系统预设|站内共享", 0, search("查找智能体")) +
    div(
      "grid three",
      people
        .map(([s, m, i, d], k) =>
          box(
            bt(sq(i), more),
            gap,
            bt(h(s), tag(m, k === 1)),
            sp,
            mut(d),
            hr,
            bt(
              small(k === 5 ? "自定义 · 1 个技能" : "预置角色 · 可复制"),
              l("配置", "settings-2"),
            ),
          ),
        )
        .join(""),
    ),
  add("创建智能体"),
);
cfg(
  agent,
  grid(
    box(
      sect("执笔 · 正文创作"),
      grid(field("名称", "执笔"), sel("模型", "个人写作连接")),
      field(
        "角色指令",
        "根据本章细纲、前文和作者指令起草候选正文。保持当前视角，不透露人物尚未知晓的事实。保留已锁定段落。",
        "",
        140,
      ),
      sect("挂载技能", l("添加技能", "plus")),
      line("对白精修", "个人 · v2", I("x"), "messages-square"),
      line("场景描写", "系统 · v1", I("x"), "mountain"),
    ),
    box(
      sect("可用上下文", l("预览")),
      line("当前章纲", "锁定内容优先保留", sw()),
      line("人物与历史状态", "只包含当时可知的事实", sw()),
      line("最近章节", "向前引用两章", sw()),
      line("作者未来计划", "仅策划角色可读", sw(0)),
      gap,
      call("此角色只能提交候选稿，无法自动定稿。", "shield-check"),
      gap,
      B("使用样稿测试", "play", "full"),
    ),
    "1.42fr 1fr",
  ),
  row(B("复制角色", "copy"), save),
  "智能体配置",
);
const skills = [
  ["对白精修", "个人 · v2"],
  ["场景描写", "系统 · v1"],
  ["伏笔检查", "作品 · 雾港"],
  ["节奏校对", "个人 · v3"],
];
cfg(
  skill,
  tabs("我的技能|站内技能库|分享审核", 0, search("查找技能")) +
    split(
      liblist("技能", skills, 0, "sparkles"),
      box(
        sect(
          "对白精修",
          row(
            B("版本历史", "history", "compact"),
            B("导出 ZIP", "download", "compact"),
          ),
        ),
        tabs("技能说明|参考资料|测试与对比|挂载记录"),
        field("文件名", "SKILL.md", "file-text"),
        field(
          "技能内容",
          "按说话人的身份、关系和当时目标检查对白。<br><br>1. 找出不同人物共有的重复口头禅。<br>2. 引用原句，说明与样本不一致的地方。<br>3. 每处提供一个保留原意的替换建议。",
          "",
          188,
        ),
        bt(
          row(tag("文本技能"), small("已挂载至执笔、清辞")),
          A("保存新版本", "check"),
        ),
      ),
    ),
  row(B("导入 ZIP", "upload"), add("新建技能")),
);
cfg(
  skill,
  tabs("我的技能|站内技能库|分享审核", 1, search("按标签搜索")) +
    table(
      "2fr 1fr 1fr 1fr .8fr",
      "技能|分类|版本|来源|操作",
      [
        ["对白精修", "语言与表达", "v2", "站内分享"],
        ["长篇人物核对", "人物一致性", "v1", "系统预置"],
        ["场景描写", "正文创作", "v1", "系统预置"],
        ["章末悬念", "剧情规划", "v3", "站内分享"],
        ["设定检查", "世界观", "v1", "站内分享"],
      ].map(([s, m, v, o], i) => [
        row(
          sq(
            ["messages-square", "users", "mountain", "book-marked", "globe"][i],
          ),
          s,
        ),
        m,
        v,
        o,
        i === 2 ? tag("已安装", 0) : B("安装", "download", "compact"),
      ]),
    ) +
    gap +
    call(
      "安装后生成独立副本。站内技能仅包含审核过的文本和模板。",
      "shield-check",
    ),
  A("提交我的技能", "upload"),
  "站内技能库",
);
cfg(
  style,
  split(
    liblist(
      "文风档案",
      [
        ["克制叙事", "雾港 · 默认"],
        ["港口对白", "对白场景"],
        ["短句追逐", "动作场景"],
        ["山间散文", "青山以北"],
      ],
      0,
      "feather",
    ),
    box(
      sect("克制叙事", tag("当前作品默认")),
      tabs("写作偏好|样稿库|词语偏好|历史版本"),
      field(
        "表达习惯",
        "使用近距离第三人称。情绪藏在人物动作里，避免直接说明。短段落和留白交替。",
        "",
        108,
      ),
      bt(t("样稿选段"), l("从历史章节选择", "book-open")),
      quote(oldletter[0] + "<br>" + oldletter[1]),
      hr,
      bt(t("待确认的偏好"), tag("1 条", 0)),
      sp,
      p("追逐场景优先使用短句，减少环境比喻。"),
      gap,
      bt(
        small("确认后只应用于当前作品。"),
        row(B("忽略"), A("确认偏好", "check")),
      ),
    ),
  ),
  row(
    l("审核摘编写法", "feather"),
    B("效果对比", "columns-2"),
    add("新建档案"),
  ),
);
cfg(
  flow,
  tabs("我的工作流|预置模板|共享工作流", 0, search("搜索工作流")) +
    div(
      "grid two",
      [
        [
          "标准单章创作",
          "策划、正文与并行审核，最后由作者终审。",
          "v3",
          "6 个节点",
        ],
        ["快速续写", "使用当前选区与前文直接生成候选稿。", "v1", "2 个节点"],
        ["深度精修", "多模型对照，按审核结果最多修订两轮。", "v2", "8 个节点"],
        [
          "旧稿一致性检查",
          "从选章提取已有事实并核对角色所知。",
          "v1",
          "4 个节点",
        ],
      ]
        .map(([a, b, c, d], i) =>
          box(
            bt(row(sq("workflow"), h(a)), more),
            gap,
            p(b),
            gap,
            bt(row(tag(c), small(d)), l("打开画布", "arrow-up-right")),
          ),
        )
        .join(""),
    ) +
    gap +
    call(
      "模板只保存流程定义。在其他作品中使用时，需重新绑定作品专属资料。",
      "info",
      1,
    ),
  row(B("导入", "upload"), add("新建工作流")),
);
const node = (x, y, i, s, m, c = "") =>
  div(
    "node " + c,
    mini(i, "<b>" + s + "</b>") + small(m),
    `left:${x}px;top:${y}px`,
  );
const canvas = div(
  "canvas",
  `<svg width="100%" height="100%" viewBox="0 0 874 892" style="position:absolute;inset:0"><g fill="none" stroke="#889e89" stroke-width="1.8"><path d="M437 131V187M437 261V299H230V342 M437 299H644V342 M230 413V463H644V413M437 463V520 M437 590V688"/><path d="M550 216L540 222L550 228" stroke="#2b5648"/><path d="M538 555H812Q837 555 837 530V242Q837 222 812 222H538" stroke-dasharray="6 4"/></g></svg>` +
    node(
      336,
      60,
      "list-tree",
      "星衍 · 剧情策划",
      "读取章纲和已确认的设定",
      "noin",
    ) +
    node(
      336,
      187,
      "pen-line",
      "执笔 · 正文生成",
      "个人写作连接 · 1 个候选",
      "selected",
    ) +
    node(129, 342, "scan-search", "明鉴 · 记忆核对", "对照前文，定位证据") +
    node(543, 342, "feather", "清辞 · 文风审核", "检查对白和叙事节奏") +
    node(
      336,
      520,
      "git-pull-request",
      "汇总与判断",
      "根据审核结果决定是否修订",
    ) +
    node(
      336,
      688,
      "user-round-check",
      "作者终审",
      "等待确认 · 本章结束",
      "noout",
    ) +
    div(
      "",
      "需要修订 · 最多 1 轮",
      "position:absolute;top:524px;right:50px;color:#2b5648;background:white;padding:2px 5px",
    ) +
    div(
      "mut",
      "提交候选稿",
      "position:absolute;top:628px;left:451px;background:white",
    ) +
    div(
      "btn",
      row(I("minus"), "100%", I("plus"), vr, I("maximize")),
      "position:absolute;bottom:26px;left:26px",
    ) +
    div("btn", "自动布局", "position:absolute;bottom:26px;right:26px"),
  "flex:1",
);
page(
  "工作流画布",
  top(
    "工作流/标准单章创作",
    tag("v3", 0) +
      B("版本历史", "history") +
      B("调试", "play") +
      A("保存版本", "check"),
  ) +
    div(
      "body",
      div(
        "side",
        bt(t("添加节点"), I("panel-left-close")) +
          sp +
          search("搜索节点", 188) +
          navs(
            [
              "@创作",
              "bot 智能体",
              "book-open 知识库检索",
              "history 记忆处理",
              "files 上下文处理",
              "columns-2 多模型比较",
              "@流程控制",
              "git-branch 条件分支",
              "git-merge 结果汇总",
              "repeat 有限修订",
              "user-round-check 人工确认",
              "workflow 子工作流",
              "@扩展",
              "blocks 自定义节点",
            ],
            "",
          ) +
          sp +
          l("管理节点", "settings"),
      ) +
        canvas +
        div(
          "editRight",
          tabs("节点设置|输入映射|输出", 0, I("x")) +
            sect("执笔 · 正文生成") +
            sel("智能体", "执笔") +
            sel("使用模型", "个人写作连接") +
            field("输入变量", tag("星衍 · 场景计划", 1, "link")) +
            field(
              "节点指令",
              "根据场景计划生成本章正文，保留锁定段落。",
              "",
              115,
            ) +
            line("发送前暂停预览", "", sw(0)) +
            line("允许备用连接", "", sw(0)) +
            gap +
            call("生成范围限定为当前章节。", "shield-check") +
            div("", "", "flex:1") +
            B("单独调试此节点", "play", "full"),
          "width:342px",
        ),
    ),
  "并行、修订回路和终审节点是否容易读懂？",
);
const wfRuns = [
  ["星衍 · 策划", "完成"],
  ["执笔 · 正文", "完成"],
  ["明鉴 · 记忆核对", "未完成"],
  ["清辞 · 文风审核", "完成"],
  ["汇总与判断", "等待明鉴"],
  ["作者终审", "等待汇总"],
];
screen(
  "节点调试与轨迹回放",
  flow,
  head(
    "标准单章创作",
    row(B("返回画布", "workflow"), B("导出流程", "download")),
    "执行记录 · 第 12 章　码头 · 工作流 v3",
  ) +
    grid(
      box(
        sect("运行轨迹", tag("只读回放")),
        lines(
          wfRuns.map(([a, b], i) => [
            a,
            "",
            tag(b, i === 2),
            i === 2 ? "circle-alert" : i < 4 ? "circle-check" : "clock-3",
          ]),
        ),
      ),
      box(
        sect("明鉴 · 记忆核对", tag("未完成")),
        tabs("节点输入|输出片段|调用记录"),
        t("输入依据"),
        quote("“这班船，十七年前就停了。”他说。"),
        small("第 12 章 · 候选一 · 第 9 段"),
        hr,
        call(
          "本次请求超时，未产生有效的核对结论。其他节点结果已保留。",
          "circle-alert",
        ),
        gap,
        p("回放只读取历史记录。若需重新调用模型，请使用隔离的调试副本。"),
        gap,
        A("在副本中调试", "play"),
      ),
      "1fr 1.35fr",
    ),
);

group = "任务、数据与作品维护";
const taskCards = [
  ["标准单章创作", "第 12 章 · 码头", "等待确认", "workflow"],
  ["旧稿分析", "6 / 11 章已分析", "进行中", "scan-text"],
  ["人物一致性复核", "第 11 章 · 旧信", "未完成", "user-round"],
  ["导出 Markdown", "第一卷 · 潮声", "已完成", "download"],
  ["提取章节记忆", "第 10 章 · 夜班", "已完成", "history"],
];
present(
  tasks,
  search("搜索任务"),
  tabs("全部  5|进行中  1|待确认  1|未完成  1|已完成  2") +
    table(
      "2fr 1.2fr 1fr 1.2fr .7fr",
      "任务|作品|状态|进度|操作",
      taskCards.map(([s, m, state, i], j) => [
        rowTitle(i, s, m),
        "雾港",
        tag(state, j < 2),
        j == 1
          ? rail(55)
          : ["待确认章纲", "", "检查超时", "已生成文件", "3 条候选"][j],
        l(["查看章纲", "暂停", "查看原因", "下载", "查看记忆"][j]),
      ]),
    ) +
    gap +
    grid(
      box(
        sect("后台执行", l("排队与恢复", "clock")),
        mut(
          "关闭页面后，已授权的任务会继续执行。需要你确认的步骤会停下，并发送站内通知。",
        ),
      ),
      box(
        sect("最近失败", view("查看轨迹")),
        p("第 11 章 · 明鉴未完成，候选正文仍然保留。"),
      ),
    ),
);
screen(
  "任务确认 · 章纲",
  tasks,
  head(
    "确认本章计划",
    row(B("结束任务", "square"), A("确认并生成第 12 章", "play")),
    "雾港 · 第 12 章　码头",
  ) +
    steps("剧情策划|确认章纲|正文生成|并行审核|作者终审", 1) +
    grid(
      box(
        sect("场景计划", l("重新策划", "refresh-cw")),
        field("开场", "从栈桥上的旧灯写起，林渊核对船票。", "", 85),
        field("转折", "水上传来一句喊声，林渊转身看见长椅上的沈岚。", "", 91),
        field("章末悬念", "在船票的年份处停笔，不交代父亲的下落。", "", 85),
      ),
      box(
        sect("执行设置"),
        line("当前流程", "", "标准单章创作"),
        line("候选稿", "", "1 版"),
        line("自动修订", "", "最多 1 轮"),
        line("作者终审", "", tag("必经步骤")),
        gap,
        call("确认后只写第 12 章。原稿开头两段将保持锁定。", "lock-keyhole"),
        gap,
        view("预览最终输入"),
      ),
      "1.45fr 1fr",
    ),
);
screen(
  "审核失败与独立重试",
  tasks,
  head("人物一致性复核", B("查看轨迹", "history"), "雾港 · 第 11 章　旧信") +
    call(
      "明鉴的审核请求超时。依赖该结论的修订已暂停，已生成的正文仍可阅读。",
      "circle-alert",
    ) +
    gap +
    grid(
      box(
        sect("节点执行情况"),
        lines(
          wfRuns.map(([s, v], i) => [
            s,
            "",
            tag(v, i == 2),
            i === 2 ? "circle-alert" : i < 4 ? "check" : "clock",
          ]),
        ),
      ),
      box(
        sect("记忆核对未完成", tag("可单独重试")),
        gap,
        folio("11", "旧信", "当前候选 · 原稿未改变"),
        quote(oldletter[0]),
        p(
          "服务商已确认本次调用失败。重试仅重新发送核对请求，已完成的正文和文风审核将保留。",
        ),
        gap,
        bt(B("回到正文", "book-open"), A("只重试明鉴", "refresh-cw")),
        hr,
        l("查看清辞的 2 条建议", "messages-square"),
      ),
      "1fr 1.3fr",
    ),
);
present(
  "通知",
  B("全部标为已读", "check-check"),
  tabs("全部通知|待我确认|任务完成|系统消息") +
    box(
      t("今天"),
      sp,
      lines([
        [
          "请确认第 12 章章纲",
          "雾港 · 标准单章创作将在确认后继续",
          l("查看章纲"),
          "list-tree",
        ],
        [
          "有 8 条新记忆等待核对",
          "雾港 · 其中 1 条涉及时间冲突",
          l("核对依据"),
          "history",
        ],
        [
          "人物一致性复核未完成",
          "第 11 章 · 旧信，正文已保留",
          l("查看原因"),
          "circle-alert",
        ],
        [
          "第一卷已导出",
          "雾港 · Markdown 文件已生成",
          l("下载文件"),
          "download",
        ],
      ]),
      gap,
      t("昨天"),
      sp,
      lines([
        [
          "个人技能新版本已保存",
          "对白精修 · v2，已有任务继续使用原版本",
          view("查看版本"),
          "sparkles",
        ],
        [
          "整书备份完成",
          "雾港 · 已通过完整性校验",
          view("管理备份"),
          "database",
        ],
      ]),
    ),
);
const chart = div(
  "chart",
  [42, 52, 61, 46, 72, 85, 54, 67, 77, 39, 68, 88, 62, 40]
    .map((v, i) =>
      div(
        "bar",
        `<span style="height:${i % 3 === 0 ? "65" : "76"}%"></span>` +
          small(6 + i + "日"),
        `height:${v}%`,
      ),
    )
    .join(""),
);
present(
  "创作数据",
  row(B("雾港", "book-open"), B("最近 14 天", "calendar-days")),
  tabs("字数与目标|存稿管理|发布记录|模型用量") +
    stats([
      ["今日净增", "950 字", "手写 800 · 采纳 300 · 删除 150"],
      ["本周净增", "9,643 字", "周目标 14,000 字"],
      ["全书正文", "32,486 字", "目标 100,000 字"],
      ["存稿", "3 章", "按日更一章，可支持 3 天"],
    ]) +
    grid(
      box(
        sect(
          "每日新增",
          row(
            mini("", '<i class="dot"></i>手写'),
            mini("", '<i class="dot" style="background:#b4bf9b"></i>AI 采纳'),
          ),
        ),
        gap,
        chart,
        gap,
        gap,
        small("导入、恢复和切换分支不计入新增量。"),
      ),
      box(
        sect("创作目标", l("编辑", "pencil")),
        gap,
        bt("每日目标", "950 / 2,000"),
        rail(47.5),
        gap,
        bt("本周目标", "9,643 / 14,000"),
        rail(69),
        gap,
        bt("完本目标", "32,486 / 100,000"),
        rail(32),
        hr,
        view("查看存稿与发布记录"),
      ),
      "1.8fr 1fr",
    ),
);
screen(
  "存稿与发布记录",
  "创作数据",
  head(
    "创作数据",
    row(B("发布队列", "list-ordered"), A("标记已发布", "check")),
  ) +
    tabs("字数与目标|存稿管理|发布记录|模型用量", 1) +
    stats([
      ["总库存", "4 章"],
      ["库存折算", "2 天"],
      ["已发布", "4 章"],
      ["连续可发", "2 章 · 1 天"],
    ]) +
    table(
      "1.6fr 1fr 1fr 1fr .75fr",
      "章节|字数|编辑状态|发布记录|操作",
      [9, 8, 7, 6, 5, 4].map((i, j) => [
        ch(i),
        ["3,109", "2,958", "1,274", "2,896", "147", "2,941"][j],
        tag(i === 7 ? "修订中" : "已定稿", i !== 7),
        i <= 4 ? "已发布" : "未发布",
        l(
          i === 7
            ? "继续写"
            : i === 4
              ? "详情"
              : i === 5
                ? "读者预览"
                : "标记发布",
        ),
      ]),
    ) +
    sp +
    small(
      "日更 2 章。第 7 章尚未定稿，当前仅能按顺序发第 5、6 章。发布记录由作者手动维护。",
    ),
);
const backup = "导出与备份";
storypage(
  backup,
  tabs("导出作品|整书备份|恢复记录") +
    grid(
      box(
        sect("文件格式"),
        chiplist(
          [
            ["纯文本 · TXT", "适合阅读与平台投稿"],
            ["Markdown · MD", "保留标题层级与正文段落"],
            ["完整作品包", "含版本、设定、记忆、引用和附件，可用于恢复"],
          ],
          1,
          "file-text",
        ),
        gap,
        sel("导出范围", "第一卷 · 潮声"),
        line("只导出已定稿章节", "未定稿的修订不会包含在内", sw()),
      ),
      box(
        sect("文件预览"),
        div(
          "banner",
          cover(0, 105) +
            div(
              "",
              h("雾港") + sp + mut("第一卷 · 潮声") + small("11 章 · Markdown"),
            ),
          "height:186px;padding:20px",
        ),
        gap,
        field("文件名", "雾港-第一卷.md"),
        call("阅读稿不包含历史版本。需要完整恢复时请选择作品包。", "info", 1),
        gap,
        A("生成导出文件", "download", "full"),
      ),
      "1.16fr 1fr",
    ),
);
screen(
  "整书备份与恢复",
  backup,
  head(backup, A("创建整书备份", "archive")) +
    tabs("导出作品|整书备份|恢复记录", 1) +
    call(
      "备份包含已同步的正文、设定和附件。模型密钥与账号凭据已排除。",
      "shield-check",
    ) +
    gap +
    table(
      "2fr 1fr 1fr 1fr 1fr",
      "恢复点|章节|来源|校验|操作",
      ["今天 14:00", "昨天 17:32", "12 月 15 日", "12 月 10 日"].map((s, i) => [
        row(I("archive"), "雾港 · " + s),
        [13, 12, 11, 9][i] + " 章",
        i % 2 ? "手动备份" : "自动备份",
        tag("已通过", 1, "check"),
        l("预览并恢复"),
      ]),
    ) +
    gap +
    box(
      bt(
        div(
          "",
          h("从本机恢复") +
            sp +
            mut("先核对清单与差异，恢复前自动保存当前状态。"),
        ),
        B("选择作品包", "upload"),
      ),
    ),
);
present(
  "回收站",
  search("搜索已删除的项目"),
  tabs("作品|章节|素材") +
    call("恢复作品后，原有章节和版本将一并返回书架。", "history", 1) +
    gap +
    table("2fr 1fr 1fr 1fr 1fr", "已删除作品|包含章节|原状态|删除日期|操作", [
      ["海雾初稿", "3 章", "草稿", "12 月 16 日", row(l("恢复"), more)],
      ["灯塔手记", "6 章", "筹备中", "12 月 09 日", row(l("恢复"), more)],
    ]) +
    gap +
    small("彻底删除前会列出受影响的正文、附件与任务。备份副本按各自周期保留。"),
);
storypage(
  "作品设置",
  tabs("基础信息|自动调用|记忆策略|模型绑定|隐私") +
    grid(
      box(
        sect("作品资料"),
        row(cover(0, 96), f(field("书名", "雾港") + l("更换封面", "image"))),
        gap,
        grid(sel("题材", "悬疑"), sel("连载状态", "连载中")),
        field(
          "简介",
          "封港的第七天，港口收到了一封来自失踪船只的信。",
          "",
          118,
        ),
        field("完本目标", "100,000 字"),
      ),
      box(
        sect("本书当前策略"),
        line("记忆审核", "普通候选可批量确认", tag("平衡")),
        line("AI 自动调用", "默认使用账号设置", tag("跟随全局", 0)),
        line("主笔连接", "个人写作连接", arr),
        line("禁止外发", "开启后仅使用获准的私有连接", sw(0)),
        hr,
        l("查看所有模型绑定", "blocks"),
      ),
      "1.25fr 1fr",
    ),
  save,
);

group = "个人与站点设置";
const settingsPage = (i, body, act = save) =>
    screen(
      prefs[i].slice(prefs[i].indexOf(" ") + 1),
      prefs[i].slice(prefs[i].indexOf(" ") + 1),
      head(prefs[i].slice(prefs[i].indexOf(" ") + 1), act) + body,
      "prefs",
    ),
  adminPage = (i, body, act = "") =>
    screen(
      "站点 · " + admin[i].split(" ")[1],
      admin[i].split(" ")[1],
      head(admin[i].split(" ")[1], act) + body,
      "admin",
    );
settingsPage(
  0,
  grid(
    box(
      sect("个人信息"),
      row(
        div("av", "作", "width:60px;height:60px;font-size:22px"),
        l("更换头像", "image"),
      ),
      gap,
      field("显示名称", "示例作者"),
      field("登录用户名", "author-example"),
      field("邮箱", "author@example.com", "mail"),
      tag("已验证", 1, "check"),
    ),
    stack(
      box(
        sect("登录与安全", l("个人空间与数据", "database")),
        line("一次性恢复码", "换发后旧码失效", l("重新生成"), "key-round"),
        line("修改密码", "重置后需重新登录", arr, "key-round"),
        line("设备与离线", "管理可信设备与本机缓存", arr, "laptop"),
        line("退出登录", "先检查本机是否有未同步修改", arr, "log-out"),
      ),
      call("设备共享时，请在使用后退出账号。", "shield-check", 1),
    ),
  ),
);
settingsPage(
  1,
  grid(
    box(
      sect("编辑器外观"),
      sel("默认主题", "浅色"),
      grid(sel("正文字号", "18 px"), sel("行高", "1.9 倍")),
      grid(sel("首行缩进", "2 字符"), sel("段距", "0.45 em")),
      line("输入时自动缩进", "导出时保留原始字符", sw()),
      line("打字机模式", "当前行保持在视口中部", sw(0)),
      line("记住当前布局", "下次打开时恢复面板位置", sw()),
    ),
    box(
      sect("正文预览", tag("浅色")),
      hr,
      folio("12", "码头"),
      gap,
      textBody(manuscript.slice(0, 5)),
    ),
  ),
);
settingsPage(
  2,
  div(
    "grid three",
    [
      ["保守", "只使用本地基础校对"],
      ["平衡", "按工作流审稿，定稿后提取"],
      ["智能辅助", "补全、实时检查与伏笔提醒"],
    ]
      .map(([a, b], i) =>
        div(
          "entry " + (i == 1 ? "selected" : ""),
          radio(i === 1) + f(t(a) + small(b)),
        ),
      )
      .join(""),
  ) +
    gap +
    grid(
      box(
        sect("写作过程中"),
        line("本地基础校对", "无需模型", sw()),
        line("行内补全", "停笔后触发，组词期间不触发", sw(0)),
        line("实时剧情一致性", "完成段落后检查历史事实", sw(0)),
        line("人物行为偏差提醒", "根据已确认的人物档案判断", sw(0)),
        line("伏笔遗漏提醒", "完成章节时检查", sw(0)),
      ),
      box(
        sect("审核与定稿"),
        line("定稿前自动审稿", "作品设置优先", tag("按工作流")),
        line("定稿后记忆提取", "提取失败不撤销定稿", sw()),
        line("人物状态提取", "生效前遵循本书记忆策略", sw()),
        gap,
        call("历史重分析、全书分析、整章生成始终需要手动开始。", "hand"),
        gap,
        B("关闭所有 AI 辅助", "power"),
      ),
    ),
);
settingsPage(
  3,
  grid(
    box(
      sect("当前浏览器", tag("个人设备")),
      line("允许离线写作", "断网刷新后仍可编辑已缓存章节", sw()),
      line("缓存最近章节", "目录、人物和大纲会同步保存", sw()),
      line("保持登录", "仅在自己的设备上开启", sw()),
      gap,
      call(
        "登录过期后本机修改仍保留，需使用原账号重新登录才能同步。",
        "shield-check",
      ),
      gap,
      B("改为共享设备", "monitor"),
    ),
    box(
      sect("本机稿件"),
      line("雾港", "2 章未同步", tag("仅本机", 0), "book-open"),
      line("青山以北", "最近编辑的 3 章", tag("已同步"), "book-open"),
      gap,
      call("退出或清理前，先导出本机未同步的章节。", "cloud-off", 1),
      gap,
      B("导出本机副本", "download", "full"),
      sp,
      l("检查同步情况", "refresh-cw"),
    ),
  ),
);
settingsPage(
  4,
  tabs("按模型|按作品|按任务", 0, B("本月", "calendar-days", "compact")) +
    stats([
      ["调用次数", "32", "含未采纳候选"],
      ["输入 Token", "142,600"],
      ["输出 Token", "32,820"],
      ["含估算金额", "¥ 4.80", "另有 8 次费用未知"],
    ]) +
    table("1.65fr 1fr 1fr 1fr 1fr 1fr", "模型连接|调用|输入|输出|金额|依据", [
      ["个人写作连接", "16", "82,300", "23,100", "¥ 3.60", tag("服务商")],
      ["审稿连接", "8", "41,200", "7,100", "约 ¥ 1.20", tag("估算", 0)],
      ["本地服务", "8", "19,100", "2,620", "未知", tag("无单价", 0)],
    ]) +
    gap +
    call(
      "金额仅供统计。未提供单价的调用仍记录用量，未知金额不计入合计。",
      "info",
      1,
    ),
  B("导出记录", "download"),
);
adminPage(
  0,
  stats([
    ["当前档位", "标准 B", "管理员可调整"],
    ["运行中任务", "2 / 3", "1 个任务等待执行"],
    ["待审公共资源", "3 项", "2 个技能、1 个工作流"],
    ["最近备份", "今日", "完整性校验通过"],
  ]) +
    grid(
      box(
        sect("服务状态", view("配置")),
        lines([
          ["Web / API", "页面与写作接口", tag("可用"), "panels-top-left"],
          ["Worker", "生成与分析任务", tag("可用"), "workflow"],
          ["PostgreSQL", "稿件与任务记录", tag("可用"), "database"],
        ]),
        gap,
        call(
          "运行概览仅显示任务类型和状态，不显示书稿与密钥。",
          "shield-check",
          1,
        ),
      ),
      box(
        sect("后台任务", view("操作日志")),
        line("旧稿分析", "任务 0042", tag("进行中")),
        rail(64),
        line("单章审稿", "任务 0043", tag("进行中")),
        rail(25),
        line("导出作品", "任务 0044", tag("排队中", 0)),
        gap,
        view("查看备份状态"),
      ),
    ),
  B("刷新", "refresh-cw"),
);
adminPage(
  1,
  tabs("全部账号|待验证|已禁用", 0, search("搜索用户名")) +
    table(
      "1.6fr 1fr 1fr 1.3fr 1fr",
      "用户名|角色|状态|邮箱验证|管理",
      [
        "admin-example",
        "author-example",
        "editor-example",
        "guest-example",
        "archive-example",
      ].map((s, i) => [
        row(I("user-round"), s),
        i ? "作者" : "管理员",
        tag(i === 4 ? "已禁用" : i === 3 ? "待验证" : "正常", i < 3),
        i < 3 ? "已验证" : "未验证",
        l("管理权限"),
      ]),
    ) +
    gap +
    call(
      "账号权限用于管理功能访问，无法授予读取其他作者私稿的权限。",
      "shield-check",
      1,
    ),
  add("创建账号"),
);
adminPage(
  2,
  grid(
    box(
      sect("注册方式", l("管理邀请码", "ticket")),
      stack(
        ...[
          ["开放注册", "任何用户均可创建账号"],
          ["仅邀请码", "需要有效且未使用的邀请码"],
          ["关闭注册", "仅管理员可新建账号"],
        ].map(([a, b], i) =>
          div(
            "entry " + (!i ? "selected" : ""),
            radio(!i) + f(t(a) + small(b)),
          ),
        ),
      ),
      hr,
      line("新账号需要验证邮箱", "启用前需完成发信测试", sw()),
      line("允许邮件找回密码", "只发往已验证的邮箱", sw()),
    ),
    box(
      sect("发信设置", tag("已验证")),
      field("SMTP 主机", "smtp.example.com"),
      grid(field("端口", "587"), sel("传输方式", "STARTTLS")),
      field("发件邮箱", "mailer@example.com"),
      field("服务密码", "••••••••••••", "eye-off"),
      B("发送测试邮件", "send"),
      gap,
      small("调整注册策略不会锁定已有账号。"),
      gap,
      t("预览注册与找回"),
      sp,
      row(l("用户名注册"), l("邀请注册"), l("注册已关闭")),
    ),
  ),
  save,
);
adminPage(
  3,
  tabs("待审核  3|已发布|已退回") +
    split(
      liblist(
        "待审提交",
        [
          ["对白精修", "技能 · v2"],
          ["伏笔检查", "技能 · v1"],
          ["标准单章创作", "工作流 · v3"],
        ],
        0,
        "package",
      ),
      box(
        sect("对白精修", tag("文本技能")),
        facts([
          ["提交版本", "v2"],
          ["分享范围", "当前站点"],
          ["包含文件", "SKILL.md、对白示例.md"],
          ["权限", "仅使用本次获准的文本"],
        ]),
        gap,
        sub(
          t("内容预览"),
          sp,
          p(
            "找出角色之间重复的措辞，引用具体段落，解释每一处可能偏离人物语气的地方。",
          ),
        ),
        gap,
        bt(B("退回并说明原因"), A("审核通过", "check")),
      ),
    ),
);
adminPage(
  4,
  grid(
    box(
      sect("本地备份", tag("标准策略")),
      field("备份目录", "/backups/lullomi", "folder"),
      grid(sel("完整备份", "每天"), field("执行时间", "02:00", "clock")),
      line("升级前创建恢复点", "校验失败时停止升级", sw()),
      line("完整性校验", "备份失败时通知管理员", sw()),
      hr,
      mut("每日保留 14 天，每周保留 8 周，每月保留 6 个月。"),
      gap,
      save,
    ),
    box(
      sect("最近恢复点"),
      lines(
        ["今天 02:00", "昨天 02:00", "12 月 17 日", "12 月 16 日"].map((x) => [
          x,
          "完整备份 · 校验通过",
          l("预览"),
          "database",
        ]),
      ),
      gap,
      call(
        "仅覆盖已同步到服务器的数据。恢复后，未完成的模型任务会暂停。",
        "info",
        1,
      ),
      gap,
      B("恢复演练", "history"),
    ),
  ),
  A("立即备份", "database-backup"),
);
adminPage(
  5,
  div(
    "grid three",
    [
      ["轻量 A", "2 核 · 2 GB"],
      ["标准 B", "2～4 核 · 4～8 GB"],
      ["高性能 C", "8 核 · 16 GB 起"],
    ]
      .map(([a, b], i) =>
        div(
          "entry " + (i === 1 ? "selected" : ""),
          radio(i === 1) + f(t(a) + small(b)),
        ),
      )
      .join(""),
  ) +
    gap +
    grid(
      box(
        sect("任务与存储"),
        field("后台并发任务数", "3"),
        field("单次上传大小", "50 MB"),
        sel("全书分析", "分批并行"),
        call("资源限制与费用统计独立。", "info", 1),
      ),
      box(
        sect("站点设置"),
        field("站点名称", "Lullomi"),
        line("允许连接私有模型", "仅允许部署者核准的服务", sw()),
        line("公开注册", "在注册与验证页管理", arr),
        line("管理公共技能", "发布前由管理员审核", sw()),
      ),
    ),
  save,
);
adminPage(
  6,
  row(
    search("查找操作或资源编号", 320),
    B("全部类型", "list-filter"),
    B("最近七天", "calendar-days"),
  ) +
    gap +
    table("1fr 1fr 1.45fr 1fr .7fr", "时间|操作者|操作|对象|结果", [
      ["今天 14:32", "站点管理员", "审核技能", "技能 008", tag("通过")],
      ["今天 11:08", "站点管理员", "调整任务并发", "站点配置", tag("成功")],
      ["今天 02:00", "系统", "验证完整备份", "备份 042", tag("成功")],
      ["昨天 18:25", "站点管理员", "创建邀请码", "邀请 017", tag("成功")],
      ["昨天 15:50", "站点管理员", "测试发信", "邮件配置", tag("失败", 0)],
    ]) +
    gap +
    small("日志仅保留操作信息。书稿、提示词和密钥均不写入日志。"),
);

group = "关键操作与主题对照";
const special = (s, desc, body, tools = "", name = s) =>
  page(
    name,
    top("雾港/第 12 章　码头") +
      div("main", head(s, tools, desc) + body, "padding:38px 90px"),
  );
special(
  "发送前预览",
  "本次任务 · 第 12 章 · 只生成一章",
  grid(
    box(
      sect("实际发送内容", tag("执笔 · 第 1 版")),
      tabs("作者指令|历史正文|人物与设定|技能"),
      quote("从码头长椅处续写，让林渊发现船票上的日期。保留父亲下落的悬念。"),
      gap,
      t("锁定的开头"),
      sp,
      p(manuscript[0]) + p(manuscript[1]),
      hr,
      bt(t("排除项"), tag("2 项", 0)),
      line("父亲的真实下落", "作者秘密 · 当前视角不可见", I("lock-keyhole")),
      line("第 13 章　夜渡", "后续计划 · 尚未发生", I("eye-off")),
    ),
    box(
      sect("模型与授权", l("更改")),
      facts([
        ["主笔", "个人写作连接"],
        ["服务地址", "model.example.com"],
        ["审核", "明鉴 · 审稿连接"],
        ["备用模型", "未授权"],
      ]),
      gap,
      bt(t("上下文窗口"), "8,240 / 32,768"),
      rail(25),
      sp,
      small("含预留输出空间。预计费用未知。"),
      gap,
      call("审核节点须等正文生成后再预览。", "info", 1),
      gap,
      A("确认并生成第 12 章", "play", "full"),
    ),
    "1.4fr 1fr",
  ),
  B("返回调整", "arrow-left"),
);
special(
  "作者终审",
  "第 12 章　码头 · 已完成 1 轮修订",
  grid(
    box(
      sect("待采纳正文", row(tag("候选一"), l("对照原稿", "columns-2"))),
      gap,
      textBody(manuscript.slice(0, 6)),
      hr,
      small("当前草稿 R7 · 应用前将自动创建快照"),
    ),
    box(
      sect("审稿结果", tag("等你确认")),
      line("记忆核对", "1 处年份需要核实", view("查看"), "scan-search"),
      line("文风审核", "已处理 2 条建议", tag("完成", 0), "feather"),
      line("定稿后提取记忆", "平衡模式 · 待作者确认", sw(), "history"),
      gap,
      call(
        "采纳到草稿后还可以修改。定稿会替换当前生效版本，不会自动生成下一章。",
        "info",
        1,
      ),
      gap,
      B("退回并说明修改要求", "rotate-ccw", "full"),
      sp,
      B("采纳到草稿", "file-pen-line", "full"),
      sp,
      A("采纳并定稿", "check", "full"),
    ),
    "1.5fr 1fr",
  ),
  B("暂不处理", "clock"),
);
special(
  "记忆审核策略",
  "雾港 · 仅对本书生效",
  div(
    "grid three",
    [
      ["严谨", "每条候选都需要逐条确认。"],
      ["平衡", "普通候选可以批量确认。"],
      ["自动", "有明确原文且通过校验的普通事实可自动生效。"],
    ]
      .map(([s, m], i) =>
        div(
          "box " + (i === 1 ? "selected" : ""),
          row(radio(i === 1), h(s)) + sp + mut(m),
        ),
      )
      .join(""),
  ) +
    gap +
    table("1.35fr 1.6fr 1fr 1fr", "变化类型|示例|生效方式|复核依据", [
      ["地点变化", "林渊抵达码头", "批量确认", "原文段落"],
      ["物品归属", "沈岚拿走船票", "批量确认", "持有记录"],
      ["重要身份变化", "寄信人的身份揭晓", "逐条审核", "揭晓章节"],
      ["冲突与锁定项", "同一把钥匙出现两处", "逐条审核", "冲突双方"],
    ]) +
    gap +
    call(
      "切换策略不会自动批准既有待审记忆。重要变化与冲突始终由作者核对。",
      "shield-check",
    ),
  save,
);
special(
  "确认整书恢复",
  "先预览差异，恢复前将保存当前状态。",
  grid(
    box(
      sect("恢复点 · 昨天 17:32", tag("完整性校验通过")),
      table("1fr 1fr 1fr", "内容|当前|恢复后", [
        ["正文", "13 章", "12 章"],
        ["已确认记忆", "48 条", "43 条"],
        ["人物", "4 人", "4 人"],
        ["世界设定", "9 项", "8 项"],
      ]),
      gap,
      call("第 13 章仍可从恢复前快照找回，原有版本历史保留。", "history"),
    ),
    box(
      sect("恢复范围"),
      line("章节与正文", "恢复所选时点的草稿与定稿", tick()),
      line("设定与大纲", "同时恢复锁定状态", tick()),
      line("记忆与引用", "复核已失效的来源", tick()),
      hr,
      mut("恢复后旧任务不会自动重跑，当前操作不会创建任何模型请求。"),
      gap,
      bt(B("取消"), A("创建快照并恢复", "history")),
    ),
  ),
);
special(
  "调试单个节点",
  "标准单章创作 v3 · 明鉴 · 隔离副本",
  grid(
    box(
      sect("测试输入", l("选用样稿", "file-text")),
      field("待审段落", manuscript[8], "", 108),
      field("参考事实", oldletter[5], "", 105),
      sel("模型连接", "审稿连接"),
      bt(small("调试会按实际请求统计用量。"), A("运行调试", "play")),
    ),
    box(
      sect("最近一次输出", tag("待核实")),
      tabs("审核结果|结构化输出|调用记录"),
      t("两处年份需要核对"),
      quote(manuscript[8]),
      p(
        "角色说渡轮已停航十七年，信中却提到十六年前仍见过这班船。信件真实性尚未确认。",
      ),
      hr,
      line("定位证据", "第 11 章　旧信 · 第 6 段", arr, "link"),
      gap,
      call("调试结果不会写入正文或长期记忆。", "shield-check"),
    ),
  ),
  B("返回画布", "workflow"),
);
special(
  "导入工作流",
  "先查看模板依赖，再绑定本书的模型和资料。",
  grid(
    box(
      sect("标准单章创作", tag("v3")),
      sp,
      t("包含 6 个节点"),
      gap,
      lines([
        ["策划与正文", "星衍、执笔", tag("可用"), "pen-line"],
        ["并行审核", "明鉴、清辞", tag("可用"), "git-branch"],
        ["汇总与作者确认", "有限修订 · 作者终审", tag("可用"), "check-check"],
      ]),
      gap,
      mut("分享包不含原作者密钥、书稿或运行记录。"),
    ),
    box(
      sect("本书绑定"),
      sel("主笔连接", "个人写作连接"),
      sel("审稿连接", "审稿连接"),
      sel("作品专属技能", "对白精修 · v2"),
      sel("知识库", "雾港 · 本书资料"),
      gap,
      A("导入个人工作流", "download", "full"),
    ),
  ),
  B("取消"),
);
special(
  "分享技能",
  "只提交选中的文件，审核通过后在当前站点公开。",
  grid(
    box(
      sect("对白精修 · v2", tag("个人技能")),
      line(row(tick(), "SKILL.md"), "技能说明与提示词", tag("必选", 0)),
      line(row(tick(), "对白示例.md"), "已检查的参考样例"),
      line(row(tick(0), "私人笔记.md"), "仅自己可见"),
      hr,
      call("系统默认排除测试书稿、密钥、执行日志和模型连接。", "shield-check"),
    ),
    box(
      sect("提交预览"),
      field("标题", "对白精修"),
      field(
        "简介",
        "对照人物动机和习惯用语，找出重复对白并给出修改建议。",
        "",
        116,
      ),
      bt("已选择 2 个文件", l("预览内容")),
      gap,
      A("提交站内审核", "upload", "full"),
    ),
  ),
  B("导出 ZIP", "download"),
);
special(
  "整章生成中",
  "已授权第 12 章 · 关闭页面后任务继续",
  grid(
    box(
      sect("候选一", tag("生成中")),
      gap,
      textBody(manuscript.slice(0, 6)),
      sp,
      stat("已收到的文字会保留", "save"),
    ),
    box(
      sect("任务进度", l("查看工作流")),
      lines([
        ["星衍 · 章纲", "已确认", I("check"), "list-tree"],
        ["执笔 · 正文", "正在生成", tag("运行中"), "pen-line"],
        ["明鉴与清辞", "等待正文完成", "", "book-open-check"],
        ["作者终审", "等待候选稿", "", "user-round"],
      ]),
      gap,
      call("暂停后可追加指令。已发出的请求仍可能计入用量。", "info", 1),
      gap,
      bt(B("结束任务", "square"), A("暂停并调整", "pause")),
    ),
    "1.5fr 1fr",
  ),
  B("返回写作台", "arrow-left"),
);
const alt = (title, bg, paperColor, ink, muted, accent, border) =>
  page(
    "专注主题 · " + title,
    `<style>#frame{background:${bg};color:${ink};--b:${accent};--l:${border};--m:${muted}}.top,.footer{background:${paperColor}}.tool,.btn{background:${paperColor};color:${ink};border-color:${border}}.logo path{fill:${accent}}.paper{background:${paperColor};padding-inline:64px}.tag{color:${accent};background:${bg}}</style>` +
      top(
        "雾港/第 12 章　码头",
        tool("type", title + " · 18 px") +
          vr +
          stat() +
          B("退出专注", "minimize", "compact"),
      ) +
      div("editor", paper(manuscript) + footer),
  );
alt("暖纸", "#EEE8DA", "#FBF5E8", "#362E26", "#65594B", "#735120", "#ddd2be");
alt("深色", "#15191D", "#1D2329", "#EBEFF1", "#AFBEC7", "#73D9C5", "#353b42");

group = "补充页面与交互状态";
auth(
  "重置密码",
  "为当前账号设置新的登录密码。",
  field("新密码", "••••••••••••", "eye-off") +
    field("再次输入新密码", "••••••••••••", "eye-off") +
    A("保存并返回登录", "", "full") +
    gap +
    l("返回登录", "arrow-left"),
);
page(
  "第一章 · 未配置模型",
  bar() +
    div(
      "body",
      div(
        "editSide",
        tabs("目录|大纲", 0, I("panel-left-close")) +
          search("查找章节", 199) +
          sp +
          bt(mini("chevron-down", "第一卷 · 潮声"), I("plus")) +
          sp +
          nav("pen-line", "01　旧航线", 1) +
          hr +
          B("新建章节", "plus", "full"),
      ) +
        div(
          "editor",
          div(
            "tabbar row",
            div("row on", "第 1 章　旧航线" + I("x")) + I("plus"),
          ) +
            tools +
            div(
              "paper",
              div(
                "chapterHead",
                div("eyebrow", "第 一 章") +
                  "<h1>旧航线</h1>" +
                  div("draft", tag("草稿", 0)),
              ) +
                gap +
                div(
                  "mut",
                  '<span class="cursor"></span>在这里写下第一段…',
                  "font-size:18px;padding-left:36px",
                ),
            ) +
            div(
              "footer between",
              row("本章 0 字", vr, "全书 0 字") +
                row("今日 0 / 2,000 字", vr, "第一卷"),
            ),
        ) +
        div(
          "editRight",
          assistTabs(0) +
            sq("pen-line") +
            gap +
            h("可以直接开始写作") +
            sp +
            mut("尚未配置模型。手写、保存和导出均可使用。") +
            gap +
            B("添加模型连接", "blocks") +
            hr +
            l("查看本章资料", "book-open"),
        ),
    ),
);
storypage(
  "故事大纲",
  tabs(
    "树形大纲|剧情卡片|剧情线",
    1,
    row(B("第一卷 · 潮声", "book-open"), B("主线", "git-branch")),
  ) +
    div(
      "grid three",
      [
        [
          "11",
          "旧信",
          "已定稿",
          "拆信",
          "林渊认出落款上的字迹，唯独日期被蜡封住。",
          "父亲的笔迹",
          "阅读原文",
        ],
        [
          "12",
          "码头",
          "修订中",
          "登上栈桥",
          "有人隔着水叫住林渊。沈岚递来一张十七年前的船票。",
          "停航年份",
          "编辑剧情卡",
        ],
        [
          "13",
          "夜渡",
          "计划中",
          "沿岸找船",
          "林渊沿着东侧航道追踪那艘没有开灯的渡船。",
          "铜钥匙",
          "编辑剧情卡",
        ],
      ]
        .map(([n, s, m, scene, desc, key, op], i) =>
          box(
            bt(num(n), tag(m, i === 1)),
            gap,
            h(s),
            hr,
            t(scene),
            sp,
            div("", desc, "min-height:96px;line-height:1.9;font-size:16px"),
            tag(key, 0, "bookmark"),
            hr,
            bt(l(op, "arrow-up-right"), more),
          ),
        )
        .join(""),
    ) +
    gap +
    call("计划中的剧情只用于策划，不计入已发生的事实。", "info", 1),
  add("新建剧情卡"),
  "剧情卡片",
);
storypage(
  analysis,
  bt(t("分析范围"), l("查看已分析章节", "history")) +
    sp +
    grid(
      div(
        "entry selected",
        radio(1) + f(t("全书分析") + mut("从第一章到最新草稿")),
      ),
      div(
        "entry",
        radio(0) + f(t("手动选章") + mut("按卷、章节范围或不连续多选")),
      ),
    ) +
    gap +
    grid(
      box(
        sect("全书范围", tag("13 章")),
        lines([
          ["第 1 至 6 章", "与上次分析的正文版本一致", tag("复用 6 章", 0)],
          ["第 7 至 11 章", "使用当前定稿", tag("待分析 5 章")],
          [
            "第 12 至 13 章",
            "使用当前草稿，结果与定稿分开",
            tag("待分析 2 章"),
          ],
        ]),
        gap,
        call("草稿分析结果保留为候选，不能作为已确认历史。", "book-open", 1),
      ),
      box(
        sect("本次分析"),
        facts([
          ["实际处理", "7 章 · 17,230 字"],
          ["分析模型", "明鉴 · 个人连接"],
          ["服务地址", "model.example.com"],
          ["预计用量", "约 24,600 Token"],
          ["预计费用", "未知"],
        ]),
        sp,
        A("开始分析 7 章", "play", "full"),
        sp,
        small("已完成章节可以复用，失败章节可单独重试。"),
      ),
      "1.15fr 1fr",
    ),
  B("查看任务", "list-checks"),
  "旧稿分析 · 全书",
);
storypage(
  analysis,
  stats([
    ["已导入", "13 章"],
    ["分析完成", "11 章"],
    ["未完成", "2 章"],
    ["待确认记忆", "8 条"],
  ]) +
    gap +
    call(
      "第 7、8 章尚无可用证据。涉及这段时间的事件暂列为「待核实」。",
      "circle-help",
    ) +
    gap +
    table("1.4fr 1fr 1.5fr 1fr .8fr", "章节|当前版本|分析结果|记忆候选|操作", [
      [ch(6), "定稿 v2", tag("复用成功", 0), "2 条", l("查看")],
      [ch(7), "定稿 v1", "请求超时", "未知", l("重试")],
      [ch(8), "定稿 v3", "原依据已失效", "待分析", l("重新分析")],
      [ch(9), "定稿 v1", "已完成", "1 条", l("查看")],
      [ch(10), "定稿 v2", "已完成", "无新增", l("查看")],
    ]) +
    gap +
    bt(mut("第一卷 · 第 6 至 10 章"), A("审核记忆候选", "list-checks")),
  B("返回分析范围", "arrow-left"),
  "旧稿分析 · 证据缺口",
);
special(
  "临时切换模型",
  "仅用于第 12 章本次生成，不改变默认连接。",
  grid(
    box(
      sect("选择主笔模型"),
      chiplist(
        [
          ["个人写作连接", "writer-example · 默认主笔"],
          ["本地服务", "local-writer · 仅限站点内网"],
          ["审稿连接", "review-example · 远程服务"],
        ],
        1,
        "blocks",
      ),
      gap,
      l("管理模型连接", "settings"),
    ),
    box(
      sect("本次授权"),
      facts([
        ["模型", "local-writer"],
        ["接收地址", "model.lan"],
        ["上下文", "16,384 Token"],
        ["预计费用", "未知"],
      ]),
      line("允许使用备用连接", "本次仅允许调用选定的服务。", sw(0)),
      gap,
      call("连接失败时暂停，等待你决定是否重新发送。", "shield-check"),
      gap,
      A("仅本次使用", "check", "full"),
    ),
  ),
  B("取消"),
);
special(
  "原稿已发生变化",
  "第 12 章 · 第 4 段　 /　 生成期间你修改了这一段。",
  div(
    "grid three",
    [
      ["生成时原稿", "R7", manuscript[3]],
      [
        "当前草稿",
        "R8",
        "他忍住了，没回头。那个声音又叫了一遍，这次近得像是贴在耳边。",
      ],
      [
        "AI 建议",
        "候选一",
        "他没回头。声音从水面上传来，中间夹着旧收音机似的杂音。",
      ],
    ]
      .map(([label, ver, body], i) =>
        box(
          bt(t(label), tag(ver, i == 1)),
          hr,
          div("", body, "font-size:17px;line-height:2;min-height:158px"),
          i
            ? B(i === 1 ? "保留当前段落" : "使用建议段落", "check")
            : mut("仅作对照"),
        ),
      )
      .join(""),
  ) +
    gap +
    box(
      sect("合并预览", tag("待确认")),
      field(
        "",
        "他忍住了，没回头。声音从水面上传来，中间夹着旧收音机似的杂音。",
        "",
        96,
      ),
      bt(
        small("确认后新建草稿版本，保留原有两稿。"),
        A("确认合并到草稿", "git-merge"),
      ),
    ),
  B("稍后处理"),
  "选区改写 · 三稿合并",
);
page(
  "批注与书签",
  editor(
    "辅助",
    paper(selected),
    tabs("批注  2|书签  3", 0, I("panel-right-close")) +
      bt(t("第 12 章　码头"), l("待定位", "map-pin")) +
      gap +
      box(
        bt(tag("第 4 段"), more),
        gap,
        quote("像从一台受潮的收音机里传出来的。"),
        gap,
        p("这里的杂音和第四章里是同一种吗？留个线索给后面。"),
        gap,
        bt(small("我 · 刚刚"), l("标为已解决")),
      ) +
      gap +
      box(
        bt(tag("第 8 段", 0), more),
        gap,
        p("补一处旧制服的细节，让读者认出沈岚。"),
        gap,
        small("我 · 昨天"),
      ) +
      push +
      compose("给选中的段落写批注…", "添加批注"),
  ),
);
page(
  "本章查找与替换",
  editor(
    "辅助",
    paper(
      manuscript
        .slice(0, 9)
        .map((x) => x.replaceAll("船票", "<mark>船票</mark>")),
    ),
    tabs("查找|替换", 1, I("panel-right-close")) +
      bt(t("当前章节"), l("跨章替换", "replace")) +
      sp +
      field("查找内容", "船票", "search") +
      field("替换为", "旧船票") +
      bt(
        mut("第 1 处，共 2 处"),
        row(B("", "chevron-up"), B("", "chevron-down")),
      ) +
      gap +
      grid(B("替换此处"), A("全部替换")) +
      hr +
      t("匹配段落") +
      sp +
      line("第 2 段", "林渊把船票翻过来…", arr) +
      line("第 8 段", "膝盖上还压着一摞船票。", arr) +
      push +
      call("批量替换前会保存当前版本。", "history", 1),
  ),
);
screen(
  "导入技能包",
  skill,
  head("导入技能包", B("取消导入"), "对白精修.zip · 预览文件并检查当前版本") +
    grid(
      box(
        sect("文件清单", tag("2 项可导入")),
        lines([
          ["SKILL.md", "技能说明与提示词", tag("必选"), "file-text"],
          ["references/示例.md", "参考样本", tick(), "file-text"],
          [
            "scripts/check.py",
            "外来脚本不参与运行",
            tag("已排除", 0),
            "file-code",
          ],
        ]),
        gap,
        call("仅导入选中的文本和模板，不会执行脚本。", "shield-check"),
      ),
      box(
        sect("同名技能已存在"),
        field("技能名称", "对白精修"),
        sel("处理方式", "保存为新版本"),
        line("当前版本", "个人 · 已挂载至执笔、清辞", tag("v2", 0)),
        line("导入版本", "先保留为草稿，测试后再启用", tag("v3")),
        gap,
        A("导入为草稿", "upload", "full"),
      ),
    ),
);
screen(
  "模型连接测试",
  model,
  head(
    "连接测试结果",
    B("返回连接设置", "arrow-left"),
    "个人写作连接 · writer-example",
  ) +
    stats([
      ["连接状态", "可用", "已收到示例回复"],
      ["首字耗时", "1.2 秒"],
      ["总用量", "56 Token"],
      ["本次费用", "未知", "服务未返回金额"],
    ]) +
    gap +
    grid(
      box(
        sect("能力检测"),
        lines([
          ["文本对话", "已收到完整回复", tag("通过")],
          ["流式输出", "已收到分段内容", tag("通过")],
          ["结构化输出", "服务未声明支持情况", tag("待确认", 0)],
        ]),
      ),
      box(
        sect("测试记录"),
        facts([
          ["服务地址", "model.example.com"],
          ["请求内容", "请回复「连接成功」。"],
          ["模型回复", "连接成功。"],
        ]),
        gap,
        call("本次测试未发送作品内容。", "shield-check", 1),
        gap,
        B("再次测试", "refresh-cw"),
      ),
    ),
);

// 拆书以个人资料为边界，示例小说不出现在作者书架。
group = "拆书";
const studyPage = (title, body, goal) =>
  page(
    "拆书 · " + title,
    globeNav("创作资源") + div("shelf study", body),
    goal,
  );
const jump = (id, text, css = "") =>
  '<a class="' + css + '" data-goto="' + id + '">' + text + "</a>";
const studyCrumb = (name, more = "") =>
  bt(row(jump(34, "创作资源"), arr, jump(87, "拆书"), arr, mut(name)), more);
const studyCover = (width) => cover(1, width).replace("青山以北", "渡山人");
const studyData = [
  [
    "世界观",
    "石碑会回应谁的乡音？",
    "规则与代价",
    "渡口的石碑会回应归乡人的乡音。据掌柜说，外乡人只能跟着走。",
    "第一章　问路",
    "阿照指着石碑问路，石碑一声不响。",
    "掌柜说，只有归乡的人才能问路。同行的人可以跟着走。",
    "掌柜用乡音喊了一声乳名，碑上的字便排成了一条山路。",
    "人物说法",
    "掌柜给出了通行条件，石碑随后回应了乡音。这里能确认一次成功问路，尚不能断定所有渡口都遵循同一条规则。",
    "让人物先碰壁，再让另一个人示范同一动作。读者能从两次不同的结果里看懂世界的规则。",
  ],
  [
    "文风",
    "用短句把声音留在段尾",
    "句式与感官",
    "视角跟着阿照走。先写近处的袖口，再望向对岸，最后用一声轻响收住段落。",
    "第二章　听水",
    "阿照蹲下去，把湿透的袖口一点点拧干。对岸的炊烟越过屋脊，铺到河面上。",
    "水滴进船舱。嗒。",
    "她摸了摸耳朵。那声音还在。",
    "阅读判断",
    "前两句从袖口写到对岸，接着用两个句号截断节奏。单独成句的“嗒”把注意力从远处的炊烟拉回船舱。",
    "写安静时，先铺开远景，再让一个近处的声音单独成句。若整段都用短句，停顿反而不明显。",
  ],
  [
    "写作手法",
    "让同一句问话换一个意思",
    "重复与反转",
    "问句先是渡船上的例行招呼，再问时，阿照开始怀疑艄公就是父亲。",
    "第五章　认亲",
    "上船那天，艄公也这样问过她。那时她只当他在清点客人。",
    "“家里还有谁？”",
    "这回他把船钱推了回来。阿照盯着他手背上那块和自己一模一样的胎记。",
    "阅读判断",
    "问句原封不动地重现。退回船钱打破了买卖关系，胎记给出新的解释，读者也会回想第一次问话。",
    "先让一句日常问话在普通场景里成立。再次出现时只改一个动作，让读者自己发现两人关系变了。",
  ],
  [
    "情节结构",
    "从找渡口到决定留下",
    "转折与选择",
    "前两章交代回乡的目标，中段让阿照拿到返程票，结尾她要决定是否再坐船离开。",
    "第六章　回山",
    "船一靠岸，她就看见母亲留下的那间小屋。",
    "阿照把返程的船票撕成两半，递给艄公一半。",
    "“开春你来。我给你留门。”",
    "阅读判断",
    "返程票给阿照留了一条退路。撕票回应了她还要不要离开，收束的是另一条关于归属的线。",
    "把开篇追逐的物件留到结尾。最后一次让人物主动处置它，用行动回答开篇的问题。",
  ],
  [
    "人物关系",
    "阿照与艄公从交易走向试探",
    "动机与关系",
    "阿照追问母亲的往事，艄公却只说船已靠岸。一个执意留下，一个急于送客。",
    "第五章　认亲",
    "“你认得我娘？”她追到船尾。",
    "艄公把缆绳打了个死结。“姑娘，船到岸了。”",
    "她也不下船。",
    "人物推断",
    "阿照追问又拒绝下船，显出她要得到回答。艄公没有直接否认，两人血缘关系仍待核实。",
    "先写清两个人各自想结束什么、想继续什么。让动作阻挡对方的目标，对话自然会有张力。",
  ],
  [
    "伏笔与回收",
    "缺了一角的铜钱再次出现",
    "线索与回收",
    "第三章的铜钱留下一个缺口。第五章出现的旧物解释了缺口的去向，又留下了新的问题。",
    "第五章　认亲",
    "过青石桥时捡到的那枚铜钱，她一直贴身收着。",
    "艄公解下颈间的铜片，正好补上了那一角。",
    "谁也没说话。",
    "部分回收",
    "两块物件可以拼合，缺角的来历仍未交代。这一幕能说明两件旧物有关，不能单凭它认定人物身份。",
    "给线索一个读者能记住的具体形状。回收时先兑现一个小问题，再用物件的归属引出更大的问题。",
  ],
];
const titles = ["问路", "听水", "青石桥", "借火", "认亲", "回山"];
const studyHeader = (name, action = "") =>
  studyCrumb("渡山人", action) +
  div(
    "studyTitle",
    studyCover(51) +
      div("", mut("渡山人　·　原书共 6 章") + "<h1>" + name + "</h1>"),
  );
const studyTabs = (idx) =>
  div(
    "studyTabs",
    ["报告总览", ...studyData.map((x) => x[0])]
      .map((a, i) => jump(91 + i, a, i === idx ? "here" : ""))
      .join(""),
  );
const reportLink = () => jump(91, "查看报告" + I("arrow-up-right"));
studyPage(
  "上传小说",
  bt(
    row(jump(34, "创作资源"), arr, mut("拆书")),
    mini("lock-keyhole", "仅自己可见"),
  ) +
    gap +
    div(
      "bookBand studyBand",
      landscape() +
        div(
          "bandtype",
          mini("book-open", "阅读与研究") +
            "<h1>拆书</h1>" +
            p("从一段原文，读懂作者怎样写出一个世界。"),
        ),
    ) +
    gap +
    grid(
      div(
        "studyDrop",
        I("book-up") +
          h("把小说拖到这里") +
          p("支持 TXT、Markdown、DOCX 和文字版 PDF") +
          A("选择小说", "upload") +
          small("请使用有权分析的文本。上传后先核对章节，确认前不调用模型。"),
      ),
      div(
        "studyShelf",
        sect("我的拆书", search("按书名查找", 190)) +
          div(
            "studyRecent",
            studyCover(85) +
              f(
                h("渡山人") +
                  mut("6 章　·　4 份报告") +
                  sp +
                  row(reportLink(), jump(131, "历次报告")),
              ) +
              more,
          ) +
          hr +
          mini("book-marked", "拆书记录单独保存，不会出现在作品书架。") +
          sp +
          jump(11, "要续写自己的小说？导入旧稿" + I("arrow-up-right")),
      ),
      "1.14fr 1fr",
    ),
  "能分清拆书和导入旧稿各自会生成什么吗？",
);
studyPage(
  "核对分章",
  studyCrumb("新建拆书", jump(87, "更换文件")) +
    steps("上传小说|核对分章|确认分析", 1) +
    grid(
      div(
        "studyPaper",
        bt(h("渡山人.txt"), tag("已识别 6 章")) +
          sp +
          bt(
            mut("UTF-8　·　18,620 字"),
            l("调整分章规则", "sliders-horizontal"),
          ) +
          sp +
          titles
            .map((title, i) =>
              div(
                "studyChapter" + (!i ? " chosen" : ""),
                div("ordinal", pad(i + 1)) +
                  f(title) +
                  small(
                    ["2,960", "3,102", "2,851", "3,048", "3,556", "3,103"][i] +
                      " 字",
                  ) +
                  arr,
              ),
            )
            .join("") +
          sp +
          row(l("拆分章节", "scissors"), l("与下章合并", "combine")),
      ),
      div(
        "studyPaper excerpt",
        bt(mut("正文预览"), mini("file-text", "第 1 章　/　共 6 章")) +
          gap +
          div("eyebrow", "第一章") +
          h("问路") +
          para(studyData[0].slice(5, 8)) +
          p(
            "阿照试着往前走了几步。石碑背后，原先那丛野草中间，真有了一条小径。",
          ) +
          hr +
          bt(mut("下一章从「第二章　听水」开始"), l("查看边界", "scan-line")),
      ),
      "410px 1fr",
    ) +
    gap +
    bt(jump(87, "取消"), A("选择分析范围", "arrow-right")),
  "分章错位时能否找到拆分与合并入口？",
);
const chapterGrid = (selected) =>
  div(
    "pickChapters",
    titles
      .map((x, i) =>
        row(tick(!selected || i === 0 || i === 4), pad(i + 1) + "　" + x),
      )
      .join(""),
  );
function confirmStudy(selected) {
  const count = selected ? 2 : 6;
  studyPage(
    selected ? "手动选章" : "分析范围",
    studyCrumb("新建拆书", jump(88, "返回核对分章")) +
      steps("上传小说|核对分章|确认分析", 2) +
      grid(
        div(
          "studyPaper",
          sect("分析范围", mut("渡山人　·　6 章")) +
            row(
              jump(89, radio(!selected) + "全书"),
              jump(99, radio(selected) + "手动选章"),
            ) +
            chapterGrid(selected) +
            hr +
            sect(
              "分析维度",
              row(jump(132, "自定义模板" + I("sliders-horizontal")), l("全选")),
            ) +
            div(
              "pickStudy",
              studyData
                .map(([a], i) =>
                  row(
                    tick(),
                    f(
                      t(a) +
                        small(
                          [
                            "规则、地理与代价",
                            "句式、用词与视角",
                            "铺垫、反转与留白",
                            "主线、节奏与转折",
                            "动机、冲突与变化",
                            "埋设、呼应与缺口",
                          ][i],
                        ),
                    ),
                  ),
                )
                .join(""),
            ),
        ),
        div(
          "studyPaper confirmStudy",
          sect("发送前确认") +
            sel("个人模型", "阅读分析　·　reader-01") +
            mut("model.example.com") +
            hr +
            bt("将发送", t(selected ? "第 1、5 章" : "全书 6 章")) +
            sp +
            bt("原文篇幅", t(selected ? "6,516 字" : "18,620 字")) +
            sp +
            bt("模型费用", "未知") +
            sp +
            mini("file-text", "按章发送正文、分析要求及分章摘要") +
            hr +
            p("报告仅自己可见。不会发送未选章节，也不会读取其他作品。") +
            gap +
            jump(
              selected ? 100 : 90,
              I("book-open") + "确认拆解 " + count + " 章",
              "btn primary full",
            ),
        ),
        "1fr 415px",
      ),
    "能看清要发送的章节、模型地址和分析维度吗？",
  );
}
confirmStudy(false);
studyPage(
  "分析进度",
  studyHeader("正在拆书", row(jump(87, "返回拆书"), B("暂停任务", "pause"))) +
    grid(
      div(
        "studyPaper",
        sect("逐章分析", tag("4 章完成　·　1 章失败")) +
          rail(66.67) +
          sp +
          titles
            .map((s, i) =>
              line(
                "第 " + (i + 1) + " 章　" + s,
                i === 3 ? "模型请求超时，已保留其他章节结果。" : "",
                i === 3
                  ? B("重试本章", "refresh-cw", "compact")
                  : i === 5
                    ? tag("分析中", 0)
                    : mini("check", "已完成"),
              ),
            )
            .join(""),
      ),
      div(
        "studyPaper confirmStudy",
        sect("本次任务") +
          line("选定范围", "全书 6 章　·　6 项分析") +
          line("阅读分析", "model.example.com") +
          line("模型用量", "输入 12,054　·　输出 2,350 Token") +
          line("费用", "未知") +
          hr +
          p(
            "可离开页面，稍后从拆书记录继续。缺少章节时，报告会标明未覆盖的范围。",
          ) +
          gap +
          jump(101, "查看部分报告" + I("arrow-right")),
      ),
      "1fr 390px",
    ),
  "失败后是否知道哪些章节会重新发送？",
);
studyPage(
  "报告总览",
  studyCrumb(
    "拆书报告",
    row(jump(87, "我的拆书"), jump(131, "历次报告"), B("导出报告", "download")),
  ) +
    gap +
    div(
      "bookBand studySummary",
      landscape() +
        studyCover(113) +
        div(
          "",
          mini("book-open-check", "全书 6 章　·　已全部分析") +
            "<h1>渡山人</h1>" +
            p("阿照沿着一条只认乡音的山路回家，遇见了一个不肯答话的艄公。"),
        ),
    ) +
    studyTabs(0) +
    div(
      "studyFindings",
      studyData
        .map(([section, title, , desc], i) =>
          jump(
            i + 92,
            bt(row(div("ordinal", pad(i + 1)), section), I("arrow-up-right")) +
              h(title) +
              p(desc),
            "studyFinding",
          ),
        )
        .join(""),
    ),
  "能否从感兴趣的结论直接进入原文对读？",
);
studyData.forEach(
  (
    [
      section,
      title,
      aspect,
      desc,
      ch,
      before,
      evidence,
      after,
      kind,
      analysis,
      lesson,
    ],
    i,
  ) => {
    const extra = [
      null,
      "第一章 · 问路　“石碑一声不响。”",
      "第一章 · 问路　“家里还有谁？”艄公一边问，一边在纸上添了一笔。",
      "第四章 · 借火　她攥住了那张来之不易的返程票。",
      "第二章 · 听水　“只管过河，别问我的名字。”",
      "第三章 · 青石桥　铜钱缺了个角，像被人咬了一口。",
    ][i];
    studyPage(
      section,
      studyHeader(
        "拆书报告",
        row(
          jump(87, "我的拆书"),
          jump(131, "历次报告"),
          B("导出报告", "download"),
        ),
      ) +
        studyTabs(i + 1) +
        grid(
          div(
            "studyPaper reading",
            bt(row(tag(kind, 1), mut(aspect)), I("bookmark")) +
              h(title) +
              p(analysis) +
              hr +
              t("可以怎样用") +
              p(lesson) +
              div("fill", "") +
              bt(
                i === 1
                  ? jump(135, "摘编为文风偏好" + I("feather"))
                  : jump(91, "返回总览"),
                i === 2
                  ? A("摘成笔记", "notebook-pen")
                  : jump(
                      92 + ((i + 1) % 6),
                      "下一项　" + studyData[(i + 1) % 6][0] + I("arrow-right"),
                    ),
              ),
          ),
          div(
            "studyPaper excerpt",
            bt(mini("book-open", "原文对读"), mut("渡山人　·　" + ch)) +
              gap +
              para([before, "<mark>" + evidence + "</mark>", after]) +
              hr +
              (extra
                ? t("关联段落") + p(extra)
                : mut("本条依据仅见于第一章。")),
          ),
          "1fr 1fr",
        ),
      "能从原句判断这条分析是否可信，并区分文本事实与解读吗？",
    );
  },
);
studyPage(
  "摘成笔记",
  studyHeader("摘成笔记", jump(94, "返回写作手法")) +
    grid(
      div(
        "studyPaper",
        field("笔记标题", studyData[2][1]) +
          field("练习方法", studyData[2][10], "", 142) +
          field(
            "我的想法",
            "让师徒两次在茶馆见面。第二次，师父把茶钱还给徒弟。",
            "",
            114,
          ) +
          row(tag("对白"), tag("反转"), l("添加标签", "plus")),
      ),
      div(
        "studyPaper confirmStudy",
        sect("保存到") +
          sel("位置", "创作资源　/　个人素材") +
          line("作品授权", "暂不授权给任何作品", I("lock-keyhole")) +
          hr +
          t("来源") +
          sp +
          mut("渡山人　·　写作手法") +
          sp +
          p("仅保存左侧笔记。原文和对读段落留在私人报告中。") +
          gap +
          bt(jump(94, "取消"), A("保存到个人素材", "check")) +
          sp +
          jump(135, "另存为待审文风偏好" + I("feather")),
      ),
      "1fr 400px",
    ),
  "能否区分个人笔记、原书摘录和作品授权？",
);
confirmStudy(true);

function subsetReport(partial) {
  const state = partial ? "部分报告" : "选章报告";
  studyPage(
    state,
    studyHeader(state, row(jump(131, "历次报告"), jump(87, "我的拆书"))) +
      call(
        partial
          ? "全书 6 章中仅 4 章已完成。第 4 章失败，第 6 章仍在分析。以下结论可能随补齐结果变化。"
          : "只分析了第 1、5 章。第 2～4、6 章未发送，不能据此判断全书的节奏和结局。",
        "info",
      ) +
      gap +
      grid(
        div(
          "studyPaper reading",
          bt(tag("写作手法"), mut("第 1、5 章")) +
            h(studyData[2][1]) +
            p(studyData[2][9]) +
            hr +
            t("还需要核对什么") +
            p(
              partial
                ? "第 4 章尚未完成。补齐后要核对艄公是否曾主动提起阿照的母亲。"
                : "两次问话之间还有相认的线索吗？目前缺少中间章节，无法确定阿照何时开始怀疑艄公的身份。",
            ) +
            bt(
              jump(87, "返回拆书"),
              partial
                ? jump(90, "查看任务进度" + arr)
                : jump(99, "重新选章" + arr),
            ),
        ),
        div(
          "studyPaper excerpt",
          mini("book-open", "原文对读") +
            gap +
            t("第一章　问路") +
            p("<mark>“家里还有谁？”</mark>艄公一边问，一边在纸上添了一笔。") +
            hr +
            t("第五章　认亲") +
            p("<mark>“家里还有谁？”</mark>") +
            p(studyData[2][7]),
        ),
      ),
    "能否识别本次未覆盖的章节，以及它们怎样影响判断？",
  );
}
subsetReport(false);
subsetReport(true);

require("./additions.cjs")({
  pages,
  setGroup: (name) => {
    group = name;
  },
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
});
const routes = {
  卷章与追加导入: [7, 114, 115, 116, 117, 118],
  跨章替换与撤销: [33, 119, 120, 121],
  定稿到交接: [67, 122, 123, 124],
  连载发布前后: [49, 125, 126, 127],
  按角色提问: [33, 128, 129, 130],
  拆书到文风: [87, 131, 132, 133, 134, 135, 136, 40],
  数据迁移与注销: [54, 137, 138, 139, 140, 141],
  免邮件与邀请: [61, 103, 104, 102, 106, 107, 105],
  恢复与离线: [6, 109, 110, 23, 111, 112, 83, 113],
  连接与排队: [35, 108, 44, 142],
  拆书与研读: [34, 87, 88, 89, 90, 91, 92, 93, 94, 98],
  选章与缺口: [89, 99, 100, 90, 101],
  核心页面: [5, 7, 14, 16, 15, 25, 26, 27, 78, 17, 67],
  新书开篇: [5, 8, 9, 10, 25, 78, 77],
  旧稿导入: [5, 11, 12, 13, 14, 31, 79, 80, 29],
  手写与精修: [5, 7, 14, 21, 82, 18, 24],
  "AI 逐章主笔": [14, 16, 45, 66, 73, 67, 29],
  审稿与证据: [30, 32, 17, 20, 29, 68],
  专注主题: [15, 74, 75],
  配置与调试: [35, 86, 36, 37, 38, 41, 42, 43, 70, 46],
  备份与冲突: [23, 22, 24, 50, 51, 69],
};
const targets = {
  使用恢复码: 107,
  恢复作品包: 109,
  选择作品包: 109,
  上章回顾: 123,
  整理: 114,
  卷章管理: 114,
  检查连接: 111,
  检查同步情况: 111,
  待定位: 113,
  跨章替换: 119,
  问这本书: 128,
  检查连接权限: 108,
  审核摘编写法: 136,
  排队与恢复: 142,
  发布队列: 125,
  查看存稿与发布记录: 49,
  标记已发布: 127,
  个人空间与数据: 137,
  管理邀请码: 103,
  用户名注册: 102,
  邀请注册: 104,
  注册已关闭: 105,
  创作资源: 34,
  拆书: 87,
  创作数据: 48,
  "AI 工具": 35,
  ...Object.fromEntries(
    pages.slice(4, 65).map((x) => [x.name.replace("站点 · ", ""), +x.id]),
  ),
  登录: 5,
  注册账号: 2,
  注册并验证邮箱: 3,
  返回登录: 1,
  "忘记密码？": 4,
  发送重置链接: 76,
  保存并返回登录: 1,
  退出登录: 1,
  返回书架: 5,
  个人设置: 54,
  站点管理: 59,
  写作台: 14,
  打开正文: 14,
  继续写作: 14,
  新建作品: 8,
  导入旧稿: 11,
  管理备份: 51,
  任务: 44,
  搜索: 33,
  查看大纲: 25,
  查看任务: 44,
  自由创作: 8,
  引导策划: 9,
  "AI 对话": 10,
  创建并写第一章: 77,
  保存并退出: 5,
  直接进入写作台: 77,
  进入章节策划: 25,
  取消导入: 5,
  选择文件: 12,
  确认章节边界: 13,
  返回分章: 12,
  导入作品: 14,
  添加模型连接: 35,
  查找: 84,
  专注: 15,
  退出专注: 14,
  排版: 55,
  历史: 24,
  分屏: 20,
  切换为主笔: 16,
  主笔模式: 14,
  本章资料: 19,
  "AI 助手": 14,
  审稿: 17,
  大纲: 25,
  生成改写建议: 18,
  预览输入: 66,
  "生成第 12 章候选稿": 45,
  预览最终输入: 66,
  "确认并生成第 12 章": 73,
  返回调整: 16,
  查看工作流: 42,
  返回写作台: 14,
  打开审稿中心: 30,
  对照原稿: 18,
  采纳到草稿: 14,
  版本与快照: 24,
  对照当前正文: 14,
  剧情卡片: 78,
  树形大纲: 25,
  平衡模式: 68,
  审核结果: 32,
  审核范围: 30,
  开始审稿: 32,
  逐项审阅: 17,
  定位: 17,
  查看已分析章节: 80,
  审核记忆候选: 29,
  返回分析范围: 31,
  测试连接: 86,
  返回连接设置: 35,
  "导入 ZIP": 85,
  站内技能库: 39,
  我的技能: 38,
  提交我的技能: 72,
  打开画布: 42,
  调试: 43,
  返回画布: 42,
  在副本中调试: 70,
  查看轨迹: 43,
  查看章纲: 45,
  查看原因: 46,
  查看记忆: 29,
  存稿管理: 49,
  字数与目标: 48,
  模型用量: 58,
  导出作品: 50,
  整书备份: 51,
  记忆策略: 68,
  自动调用: 56,
  管理模型连接: 35,
  仅本次使用: 66,
};
const localTargets = {
  87: { 选择小说: 88 },
  88: { 选择分析范围: 89 },
  90: { 重试本章: 91 },
  94: { 摘成笔记: 98 },
  98: { 保存到个人素材: 34 },
  3: { 修改邮箱: 2 },
  12: { 上一步: 11 },
  14: { 查看全部: 19 },
  26: { 查看原文: 14 },
  17: { 打开原文: 20, 查看改法: 18 },
  32: { 查看: 17 },
  36: { 配置: 37 },
  41: { 导入: 71 },
  51: { 预览并恢复: 69 },
  69: { 取消: 51 },
  71: { 取消: 41, 导入个人工作流: 41 },
  42: { 智能体: 0 },
  70: { 审核结果: 0 },
  66: { 更改: 81 },
  49: { 读者预览: 126 },
  54: { 重新生成: 106 },
  67: { 查看: 17, 采纳并定稿: 122 },
  81: { 取消: 66 },
  85: { 取消导入: 38 },
};
async function build() {
  const browser = await chromium.launch(
    process.env.CHROME_PATH
      ? { executablePath: process.env.CHROME_PATH }
      : { channel: "chrome" },
  );
  const data = [];
  const css = fs.readFileSync("style.css", "utf8");
  const art = Object.fromEntries(
    ["harbor", "covers", "people"].map((x) => [
      x,
      "data:image/png;base64," + fs.readFileSync(x + ".png").toString("base64"),
    ]),
  );

  try {
    const tab = await browser.newPage({
      viewport: { width: 1440, height: 960 },
      deviceScaleFactor: 1.25,
    });
    const sheet = css
      .replaceAll("var(--people)", 'url("' + art.people + '")')
      .replaceAll("var(--harbor)", 'url("' + art.harbor + '")')
      .replaceAll("var(--covers)", 'url("' + art.covers + '")');
    await tab.setContent("<style>" + sheet + '</style><div id="frame"></div>');
    await tab.evaluate(
      async (urls) =>
        Promise.all(
          urls.map((src) => {
            const img = new Image();
            img.src = src;
            return img.decode();
          }),
        ),
      Object.values(art),
    );
    for (const { id, name, group, s, goal } of pages) {
      if (/style="<|undefined|\[object Object\]/.test(s)) throw Error(name);
      if (process.env.PREVIEW && !process.env.PREVIEW.split(",").includes(id))
        continue;
      await tab.evaluate(
        ({ id, s }) => {
          const frame = document.getElementById("frame");
          frame.className = "p" + id;
          frame.innerHTML = s;
        },
        { id, s },
      );
      const { issues, links } = await tab.evaluate(
        async ({ n, map }) => {
          await document.fonts.ready;
          const issues = [],
            links = [];
          for (const el of document.querySelectorAll(
            "#frame,div:not(.cover):not(.canvas)",
          )) {
            const r = el.getBoundingClientRect();
            if (
              r.bottom > 961 ||
              r.right > 1442 ||
              el.scrollWidth > el.clientWidth + 3 ||
              (el.scrollHeight > el.clientHeight + 5 &&
                !el.matches(".node,.bar,.chart"))
            )
              issues.push([
                el.className,
                el.innerText.slice(0, 8),
                Math.round(r.bottom),
                el.scrollWidth - el.clientWidth,
                el.scrollHeight - el.clientHeight,
              ]);
          }
          for (const el of document.querySelectorAll(
            "[data-goto],.btn,.nav,.tool,.tab,a,.top .logo,.top .av,.top .lucide-bell,.entry,.tabbar .lucide-message-square-plus,.tabbar .lucide-bookmark",
          )) {
            const txt = el.textContent.replace(/\s+/g, " ").trim();
            let to = Number(el.dataset.goto) || map[txt];
            if (
              el.matches(
                ".tabbar .lucide-message-square-plus,.tabbar .lucide-bookmark",
              )
            )
              to = 83;
            if (
              el.matches(".globalLinks a") &&
              el.classList.contains("current")
            )
              continue;
            if (el.matches(".logo")) to = n >= 5 && n != 76 ? 5 : null;
            if (el.matches(".av")) to = 54;
            if (el.matches(".lucide-bell")) to = 47;
            if (el.closest(".tabbar") && el.matches("svg")) to = 83;
            if (el.matches(".entry") && [31, 79].includes(n))
              to = txt.startsWith("全书分析") ? 79 : 31;
            if (
              n === 41 &&
              txt === "打开画布" &&
              links.some((l) => l[0] === 42)
            )
              continue;
            if (
              n === 36 &&
              to === 37 &&
              !el.closest(".box")?.textContent.includes("执笔")
            )
              continue;
            if (
              n === 51 &&
              to === 69 &&
              !el.closest(".tr")?.textContent.includes("17:32")
            )
              continue;
            if (
              n === 32 &&
              to === 17 &&
              !el.closest(".tr")?.textContent.includes("停航年份")
            )
              continue;
            if (!to || to === n) continue;
            const { x, y, width, height } = el.getBoundingClientRect();
            if (width && height)
              links.push([to, ...[x, y, width, height].map(Math.round)]);
          }
          return { links, issues };
        },
        { n: +id, map: { ...targets, ...localTargets[+id] } },
      );
      if (issues.length) console.log(id, name, issues.slice(0, 5));
      const file = `${id}-${name}.png`,
        dest = path.join(img, file);
      if (!process.argv.includes("--reuse") || !fs.existsSync(dest))
        await tab.screenshot({ path: dest });
      const png = fs.readFileSync(dest);
      if (png.readUInt32BE(16) !== 1800 || png.readUInt32BE(20) !== 1200)
        throw Error(file);
      data.push({ id, name, group, file, links, goal });
    }
  } finally {
    await browser.close();
  }
  if (process.env.PREVIEW) return;
  for (const x of data) {
    if (x.links.some(([target]) => !data[target - 1]))
      throw Error("无效跳转 " + x.id);
    if (+x.id >= 102 && !data.some((p) => p.links.some(([n]) => n === +x.id)))
      throw Error("新增页面无入口 " + x.id);
  }
  for (const [name, ids] of Object.entries(routes))
    if (ids.some((n) => !data[n - 1])) throw Error("流程图号无效 " + name);
  const index = fs
    .readFileSync("review.html", "utf8")
    .replace("/*PAGES*/", () => JSON.stringify(data))
    .replace("/*ROUTES*/", () => JSON.stringify(routes));
  fs.writeFileSync(path.join(out, "index.html"), index);
  let md =
    "# Lullomi · Web 界面设计稿\n\n[打开离线审核页](./index.html) · [PDF 图册](./Lullomi-UI设计图册.pdf) · [图源与生成说明](./源文件/README.md)\n\n" +
    data.length +
    " 张页面和交互状态图，画布 1440 × 960，PNG 为 1800 × 1200。页码与图片编号一致。已确认的视觉方案采用松墨绿、浅砂色和宋体正文。专注模式另有暖纸、深色对照。第 87～101 页为基础拆书流程。[本次新增 41 张](./index.html#new)位于第 102～142 页。[原图补充入口](./index.html#updated)可单独筛选。第二版 UI 整体已通过，原图编号和个人逐页审核记录沿用。示例书稿与运行数据均为虚构。\n\n## 如何审核\n\n用浏览器打开同目录的 `index.html`，请保留旁边的 `设计图` 文件夹。可按模块筛选、按名称或编号搜索，也可以选择下方的典型流程。点击图片查看大图，方向键切换，Esc 返回。开启「显示跳转」可查看已连接的区域。流程按走查顺序组织，部分步骤为同一操作的不同选择。\n\n逐页标记「通过」或「需修改」，可以直接填写意见。审核意见保存在当前浏览器本地，移动目录或切换浏览器前请先导出 JSON 备份。Markdown 汇总用于沟通，JSON 用于重新导入。\n\n这套设计用于审核桌面浏览器中的布局、文案和页面衔接。可点击区域只切换图片，未连接真实登录、编辑保存、AI、费用统计或站点服务。未覆盖每个下拉菜单与所有错误组合。\n\n## 推荐走查顺序\n\n";
  for (const [title, ids] of Object.entries(routes))
    md +=
      "- **" +
      title +
      "**　" +
      ids.map((n) => data[n - 1].id).join(" → ") +
      "\n";
  let last = "";
  for (const x of data) {
    if (last !== x.group) {
      md += "\n## " + x.group + "\n\n";
      last = x.group;
    }
    md += `- [${x.id}　${x.name}](./设计图/${x.file.replaceAll(" ", "%20")})\n`;
  }
  fs.writeFileSync(path.join(out, "README.md"), md);
  console.log(
    data.length +
      " screens, " +
      data.reduce((n, x) => n + x.links.length, 0) +
      " links",
  );
}
build().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
