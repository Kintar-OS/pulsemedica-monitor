#!/usr/bin/env python3
"""
PulseMedica & EyeFloaters Monitor
Surveille pulsemedica.com, r/EyeFloaters et ClinicalTrials.gov pour les essais de lasers sur l'humain (FIH).
"""

import argparse
import logging
import logging.handlers
import os
import sys
import time

import schedule
import yaml
from dotenv import dotenv_values

from scrapers import clinicaltrials, f5bot, pulsemedica, reddit
from notifiers import email_notifier, telegram_notifier
from storage.db import is_seen, item_key, mark_seen

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "data", "monitor.log")

# Logging : console + fichier (la tâche planifiée tourne sans console)
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=500_000, backupCount=1, encoding="utf-8"),
    ],
)
logger = logging.getLogger("monitor")


def load_config() -> dict:
    config_path = os.path.join(BASE_DIR, "config.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


ENV_KEYS = ("EMAIL_FROM", "EMAIL_PASSWORD", "EMAIL_TO", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
CHANNELS = {"email": email_notifier, "telegram": telegram_notifier}
# Sources à ne pas envoyer sur un canal : les alertes F5Bot sont déjà arrivées par email
SKIPPED_SOURCES = {"email": {"f5bot"}}


def load_env() -> dict:
    """Lit les identifiants dans .env, puis dans les variables d'environnement (secrets GitHub)."""
    env = {}
    env_path = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_path):
        env.update({key: value for key, value in dotenv_values(env_path).items() if value})
    env.update({key: os.environ[key] for key in ENV_KEYS if os.environ.get(key)})
    if not env:
        logger.warning("Aucun identifiant trouvé (.env ou secrets), les notifications ne fonctionneront pas")
    return env


def notify(items: list[dict], config: dict, env: dict) -> list[dict]:
    """Envoie les résultats sur chaque canal activé et retourne ceux qui sont arrivés.

    Un résultat compte comme arrivé si un des canaux qui le transportent a réussi
    (sinon un canal en panne ferait renvoyer les mêmes résultats sur l'autre à
    chaque cycle), ou si aucun canal activé ne le transporte.
    """
    carried, delivered = set(), set()
    for name, mod in CHANNELS.items():
        if not config["notifications"][name]["enabled"]:
            continue
        channel_items = [item for item in items if item["source"] not in SKIPPED_SOURCES.get(name, ())]
        if not channel_items:
            continue
        keys = {item_key(item) for item in channel_items}
        carried |= keys
        if mod.send(channel_items, config, env):
            delivered |= keys
    return [item for item in items if item_key(item) in delivered or item_key(item) not in carried]


def send_test(config: dict, env: dict) -> bool:
    """Envoie un message de test sur chaque canal activé. Retourne True si tous ont réussi."""
    item = {
        "title": "Message de test : les notifications fonctionnent",
        "text": "Message de test",
        "url": "https://github.com/Kintar-OS/pulsemedica-monitor/actions",
        "source": "test",
    }
    ok = True
    for name, mod in CHANNELS.items():
        if config["notifications"][name]["enabled"]:
            sent = mod.send([item], config, env)
            logger.info("Test %s : %s", name, "OK" if sent else "ÉCHEC")
            ok = ok and sent
    return ok


def run_check(config: dict, env: dict) -> tuple[list[dict], bool]:
    """Exécute un cycle de vérification complet.

    Retourne les nouveaux résultats, et False si certains n'ont pas pu être envoyés.
    """
    logger.info("=" * 60)
    logger.info("Début du cycle de vérification")
    found = []

    # 1. Scrape PulseMedica
    pm_config = config["sources"]["pulsemedica"]
    found.extend(pulsemedica.scrape(pm_config["urls"], pm_config["keywords"]))

    # 2. Scrape Reddit
    reddit_config = config["sources"]["reddit"]
    found.extend(reddit.scrape(
        subreddit=reddit_config["subreddit"],
        keywords=reddit_config["keywords"],
        limit=reddit_config.get("limit", 100),
    ))

    # 3. Essais cliniques
    found.extend(clinicaltrials.scrape(config["sources"]["clinicaltrials"]["searches"]))

    # 4. Alertes F5Bot reçues par email
    f5_config = config["sources"]["f5bot"]
    if f5_config["enabled"]:
        found.extend(f5bot.scrape(env, f5_config["imap_server"], f5_config["folders"], f5_config["days"]))

    # 5. Ne garder que les nouveautés (un même contenu peut apparaître sur plusieurs pages)
    unique = {item_key(item): item for item in found}
    new_items = [item for item in unique.values() if not is_seen(item)]
    delivered = True

    # 6. Notifications
    if new_items:
        logger.info("%d nouveau(x) résultat(s) trouvé(s)", len(new_items))

        sent = notify(new_items, config, env)
        mark_seen(sent)
        if len(sent) < len(new_items):
            logger.warning("%d résultat(s) non envoyé(s), nouvel essai au prochain cycle", len(new_items) - len(sent))
            delivered = False
    else:
        logger.info("Aucun nouveau résultat")

    logger.info("Fin du cycle de vérification")
    logger.info("=" * 60)
    return new_items, delivered


def main():
    parser = argparse.ArgumentParser(
        description="PulseMedica & EyeFloaters Monitor - Surveille les essais de lasers sur l'humain"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Exécuter une seule vérification puis quitter",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Exécuter en continu selon l'intervalle configuré",
    )
    parser.add_argument(
        "--telegram-id",
        action="store_true",
        help="Afficher ton TELEGRAM_CHAT_ID (après avoir écrit un message au bot)",
    )
    parser.add_argument(
        "--test-notif",
        action="store_true",
        help="Envoyer un message de test par email et Telegram",
    )
    args = parser.parse_args()

    if args.test_notif:
        sys.exit(0 if send_test(load_config(), load_env()) else 1)

    if args.telegram_id:
        telegram_notifier.print_chat_ids(load_env())
        return

    if not args.once and not args.daemon:
        parser.print_help()
        print("\nUtilise --once pour une vérification, --test-notif pour tester les envois, ou --daemon pour le mode continu.")
        sys.exit(1)

    config = load_config()
    env = load_env()

    if args.once:
        logger.info("Mode one-shot")
        results, delivered = run_check(config, env)
        logger.info("Terminé. %d résultat(s) nouveau(x).", len(results))
        if not delivered:
            sys.exit(1)  # fait échouer la tâche GitHub, qui t'envoie alors un email

    elif args.daemon:
        interval = config["schedule"]["interval_hours"]
        logger.info("Mode daemon - vérification toutes les %d heure(s)", interval)

        # Exécution immédiate au démarrage
        run_check(config, env)

        # Planification
        schedule.every(interval).hours.do(run_check, config=config, env=env)

        try:
            while True:
                schedule.run_pending()
                time.sleep(60)
        except KeyboardInterrupt:
            logger.info("Arrêt du monitor (Ctrl+C)")


if __name__ == "__main__":
    main()
