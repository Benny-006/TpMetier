"""API REST du gestionnaire de tâches + servage du frontend, sans dépendance externe."""

from __future__ import annotations

import argparse
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from modele import (
    StockageError,
    StockageJSON,
    ValidationError,
    compter,
    creer_tache,
    definir_terminee,
    lister,
    mettre_a_jour,
    purger_terminees,
)

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
FICHIER_PAR_DEFAUT = Path(
    os.environ.get("TACHES_FICHIER", BASE / "donnees" / "taches.json")
)
TAILLE_MAX_REQUETE = 1_000_000


class Gestionnaire(BaseHTTPRequestHandler):
    """Un gestionnaire par requête ; le verrou protège les lectures/écritures."""

    stockage = StockageJSON(FICHIER_PAR_DEFAUT)
    verrou = threading.Lock()
    server_version = "GestionnaireTaches/1.0"

    # --- utilitaires -------------------------------------------------
    def _segments(self) -> list[str]:
        return [part for part in urlparse(self.path).path.split("/") if part]

    def _json(self, statut: int, payload: dict) -> None:
        corps = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(statut)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def _vide(self, statut: int) -> None:
        self.send_response(statut)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _corps_json(self) -> object:
        try:
            taille = int(self.headers.get("Content-Length", "0"))
        except ValueError as erreur:
            raise ValidationError({"corps": "Content-Length invalide."}) from erreur
        if taille <= 0:
            raise ValidationError({"corps": "Corps JSON manquant."})
        if taille > TAILLE_MAX_REQUETE:
            raise ValidationError({"corps": "Requête trop volumineuse."})
        try:
            return json.loads(self.rfile.read(taille).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as erreur:
            raise ValidationError({"corps": "JSON invalide."}) from erreur

    def _corps_json_optional(self) -> dict:
        if self.headers.get("Content-Length", "0") in ("0", "", None):
            return {}
        donnees = self._corps_json()
        if not isinstance(donnees, dict):
            raise ValidationError({"corps": "Un objet JSON est attendu."})
        return donnees

    def _erreur(self, erreur: Exception) -> None:
        if isinstance(erreur, ValidationError):
            self._json(400, {"erreurs": erreur.erreurs})
        elif isinstance(erreur, StockageError):
            self._json(500, {"erreur": str(erreur)})
        else:
            self._json(500, {"erreur": "Erreur interne du serveur."})

    def _statique(self, relatif: str) -> None:
        base = STATIC.resolve()
        cible = (base / unquote(relatif)).resolve()
        if cible != base and base not in cible.parents:
            self._json(403, {"erreur": "Accès refusé."})
            return
        if not cible.is_file():
            self._json(404, {"erreur": "Fichier introuvable."})
            return

        types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
        }
        donnees = cible.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", types.get(cible.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(donnees)

    @staticmethod
    def _index(taches: list[dict], identifiant: str) -> int | None:
        return next((i for i, tache in enumerate(taches) if tache["id"] == identifiant), None)

    # --- routes ------------------------------------------------------
    def do_GET(self) -> None:
        segments = self._segments()
        if not segments:
            self._statique("index.html")
            return
        if segments[0] == "static":
            self._statique("/".join(segments[1:]))
            return
        if segments[:2] != ["api", "taches"]:
            self._json(404, {"erreur": "Route inconnue."})
            return

        try:
            with self.verrou:
                taches = self.stockage.lire()
            if len(segments) == 2:
                parametres = parse_qs(urlparse(self.path).query)
                filtre = parametres.get("filtre", ["toutes"])[0]
                recherche = parametres.get("q", [""])[0]
                tri = parametres.get("tri", ["creeeLe"])[0]
                ordre = parametres.get("ordre", ["desc"])[0]
                self._json(
                    200,
                    {
                        "taches": lister(
                            taches, filtre=filtre, q=recherche, tri=tri, ordre=ordre
                        ),
                        "compteurs": compter(taches),
                    },
                )
                return
            if len(segments) == 3:
                tache = next((t for t in taches if t["id"] == segments[2]), None)
                if tache is None:
                    self._json(404, {"erreur": "Tâche introuvable."})
                else:
                    self._json(200, {"tache": tache})
                return
        except (ValidationError, StockageError) as erreur:
            self._erreur(erreur)
            return
        self._json(404, {"erreur": "Route inconnue."})

    def do_POST(self) -> None:
        if self._segments() != ["api", "taches"]:
            self._json(404, {"erreur": "Route inconnue."})
            return
        try:
            donnees = self._corps_json()
            with self.verrou:
                taches = self.stockage.lire()
                tache = creer_tache(donnees)
                taches.append(tache)
                self.stockage.ecrire(taches)
        except (ValidationError, StockageError) as erreur:
            self._erreur(erreur)
            return
        self._json(201, {"tache": tache})

    def do_PUT(self) -> None:
        segments = self._segments()
        if len(segments) != 3 or segments[:2] != ["api", "taches"]:
            self._json(404, {"erreur": "Route inconnue."})
            return
        try:
            donnees = self._corps_json()
            with self.verrou:
                taches = self.stockage.lire()
                index = self._index(taches, segments[2])
                if index is None:
                    self._json(404, {"erreur": "Tâche introuvable."})
                    return
                taches[index] = mettre_a_jour(taches[index], donnees)
                self.stockage.ecrire(taches)
                tache = taches[index]
        except (ValidationError, StockageError) as erreur:
            self._erreur(erreur)
            return
        self._json(200, {"tache": tache})

    def do_PATCH(self) -> None:
        segments = self._segments()
        if len(segments) != 4 or segments[:2] != ["api", "taches"] or segments[3] != "terminee":
            self._json(404, {"erreur": "Route inconnue."})
            return
        try:
            corps = self._corps_json_optional()
            with self.verrou:
                taches = self.stockage.lire()
                index = self._index(taches, segments[2])
                if index is None:
                    self._json(404, {"erreur": "Tâche introuvable."})
                    return
                taches[index] = definir_terminee(taches[index], corps.get("terminee"))
                self.stockage.ecrire(taches)
                tache = taches[index]
        except (ValidationError, StockageError) as erreur:
            self._erreur(erreur)
            return
        self._json(200, {"tache": tache})

    def do_DELETE(self) -> None:
        segments = self._segments()
        if segments[:2] != ["api", "taches"]:
            self._json(404, {"erreur": "Route inconnue."})
            return
        # Route littérale testée avant /api/taches/{id} : « terminees » n'est pas un id.
        if segments == ["api", "taches", "terminees"]:
            try:
                with self.verrou:
                    taches = self.stockage.lire()
                    restantes, supprimees = purger_terminees(taches)
                    if supprimees:
                        self.stockage.ecrire(restantes)
            except StockageError as erreur:
                self._erreur(erreur)
                return
            self._json(200, {"supprimees": supprimees})
            return
        if len(segments) != 3:
            self._json(404, {"erreur": "Route inconnue."})
            return
        try:
            with self.verrou:
                taches = self.stockage.lire()
                index = self._index(taches, segments[2])
                if index is None:
                    self._json(404, {"erreur": "Tâche introuvable."})
                    return
                taches.pop(index)
                self.stockage.ecrire(taches)
        except StockageError as erreur:
            self._erreur(erreur)
            return
        self._vide(204)


def creer_serveur(
    host: str = "127.0.0.1", port: int = 8000, fichier: str | Path | None = None
) -> ThreadingHTTPServer:
    """Fabrique un serveur ; `fichier` permet d'injecter un stockage de test."""
    if fichier is not None:
        Gestionnaire.stockage = StockageJSON(fichier)
    return ThreadingHTTPServer((host, port), Gestionnaire)


def main() -> None:
    analyseur = argparse.ArgumentParser(description="Gestionnaire de tâches")
    analyseur.add_argument("--host", default="127.0.0.1")
    analyseur.add_argument("--port", type=int, default=8000)
    arguments = analyseur.parse_args()

    serveur = creer_serveur(arguments.host, arguments.port)
    adresse = f"http://{arguments.host}:{serveur.server_port}"
    print(f"Gestionnaire de tâches : {adresse}")
    print(f"Données : {Gestionnaire.stockage.chemin}")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()
