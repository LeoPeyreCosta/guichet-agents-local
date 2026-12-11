"""Ligne de commande : ``guichet <commande>`` (``guichet --help``)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import IO, Any

from . import chaine, evaluation, fiches
from .config import RACINE, Reglages
from .outils import Outils


def _utf8() -> None:
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8")


def _court(chemin: Path) -> str:
    """Le chemin relatif au dépôt quand il y est (rien de la machine dans les journaux publiés)."""
    try:
        return Path(chemin).resolve().relative_to(RACINE.resolve()).as_posix()
    except ValueError:
        return Path(chemin).name


class _Double:
    """Écrit le journal à l'écran et dans un fichier, ligne par ligne."""

    def __init__(self, ecran: IO[str], fichier: IO[str]) -> None:
        self.ecran, self.fichier = ecran, fichier

    def write(self, texte: str) -> int:
        self.ecran.write(texte)
        return self.fichier.write(texte)

    def flush(self) -> None:
        self.ecran.flush()
        self.fichier.flush()


def afficher_validation(valeur: dict) -> str:
    """Ce que voit l'agent qui valide."""
    lignes = [f"=== Demande {valeur['id']} ==="]
    if valeur["urgent"]:
        lignes.append("!!! URGENT !!!")
    lignes += ["", "Message reçu :", valeur["texte"], "",
               f"Service proposé : {valeur['libelle']} ({valeur['service']})"]
    if valeur["question"]:
        lignes.append(f"Question comprise : {valeur['question']}")
    reponse = valeur.get("reponse") or {}
    if reponse.get("citation"):
        source = reponse.get("source") or {}
        lignes += ["", f"Phrase de la fiche qui appuie la réponse ({source.get('fiche')}, {source.get('section')}) :",
                   f"  « {reponse['citation']} »"]
    if reponse.get("passages") and not reponse.get("reponse"):
        lignes += ["", "Passages lus (aucune réponse gardée) :"]
        lignes += [f"  - {p['fiche']} {p['section']} : {p['adresse']}" for p in reponse["passages"]]
    if valeur["alertes"]:
        lignes += ["", "À vérifier :"] + [f"  - {a}" for a in valeur["alertes"]]
    lignes += ["", "Brouillon :", "-" * 60, valeur["brouillon"], "-" * 60]
    return "\n".join(lignes)


class _Base:
    """Le graphe et son checkpointer SQLite, fermés en fin de commande."""

    def __init__(self, outils: Outils) -> None:
        from langgraph.checkpoint.sqlite import SqliteSaver

        self.connexion = sqlite3.connect(outils.reglages.base, check_same_thread=False)
        self.checkpointer = SqliteSaver(self.connexion)
        self.graphe = chaine.construire(outils, self.checkpointer)

    def __enter__(self) -> _Base:
        return self

    def __exit__(self, *_: Any) -> None:
        self.connexion.close()


def _outils() -> Outils:
    """Point d'entrée des tests : ils le remplacent par des outils à faux modèles."""
    return Outils(Reglages())


def commande_fiches(args: argparse.Namespace) -> None:
    dossiers, seules = fiches.lire_selection(args.selection)
    trouvees = fiches.extraire(args.archive, dossiers, seules)
    fiches.ecrire(trouvees, args.sortie)
    for fiche in trouvees:
        print(f"{fiche.identifiant:7} {fiche.date:10} {len(fiche.texte):7} car.  {fiche.titre}")
    print(f"{len(trouvees)} fiches, {sum(len(f.texte) for f in trouvees)} caractères")
    manquantes = seules - {f.identifiant for f in trouvees}
    if manquantes:
        print("Fiches introuvables dans l'archive :", ", ".join(sorted(manquantes)))


def commande_indexer(args: argparse.Namespace) -> None:
    outils = _outils()
    bilan = outils.indexer()
    print(f"{bilan.documents} fiches, {bilan.passages} passages ; recalculées : {len(bilan.recalcules)}, "
          f"reprises : {len(bilan.reutilises)}, retirées : {len(bilan.retires)} → {outils.reglages.index}")


def commande_traiter(args: argparse.Namespace) -> None:
    texte = args.texte if args.texte is not None else Path(args.fichier).read_text(encoding="utf-8")
    identifiant = args.id or (Path(args.fichier).stem if args.fichier else "demande")
    with _Base(_outils()) as base:
        valeur = chaine.soumettre(base.graphe, identifiant, texte)
    print(afficher_validation(valeur))
    print(f"\nEn attente de validation : guichet valider {identifiant} --accepter | --corriger FICHIER | --rejeter")


def commande_a_valider(args: argparse.Namespace) -> None:
    with _Base(_outils()) as base:
        attente = chaine.en_attente(base.graphe, base.checkpointer)
    if not attente:
        print("Aucune demande en attente de validation.")
    for valeur in sorted(attente, key=lambda v: (not v["urgent"], v["id"])):
        print(f"{'URGENT ' if valeur['urgent'] else '       '}{valeur['id']:12} {valeur['libelle']}")


def commande_valider(args: argparse.Namespace) -> None:
    decision: dict[str, Any] = {"action": "accepter" if args.accepter else "rejeter" if args.rejeter else "corriger"}
    if args.corriger:
        decision["texte"] = Path(args.corriger).read_text(encoding="utf-8")
    if args.service:
        decision["service"] = args.service
    with _Base(_outils()) as base:
        etat = chaine.decider(base.graphe, args.id, decision)
    envoi = etat["envoi"]
    if envoi.get("a_la_main"):
        print(f"{args.id} : brouillon rejeté, demande à traiter à la main.")
    else:
        print(f"{args.id} : réponse validée, envoi simulé → {envoi['fichier']}")


