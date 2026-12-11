"""Réglages, modifiables par variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

#: Racine du dépôt quand le paquet y est installé en mode éditable
#: (``pip install -e .``) : les chemins par défaut s'y rapportent, pour que
#: le serveur MCP trouve ses fichiers quel que soit le dossier d'où un
#: client le lance. Sinon, le dossier courant.
_DEPOT = Path(__file__).resolve().parents[2]
RACINE = _DEPOT if (_DEPOT / "corpus").is_dir() else Path.cwd()


def _env(nom: str, defaut: str) -> str:
    return os.environ.get(nom) or defaut


def _chemin(nom: str, defaut: str) -> Path:
    chemin = Path(_env(nom, defaut))
    return chemin if chemin.is_absolute() else RACINE / chemin


@dataclass
class Reglages:
    #: 127.0.0.1 plutôt que localhost : sous Windows, localhost essaie d'abord
    #: l'IPv6 (::1), où Ollama n'écoute pas, et chaque requête perd environ
    #: 2 secondes avant de se rabattre sur l'IPv4.
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://127.0.0.1:11434"))
    #: Modèles par défaut des dépôts réutilisés, ceux avec lesquels ils ont été
    #: mesurés : mistral 7B pour la pseudonymisation et le tri, ministral-3 8B
    #: et bge-m3 pour la réponse appuyée sur les fiches.
    modele_pseudonymisation: str = field(default_factory=lambda: _env("GUICHET_MODELE_PSEUDO", "mistral"))
    modele_tri: str = field(default_factory=lambda: _env("GUICHET_MODELE_TRI", "mistral"))
    modele_reponse: str = field(default_factory=lambda: _env("GUICHET_MODELE_REPONSE", "ministral-3:8b"))
    modele_embeddings: str = field(default_factory=lambda: _env("GUICHET_MODELE_EMBEDDINGS", "bge-m3"))
    fiches: Path = field(default_factory=lambda: _chemin("GUICHET_FICHES", "corpus/fiches/documents"))
    index: Path = field(default_factory=lambda: _chemin("GUICHET_INDEX", "index.json"))
    #: Demandes déjà triées montrées au modèle de tri (méthode « modèle +
    #: exemples » de tri-demandes-local).
    exemples: Path = field(default_factory=lambda: _chemin("GUICHET_EXEMPLES", "corpus/developpement/demandes.jsonl"))
    #: Base SQLite où la chaîne garde les demandes en attente de validation.
    base: Path = field(default_factory=lambda: _chemin("GUICHET_BASE", "guichet.sqlite"))
    #: Dossier où l'envoi (simulé) écrit les réponses validées.
    envois: Path = field(default_factory=lambda: _chemin("GUICHET_ENVOIS", "sortie/envois"))
    #: Prudence de la réponse appuyée (voir rag-local-souverain) : « couverture »,
    #: la réponse n'est gardée que si la phrase citée est retrouvée dans les
    #: fiches et qu'un second échange juge qu'elle couvre le cas.
    prudence: str = field(default_factory=lambda: _env("GUICHET_PRUDENCE", "couverture"))
    #: Passages de fiches lus pour répondre.
    nb_passages: int = 4
