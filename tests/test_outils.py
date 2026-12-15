from __future__ import annotations

import pytest
from conftest import EXEMPLES, FauxEmbeddings, FauxTri

from guichet.config import Reglages
from guichet.outils import Outils, Trieur, en_dict, pseudonymiser, reidentifier

DEMANDE = ("Bonjour, je suis Josiane Ferrand, 12 rue des Lilas, joignable au 06 12 34 56 78 ou "
           "josiane.ferrand@example.fr. Comment refaire ma carte d'identité ?")


def test_pseudonymiser_masque_noms_et_coordonnees(outils):
    p = outils.pseudonymiser(DEMANDE)
    for donnee in ("Josiane Ferrand", "12 rue des Lilas", "06 12 34 56 78", "josiane.ferrand@example.fr"):
        assert donnee not in p.texte
    assert "[PERSONNE_1]" in p.texte and "carte d'identité" in p.texte
    assert p.masquees["PERSONNE"] == 1 and p.masquees["TELEPHONE"] == 1
    assert reidentifier(p.texte, p.table) == DEMANDE


def test_pseudonymiser_sans_modele_ne_masque_pas_les_noms():
    p = pseudonymiser(DEMANDE, None)
    assert "Josiane Ferrand" in p.texte
    assert "06 12 34 56 78" not in p.texte


def test_dates_et_lieux_restent_visibles(outils):
    texte = "Paul Martin part le 12 mars 2027 à Montpellier : faut-il un passeport ?"
    p = outils.pseudonymiser(texte)
    assert "12 mars 2027" in p.texte and "Montpellier" in p.texte
    assert "Paul Martin" not in p.texte


def test_reidentifier_laisse_une_etiquette_inconnue():
    assert reidentifier("Bonjour [PERSONNE_2]", {"[PERSONNE_1]": ["Paul"]}) == "Bonjour [PERSONNE_2]"


def test_trieur_avec_exemples_et_cache_des_vecteurs():
    client, embeddings = FauxTri(), FauxEmbeddings()
    trieur = Trieur(client, EXEMPLES, embeddings)
    tri = trieur.trier("Je dois refaire ma carte d'identité, comment faire ?")
    assert (tri.service, tri.libelle, tri.urgent) == ("ETAT_CIVIL", "État civil et citoyenneté", False)
    assert tri.extrait.startswith("Je dois refaire")
    assert "ex-1" in tri.detail
    assert "refaire ma carte d'identité" in client.exemples_vus[-1]
    trieur.trier("Les encombrants passent quand ?")
    # Les trois exemples ne sont vectorisés qu'une fois.
    vectorises = [t for appel in embeddings.appels for t in appel]
    assert sum(t == EXEMPLES[0].texte for t in vectorises) == 1


def test_trieur_exclut_la_demande_de_ses_propres_exemples():
    trieur = Trieur(FauxTri(), EXEMPLES, FauxEmbeddings())
    tri = trieur.trier(EXEMPLES[0].texte, "ex-1")
    assert "ex-1" not in tri.detail


def test_trieur_calcule_les_delais():
    """Une échéance dans les deux jours rend la demande urgente, même si le
    modèle ne l'a pas vu ; une échéance lointaine n'y change rien."""
    trieur = Trieur(FauxTri(), EXEMPLES, FauxEmbeddings())
    proche = trieur.trier("Je dois refaire ma carte d'identité, le dossier est à rendre demain au plus tard.")
    assert proche.service == "ETAT_CIVIL" and proche.urgent
    assert "ex-1" in proche.detail and "échéance écrite" in proche.detail
    assert not trieur.trier("Je dois refaire ma carte d'identité, le dossier est à rendre dans deux mois.").urgent


def test_chercher_rend_des_sources_citables(outils):
    sources = outils.chercher("Où demander une carte d'identité ?", 2)
    assert len(sources) == 2
    premiere = sources[0]
    assert premiere.fiche == "F1" and premiere.titre == "Carte d'identité d'un majeur"
    assert premiere.adresse.endswith("/vosdroits/F1")
    assert premiere.section.startswith("Carte d'identité d'un majeur")


def test_repondre_avec_source(outils):
    r = outils.repondre("Où faire la demande de carte d'identité en mairie ?")
    assert r.reponse.startswith("La demande de carte d'identité se fait en mairie")
    assert r.source is not None and r.source.fiche == "F1"
    assert r.citation and not r.ecartee and not r.refus
    assert "Où faire la demande" in r.source.section


def test_repondre_refus(outils):
    outils.modeles.refuser = True
    r = outils.repondre("Quel est le prix d'une piscine ?")
    assert r.refus and not r.reponse and r.passages


def test_repondre_ecartee_par_le_juge(outils):
    outils.modeles.couverture = "non"
    r = outils.repondre("Où faire la demande de carte d'identité ?")
    assert not r.reponse and "ne dit pas" in r.ecartee
    assert r.brute.startswith("La demande de carte")


def test_repondre_ecartee_sans_appui(outils):
    outils.modeles.citation_fausse = True
    r = outils.repondre("Où faire la demande de carte d'identité ?")
    assert not r.reponse and r.source is None and "aucune phrase" in r.ecartee


def test_en_dict_est_serialisable(outils):
    d = en_dict(outils.repondre("Où faire la demande de carte d'identité ?"))
    assert d["source"]["fiche"] == "F1" and isinstance(d["passages"], list)


def test_index_absent(tmp_path):
    r = Reglages()
    r.index = tmp_path / "absent.json"
    with pytest.raises(FileNotFoundError, match="guichet indexer"):
        _ = Outils(r).index


def test_trieur_lit_les_exemples_des_reglages(reglages):
    boite = Outils(reglages, client_tri=FauxTri(), embeddings_tri=FauxEmbeddings())
    assert boite.trier("Le lampadaire est éteint").service == "VOIRIE"
