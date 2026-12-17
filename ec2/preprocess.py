"""一張照片的前處理：縮放裁切成 224x224，再做 8 種隨機擴增，全部存成 JPEG。

EC2 單機版（run_local.py）和 Lambda 版（lambda_function.py）共用這一份。
"""
import io
import random

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

SIZE = 224
N_AUG = 8


def center(img):
    return ImageOps.fit(img, (SIZE, SIZE), method=Image.LANCZOS)


def augment(img, rng):
    w, h = img.size
    s = rng.uniform(0.5, 1.0)
    cw, ch = int(w * s), int(h * s)
    x, y = rng.randint(0, w - cw), rng.randint(0, h - ch)
    out = img.crop((x, y, x + cw, y + ch)).resize((SIZE, SIZE), Image.LANCZOS)
    if rng.random() < 0.5:
        out = ImageOps.mirror(out)
    out = out.rotate(rng.uniform(-15, 15), resample=Image.BICUBIC)
    out = ImageEnhance.Brightness(out).enhance(rng.uniform(0.7, 1.3))
    out = ImageEnhance.Contrast(out).enhance(rng.uniform(0.7, 1.3))
    out = ImageEnhance.Color(out).enhance(rng.uniform(0.7, 1.3))
    if rng.random() < 0.3:
        out = out.filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 1.5)))
    return out


def process(data, stem):
    """輸入一張原始照片的 bytes，回傳 [(檔名, jpeg bytes), ...] 共 1 + N_AUG 張。"""
    rng = random.Random(stem)
    img = Image.open(io.BytesIO(data)).convert("RGB")
    images = [center(img)] + [augment(img, rng) for _ in range(N_AUG)]
    out = []
    for i, im in enumerate(images):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        out.append((f"{stem}_{i}.jpg", buf.getvalue()))
    return out
