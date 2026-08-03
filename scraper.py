"""Email extraction logic used by the Streamlit interface."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.exceptions import LocationParseError
from urllib3.util.retry import Retry

EMAIL_PATTERN = re.compile(
    r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", re.IGNORECASE
)

CONTACT_KEYWORDS = [
    "контакт", "контакты", "contact", "contacts", "связаться", "адрес",
    "написать", "почта", "email", "e-mail", "info", "реквизиты",
    "get in touch", "reach us", "support", "customer service", "help",
    "feedback", "enquiries", "inquiries",
]

REQUEST_ERRORS = (
    requests.RequestException,
    LocationParseError,
    ValueError,
    UnicodeError,
)

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int], None]


@dataclass
class ProcessingSummary:
    processed: int
    skipped: int
    emails_found: int


def make_url(value: object) -> str | None:
    """Return a valid ASCII/English domain URL, otherwise None."""
    if pd.isna(value):
        return None

    raw = str(value).strip()
    if not raw or raw.lower() in {"nan", "none", "[]"}:
        return None

    # Do not send Excel notes, email addresses, Cyrillic domains, or spaces to requests.
    if not raw.isascii() or re.search(r"\s", raw) or "@" in raw:
        return None

    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw

    try:
        hostname = urlparse(raw).hostname
        domain_pattern = (
            r"(?=.{1,253}$)"
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
            r"[a-z]{2,63}"
        )
        if not hostname or not re.fullmatch(domain_pattern, hostname, re.IGNORECASE):
            return None
    except ValueError:
        return None

    return raw


def _build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    })
    retry = Retry(
        total=2,
        connect=2,
        read=2,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _get_page(session: requests.Session, url: str, timeout: int) -> requests.Response:
    """Download a page, with HTTP as a fallback when HTTPS cannot be reached."""
    try:
        response = session.get(url, timeout=timeout, allow_redirects=True)
        response.raise_for_status()
        return response
    except REQUEST_ERRORS:
        if not url.startswith("https://"):
            raise

    http_url = "http://" + url[len("https://"):]
    response = session.get(http_url, timeout=timeout, allow_redirects=True)
    response.raise_for_status()
    return response


def _extract_emails(html: str) -> set[str]:
    return {
        email.lower().strip(".,;:()[]{}<>\"'")
        for email in EMAIL_PATTERN.findall(html)
    }


def _find_contact_url(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        if href.lower().startswith(("mailto:", "tel:", "javascript:", "#")):
            continue

        link_text = " ".join([
            link.get_text(" ", strip=True),
            link.get("title", ""),
            link.get("aria-label", ""),
            href,
        ]).lower()

        if any(keyword in link_text for keyword in CONTACT_KEYWORDS):
            candidate = urljoin(base_url, href)
            try:
                parsed = urlparse(candidate)
                if parsed.scheme in {"http", "https"} and parsed.hostname:
                    return candidate
            except ValueError:
                continue
    return None


def process_dataframe(
    dataframe: pd.DataFrame,
    url_column: str,
    *,
    timeout: int = 30,
    delay: float = 1.0,
    log: LogCallback | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[pd.DataFrame, ProcessingSummary]:
    """Add an Emails column while preserving every original dataframe column."""
    if url_column not in dataframe.columns:
        raise ValueError(f"Column {url_column!r} was not found in the uploaded file.")

    logger = log or (lambda message: None)
    total = len(dataframe)
    emails_by_row: list[str] = []
    skipped = 0
    total_emails = 0
    session = _build_session()

    try:
        for position, (_, row) in enumerate(dataframe.iterrows(), start=1):
            raw_value = row[url_column]
            raw_url = "" if pd.isna(raw_value) else str(raw_value).strip()
            url = make_url(raw_value)

            logger(f"[{position}/{total}] {raw_url or '(empty value)'}")
            emails: set[str] = set()

            if not url:
                skipped += 1
                logger("  Skipped: not a valid English/ASCII website URL.")
                emails_by_row.append("")
                if progress:
                    progress(position, total)
                continue

            try:
                response = _get_page(session, url, timeout)
                emails.update(_extract_emails(response.text))

                contact_url = _find_contact_url(response.text, response.url)
                if contact_url and contact_url != response.url:
                    try:
                        contact_response = _get_page(session, contact_url, timeout)
                        emails.update(_extract_emails(contact_response.text))
                    except Exception as error:
                        logger(f"  Contact page skipped: {type(error).__name__}: {error}")

            # A single problematic redirect, encoding, or server response must never
            # prevent the remaining Excel rows from being processed.
            except Exception as error:
                skipped += 1
                logger(f"  Skipped: {type(error).__name__}: {error}")

            clean_emails = sorted(emails)
            emails_by_row.append("; ".join(clean_emails))
            total_emails += len(clean_emails)
            if clean_emails:
                logger(f"  Found {len(clean_emails)} email(s): {', '.join(clean_emails)}")
            else:
                logger("  Found 0 email(s).")

            if progress:
                progress(position, total)
            if delay > 0 and position < total:
                time.sleep(delay)
    finally:
        session.close()

    result = dataframe.copy()
    result["Emails"] = emails_by_row
    return result, ProcessingSummary(total, skipped, total_emails)
