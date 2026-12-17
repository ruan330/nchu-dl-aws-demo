"""在 EC2 上用一個行程跑前處理，邊跑邊印進度和預估剩餘時間。

結果每 20 張打包成一個 tar 檔，放在 --out 資料夾。
"""
import argparse
import io
import os
import tarfile
import time

from preprocess import process

p = argparse.ArgumentParser()
p.add_argument("--src", default="data/val2017")
p.add_argument("--out", default="data/out")
p.add_argument("--limit", type=int, default=0)
p.add_argument("--per-shard", type=int, default=20)
a = p.parse_args()

files = sorted(f for f in os.listdir(a.src) if f.endswith(".jpg"))
if a.limit:
    files = files[: a.limit]
os.makedirs(a.out, exist_ok=True)
n = len(files)
print(f"    {n} images, 1 process, each image -> 9 images of 224x224")

t0 = time.time()
tar = None
for i, f in enumerate(files):
    if i % a.per_shard == 0:
        if tar:
            tar.close()
        tar = tarfile.open(os.path.join(a.out, f"shard-{i // a.per_shard:05d}.tar"), "w")
    with open(os.path.join(a.src, f), "rb") as fh:
        data = fh.read()
    for name, jpg in process(data, f[:-4]):
        info = tarfile.TarInfo(name)
        info.size = len(jpg)
        tar.addfile(info, io.BytesIO(jpg))
    done = i + 1
    if done % 250 == 0 or done == n:
        el = time.time() - t0
        rate = done / el
        print(f"    [{done:5d}/{n}]  {el:6.1f} s  {rate:5.1f} img/s  ETA {(n - done) / rate:5.0f} s",
              flush=True)
tar.close()
