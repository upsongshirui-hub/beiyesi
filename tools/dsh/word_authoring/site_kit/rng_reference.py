"""与 activity-kit.js 中 ActivityKit.rng / ActivityKit.gauss 逐位一致的 Python 版本。

网页演示和 Python 实验需要用同一组模拟数据对照时，把这两个函数复制进实验脚本，
用相同的种子和相同的取数顺序，两边得到完全相同的随机序列（只用标准库）。
"""

M32 = 0xFFFFFFFF


def _imul(a, b):
    return (a * b) & M32


def rng(seed):
    """mulberry32：返回 [0,1) 均匀随机数生成函数。"""
    state = [seed & M32]

    def draw():
        state[0] = (state[0] + 0x6D2B79F5) & M32
        t = state[0]
        t = _imul(t ^ (t >> 15), t | 1)
        t ^= (t + _imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    return draw


def gauss(draw):
    """极坐标法标准正态，成对产生，顺序与 JS 版本相同。"""
    import math
    spare = [None]

    def normal():
        if spare[0] is not None:
            value, spare[0] = spare[0], None
            return value
        while True:
            u = draw() * 2 - 1
            v = draw() * 2 - 1
            s = u * u + v * v
            if 0 < s < 1:
                break
        mul = math.sqrt(-2 * math.log(s) / s)
        spare[0] = v * mul
        return u * mul

    return normal
