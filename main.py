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

from scrapers import clinicaltrials, pulsemedica, reddit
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


def load_env() -> dict:
    env_path = os.path.join(BASE_DIR, ".env")
    if os.path.exists(env_path):
        return dotenv_values(env_path)
    logger.warning("Fichier .env non trouvé, les notifications ne fonctionneront pas")
    return {}


def notify(items: list[dict], config: dict, env: dict) -> bool:
    """Envoie les résultats sur chaque canal activé.

    Retourne True si au moins un envoi a réussi, ou si aucun canal n'est activé.
    Un seul succès suffit, sinon un canal en panne ferait renvoyer les mêmes
    résultats sur l'autre à chaque cycle.
    """
    channels = {"email": email_notifier, "telegram": telegram_notifier}
    enabled = [mod for name, mod in channels.items() if config["notifications"][name]["enabled"]]
    if not enabled:
        return True
    results = [mod.send(items, config, env) for mod in enabled]
    return any(results)


def run_check(config: dict, env: dict):
    """Exécute un cycle de vérification complet."""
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

    # 4. Ne garder que les nouveautés (un même contenu peut apparaître sur plusieurs pages)
    unique = {item_key(item): item for item in found}
    new_items = [item for item in unique.values() if not is_seen(item)]

    # 5. Notifications
    if new_items:
        logger.info("%d nouveau(x) résultat(s) trouvé(s)", len(new_items))

        if notify(new_items, config, env):
            mark_seen(new_items)
        else:
            logger.warning("Aucune notification envoyée, nouvel essai au prochain cycle")
    else:
        logger.info("Aucun nouveau résultat")

    logger.info("Fin du cycle de vérification")
    logger.info("=" * 60)
    return new_items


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
    args = parser.parse_args()

    if args.telegram_id:
        telegram_notifier.print_chat_ids(load_env())
        return

    if not args.once and not args.daemon:
        parser.print_help()
        print("\nUtilise --once pour un test ou --daemon pour le mode continu.")
        sys.exit(1)

    config = load_config()
    env = load_env()

    if args.once:
        logger.info("Mode one-shot")
        results = run_check(config, env)
        logger.info("Terminé. %d résultat(s) nouveau(x).", len(results))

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
