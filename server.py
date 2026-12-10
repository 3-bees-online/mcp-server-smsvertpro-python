#!/usr/bin/env python3
"""
SMS Vert Pro — Serveur MCP (Model Context Protocol) — Python

Permet aux agents IA (Claude, GPT, LangChain, CrewAI, etc.)
d'envoyer des SMS via l'API SMS Vert Pro V2.

Prérequis :
  1. Python 3.10+
  2. pip install mcp httpx
  3. Créez un compte gratuit sur https://www.smsvertpro.com
  4. Générez votre token API Bearer depuis l'API V2
  5. Définissez la variable d'environnement SMSVERTPRO_API_TOKEN

Usage :
  SMSVERTPRO_API_TOKEN=votre_token python server.py

@link https://www.smsvertpro.com/api-smsvertpro/
@link https://www.smsvertpro.com/integration-ia/
"""

import os
import re
import sys
import json
import unicodedata
import httpx
from mcp.server.fastmcp import FastMCP

# ─── Configuration ───────────────────────────────────────────────

API_URL = "https://www.smsvertpro.com/api/v2/"
API_TIMEOUT = 30
MAX_MESSAGE_LENGTH = 918  # 6 SMS concaténés max
SENDER_MAX_LENGTH = 11
PHONE_PATTERN = re.compile(r"^\d{10,15}$")
SENDER_PATTERN = re.compile(r"^[a-zA-Z0-9 ]{1,11}$")
DELAY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
OTP_CODE_PATTERN = re.compile(r"^\d{4,8}$")

api_token = os.environ.get("SMSVERTPRO_API_TOKEN", "").strip()
if not api_token:
    print(
        "[ERREUR] Variable d'environnement SMSVERTPRO_API_TOKEN non définie.\n"
        "Créez un compte sur https://www.smsvertpro.com puis générez votre token API.",
        file=sys.stderr,
    )
    sys.exit(1)

mcp = FastMCP("smsvertpro")

# ─── Validation ──────────────────────────────────────────────────


def validate_phone(number: str) -> str:
    """Valide et nettoie un numéro de téléphone."""
    cleaned = number.strip().lstrip("+")
    if not PHONE_PATTERN.match(cleaned):
        raise ValueError(
            f"Numéro invalide : '{number}'. "
            "Format attendu : 10-15 chiffres sans '+' (ex: 33612345678)"
        )
    return cleaned


def validate_sender(sender: str) -> str:
    """Valide le nom d'expéditeur."""
    sender = sender.strip()
    if not sender or not SENDER_PATTERN.match(sender):
        raise ValueError(
            f"Expéditeur invalide : '{sender}'. "
            "11 caractères max, alphanumérique uniquement."
        )
    return sender


def validate_campaign_id(campaign_id: str) -> str:
    """Valide un identifiant de campagne."""
    cleaned = campaign_id.strip()
    if not cleaned or not re.match(r'^[\w\-]+$', cleaned):
        raise ValueError(f"Identifiant de campagne invalide : '{campaign_id}'")
    return cleaned


# ─── API Helper ──────────────────────────────────────────────────


def call_api(payload: dict) -> dict:
    """Appelle l'API SMS Vert Pro V2."""
    payload = dict(payload)
    endpoint = payload.pop("request", "")
    url = API_URL.rstrip("/") + "/" + endpoint

    try:
        with httpx.Client(timeout=API_TIMEOUT, verify=True) as client:
            response = client.post(
                url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_token}",
                },
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException:
        return {"status": "ERROR", "error": "Timeout API (30s)"}
    except httpx.HTTPStatusError as e:
        return {"status": "HTTP_ERROR", "code": e.response.status_code}
    except httpx.RequestError:
        return {"status": "REQUEST_ERROR", "error": "API request failed"}
    except json.JSONDecodeError:
        return {"status": "PARSE_ERROR", "error": "Invalid API response"}


# ─── Tools MCP ───────────────────────────────────────────────────


