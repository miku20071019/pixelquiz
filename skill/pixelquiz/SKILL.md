---
name: pixelquiz
description: Drive a Windows app that has no accessibility tree (Electron/Chromium UIs, 学习通-style clients) by pixel: locate option rows, click, and verify the result by sampling the pixel color; also type text into rich-text editors character by character. Use when UIA/Playwright cannot see the controls, or when clicks drift because the page scrolls under you.
---

# pixelquiz

Two small Windows tools that work by looking at the screen, not at the control tree:

- `clicker.py` — find option rows and click them, **verifying each click by reading the pixel**.
- `typer.py` — focus a field and type text one character at a time (CJK safe).

Both are pure Python + Pillow + ctypes. No DSH runtime needed; this skill is just a thin wrapper that tells the agent how to call them.

## When to use

Use this skill when **all** of these hold:

1. The target is a Windows desktop app (or Electron app) whose controls are invisible to UI Automation / Playwright.
2. You must interact by mouse (clicking options) or by typing into an editor.
3. You can see the window on the interactive desktop (the agent must share the same session).

Do **not** use it for: ordinary web pages with a real DOM (use CDP/Playwright), native Win32 controls (use UIA), or anything where a supported API exists.

## Setup

```bash
pip install pillow
```

The agent's process must be DPI aware before taking screenshots — both scripts call
`SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` themselves.

## clicker.py

```bash
python clicker.py scan                  # detect ring column + option rows on screen
python clicker.py scan --json           # same, machine readable
python clicker.py set 539 B             # click the B row of the group starting at y=539
python clicker.py pick 0 A              # first group, option A (0-based group index)
python clicker.py pick 0 A --dry        # print where it would click, don't click
python clicker.py pick 0 A --multi      # multi-select: don't require neighbours to be gray
python clicker.py batch "0:A 1:C 2:D"   # several groups, one run
```

Key behaviour: **`pick()` re-measures on every attempt** and only reports success when
the target row is blue *and* its neighbours are not (single-choice). A blind `±row`
retry is NOT safe — it can land on the neighbour and still verify as "blue".

Geometry is detected, not hard-coded, but two things are app-specific and may need
校准 (see `docs/calibration.md`):

| 场景 | 圆环列 | 行距 |
|---|---|---|
| 单选（圆点） | `x ≈ 394`，点击 412 | 74 |
| 多选（方框） | `x ≈ 424`，点击 437 | 84–100，随换行变化 |

## typer.py

```bash
python typer.py --click 700,780 --text "第一，坚持…"
python typer.py --click 700,780 --file answer.txt
python typer.py --click 700,780 --file answer.txt --no-clear   # append, don't Ctrl+A
```

Why not `SendInput(KEYEVENTF_UNICODE)`? On some Electron/Chromium builds it mangles CJK
(`测试` → `KÓ ⍰`). `typer.py` uses `PostMessageW(hwnd, WM_CHAR, ord(ch), 1)` to the
window under the cursor, which survives. It also paces characters (20–40 ms + extra on
punctuation) so the editor keeps up.

## Procedure for a quiz/form screen

1. Screenshot, read the question number and option labels yourself.
2. `scan` to get the option row positions; map groups to question numbers **visually** —
   never trust the group index alone, a partially visible group at the top shifts it.
3. Click one option per call; the tool verifies. If it reports gray, do not retry blindly:
   re-screenshot and recompute the y (the page scrolls on click).
4. For multi-select, use `--multi` and toggle items individually; clicking twice unselects.
5. After each screen, screenshot and confirm the blue marks before moving on.

## Pitfalls that cost hours

- **Focus**: scroll events go to the focused editor. Click a non-input area first, or the
  wheel will scroll the editor's content instead of the page.
- **Smooth scrolling**: wait 1.3 s after a wheel scroll before screenshotting, otherwise
  the click lands where the content *was*.
- **Coordinate drift**: the page recentres after a click. Never reuse a y measured two
  clicks ago.
- **Neighbour rows**: option spacing is 74–100 px. A ±74 "retry" is exactly one row —
  it will silently select the wrong answer unless you also check the neighbours.
- **DPI**: run the agent at 2560×1600 physical or the screenshots won't match the cursor
  coordinate space.

## Safety

Read-only screen inspection is harmless. Clicking on the user's behalf changes state —
confirm before submitting anything irreversible (exam submission, purchase, form submit).
Only use on software and accounts you are entitled to automate.
