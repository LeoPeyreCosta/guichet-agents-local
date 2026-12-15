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
    "Tu lis le message qu'un habitant envoie à sa mairie. Écris la question principale qu'il pose, en une "
    "seule phrase courte (25 mots au plus), sans mise en forme, comme on la taperait dans un guide des "
    "démarches, par exemple : « Comment obtenir une carte européenne d'assurance maladie ? ». Garde "
    "seulement les précisions du message qui changent la réponse (âge, majeur ou mineur, première demande "
    "ou renouvellement, perte ou vol, né en France ou à l'étranger, surface, délai) ; n'ajoute rien que le "
    "message ne dise pas. N'écris aucun nom, aucune adresse, aucune étiquette entre crochets. S'il pose "
    "plusieurs questions, garde celle dont dépend la démarche et mets « autres_questions » à vrai. Si le "
    "message ne pose aucune question à laquelle un guide des démarches répondrait (un signalement à traiter "
    "sur place, une plainte, un remerciement), laisse « question » vide."
)
SCHEMA_QUESTION = {
    "type": "object",
    "properties": {"question": {"type": "string"}, "autres_questions": {"type": "boolean"}},
    "required": ["question", "autres_questions"],
}


def extraire_question(texte: str, modeles: Any) -> tuple[str, bool]:
    """(la question principale de la demande pseudonymisée, le message en
    pose-t-il d'autres ?) ; question vide si la demande n'en pose pas. Une
    réponse illisible compte comme vide."""
    echanges = [{"role": "system", "content": CONSIGNE_QUESTION}, {"role": "user", "content": texte}]
    try:
        lu = json.loads(modeles.repondre_json(echanges, SCHEMA_QUESTION))
        question, autres = lu.get("question", ""), lu.get("autres_questions", False)
    except (ValueError, AttributeError):
        return "", False
    if not isinstance(question, str):
        return "", False
    question = " ".join(question.replace("**", "").replace("__", "").split()).strip("«» \"'")
    return question, bool(autres) and bool(question)


def rediger(tri: dict, reponse: dict | None, question: str = "") -> str:
    """Le brouillon : ``tri`` et ``reponse`` sont les dictionnaires de
    ``outils.TriDemande`` et ``outils.ReponseAppuyee``.

    La question comprise est écrite avant la réponse : le modèle répond à
    cette question-là, pas aux mots de l'usager, et un « Oui » peut vouloir
    dire l'inverse de ce qu'il demandait (« Est-ce légal ? »)."""
    lignes = ["Madame, Monsieur,", ""]
    if tri["service"] == "AUTRE" and not question:
        # Un remerciement, ou une plainte dont la question n'a pas été comprise : ne pas
        # affirmer que la demande est hors compétence, le dire sous condition.
        lignes.append("Nous avons bien reçu votre message et vous en remercions. S'il appelle une démarche qui ne "
                      "relève pas de la commune, l'agent qui vous répond vous indiquera l'organisme à contacter.")
    elif tri["service"] == "AUTRE":
        lignes.append("Nous avons bien reçu votre message. Votre demande ne relève pas des compétences de la "
                      "commune : l'agent qui vous répond vous indiquera l'organisme à contacter.")
    else:
        lignes.append(f"Nous avons bien reçu votre message, transmis au service « {tri['libelle']} ».")
    if reponse and reponse.get("reponse"):
        source = reponse["source"]
        if question:
            lignes += ["", f"Vous souhaitez savoir : « {question} »"]
        lignes += ["", reponse["reponse"], "",
                   f"Source : service-public.gouv.fr, fiche « {source['titre']} » ({source['adresse']})."]
    elif tri["service"] != "AUTRE":
        lignes += ["", "Le service vous répondra dans les meilleurs délais."]
    lignes += ["", "Cordialement,", "", "Le service relations aux usagers"]
    return "\n".join(lignes)


def alertes(tri: dict, question: str, reponse: dict | None, autres_questions: bool = False) -> list[str]:
    """Ce que l'agent doit regarder avant de valider."""
    messages = []
    if tri["urgent"]:
        messages.append("Demande signalée urgente : à traiter en priorité.")
    if tri["service"] == "AUTRE":
        messages.append("Hors compétence de la commune selon le tri : indiquer l'organisme à contacter.")
    if not tri.get("extrait"):
        messages.append("Le tri n'a pas pu être rattaché à un passage de la demande : le vérifier.")
    if question and autres_questions:
        messages.append("Le message pose d'autres questions que celle comprise : y répondre aussi.")
    if question and reponse is not None and not reponse.get("reponse"):
        if reponse.get("refus"):
            messages.append("Aucune fiche lue ne répond à la question : réponse à écrire.")
        else:
            messages.append(f"Réponse du modèle écartée ({reponse.get('ecartee')}) : réponse à écrire.")
    if reponse and reponse.get("avertissement"):
        messages.append(reponse["avertissement"])
    return messages
