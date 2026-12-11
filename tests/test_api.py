from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http import HTTPStatus

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from guichet import api, chaine

DEMANDE = "Bonjour, je suis Josiane Ferrand. Où faire la demande de carte d'identité en mairie ?"
DANGER = "Un arbre tombé barre la route, danger pour les voitures. Paul Martin"


@pytest.fixture
def base(outils):
    checkpointer = InMemorySaver()
    return chaine.construire(outils, checkpointer), checkpointer


def test_soumettre_lister_decider(base):
    graphe, checkpointer = base
    statut, valeur = api.traiter_requete(graphe, checkpointer, "POST", "/demandes", {"texte": DEMANDE, "id": "a-1"})
    assert statut == HTTPStatus.CREATED and valeur["id"] == "a-1" and valeur["service"] == "ETAT_CIVIL"
    assert "Josiane Ferrand" in valeur["texte"] and "La demande de carte d'identité" in valeur["brouillon"]
    api.traiter_requete(graphe, checkpointer, "POST", "/demandes", {"texte": DANGER, "id": "a-2"})

    statut, liste = api.traiter_requete(graphe, checkpointer, "GET", "/demandes")
    assert statut == HTTPStatus.OK and [v["id"] for v in liste["en_attente"]] == ["a-2", "a-1"]  # urgente en tête

    statut, envoi = api.traiter_requete(graphe, checkpointer, "POST", "/demandes/a-1/decision", {"action": "accepter"})
    assert statut == HTTPStatus.OK and envoi["action"] == "accepter" and envoi["fichier"].endswith("a-1.txt")
    statut, envoi = api.traiter_requete(graphe, checkpointer, "POST", "/demandes/a-2/decision", {"action": "rejeter"})
    assert envoi["a_la_main"] is True
    assert api.traiter_requete(graphe, checkpointer, "GET", "/demandes/")[1] == {"en_attente": []}


def test_identifiant_donne_par_l_api(base):
    graphe, checkpointer = base
    statut, valeur = api.traiter_requete(graphe, checkpointer, "POST", "/demandes", {"texte": DEMANDE})
    assert statut == HTTPStatus.CREATED and valeur["id"].startswith("d-")


@pytest.mark.parametrize("methode, chemin, corps, statut", [
    ("POST", "/demandes", {"id": "x"}, HTTPStatus.BAD_REQUEST),                       # pas de texte
    ("POST", "/demandes", ["pas", "un objet"], HTTPStatus.BAD_REQUEST),
    ("DELETE", "/demandes", None, HTTPStatus.METHOD_NOT_ALLOWED),
    ("GET", "/demandes/a-1/decision", None, HTTPStatus.METHOD_NOT_ALLOWED),
    ("POST", "/demandes/a-1/decision", {"action": "valider"}, HTTPStatus.BAD_REQUEST),
    ("POST", "/demandes/a-1/decision", {"action": "corriger"}, HTTPStatus.BAD_REQUEST),  # sans texte
    ("POST", "/demandes/inconnue/decision", {"action": "accepter"}, HTTPStatus.NOT_FOUND),
    ("GET", "/ailleurs", None, HTTPStatus.NOT_FOUND),
])
def test_erreurs(base, methode, chemin, corps, statut):
    graphe, checkpointer = base
    api.traiter_requete(graphe, checkpointer, "POST", "/demandes", {"texte": DEMANDE, "id": "a-1"})
    with pytest.raises(api.ErreurApi) as erreur:
        api.traiter_requete(graphe, checkpointer, methode, chemin, corps)
    assert erreur.value.statut == statut


def test_identifiant_deja_utilise(base):
    graphe, checkpointer = base
    api.traiter_requete(graphe, checkpointer, "POST", "/demandes", {"texte": DEMANDE, "id": "a-1"})
    api.traiter_requete(graphe, checkpointer, "POST", "/demandes/a-1/decision", {"action": "accepter"})
    # Même terminée, une demande garde son identifiant.
    with pytest.raises(api.ErreurApi) as erreur:
        api.traiter_requete(graphe, checkpointer, "POST", "/demandes", {"texte": DEMANDE, "id": "a-1"})
    assert erreur.value.statut == HTTPStatus.CONFLICT


def _appel(port: int, methode: str, chemin: str, corps: bytes | None = None) -> tuple[int, dict]:
    requete = urllib.request.Request(f"http://127.0.0.1:{port}{chemin}", data=corps, method=methode,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=10) as reponse:
            return reponse.status, json.loads(reponse.read().decode("utf-8"))
    except urllib.error.HTTPError as erreur:
        return erreur.code, json.loads(erreur.read().decode("utf-8"))


def test_serveur_http(base, monkeypatch):
    graphe, checkpointer = base
    serveur = api.creer_serveur(graphe, checkpointer, port=0)
    assert serveur.server_address[0] == "127.0.0.1"
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    port = serveur.server_port
    try:
        statut, valeur = _appel(port, "POST", "/demandes",
                                json.dumps({"texte": DEMANDE, "id": "h-1"}, ensure_ascii=False).encode("utf-8"))
        assert statut == 201 and valeur["service"] == "ETAT_CIVIL"
        assert _appel(port, "GET", "/demandes")[1]["en_attente"][0]["id"] == "h-1"
        assert _appel(port, "POST", "/demandes", b"{pas du json")[0] == 400
        assert _appel(port, "PUT", "/demandes", b"{}")[0] == 405
        assert _appel(port, "POST", "/demandes/h-1/decision", json.dumps({"action": "x"}).encode())[0] == 400
        # Une erreur de la chaîne (modèle injoignable…) répond 500 sans arrêter le serveur.
        monkeypatch.setattr(chaine, "soumettre", lambda *a: (_ for _ in ()).throw(RuntimeError("Ollama injoignable")))
        statut, erreur = _appel(port, "POST", "/demandes", json.dumps({"texte": "x", "id": "h-2"}).encode())
        assert statut == 500 and "Ollama injoignable" in erreur["erreur"]
        statut, envoi = _appel(port, "POST", "/demandes/h-1/decision", json.dumps({"action": "accepter"}).encode())
        assert statut == 200 and envoi["id"] == "h-1"
    finally:
        serveur.shutdown()
        serveur.server_close()
