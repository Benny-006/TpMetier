"""Tests d'intégration HTTP : le vrai serveur Python est lancé dans un thread."""

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modele import StockageJSON
from serveur import Gestionnaire, creer_serveur


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dossier = tempfile.TemporaryDirectory(prefix="tp3-api-")
        cls.fichier = Path(cls.dossier.name) / "taches.json"
        cls.serveur = creer_serveur("127.0.0.1", 0, cls.fichier)
        cls.base = f"http://127.0.0.1:{cls.serveur.server_port}"
        cls.thread = threading.Thread(target=cls.serveur.serve_forever, daemon=True)
        cls.thread.start()
        cls.log_original = Gestionnaire.log_message
        Gestionnaire.log_message = lambda *args: None

    @classmethod
    def tearDownClass(cls):
        Gestionnaire.log_message = cls.log_original
        cls.serveur.shutdown()
        cls.serveur.server_close()
        cls.dossier.cleanup()

    def setUp(self):
        StockageJSON(self.fichier).ecrire([])

    def appel(self, method, chemin, corps=None, brut=False):
        donnees = corps if brut else (json.dumps(corps).encode("utf-8") if corps is not None else None)
        en_tetes = {"Content-Type": "application/json"} if donnees else {}
        requete = urllib.request.Request(self.base + chemin, data=donnees, method=method, headers=en_tetes)
        try:
            with urllib.request.urlopen(requete) as reponse:
                return reponse.status, reponse.read().decode("utf-8")
        except urllib.error.HTTPError as erreur:
            return erreur.code, erreur.read().decode("utf-8")

    def test_liste_vide(self):
        statut, corps = self.appel("GET", "/api/taches")
        self.assertEqual(statut, 200)
        self.assertEqual(json.loads(corps), {
            "taches": [], "compteurs": {"toutes": 0, "aFaire": 0, "terminees": 0}
        })

    def test_creation_et_persistance(self):
        statut, corps = self.appel("POST", "/api/taches", {"titre": "  Tâche API  "})
        self.assertEqual(statut, 201)
        tache = json.loads(corps)["tache"]
        self.assertEqual(tache["titre"], "Tâche API")
        self.assertIn(tache, StockageJSON(self.fichier).lire())
        self.assertEqual(self.appel("GET", "/api/taches/" + tache["id"])[0], 200)

    def test_validation_serveur(self):
        statut, corps = self.appel("POST", "/api/taches", {"titre": "   "})
        self.assertEqual(statut, 400)
        self.assertIn("titre", json.loads(corps)["erreurs"])
        self.assertEqual(StockageJSON(self.fichier).lire(), [])

        statut, corps = self.appel("POST", "/api/taches",
                                   {"titre": "ok", "dateLimite": "2026-02-30"})
        self.assertEqual(statut, 400)
        self.assertIn("dateLimite", json.loads(corps)["erreurs"])

    def test_json_invalide(self):
        statut, corps = self.appel("POST", "/api/taches", b"{ pas json", brut=True)
        self.assertEqual(statut, 400)
        self.assertIn("corps", json.loads(corps)["erreurs"])

    def test_detail_inexistant(self):
        self.assertEqual(self.appel("GET", "/api/taches/nimportequoi")[0], 404)

    def test_modification(self):
        identifiant = json.loads(self.appel("POST", "/api/taches", {"titre": "Avant"})[1])["tache"]["id"]
        statut, corps = self.appel("PUT", "/api/taches/" + identifiant,
                                   {"titre": "Après", "description": "détail"})
        self.assertEqual(statut, 200)
        tache = json.loads(corps)["tache"]
        self.assertEqual(tache["titre"], "Après")
        self.assertEqual(tache["id"], identifiant)
        self.assertEqual(self.appel("PUT", "/api/taches/inconnu", {"titre": "x"})[0], 404)

    def test_bascule_et_filtres(self):
        identifiant = json.loads(self.appel("POST", "/api/taches", {"titre": "Test"})[1])["tache"]["id"]
        self.assertEqual(self.appel("PATCH", f"/api/taches/{identifiant}/terminee", {})[0], 200)
        statut, corps = self.appel("GET", "/api/taches?filtre=terminees")
        self.assertEqual(statut, 200)
        self.assertEqual([t["id"] for t in json.loads(corps)["taches"]], [identifiant])
        self.assertEqual(json.loads(corps)["compteurs"], {"toutes": 1, "aFaire": 0, "terminees": 1})
        self.assertEqual(self.appel("GET", "/api/taches?filtre=inconnu")[0], 400)

    def test_suppression(self):
        identifiant = json.loads(self.appel("POST", "/api/taches", {"titre": "Test"})[1])["tache"]["id"]
        self.assertEqual(self.appel("DELETE", "/api/taches/" + identifiant)[0], 204)
        self.assertEqual(self.appel("GET", "/api/taches/" + identifiant)[0], 404)
        self.assertEqual(self.appel("DELETE", "/api/taches/" + identifiant)[0], 404)

    def creer(self, titre, description="", date_limite=""):
        statut, corps = self.appel("POST", "/api/taches", {
            "titre": titre, "description": description, "dateLimite": date_limite,
        })
        self.assertEqual(statut, 201)
        return json.loads(corps)["tache"]

    def test_recherche_et_compteurs_globaux(self):
        self.creer("Acheter du lait", "courses du samedi")
        self.creer("Rapport", "revoir le LAIT avec l'équipe")
        self.creer("Autre chose")

        statut, corps = self.appel("GET", "/api/taches?q=LAIT")
        self.assertEqual(statut, 200)
        donnees = json.loads(corps)
        self.assertEqual(
            sorted(t["titre"] for t in donnees["taches"]),
            ["Acheter du lait", "Rapport"],
        )
        self.assertEqual(donnees["compteurs"], {"toutes": 3, "aFaire": 3, "terminees": 0})

        statut, corps = self.appel("GET", "/api/taches?q=")
        self.assertEqual(statut, 200)
        self.assertEqual(len(json.loads(corps)["taches"]), 3)

    def test_tri_et_ordre(self):
        self.creer("banane")
        self.creer("Abricot")
        self.creer("cerise")

        statut, corps = self.appel("GET", "/api/taches?tri=titre&ordre=asc")
        self.assertEqual(statut, 200)
        self.assertEqual([t["titre"] for t in json.loads(corps)["taches"]],
                         ["Abricot", "banane", "cerise"])

        statut, corps = self.appel("GET", "/api/taches?tri=titre&ordre=desc")
        self.assertEqual(statut, 200)
        self.assertEqual([t["titre"] for t in json.loads(corps)["taches"]],
                         ["cerise", "banane", "Abricot"])

        statut, corps = self.appel("GET", "/api/taches")
        self.assertEqual(statut, 200)
        self.assertEqual([t["titre"] for t in json.loads(corps)["taches"]],
                         ["cerise", "Abricot", "banane"])

    def test_tri_par_date_limite(self):
        self.creer("Sans date")
        self.creer("Tôt", date_limite="2026-01-05")
        self.creer("Tard", date_limite="2026-12-31")

        statut, corps = self.appel("GET", "/api/taches?tri=dateLimite&ordre=asc")
        self.assertEqual(statut, 200)
        self.assertEqual([t["titre"] for t in json.loads(corps)["taches"]],
                         ["Sans date", "Tôt", "Tard"])

        statut, corps = self.appel("GET", "/api/taches?tri=dateLimite&ordre=desc")
        self.assertEqual(statut, 200)
        self.assertEqual([t["titre"] for t in json.loads(corps)["taches"]],
                         ["Tard", "Tôt", "Sans date"])

    def test_parametres_de_liste_invalides(self):
        for requete, champ in (
            ("?filtre=inconnu", "filtre"),
            ("?tri=dateCreation", "tri"),
            ("?ordre=croissant", "ordre"),
        ):
            statut, corps = self.appel("GET", "/api/taches" + requete)
            self.assertEqual(statut, 400, requete)
            self.assertIn(champ, json.loads(corps)["erreurs"])

        statut, corps = self.appel("GET", "/api/taches?tri=dateCreation&ordre=croissant")
        self.assertEqual(statut, 400)
        self.assertEqual(set(json.loads(corps)["erreurs"]), {"tri", "ordre"})
        self.assertEqual(StockageJSON(self.fichier).lire(), [])

    def test_purge_des_terminees(self):
        statut, corps = self.appel("DELETE", "/api/taches/terminees")
        self.assertEqual(statut, 200)
        self.assertEqual(json.loads(corps), {"supprimees": 0})

        gardee = self.creer("À faire")
        terminee_a = self.creer("Terminée A")
        terminee_b = self.creer("Terminée B")
        for tache in (terminee_a, terminee_b):
            self.assertEqual(
                self.appel("PATCH", f"/api/taches/{tache['id']}/terminee", {})[0], 200
            )

        statut, corps = self.appel("DELETE", "/api/taches/terminees")
        self.assertEqual(statut, 200)
        self.assertEqual(json.loads(corps), {"supprimees": 2})
        self.assertEqual([t["id"] for t in StockageJSON(self.fichier).lire()],
                         [gardee["id"]])

        statut, corps = self.appel("GET", "/api/taches")
        self.assertEqual(statut, 200)
        donnees = json.loads(corps)
        self.assertEqual([t["id"] for t in donnees["taches"]], [gardee["id"]])
        self.assertEqual(donnees["compteurs"], {"toutes": 1, "aFaire": 1, "terminees": 0})

        statut, corps = self.appel("DELETE", "/api/taches/terminees")
        self.assertEqual(statut, 200)
        self.assertEqual(json.loads(corps), {"supprimees": 0})

    def test_fichier_statique_sans_traversal(self):
        statut, page = self.appel("GET", "/")
        self.assertEqual(statut, 200)
        self.assertIn("<!DOCTYPE html>", page)
        self.assertEqual(self.appel("GET", "/static/styles.css")[0], 200)
        self.assertEqual(self.appel("GET", "/static/%2e%2e/modele.py")[0], 403)


if __name__ == "__main__":
    unittest.main()