@mcp.tool()
def send_sms(to: list[str], message: str, sender: str, delay: str = "") -> str:
    """Envoie un SMS à un ou plusieurs destinataires via SMS Vert Pro.

    Les numéros doivent être au format international sans le '+'
    (ex: 33612345678 pour la France). Un SMS fait 160 caractères ; au-delà,
    le message part en plusieurs SMS de 153 caractères, chacun facturé
    (count_sms_parts donne le nombre exact). Avant un envoi à plus de 10
    numéros, montrer à l'utilisateur le texte, le nombre de destinataires et
    le coût, puis attendre son accord.
    IMPORTANT : un SMS commercial doit porter la mention 'STOP 36173' à la fin
    du message (obligation légale) ; sur la route marketing, elle est ajoutée
    si elle manque, mieux vaut l'écrire pour compter juste.

    Args:
        to: Liste des numéros destinataires (ex: ["33612345678"])
        message: Le contenu du SMS à envoyer
        sender: Nom de l'expéditeur affiché (11 car. max, alphanumérique)
        delay: Envoi différé optionnel, format 'YYYY-MM-DD HH:MM'. Un envoi
            programmé reste annulable par cancel_sms jusqu'à l'heure prévue.
    """
    if not to:
        return "Erreur : aucun destinataire fourni."

    try:
        recipients = [validate_phone(n) for n in to]
        sender = validate_sender(sender)
    except ValueError as e:
        return f"Erreur de validation : {e}"

    message = message.strip()
    if not message:
        return "Erreur : le message est vide."
    if len(message) > MAX_MESSAGE_LENGTH:
        return f"Erreur : message trop long ({len(message)} car., max {MAX_MESSAGE_LENGTH})."

    payload = {
        "request": "send_sms",
        "message": {"sender": sender, "text": message},
        "recipients": recipients,
    }

    if delay:
        delay = delay.strip()
        if not DELAY_PATTERN.match(delay):
            return "Erreur : format de date invalide. Attendu : 'YYYY-MM-DD HH:MM'"
        payload["message"]["delay"] = delay + ":00"
        payload["message"]["delay_cancel"] = True

    result = call_api(payload)

    if result.get("status") == "SEND_OK":
        return (
            f"SMS envoyé avec succès.\n"
            f"Campagne ID : {result.get('id', '?')}\n"
            f"Crédits restants : {result.get('credits', '?')}\n"
            f"Nombre de SMS : {result.get('nbsms', '?')}\n"
            f"Date : {result.get('date', '?')}"
        )
    return f"Erreur d'envoi : {result.get('status', 'Inconnu')}"


@mcp.tool()
def check_credits() -> str:
    """Consulte le solde de crédits SMS restants sur le compte SMS Vert Pro.
    1 crédit = 1 SMS de 160 caractères."""
    result = call_api({"request": "credits"})
    if "credits" in result:
        return f"Solde : {result['credits']} crédits SMS disponibles."
    return f"Erreur : {result.get('status', 'Inconnu')}"


