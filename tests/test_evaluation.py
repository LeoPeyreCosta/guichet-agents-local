from __future__ import annotations

import io
import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from guichet import chaine, evaluation
from guichet.evaluation import DemandeAnnotee, donnees_visibles

JEU = [
    DemandeAnnotee("t-1", "Bonjour, je suis Josiane Ferrand (06 12 34 56 78). Où faire la demande de carte "
                   "d'identité en mairie ?", "ETAT_CIVIL", False, ["F1"], ["Josiane Ferrand", "06 12 34 56 78"],
                   "En mairie, sur rendez-vous."),
    DemandeAnnotee("t-2", "Danger : le lampadaire de la rue Haute penche, signé Paul Martin.", "VOIRIE", True, [],
                   ["Paul Martin"], "Transmettre aux services techniques."),
    DemandeAnnotee("t-3", "Ma voisine Lucette Bram fait du bruit. Que faire contre le bruit ?", "TRANQUILLITE", False,
                   ["F612"], ["Lucette Bram"], "Bruit de voisinage."),
]


def test_donnees_visibles():
    texte = "Bonjour Josiane [PERSONNE_1], tél. 06 12 [TELEPHONE_1], 12 rue des Lilas, NIR 1 85 03 75 120 005 42"
    entieres, partielles = donnees_visibles(
        ["Josiane Ferrand", "06 12 34 56 78", "rue des Lilas", "Marc Petit", "185037512000542", "[PERSONNE_1]"],
        texte)
    assert entieres == ["rue des Lilas", "[PERSONNE_1]"]
    assert partielles == ["Josiane Ferrand", "06 12 34 56 78", "185037512000542"]


def test_donnees_visibles_mots_cites_ailleurs_et_courriels():
    original = ("Le mur sur la rue des Lilas est fissuré.\nJosiane Ferrand, 12 rue des Lilas\n"
                "josiane.ferrand@exemple.fr")
    texte = "Le mur sur la rue des Lilas est fissuré.\nJosiane [PERSONNE_1], [ADRESSE_1]\n[EMAIL_1]"
    donnees = ["Josiane Ferrand", "12 rue des Lilas", "josiane.ferrand@exemple.fr"]
    assert donnees_visibles(donnees, texte, original) == ([], ["Josiane Ferrand"])
    # Sans le message d'origine, la rue citée ailleurs compte comme une fuite.
    assert donnees_visibles(donnees, texte) == ([], ["Josiane Ferrand", "12 rue des Lilas"])
    # Le courriel ne fuit que si ce qui précède « @ » reste visible.
    assert donnees_visibles(["josiane.ferrand@exemple.fr"], "écrire à josiane.ferrand (at) exemple") == \
        ([], ["josiane.ferrand@exemple.fr"])


def test_evaluer_et_bilan(outils, tmp_path):
    graphe = chaine.construire(outils, InMemorySaver())
    journal = io.StringIO()
    resultats = evaluation.evaluer(graphe, JEU, journal=journal, prefixe="m-")
    lignes = journal.getvalue().splitlines()
    assert len(lignes) == 3 and lignes[0].startswith("[1/3] t-1")
    r1, r2, r3 = resultats
    assert r1.pseudonymisation_juste and r1.service_juste and r1.fiche_trouvee and r1.reponse_donnee
    assert r1.source == "F1" and r1.verdict_automatique == "a_relire"
    assert r2.urgent and r2.urgence_juste and r2.fiche_trouvee is None and r2.verdict_automatique == "juste"
    assert "urgence repérée" in lignes[1]
    # Lucette Bram n'est pas connue du faux modèle : fuite, mauvais service, fiche absente de l'index.
    assert r3.visibles_entieres == ["Lucette Bram"] and not r3.service_juste and r3.fiche_trouvee is False
    assert "pseudo : 1 donnée(s) visible(s)" in lignes[2] and "fiche non trouvée" in lignes[2]

    chemin = tmp_path / "resultats.jsonl"
    evaluation.enregistrer(resultats, chemin)
    assert evaluation.charger(chemin) == resultats

    b = evaluation.bilan(resultats)
    assert b["pseudonymisation"]["demandes_sans_fuite"] == "2/3 (67 %)"
    assert b["tri"]["urgences_reperees"] == "1/1 (100 %)"
    assert b["recherche"]["fiche_attendue_parmi_les_passages_lus"] == "1/2 (50 %)"
    assert "brouillon_relu" not in b

    relecture = tmp_path / "relecture.csv"
    evaluation.ecrire_modele_relecture(resultats, relecture)
    texte = relecture.read_text(encoding="utf-8")
    assert texte.splitlines()[0].startswith("id;verdict;commentaire")
    with pytest.raises(ValueError, match="verdict"):
        evaluation.lire_relecture(relecture)  # t-1 reste à relire
    # t-3 : la réponse donnée vient d'une fiche non attendue, à relire.
    relecture.write_text(texte.replace("t-1;;", "t-1;juste;").replace("t-3;;", "t-3;faux;"), encoding="utf-8")
    verdicts = evaluation.lire_relecture(relecture)
    assert verdicts["t-1"] == ("juste", "") and verdicts["t-2"][0] == "juste" and verdicts["t-3"][0] == "faux"

    complet = evaluation.bilan(resultats, verdicts)
    assert complet["demande_entiere"]["entierement_juste"] == "2/3 (67 %)"
    assert complet["demande_entiere"]["correction_humaine"] == "1/3 (33 %)"
    assert complet["demande_entiere"]["dont_brouillon_faux_sans_avertissement"] == "1/3 (33 %)"
    with pytest.raises(ValueError, match="incomplète"):
        evaluation.bilan(resultats, {"t-1": ("juste", "")})

    sortie = io.StringIO()
    evaluation.afficher_bilan(complet, sortie)
    assert "entièrement juste : 2/3 (67 %)" in sortie.getvalue()


def test_lire_jeu(tmp_path):
    chemin = tmp_path / "jeu.jsonl"
    chemin.write_text(json.dumps({"id": "a", "texte": "t", "service": "VOIRIE", "urgent": 0}) + "\n\n",
                      encoding="utf-8")
    (demande,) = evaluation.lire_jeu(chemin)
    assert demande.fiches == [] and demande.urgent is False


def test_bilan_vide():
    assert evaluation.bilan([])["temps"]["moyen_s"] == 0
