"""Fiches « Particuliers » de service-public.gouv.fr utiles en mairie.

La Direction de l'information légale et administrative (DILA) publie ces
fiches sous Licence Ouverte, en XML, dans une archive mise à jour chaque
jour (jeu de données « Fiches pratiques et ressources de
Service-Public.gouv.fr Particuliers » sur data.gouv.fr) :

    https://lecomarquage.service-public.gouv.fr/vdd/3.5/part/zip/vosdroits-latest.zip

Ce module garde les fiches des dossiers choisis (état civil, papiers
d'identité, élections, urbanisme…) et les écrit en Markdown, une fiche par
fichier, en gardant leurs titres. Une fiche donne souvent des règles
différentes selon la situation (personne majeure ou mineure, en France ou à
l'étranger) : ces situations deviennent des titres, sans quoi un passage
découpé au milieu d'une fiche ne dirait plus à qui il s'applique. La
conversion suit le même principe que l'outil du dépôt rag-local-souverain
pour les fiches de la fonction publique. Bibliothèque standard seulement.
"""

from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

DC = "{http://purl.org/dc/elements/1.1/}"
ADRESSE = "https://www.service-public.gouv.fr/particuliers/vosdroits/"

#: Blocs sans contenu utile pour répondre : navigation, liens, références,
#: glossaire, adresses, services en ligne.
IGNORES = frozenset({
    "SurTitre", "Audience", "Canal", "FilDAriane", "Theme", "SousThemePere", "DossierPere",
    "VoirAussi", "Reference", "Definition", "Abreviation", "QuestionReponse", "PourEnSavoirPlus",
    "ServiceEnLigne", "OuSAdresser", "Partenaire", "Actualite", "CommentFaireSi", "InformationComplementaire",
    "Titre", "TitreRiche", "TitreFlottant", "Source", "Montant", "Complement", "Condition", "FicheConnexe",
    "Questionnaire", "QuiPeutMAider", "SousDossierPere", "LienWeb", "LienInterne", "LienExterneCommente",
})
#: Encadrés : leur nom devient une étiquette en tête du paragraphe.
ENCADRES = {"ASavoir": "À savoir", "ANoter": "À noter", "Attention": "Attention", "Rappel": "Rappel",
            "Exemple": "Exemple", "Remarque": "Remarque"}


@dataclass(frozen=True)
class Fiche:
    identifiant: str
    titre: str
    dossier: str
    date: str
    texte: str

    @property
    def adresse(self) -> str:
        return ADRESSE + self.identifiant

    @property
    def nom_de_fichier(self) -> str:
        sans_accents = unicodedata.normalize("NFD", self.titre.casefold())
        sans_accents = "".join(c for c in sans_accents if unicodedata.category(c) != "Mn")
        mots = re.findall(r"[a-z0-9]+", sans_accents)
        return f"{self.identifiant}-{'-'.join(mots)[:60].rstrip('-')}.md"


def en_ligne(element: ET.Element | None) -> str:
    """Le texte d'un élément et de ses descendants, espaces normalisés."""
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def _rendre(element: ET.Element, niveau: int, lignes: list[str]) -> None:
    """Ajoute à ``lignes`` le Markdown de l'élément ; ``niveau`` est celui
    des titres de ses chapitres."""
    balise = element.tag
    if balise in IGNORES:
        return
    if balise == "Paragraphe":
        texte = en_ligne(element)
        if texte:
            lignes += [texte, ""]
    elif balise in ("Chapitre", "SousChapitre", "Situation", "Cas"):
        titre = en_ligne(element.find("Titre"))
        if titre:
            prefixe = "Cas : " if balise == "Cas" else ""
            lignes += [f"{'#' * min(niveau, 6)} {prefixe}{titre}", ""]
        for enfant in element:
            _rendre(enfant, niveau + 1, lignes)
    elif balise == "Liste":
        for item in element.findall("Item"):
            texte = en_ligne(item)
            if texte:
                lignes.append(f"- {texte}")
        lignes.append("")
    elif balise == "Tableau":
        titre = en_ligne(element.find("Titre"))
        if titre:
            lignes += [titre, ""]
        rangees = [[en_ligne(c) for c in r.findall("Cellule")] for r in element.findall("Rangée")]
        rangees = [r for r in rangees if any(r)]
        if rangees:
            largeur = max(len(r) for r in rangees)
            for numero, rangee in enumerate(rangees):
                lignes.append("| " + " | ".join(rangee + [""] * (largeur - len(rangee))) + " |")
                if numero == 0:
                    lignes.append("|" + "---|" * largeur)
            lignes.append("")
    elif balise in ENCADRES:
        corps = " ".join(en_ligne(e) for e in element if e.tag not in ("Titre", "TitreRiche"))
        if corps:
            lignes += [f"**{ENCADRES[balise]}** : {corps}", ""]
    elif len(element):
        # Conteneurs (Texte, Introduction, ListeSituations, BlocCas…) : on descend.
        for enfant in element:
            _rendre(enfant, niveau, lignes)
    else:
        texte = en_ligne(element)
        if texte:
            lignes += [texte, ""]


