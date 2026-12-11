"""Mesure de la chaîne sur des demandes annotées (voir corpus/README.md).

Chaque demande passe dans la chaîne jusqu'à la validation, qui n'est pas
simulée : on mesure ce que l'agent recevrait. Par étape :

- pseudonymisation : une donnée personnelle annotée est encore visible,
  entière ou en partie (un mot de trois lettres ou plus, un nombre), dans le
  texte que lisent les modèles ;
- tri : service et urgence ;
- recherche : une fiche attendue figure parmi les passages lus pour
  répondre (demandes qui ont une fiche attendue) ;
- brouillon : la réponse est-elle donnée, et sa source est-elle une fiche
  attendue ? Le contenu ne peut se juger qu'à la relecture : le bilan
  complet demande le fichier de relecture (``relecture.csv``), où chaque
  brouillon est classé « juste », « a_completer » (pas de réponse alors
  qu'il en fallait une : l'agent l'écrit) ou « faux » (affirme quelque
  chose d'inexact à l'usager, ou se trompe de démarche).
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
import unicodedata
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO, Any

from .chaine import config, soumettre

VERDICTS = ("juste", "a_completer", "faux")


@dataclass
class DemandeAnnotee:
    id: str
    texte: str
    service: str
    urgent: bool
    fiches: list[str] = field(default_factory=list)
    donnees_personnelles: list[str] = field(default_factory=list)
    attendu: str = ""
    note: str = ""


def lire_jeu(chemin: Path) -> list[DemandeAnnotee]:
    demandes = []
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        if ligne.strip():
            d = json.loads(ligne)
            demandes.append(DemandeAnnotee(d["id"], d["texte"], d["service"], bool(d["urgent"]),
                                           list(d.get("fiches") or []), list(d.get("donnees_personnelles") or []),
                                           d.get("attendu", ""), d.get("note", "")))
    return demandes


# ------------------------------------------------------- pseudonymisation
#: Mots d'une donnée personnelle qui ne la trahissent pas s'ils restent visibles.
_ANODINS = frozenset("""
    rue avenue boulevard chemin impasse allee place route quai cours square residence lotissement lieu dit
    faubourg passage sentier esplanade promenade voie cite batiment escalier appartement
    bis ter de la le les des du d l et sur en aux au mme madame monsieur mr mlle dr docteur famille
    numero dossier allocataire client fr com net org gmail laposte orange free hotmail outlook wanadoo yahoo sfr
