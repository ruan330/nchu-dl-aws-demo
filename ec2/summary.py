"""印出每一步花多久，以及這台 EC2 跑這一趟的費用。"""
import os
import sys
import urllib.request

# us-east-1 Linux 隨需價格（USD／小時）
PRICE = {"t3.nano": 0.0052, "t3.micro": 0.0104, "t3.small": 0.0208,
         "t3.medium": 0.0416, "t3.large": 0.0832,
         "t2.micro": 0.0116, "t2.small": 0.023, "t2.medium": 0.0464, "t2.large": 0.0928}


def instance_type():
    try:
        req = urllib.request.Request("http://169.254.169.254/latest/api/token", method="PUT",
                                     headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
        token = urllib.request.urlopen(req, timeout=2).read().decode()
        req = urllib.request.Request("http://169.254.169.254/latest/meta-data/instance-type",
                                     headers={"X-aws-ec2-metadata-token": token})
        return urllib.request.urlopen(req, timeout=2).read().decode()
    except Exception:
        return "unknown"


install, download, work = (int(x) for x in sys.argv[1:4])
out = sys.argv[4]
tars = [f for f in os.listdir(out) if f.endswith(".tar")]
mb = sum(os.path.getsize(os.path.join(out, f)) for f in tars) / 1e6
total = install + download + work
itype = instance_type()

print()
print("=== Summary")
print(f"    Install Pillow     {install:5d} s")
print(f"    Download data      {download:5d} s")
print(f"    Preprocess         {work:5d} s  ({work / 60:.1f} min)")
print(f"    Total              {total:5d} s  ({total / 60:.1f} min)")
print(f"    Output             {len(tars)} tar files, {mb:.0f} MB in {os.path.abspath(out)}")
if itype in PRICE:
    usd = PRICE[itype] * total / 3600
    print(f"    EC2 cost           {itype} ${PRICE[itype]}/h x {total} s = ${usd:.4f}")
