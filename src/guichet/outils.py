"""Les outils de la chaîne, partagés par le serveur MCP et le graphe LangGraph.

Chaque outil s'appuie sur un dépôt déjà publié, installé comme dépendance
(voir pyproject.toml) et appelé tel quel :

- pseudonymiser : ``pseudonymiseur`` (pseudonymisation-locale), règles
  vérifiables et modèle de langue local ;
- trier : ``aiguilleur`` (tri-demandes-local), méthode « modèle + exemples »
  et calcul des délais ;
- chercher et répondre : ``rag_local`` (rag-local-souverain), recherche par
  embeddings dans les fiches, réponse appuyée sur une phrase retrouvée et
  prudence « couverture ».

Ce module ne fait que les assembler et mettre leurs résultats dans des
structures simples (dictionnaires de chaînes, de nombres et de listes),
que le serveur MCP renvoie en JSON et que la chaîne garde dans son état.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

import aiguilleur
import pseudonymiseur
import rag_local
from aiguilleur.delais import TrieurAvecDelais
from aiguilleur.demandes import Demande
from aiguilleur.llm import TrieurLLMExemples
from aiguilleur.services import PAR_CODE
from rag_local.documents import lire_documents
from rag_local.reponse import (
    est_un_refus,
    motif_lisible,
    rechercher,
    repondre,
    sans_gras,
    section_citee,
    signalement,
    valeurs_a_signaler,
    verifier,
)

from .config import Reglages
from .fiches import ADRESSE

#: Données masquées avant que les modèles lisent la demande. Les dates, les
#: lieux et les organismes restent visibles : le tri a besoin des délais
#: (« mon vol est après-demain ») et des lieux (« la rue Pasteur »), et ils
#: n'identifient pas seuls une personne. Une date de naissance reste donc
#: visible : limite assumée, écrite dans le README.
TYPES_MASQUES: tuple[str, ...] = ("PERSONNE", "ADRESSE", "EMAIL", "TELEPHONE", "NIR", "IBAN", "IDENTIFIANT")

_ETIQUETTE = re.compile(r"\[(?:%s)_\d+\]" % "|".join(TYPES_MASQUES))


# ------------------------------------------------------------ pseudonymiser
@dataclass
class Pseudonymisation:
    texte: str
    #: Étiquette → formes d'origine. Donnée sensible : elle ne quitte pas la
    #: machine et n'est montrée qu'à l'agent qui valide.
    table: dict[str, list[str]]
    #: Nombre de données masquées par type.
    masquees: dict[str, int]


def pseudonymiser(texte: str, client: pseudonymiseur.llm.ClientLLM | None) -> Pseudonymisation:
    """Masque les données personnelles ; sans ``client``, règles seules
    (adresses, courriels, téléphones, NIR, IBAN, numéros de dossier, mais pas
    les noms de personnes)."""
    entites, _ = pseudonymiseur.detecter(texte, client, TYPES_MASQUES)
    resultat = pseudonymiseur.remplacer(texte, entites)
    return Pseudonymisation(resultat.texte, resultat.table, dict(resultat.compteurs))


def reidentifier(texte: str, table: dict[str, list[str]]) -> str:
    """Remet les données d'origine à la place des étiquettes (« [PERSONNE_1] »)."""
    return _ETIQUETTE.sub(lambda m: table.get(m.group(), [m.group()])[0], texte)


# ------------------------------------------------------------------- trier
@dataclass
class TriDemande:
    service: str
    libelle: str
    urgent: bool
    #: Passage de la demande qui justifie le tri (vide s'il n'a pas été retrouvé).
    extrait: str
    detail: str


class _EmbeddingsEnCache:
    """Les vecteurs des exemples ne changent pas d'une demande à l'autre :
    ``aiguilleur`` les recalcule à chaque appel, on les garde."""

    def __init__(self, client: aiguilleur.voisins.ClientEmbeddings) -> None:
        self.client = client
        self.cache: dict[str, list[float]] = {}

    def vecteurs(self, textes: list[str]) -> list[list[float]]:
        manquants = list(dict.fromkeys(t for t in textes if t not in self.cache))
        if manquants:
            self.cache.update(zip(manquants, self.client.vecteurs(manquants)))
        return [self.cache[t] for t in textes]


