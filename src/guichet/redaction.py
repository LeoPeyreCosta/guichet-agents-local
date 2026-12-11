"""La question posée par l'usager, puis le brouillon de réponse.

Le brouillon est écrit par le code, pas par le modèle : un cadre fixe
(accusé de réception, service destinataire, formule de politesse) autour de
la seule réponse appuyée sur une fiche, quand la prudence l'a gardée, et de
sa source. Le modèle ne peut donc rien affirmer à l'usager qui n'ait passé
la vérification de rag-local-souverain. Quand il n'y a pas de réponse
gardée, le brouillon annonce que le service répondra : c'est à l'agent de
compléter.
"""

from __future__ import annotations

import json
from typing import Any

CONSIGNE_QUESTION = (
    "Tu lis le message qu'un habitant envoie à sa mairie. Écris, en une phrase, la question administrative à "
    "laquelle la mairie doit répondre, comme on la poserait à un guide des démarches : garde les précisions "
    "qui changent la réponse (âge, majeur ou mineur, première demande ou renouvellement, perte ou vol, en "
    "France ou à l'étranger, nationalité, délai, type de travaux, surface). N'écris aucun nom, aucune "
    "adresse, aucune étiquette entre crochets. Si le message ne pose aucune question à laquelle un guide des "
    "démarches répondrait (un signalement à traiter sur place, une plainte, un remerciement), laisse « question » "
    "vide."
)
SCHEMA_QUESTION = {
    "type": "object",
    "properties": {"question": {"type": "string"}},
    "required": ["question"],
}


def extraire_question(texte: str, modeles: Any) -> str:
    """La question administrative de la demande (pseudonymisée), ou une chaîne
    vide si elle n'en pose pas ; une réponse illisible compte comme vide."""
    echanges = [{"role": "system", "content": CONSIGNE_QUESTION}, {"role": "user", "content": texte}]
    try:
        question = json.loads(modeles.repondre_json(echanges, SCHEMA_QUESTION)).get("question", "")
    except (ValueError, AttributeError):
        return ""
    return " ".join(question.split()) if isinstance(question, str) else ""


def rediger(tri: dict, reponse: dict | None) -> str:
    """Le brouillon : ``tri`` et ``reponse`` sont les dictionnaires de
    ``outils.TriDemande`` et ``outils.ReponseAppuyee``."""
    lignes = ["Madame, Monsieur,", ""]
    if tri["service"] == "AUTRE":
        lignes.append("Nous avons bien reçu votre message. Votre demande ne relève pas des compétences de la "
                      "commune : l'agent qui vous répond vous indiquera l'organisme à contacter.")
    else:
        lignes.append(f"Nous avons bien reçu votre message, transmis au service « {tri['libelle']} ».")
    if reponse and reponse.get("reponse"):
        source = reponse["source"]
        lignes += ["", reponse["reponse"], "",
                   f"Source : service-public.gouv.fr, fiche « {source['titre']} » ({source['adresse']})."]
    elif tri["service"] != "AUTRE":
        lignes += ["", "Le service vous répondra dans les meilleurs délais."]
    lignes += ["", "Cordialement,", "", "Le service relations aux usagers"]
    return "\n".join(lignes)


def alertes(tri: dict, question: str, reponse: dict | None) -> list[str]:
    """Ce que l'agent doit regarder avant de valider."""
    messages = []
    if tri["urgent"]:
        messages.append("Demande signalée urgente : à traiter en priorité.")
    if tri["service"] == "AUTRE":
        messages.append("Hors compétence de la commune selon le tri : indiquer l'organisme à contacter.")
    if not tri.get("extrait"):
        messages.append("Le tri n'a pas pu être rattaché à un passage de la demande : le vérifier.")
    if question and reponse is not None and not reponse.get("reponse"):
        if reponse.get("refus"):
            messages.append("Aucune fiche lue ne répond à la question : réponse à écrire.")
        else:
            messages.append(f"Réponse du modèle écartée ({reponse.get('ecartee')}) : réponse à écrire.")
    if reponse and reponse.get("avertissement"):
        messages.append(reponse["avertissement"])
    return messages
