"""Faux modèles pour les tests : ni GPU, ni réseau, ni Ollama.

Les vecteurs sont des « sacs de mots » hachés : deux textes sont proches
s'ils partagent des mots. Le faux modèle de réponse recopie la première
phrase du passage le plus proche, et la cite ; les autres échanges (question,
juge de couverture) répondent selon des règles simples, réglables par test.
"""

from __future__ import annotations

import json
import re
import zlib
from pathlib import Path

import pytest
from aiguilleur.demandes import Demande

from guichet.config import Reglages
from guichet.outils import Outils

DIMENSION = 256
MOTS_VIDES = {"de", "la", "le", "les", "des", "du", "un", "une", "et", "en", "a", "à", "d", "l", "je", "pour", "est"}


def sac_de_mots(texte: str) -> list[float]:
    vecteur = [0.0] * DIMENSION
    for mot in re.findall(r"[a-zà-ÿ0-9]+", texte.casefold()):
        if mot not in MOTS_VIDES:
            vecteur[zlib.crc32(mot.encode()) % DIMENSION] += 1.0
    return vecteur


class FauxEmbeddings:
    def __init__(self) -> None:
        self.appels: list[list[str]] = []

    def vecteurs(self, textes: list[str]) -> list[list[float]]:
        self.appels.append(list(textes))
        return [sac_de_mots(t) for t in textes]


class FauxPseudo:
    """Repère comme personnes les noms d'une liste."""

    def __init__(self, noms: tuple[str, ...] = ("Josiane Ferrand", "Paul Martin")) -> None:
        self.noms = noms

    def extraire(self, texte: str) -> list[dict[str, str]]:
        return [{"texte": n, "type": "PERSONNE"} for n in self.noms if n in texte]


class FauxTri:
    """Service selon quelques mots ; urgent si le message le dit ou parle de danger."""

    REGLES = (("carte", "ETAT_CIVIL"), ("accueil", "ETAT_CIVIL"), ("encombrant", "DECHETS"),
              ("impôt", "AUTRE"), ("lampadaire", "VOIRIE"))

    def __init__(self) -> None:
        self.exemples_vus: list[str] = []

    def classer(self, message: str, exemples: str = "") -> dict:
        self.exemples_vus.append(exemples)
        bas = message.casefold()
        service = next((s for mot, s in self.REGLES if mot in bas), "VOIRIE")
        return {"service": service, "urgent": "danger" in bas or "demain" in bas,
                "justification": " ".join(message.split()[:6])}


class FauxModeles:
    """Le modèle de la réponse appuyée (rag_local) et de la question."""

    modele_embeddings = "faux"

    def __init__(self) -> None:
        self.couverture = "oui"
        self.refuser = False
        self.question_illisible = False
        self.citation_fausse = False

    def vecteurs(self, textes: list[str]) -> list[list[float]]:
        return [sac_de_mots(t) for t in textes]

    @staticmethod
    def _premiere_phrase(messages: list[dict[str, str]]) -> str:
        """La phrase des extraits qui partage le plus de mots avec la question."""
        contenu = messages[1]["content"]
        extraits, _, question = contenu.partition("\n\nQUESTION : ")
        lignes = [ligne for ligne in extraits.splitlines() if ligne.strip() and not ligne.startswith(("#", "["))]
        phrases = [p.strip() for ligne in lignes for p in re.split(r"(?<=[.!?])\s+", ligne)
                   if len(p.split()) >= 5 and not p.startswith(("Source", "EXTRAITS"))]
        mots = set(re.findall(r"\w+", question.casefold())) - MOTS_VIDES
        return max(phrases, key=lambda p: len(mots & set(re.findall(r"\w+", p.casefold()))), default="")

    def repondre(self, messages, schema=None):
        if self.refuser:
            yield "Je ne trouve pas cette information dans les documents."
            return
        yield self._premiere_phrase(messages)

    def repondre_json(self, messages, schema) -> str:
        proprietes = schema["properties"]
        if "question" in proprietes:
            if self.question_illisible:
                return "pas du JSON"
            phrases = re.findall(r"[^.!?]*\?", messages[-1]["content"])
            return json.dumps({"question": f"**{phrases[0].strip()}**" if phrases else "",
                               "autres_questions": len(phrases) > 1}, ensure_ascii=False)
        if "citation" in proprietes:
            citation = "Une phrase qui ne figure dans aucune fiche du tout." if self.citation_fausse \
                else self._premiere_phrase(messages)
            return json.dumps({"citation": citation}, ensure_ascii=False)
        if "justifiee" in proprietes:
            return json.dumps({"affirmation": "a", "phrase_dit": "b", "justifiee": self.couverture})
        return "{}"


FICHES = {
    "F1-carte-d-identite-d-un-majeur.md": """# Carte d'identité d'un majeur

La carte nationale d'identité d'une personne majeure.

## Où faire la demande

La demande de carte d'identité se fait en mairie, sur rendez-vous, dans une commune équipée d'une station biométrique.

## Prix

La carte d'identité est gratuite pour une première demande ou un renouvellement.

Source : service-public.gouv.fr, fiche F1.
""",
    "F2-attestation-d-accueil.md": """# Attestation d'accueil

## Démarche

Pour héberger un étranger non européen en visite privée, il faut demander une attestation d'accueil à la mairie.

Source : service-public.gouv.fr, fiche F2.
""",
    "F3-encombrants.md": """# Encombrants (déchets volumineux)

## Collecte

Les encombrants sont collectés par la commune sur rendez-vous ou déposés à la déchetterie.

Source : service-public.gouv.fr, fiche F3.
""",
}

EXEMPLES = [
    Demande("ex-1", "Je voudrais refaire ma carte d'identité.", "ETAT_CIVIL", False),
    Demande("ex-2", "Le lampadaire de la place est éteint.", "VOIRIE", False),
    Demande("ex-3", "Quand passent les encombrants ?", "DECHETS", False),
]


@pytest.fixture
def dossier_fiches(tmp_path: Path) -> Path:
    dossier = tmp_path / "fiches"
    dossier.mkdir()
    for nom, texte in FICHES.items():
        (dossier / nom).write_text(texte, encoding="utf-8")
    return dossier


@pytest.fixture
def reglages(tmp_path: Path, dossier_fiches: Path) -> Reglages:
    r = Reglages()
    r.fiches = dossier_fiches
    r.index = tmp_path / "index.json"
    r.base = tmp_path / "guichet.sqlite"
    r.envois = tmp_path / "envois"
    r.exemples = tmp_path / "exemples.jsonl"
    r.exemples.write_text("\n".join(json.dumps({"id": e.id, "texte": e.texte, "service": e.service,
                                                "urgent": e.urgent}, ensure_ascii=False) for e in EXEMPLES),
                          encoding="utf-8")
    return r


@pytest.fixture
def outils(reglages: Reglages) -> Outils:
    boite = Outils(reglages, client_pseudo=FauxPseudo(), client_tri=FauxTri(), embeddings_tri=FauxEmbeddings(),
                   modeles=FauxModeles())
    boite.indexer()
    return boite
