
# 标定指南

换分辨率、换缩放、换皮肤之后，三个常量都要重新量一遍。

## 1. 先确认截图坐标是物理像素

```python
import ctypes
from PIL import ImageGrab
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
img = ImageGrab.grab()
print(img.size)          # 2560x1600 这类物理尺寸才对
```

如果打出来是 1707×1067，说明进程还是 DPI-unaware，之后所有坐标都会差 1.5 倍。

## 2. 量 `RING_X`

截图放大到 400%，找到选项字母（A/B/C/D）左边那个圆环：

- 圆环外径约 28px、线宽 1px；
- 取圆环**最左那一列**的 x，就是 `RING_X`。

这一列上，圆环呈现「上下两段各约 7 行、中间断开约 6 行」的双峰——这正是 `find_rows()` 识别它的依据。

## 3. 量 `ROW_DY`

同一道题里，A 到 B 的圆心垂直距离就是 `ROW_DY`。常见值：

| 缩放 | 行距（物理像素） |
|---|---|
| 100% | 74 |
| 90% | 66 |
| 125% | 92 |

## 4. 量 `CLICK_X`

`CLICK_X = RING_X + 16` 左右（约等于圆心）。点圆心最稳，点字母也可能点到，但不同页面字母的热区不一样。

## 5. 验证

```bash
python clicker.py scan
```

正确的输出每行 `h` 在 12–20，`y` 间距 ≈ `ROW_DY`：

```
  0  y= 539  h= 15  letter_guess=A
  1  y= 613  h= 15  letter_guess=B
  2  y= 687  h= 15  letter_guess=C
  3  y= 761  h= 15  letter_guess=D
```

如果出现 `h=111` 这种，说明那一列上还有别的文字被算进来了——把 `RING_X` 往圆环左侧再挪一两列，或者把亮度阈值收紧。

## 6. 换主题色

`BLUE = lambda p: p[2] > 170 and int(p[2]) - int(p[0]) > 50`

先截一张「已选中」的图，读圆心 RGB，把这个判定改成对应主题色即可。