class Trieur:
    """Tri par le modèle de langue, à qui l'on montre les 5 demandes déjà
    triées les plus proches (la meilleure méthode de tri-demandes-local). Les
    délais (« née samedi », « les inscriptions ferment demain ») sont calculés
    par le code : une échéance dans les deux jours rend la demande urgente."""

    def __init__(self, client: aiguilleur.llm.ClientLLM, exemples: list[Demande],
                 embeddings: aiguilleur.voisins.ClientEmbeddings) -> None:
        self.methode = TrieurAvecDelais(TrieurLLMExemples(client, exemples, _EmbeddingsEnCache(embeddings)))

    def trier(self, texte: str, identifiant: str = "") -> TriDemande:
        """``identifiant`` : une demande qui figure parmi les exemples sous le
        même identifiant ne se voit pas en exemple."""
        tri = self.methode.trier([Demande(identifiant or "a-trier", texte)])[0]
        return TriDemande(tri.service, PAR_CODE[tri.service].libelle, tri.urgent, tri.justification, tri.detail)


# ------------------------------------------------------------------ fiches
@dataclass
class Source:
    """Un passage de fiche, avec de quoi le citer."""

    fiche: str  # numéro (« F2191 »)
    titre: str
    adresse: str
    section: str  # titres dont relève le passage (« Attestation d'accueil › … »)
    passage: str
    score: float


def source_de(index: rag_local.Index, passage: rag_local.Passage, score: float, decalage: int = 1) -> Source:
    """``decalage`` : position, dans le passage, de ce qu'on cite ; la
    section est celle des titres ouverts à cet endroit (au moins 1, pour
    qu'un passage qui commence par un titre en relève)."""
    fiche = Path(passage.source).name.split("-", 1)[0]
    texte = index.textes.get(passage.source, "")
    titre = texte.split("\n", 1)[0].lstrip("# ").strip() if texte.startswith("#") else passage.source
    return Source(fiche, titre, ADRESSE + fiche, section_citee(index, passage, max(decalage, 1)), passage.texte,
                  round(score, 3))


def chercher(question: str, index: rag_local.Index, modeles: rag_local.ollama.Modeles, nombre: int = 4) -> list[Source]:
    """Les ``nombre`` passages de fiches les plus proches de la question."""
    recherche = rechercher(question, index, modeles, nombre)
    return [source_de(index, p, s) for s, p in recherche.passages]


@dataclass
class ReponseAppuyee:
    question: str
    #: La réponse du modèle, si elle est donnée ; vide après un refus ou
    #: quand la prudence l'écarte.
    reponse: str = ""
    #: Ce que le modèle a répondu, gardé ou non (pour la relecture).
    brute: str = ""
    refus: bool = False
    #: Pourquoi la prudence a écarté la réponse du modèle (vide sinon).
    ecartee: str = ""
    #: La phrase des fiches retrouvée, qui appuie la réponse, et sa fiche.
    citation: str = ""
    source: Source | None = None
    #: Avertissement pour l'agent (valeur calculée par le modèle).
    avertissement: str = ""
    passages: list[Source] = field(default_factory=list)


def repondre_avec_source(question: str, index: rag_local.Index, modeles: rag_local.ollama.Modeles,
                         prudence: str = "couverture", nombre: int = 4) -> ReponseAppuyee:
    """Réponse appuyée de rag-local-souverain : le modèle répond à partir des
    passages, recopie la phrase qui le justifie, le code la retrouve ; avec
    la prudence « couverture », un second échange vérifie que la phrase
    couvre le cas. Une réponse qui ne passe pas ces contrôles est écartée."""
    recherche = rechercher(question, index, modeles, nombre)
    passages = [source_de(index, p, s) for s, p in recherche.passages]
    brute = sans_gras("".join(repondre(recherche, modeles)).strip())
    resultat = ReponseAppuyee(question, brute=brute, passages=passages)
    if est_un_refus(brute):
        resultat.refus = True
        return resultat
    verification = verifier(question, recherche, brute, modeles, index, prudence, valeurs="signaler")
    if verification.appui is not None:
        rang = verification.appui.rang
        score, passage = recherche.passages[rang - 1]
        resultat.citation = verification.cite
        resultat.source = source_de(index, passage, score, verification.appui.debut)
    if verification.motif:
        resultat.ecartee = motif_lisible(verification)
        return resultat
    resultat.reponse = brute
    calculees = valeurs_a_signaler(verification, "signaler")
    if calculees:
        resultat.avertissement = signalement(calculees)
    return resultat


