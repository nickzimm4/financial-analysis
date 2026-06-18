"""Find TXO Partners CIK, list 10-Qs, and download last 8."""
import json
import os
import time
from pathlib import Path
import requests

UA = {"User-Agent": "Nick Zimmerman nickzimm04@gmail.com"}
HERE = Path(__file__).parent
FILINGS = HERE / "filings"
FILINGS.mkdir(exist_ok=True, parents=True)

# Step 1: resolve CIK via company tickers
tickers = requests.get("https://www.sec.gov/files/company_tickers.json", headers=UA, timeout=30).json()
hit = None
for _, row in tickers.items():
    if row.get("ticker", "").upper() == "TXO":
        hit = row
        break
assert hit, "TXO not found"
cik = str(hit["cik_str"]).zfill(10)
print(f"TXO CIK = {cik}  name = {hit['title']}")

# Step 2: submissions feed
subs = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=UA, timeout=30).json()
recent = subs["filings"]["recent"]
rows = []
for i, form in enumerate(recent["form"]):
    if form == "10-Q":
        rows.append({
            "accession": recent["accessionNumber"][i],
            "filingDate": recent["filingDate"][i],
            "reportDate": recent["reportDate"][i],
            "primaryDoc": recent["primaryDocument"][i],
        })
rows.sort(key=lambda r: r["reportDate"], reverse=True)
print(f"Found {len(rows)} 10-Qs")
for r in rows:
    print(" ", r["reportDate"], r["accession"], r["primaryDoc"])

# Step 3: download last 8 10-Qs
last8 = rows[:8]
manifest = {"cik": cik, "company": hit["title"], "filings": []}
for r in last8:
    acc_nodash = r["accession"].replace("-", "")
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_nodash}/{r['primaryDoc']}"
    local = FILINGS / f"{r['reportDate']}_{r['accession']}.htm"
    if not local.exists():
        print(f"GET {url}")
        resp = requests.get(url, headers=UA, timeout=60)
        resp.raise_for_status()
        local.write_bytes(resp.content)
        time.sleep(0.2)
    manifest["filings"].append({**r, "localPath": str(local.name), "url": url})
(HERE / "filings_manifest.json").write_text(json.dumps(manifest, indent=2))
print(f"\nSaved {len(last8)} filings to {FILINGS}")

# Step 4: also pull companyfacts XBRL for structured data
print("\nFetching companyfacts XBRL ...")
facts = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=UA, timeout=60).json()
(HERE / "companyfacts.json").write_text(json.dumps(facts, indent=2))
print(f"Saved companyfacts ({len(facts.get('facts',{}).get('us-gaap', {}))} us-gaap concepts)")
