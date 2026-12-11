"""API HTTP locale de la chaîne, pour un outil d'automatisation comme n8n.

::

    POST /demandes                 {"texte": "...", "id": "d-42"}
        → 201 : la demande a parcouru la chaîne jusqu'à la validation ; la
          réponse est ce que voit l'agent d'accueil (service, urgence,
          question, brouillon, alertes). « id » est facultatif.
    GET  /demandes
        → 200 : les demandes en attente de validation, urgentes en tête.
    POST /demandes/<id>/decision   {"action": "accepter" | "corriger" | "rejeter",
                                    "texte": "réponse corrigée (pour corriger)",
                                    "service": "CODE (facultatif)"}
        → 200 : envoi simulé (fichier) ou demande à traiter à la main.

Erreurs : 400 (corps ou décision mal formés), 404 (chemin inconnu, ou
aucune demande en attente sous cet identifiant), 405, 409 (identifiant déjà
utilisé), 500, avec ``{"erreur": "..."}``.

L'API n'écoute que sur 127.0.0.1 et n'a aucune authentification : elle ne
doit pas être exposée hors de la machine. Elle traite une requête à la fois
(les modèles occupent la carte graphique de toute façon). L'état des
demandes est celui de la ligne de commande (même base SQLite) : une demande
soumise par l'API peut être validée par ``guichet valider``, et
inversement.
"""

from __future__ import annotations

import json
import re
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import urlsplit

from . import chaine

HOTE = "127.0.0.1"
PORT = 8077
_DECISION = re.compile(r"^/demandes/([^/]+)/decision/?$")


class ErreurApi(Exception):
    def __init__(self, statut: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.statut, self.message = statut, message


def traiter_requete(graphe: Any, checkpointer: Any, methode: str, chemin: str,
                    corps: Any = None) -> tuple[HTTPStatus, Any]:
    """Ce que fait l'API, sans le réseau : (statut, données à renvoyer)."""
    if chemin.rstrip("/") == "/demandes":
        if methode == "GET":
            attente = chaine.en_attente(graphe, checkpointer)
            return HTTPStatus.OK, {"en_attente": sorted(attente, key=lambda v: (not v["urgent"], v["id"]))}
        if methode != "POST":
            raise ErreurApi(HTTPStatus.METHOD_NOT_ALLOWED, "GET ou POST sur /demandes")
        texte = corps.get("texte") if isinstance(corps, dict) else None
        if not isinstance(texte, str) or not texte.strip():
            raise ErreurApi(HTTPStatus.BAD_REQUEST, "champ « texte » attendu : le message de l'usager")
        identifiant = str(corps.get("id") or f"d-{uuid.uuid4().hex[:8]}")
        if graphe.get_state(chaine.config(identifiant)).values:
            raise ErreurApi(HTTPStatus.CONFLICT, f"{identifiant} : identifiant déjà utilisé")
        return HTTPStatus.CREATED, chaine.soumettre(graphe, identifiant, texte)

    trouve = _DECISION.match(chemin)
    if trouve is None:
        raise ErreurApi(HTTPStatus.NOT_FOUND, "chemins : /demandes, /demandes/<id>/decision")
    if methode != "POST":
        raise ErreurApi(HTTPStatus.METHOD_NOT_ALLOWED, "POST sur /demandes/<id>/decision")
    identifiant = trouve.group(1)
    try:
        chaine.verifier_decision(corps)
    except ValueError as erreur:
        raise ErreurApi(HTTPStatus.BAD_REQUEST, str(erreur)) from erreur
    try:
        etat = chaine.decider(graphe, identifiant, corps)
    except ValueError as erreur:
        raise ErreurApi(HTTPStatus.NOT_FOUND, str(erreur)) from erreur
    return HTTPStatus.OK, {"id": identifiant, "action": corps["action"], **etat["envoi"]}


def creer_serveur(graphe: Any, checkpointer: Any, port: int = PORT) -> HTTPServer:
    """Le serveur HTTP, sur 127.0.0.1 (``port=0`` : un port libre, pour les tests)."""

    class Gestionnaire(BaseHTTPRequestHandler):
        def _repondre(self, statut: HTTPStatus, donnees: Any) -> None:
            corps = json.dumps(donnees, ensure_ascii=False).encode("utf-8")
            self.send_response(statut)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _traiter(self, methode: str) -> None:
            corps: Any = None
            if methode == "POST":
                brut = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    corps = json.loads(brut.decode("utf-8")) if brut else {}
                except (UnicodeDecodeError, ValueError):
                    self._repondre(HTTPStatus.BAD_REQUEST, {"erreur": "corps JSON attendu (UTF-8)"})
                    return
            try:
                statut, donnees = traiter_requete(graphe, checkpointer, methode, urlsplit(self.path).path, corps)
            except ErreurApi as erreur:
                statut, donnees = erreur.statut, {"erreur": erreur.message}
            except Exception as erreur:  # une erreur de la chaîne (modèle injoignable…) ne tue pas le serveur
                statut, donnees = HTTPStatus.INTERNAL_SERVER_ERROR, {"erreur": f"{type(erreur).__name__} : {erreur}"}
            self._repondre(statut, donnees)

        def do_GET(self) -> None:  # noqa: N802 (nom imposé par http.server)
            self._traiter("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._traiter("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._traiter("PUT")

        def do_DELETE(self) -> None:  # noqa: N802
            self._traiter("DELETE")

    return HTTPServer((HOTE, port), Gestionnaire)