def commande_evaluer(args: argparse.Namespace) -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    outils = _outils()
    if args.exemples:
        outils.reglages.exemples = args.exemples
    graphe = chaine.construire(outils, InMemorySaver())
    demandes = evaluation.lire_jeu(args.jeu)[: args.limite or None]
    journal: Any = sys.stderr
    if args.journal:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        journal = _Double(sys.stderr, args.journal.open("w", encoding="utf-8"))
    print(f"{len(demandes)} demandes ({args.jeu}) ; pseudonymisation {outils.reglages.modele_pseudonymisation}, "
          f"tri {outils.reglages.modele_tri} + exemples {_court(outils.reglages.exemples)}, réponse "
          f"{outils.reglages.modele_reponse}, prudence {outils.reglages.prudence}", file=journal, flush=True)
    resultats = evaluation.evaluer(graphe, demandes, journal=journal)
    if isinstance(journal, _Double):
        evaluation.afficher_bilan(evaluation.bilan(resultats), journal.fichier)
        journal.fichier.close()
    evaluation.enregistrer(resultats, args.sortie)
    if args.relecture:
        evaluation.ecrire_modele_relecture(resultats, args.relecture)
    evaluation.afficher_bilan(evaluation.bilan(resultats))
    print(f"\nRésultats : {args.sortie}")


def commande_bilan(args: argparse.Namespace) -> None:
    resultats = evaluation.charger(args.resultats)
    relecture = evaluation.lire_relecture(args.relecture) if args.relecture else None
    b = evaluation.bilan(resultats, relecture)
    if args.json:
        print(json.dumps(b, ensure_ascii=False, indent=2))
    else:
        evaluation.afficher_bilan(b)


def commande_api(args: argparse.Namespace) -> None:
    from . import api

    with _Base(_outils()) as base:
        serveur = api.creer_serveur(base.graphe, base.checkpointer, args.port)
        print(f"API de la chaîne sur http://{api.HOTE}:{serveur.server_port} (Ctrl+C pour arrêter)", flush=True)
        try:
            serveur.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            serveur.server_close()


def commande_serveur_mcp(args: argparse.Namespace) -> None:
    from .serveur_mcp import creer_serveur

    creer_serveur(_outils()).run("stdio")


def analyseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="guichet", description="Traiter les demandes d'usagers d'une mairie, "
                                "100 % local : pseudonymisation, tri, réponse appuyée sur service-public.gouv.fr, "
                                "validation par un agent.")
    sous = p.add_subparsers(dest="commande", required=True)

    c = sous.add_parser("fiches", help="convertir les fiches choisies de l'archive de la DILA")
    c.add_argument("archive", type=Path, help="vosdroits-latest.zip")
    c.add_argument("--selection", type=Path, default=RACINE / "corpus/fiches/selection.txt")
    c.add_argument("--sortie", type=Path, default=RACINE / "corpus/fiches/documents")
    c.set_defaults(fonction=commande_fiches)

    c = sous.add_parser("indexer", help="indexer les fiches (embeddings bge-m3)")
    c.set_defaults(fonction=commande_indexer)

    c = sous.add_parser("traiter", help="passer une demande dans la chaîne, jusqu'à la validation")
    c.add_argument("fichier", nargs="?", help="fichier texte de la demande")
    c.add_argument("--texte", help="la demande elle-même, à la place d'un fichier")
    c.add_argument("--id", help="identifiant de la demande (par défaut, le nom du fichier)")
    c.set_defaults(fonction=commande_traiter)

    c = sous.add_parser("a-valider", help="lister les demandes en attente de validation")
    c.set_defaults(fonction=commande_a_valider)

    c = sous.add_parser("valider", help="accepter, corriger ou rejeter un brouillon")
    c.add_argument("id")
    choix = c.add_mutually_exclusive_group(required=True)
    choix.add_argument("--accepter", action="store_true")
    choix.add_argument("--corriger", metavar="FICHIER", help="texte corrigé de la réponse")
    choix.add_argument("--rejeter", action="store_true")
    c.add_argument("--service", help="service corrigé (code)")
    c.set_defaults(fonction=commande_valider)

    c = sous.add_parser("evaluer", help="mesurer la chaîne sur des demandes annotées")
    c.add_argument("jeu", type=Path)
    c.add_argument("--exemples", type=Path, help="demandes déjà triées pour le tri (par défaut : développement)")
    c.add_argument("--sortie", type=Path, default=Path("mesures/resultats.jsonl"))
    c.add_argument("--relecture", type=Path, help="écrire aussi le fichier de relecture à remplir")
    c.add_argument("--limite", type=int, help="seulement les N premières demandes")
    c.add_argument("--journal", type=Path, help="copier aussi le journal, ligne par ligne, dans ce fichier")
    c.set_defaults(fonction=commande_evaluer)

    c = sous.add_parser("bilan", help="chiffres d'une mesure, avec la relecture si elle est faite")
    c.add_argument("resultats", type=Path)
    c.add_argument("--relecture", type=Path)
    c.add_argument("--json", action="store_true")
    c.set_defaults(fonction=commande_bilan)

    c = sous.add_parser("api", help="lancer l'API HTTP locale (pour n8n), sur 127.0.0.1")
    c.add_argument("--port", type=int, default=8077)
    c.set_defaults(fonction=commande_api)

    c = sous.add_parser("serveur-mcp", help="lancer le serveur MCP (stdio)")
    c.set_defaults(fonction=commande_serveur_mcp)
    return p


def main(argv: list[str] | None = None) -> None:
    _utf8()
    args = analyseur().parse_args(argv)
    if args.commande == "traiter" and args.texte is None and not args.fichier:
        analyseur().error("traiter : donner un fichier ou --texte")
    args.fonction(args)


if __name__ == "__main__":
    main()
