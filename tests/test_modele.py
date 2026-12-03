"""Tests unitaires de la logique métier (sans serveur, sans réseau)."""

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modele import (
    DESCRIPTION_MAX,
    TITRE_MAX,
    StockageError,
    StockageJSON,
    ValidationError,
    compter,
    creer_tache,
    definir_terminee,
    est_date_valide,
    filtrer,
    lister,
    mettre_a_jour,
    normaliser,
    purger_terminees,
    rechercher,
    trier,
    valider_donnees,
)


class ValidationTests(unittest.TestCase):
    def test_titre_obligatoire(self):
        with self.assertRaises(ValidationError) as contexte:
            valider_donnees({"titre": "   "})
        self.assertIn("titre", contexte.exception.erreurs)

    def test_titre_trop_long(self):
        with self.assertRaises(ValidationError) as contexte:
            valider_donnees({"titre": "a" * (TITRE_MAX + 1)})
        self.assertIn("titre", contexte.exception.erreurs)

    def test_description_trop_longue(self):
        with self.assertRaises(ValidationError) as contexte:
            valider_donnees({"titre": "ok", "description": "a" * (DESCRIPTION_MAX + 1)})
        self.assertIn("description", contexte.exception.erreurs)

    def test_date_invalide_et_date_valide(self):
        self.assertFalse(est_date_valide("2026-02-30"))
        self.assertFalse(est_date_valide("30/11/2026"))
        self.assertTrue(est_date_valide("2026-12-15"))
        with self.assertRaises(ValidationError) as contexte:
            valider_donnees({"titre": "ok", "dateLimite": "2026-02-30"})
        self.assertIn("dateLimite", contexte.exception.erreurs)

    def test_nettoyage_des_champs(self):
        propres = valider_donnees({
            "titre": "  Rapport  ",
            "description": "  à faire ",
            "dateLimite": "  2026-12-15  ",
        })
        self.assertEqual(propres, {
            "titre": "Rapport",
            "description": "à faire",
            "dateLimite": "2026-12-15",
        })

    def test_corps_non_objet_refuse(self):
        with self.assertRaises(ValidationError) as contexte:
            valider_donnees(["titre"])
        self.assertIn("corps", contexte.exception.erreurs)


class CrudTests(unittest.TestCase):
    def test_creation_deterministe(self):
        instant = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)
        tache = creer_tache({"titre": "  Test  "}, instant)
        self.assertEqual(tache["titre"], "Test")
        self.assertEqual(tache["description"], "")
        self.assertEqual(tache["dateLimite"], "")
        self.assertFalse(tache["terminee"])
        self.assertEqual(tache["creeeLe"], "2026-11-30T14:00:00Z")
        self.assertTrue(tache["id"])

    def test_modification_preserve_identite_et_statut(self):
        tache = creer_tache({"titre": "Avant"})
        modifiee = mettre_a_jour(tache, {"titre": "Après", "description": "détail"})
        self.assertEqual(modifiee["id"], tache["id"])
        self.assertEqual(modifiee["creeeLe"], tache["creeeLe"])
        self.assertFalse(modifiee["terminee"])
        self.assertEqual(modifiee["titre"], "Après")

    def test_bascule_et_valeur_explicite(self):
        tache = creer_tache({"titre": "Test"})
        self.assertTrue(definir_terminee(tache)["terminee"])
        self.assertFalse(definir_terminee({**tache, "terminee": True}, False)["terminee"])
        with self.assertRaises(ValidationError):
            definir_terminee(tache, "oui")

    def test_filtres_et_compteurs(self):
        taches = [
            {**creer_tache({"titre": "A"}), "terminee": False},
            {**creer_tache({"titre": "B"}), "terminee": True},
        ]
        self.assertEqual([t["titre"] for t in filtrer(taches, "aFaire")], ["A"])
        self.assertEqual([t["titre"] for t in filtrer(taches, "terminees")], ["B"])
        self.assertEqual(len(filtrer(taches, "toutes")), 2)
        self.assertEqual(compter(taches), {"toutes": 2, "aFaire": 1, "terminees": 1})
        self.assertEqual(len(taches), 2, "filtrer ne doit pas modifier la liste d'origine")
        with self.assertRaises(ValidationError):
            filtrer(taches, "inconnu")

    def test_normaliser_ignore_donnees_corrompues(self):
        propres = normaliser([
            {"id": "a", "titre": "valide", "terminee": False},
            {"id": "a", "titre": "doublon", "terminee": True},
            {"id": "b", "titre": "   ", "terminee": False},
            "pas un objet",
            {"id": "c", "titre": "date bizarre", "dateLimite": "30/11/2026"},
        ])
        self.assertEqual([t["id"] for t in propres], ["a", "c"])
        self.assertEqual(propres[1]["dateLimite"], "")


