"""Only public data assets, never code from the dataset repository."""
import hashlib
import json
import os
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(os.environ["USERPROFILE"]) / "TradingAI-Research"
REPO = "Johnbrick123/sp500-data"
BASE = f"https://github.com/{REPO}/releases/download/data/"
FILES = ("membership_intervals.parquet", "recycled_tickers.csv", "prices.parquet")


def checksum(path):
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def download():
    ROOT.mkdir(exist_ok=True)
    with urllib.request.urlopen(f"https://api.github.com/repos/{REPO}/releases/tags/data", timeout=30) as resp:
        meta = {item["name"]: item for item in json.loads(resp.read(4000000))["assets"]}
    hashes = {}
    for name in FILES:
        item = meta[name]
        target = ROOT / name
        hashes[name] = item["digest"]
        if target.exists() and checksum(target) == item["digest"]:
            continue
        size = item["size"]
        if not 0 < size < 360000000:
            raise ValueError("Asset size")
        temp = target.with_suffix(".part")
        try:
            with urllib.request.urlopen(BASE + name, timeout=90) as resp, temp.open("wb") as out:
                address = urlsplit(resp.url)
                if address.scheme != "https" or address.hostname not in {"github.com","release-assets.githubusercontent.com"}:
                    raise ValueError("Unexpected source")
                while block := resp.read(1024*1024):
                    out.write(block)
                    if out.tell() > size:
                        raise ValueError("Excess data")
            if temp.stat().st_size != size or checksum(temp) != item["digest"]:
                raise ValueError("Check failed")
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    return hashes


if __name__ == "__main__":
    print(download())
