from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from guichet import chaine, redaction

DEMANDE = ("Bonjour, je suis Josiane Ferrand (06 12 34 56 78). "
           "Où faire la demande de carte d'identité en mairie ?")


@pytest.fixture
def graphe(outils):
    return chaine.construire(outils, InMemorySaver())


def test_la_chaine_s_arrete_a_la_validation(graphe):
    valeur = chaine.soumettre(graphe, "d1", DEMANDE)
    assert valeur["service"] == "ETAT_CIVIL" and not valeur["urgent"]
    assert valeur["question"].startswith("Où faire la demande")
    assert "La demande de carte d'identité se fait en mairie" in valeur["brouillon"]
    assert "fiche « Carte d'identité d'un majeur »" in valeur["brouillon"]
    assert valeur["texte"] == DEMANDE
    etat = graphe.get_state(chaine.config("d1"))
    assert etat.next == ("valider",)
    # Les modèles n'ont lu que le texte pseudonymisé.
    assert "Josiane Ferrand" not in etat.values["pseudonymise"]
    assert set(etat.values["durees"]) == {"pseudonymiser", "trier", "question", "repondre", "rediger"}


def test_accepter_envoie_le_brouillon(graphe, outils):
    chaine.soumettre(graphe, "d2", DEMANDE)
    etat = chaine.decider(graphe, "d2", {"action": "accepter"})
    envoi = etat["envoi"]
    assert envoi["service"] == "ETAT_CIVIL"
    assert (outils.reglages.envois / "d2.txt").read_text(encoding="utf-8") == envoi["texte"]
    assert "Madame, Monsieur" in envoi["texte"]


def test_corriger_envoie_le_texte_de_l_agent(graphe, outils):
    chaine.soumettre(graphe, "d3", DEMANDE)
    etat = chaine.decider(graphe, "d3", {"action": "corriger", "texte": "Texte de l'agent.", "service": "SOCIAL"})
    assert etat["envoi"]["texte"] == "Texte de l'agent." and etat["envoi"]["service"] == "SOCIAL"


def test_rejeter_renvoie_a_la_main(graphe, outils):
    chaine.soumettre(graphe, "d4", DEMANDE)
    etat = chaine.decider(graphe, "d4", {"action": "rejeter"})
    assert etat["envoi"]["a_la_main"]
    assert not (outils.reglages.envois / "d4.txt").exists()


def test_decision_invalide(graphe):
    chaine.soumettre(graphe, "d5", DEMANDE)
    with pytest.raises(ValueError, match="décision attendue"):
        chaine.decider(graphe, "d5", {"action": "envoyer"})
    with pytest.raises(ValueError, match="texte"):
        chaine.decider(graphe, "d5", {"action": "corriger", "texte": " "})


def test_decider_sans_demande_en_attente(graphe):
    with pytest.raises(ValueError, match="aucune demande en attente"):
        chaine.decider(graphe, "inconnue", {"action": "accepter"})


def test_urgence_passe_par_l_alerte(graphe):
    valeur = chaine.soumettre(graphe, "u1", "Danger : un lampadaire penche au-dessus de l'école.")
    assert valeur["urgent"] and valeur["service"] == "VOIRIE"
    assert any("urgent" in a for a in valeur["alertes"])
    etat = graphe.get_state(chaine.config("u1")).values
    assert etat["alerte"].startswith("URGENT")
    # Un signalement sans question : pas de recherche dans les fiches.
    assert etat["question"] == "" and "repondre" not in etat["durees"]
    assert "Le service vous répondra" in valeur["brouillon"]


def test_hors_competence(graphe):
    valeur = chaine.soumettre(graphe, "a1", "Pourquoi mon impôt sur le revenu a-t-il augmenté ?")
    assert valeur["service"] == "AUTRE"
    assert "ne relève pas des compétences de la commune" in valeur["brouillon"]


def test_reponse_ecartee_signalee_a_l_agent(graphe, outils):
    outils.modeles.couverture = "non"
    valeur = chaine.soumettre(graphe, "e1", DEMANDE)
    assert any("écartée" in a for a in valeur["alertes"])
    assert "Le service vous répondra" in valeur["brouillon"]


def test_en_attente(outils):
    saver = InMemorySaver()
    graphe = chaine.construire(outils, saver)
    chaine.soumettre(graphe, "x1", DEMANDE)
    chaine.soumettre(graphe, "x2", DEMANDE)
    chaine.decider(graphe, "x1", {"action": "accepter"})
    assert [v["id"] for v in chaine.en_attente(graphe, saver)] == ["x2"]


def test_validation_reprise_dans_un_autre_processus(outils, tmp_path):
    """L'état est dans SQLite : un second graphe, comme une seconde commande, reprend la demande."""
    base = tmp_path / "base.sqlite"
    with closing(sqlite3.connect(base, check_same_thread=False)) as connexion:
        chaine.soumettre(chaine.construire(outils, SqliteSaver(connexion)), "p1", DEMANDE)
    with closing(sqlite3.connect(base, check_same_thread=False)) as connexion:
        etat = chaine.decider(chaine.construire(outils, SqliteSaver(connexion)), "p1", {"action": "accepter"})
    assert etat["envoi"]["fichier"].endswith("p1.txt")


def test_chaine_sans_validation_demandee(outils, monkeypatch):
    graphe = chaine.construire(outils, InMemorySaver())
    monkeypatch.setattr(graphe, "invoke", lambda *a, **k: {})
    with pytest.raises(RuntimeError, match="sans demander de validation"):
        chaine.soumettre(graphe, "z", DEMANDE)


def test_question_illisible_compte_comme_vide(outils):
    outils.modeles.question_illisible = True
    assert redaction.extraire_question("Une question ?", outils.modeles) == ("", False)


def test_question_sans_mise_en_forme_et_autres_questions(outils):
    # Le faux modèle renvoie la première question en gras : le gras est retiré.
    question, autres = redaction.extraire_question("Où voter ? Et quand ?", outils.modeles)
    assert (question, autres) == ("Où voter ?", True)
    tri = {"service": "ETAT_CIVIL", "urgent": False, "extrait": "voter", "libelle": "État civil"}
    assert any("autres questions" in a for a in redaction.alertes(tri, question, None, autres))
    assert not any("autres questions" in a for a in redaction.alertes(tri, question, None, False))


def test_alertes_du_brouillon():
    tri = {"service": "ETAT_CIVIL", "libelle": "État civil", "urgent": False, "extrait": ""}
    refus = {"reponse": "", "refus": True}
    assert any("passage de la demande" in a for a in redaction.alertes(tri, "q ?", refus))
    assert any("Aucune fiche" in a for a in redaction.alertes(tri, "q ?", refus))
    signalee = {"reponse": "r", "avertissement": "valeur calculée"}
    assert "valeur calculée" in redaction.alertes(tri, "q ?", signalee)
