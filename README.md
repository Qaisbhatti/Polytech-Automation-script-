# Polytech Automation Script

A multi-threaded Python scraper that extracts alumni profiles from the
[polytech.network](https://polytech.network) directory and exports the result
as JSON, CSV and XLSX.

## Features

- **Two-stage pipeline** — collect profile URLs by graduation year, then fetch
  the detail page for each profile.
- **Parallel detail fetching** — work is sharded across `N` threads using
  [`pexecute.ThreadLoom`](https://pypi.org/project/pexecute/).
- **Termination detection** — if the directory starts returning the generic
  "unknown user" placeholder (i.e. the session expired), all threads stop
  gracefully and save the work done so far.
- **Externalised secrets** — every cookie, token, login and proxy lives in
  `.env`; nothing sensitive is committed to the repo.
- **Multiple output formats** — `Polytech_data.json`, `Polytech_data.csv`,
  `Polytech_data.xlsx`, plus `Extracted_urls.json` and `Remaining_urls.json`
  so you can resume.

## Project layout

```
.
├── polytech_scraper.py     # Main script (CLI)
├── requirements.txt
├── .env.example            # Template — copy to .env and fill in
├── .gitignore
├── urls_2000.json          # Sample input: profile URLs for year 2000
└── polytech_sample/        # Sample output (JSON / CSV / XLSX)
```

## Installation

Requires **Python 3.10+**.

```bash
# 1. Clone
git clone https://github.com/Qaisbhatti/Polytech-Automation-script-.git
cd Polytech-Automation-script-

# 2. Create a virtual environment
python -m venv .venv

# Linux / macOS
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure credentials
cp .env.example .env
# then edit .env and fill in the values captured from your browser
```

### Where to get the values for `.env`

1. Log in to polytech.network in your browser.
2. Open DevTools → **Network** tab.
3. Search the directory (`/fr/annuaire/recherche`) and open one profile.
4. Copy the cookies (`PHPSESSID`, `as_id`), the form fields
   (`secret_xss_lite`, `secret_xss`, `request_id`, `password_c`, `login_s`)
   and the `x-csrf-token` request header into `.env`.
5. (Optional) Set `PROXY_URL` if you want to route requests through a proxy:
   `https://user:pass@host:port`.

## Usage

### Scrape detail pages from an existing URL list

```bash
python polytech_scraper.py --threads 10 --urls-file urls_2000.json
```

### Collect URLs by graduation year, then scrape details in one go

```bash
python polytech_scraper.py --years 2020 2021 2022 --threads 10
```

### Resume a partial listing run from a specific page

```bash
python polytech_scraper.py --years 2024 --start-page 50
```

### All CLI options

| Flag | Default | Description |
|------|---------|-------------|
| `-t`, `--threads` | `5` | Number of parallel worker threads. |
| `-u`, `--urls-file` | `urls_2000.json` | JSON list of profile URLs to scrape. |
| `-y`, `--years` | _(none)_ | Graduation years to collect URLs for first. |
| `--start-page` | `1` | Listing page to resume from when `--years` is used. |
| `-o`, `--output` | `Polytech_data` | Filename stem for the JSON / CSV / XLSX. |

Run `python polytech_scraper.py --help` for the same list.

## Output

After a run:

| File | Contents |
|------|----------|
| `Polytech_data.json` | All scraped profiles, structured. |
| `Polytech_data.csv` | Flattened tabular export. |
| `Polytech_data.xlsx` | Same as CSV, Excel-friendly. |
| `Polytech_details_data_<n>.json` | Per-thread checkpoint (saved after every record). |
| `Extracted_urls.json` | URLs that were successfully scraped. |
| `Remaining_urls.json` | URLs from the input list that were not scraped. |
| `polytech.log` | Run log. |

A small example of the output shape is in [`polytech_sample/`](polytech_sample/).

Each profile record looks like:

```json
{
    "Url": "https://polytech.network/fr/profil/alexandre.veryeras",
    "Name": "Alexandre VERYERAS",
    "Email": "",
    "Number": "",
    "Educational Info": "Paris-Saclay (...) 2000",
    "Career path": "",
    "Curricullum": {
        "Diplômes": "2000 - Paris-Saclay (...)"
    },
    "Group Memberships": [
        {
            "Group name": "Polytech Alumni Paris-Saclay (ADIPS)",
            "Group link": "https://polytech.network/fr/groupe/..."
        }
    ],
    "Image": "https://polytech.network/..."
}
```

## Notes & caveats

- Session cookies on polytech.network expire quickly — if you start seeing the
  termination message, refresh `LISTING_PHPSESSID` / `DETAIL_PHPSESSID` and the
  XSS / CSRF tokens in `.env`.
- The per-thread `Polytech_details_data_<n>.json` files are rewritten after
  every successful record, so a crash never loses more than the most-recent
  record per thread.
- Increasing `--threads` aggressively can get your account or proxy
  rate-limited. Start with 5–10.

## License

For personal / educational use only. Respect polytech.network's terms of service.
