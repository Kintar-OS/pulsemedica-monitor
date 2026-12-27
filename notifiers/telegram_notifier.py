import logging

import requests

from notifiers import SOURCE_LABELS

logger = logging.getLogger(__name__)

API_URL = "https://api.telegram.org/bot{token}/{method}"
MAX_LENGTH = 3800  # Telegram refuse au-delà de 4096 caractères


def _call(token: str, method: str, payload: dict):
    """Appelle l'API Telegram. Retourne le résultat, ou None en cas d'erreur."""
    try:
        resp = requests.post(API_URL.format(token=token, method=method), json=payload, timeout=30)
        data = resp.json()
    except (requests.RequestException, ValueError) as e:
        # Ne pas afficher e : son message contient l'URL, donc le jeton
        logger.error("Erreur Telegram (%s) : %s", method, type(e).__name__)
        return None
    if not data.get("ok"):
        logger.error("Erreur Telegram (%s) : %s", method, data.get("description"))
        return None
    return data["result"]


def _build_messages(items: list[dict]) -> list[str]:
    """Construit le récapitulatif, découpé en plusieurs messages s'il est trop long."""
    messages = []
    current = f"🔔 PulseMedica Monitor\n{len(items)} nouveau(x) résultat(s) :"
    for item in items:
        block = f"📌 [{SOURCE_LABELS[item['source']]}] {item['title'][:200]}"
        if item.get("matched_keywords"):
            block += "\nMots-clés : " + ", ".join(item["matched_keywords"])
        block += "\n" + item["url"]
        if len(current) + len(block) + 2 > MAX_LENGTH:
            messages.append(current)
            current = block
        else:
            current += "\n\n" + block
    messages.append(current)
    return messages


def send(items: list[dict], config: dict, env: dict) -> bool:
    """Envoie une notification Telegram. Retourne True si tous les messages sont partis."""
    if not items:
        return False

    token = env.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = env.get("TELEGRAM_CHAT_ID", "")

    if not token or not chat_id:
        logger.warning("Configuration Telegram incomplète, notification ignorée")
        return False

    for message in _build_messages(items):
        payload = {"chat_id": chat_id, "text": message, "link_preview_options": {"is_disabled": True}}
        if _call(token, "sendMessage", payload) is None:
            return False

    logger.info("Telegram envoyé (%d résultats)", len(items))
    return True


def print_chat_ids(env: dict):
    """Affiche l'identifiant des personnes qui ont écrit au bot récemment."""
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("Remplis d'abord TELEGRAM_BOT_TOKEN dans .env, puis enregistre le fichier.")
        return

    updates = _call(token, "getUpdates", {})
    if updates is None:
        return

    chats = {u["message"]["chat"]["id"]: u["message"]["chat"] for u in updates if "message" in u}
    if not chats:
        print("Aucun message reçu. Envoie un message à ton bot dans Telegram, puis relance.")
    for chat_id, chat in chats.items():
        print(f"TELEGRAM_CHAT_ID={chat_id}   ({chat.get('first_name') or chat.get('title')})")
