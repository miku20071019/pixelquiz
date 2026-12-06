"""clicker.py — 像素级点击工具：定位 → 点击 → 像素验证 → 拒绝错选

给「控件不在无障碍树里」的桌面客户端（Electron 套壳、网页客户端）点选项。
不依赖 WebDriver / 调试端口，纯像素 + Win32。

设计原则：
    1. **不猜**：圆环列、行距都从当前截图里量，量不到就报错，不硬着头皮点
    2. **不错**：点完不仅看「目标变蓝」，还要看「上下邻居没变蓝」——
       否则重试时点到相邻选项，验证照样通过，用户永远发现不了
    3. **不乱拼**：4 个等距圆环才是一道题；跨题的残缺块宁可丢弃，也不拼成假组

用法:
    python clicker.py scan                      # 列出圆环、分组与标定提示
    python clicker.py pick 0 B                  # 点第 0 组的 B
    python clicker.py pickq 12 14 B             # 屏幕顶部是第 12 题 → 答第 14 题的 B
    python clicker.py pickq 12 14 B --dry       # 只报坐标，不点
    python clicker.py batch "0:B 1:C 2:D"
    python clicker.py click 795                 # 点某个 y（自动吸附到最近圆环）

环境变量（可选，换分辨率时省得改代码）:
    CLICKER_ROW_DY      行距，默认 74
    CLICKER_RING_H_MIN  圆环高度下限，默认 16
    CLICKER_RING_H_MAX  圆环高度上限，默认 22
    CLICKER_BLUE_MIN    蓝判定亮度阈值，默认 170

退出码: 0 成功 / 2 失败（便于脚本判断）
"""
import ctypes
import os
import random
import sys
import time

if sys.platform != "win32":
    sys.exit("clicker.py 只支持 Windows（依赖 user32 与屏幕抓取）")

try:
    from PIL import ImageGrab
except ImportError:
    sys.exit("缺少依赖：pip install pillow")

ROW_DY = int(os.environ.get("CLICKER_ROW_DY", 74))
RING_H = (int(os.environ.get("CLICKER_RING_H_MIN", 16)),
          int(os.environ.get("CLICKER_RING_H_MAX", 22)))
BLUE_MIN = int(os.environ.get("CLICKER_BLUE_MIN", 170))
GAP_TOL = 12          # 判定「同一组」的间距容差

USER32 = ctypes.windll.user32
try:
    USER32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        print("警告: 无法开启 DPI 感知，坐标可能按系统缩放偏移", file=sys.stderr)


def BLUE(p):
    return p[2] > BLUE_MIN and int(p[2]) - int(p[0]) > 50


def shot():
    return ImageGrab.grab().convert("RGB")


