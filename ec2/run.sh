#!/bin/bash
# EC2 單機前處理，一個指令跑完三步：
#   1. 安裝 Pillow（Python 影像套件）
#   2. 下載 COCO 2017 驗證集 5000 張照片（778 MB）
#   3. 一張一張處理，每張產生 9 張 224x224 影像
# 用法（在 sudo -i 之後）：
#   bash nchu-dl-aws-demo/ec2/run.sh              # 全部 5000 張
#   bash nchu-dl-aws-demo/ec2/run.sh --limit 500  # 只跑 500 張
set -euo pipefail
cd "$(dirname "$0")"
export DEBIAN_FRONTEND=noninteractive
T0=$(date +%s)

echo "=== [1/3] Install Pillow"
apt-get update -qq
apt-get install -y -qq python3-pil > /dev/null
T1=$(date +%s)
echo "    done in $((T1 - T0)) s"

echo "=== [2/3] Download COCO val2017 (5000 images, 778 MB)"
if [ ! -d data/val2017 ]; then
  mkdir -p data
  curl -fL --progress-bar -o data/val2017.zip http://images.cocodataset.org/zips/val2017.zip
  python3 -m zipfile -e data/val2017.zip data/
  rm -f data/val2017.zip
fi
T2=$(date +%s)
echo "    $(ls data/val2017 | wc -l) images, done in $((T2 - T1)) s"

echo "=== [3/3] Preprocess on this EC2 (1 process)"
python3 run_local.py --src data/val2017 --out data/out "$@"
T3=$(date +%s)

python3 summary.py "$((T1 - T0))" "$((T2 - T1))" "$((T3 - T2))" data/out
