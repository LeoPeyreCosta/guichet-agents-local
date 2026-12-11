"""Serveur MCP : les outils de la chaîne, pour un client MCP (un assistant
de code, un autre agent, ou le client Python du SDK officiel ``mcp``).

Quatre outils, qui appellent les mêmes fonctions que la chaîne
(``outils.py``) : pseudonymiser, trier une demande, chercher dans les
fiches, répondre avec la source. Transport stdio : le client lance
``guichet serveur-mcp`` (ou ``python -m guichet.serveur_mcp``) et lui parle
sur son entrée et sa sortie standard.

Protection des données : le client envoie le texte de la demande au
serveur. Si le modèle du client tourne hors de la machine (un
assistant en ligne), ce texte est passé par lui avant d'arriver ici ; la pseudonymisation ne
protège alors que ce qui suit. La table de correspondance (étiquette →
donnée d'origine) n'est jamais renvoyée au client.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from .outils import Outils, en_dict

INSTRUCTIONS = (
    "Outils d'une mairie pour traiter les demandes d'usagers, avec des modèles qui tournent sur la machine "
    "(Ollama). Pseudonymisez une demande avant de la trier ; les réponses sur les démarches viennent des fiches "
    "service-public.gouv.fr et citent leur source. Un agent valide toute réponse avant envoi."
)


def creer_serveur(outils: Outils | None = None) -> MCPServer:
    """Le serveur, avec ses outils. ``outils`` : pour les tests (faux modèles)."""
    serveur: MCPServer = MCPServer("guichet", instructions=INSTRUCTIONS)
    boite = outils or Outils()

    @serveur.tool()
    def pseudonymiser(texte: str, avec_modele: bool = True) -> dict[str, Any]:
        """Masque les données personnelles d'un texte (noms, adresses, courriels, téléphones, numéros de
        sécurité sociale, IBAN, numéros de dossier) par des étiquettes stables comme [PERSONNE_1].
        Les dates, communes et lieux publics restent visibles. avec_modele=False : règles seules, sans
        modèle de langue (rapide, mais les noms de personnes ne sont pas masqués)."""
        resultat = boite.pseudonymiser(texte, avec_modele)
        return {"texte": resultat.texte, "masquees": resultat.masquees}

    @serveur.tool()
    def trier_demande(texte: str) -> dict[str, Any]:
        """Propose le service de la mairie qui doit traiter la demande (code et libellé) et dit si elle est
        urgente, avec le passage de la demande qui justifie ce choix. À appliquer à un texte pseudonymisé."""
        return en_dict(boite.trier(texte))

    @serveur.tool()
    def chercher_dans_les_fiches(question: str, nombre: int = 4) -> dict[str, Any]:
        """Cherche les passages des fiches service-public.gouv.fr (Particuliers) les plus proches d'une
        question sur une démarche. Chaque passage est rendu avec sa fiche, son titre, son adresse et la
        section dont il relève, pour être cité."""
        return {"passages": [en_dict(s) for s in boite.chercher(question, max(1, min(nombre, 10)))]}

    @serveur.tool()
    def repondre_avec_source(question: str) -> dict[str, Any]:
        """Répond à une question sur une démarche à partir des fiches service-public.gouv.fr, avec la phrase
        de la fiche qui appuie la réponse et sa source. Si aucune phrase retrouvée ne couvre le cas, la
        réponse est écartée (champ « reponse » vide, raison dans « ecartee ») et les passages lus sont
        rendus pour qu'un agent réponde lui-même."""
        return en_dict(boite.repondre(question))

    return serveur


def main() -> None:
    creer_serveur().run("stdio")


if __name__ == "__main__":
    main()
