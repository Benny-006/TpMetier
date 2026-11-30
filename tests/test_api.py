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

    def test_fichier_statique_sans_traversal(self):
        statut, page = self.appel("GET", "/")
        self.assertEqual(statut, 200)
        self.assertIn("<!DOCTYPE html>", page)
        self.assertEqual(self.appel("GET", "/static/styles.css")[0], 200)
        self.assertEqual(self.appel("GET", "/static/%2e%2e/modele.py")[0], 403)


if __name__ == "__main__":
    unittest.main()