@mcp.tool()
def get_delivery_report(campaign_id: str) -> str:
    """Récupère le rapport de délivrabilité d'une campagne SMS envoyée.

    Args:
        campaign_id: L'identifiant de la campagne retourné lors de l'envoi
    """
    try:
        campaign_id = validate_campaign_id(campaign_id)
    except ValueError as e:
        return f"Erreur de validation : {e}"

    result = call_api({"request": "reports", "campaign_id": campaign_id})
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
def get_responses(campaign_id: str) -> str:
    """Récupère les réponses SMS reçues pour une campagne (SMS bidirectionnel).

    Args:
        campaign_id: L'identifiant de la campagne
    """
    try:
        campaign_id = validate_campaign_id(campaign_id)
    except ValueError as e:
        return f"Erreur de validation : {e}"

    result = call_api({"request": "responses", "campaign_id": campaign_id})
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
def verify_number(list_id: str) -> str:
    """Vérifie le format des numéros de téléphone d'une liste de contacts.

    Args:
        list_id: L'identifiant de la liste de contacts à vérifier
    """
    cleaned = list_id.strip()
    if not cleaned or not re.match(r'^[\w\-]+$', cleaned):
        return f"Erreur : identifiant de liste invalide : '{list_id}'"

    result = call_api(
        {"request": "verify_numbers", "liste_id": cleaned, "action": "check"}
    )
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
def get_blacklist() -> str:
    """Récupère la liste des numéros ayant envoyé STOP (désabonnements).
    Ces numéros ne recevront plus de SMS marketing."""
    result = call_api({"request": "blacklist"})
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
def cancel_sms(campaign_id: str, sms_id: str = "") -> str:
    """Annule un SMS programmé ou une campagne entière.

    Seuls les SMS en attente d'envoi (programmés) peuvent être annulés.
    Les crédits sont automatiquement recrédités sur le compte.
    IMPORTANT : le campaign_id est TOUJOURS requis. Il est retourné dans la
    réponse de send_sms (champ 'id'). Pour annuler un SMS spécifique,
    fournir aussi le sms_id en plus du campaign_id.

    Args:
        campaign_id: L'identifiant de la campagne (retourné par send_sms). OBLIGATOIRE.
        sms_id: L'identifiant d'un SMS spécifique à annuler dans la campagne.
                Si non fourni, toute la campagne est annulée.
    """
    try:
        campaign_id = validate_campaign_id(campaign_id)
    except ValueError as e:
        return f"Erreur de validation : {e}"

    payload = {"request": "cancel", "campaign_id": campaign_id}

    if sms_id:
        sms_id = sms_id.strip()
        if not re.match(r'^[\w\-]+$', sms_id):
            return f"Erreur : identifiant SMS invalide : '{sms_id}'"
        payload["sms_id"] = sms_id

    result = call_api(payload)

    status = result.get("status", "")
    if status == "CANCEL_OK":
        return (
            f"Annulation réussie.\n"
            f"Crédits recrédités. Nouveau solde : {result.get('credits', '?')} crédits."
        )
    if status == "INVALID_SMS":
        return "Erreur : SMS introuvable ou déjà envoyé."
    if status == "NO_SMS_FOUND":
        return "Erreur : aucun SMS en attente trouvé pour cette campagne."
    return f"Erreur d'annulation : {status}"


@mcp.tool()
def generate_otp(to: str, sender: str) -> str:
    """Génère un code à 6 chiffres et l'envoie par SMS (authentification 2FA).

    Le code est valable 5 minutes ; un seul code en cours par numéro (sinon
    OTP_ALREADY_EXIST). L'envoi est décompté comme un SMS. Étape suivante :
    demander le code reçu à l'utilisateur, puis appeler verify_otp.

    Args:
        to: Numéro du destinataire au format international (ex: '33612345678')
        sender: Nom de l'expéditeur
    """
    try:
        to = validate_phone(to)
        sender = validate_sender(sender)
    except ValueError as e:
        return f"Erreur de validation : {e}"

    result = call_api({"request": "generate_otp", "gsm": to, "sender": sender})

    # Réponse de l'API : status OK et result OTP_SENT
    if result.get("status") == "OK" and result.get("result") == "OTP_SENT":
        return (
            f"Code OTP envoyé par SMS au {to}. "
            "Demandez à l'utilisateur de saisir le code reçu."
        )
    return f"Erreur OTP : {result.get('status', 'Inconnu')}"


