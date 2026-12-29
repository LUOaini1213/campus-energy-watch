"""下载用得到的 6 个原始文件到 data/raw/，逐个核对 SHA-256。已经有且对得上的跳过。

    python scripts/download.py
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

COMMIT = "9b97ccbe90096aff42ed4fd6493bf7ae692d7118"
BASE = f"https://media.githubusercontent.com/media/buds-lab/building-data-genome-project-2/{COMMIT}/"
FILES = {
    "data/metadata/metadata.csv": "992d0b29f24f96ad4332bc4dbb534b7bdd7dd2689aad093f94e93068ecddca02",
    "data/weather/weather.csv": "a8189f1c6acdf3b9933a9e6354b8e7c1278cd56a7075929623a17565d44f04bd",
    "data/meters/raw/electricity.csv": "039d909d8981e2d69eaeb366144e6ab7e84fa5e7e216aee42bddd95384a66418",
    "data/meters/raw/chilledwater.csv": "6a225cc78fb778f5b4bf0d4ebd34e3b544e20900776be2241c425dae07d0c119",
    "data/meters/raw/steam.csv": "1eefcbc22859194c792727d8bf261dae29d1d32ecc6c6d52f1b098debebb7442",
    "data/meters/raw/hotwater.csv": "a0c582941b45b06542da5769337b9fd33c721dc4adeafab7db955e1523d96d4e",
}
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    for name, want in FILES.items():
        out = RAW / Path(name).name
        if out.exists() and sha256(out) == want:
            print("已有", out.name)
            continue
        part = out.with_suffix(".part")
        with urllib.request.urlopen(BASE + name, timeout=60) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        got = sha256(part)
        if got != want:
            part.unlink()
            sys.exit(f"{out.name} 的 SHA-256 对不上：{got}")
        part.replace(out)
        print("下载好", out.name, out.stat().st_size, "字节")


if __name__ == "__main__":
    main()
