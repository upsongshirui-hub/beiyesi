"""把“津课老师”九宫格立绘切成助教使用的单张透明立绘。

输入：tools/tutor_portraits/<角色>-grid.jpg（3×3 九宫格，白底）
输出：student/qianduan/yuanma/zhujiao/assets/adult/<角色>-<姿态>.webp

九宫格顺序（从左到右、从上到下）：
  standing     正面站姿          idle        双手交叠         thinking    托腮思考
  explaining   单手示意讲解      encouraging 双手展开鼓励     celebrating 合掌庆祝
  curious      歪头好奇          talk-small  微张口说话       talk-open   张口说话

口型帧在前端叠在 standing 上按音量切换。九宫格里的说话格头部角度与 standing 略有不同，
整张叠加会出现重影，所以只把说话格的嘴部按标定位置羽化贴到 standing 上，其余像素与 standing 完全一致。
仅用于素材维护，正式运行不需要 Pillow / NumPy。
"""
from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'tools' / 'tutor_portraits'
TARGET = ROOT / 'student' / 'qianduan' / 'yuanma' / 'zhujiao' / 'assets' / 'adult'
CHARACTERS = ('male', 'female')
GRID = (('standing', 'idle', 'thinking'),
        ('explaining', 'encouraging', 'celebrating'),
        ('curious', 'talk-small', 'talk-open'))
SIZE = (384, 576)
# 足够亮、几乎不带颜色且连通到画面边缘的像素视为背景（白底与浅灰渐变底都适用）。
BACKGROUND_MIN_LIGHT = 212
BACKGROUND_MAX_CHROMA = 24
# 以下坐标均为输出尺寸 384×576 下的像素，按九宫格人工标定。
# 嘴部中心；口型帧的缩放让说话嘴型与 standing 的脸大小协调。
MOUTH_CENTER = {
    'male': {'standing': (202, 252), 'talk-small': (204, 267), 'talk-open': (205, 266)},
    'female': {'standing': (222, 233), 'talk-small': (198, 227), 'talk-open': (173, 228)},
}
MOUTH_SCALE = {'male': {'talk-small': 1.0, 'talk-open': 1.0}, 'female': {'talk-small': 1.0, 'talk-open': 0.95}}
# 贴图范围（宽、高），以 standing 的嘴部中心为中心。
GRAFT_SIZE = {'male': (88, 56), 'female': (78, 50)}


def cells(grid: Image.Image) -> dict[str, Image.Image]:
    width, height = grid.size
    result = {}
    for row, names in enumerate(GRID):
        for column, name in enumerate(names):
            left, top = round(column * width / 3), round(row * height / 3)
            right, bottom = round((column + 1) * width / 3), round((row + 1) * height / 3)
            # 去掉格子之间的白色分隔线。
            result[name] = grid.crop((left + 4, top + 4, right - 4, bottom - 4)).convert('RGB').resize(SIZE, Image.LANCZOS)
    return result


def background_mask(image: Image.Image) -> np.ndarray:
    """从上、左、右三条边向内泛洪；底边是衣服，不作为种子，保证白衬衫不被抠掉。"""
    pixels = np.asarray(image).astype(int)
    height, width, _ = pixels.shape
    close = (pixels.min(axis=2) >= BACKGROUND_MIN_LIGHT) & (np.ptp(pixels, axis=2) <= BACKGROUND_MAX_CHROMA)
    mask = np.zeros((height, width), bool)
    queue = deque([(0, x) for x in range(width) if close[0, x]] +
                  [(y, x) for y in range(height) for x in (0, width - 1) if close[y, x]])
    while queue:
        y, x = queue.popleft()
        if mask[y, x]:
            continue
        mask[y, x] = True
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < height and 0 <= nx < width and close[ny, nx] and not mask[ny, nx]:
                queue.append((ny, nx))
    return mask


def cutout(image: Image.Image) -> Image.Image:
    alpha = Image.fromarray(np.where(background_mask(image), 0, 255).astype(np.uint8), 'L')
    # 收缩再羽化，去掉原图描边留下的白边。
    alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.7))
    result = image.convert('RGBA')
    result.putalpha(alpha)
    return result


def feather(size: tuple[int, int], edge: float = 0.4) -> np.ndarray:
    """椭圆形渐隐遮罩，让贴上的嘴部与周围皮肤平滑衔接。"""
    width, height = size
    y, x = np.mgrid[0:height, 0:width]
    distance = np.sqrt(((x + 0.5) / width * 2 - 1) ** 2 + ((y + 0.5) / height * 2 - 1) ** 2)
    return np.clip((1 - distance) / edge, 0, 1)[..., None]


def mouth_graft(character: str, base: Image.Image, frame: Image.Image, name: str) -> Image.Image:
    """把说话格的嘴部移到 standing 的嘴部位置（以嘴部中心缩放），只替换嘴部一小块。"""
    (bx, by), (fx, fy) = MOUTH_CENTER[character]['standing'], MOUTH_CENTER[character][name]
    scale = MOUTH_SCALE[character][name]
    a = 1 / scale
    # 输出点 p 对应输入点 (p - base_center) / scale + frame_center。
    aligned = frame.transform(frame.size, Image.AFFINE, (a, 0, fx - bx * a, 0, a, fy - by * a), Image.BICUBIC)
    width, height = GRAFT_SIZE[character]
    box = (bx - width // 2, by - height // 2, bx - width // 2 + width, by - height // 2 + height)
    mask = feather((width, height))
    graft = np.asarray(aligned.crop(box)).astype(float)
    under = np.asarray(base.crop(box)).astype(float)
    blended = graft * mask + under * (1 - mask)
    result = base.copy()
    result.paste(Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), 'RGBA'), box[:2])
    return result


def build(character: str) -> int:
    portraits = {name: cutout(frame) for name, frame in cells(Image.open(SOURCE / f'{character}-grid.jpg')).items()}
    base = portraits['standing']
    for name in ('talk-small', 'talk-open'):
        portraits[name] = mouth_graft(character, base, portraits[name], name)
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, portrait in portraits.items():
        portrait.save(TARGET / f'{character}-{name}.webp', 'WEBP', quality=90, method=6)
    return len(portraits)


def main() -> int:
    total = sum(build(character) for character in CHARACTERS)
    print(f'共生成 {total} 张立绘 -> {TARGET}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