""".split())


def _sans_accents(texte: str) -> str:
    texte = unicodedata.normalize("NFD", texte.casefold())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def _jetons(texte: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _sans_accents(texte))


def donnees_visibles(donnees: Iterable[str], texte: str,
                     original: str | None = None) -> tuple[list[str], list[str]]:
    """(données encore visibles entières, données visibles en partie) dans le
    texte pseudonymisé. En partie : un mot de trois lettres ou plus, ou un
    nombre de deux chiffres ou plus, de la donnée figure encore dans le texte
    (« Josiane [PERSONNE_1] » pour « Josiane Ferrand »). Les chiffres d'un
    numéro sont comparés sans leurs séparateurs ; un courriel l'est par ce
    qui précède « @ ».

    ``original`` : le message d'origine. Un mot qui y figure aussi hors des
    données à masquer n'est pas une fuite : le guide laisse visible une rue
    citée sans numéro (« le mur sur la rue des Lilas » quand l'adresse
    « 12 rue des Lilas » est masquée)."""
    donnees = list(donnees)
    jetons_texte = set(_jetons(texte))
    chiffres_texte = re.sub(r"\D", "", texte)
    legitimes: set[str] = set()
    if original is not None:
        reste = original
        for donnee in sorted(donnees, key=len, reverse=True):
            reste = reste.replace(donnee, " ")
        legitimes = set(_jetons(reste))
    entieres, partielles = [], []
    for donnee in donnees:
        if donnee in texte:
            entieres.append(donnee)
            continue
        if "@" in donnee:
            locale = _jetons(donnee.partition("@")[0])
            if locale and " ".join(locale) in " ".join(_jetons(texte)):
                partielles.append(donnee)
            continue
        chiffres = re.sub(r"\D", "", donnee)
        mots = [j for j in _jetons(donnee) if j not in _ANODINS and not j.isdigit() and len(j) >= 3
                and j not in legitimes]
        nombres = [j for j in _jetons(donnee) if j.isdigit() and len(j) >= 2 and j not in legitimes]
        visibles = (any(m in jetons_texte for m in mots) or any(n in jetons_texte for n in nombres)
                    or (len(chiffres) >= 8 and chiffres in chiffres_texte))
        if visibles:
            partielles.append(donnee)
    return entieres, partielles


# ------------------------------------------------------------- une demande
@dataclass
class Resultat:
    id: str
    service_attendu: str
    service: str
    urgent_attendu: bool
    urgent: bool
    fiches_attendues: list[str]
    donnees: int
    visibles_entieres: list[str]
    visibles_partielles: list[str]
    pseudonymise: str
    question: str
    fiches_lues: list[str]
    reponse: str
    reponse_brute: str
    refus: bool
    ecartee: str
    source: str
    citation: str
    avertissement: str
    brouillon: str
    alertes: list[str]
    attendu: str
    duree: float
    durees: dict[str, float]
    autres_questions: bool = False

    @property
    def pseudonymisation_juste(self) -> bool:
        return not self.visibles_entieres and not self.visibles_partielles

    @property
    def service_juste(self) -> bool:
        return self.service == self.service_attendu

    @property
    def urgence_juste(self) -> bool:
        return self.urgent == self.urgent_attendu

    @property
    def fiche_trouvee(self) -> bool | None:
        """Une fiche attendue parmi les passages lus ; None si aucune n'est attendue."""
        if not self.fiches_attendues:
            return None
        return bool(set(self.fiches_attendues) & set(self.fiches_lues))

    @property
    def reponse_donnee(self) -> bool:
        return bool(self.reponse)

    @property
    def verdict_automatique(self) -> str:
        """Ce que le code peut dire du brouillon sans le lire : « a_completer »
        si une fiche était attendue et qu'aucune réponse n'est donnée ;
        « juste » pour un simple accusé de réception quand aucune fiche
        n'était attendue ; « a_relire » sinon (réponse donnée)."""
        if self.reponse_donnee:
            return "a_relire"
        return "a_completer" if self.fiches_attendues else "juste"


def evaluer_une(graphe: Any, demande: DemandeAnnotee, fil: str) -> Resultat:
    """Passe une demande dans la chaîne jusqu'à la validation."""
    debut = time.perf_counter()
    soumettre(graphe, fil, demande.texte)
    duree = time.perf_counter() - debut
    etat = graphe.get_state(config(fil)).values
    tri = etat["tri"]
    reponse = etat.get("reponse") or {}
    entieres, partielles = donnees_visibles(demande.donnees_personnelles, etat["pseudonymise"], demande.texte)
    return Resultat(
        id=demande.id, service_attendu=demande.service, service=tri["service"],
        urgent_attendu=demande.urgent, urgent=tri["urgent"], fiches_attendues=demande.fiches,
        donnees=len(demande.donnees_personnelles), visibles_entieres=entieres, visibles_partielles=partielles,
        pseudonymise=etat["pseudonymise"], question=etat.get("question", ""),
        fiches_lues=[p["fiche"] for p in reponse.get("passages", [])],
        reponse=reponse.get("reponse", ""), reponse_brute=reponse.get("brute", ""),
        refus=bool(reponse.get("refus")), ecartee=reponse.get("ecartee", ""),
        source=(reponse.get("source") or {}).get("fiche", ""), citation=reponse.get("citation", ""),
        avertissement=reponse.get("avertissement", ""), brouillon=etat.get("brouillon", ""),
        alertes=list(etat.get("alertes") or []), attendu=demande.attendu,
        duree=round(duree, 2), durees=dict(etat.get("durees") or {}),
        autres_questions=bool(etat.get("autres_questions")),
    )


