"""Le serveur MCP, interrogé par le client du SDK officiel ``mcp`` : en
mémoire avec de faux modèles, puis lancé comme un vrai client le ferait,
dans un processus séparé sur stdio."""

from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import Client, StdioServerParameters

from guichet.serveur_mcp import creer_serveur

OUTILS = {"pseudonymiser", "trier_demande", "chercher_dans_les_fiches", "repondre_avec_source"}


def _appeler(serveur, nom: str, arguments: dict) -> dict:
    async def appel() -> dict:
        async with Client(serveur) as client:
            resultat = await client.call_tool(nom, arguments)
            assert not resultat.is_error, resultat.content
            return resultat.structured_content
    return asyncio.run(appel())


def test_liste_des_outils(outils):
    async def lister() -> set[str]:
        async with Client(creer_serveur(outils)) as client:
            return {t.name for t in (await client.list_tools()).tools}
    assert asyncio.run(lister()) == OUTILS


def test_pseudonymiser_ne_rend_pas_la_table(outils):
    resultat = _appeler(creer_serveur(outils), "pseudonymiser",
                        {"texte": "Josiane Ferrand, 06 12 34 56 78, demande un acte de naissance."})
    assert set(resultat) == {"texte", "masquees"}
    assert "Josiane" not in resultat["texte"] and "06 12" not in resultat["texte"]


def test_trier_demande(outils):
    resultat = _appeler(creer_serveur(outils), "trier_demande", {"texte": "Les encombrants passent quand ?"})
    assert resultat["service"] == "DECHETS" and resultat["libelle"] == "Collecte des déchets"


def test_chercher_dans_les_fiches(outils):
    resultat = _appeler(creer_serveur(outils), "chercher_dans_les_fiches",
                        {"question": "attestation d'accueil d'un étranger", "nombre": 50})
    passages = resultat["passages"]
    assert len(passages) == 3  # nombre plafonné à 10, et l'index n'a que 3 passages
    assert passages[0]["fiche"] == "F2" and passages[0]["adresse"].endswith("F2")


def test_repondre_avec_source(outils):
    resultat = _appeler(creer_serveur(outils), "repondre_avec_source",
                        {"question": "Où faire la demande de carte d'identité en mairie ?"})
    assert resultat["reponse"] and resultat["source"]["fiche"] == "F1" and resultat["citation"]


def test_serveur_lance_sur_stdio():
    """Ce que fait un client MCP réel : lancer la commande et
    dialoguer sur stdio. Sans Ollama : liste des outils et règles seules."""
    parametres = StdioServerParameters(command=sys.executable, args=["-m", "guichet.serveur_mcp"],
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    async def dialogue() -> tuple[set[str], dict]:
        async with Client(parametres) as client:
            noms = {t.name for t in (await client.list_tools()).tools}
            resultat = await client.call_tool("pseudonymiser", {"texte": "Écrire à jean@example.fr", "avec_modele": False})
            return noms, json.loads(resultat.content[0].text)
    noms, resultat = asyncio.run(dialogue())
    assert noms == OUTILS
    assert resultat == {"texte": "Écrire à [EMAIL_1]", "masquees": {"EMAIL": 1}}
