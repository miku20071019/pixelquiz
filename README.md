# pixelquiz

给「没有无障碍树的桌面客户端」用的像素级点击 / 输入工具。Windows + Python，不依赖 WebDriver、不需要调试端口。

> 一句话：**测量 → 点击 → 像素验证 → 拒绝错选**，把「点歪了还不知道」这件事从工程上消掉。

## 它解决什么问题

很多 Electron / 网页套壳的桌面客户端，页面里的按钮和选项**不在 Windows 无障碍树里**——`uiautomation` 挖出来只有文档节点和文字，`pywinauto` 拿不到控件，`ValuePattern` 更别想。

于是只能靠坐标点。但坐标点有两个坑：

1. **页面会自己动**：点一个选项，页面为了把题目居中会滚动几十像素；上一次测出来的坐标，下一秒就指到了别的行。
2. **点歪是静默失败的**：点了 A，结果选中的是 B，程序毫无察觉，最后交上去全是错位答案。

`pixelquiz` 把这两个坑当成一等公民来处理。

## 两个工具

### `clicker.py` —— 选项类（单选 / 多选）

```bash
python clicker.py scan                       # 列圆环、看分组（先跑这个）
python clicker.py pick 0 B                   # 点第 0 组的 B
python clicker.py pickq 12 14 B              # 屏幕顶部是第 12 题 → 答第 14 题的 B
python clicker.py pickq 12 14 B --dry        # 只报坐标，不点击
python clicker.py batch "0:B 1:C 2:D"        # 连续点，每步都验证
python clicker.py click 795                  # 把 y 吸附到最近圆环再点（旧接口）
```

核心在 `pick()`：**在一次调用内**完成

```
重新截图 → 重新定位圆环列 → 按 4 环分组 → 点击目标环 → 读圆心像素 → 三条件验证
```

**三条件验证**是这里最关键的设计：

```
目标行 blue == True
上一行 blue == False
下一行 blue == False
```

只验「变蓝」是不够的——重试时如果点到了相邻选项，它也会变蓝，验证照样通过，结果是「验证成功但选错了」。加上邻居判据之后，这类错误不可能再被静默放过。

判定标准：选中为主题蓝（`b > 170 且 b - r > 50`），未选中是浅灰（三通道接近、亮度 190–250）。

**分组规则**：4 个间距≈`ROW_DY` 的圆环才算一道题。如果某组后面还紧跟着同间距的圆环，说明它是「页面顶部残缺块 + 下一题开头」拼出来的假组，一律丢弃——宁可少认，不可点错。

### `typer.py` —— 输入类（简答 / 填空）

```bash
python typer.py --click 700,780 "要输入的文字"
python typer.py --click 700,780 --file answers/a03.txt
python typer.py --file a03.txt --no-click      # 焦点已就位时
python typer.py --click 700,780 --file a.txt --dry
```

每个字符以 `WM_CHAR` 投递到光标下的 Chromium 子窗口，节奏 20–40ms/字，标点后额外停顿。

**不要用 `SendInput(KEYEVENTF_UNICODE)`**：在部分 Electron 客户端上中文会变成乱码（`第一` → `KÓ ⍰`），`WM_CHAR` 不会。

## 环境变量（换分辨率/缩放时免改代码）

| 变量 | 默认 | 说明 |
|---|---|---|
| `CLICKER_ROW_DY` | 74 | 同一题内相邻选项的行距（物理像素） |
| `CLICKER_RING_H_MIN` | 16 | 圆环列高下限 |
| `CLICKER_RING_H_MAX` | 22 | 圆环列高上限 |
| `CLICKER_BLUE_MIN` | 170 | 蓝色判定的亮度阈值 |

## 退出码

`0` 成功；`2` 失败（找不到圆环列、组号越界、选项非法、连续验证失败）。便于脚本判断，不会「静默成功」。

## 标定步骤

1. 打开目标页面，跑 `python clicker.py scan`；
2. 正常输出长这样：

   ```
   ring_x=394  row_dy=74  rings=14  groups=2
     [0] A=546  B=620  C=694  D=768
     [1] A=939  B=1013  C=1087  D=1161
   ```

3. 如果 `groups=0`：先看截图里选项圆圈是否还在，再按 README 的阈值调 `CLICKER_RING_H_*`；
4. 如果行距不是 74（换过缩放），设 `CLICKER_ROW_DY` 为实测值；
5. 用 `pick 0 A --dry` 核对坐标落在圆环上，再正式点。

## 这个工具**不会**替你做的事

- **不替你判断该选哪个**：它只保证「你要点的那一行被选中」，不保证「你给的行是对的」。坐标读错一行，它会精准地点错一行并验证通过。
- **不 OCR、不认题**：题号要靠人（或上层脚本）给。
- **不保证页面结构不变**：改版、换主题、换缩放后要重新标定。
- **不校验输入结果**：`typer.py` 只负责把字打进去，是否落进编辑框请截图确认一次。

## 已知局限

- 只支持 Windows（`user32` + 屏幕抓取）；
- 依赖浅色主题的灰色圆环；深色主题要改 `_bands_at()` 的颜色判据；
- 多显示器只取主屏（`ImageGrab.grab()` 全屏）——副屏需要传 `bbox`；
- `scan` 偶尔会漏检个别圆环（列高落在阈值外），所以**每次点击前都会重新 scan**，而不是复用旧结果。

## 在 DSH 里用（可选）

本仓库的主体是**独立命令行工具**：克隆下来 `pip install pillow` 就能跑，跟任何 Agent 框架无关。

如果你用的是 [DeepSeek Harness](https://github.com/)（DSH），可以额外装一层 skill 包装，让 Agent 知道"什么时候该用这套工具、怎么用"：

```bash
# 把 skill 目录复制进 DSH 的 skills 目录
cp -r skill/pixelquiz "$DSH_HOME/skills/pixelquiz"
```

装好后在会话里说「这个客户端控件点不动，用 pixelquiz 试试」，Agent 就会加载
`SKILL.md` 里的流程：先 `scan` 量圆环、再逐个 `pick`（自带蓝点验证）、
输入类用 `typer.py` 逐字打。

skill 只是说明书，**不含任何代码副本**——它调用的仍是仓库里的 `clicker.py` / `typer.py`，
所以工具升级后 skill 不用跟着改。

两种形态的关系：

| | 独立工具 | DSH skill |
|---|---|---|
| 谁能用 | 任何 Windows + Python | 仅 DSH 用户 |
| 怎么用 | `python clicker.py scan` | 自然语言，由 Agent 调命令 |
| 代码 | 本仓库 | 同一份，不复制 |

## 依赖

```
pip install pillow
```

Python 3.9+。

## 免责声明

仅用于自己拥有权限的界面自动化测试、自动化操作与本地实验。不要用于考试、测评、抢课等规避平台规则或损害他人公平的场景；是否使用及后果自负。

## License

MIT
