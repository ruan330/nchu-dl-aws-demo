"""Lambda 示範的課前準備，做一次就好。在跑完 ec2/run.sh 的同一台 EC2 上執行：

    sudo -i
    apt-get install -y python3-boto3
    python3 nchu-dl-aws-demo/tools/prepare.py

會做兩件事：
  1. 建一個 S3 bucket，把 ec2/data/val2017 的 5000 張原圖上傳到 raw/val2017/
  2. 用 lambda/pillow-py312.zip 建立名為 pillow 的 Lambda 層

最後印出 bucket 名稱，貼到 lambda_function.py 的 BUCKET。
已經有 nchu-dl-demo- 開頭的 bucket 或 pillow 層時會沿用，不會重建。
也可以自己指定 bucket 名稱：python3 nchu-dl-aws-demo/tools/prepare.py my-bucket-name
"""
import os
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

REGION = "us-east-1"
PREFIX = "nchu-dl-demo-"
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "ec2", "data", "val2017")
LAYER_ZIP = os.path.join(HERE, "..", "lambda", "pillow-py312.zip")

s3 = boto3.client("s3", region_name=REGION, config=Config(max_pool_connections=32))
lam = boto3.client("lambda", region_name=REGION)

# 1. bucket 與原圖
if len(sys.argv) > 1:
    bucket = sys.argv[1]
else:
    mine = [b["Name"] for b in s3.list_buckets()["Buckets"] if b["Name"].startswith(PREFIX)]
    bucket = mine[0] if mine else PREFIX + secrets.token_hex(3)
try:
    s3.head_bucket(Bucket=bucket)
    print(f"沿用 bucket {bucket}")
except ClientError:
    s3.create_bucket(Bucket=bucket)
    print(f"建立 bucket {bucket}")

if not os.path.isdir(SRC):
    sys.exit(f"找不到 {SRC}，請先跑 bash nchu-dl-aws-demo/ec2/run.sh")
files = sorted(f for f in os.listdir(SRC) if f.endswith(".jpg"))
have = sum(page.get("KeyCount", 0) for page in
           s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="raw/val2017/"))
if have >= len(files):
    print(f"raw/val2017/ 已經有 {have} 張，不用再上傳")
else:
    t0 = time.time()
    with ThreadPoolExecutor(32) as ex:
        list(ex.map(lambda f: s3.upload_file(os.path.join(SRC, f), bucket, "raw/val2017/" + f), files))
    print(f"上傳 {len(files)} 張到 s3://{bucket}/raw/val2017/，花了 {time.time() - t0:.0f} 秒")

# 2. Pillow 層
versions = lam.list_layer_versions(LayerName="pillow").get("LayerVersions", [])
if versions:
    print(f"沿用 pillow 層，版本 {versions[0]['Version']}")
else:
    with open(LAYER_ZIP, "rb") as fh:
        r = lam.publish_layer_version(
            LayerName="pillow", Description="Pillow 13.0 for Python 3.12 x86_64",
            Content={"ZipFile": fh.read()}, CompatibleRuntimes=["python3.12"],
            CompatibleArchitectures=["x86_64"])
    print(f"建立 pillow 層，版本 {r['Version']}")

print()
print(f'完成。lambda_function.py 的 BUCKET 改成 "{bucket}"')
