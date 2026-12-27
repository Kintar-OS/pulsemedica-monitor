import logging

import requests

logger = logging.getLogger(__name__)

# Registre officiel des essais cliniques, sans clé. Doc : https://clinicaltrials.gov/data-api/api
API_URL = "https://clinicaltrials.gov/api/v2/studies"
SEARCH_PARAMS = {"sponsor": "query.spons", "condition": "query.cond", "intervention": "query.intr"}

STATUS_LABELS = {
    "NOT_YET_RECRUITING": "Pas encore ouvert au recrutement",
    "RECRUITING": "Recrutement en cours",
    "ENROLLING_BY_INVITATION": "Recrutement sur invitation",
    "ACTIVE_NOT_RECRUITING": "En cours, recrutement fermé",
    "COMPLETED": "Terminé",
    "SUSPENDED": "Suspendu",
    "TERMINATED": "Arrêté",
    "WITHDRAWN": "Retiré",
    "UNKNOWN": "Statut inconnu",
}


def _fetch_studies(search: dict[str, str]) -> list[dict]:
    params = {SEARCH_PARAMS[field]: value for field, value in search.items()}
    params["pageSize"] = 100
    params["fields"] = "NCTId,BriefTitle,OverallStatus,LeadSponsorName"
    try:
        resp = requests.get(API_URL, params=params, timeout=30)
        resp.raise_for_status()
        return resp.json()["studies"]
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.error("Erreur ClinicalTrials.gov : %s", e)
        return []


def scrape(searches: list[dict[str, str]]) -> list[dict]:
    """Retourne les essais cliniques correspondant à au moins une recherche.

    Le statut fait partie du texte : un essai est donc signalé à nouveau quand
    son statut change (par exemple quand le recrutement commence).
    """
    logger.info("Recherche sur ClinicalTrials.gov")
    items = {}
    for search in searches:
        for study in _fetch_studies(search):
            section = study["protocolSection"]
            nct_id = section["identificationModule"]["nctId"]
            status = section["statusModule"]["overallStatus"]
            title = f"{STATUS_LABELS.get(status, status)} : {section['identificationModule']['briefTitle']}"
            sponsor = section["sponsorCollaboratorsModule"]["leadSponsor"]["name"]
            items[nct_id] = {
                "title": title,
                "text": f"{title} ({nct_id}, {sponsor})",
                "url": f"https://clinicaltrials.gov/study/{nct_id}",
                "source": "clinicaltrials",
            }
    logger.info("  %d essais trouvés", len(items))
    return list(items.values())