def convertir(xml: bytes) -> Fiche:
    """Une fiche XML de la DILA, en Markdown."""
    racine = ET.fromstring(xml)
    identifiant = racine.get("ID") or ""
    titre = " ".join((racine.findtext(f"{DC}title") or "").split())
    date = (racine.findtext(f"{DC}date") or "").replace("modified", "").strip()
    dossier = racine.find("DossierPere")
    lignes = [f"# {titre}", ""]
    description = racine.findtext(f"{DC}description")
    if description:
        lignes += [" ".join(description.split()), ""]
    for enfant in racine:
        if not enfant.tag.startswith("{"):
            _rendre(enfant, 2, lignes)
    lignes += [f"Source : service-public.gouv.fr, fiche {identifiant} ({ADRESSE}{identifiant}), DILA, "
               f"Licence Ouverte, mise à jour du {date}.", ""]
    texte = re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip() + "\n"
    return Fiche(identifiant, titre, dossier.get("ID", "") if dossier is not None else "", date, texte)


def lire_selection(chemin: Path) -> tuple[set[str], set[str]]:
    """Le fichier de sélection : un identifiant par ligne, dossier (N…) ou
    fiche (F…), suivi d'un commentaire facultatif après « # »."""
    dossiers: set[str] = set()
    fiches: set[str] = set()
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        identifiant = ligne.split("#", 1)[0].strip()
        if re.fullmatch(r"N\d+", identifiant):
            dossiers.add(identifiant)
        elif re.fullmatch(r"F\d+", identifiant):
            fiches.add(identifiant)
        elif identifiant:
            raise ValueError(f"{chemin} : identifiant inattendu « {identifiant} »")
    return dossiers, fiches


def extraire(archive: Path, dossiers: set[str], fiches: set[str]) -> list[Fiche]:
    """Les fiches de l'archive rangées dans l'un des ``dossiers``, plus les
    ``fiches`` citées une à une, triées par numéro."""
    trouvees = []
    with zipfile.ZipFile(archive) as zf:
        for nom in zf.namelist():
            if not re.fullmatch(r"(?:.*/)?F\d+\.xml", nom):
                continue
            fiche = convertir(zf.read(nom))
            if fiche.dossier in dossiers or fiche.identifiant in fiches:
                trouvees.append(fiche)
    return sorted(trouvees, key=lambda f: int(f.identifiant[1:]))


def ecrire(fiches: list[Fiche], dossier: Path) -> None:
    """Écrit les fiches et retire celles d'une extraction précédente qui ne
    sont plus sélectionnées."""
    dossier.mkdir(parents=True, exist_ok=True)
    gardes = {f.nom_de_fichier for f in fiches}
    for ancien in dossier.glob("F*.md"):
        if ancien.name not in gardes:
            ancien.unlink()
    for fiche in fiches:
        (dossier / fiche.nom_de_fichier).write_text(fiche.texte, encoding="utf-8", newline="\n")
