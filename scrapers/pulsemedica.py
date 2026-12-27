import logging

import requests
from bs4 import BeautifulSoup

from scrapers.keywords import match_keywords

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "PulseMedicaMonitor/1.0 (Eye Floater Research Monitor)"
}


def _fetch_page(url: str) -> str | None:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        return resp.text
    except requests.RequestException as e:
        logger.error("Erreur lors du fetch de %s : %s", url, e)
        return None


def _extract_items_from_html(html: str, base_url: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items = []

    # Cherche les articles, sections de news, liens avec contenu textuel
    # PulseMedica est sur Wix, on cherche les conteneurs de contenu courants
    selectors = [
        "article",
        "[data-testid='richTextElement']",
        ".blog-post-preview",
        ".news-item",
        "[class*='post']",
        "[class*='news']",
        "[class*='article']",
        "[class*='blog']",
    ]

    seen_texts = set()
    for selector in selectors:
        for el in soup.select(selector):
            title_el = el.find(["h1", "h2", "h3", "h4", "a"])
            title = title_el.get_text(strip=True) if title_el else ""
            text = el.get_text(separator=" ", strip=True)

            if not text or text in seen_texts:
                continue
            seen_texts.add(text)

            link = ""
            link_el = el.find("a", href=True)
            if link_el:
                href = link_el["href"]
                if href.startswith("/"):
                    link = base_url.rstrip("/") + href
                elif href.startswith("http"):
                    link = href

            items.append({
                "title": title or text[:100],
                "text": text,
                "url": link or base_url,
                "source": "pulsemedica",
            })

    # Fallback : extraire tous les blocs de texte significatifs de la page
    if not items:
        for tag in soup.find_all(["p", "div", "span", "h1", "h2", "h3"]):
            text = tag.get_text(separator=" ", strip=True)
            if len(text) > 50 and text not in seen_texts:
                seen_texts.add(text)
                items.append({
                    "title": text[:100],
                    "text": text,
                    "url": base_url,
                    "source": "pulsemedica",
                })

    return items


def scrape(urls: list[str], keywords: dict[str, list[str]]) -> list[dict]:
    """Scrape les pages PulseMedica et retourne les items qui matchent les mots-clés."""
    all_matches = []

    for url in urls:
        logger.info("Scraping PulseMedica : %s", url)
        html = _fetch_page(url)
        if not html:
            continue

        items = _extract_items_from_html(html, url)
        logger.info("  %d éléments trouvés sur %s", len(items), url)

        for item in items:
            matching_kw = match_keywords(item["title"] + " " + item["text"], keywords)
            if matching_kw:
                item["matched_keywords"] = matching_kw
                all_matches.append(item)
                logger.info("  MATCH: '%s' [%s]", item["title"][:60], ", ".join(matching_kw))

    return all_matches