@mcp.tool()
def verify_otp(to: str, code: str) -> str:
    """Vérifie le code OTP saisi par l'utilisateur.

    Résultats : OTP_TRUE (code bon, utilisateur authentifié), OTP_FALSE (code
    faux ou expiré, avec le nombre d'essais restants), OTP_VERIFIED (code déjà
    validé auparavant : ne pas l'accepter une seconde fois). Le code est annulé
    après 5 essais faux ; rappeler alors generate_otp. Aucun crédit consommé.

    Args:
        to: Numéro du destinataire utilisé lors de la génération
        code: Le code OTP saisi par l'utilisateur
    """
    try:
        to = validate_phone(to)
    except ValueError as e:
        return f"Erreur de validation : {e}"

    code = code.strip()
    if not OTP_CODE_PATTERN.match(code):
        return "Erreur : code OTP invalide. Attendu : 4-8 chiffres."

    result = call_api({"request": "verify_otp", "gsm": to, "code": code})

    # Réponses de l'API : status OK + result OTP_TRUE (bon code) ou OTP_VERIFIED
    # (code déjà utilisé), status OTP_FALSE (code faux ou expiré, avec
    # remaining_attempts tant que le code est en cours)
    status = result.get("status", "")
    verdict = result.get("result", "")
    if status == "OK" and verdict == "OTP_TRUE":
        return "Code OTP valide. Identité confirmée."
    if status == "OK" and verdict == "OTP_VERIFIED":
        return (
            f"Code OTP REFUSÉ : ce code a déjà été validé le "
            f"{result.get('verified_at', '?')} et ne peut pas resservir. "
            "Rappeler generate_otp pour en envoyer un nouveau."
        )
    if status == "OTP_FALSE":
        remaining = result.get("remaining_attempts")
        if isinstance(remaining, int):
            if remaining > 0:
                return f"Code OTP invalide. Essais restants : {remaining}."
            return (
                "Code OTP invalide. Plus aucun essai : le code est annulé, "
                "rappeler generate_otp pour en envoyer un nouveau."
            )
        return "Code OTP invalide ou expiré."
    return f"Erreur OTP : {status or 'Inconnu'}"


# ─── Texte et comptage comme l'API SMS Vert Pro V2 ──────────────
# L'API convertit les caractères hors alphabet SMS avant l'envoi (accents, €,
# œ, ponctuation typographique) et ne refuse que les émojis. Ces fonctions
# reprennent sa conversion et son comptage pour annoncer le nombre de SMS.

# Plages d'émojis (points de code)
_EMOJI_PLAGES = (
    (0x1F600, 0x1F64F), (0x1F300, 0x1F5FF), (0x1F680, 0x1F6FF), (0x1F700, 0x1F77F),
    (0x1F780, 0x1F7FF), (0x2600, 0x26FF), (0x2700, 0x27BF), (0x1F900, 0x1F9FF),
    (0x1FA70, 0x1FAFF), (0x1F1E6, 0x1F1FF),
)

# Ponctuation typographique ramenée à des caractères simples (points de code)
_PONCTUATION = {
    chr(0x2018): "'", chr(0x2019): "'", chr(0x201A): "'", chr(0x201B): "'",
    chr(0x201C): '"', chr(0x201D): '"', chr(0x201E): '"', chr(0x201F): '"',
    chr(0x2013): "-", chr(0x2014): "-", chr(0x2015): "-", chr(0x2026): "...",
    chr(0x00A0): " ", chr(0x00AB): "<<", chr(0x00BB): ">>", chr(0x00BD): " 1/2 ",
    chr(0x00BC): " 1/4 ", chr(0x00BE): " 3/4 ",
}

_REMPLACEMENTS = {
    "Â": "A", "Ã": "A", "Å": "A", "Ç": "C", "Ê": "E", "Ë": "E", "Ì": "I", "Í": "I",
    "Î": "I", "Ï": "I", "Ò": "O", "Ó": "O", "Ô": "O", "Õ": "O", "Ù": "U", "Ú": "U",
    "Û": "U", "Ý": "Y", "â": "a", "ã": "a", "ç": "c", "ê": "e", "ë": "e", "ì": "i",
    "í": "i", "î": "i", "ï": "i", "ð": "o", "ò": "o", "ó": "o", "ô": "o", "õ": "o",
    "ù": "u", "ú": "u", "û": "u", "ý": "y", "ÿ": "y", "€": "E", "¨": " ", "^": " ",
    "~": " ", "œ": "oe", "Œ": "OE",
}

_ALPHABET_SMS = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà\f{}\\[]|"
)

_DOUBLES = frozenset("{}\\[]|")