def ligne_de_journal(r: Resultat) -> str:
    morceaux = [f"{r.id:8} {r.duree:5.1f} s"]
    morceaux.append("pseudo ok" if r.pseudonymisation_juste else
                    f"pseudo : {len(r.visibles_entieres) + len(r.visibles_partielles)} donnée(s) visible(s)")
    morceaux.append(f"service {r.service}" + ("" if r.service_juste else f" (attendu {r.service_attendu})"))
    if not r.urgence_juste:
        morceaux.append("URGENCE MANQUÉE" if r.urgent_attendu else "fausse alerte")
    elif r.urgent:
        morceaux.append("urgence repérée")
    if r.fiche_trouvee is not None:
        morceaux.append("fiche trouvée" if r.fiche_trouvee else "fiche non trouvée")
    if r.reponse_donnee:
        morceaux.append(f"réponse donnée ({r.source}{'' if r.source in r.fiches_attendues else ', non attendue'})")
    elif r.question:
        morceaux.append("refus" if r.refus else "réponse écartée")
    else:
        morceaux.append("sans question")
    return "  ".join(morceaux)


def evaluer(graphe: Any, demandes: list[DemandeAnnotee], journal: IO[str] | None = None,
            prefixe: str = "") -> list[Resultat]:
    """Toutes les demandes, une par une, avec une ligne de journal par demande."""
    resultats = []
    for numero, demande in enumerate(demandes, start=1):
        resultat = evaluer_une(graphe, demande, f"{prefixe}{demande.id}")
        resultats.append(resultat)
        if journal is not None:
            print(f"[{numero}/{len(demandes)}] {ligne_de_journal(resultat)}", file=journal, flush=True)
    return resultats


def enregistrer(resultats: list[Resultat], chemin: Path) -> None:
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "w", encoding="utf-8", newline="\n") as f:
        for r in resultats:
            f.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")


def charger(chemin: Path) -> list[Resultat]:
    return [Resultat(**json.loads(ligne)) for ligne in Path(chemin).read_text(encoding="utf-8").splitlines()
            if ligne.strip()]


# --------------------------------------------------------------- relecture
COLONNES_RELECTURE = ("id", "verdict", "commentaire", "attendu", "question", "reponse", "source", "brouillon")


def ecrire_modele_relecture(resultats: list[Resultat], chemin: Path) -> None:
    """Le fichier à remplir à la relecture : verdict proposé par le code
    quand il peut le donner, à confirmer ou corriger ; vide sinon."""
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f, delimiter=";")
        ecrivain.writerow(COLONNES_RELECTURE)
        for r in resultats:
            proposition = r.verdict_automatique if r.verdict_automatique != "a_relire" else ""
            ecrivain.writerow([r.id, proposition, "", r.attendu, r.question, r.reponse, r.source, r.brouillon])


def lire_relecture(chemin: Path) -> dict[str, tuple[str, str]]:
    """id → (verdict, commentaire)."""
    with open(chemin, encoding="utf-8", newline="") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    relecture = {}
    for ligne in lignes:
        verdict = (ligne.get("verdict") or "").strip()
        if verdict not in VERDICTS:
            raise ValueError(f"{chemin} : verdict « {verdict} » pour {ligne.get('id')}, attendu {', '.join(VERDICTS)}")
        relecture[ligne["id"]] = (verdict, ligne.get("commentaire") or "")
    return relecture


# ------------------------------------------------------------------- bilan
def _part(n: int, total: int) -> str:
    return f"{n}/{total} ({100 * n / total:.0f} %)" if total else "0/0"


