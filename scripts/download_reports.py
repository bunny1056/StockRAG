"""Download every report listed in data/manifest.csv into data/reports/<TICKER>/.

Fill the `url` column of the manifest with direct PDF links first (see README → "Where to get
the reports"). NSE annual reports are sometimes served as .zip — those are unpacked automatically.

Usage:  python scripts/download_reports.py [--force]
"""
import csv
import io
import sys
import time
import zipfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import MANIFEST, REPORTS_DIR  # noqa: E402

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0 Safari/537.36"
    ),
    "Accept": "application/pdf,application/zip,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    # NSE / BSE set cookies on the home page; archive links often fail without them.
    for home in ("https://www.nseindia.com", "https://www.bseindia.com"):
        try:
            s.get(home, timeout=15)
        except requests.RequestException:
            pass
    return s


def extract_pdf(content: bytes) -> bytes | None:
    """Return PDF bytes from a raw PDF or the largest PDF inside a zip."""
    if content[:4] == b"%PDF":
        return content
    if content[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            pdfs = [i for i in z.infolist() if i.filename.lower().endswith(".pdf")]
            if pdfs:
                biggest = max(pdfs, key=lambda i: i.file_size)
                return z.read(biggest)
    return None


def main(force: bool = False) -> None:
    rows = list(csv.DictReader(open(MANIFEST, newline="", encoding="utf-8")))
    session = make_session()
    ok, skipped, missing, failed = 0, 0, [], []

    for r in rows:
        dest = REPORTS_DIR / r["ticker"] / r["filename"]
        if dest.exists() and not force:
            skipped += 1
            continue
        url = r["url"].strip()
        if not url:
            missing.append(r["filename"])
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            session.headers["Referer"] = (
                "https://www.bseindia.com/" if "bseindia" in url else "https://www.nseindia.com/"
            )
            resp = session.get(url, timeout=90)
            resp.raise_for_status()
            pdf = extract_pdf(resp.content)
            if pdf is None:
                raise ValueError("response was not a PDF or a zip containing a PDF")
            dest.write_bytes(pdf)
            ok += 1
            print(f"  ✓ {r['filename']}  ({len(pdf) / 1e6:.1f} MB)")
        except Exception as e:  # keep going; report at the end
            failed.append((r["filename"], str(e)[:120]))
            print(f"  ✗ {r['filename']}: {e}")
        time.sleep(1.5)  # be polite to exchange servers

    print(f"\nDownloaded {ok}, already present {skipped}, no URL {len(missing)}, failed {len(failed)}")
    if missing:
        print("Add URLs (or drop the PDFs manually) for:\n  " + "\n  ".join(missing))
    if failed:
        print("Failed — download these in a browser and save to data/reports/<TICKER>/:")
        for name, err in failed:
            print(f"  {name}: {err}")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
