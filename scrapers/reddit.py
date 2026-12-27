import logging
import time

import requests

from scrapers.keywords import match_keywords

logger = logging.getLogger(__name__)

# Archive publique de Reddit, sans clé. Doc : https://github.com/ArthurHeitmann/arctic_shift
API_URL = "https://arctic-shift.photon-reddit.com/api/posts/search"
MAX_LIMIT = 100  # au-delà, l'API répond HTTP 400
STALE_HOURS = 24


def _fetch_posts(subreddit: str, limit: int) -> list[dict] | None:
    params = {
        "subreddit": subreddit,
        "sort": "desc",
        "limit": min(limit, MAX_LIMIT),
        "fields": "id,title,selftext,author,created_utc",
    }
    try:
        resp = requests.get(API_URL, params=params, timeout=30)
        resp.raise_for_status()
        return resp.json()["data"] or []
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.error("Erreur Arctic Shift : %s", e)
        return None


def scrape(subreddit: str, keywords: dict[str, list[str]], limit: int = MAX_LIMIT) -> list[dict]:
    """Récupère les posts récents d'un subreddit via Arctic Shift et retourne ceux qui matchent les mots-clés."""
    logger.info("Scraping Reddit r/%s via Arctic Shift", subreddit)
    posts = _fetch_posts(subreddit, limit)
    if posts is None:
        return []
    if not posts:
        logger.warning("  Aucun post trouvé, vérifie le nom du subreddit : %s", subreddit)
        return []

    age_hours = (time.time() - max(post["created_utc"] for post in posts)) / 3600
    if age_hours > STALE_HOURS:
        logger.warning("  Dernier post archivé il y a %d h, Arctic Shift est peut-être en retard", age_hours)

    matches = []
    for post in posts:
        title = post.get("title") or ""
        selftext = post.get("selftext") or ""
        matching_kw = match_keywords(title + " " + selftext, keywords)
        if matching_kw:
            author = post.get("author") or "[deleted]"
            matches.append({
                "title": title,
                "text": selftext[:500] or title,
                "url": f"https://www.reddit.com/r/{subreddit}/comments/{post['id']}/",
                "source": "reddit",
                "author": author,
                "matched_keywords": matching_kw,
            })
            logger.info("  MATCH: '%s' par u/%s [%s]", title[:60], author, ", ".join(matching_kw))

    logger.info("  %d posts analysés, %d matches", len(posts), len(matches))
    return matches