class RechercheEtTriTests(unittest.TestCase):
    def setUp(self):
        self.taches = [
            {
                **creer_tache(
                    {"titre": "Acheter Lait", "description": "courses"},
                    datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc),
                ),
                "dateLimite": "2026-12-10",
            },
            {
                **creer_tache(
                    {"titre": "Rapport", "description": "revoir le LAIT"},
                    datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc),
                ),
                "dateLimite": "",
            },
            {
                **creer_tache(
                    {"titre": "banane", "description": ""},
                    datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc),
                ),
                "dateLimite": "2026-11-20",
            },
        ]

    def test_recherche_insensible_casse_titre_et_description(self):
        self.assertEqual(
            [t["titre"] for t in rechercher(self.taches, "lait")],
            ["Acheter Lait", "Rapport"],
        )
        self.assertEqual([t["titre"] for t in rechercher(self.taches, "LAIT")],
                         ["Acheter Lait", "Rapport"])
        self.assertEqual([t["titre"] for t in rechercher(self.taches, "acheter")],
                         ["Acheter Lait"])

    def test_recherche_vide_ou_sans_resultat(self):
        for terme in ("", "   ", None):
            resultat = rechercher(self.taches, terme)
            self.assertEqual(len(resultat), 3)
            self.assertIsNot(resultat, self.taches)
        self.assertEqual(rechercher(self.taches, "introuvable"), [])
        self.assertEqual(len(self.taches), 3, "rechercher ne modifie pas l'original")

    def test_tri_titre_sans_casse(self):
        self.assertEqual(
            [t["titre"] for t in trier(self.taches, "titre", "asc")],
            ["Acheter Lait", "banane", "Rapport"],
        )
        self.assertEqual(
            [t["titre"] for t in trier(self.taches, "titre", "desc")],
            ["Rapport", "banane", "Acheter Lait"],
        )

    def test_tri_dates_et_defaut(self):
        self.assertEqual(
            [t["titre"] for t in trier(self.taches, "dateLimite", "asc")],
            ["Rapport", "banane", "Acheter Lait"],
        )
        self.assertEqual(
            [t["titre"] for t in trier(self.taches, "dateLimite", "desc")],
            ["Acheter Lait", "banane", "Rapport"],
        )
        self.assertEqual(
            [t["titre"] for t in trier(self.taches)],
            ["banane", "Rapport", "Acheter Lait"],
        )
        self.assertEqual(len(self.taches), 3, "trier ne modifie pas l'original")

    def test_tri_et_ordre_invalides(self):
        with self.assertRaises(ValidationError) as contexte:
            trier(self.taches, "dateCreation", "asc")
        self.assertIn("tri", contexte.exception.erreurs)
        with self.assertRaises(ValidationError) as contexte:
            trier(self.taches, "titre", "croissant")
        self.assertIn("ordre", contexte.exception.erreurs)
        with self.assertRaises(ValidationError) as contexte:
            lister(self.taches, "inconnu", "", "dateCreation", "croissant")
        self.assertEqual(
            set(contexte.exception.erreurs), {"filtre", "tri", "ordre"}
        )

    def test_lister_combine_recherche_filtre_et_tri(self):
        taches = [
            {**self.taches[0], "terminee": True},
            self.taches[1],
            self.taches[2],
        ]
        resultat = lister(taches, "terminees", "lait", "titre", "asc")
        self.assertEqual([t["titre"] for t in resultat], ["Acheter Lait"])
        self.assertEqual(compter(taches), {"toutes": 3, "aFaire": 2, "terminees": 1})


class PurgeTests(unittest.TestCase):
    def test_purge_vide(self):
        restantes, supprimees = purger_terminees([])
        self.assertEqual(restantes, [])
        self.assertEqual(supprimees, 0)

    def test_purge_conserve_les_taches_a_faire(self):
        taches = [
            creer_tache({"titre": "A"}),
            {**creer_tache({"titre": "B"}), "terminee": True},
            {**creer_tache({"titre": "C"}), "terminee": True},
        ]
        restantes, supprimees = purger_terminees(taches)
        self.assertEqual(supprimees, 2)
        self.assertEqual([t["titre"] for t in restantes], ["A"])
        self.assertEqual(len(taches), 3, "purger ne modifie pas l'original")


class StockageTests(unittest.TestCase):
    def test_aller_retour(self):
        with tempfile.TemporaryDirectory() as dossier:
            stockage = StockageJSON(Path(dossier) / "donnees" / "taches.json")
            self.assertEqual(stockage.lire(), [])
            taches = [creer_tache({"titre": "Persistée"})]
            stockage.ecrire(taches)
            self.assertEqual(stockage.lire(), taches)
            self.assertEqual(list((Path(dossier) / "donnees").glob(".taches-*.json")), [])

    def test_fichier_corrompu(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "taches.json"
            chemin.write_text("pas du json", encoding="utf-8")
            with self.assertRaises(StockageError):
                StockageJSON(chemin).lire()


if __name__ == "__main__":
    unittest.main()
