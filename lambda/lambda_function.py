"""Lambda 平行前處理。整段貼到 Lambda 主控台的 lambda_function.py 檔案，再按「部署」。

按「測試」送出 {} 之後，這個函式先當「派工」，把 S3 上的照片每 20 張分成一份，
再呼叫自己去處理；每一次收到照片清單的呼叫就是「工人」，處理完打包寫回 S3。

Learner Lab 規定 Lambda 同時最多 10 個，超過帳號會被停用。
所以這個函式會先把自己的「預留並行」設成 7 個，派工 1 個加工人 6 個，永遠不超過 7 個。
剩下 3 個名額留給 Lab 自己的函式，不會碰到 10。

需要 Pillow 層、記憶體 2048 MB、逾時 5 分鐘、執行角色 LabRole。
"""
import base64
import io
import json
import random
import re
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

BUCKET = "nchu-dl-demo-60f64d"   # 放照片的 S3 bucket，換成自己的
SRC = "raw/val2017/"               # 原圖放在這裡
DST = "processed/lambda/"          # 結果寫到這裡
PER_CALL = 20                      # 每個工人處理幾張
MAX_CONCURRENCY = 7                # 這個函式同時最多幾個（上限 10，留 3 個給 Lab）
WORKERS = MAX_CONCURRENCY - 1      # 派工自己佔 1 個，工人 6 個

SIZE, N_AUG = 224, 8               # 輸出 224x224；每張另做 8 張隨機增強
PRICE_GBS = 0.0000166667           # us-east-1 x86 每 GB-秒
PRICE_REQ = 0.0000002              # 每次請求

s3 = boto3.client("s3")
lam = boto3.client("lambda", config=Config(
    max_pool_connections=WORKERS + 2, read_timeout=300, retries={"max_attempts": 0}))


# ---------- 前處理：一張照片變成 9 張 224x224（和 EC2 版相同）----------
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
    rng = random.Random(stem)
    img = Image.open(io.BytesIO(data)).convert("RGB")
    images = [center(img)] + [augment(img, rng) for _ in range(N_AUG)]
    out = []
    for i, im in enumerate(images):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
        out.append((f"{stem}_{i}.jpg", buf.getvalue()))
    return out


# ---------- 工人：處理分到的照片，打包成一個 tar 寫回 S3 ----------
def work(keys, shard):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for key in keys:
            data = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
            stem = key.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            for name, jpg in process(data, stem):
                info = tarfile.TarInfo(name)
                info.size = len(jpg)
                tar.addfile(info, io.BytesIO(jpg))
    s3.put_object(Bucket=BUCKET, Key=f"{DST}shard-{shard:05d}.tar", Body=buf.getvalue())
    return {"shard": shard, "images": len(keys)}


# ---------- 安全鎖：把這個函式的預留並行設成 7 ----------
def lock_concurrency(name):
    try:
        lam.put_function_concurrency(FunctionName=name,
                                     ReservedConcurrentExecutions=MAX_CONCURRENCY)
    except Exception as e:
        try:
            got = lam.get_function_concurrency(FunctionName=name).get("ReservedConcurrentExecutions")
        except Exception:
            got = None
        if got is not None and got <= MAX_CONCURRENCY:
            print(f"預留並行 = {got}")
            return
        try:
            account = lam.get_account_settings()["AccountLimit"]["ConcurrentExecutions"]
        except Exception:
            account = None
        if account is not None and account <= 10:
            # 帳號本身同時最多 10 個，AWS 不讓設預留並行；工人只有 6 個，照樣跑
            print(f"帳號上限 {account} 個，工人 {WORKERS} 個")
            return
        raise RuntimeError(f"請到「組態 > 並行」把預留並行設為 {MAX_CONCURRENCY} 再測試 ({e})")
    print(f"預留並行 = {MAX_CONCURRENCY} 個，同時最多 {MAX_CONCURRENCY} 個")


# ---------- 派工：列出照片、切份、6 個工人輪流處理，最後算時間和費用 ----------
def dispatch(context, limit):
    lock_concurrency(context.function_name)
    keys = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=SRC):
        keys += [o["Key"] for o in page.get("Contents", []) if o["Key"].endswith(".jpg")]
    keys.sort()
    if limit:
        keys = keys[:limit]
    chunks = [keys[i:i + PER_CALL] for i in range(0, len(keys), PER_CALL)]
    print(f"{len(keys)} images -> {len(chunks)} Lambda calls, {PER_CALL} images each, "
          f"{WORKERS} at a time")

    def call(i):
        for attempt in range(30):
            try:
                r = lam.invoke(FunctionName=context.function_name, LogType="Tail",
                               Payload=json.dumps({"keys": chunks[i], "shard": i}))
                break
            except lam.exceptions.TooManyRequestsException:
                time.sleep(2)   # 名額滿了就等一下再試，不會多開
        else:
            raise RuntimeError("一直排不到名額，請確認沒有別的測試還在跑")
        if r.get("FunctionError"):
            raise RuntimeError(r["Payload"].read().decode())
        log = base64.b64decode(r["LogResult"]).decode()
        billed = int(re.search(r"Billed Duration: (\d+) ms", log).group(1))
        return billed, "Init Duration" in log

    t0 = time.time()
    with ThreadPoolExecutor(min(len(chunks), WORKERS)) as ex:
        results = list(ex.map(call, range(len(chunks))))
    wall = time.time() - t0

    billed_s = sum(b for b, _ in results) / 1000
    gb = int(context.memory_limit_in_mb) / 1024
    cost = billed_s * gb * PRICE_GBS + len(chunks) * PRICE_REQ
    summary = {
        "images": len(keys),
        "lambda_calls": len(chunks),
        "max_concurrency": MAX_CONCURRENCY,
        "seconds": round(wall, 1),
        "billed_seconds_total": round(billed_s, 1),
        "cold_starts": sum(c for _, c in results),
        "cost_usd": round(cost, 4),
    }
    print(json.dumps(summary))
    return summary


def lambda_handler(event, context):
    if "keys" in event:
        return work(event["keys"], event["shard"])
    return dispatch(context, event.get("limit", 0))
