"""La chaîne, orchestrée par LangGraph.

::

    pseudonymiser → trier ─┬─ (urgent) → alerter ─┬→ question ─┬─ (question) → répondre ─┬→ rédiger → valider
                           └──────────────────────┘            └──────────────────────────┘        │
                                                                                     ┌──────────────┴──────────┐
                                                                         (accepté ou corrigé)              (rejeté)
                                                                                  envoyer                 à la main

Un graphe à étapes fixes, avec trois embranchements décidés par le code
(urgence, question à laquelle une fiche peut répondre, décision de
l'agent) : ce n'est pas un agent qui choisit lui-même ses outils.

``valider`` interrompt le graphe (``langgraph.types.interrupt``) : rien
n'est envoyé tant qu'un agent n'a pas accepté, corrigé ou rejeté le
brouillon. L'état est enregistré à chaque étape par un checkpointer
(SQLite dans la ligne de commande) : la validation peut avoir lieu plus
tard, dans un autre processus.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import redaction
from .outils import Outils, en_dict, reidentifier

ACTIONS = ("accepter", "corriger", "rejeter")


class Etat(TypedDict, total=False):
    id: str
    #: Le message d'origine : seul l'agent qui valide le voit.
    texte: str
    #: Ce que lisent les modèles.
    pseudonymise: str
    table: dict[str, list[str]]
    masquees: dict[str, int]
    tri: dict
    alerte: str
    question: str
    autres_questions: bool
    reponse: dict | None
    brouillon: str
    alertes: list[str]
    decision: dict
    envoi: dict
    #: Secondes passées dans chaque étape.
    durees: dict[str, float]


def _chrono(nom: str, etape: Callable[[Etat], dict]) -> Callable[[Etat], dict]:
    def noeud(etat: Etat) -> dict:
        debut = time.perf_counter()
        mise_a_jour = etape(etat)
        durees = dict(etat.get("durees") or {})
        durees[nom] = round(time.perf_counter() - debut, 3)
        return {**mise_a_jour, "durees": durees}
    return noeud


def construire(outils: Outils, checkpointer: Any = None) -> Any:
    """Le graphe compilé. Sans checkpointer, l'interruption de ``valider``
    est impossible à reprendre : en passer un (``InMemorySaver``,
    ``SqliteSaver``)."""

    def pseudonymiser(etat: Etat) -> dict:
        p = outils.pseudonymiser(etat["texte"])
        return {"pseudonymise": p.texte, "table": p.table, "masquees": p.masquees}

    def trier(etat: Etat) -> dict:
        return {"tri": en_dict(outils.trier(etat["pseudonymise"], etat.get("id", "")))}

    def alerter(etat: Etat) -> dict:
        # L'alerte est portée par l'état, montrée en tête de la validation et
        # listée par « guichet a-valider » ; aucune notification n'est envoyée.
        return {"alerte": f"URGENT : service « {etat['tri']['libelle']} »"}

    def question(etat: Etat) -> dict:
        question, autres = redaction.extraire_question(etat["pseudonymise"], outils.modeles)
        return {"question": question, "autres_questions": autres}

    def repondre(etat: Etat) -> dict:
        return {"reponse": en_dict(outils.repondre(etat["question"]))}

    def rediger(etat: Etat) -> dict:
        reponse = etat.get("reponse")
        return {
            "brouillon": redaction.rediger(etat["tri"], reponse, etat.get("question", "")),
            "alertes": redaction.alertes(etat["tri"], etat.get("question", ""), reponse,
                                         etat.get("autres_questions", False)),
        }

    def valider(etat: Etat) -> dict:
        table = etat.get("table") or {}
        decision = interrupt({
            "id": etat.get("id", ""),
            "texte": etat["texte"],
            "service": etat["tri"]["service"],
            "libelle": etat["tri"]["libelle"],
            "urgent": etat["tri"]["urgent"],
            "question": etat.get("question", ""),
            "reponse": etat.get("reponse"),
            "brouillon": reidentifier(etat["brouillon"], table),
            "alertes": etat.get("alertes", []),
        })
        verifier_decision(decision)
        return {"decision": decision}

    def envoyer(etat: Etat) -> dict:
        decision = etat["decision"]
        texte = decision.get("texte") or reidentifier(etat["brouillon"], etat.get("table") or {})
        # Envoi simulé : la réponse validée est écrite dans un fichier. Brancher
        # un vrai envoi (courriel, portail) sort du périmètre de ce dépôt.
        dossier = Path(outils.reglages.envois)
        dossier.mkdir(parents=True, exist_ok=True)
        fichier = dossier / f"{etat.get('id') or 'demande'}.txt"
        fichier.write_text(texte, encoding="utf-8")
        return {"envoi": {"texte": texte, "fichier": str(fichier), "service": decision.get("service")
                          or etat["tri"]["service"]}}

    def a_la_main(etat: Etat) -> dict:
        return {"envoi": {"texte": "", "fichier": "", "a_la_main": True}}

    graphe = StateGraph(Etat)
    for nom, etape in (("pseudonymiser", pseudonymiser), ("trier", trier), ("alerter", alerter),
                       ("question", question), ("repondre", repondre), ("rediger", rediger),
                       ("valider", valider), ("envoyer", envoyer), ("a_la_main", a_la_main)):
        noeud: Any = _chrono(nom, etape)  # le typage de add_node n'accepte pas un Callable générique
        graphe.add_node(nom, noeud)
    graphe.add_edge(START, "pseudonymiser")
    graphe.add_edge("pseudonymiser", "trier")
    graphe.add_conditional_edges("trier", lambda e: "alerter" if e["tri"]["urgent"] else "question",
                                 ["alerter", "question"])
    graphe.add_edge("alerter", "question")
    graphe.add_conditional_edges("question", lambda e: "repondre" if e.get("question") else "rediger",
                                 ["repondre", "rediger"])
    graphe.add_edge("repondre", "rediger")
    graphe.add_edge("rediger", "valider")
    graphe.add_conditional_edges("valider", lambda e: "a_la_main" if e["decision"]["action"] == "rejeter"
                                 else "envoyer", ["envoyer", "a_la_main"])
    graphe.add_edge("envoyer", END)
    graphe.add_edge("a_la_main", END)
    return graphe.compile(checkpointer=checkpointer)


def verifier_decision(decision: Any) -> None:
    """Une décision mal formée est refusée avant de reprendre le graphe : une
    fois transmise, LangGraph la garde comme réponse à l'interruption."""
    if not isinstance(decision, dict) or decision.get("action") not in ACTIONS:
        raise ValueError(f"décision attendue : {{'action': un de {ACTIONS}}}, reçu {decision!r}")
    if decision["action"] == "corriger" and not str(decision.get("texte", "")).strip():
        raise ValueError("une correction doit donner le texte de la réponse")


