import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate, make_msgid

from notifiers import SOURCE_LABELS

logger = logging.getLogger(__name__)


def send(items: list[dict], config: dict, env: dict) -> bool:
    """Envoie un email récapitulatif des nouveaux contenus détectés. Retourne True si l'envoi a réussi."""
    if not items:
        return False

    smtp_server = config["notifications"]["email"]["smtp_server"]
    smtp_port = config["notifications"]["email"]["smtp_port"]
    email_from = env.get("EMAIL_FROM", "")
    email_password = env.get("EMAIL_PASSWORD", "")
    email_to = env.get("EMAIL_TO", "")

    if not all([email_from, email_password, email_to]):
        logger.warning("Configuration email incomplète, notification ignorée")
        return False

    subject = f"🔔 PulseMedica Monitor : {len(items)} nouveau(x) résultat(s)"

    # Construction du corps HTML
    html_parts = [
        "<html><body>",
        "<h2>Nouveaux contenus sur les essais de lasers sur l'humain</h2>",
        f"<p>{len(items)} résultat(s) trouvé(s) :</p>",
        "<hr>",
    ]

    for item in items:
        source_label = SOURCE_LABELS[item["source"]]
        keywords = item.get("matched_keywords")
        keywords_html = f"<p><em>Mots-clés : {', '.join(keywords)}</em></p>" if keywords else ""
        html_parts.append(f"""
        <div style="margin-bottom: 20px; padding: 10px; border-left: 3px solid #0066cc;">
            <p><strong>{source_label}</strong></p>
            <h3><a href="{item['url']}">{item['title'][:200]}</a></h3>
            <p>{item['text'][:300]}...</p>
            {keywords_html}
        </div>
        """)

    html_parts.append("</body></html>")
    html_body = "\n".join(html_parts)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = email_from
    msg["To"] = email_to
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=email_from.split("@")[-1])
    msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP(smtp_server, smtp_port) as server:
            server.starttls()
            server.login(email_from, email_password)
            server.sendmail(email_from, email_to, msg.as_string())
        logger.info("Email envoyé à %s (%d résultats)", email_to, len(items))
        return True
    except Exception as e:
        logger.error("Erreur d'envoi email : %s", e)
        return False
