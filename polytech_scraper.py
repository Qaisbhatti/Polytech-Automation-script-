"""Polytech Network alumni directory scraper.

Scrapes alumni profiles from polytech.network. Supports two stages:
  1) Listing scrape: collect profile URLs for one or more graduation years.
  2) Detail scrape: fetch each profile in parallel using ThreadLoom.

Outputs JSON, CSV and XLSX, plus lists of extracted/remaining URLs.

Run `python polytech_scraper.py --help` for CLI usage.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from pexecute.thread import ThreadLoom

load_dotenv()

LISTING_URL = "https://polytech.network/annuaire/ajax/loadresult"
BASE_URL = "https://polytech.network"
TERMINATION_IMG_URL = (
    "https://polytech.network//ressources/temp/images/"
    "100_400x400_3348027604_0inconnu.png"
)

terminate_flag = threading.Event()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler("polytech.log", mode="w", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("polytech")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def listing_cookies() -> dict[str, str]:
    return {
        "PHPSESSID": _env("LISTING_PHPSESSID"),
        "as_id": _env("AS_ID"),
        "stats": "1",
        "langue_selected": "fr",
        "tarteaucitron": "!gtag=wait!googletagmanager=wait",
    }


def listing_headers() -> dict[str, str]:
    return {
        "accept": "*/*",
        "accept-language": "en-GB,en-US;q=0.9,en;q=0.8,fr;q=0.7",
        "content-type": "application/x-www-form-urlencoded",
        "origin": BASE_URL,
        "referer": f"{BASE_URL}/fr/annuaire/recherche",
        "user-agent": _env(
            "USER_AGENT",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
        ),
        "x-csrf-token": _env("CSRF_TOKEN"),
        "x-requested-with": "XMLHttpRequest",
    }


def detail_cookies() -> dict[str, str]:
    return {
        "as_id": _env("AS_ID"),
        "stats": "1",
        "langue_selected": "fr",
        "PHPSESSID": _env("DETAIL_PHPSESSID"),
        "tarteaucitron": "!gtag=wait!googletagmanager=wait",
    }


def detail_headers() -> dict[str, str]:
    return {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "accept-language": "en-GB,en-US;q=0.9,en;q=0.8,fr;q=0.7",
        "content-type": "application/x-www-form-urlencoded",
        "origin": BASE_URL,
        "user-agent": _env(
            "USER_AGENT",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
        ),
        "upgrade-insecure-requests": "1",
    }


def detail_form() -> dict[str, str]:
    return {
        "secret_xss_lite": _env("DETAIL_SECRET_XSS_LITE"),
        "mail_id_offre": "0",
        "password_no_md5": "0",
        "password_c": _env("LOGIN_PASSWORD_HASH"),
        "login_s": _env("LOGIN_USER"),
        "pswd_s": "",
    }


def proxy_config() -> dict[str, str] | None:
    proxy = _env("PROXY_URL")
    return {"https": proxy} if proxy else None


def parse_listing_urls(page_html: str) -> list[str]:
    soup = BeautifulSoup(page_html, "html.parser")
    urls = []
    for link in soup.select("div.single_description div.single_libel a"):
        href = link.get("href")
        if href:
            urls.append(BASE_URL + href)
    return urls


def listing_scrapper(year: str, start_page: int = 1) -> list[str]:
    """Scrape every profile URL for a graduation year."""
    cookies = listing_cookies()
    headers = listing_headers()
    proxies = proxy_config()

    all_urls: list[str] = []
    total_pages = 1
    current_page = start_page

    while True:
        data = {
            "page": str(current_page),
            "sort": "alpha_asc",
            "change_filters": "0",
            "map_visible": "false",
            "secret_xss_lite": _env("LISTING_SECRET_XSS_LITE"),
            "secret_xss": _env("LISTING_SECRET_XSS"),
            "request_id": _env("LISTING_REQUEST_ID"),
            "annuaire_mode": "default",
            "annuaire_type": "annuaire",
            "annuaire_action": "",
            "annuaire_action_arg": "",
            "annuaire_appli": "",
            "annuaire_as_no": "",
            "carte_geo": "",
            "active_zone_geo": "0",
            "bounds_[trlat]": "",
            "bounds_[trlon]": "",
            "bounds_[bllat]": "",
            "bounds_[bllon]": "",
            "DiplomePromo[]": year,
        }

        for attempt in range(3):
            try:
                resp = requests.post(
                    LISTING_URL,
                    cookies=cookies,
                    headers=headers,
                    data=data,
                    proxies=proxies,
                    timeout=30,
                )
            except requests.RequestException as exc:
                log.warning("Page %s attempt %s failed: %s", current_page, attempt, exc)
                continue

            log.info("Year=%s page=%s status=%s try=%s",
                     year, current_page, resp.status_code, attempt)

            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            raw = soup.select("div.single_description div.single_libel a")
            if not raw:
                continue

            total_node = soup.select_one("div.title1.hide_mob")
            if total_node:
                try:
                    total = int(total_node.text.replace("résultats", "").strip())
                    total_pages = max(1, round(total / 10))
                    log.info("Total profiles=%s pages=%s", total, total_pages)
                except ValueError:
                    pass

            page_urls = parse_listing_urls(resp.text)
            all_urls.extend(page_urls)
            log.info("Page %s yielded %s urls", current_page, len(page_urls))
            with open(f"urls_{year}.json", "w", encoding="utf-8") as fh:
                json.dump(all_urls, fh, ensure_ascii=False, indent=4)
            break

        if current_page >= total_pages:
            break
        current_page += 1

    return all_urls


def _clean(text: str) -> str:
    return text.replace("\n", "").strip().replace("  ", "")


def extract_profile(url: str, html: str) -> dict[str, Any]:
    """Parse a single profile page into a structured dict."""
    soup = BeautifulSoup(html, "html.parser")

    img = ""
    photo = soup.select_one("div.photo-holder img")
    if photo and photo.get("src"):
        img = BASE_URL + "/" + photo["src"]

    name = ""
    name_node = soup.select_one("div.infos-nom")
    if name_node:
        name = _clean(name_node.text)

    email = ""
    email_node = soup.select_one("div#adresse_perso_mail_tooltip a")
    if email_node and email_node.get("href"):
        email = email_node["href"].replace("mailto:", "")

    number = ""
    phone_node = soup.find("div", id="adresse_perso_phone_tooltip")
    if phone_node:
        number = phone_node.text.replace("Tél ", "").strip()

    edu_info = ""
    edu_node = soup.select_one("div.infos-complement")
    if edu_node:
        edu_info = _clean(edu_node.text)

    career_path = ""
    career_node = soup.select_one(
        "div.ep-section.ep-section-coord-perso.row div.ep-section-body"
    )
    if career_node:
        career_path = _clean(career_node.text)

    curricullum: dict[str, str] = {}
    cursus = soup.select_one(
        "div.ep-section.ep-section-cursus.row div.ep-section-body div.row"
    )
    if cursus:
        for col in cursus.select("div.col-sm-12.col-md-12.subcol"):
            key_node = col.find("h4", class_="subtitle no-underline")
            val_node = col.find("div", class_="subcontent")
            if key_node and val_node:
                curricullum[_clean(key_node.text)] = _clean(val_node.text)

    group_memberships: list[dict[str, str]] = []
    section = soup.find("div", class_="ep-section-mesgroupes")
    if section:
        ul = section.find("ul", class_="mesgroupes")
        if ul:
            for li in ul.find_all("li"):
                name_div = li.find("div", class_="more-infos-title")
                link_node = li.find("a", class_="more-infos")
                if not name_div or not link_node or not link_node.get("href"):
                    continue
                group_memberships.append({
                    "Group name": name_div.get_text(strip=True),
                    "Group link": BASE_URL + link_node["href"],
                })

    return {
        "Url": url,
        "Name": name,
        "Email": email,
        "Number": number,
        "Educational Info": edu_info,
        "Career path": career_path,
        "Curricullum": curricullum,
        "Group Memberships": group_memberships,
        "Image": img,
    }


def get_details(urls: list[str], idx: int) -> list[dict[str, Any]]:
    """Fetch and parse detail pages for one URL chunk."""
    cookies = detail_cookies()
    headers = detail_headers()
    form = detail_form()

    out_file = f"Polytech_details_data_{idx}.json"
    results: list[dict[str, Any]] = []

    for url in urls:
        if terminate_flag.is_set():
            log.warning("Thread %s: termination flag set, stopping", idx)
            break

        try:
            resp = requests.post(
                url, cookies=cookies, headers=headers, data=form, timeout=30,
            )
        except requests.RequestException as exc:
            log.warning("Thread %s: request failed for %s: %s", idx, url, exc)
            continue

        if resp.status_code != 200:
            log.warning("Thread %s: status %s for %s", idx, resp.status_code, url)
            continue

        record = extract_profile(url, resp.text)

        if (record["Image"] == TERMINATION_IMG_URL
                and not record["Name"] and not record["Email"]
                and not record["Number"]):
            log.critical("Thread %s: termination image at %s — signalling all threads",
                         idx, url)
            terminate_flag.set()
            break

        results.append(record)
        with open(out_file, "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False, indent=4)

    return results


def flatten_json(obj: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}

    def walk(node: Any, prefix: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{prefix}_{k}" if prefix else k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{prefix}_{i}" if prefix else str(i))
        else:
            out[prefix] = node

    walk(obj)
    return out


def export_tabular(data: list[dict[str, Any]], stem: str = "Polytech_data") -> None:
    if not data:
        log.warning("No data to export")
        return
    df = pd.DataFrame([flatten_json(row) for row in data if row])
    df.to_csv(f"{stem}.csv", index=False, encoding="utf-8")
    log.info("Saved %s.csv (%s rows)", stem, len(df))
    try:
        df.to_excel(f"{stem}.xlsx", index=False)
        log.info("Saved %s.xlsx", stem)
    except ImportError:
        log.error("openpyxl not installed; skipping XLSX")


def combine_files(chunk_count: int) -> list[dict[str, Any]]:
    combined: list[dict[str, Any]] = []
    for i in range(chunk_count):
        path = f"Polytech_details_data_{i}.json"
        if not Path(path).exists():
            continue
        with open(path, "r", encoding="utf-8") as fh:
            combined.extend(json.load(fh))
    return combined


def divide_into_chunks(items: list[Any], n: int) -> list[list[Any]]:
    """Split `items` into `n` near-equal contiguous chunks."""
    if n <= 0:
        return [items]
    size, extra = divmod(len(items), n)
    chunks = []
    start = 0
    for i in range(n):
        end = start + size + (1 if i < extra else 0)
        chunks.append(items[start:end])
        start = end
    return chunks


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Scrape alumni profiles from polytech.network",
    )
    p.add_argument(
        "-t", "--threads", type=int, default=5,
        help="Number of parallel worker threads (default: 5)",
    )
    p.add_argument(
        "-u", "--urls-file", default="urls_2000.json",
        help="JSON file with the list of profile URLs to scrape "
             "(default: urls_2000.json)",
    )
    p.add_argument(
        "-y", "--years", nargs="+",
        help="If supplied, scrape listing pages for these graduation years first "
             "(e.g. --years 2020 2021 2022). Otherwise reads --urls-file.",
    )
    p.add_argument(
        "--start-page", type=int, default=1,
        help="Listing page to resume from when --years is used (default: 1)",
    )
    p.add_argument(
        "-o", "--output", default="Polytech_data",
        help="Output filename stem for JSON/CSV/XLSX (default: Polytech_data)",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()

    if args.years:
        log.info("Collecting URLs for years: %s", args.years)
        all_urls: list[str] = []
        for year in args.years:
            urls = listing_scrapper(year, start_page=args.start_page)
            all_urls.extend(urls)
            log.info("Year %s: %s urls", year, len(urls))
        with open(args.urls_file, "w", encoding="utf-8") as fh:
            json.dump(all_urls, fh, ensure_ascii=False, indent=4)

    if not Path(args.urls_file).exists():
        log.error("URLs file not found: %s", args.urls_file)
        sys.exit(1)

    with open(args.urls_file, "r", encoding="utf-8") as fh:
        urls_data: list[str] = json.load(fh)
    log.info("Loaded %s urls from %s", len(urls_data), args.urls_file)

    if not urls_data:
        log.error("No URLs to scrape")
        sys.exit(1)

    chunks = divide_into_chunks(urls_data, args.threads)
    log.info("Divided into %s chunks for %s threads", len(chunks), args.threads)

    loom = ThreadLoom(max_runner_cap=args.threads)
    for idx, chunk in enumerate(chunks):
        if chunk:
            loom.add_function(get_details, [chunk, idx])
    loom.execute()

    if terminate_flag.is_set():
        log.critical("Termination image detected — scraping stopped early")
        print("\n" + "=" * 50)
        print("TERMINATION IMAGE DETECTED — all threads stopped")
        print("=" * 50 + "\n")

    all_data = combine_files(args.threads)
    with open(f"{args.output}.json", "w", encoding="utf-8") as fh:
        json.dump(all_data, fh, ensure_ascii=False, indent=4)
    log.info("Saved %s.json (%s records)", args.output, len(all_data))

    export_tabular(all_data, stem=args.output)

    extracted = {row["Url"] for row in all_data if row.get("Url")}
    remaining = [u for u in urls_data if u not in extracted]
    with open("Extracted_urls.json", "w", encoding="utf-8") as fh:
        json.dump(sorted(extracted), fh, ensure_ascii=False, indent=4)
    with open("Remaining_urls.json", "w", encoding="utf-8") as fh:
        json.dump(remaining, fh, ensure_ascii=False, indent=4)
    log.info("Extracted=%s Remaining=%s", len(extracted), len(remaining))


if __name__ == "__main__":
    main()