def en_dict(objet: Any) -> dict:
    """Une structure de ce module, en dictionnaire (pour le JSON et l'état de la chaîne)."""
    return asdict(objet)


# ------------------------------------------------------------ boîte à outils
class ModelesRAG(Protocol):
    modele_embeddings: str

    def vecteurs(self, textes: list[str]) -> list[list[float]]: ...

    def repondre(self, messages: list[dict[str, str]], schema: dict | None = None) -> Any: ...

    def repondre_json(self, messages: list[dict[str, str]], schema: dict) -> str: ...


class Outils:
    """Les clients des modèles et l'index des fiches, créés à la demande.

    Les tests passent de faux clients ; sinon, ceux d'Ollama sont créés à
    partir des réglages."""

    def __init__(self, reglages: Reglages | None = None, *, client_pseudo: Any = None, client_tri: Any = None,
                 embeddings_tri: Any = None, modeles: ModelesRAG | None = None,
                 index: rag_local.Index | None = None, exemples: list[Demande] | None = None) -> None:
        self.reglages = reglages or Reglages()
        r = self.reglages
        self.client_pseudo = client_pseudo or pseudonymiseur.ClientOllama(modele=r.modele_pseudonymisation,
                                                                          url=r.ollama_url)
        self.client_tri = client_tri or aiguilleur.ClientOllama(modele=r.modele_tri, url=r.ollama_url)
        self.embeddings_tri = embeddings_tri or aiguilleur.EmbeddingsOllama(modele=r.modele_embeddings,
                                                                            url=r.ollama_url)
        self.modeles: ModelesRAG = modeles or rag_local.ClientOllama(
            url=r.ollama_url, modele_llm=r.modele_reponse, modele_embeddings=r.modele_embeddings)
        self._index = index
        self._exemples = exemples
        self._trieur: Trieur | None = None

    @property
    def index(self) -> rag_local.Index:
        if self._index is None:
            index = rag_local.Index.charger(self.reglages.index)
            if index is None:
                raise FileNotFoundError(f"Index des fiches absent ({self.reglages.index}) : lancez « guichet indexer ».")
            self._index = index
        return self._index

    @property
    def trieur(self) -> Trieur:
        if self._trieur is None:
            exemples = self._exemples
            if exemples is None:
                exemples = aiguilleur.lire_demandes(self.reglages.exemples)
            self._trieur = Trieur(self.client_tri, exemples, self.embeddings_tri)
        return self._trieur

    def indexer(self, dossier: Path | None = None) -> rag_local.index.Bilan:
        """Construit (ou met à jour) l'index des fiches et l'enregistre."""
        ancien = rag_local.Index.charger(self.reglages.index)
        documents = lire_documents(dossier or self.reglages.fiches)
        index, bilan = rag_local.Index.construire(documents, self.modeles, ancien)
        index.enregistrer(self.reglages.index)
        self._index = index
        return bilan

    # Les outils, tels que le serveur MCP et la chaîne les appellent.
    def pseudonymiser(self, texte: str, avec_modele: bool = True) -> Pseudonymisation:
        return pseudonymiser(texte, self.client_pseudo if avec_modele else None)

    def trier(self, texte: str, identifiant: str = "") -> TriDemande:
        return self.trieur.trier(texte, identifiant)

    def chercher(self, question: str, nombre: int | None = None) -> list[Source]:
        return chercher(question, self.index, self.modeles, nombre or self.reglages.nb_passages)

    def repondre(self, question: str) -> ReponseAppuyee:
        return repondre_avec_source(question, self.index, self.modeles, self.reglages.prudence,
                                    self.reglages.nb_passages)
