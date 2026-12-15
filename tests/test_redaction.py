"""Le brouillon écrit par le code autour de la réponse vérifiée."""

from guichet.redaction import rediger

EDUCATION = {"service": "EDUCATION", "libelle": "Écoles, cantine et périscolaire"}
AUTRE = {"service": "AUTRE", "libelle": "Hors compétence de la commune"}
REPONSE = {"reponse": "Oui. La commune ne peut pas refuser l'inscription.",
           "source": {"titre": "Cantine scolaire", "adresse": "https://exemple.test/F24570"}}


def test_la_question_comprise_precede_la_reponse():
    question = "Un enfant peut-il être inscrit à la cantine si son parent est au chômage ?"
    brouillon = rediger(EDUCATION, REPONSE, question)
    assert brouillon.index(question) < brouillon.index("Oui. La commune")
    assert "fiche « Cantine scolaire »" in brouillon


def test_hors_competence_sans_question_comprise():
    """Un remerciement n'est pas « hors compétence » ; une plainte sur un impôt l'est : dit sous condition."""
    brouillon = rediger(AUTRE, None)
    assert "Votre demande ne relève pas" not in brouillon
    assert "vous en remercions" in brouillon and "l'organisme à contacter" in brouillon
    assert "ne relève pas des compétences de la commune" in rediger(AUTRE, None, "Comment refaire ma carte Vitale ?")


def test_sans_reponse_le_service_repondra():
    brouillon = rediger(EDUCATION, {"reponse": ""}, "Quel est le tarif de la cantine ?")
    assert "Le service vous répondra" in brouillon and "Vous souhaitez savoir" not in brouillon
