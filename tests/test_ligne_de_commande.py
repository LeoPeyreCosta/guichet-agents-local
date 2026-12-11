from __future__ import annotations

import json
import zipfile

import pytest
from test_fiches import XML

from guichet import __main__ as cli


@pytest.fixture
def faux_outils(outils, monkeypatch):
    monkeypatch.setattr(cli, "_outils", lambda: outils)
    return outils


def test_fiches(tmp_path, capsys):
    archive = tmp_path / "vosdroits.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("F1234.xml", XML)
    selection = tmp_path / "selection.txt"
    selection.write_text("N358\nF404\n", encoding="utf-8")
    cli.main(["fiches", str(archive), "--selection", str(selection), "--sortie", str(tmp_path / "docs")])
    sortie = capsys.readouterr().out
    assert "1 fiches" in sortie and "introuvables dans l'archive : F404" in sortie
    assert (tmp_path / "docs" / "F1234-carte-d-identite-d-un-mineur.md").exists()


def test_indexer(faux_outils, capsys):
    cli.main(["indexer"])
    assert "3 fiches, 3 passages ; recalculées : 0, reprises : 3" in capsys.readouterr().out


def test_traiter_puis_valider(faux_outils, tmp_path, capsys):
    demande = tmp_path / "demande-7.txt"
    demande.write_text("Josiane Ferrand : où faire la demande de carte d'identité en mairie ?", encoding="utf-8")
    cli.main(["traiter", str(demande)])
    ecran = capsys.readouterr().out
    assert "=== Demande demande-7 ===" in ecran and "Service proposé : État civil et citoyenneté" in ecran
    assert "Phrase de la fiche qui appuie la réponse (F1" in ecran
    assert "guichet valider demande-7" in ecran

    cli.main(["traiter", "--texte", "Danger : le lampadaire penche.", "--id", "u-1"])
    ecran = capsys.readouterr().out
    assert "!!! URGENT !!!" in ecran

    cli.main(["a-valider"])
    lignes = capsys.readouterr().out.splitlines()
    assert lignes[0].startswith("URGENT u-1") and "demande-7" in lignes[1]

    correction = tmp_path / "correction.txt"
    correction.write_text("Réponse de l'agent.", encoding="utf-8")
    cli.main(["valider", "demande-7", "--corriger", str(correction), "--service", "ETAT_CIVIL"])
    assert "envoi simulé" in capsys.readouterr().out
    assert (faux_outils.reglages.envois / "demande-7.txt").read_text(encoding="utf-8") == "Réponse de l'agent."

    cli.main(["valider", "u-1", "--rejeter"])
    assert "à traiter à la main" in capsys.readouterr().out
    cli.main(["a-valider"])
    assert "Aucune demande" in capsys.readouterr().out


def test_traiter_refus_montre_les_passages(faux_outils, capsys):
    faux_outils.modeles.refuser = True
    cli.main(["traiter", "--texte", "Combien coûte la piscine municipale ?", "--id", "r-1"])
    ecran = capsys.readouterr().out
    assert "Passages lus (aucune réponse gardée)" in ecran and "Aucune fiche lue" in ecran


def test_traiter_sans_demande():
    with pytest.raises(SystemExit):
        cli.main(["traiter"])


def test_evaluer_et_bilan(faux_outils, tmp_path, capsys):
    jeu = tmp_path / "jeu.jsonl"
    jeu.write_text(json.dumps({"id": "j-1", "texte": "Où faire la demande de carte d'identité en mairie ?",
                               "service": "ETAT_CIVIL", "urgent": False, "fiches": ["F1"],
                               "donnees_personnelles": []}, ensure_ascii=False), encoding="utf-8")
    resultats, relecture = tmp_path / "r.jsonl", tmp_path / "relecture.csv"
    journal = tmp_path / "journal" / "dev.log"
    cli.main(["evaluer", str(jeu), "--sortie", str(resultats), "--relecture", str(relecture),
              "--exemples", str(faux_outils.reglages.exemples), "--journal", str(journal)])
    capture = capsys.readouterr()
    assert "[1/1] j-1" in capture.err and "service juste : 1/1 (100 %)" in capture.out
    copie = journal.read_text(encoding="utf-8")
    assert "[1/1] j-1" in copie and "service juste : 1/1 (100 %)" in copie
    relecture.write_text(relecture.read_text(encoding="utf-8").replace("j-1;;", "j-1;juste;"), encoding="utf-8")
    cli.main(["bilan", str(resultats), "--relecture", str(relecture), "--json"])
    b = json.loads(capsys.readouterr().out)
    assert b["demande_entiere"]["entierement_juste"] == "1/1 (100 %)"
    cli.main(["bilan", str(resultats)])
    assert "pseudonymisation" in capsys.readouterr().out


def test_serveur_mcp(faux_outils, monkeypatch):
    lances = []
    monkeypatch.setattr("mcp.server.mcpserver.MCPServer.run", lambda self, transport: lances.append(transport))
    cli.main(["serveur-mcp"])
    assert lances == ["stdio"]


def test_api(faux_outils, monkeypatch, capsys):
    def arreter(self):
        raise KeyboardInterrupt

    monkeypatch.setattr("http.server.HTTPServer.serve_forever", arreter)
    cli.main(["api", "--port", "0"])
    assert "API de la chaîne sur http://127.0.0.1:" in capsys.readouterr().out