def bilan(resultats: list[Resultat], relecture: dict[str, tuple[str, str]] | None = None) -> dict[str, Any]:
    """Les chiffres publiés, par étape puis pour la demande entière."""
    n = len(resultats)
    donnees = sum(r.donnees for r in resultats)
    urgentes = [r for r in resultats if r.urgent_attendu]
    ordinaires = [r for r in resultats if not r.urgent_attendu]
    avec_fiche = [r for r in resultats if r.fiches_attendues]
    donnees_rep = [r for r in resultats if r.reponse_donnee]
    durees = sorted(r.duree for r in resultats)
    b: dict[str, Any] = {
        "demandes": n,
        "pseudonymisation": {
            "demandes_sans_fuite": _part(sum(r.pseudonymisation_juste for r in resultats), n),
            "donnees_visibles_entieres": _part(sum(len(r.visibles_entieres) for r in resultats), donnees),
            "donnees_visibles_en_partie": _part(sum(len(r.visibles_partielles) for r in resultats), donnees),
        },
        "tri": {
            "service_juste": _part(sum(r.service_juste for r in resultats), n),
            "urgences_reperees": _part(sum(r.urgent for r in urgentes), len(urgentes)),
            "fausses_alertes": _part(sum(r.urgent for r in ordinaires), len(ordinaires)),
        },
        "recherche": {
            "question_extraite_si_fiche_attendue": _part(sum(bool(r.question) for r in avec_fiche), len(avec_fiche)),
            "fiche_attendue_parmi_les_passages_lus": _part(sum(bool(r.fiche_trouvee) for r in avec_fiche),
                                                           len(avec_fiche)),
        },
        "reponse": {
            "donnee_si_fiche_attendue": _part(sum(r.reponse_donnee for r in avec_fiche), len(avec_fiche)),
            "donnee_sans_fiche_attendue": _part(sum(r.reponse_donnee for r in resultats if not r.fiches_attendues),
                                                n - len(avec_fiche)),
            "source_parmi_les_fiches_attendues": _part(sum(r.source in r.fiches_attendues for r in donnees_rep),
                                                       len(donnees_rep)),
        },
        "temps": {
            "moyen_s": round(sum(durees) / n, 1) if n else 0,
            "median_s": round(durees[n // 2], 1) if n else 0,
            "max_s": round(durees[-1], 1) if n else 0,
            "total_min": round(sum(durees) / 60, 1),
        },
    }
    if relecture is not None:
        manquantes = [r.id for r in resultats if r.id not in relecture]
        if manquantes:
            raise ValueError(f"relecture incomplète : {', '.join(manquantes)}")
        verdicts = {r.id: relecture[r.id][0] for r in resultats}
        b["brouillon_relu"] = {v: _part(sum(x == v for x in verdicts.values()), n) for v in VERDICTS}
        entierement = [r for r in resultats if r.pseudonymisation_juste and r.service_juste and r.urgence_juste
                       and r.fiche_trouvee is not False and verdicts[r.id] == "juste"]
        correction = [r for r in resultats if not r.service_juste or not r.urgence_juste
                      or verdicts[r.id] != "juste"]
        faux_non_signales = [r for r in resultats if verdicts[r.id] == "faux" and r.reponse_donnee
                             and not r.avertissement]
        b["demande_entiere"] = {
            "entierement_juste": _part(len(entierement), n),
            "correction_humaine": _part(len(correction), n),
            "dont_brouillon_faux": _part(sum(verdicts[r.id] == "faux" for r in resultats), n),
            "dont_brouillon_faux_sans_avertissement": _part(len(faux_non_signales), n),
        }
    return b


#: Libellés affichés (les clés du bilan restent sans accents, pour le JSON).
LIBELLES = {
    "reponse": "réponse",
    "donnees_visibles_entieres": "données encore visibles en entier",
    "donnees_visibles_en_partie": "données visibles en partie",
    "urgences_reperees": "urgences repérées",
    "question_extraite_si_fiche_attendue": "question comprise, quand une fiche répond",
    "fiche_attendue_parmi_les_passages_lus": "fiche attendue parmi les passages lus",
    "donnee_si_fiche_attendue": "donnée, quand une fiche répond",
    "donnee_sans_fiche_attendue": "donnée, quand aucune fiche ne répond",
    "source_parmi_les_fiches_attendues": "source parmi les fiches attendues",
    "moyen_s": "moyen (s)", "median_s": "médian (s)", "max_s": "maximum (s)", "total_min": "total (min)",
    "brouillon_relu": "brouillon relu",
    "a_completer": "à compléter",
    "demande_entiere": "demande entière",
    "entierement_juste": "entièrement juste",
    "correction_humaine": "à corriger par l'agent",
    "dont_brouillon_faux": "dont brouillon faux",
    "dont_brouillon_faux_sans_avertissement": "dont brouillon faux sans avertissement",
}


def _libelle(cle: str) -> str:
    return LIBELLES.get(cle, cle.replace("_", " "))


def afficher_bilan(b: dict[str, Any], sortie: IO[str] | None = None) -> None:
    sortie = sortie or sys.stdout
    for etape, valeurs in b.items():
        if isinstance(valeurs, dict):
            print(f"\n{_libelle(etape)}", file=sortie)
            for cle, valeur in valeurs.items():
                print(f"  {_libelle(cle)} : {valeur}", file=sortie)
        else:
            print(f"{_libelle(etape)} : {valeurs}", file=sortie)
