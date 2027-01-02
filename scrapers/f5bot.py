import datetime
import email
import imaplib
import logging
import re
from email.message import Message
from urllib.parse import unquote

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SENDER = "f5bot.com"
# Lien vers un post Reddit, et éventuellement vers un commentaire de ce post
REDDIT_LINK = re.compile(
    r"https?://(?:www\.|old\.|new\.)?reddit\.com/r/(\w+)/comments/(\w+)(?:/[^/\s\"'<>?#]*/?(\w+)?)?",
    re.IGNORECASE,
)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _canonical_url(match: re.Match) -> str:
    subreddit, post_id, comment_id = match.groups()
    url = f"https://www.reddit.com/r/{subreddit}/comments/{post_id}/"
    return url + f"comment/{comment_id}/" if comment_id else url


def _extract_links(msg: Message) -> dict[str, str]:
    """Retourne les liens Reddit d'un email F5Bot, avec le texte qui les accompagne."""
    links = {}
    for part in msg.walk():
        if part.is_multipart() or part.get_content_type() not in ("text/html", "text/plain"):
            continue
        body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")
        if part.get_content_type() == "text/html":
            for a in BeautifulSoup(body, "html.parser").find_all("a", href=True):
                # unquote : le lien Reddit peut être caché dans un lien de redirection
                match = REDDIT_LINK.search(unquote(a["href"]))
                if match:
                    text = a.get_text(" ", strip=True)
                    url = _canonical_url(match)
                    if not links.get(url) and text and not text.lower().startswith("http"):
                        links[url] = text
                    links.setdefault(url, "")
        for match in REDDIT_LINK.finditer(unquote(body)):
            links.setdefault(_canonical_url(match), "")
    return links


def scrape(env: dict, imap_server: str, folders: list[str], days: int) -> list[dict]:
    """Lit les alertes F5Bot reçues ces derniers jours, en lecture seule.

    Les dossiers sont ouverts en lecture seule (EXAMINE) et les emails lus avec
    BODY.PEEK : rien n'est modifié ni marqué comme lu. Seuls les emails envoyés
    par F5Bot sont ouverts.
    """
    user, password = env.get("EMAIL_FROM", ""), env.get("EMAIL_PASSWORD", "")
    if not user or not password:
        logger.warning("Identifiants email absents, alertes F5Bot ignorées")
        return []

    logger.info("Lecture des alertes F5Bot (%s)", imap_server)
    since = datetime.date.today() - datetime.timedelta(days=days)
    criteria = f'(FROM "{SENDER}" SINCE {since.day:02d}-{MONTHS[since.month - 1]}-{since.year})'
    items = {}
    try:
        with imaplib.IMAP4_SSL(imap_server, 993, timeout=30) as imap:
            imap.login(user, password)
            for folder in folders:
                if imap.select(f'"{folder}"', readonly=True)[0] != "OK":
                    logger.warning("  Dossier introuvable : %s", folder)
                    continue
                for msg_id in imap.search(None, criteria)[1][0].split():
                    raw = imap.fetch(msg_id, "(BODY.PEEK[])")[1][0][1]
                    for url, text in _extract_links(email.message_from_bytes(raw)).items():
                        subreddit = url.split("/r/")[1].split("/")[0]
                        kind = "Commentaire" if "/comment/" in url else "Post"
                        title = text or f"{kind} sur r/{subreddit}"
                        if not items.get(url) or (text and items[url]["title"].startswith(kind)):
                            items[url] = {"title": title, "text": title, "url": url, "source": "f5bot"}
    except (imaplib.IMAP4.error, OSError) as e:
        logger.error("Erreur lors de la lecture des emails F5Bot : %s", type(e).__name__)
        return []

    logger.info("  %d lien(s) Reddit dans les alertes F5Bot", len(items))
    return list(items.values())