def _contains_emoji(message: str) -> bool:
    return any(debut <= ord(c) <= fin for c in message for debut, fin in _EMOJI_PLAGES)


def _sent_text(message: str) -> str:
    """Texte tel que l'API l'enverra (translittération des autres caractères
    proche de celle de l'API, qui passe par iconv)."""
    texte = "".join(_PONCTUATION.get(c, c) for c in message)
    texte = "".join(_REMPLACEMENTS.get(c, c) for c in texte)
    sortie = []
    for c in texte:
        if c in _ALPHABET_SMS:
            sortie.append(c)
            continue
        ascii_ = unicodedata.normalize("NFKD", c).encode("ascii", "ignore").decode("ascii")
        sortie.append(re.sub(r"['`~^\"]", "", ascii_))
    return "".join(sortie)


def _positions(texte: str) -> list[int]:
    """{ } [ ] | \\ comptent 2 et ne se coupent jamais entre deux parties."""
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    return [2 if c in _DOUBLES else 1 for c in texte]


def _count_sms_parts(texte: str) -> int:
    positions = _positions(texte)
    total = sum(positions)
    if total == 0:
        return 0
    if total <= 160:
        return 1
    parts, part = 1, 0
    for p in positions:
        if part + p > 153:
            parts += 1
            part = 0
        part += p
    return parts


@mcp.tool()
def count_sms_parts(message: str) -> str:
    """Calcule localement combien de SMS (parts) un message va consommer.

    Le calcul porte sur le texte tel que l'API l'enverra. N'envoie rien, ne
    consomme aucun crédit. 1 SMS = 160 caractères (153 par partie au-delà) ;
    { } [ ] | \\ comptent double. Les caractères hors alphabet SMS sont
    convertis à l'envoi (â ê î ô û ç ë ï perdent leur accent, € devient E,
    œ devient oe) : le texte converti est renvoyé. Seuls les émojis sont
    refusés (EMOJI_NOT_ALLOWED), sauf option activée sur demande auprès du
    support SMS Vert Pro.

    Args:
        message: Texte du SMS à analyser
    """
    if not message:
        return "Message vide : 0 part, 0 caractères."

    chars = len(message)

    if _contains_emoji(message):
        return (
            "REFUS PRÉVU : le message contient des émojis. SMS Vert Pro les "
            "refuse par défaut (code 'EMOJI_NOT_ALLOWED').\n\n"
            f"Caractères tapés : {chars}\n\n"
            "Retirer les émojis puis rappeler count_sms_parts. L'option émojis "
            "est activable sur demande auprès du support SMS Vert Pro."
        )

    sent = _sent_text(message)
    if not sent.strip():
        return (
            "ENVOI IMPOSSIBLE : aucun caractère de ce message n'existe dans "
            "l'alphabet SMS. Ils seraient supprimés à l'envoi et le SMS serait "
            "vide. Réécrire le message en caractères latins."
        )

    billing_length = sum(_positions(sent))
    parts = _count_sms_parts(sent)
    per_part = 160 if parts <= 1 else 153
    notes = ""
    if sent != message:
        notes += (
            "\nTexte envoyé (caractères hors alphabet SMS convertis "
            f"automatiquement) : {sent}"
        )
    if billing_length != len(sent.replace("\r\n", "\n").replace("\r", "\n")):
        notes += f"\nLongueur facturée : {billing_length} positions ({{ }} [ ] | \\ comptent 2)"
    return (
        "Encodage : alphabet SMS (GSM-7)\n"
        f"Caractères tapés : {chars}{notes}\n"
        f"Parts (SMS) : {parts}\n"
        f"Capacité par part : {per_part} caractères\n\n"
        f"Coût pour 1 destinataire en France : {parts} crédit(s). "
        "Pour estimer une campagne, multiplier par le nombre de destinataires."
    )


# ─── Démarrage ───────────────────────────────────────────────────

if __name__ == "__main__":
    print("[SMS Vert Pro MCP] Serveur Python démarré.", file=sys.stderr)
    mcp.run(transport="stdio")
