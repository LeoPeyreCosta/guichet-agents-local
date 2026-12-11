from __future__ import annotations

import zipfile

import pytest

from guichet.fiches import convertir, ecrire, extraire, lire_selection

XML = """<?xml version="1.0" encoding="UTF-8"?>
<Publication ID="F1234" spUrl="https://www.service-public.gouv.fr/particuliers/vosdroits/F1234"
  xmlns:dc="http://purl.org/dc/elements/1.1/">
  <dc:title>Carte d'identité d'un mineur</dc:title>
  <dc:description>Comment faire la carte   d'identité d'un enfant.</dc:description>
  <dc:date>modified 2026-11-20</dc:date>
  <DossierPere ID="N358"><Titre>Carte d'identité</Titre></DossierPere>
  <FilDAriane><Niveau>Accueil</Niveau></FilDAriane>
  <Introduction><Texte><Paragraphe>La demande se fait en mairie.</Paragraphe></Texte></Introduction>
  <ListeSituations>
    <Situation><Titre>En France</Titre>
      <Texte>
        <Chapitre><Titre>Pièces à fournir</Titre>
          <Paragraphe>Il faut :</Paragraphe>
          <Liste><Item><Paragraphe>une photo</Paragraphe></Item><Item><Paragraphe>un justificatif</Paragraphe></Item></Liste>
          <BlocCas><Cas><Titre>Perte</Titre><Paragraphe>Un timbre fiscal de 25 €.</Paragraphe></Cas></BlocCas>
          <ANoter><Titre>À noter</Titre><Paragraphe>Prendre rendez-vous.</Paragraphe></ANoter>
          <Tableau><Titre>Délais</Titre>
            <Rangée><Cellule>Cas</Cellule><Cellule>Délai</Cellule></Rangée>
            <Rangée><Cellule>Normal</Cellule></Rangée>
          </Tableau>
          <Rangée/>
          <MotInconnu>Texte d'une balise inconnue.</MotInconnu>
        </Chapitre>
      </Texte>
    </Situation>
  </ListeSituations>
  <VoirAussi><Titre>Liens</Titre></VoirAussi>
</Publication>"""


def test_convertir():
    fiche = convertir(XML.encode("utf-8"))
    assert (fiche.identifiant, fiche.dossier, fiche.date) == ("F1234", "N358", "2026-11-20")
    assert fiche.nom_de_fichier == "F1234-carte-d-identite-d-un-mineur.md"
    assert fiche.adresse == "https://www.service-public.gouv.fr/particuliers/vosdroits/F1234"
    texte = fiche.texte
    assert texte.startswith("# Carte d'identité d'un mineur\n\nComment faire la carte d'identité d'un enfant.")
    assert "La demande se fait en mairie." in texte
    assert "## En France" in texte and "### Pièces à fournir" in texte and "#### Cas : Perte" in texte
    assert "- une photo\n- un justificatif" in texte
    assert "**À noter** : Prendre rendez-vous." in texte
    assert "| Cas | Délai |\n|---|---|\n| Normal |  |" in texte
    assert "Texte d'une balise inconnue." in texte
    assert "Accueil" not in texte and "Liens" not in texte
    assert texte.rstrip().endswith("mise à jour du 2026-11-20.")


def test_lire_selection(tmp_path):
    chemin = tmp_path / "selection.txt"
    chemin.write_text("# commentaire\nN358   # cartes\n\nF2191\n", encoding="utf-8")
    assert lire_selection(chemin) == ({"N358"}, {"F2191"})
    chemin.write_text("X12\n", encoding="utf-8")
    with pytest.raises(ValueError, match="X12"):
        lire_selection(chemin)


def test_extraire_et_ecrire(tmp_path):
    archive = tmp_path / "vosdroits.zip"
    autre = XML.replace('ID="F1234"', 'ID="F99"').replace('DossierPere ID="N358"', 'DossierPere ID="N1"')
    seule = XML.replace('ID="F1234"', 'ID="F7"').replace('DossierPere ID="N358"', 'DossierPere ID="N2"')
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("F1234.xml", XML)
        zf.writestr("F99.xml", autre)
        zf.writestr("F7.xml", seule)
        zf.writestr("N358.xml", "<Publication/>")
    fiches = extraire(archive, {"N358"}, {"F7"})
    assert [f.identifiant for f in fiches] == ["F7", "F1234"]
    sortie = tmp_path / "documents"
    sortie.mkdir()
    (sortie / "F5-ancienne.md").write_text("ancienne", encoding="utf-8")
    ecrire(fiches, sortie)
    assert sorted(p.name for p in sortie.iterdir()) == ["F1234-carte-d-identite-d-un-mineur.md",
                                                         "F7-carte-d-identite-d-un-mineur.md"]
