"""typer.py — 富文本编辑器逐字输入工具（Windows）

用于向 Chromium/Electron 里的 contenteditable 编辑框输入中文文本。
不走剪贴板、不触发 paste 事件，每个字符以 WM_CHAR 逐字投递，
节奏 20–40ms/字，接近真人打字。

为什么不用 SendInput(KEYEVENTF_UNICODE)？
    在部分 Electron 客户端上，它以 UTF-16 码元投递后会被渲染进程按 ANSI
    重新解码，中文会变成乱码（如“第一”→“KÓ ⍰”）。WM_CHAR 不会。

用法：
    python typer.py "要输入的文字"
    python typer.py --file answers/a03.txt
    python typer.py --click 700,780 --file answers/a03.txt   # 先点击定位焦点再输入
    python typer.py --click 700,780 --file a.txt --dry       # 只报计划，不输入

注意：
    - 只支持 Windows；依赖 user32（无需第三方库）
    - 只覆盖 BMP 字符；表情等 surrogate pair 会被跳过并提示
    - 输入后不会自动校验文字是否落进编辑框，请截图确认一次
    - Ctrl+A 的行为取决于焦点：焦点不在编辑框时会选整页，所以务必先 click

退出码: 0 成功 / 2 失败
"""
import argparse
import ctypes
import random
import sys
import time
from pathlib import Path

if sys.platform != "win32":
    sys.exit("typer.py 只支持 Windows（依赖 user32）")

USER32 = ctypes.windll.user32
try:
    USER32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # 物理像素坐标
except (AttributeError, OSError):
    try:
        USER32.SetProcessDPIAware()
    except (AttributeError, OSError):
        print("警告: 无法开启 DPI 感知，点击坐标可能偏移", file=sys.stderr)

WM_CHAR = 0x0102
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0002, 0x0004
VK_CONTROL, VK_A = 0x11, 0x41


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


USER32.WindowFromPoint.restype = ctypes.c_void_p


def click(x: int, y: int, settle: float = 0.45) -> None:
    USER32.SetCursorPos(x, y)
    time.sleep(random.uniform(0.06, 0.14))
    USER32.mouse_event(WM_LBUTTONDOWN, 0, 0, 0, None)
    time.sleep(random.uniform(0.05, 0.09))
    USER32.mouse_event(WM_LBUTTONUP, 0, 0, 0, None)
    time.sleep(settle)


def select_all() -> None:
    """Ctrl+A。焦点不在编辑框时会选整页——所以必须先 click 再调。"""
    USER32.keybd_event(VK_CONTROL, 0, 0, None)
    time.sleep(0.03)
    USER32.keybd_event(VK_A, 0, 0, None)
    time.sleep(0.03)
    USER32.keybd_event(VK_A, 0, 2, None)
    USER32.keybd_event(VK_CONTROL, 0, 2, None)
    time.sleep(0.2)


def _feed(hwnd, text: str) -> int:
    typed = 0
    for ch in text:
        cp = ord(ch)
        if cp > 0xFFFF:
            print(f"跳过非 BMP 字符 {ch!r}（WM_CHAR 只接受 UTF-16 单码元）", file=sys.stderr)
            continue
        USER32.PostMessageW(ctypes.c_void_p(hwnd), WM_CHAR, ctypes.c_ulong(cp), ctypes.c_long(1))
        delay = 0.02 + (cp % 5) * 0.004
        if ch in "。，；：、":
            delay += random.uniform(0.05, 0.15)
        time.sleep(delay)
        typed += 1
    time.sleep(0.4)
    return typed


def type_text(x: int, y: int, text: str, clear: bool = True, dry: bool = False) -> int:
    """点击 (x, y) 聚焦编辑框（可选全选清空），然后逐字输入。返回输入字符数。"""
    if dry:
        print(f"[dry] 将点击 ({x}, {y})，然后逐字输入 {len(text)} 个字符")
        return 0
    click(x, y)
    if clear:
        select_all()
    hwnd = USER32.WindowFromPoint(POINT(x, y))
    if not hwnd:
        print(f"警告: ({x}, {y}) 处没有窗口，确认坐标是否落在编辑框内", file=sys.stderr)
    return _feed(hwnd, text)


def main() -> int:
    ap = argparse.ArgumentParser(description="向指定屏幕位置逐字输入文本（WM_CHAR）")
    ap.add_argument("text", nargs="?", default="", help="要输入的文字")
    ap.add_argument("--file", help="从 UTF-8 文件读取文本")
    ap.add_argument("--click", help="点击坐标，格式 x,y")
    ap.add_argument("--no-click", action="store_true", help="不点击，直接向当前前台窗口输入")
    ap.add_argument("--no-clear", action="store_true", help="不先 Ctrl+A 清空")
    ap.add_argument("--dry", action="store_true", help="只打印计划，不实际输入")
    args = ap.parse_args()

    text = args.text
    if args.file:
        p = Path(args.file)
        if not p.exists():
            print(f"文件不存在: {p}", file=sys.stderr)
            return 2
        text = p.read_text(encoding="utf-8")
    if not text.strip():
        print("没有要输入的文字（位置参数或 --file）", file=sys.stderr)
        return 2

    if args.no_click:
        if args.dry:
            print(f"[dry] 将向当前前台窗口逐字输入 {len(text)} 个字符")
            return 0
        n = _feed(USER32.GetForegroundWindow(), text)
        print(f"已输入 {n} 个字符（未点击，假定焦点已就位）")
        return 0

    if not args.click:
        print("需要 --click x,y 指定聚焦位置，或加 --no-click", file=sys.stderr)
        return 2
    try:
        x_s, y_s = args.click.split(",")
        x, y = int(x_s), int(y_s)
    except ValueError:
        print(f"--click 格式应为 x,y，收到 {args.click!r}", file=sys.stderr)
        return 2

    n = type_text(x, y, text, clear=not args.no_clear, dry=args.dry)
    if not args.dry:
        print(f"typed {n} chars at ({x}, {y})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