def config(identifiant: str) -> dict:
    """La configuration LangGraph d'une demande : un fil par demande."""
    return {"configurable": {"thread_id": identifiant}}


def soumettre(graphe: Any, identifiant: str, texte: str) -> dict:
    """Lance la chaîne sur une demande ; s'arrête à la validation. Rend ce
    que l'agent doit valider (la valeur de l'interruption)."""
    etat = graphe.invoke({"id": identifiant, "texte": texte}, config(identifiant))
    interruptions = etat.get("__interrupt__") or []
    if not interruptions:
        raise RuntimeError(f"{identifiant} : la chaîne s'est terminée sans demander de validation")
    return interruptions[0].value


def decider(graphe: Any, identifiant: str, decision: dict) -> dict:
    """Reprend la chaîne après la décision de l'agent ; rend l'état final."""
    verifier_decision(decision)
    etat = graphe.get_state(config(identifiant))
    if "valider" not in (etat.next or ()):
        raise ValueError(f"{identifiant} : aucune demande en attente de validation sous cet identifiant")
    return graphe.invoke(Command(resume=decision), config(identifiant))


def en_attente(graphe: Any, checkpointer: Any) -> list[dict]:
    """Les demandes arrêtées à la validation (valeur de leur interruption)."""
    fils = dict.fromkeys(c.config["configurable"]["thread_id"] for c in checkpointer.list(None))
    attente = []
    for fil in fils:
        etat = graphe.get_state(config(fil))
        if "valider" in (etat.next or ()) and etat.interrupts:
            attente.append(etat.interrupts[0].value)
    return attente