def _bands_at(img, x, y0, y1):
    """某一列上所有「连续圆环色段」的 (中心, 高度)"""
    if not (0 <= x < img.width):
        return []
    px = img.load()
    bands, run = [], None
    for y in range(max(0, y0), min(y1, img.height)):
        r, g, b = px[x, y]
        on = (190 <= r <= 250 and abs(r - g) < 10 and abs(g - b) < 10) or (b > BLUE_MIN and b - r > 50)
        if on:
            if run and y - run[1] <= 6:
                run[1] = y
            else:
                if run:
                    bands.append(run)
                run = [y, y]
    if run:
        bands.append(run)
    return [((a + b) // 2, b - a + 1) for a, b in bands]


def _union_rows(img, x, half=3):
    """x±half 各列的圆环段按 y 合并（同一圆环在不同列有 1–2px 偏移）"""
    pts = []
    for dx in range(-half, half + 1):
        pts.extend(b for b in _bands_at(img, x + dx, 160, img.height - 40)
                   if RING_H[0] <= b[1] <= RING_H[1])
    pts.sort()
    merged = []
    for y, h in pts:
        if merged and y - merged[-1][0] <= 6:
            merged[-1] = (y, max(h, merged[-1][1]))
        else:
            merged.append((y, h))
    return merged


def detect_ring_x(img):
    """找圆环所在列：该列要有 ≥4 个高度符合、间距≈ROW_DY 的短段。

    取「最左侧」满足条件者——选项文字总在圆环右边，文字列的间距不规律。
    """
    for x in range(150, img.width // 2, 2):
        rows = [b for b in _bands_at(img, x, 160, img.height - 40) if RING_H[0] <= b[1] <= RING_H[1]]
        if len(rows) < 4:
            continue
        ys = [y for y, _ in rows]
        even = sum(1 for i in range(len(ys) - 1) if abs((ys[i + 1] - ys[i]) - ROW_DY) <= 10)
        if even >= 3:
            return x
    return None


def find_rows(img, ring_x, half=3):
    return _union_rows(img, ring_x, half)


def group_rows(rows):
    """4 个等距圆环 = 一道题。

    关键：如果某组后面还紧跟着同间距的圆环，说明它是跨题拼出来的假组
    （页面顶部的残缺块 + 下一题开头），这种一律丢弃——宁可少认，不可点错。
    """
    groups = []
    for y, h in rows:
        if groups and y - groups[-1][-1][0] <= ROW_DY + GAP_TOL:
            groups[-1].append((y, h))
        else:
            groups.append([(y, h)])

    out = []
    for gi, g in enumerate(groups):
        if len(g) != 4:
            continue
        nxt = groups[gi + 1][0][0] if gi + 1 < len(groups) else None
        if nxt is not None and nxt - g[-1][0] <= ROW_DY + GAP_TOL:
            continue  # 后面还有同间距延续 → 假组
        if abs((g[-1][0] - g[0][0]) - 3 * ROW_DY) > 3 * GAP_TOL:
            continue  # 内部间距不匀
        out.append(g)
    return out


def scan(img=None):
    img = img or shot()
    ring_x = detect_ring_x(img)
    if ring_x is None:
        return None, []
    return ring_x, group_rows(find_rows(img, ring_x))


def is_blue(img, x, y, r=9):
    """采样 (x,y) 周围 r 像素，≥30% 主题蓝才算选中（单点会被抗锯齿骗）"""
    hits = total = 0
    for dx in range(-r, r + 1, 3):
        for dy in range(-r, r + 1, 3):
            xx, yy = x + dx, y + dy
            if 0 <= xx < img.width and 0 <= yy < img.height:
                total += 1
                if BLUE(img.getpixel((xx, yy))):
                    hits += 1
    return total > 0 and hits * 10 >= total * 3


def click(x, y):
    USER32.SetCursorPos(x, y)
    time.sleep(random.uniform(0.05, 0.14))
    USER32.mouse_event(0x0002, 0, 0, 0, None)
    time.sleep(random.uniform(0.05, 0.10))
    USER32.mouse_event(0x0004, 0, 0, 0, None)


def verify_multi(img, cx, y):
    """多选题用：只要求本行变蓝，不要求邻居是灰（邻居本来就可能是正确选项）"""
    return is_blue(img, cx, y), (is_blue(img, cx, y), None, None)


def verify(img, cx, y):
    """三条件验证：本行蓝、上一行灰、下一行灰。返回 (ok, 明细)"""
    here = is_blue(img, cx, y)
    up = is_blue(img, cx, y - ROW_DY)
    down = is_blue(img, cx, y + ROW_DY)
    return (here and not up and not down), (here, up, down)


def pick(group_idx, letter, dry=False, tries=3, multi=False):
    letter = letter.upper()
    if letter not in "ABCD":
        print(f"选项必须是 A/B/C/D，收到 {letter!r}", file=sys.stderr)
        return None
    idx = "ABCD".index(letter)

    for attempt in range(tries):
        img = shot()
        ring_x = detect_ring_x(img)
        if ring_x is None:
            print("找不到圆环列：确认目标界面在前台、缩放未变（可先跑 scan）", file=sys.stderr)
            return None
        groups = group_rows(find_rows(img, ring_x))
        if group_idx >= len(groups):
            print(f"组号 {group_idx} 超出范围（当前只认出 {len(groups)} 组）；先跑 scan 看看分组",
                  file=sys.stderr)
            return None

        group = groups[group_idx]
        cx = ring_x + 18
        target_y = group[idx][0]

        if dry:
            print(f"  [dry] 第{group_idx}组 {letter} → ({cx}, {target_y})")
            return target_y

        click(cx, target_y)
        time.sleep(random.uniform(0.45, 0.8))
        img = shot()
        ok, detail = (verify_multi(img, cx, target_y) if multi else verify(img, cx, target_y))
        if ok:
            blues = [i for i, (y, _) in enumerate(group) if is_blue(img, cx, y)]
            print(f"  attempt{attempt + 1}: {letter} @ y={target_y} 已选中（组内蓝点={blues}）")
            if len(blues) > 1:
                print("  注意：单选出现多个蓝点，可能不是单选题，或页面有残留选择")
            return target_y
        print(f"  attempt{attempt + 1}: y={target_y} 验证失败 here/up/down={detail}")
    print("  放弃：连续验证失败，未确认选中", file=sys.stderr)
    return None


def click_row(target_y, tries=3):
    """把绝对 y 吸附到最近的圆环再点（旧接口）"""
    for _ in range(tries):
        img = shot()
        rx = detect_ring_x(img)
        if rx is None:
            return False
        rings = [y for y, _ in find_rows(img, rx)]
        if not rings:
            return False
        y = min(rings, key=lambda r: abs(r - target_y))
        if abs(y - target_y) > 45:
            print(f"最近的圆环 {y} 离目标 {target_y} 太远，拒绝点击", file=sys.stderr)
            return False
        click(rx + 18, y)
        time.sleep(random.uniform(0.45, 0.75))
        ok, detail = verify(shot(), rx + 18, y)
        if ok:
            return True
        print(f"  attempt: y={y} 验证失败 {detail}")
        target_y = y
    return False


def _ring_x_or_die():
    rx = detect_ring_x(shot())
    if rx is None:
        print("找不到圆环列。可能原因：界面不在前台 / 缩放变了 / 主题不是浅色灰环。\n"
              "先把目标页面截图看有没有选项圆圈，再按 README 的标定步骤调 RING_H / ROW_DY。",
              file=sys.stderr)
    return rx


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = sys.argv[1]
    argv = sys.argv[2:]

    if cmd == "scan":
        rx = _ring_x_or_die()
        if rx is None:
            return 2
        rings = find_rows(shot(), rx)
        groups = group_rows(rings)
        print(f"ring_x={rx}  row_dy={ROW_DY}  rings={len(rings)}  groups={len(groups)}")
        for gi, g in enumerate(groups):
            coords = "  ".join(f"{'ABCD'[i]}={y}" for i, (y, _) in enumerate(g))
            print(f"  [{gi}] {coords}")
        if not groups:
            print("没有完整分组：可能圆环被截断，或 ROW_DY/RING_H 与当前缩放不匹配")
        return 0

    if cmd == "pick":
        dry = "--dry" in argv
        args = [a for a in argv if not a.startswith("--")]
        if len(args) < 2:
            print("用法: pick <组号> <A|B|C|D> [--dry]", file=sys.stderr)
            return 2
        ok = pick(int(args[0]), args[1], dry=dry, multi="--multi" in argv)
        return 0 if ok is not None else 2

    if cmd == "pickq":
        dry = "--dry" in argv
        args = [a for a in argv if not a.startswith("--")]
        if len(args) < 3:
            print("用法: pickq <顶部题号> <目标题号> <A|B|C|D> [--dry]", file=sys.stderr)
            return 2
        top_q, q, letter = int(args[0]), int(args[1]), args[2]
        if q < top_q:
            print("目标题在屏幕上方，先往上滚再试", file=sys.stderr)
            return 2
        ok = pick(q - top_q, letter, dry=dry)
        return 0 if ok is not None else 2

    if cmd == "batch":
        dry = "--dry" in argv
        items = []
        for s in [a for a in argv if not a.startswith("--")]:
            items.extend(s.split())
        rc = 0
        for item in items:
            gi, letter = item.split(":")
            print(f"组{gi} → {letter}")
            if pick(int(gi), letter, dry=dry) is None:
                rc = 2
            time.sleep(random.uniform(0.8, 1.6))
        return rc

    if cmd == "click":
        if not argv:
            print("用法: click <y>", file=sys.stderr)
            return 2
        ok = click_row(int(argv[0]))
        print("blue" if ok else "gray")
        return 0 if ok else 2

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
