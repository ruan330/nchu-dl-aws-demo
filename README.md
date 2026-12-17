# 中興資管深度學習：EC2 與 Lambda 影像前處理示範

同一份影像前處理（COCO 2017 驗證集 5000 張，每張產生 9 張 224×224），
分別用一台 EC2 和 Lambda 平行處理來跑，比較時間與費用。

| | EC2 t3.large 單一行程 | Lambda 同時 6 個工人 |
| --- | --- | --- |
| 5000 張前處理 | 426 秒（7.1 分鐘） | 133 秒（2.2 分鐘） |
| 費用 | 0.0105 USD（含安裝與下載共 456 秒） | 約 0.03 USD（工人 0.026 加派工 0.0045） |

2026-12-16 在 Learner Lab（us-east-1）實測。

> Learner Lab 規定 Lambda 同時最多 10 個，超過帳號會被停用，資源可能被刪除。
> 這裡的 Lambda 程式會把自己的預留並行設成 7（派工 1 個加工人 6 個），
> 剩下 3 個名額留給帳號裡 Lab 自己的函式。不要改大。

## 一、EC2：開機器跑前處理

1. Learner Lab 按 Start Lab，等 AWS 旁邊的燈變綠，點 AWS 進 Console。
2. EC2 → 啟動執行個體：
   - 名稱：`preprocess-ec2`
   - AMI：Ubuntu
   - 執行個體類型：`t3.large`
   - 金鑰對：`vockey`
   - 網路設定：取消勾選「允許來自下列位置的 SSH 流量」
   - 進階詳細資訊 → IAM 執行個體設定檔：`LabInstanceProfile`
3. 狀態變成「執行中」後，勾選它 → 連線 → Session Manager → 連線。
4. 在終端機輸入：

```bash
sudo -i
git clone https://github.com/ruan330/nchu-dl-aws-demo.git
bash nchu-dl-aws-demo/ec2/run.sh
```

`run.sh` 會安裝 Pillow、下載 COCO 照片（778 MB）、一張一張處理，最後印出每一步花的時間和 EC2 費用。
時間不夠時可以只跑一部分：`bash nchu-dl-aws-demo/ec2/run.sh --limit 500`。

用完記得到 EC2 把執行個體停止或終止。

## 二、Lambda：拆成 250 份，6 個工人輪流跑

事前準備（做一次就好）：需要一個放好 5000 張原圖的 S3 bucket（路徑 `raw/val2017/`），和一個叫 `pillow` 的 Lambda 層。
在跑完 `run.sh` 的同一台 EC2 上輸入：

```bash
apt-get install -y python3-boto3
python3 nchu-dl-aws-demo/tools/prepare.py
```

它會建立 bucket（名稱 `nchu-dl-demo-` 加 6 個隨機字元）、把剛才下載的照片上傳到 `raw/val2017/`、
再用 [`lambda/pillow-py312.zip`](lambda/pillow-py312.zip) 建立 `pillow` 層，最後印出 bucket 名稱。
已經有的話會沿用，不會重建。

不想用指令的話，也可以在主控台手動做：S3 建 bucket 後上傳照片到 `raw/val2017/`；
Lambda → 層 → 建立層，名稱 `pillow`，上傳 `lambda/pillow-py312.zip`，相容執行時期選 Python 3.12。

課堂步驟：

1. Lambda → 建立函式：
   - 函式名稱：`preprocess-lambda`
   - 執行時期：Python 3.12
   - 自訂設定 → 其他設定 → 一般 → 打開「自訂執行角色」→ 選 `LabRole` → 儲存
2. 程式碼頁籤：把 [`lambda/lambda_function.py`](lambda/lambda_function.py) 整段貼上，把 `BUCKET` 改成自己的 bucket，按「Deploy」。
3. 程式碼頁籤最下面「層」→ 編輯 → 新增層 → 自訂 Layer → `pillow`、版本 `1` → 新增 → 儲存。
4. 組態 → 一般組態 → 編輯：記憶體 `2048` MB，逾時 `5` 分 `0` 秒。
5. 測試：事件 JSON 填 `{}`，按「測試」。按一次就好，等它跑完。

程式一開始會把這個函式的預留並行設成 7（派工 1 個加工人 6 個）。
如果設不成功，它會停下來請你到「組態 → 並行」手動設成 7。

回應會像這樣：

```json
{"images": 5000, "lambda_calls": 250, "max_concurrency": 7, "seconds": 133.1, "billed_seconds_total": 777.9, "cold_starts": 6, "cost_usd": 0.026}
```

`cost_usd` 只算工人；派工自己也跑了約 135 秒（2 GB），再加約 0.0045 USD。

測試事件改成 `{"limit": 500}` 就只跑 500 張。

## 檔案

```
ec2/run.sh                 EC2 一鍵執行：安裝、下載、處理、統計
ec2/preprocess.py          一張照片變 9 張 224x224（縮放裁切 + 8 種隨機增強）
ec2/run_local.py           單一行程跑完整個資料夾
ec2/summary.py             印出每一步的時間與 EC2 費用
lambda/lambda_function.py  Lambda 版：派工 + 工人在同一個函式
lambda/pillow-py312.zip    Pillow 層（Python 3.12，x86_64）
tools/prepare.py           課前準備：建 bucket、上傳原圖、建 Pillow 層
```

照片來源：[COCO 2017](https://cocodataset.org) 驗證集，程式執行時才從官方網址下載，repo 不附照片。
