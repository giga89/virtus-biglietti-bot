import argparse
import hashlib
import json
import os
import re
from datetime import UTC, datetime

import requests
from bs4 import BeautifulSoup

RSS_URL = "https://www.virtus.it/feed/"
TICKETING_URL = "https://www.virtus.it/acquisto-biglietti/"
TIMEOUT = 25
GIST_FILENAME = "virtus_ticketing_state.json"

KEYWORDS = (
    "biglietteria",
    "biglietti",
    "ticket",
    "accrediti",
    "abbonamenti",
    "prevendita",
)

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
GHA_GIST_TOKEN = os.environ.get("GHA_GIST_TOKEN")
GIST_ID = os.environ.get("GIST_ID")
DISABLE_SCAN = os.environ.get("DISABLE_SCAN", "").lower() in ("1", "true", "yes")


def sha1_text(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def send_telegram_message(text: str, dry_run: bool = False) -> None:
    if dry_run:
        print("[DRY RUN] Telegram message:\n")
        print(text)
        print("\n" + "-" * 80)
        return

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("Telegram credentials missing. Skipping notification.")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }

    resp = requests.post(url, json=payload, timeout=TIMEOUT)
    resp.raise_for_status()


def get_gist_state() -> dict:
    if not GHA_GIST_TOKEN or not GIST_ID:
        return {"seen_articles": {}, "ticketing_page_hash": ""}

    headers = {
        "Authorization": f"token {GHA_GIST_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    url = f"https://api.github.com/gists/{GIST_ID}"

    try:
        resp = requests.get(url, headers=headers, timeout=TIMEOUT)
        if resp.status_code != 200:
            return {"seen_articles": {}, "ticketing_page_hash": ""}

        gist_data = resp.json()
        file_obj = gist_data.get("files", {}).get(GIST_FILENAME)
        if not file_obj:
            return {"seen_articles": {}, "ticketing_page_hash": ""}

        return json.loads(file_obj.get("content", "{}"))
    except Exception as exc:
        print(f"Error reading gist state: {exc}")
        return {"seen_articles": {}, "ticketing_page_hash": ""}


def update_gist_state(state: dict, dry_run: bool = False) -> bool:
    if dry_run:
        print("[DRY RUN] Updated gist state:\n")
        print(json.dumps(state, indent=2, ensure_ascii=False))
        return True

    if not GHA_GIST_TOKEN or not GIST_ID:
        print("Gist credentials missing. Cannot persist state.")
        return False

    headers = {
        "Authorization": f"token {GHA_GIST_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    url = f"https://api.github.com/gists/{GIST_ID}"
    payload = {
        "files": {
            GIST_FILENAME: {
                "content": json.dumps(state, indent=2, ensure_ascii=False)
            }
        }
    }

    try:
        resp = requests.patch(url, headers=headers, json=payload, timeout=TIMEOUT)
        resp.raise_for_status()
        return True
    except Exception as exc:
        print(f"Error updating gist state: {exc}")
        return False


def is_relevant_article(title: str, description: str) -> bool:
    text = normalize_text(f"{title} {description}").lower()
    return any(keyword in text for keyword in KEYWORDS)


def extract_relevant_articles() -> list:
    resp = requests.get(RSS_URL, timeout=TIMEOUT)
    resp.raise_for_status()

    try:
        soup = BeautifulSoup(resp.text, "lxml-xml")
    except Exception:
        soup = BeautifulSoup(resp.text, "html.parser")
    results = []

    for item in soup.find_all("item")[:40]:
        title = normalize_text(item.title.get_text(" ", strip=True) if item.title else "")
        link = item.link.get_text(" ", strip=True) if item.link else ""
        description = normalize_text(item.description.get_text(" ", strip=True) if item.description else "")
        pub_date = normalize_text(item.pubDate.get_text(" ", strip=True) if item.pubDate else "")

        if not title or not link:
            continue
        if not is_relevant_article(title, description):
            continue

        results.append(
            {
                "title": title,
                "link": link,
                "description": description[:400],
                "pub_date": pub_date,
                "hash": sha1_text(f"{title}|{link}|{description}"),
            }
        )

    return results


def fetch_ticketing_snapshot() -> dict:
    resp = requests.get(TICKETING_URL, timeout=TIMEOUT)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")

    main = soup.find("main") or soup.body or soup
    page_text = normalize_text(main.get_text(" ", strip=True))

    anchors = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        label = normalize_text(anchor.get_text(" ", strip=True))
        if not label:
            continue
        packed = f"{label} -> {href}".strip()
        if re.search(r"accredit|bigliett|ticket|abbon", packed, re.IGNORECASE):
            anchors.append(packed)

    anchors = sorted(set(anchors))
    joined = "\n".join(anchors[:25])

    snapshot_source = f"{page_text[:12000]}\n{joined}"
    return {
        "hash": sha1_text(snapshot_source),
        "anchors": anchors,
        "url": TICKETING_URL,
    }


def format_article_message(article: dict) -> str:
    pub = article.get("pub_date") or "Data non disponibile"
    return (
        "🎟️ <b>Nuova news biglietteria Virtus</b>\n\n"
        f"📰 <b>{article['title']}</b>\n"
        f"🗓️ {pub}\n"
        f"🔗 <a href=\"{article['link']}\">Leggi la news</a>"
    )


def format_ticketing_change_message(snapshot: dict) -> str:
    lines = snapshot.get("anchors", [])[:8]
    lines_block = "\n".join(f"• {line}" for line in lines) if lines else "• Nessun link evidenziato"

    return (
        "📣 <b>Aggiornamento pagina ticketing Virtus</b>\n\n"
        f"🔗 <a href=\"{snapshot['url']}\">Apri pagina Acquisto Biglietti</a>\n\n"
        "Sezioni/link rilevati:\n"
        f"{lines_block}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Virtus Bologna Ticketing Bot")
    parser.add_argument("--dry-run", action="store_true", help="Print messages without sending to Telegram/Gist")
    parser.add_argument("--disable-scan", action="store_true", help="Disable scan execution")
    args = parser.parse_args()

    if DISABLE_SCAN or args.disable_scan:
        print("Lo scan è disattivato (DISABLE_SCAN=true / --disable-scan). Esecuzione saltata.")
        return

    state = get_gist_state()
    state.setdefault("seen_articles", {})
    state.setdefault("ticketing_page_hash", "")

    updates_found = False

    try:
        articles = extract_relevant_articles()
        print(f"Relevant articles found: {len(articles)}")

        for article in articles:
            old_hash = state["seen_articles"].get(article["link"])
            if old_hash == article["hash"]:
                continue

            send_telegram_message(format_article_message(article), dry_run=args.dry_run)
            state["seen_articles"][article["link"]] = article["hash"]
            updates_found = True

        # Keep only latest 250 seen articles to avoid unbounded gist growth.
        if len(state["seen_articles"]) > 250:
            trimmed = dict(list(state["seen_articles"].items())[-250:])
            state["seen_articles"] = trimmed

        snapshot = fetch_ticketing_snapshot()
        if snapshot["hash"] != state.get("ticketing_page_hash", ""):
            send_telegram_message(format_ticketing_change_message(snapshot), dry_run=args.dry_run)
            state["ticketing_page_hash"] = snapshot["hash"]
            state["ticketing_last_update"] = datetime.now(UTC).isoformat()
            updates_found = True

        if updates_found:
            update_gist_state(state, dry_run=args.dry_run)
        else:
            print("No updates found.")

    except requests.RequestException as exc:
        print(f"Network error: {exc}")


if __name__ == "__main__":
    main()
