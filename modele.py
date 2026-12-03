"""Logique métier du gestionnaire de tâches, indépendante du serveur HTTP."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

TITRE_MAX = 120
DESCRIPTION_MAX = 1000
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FILTRES = ("toutes", "aFaire", "terminees")
TRIS = ("creeeLe", "titre", "dateLimite")
ORDRES = ("asc", "desc")


class ValidationError(ValueError):
    """Erreur de saisie, avec un message par champ."""

    def __init__(self, erreurs: dict[str, str]) -> None:
        self.erreurs = erreurs
        super().__init__("; ".join(erreurs.values()))


class TacheIntrouvable(LookupError):
    """Aucune tâche ne correspond à l'identifiant demandé."""


class StockageError(RuntimeError):
    """Le fichier de données ne peut pas être lu ou écrit."""


def _texte(valeur: object) -> str:
    return valeur.strip() if isinstance(valeur, str) else ""


def est_date_valide(valeur: str) -> bool:
    if not DATE_PATTERN.fullmatch(valeur):
        return False
    try:
        date.fromisoformat(valeur)
    except ValueError:
        return False
    return True


def valider_donnees(donnees: object) -> dict[str, str]:
    """Nettoie et valide les champs modifiables ; lève ValidationError sinon."""
    if not isinstance(donnees, dict):
        raise ValidationError({"corps": "Un objet JSON est attendu."})

    erreurs: dict[str, str] = {}
    titre = _texte(donnees.get("titre"))
    description = _texte(donnees.get("description"))
    date_limite = _texte(donnees.get("dateLimite"))

    if not titre:
        erreurs["titre"] = "Le titre est obligatoire."
    elif len(titre) > TITRE_MAX:
        erreurs["titre"] = f"Le titre ne doit pas dépasser {TITRE_MAX} caractères."

    if len(description) > DESCRIPTION_MAX:
        erreurs["description"] = f"La description ne doit pas dépasser {DESCRIPTION_MAX} caractères."

    if date_limite and not est_date_valide(date_limite):
        erreurs["dateLimite"] = "La date limite doit être au format AAAA-MM-JJ."

    if "terminee" in donnees and not isinstance(donnees["terminee"], bool):
        erreurs["terminee"] = "Le champ terminee doit être un booléen."

    if erreurs:
        raise ValidationError(erreurs)

    return {"titre": titre, "description": description, "dateLimite": date_limite}


def creer_tache(donnees: object, maintenant: datetime | None = None) -> dict:
    propres = valider_donnees(donnees)
    instant = maintenant or datetime.now(timezone.utc)
    return {
        "id": str(uuid.uuid4()),
        "titre": propres["titre"],
        "description": propres["description"],
        "dateLimite": propres["dateLimite"],
        "terminee": False,
        "creeeLe": instant.isoformat().replace("+00:00", "Z"),
    }


def mettre_a_jour(tache: dict, donnees: object) -> dict:
    propres = valider_donnees(donnees)
    return {
        "id": tache["id"],
        "titre": propres["titre"],
        "description": propres["description"],
        "dateLimite": propres["dateLimite"],
        "terminee": tache["terminee"],
        "creeeLe": tache["creeeLe"],
    }


def definir_terminee(tache: dict, valeur: bool | None = None) -> dict:
    if valeur is not None and not isinstance(valeur, bool):
        raise ValidationError({"terminee": "Le champ terminee doit être un booléen."})
    return {**tache, "terminee": (not tache["terminee"]) if valeur is None else valeur}


def filtrer(taches: list[dict], filtre: str = "toutes") -> list[dict]:
    if filtre not in FILTRES:
        raise ValidationError({"filtre": "Filtre inconnu : " + filtre})
    if filtre == "aFaire":
        return [tache for tache in taches if not tache["terminee"]]
    if filtre == "terminees":
        return [tache for tache in taches if tache["terminee"]]
    return list(taches)


def rechercher(taches: list[dict], q: str = "") -> list[dict]:
    """Recherche insensible à la casse dans le titre et la description."""
    terme = _texte(q).casefold()
    if not terme:
        return list(taches)
    return [
        tache
        for tache in taches
        if terme in tache["titre"].casefold()
        or terme in tache["description"].casefold()
    ]


def trier(taches: list[dict], tri: str = "creeeLe", ordre: str = "desc") -> list[dict]:
    """Trie une copie de la liste ; l'ordre des éléments égaux reste stable."""
    if tri not in TRIS:
        raise ValidationError({"tri": "Tri inconnu : " + tri})
    if ordre not in ORDRES:
        raise ValidationError({"ordre": "Ordre inconnu : " + ordre})

    def cle(tache: dict) -> str:
        valeur = tache.get(tri, "")
        if not isinstance(valeur, str):
            return str(valeur)
        # Tri alphabétique sans tenir compte des majuscules pour les titres.
        return valeur.casefold() if tri == "titre" else valeur

    return sorted(taches, key=cle, reverse=(ordre == "desc"))


def lister(taches: list[dict], filtre: str = "toutes", q: str = "",
           tri: str = "creeeLe", ordre: str = "desc") -> list[dict]:
    """Recherche, filtre puis trie ; valide tous les paramètres d'un coup."""
    erreurs: dict[str, str] = {}
    if filtre not in FILTRES:
        erreurs["filtre"] = "Filtre inconnu : " + filtre
    if tri not in TRIS:
        erreurs["tri"] = "Tri inconnu : " + tri
    if ordre not in ORDRES:
        erreurs["ordre"] = "Ordre inconnu : " + ordre
    if erreurs:
        raise ValidationError(erreurs)

    resultat = rechercher(taches, q)
    resultat = filtrer(resultat, filtre)
    return trier(resultat, tri, ordre)


def purger_terminees(taches: list[dict]) -> tuple[list[dict], int]:
    """Retourne les tâches restantes et le nombre de tâches terminées retirées."""
    conservees = [tache for tache in taches if not tache["terminee"]]
    return conservees, len(taches) - len(conservees)


def compter(taches: list[dict]) -> dict[str, int]:
    return {
        "toutes": len(taches),
        "aFaire": sum(not tache["terminee"] for tache in taches),
        "terminees": sum(tache["terminee"] for tache in taches),
    }


def normaliser(donnees_brutes: object) -> list[dict]:
    """Ignore les entrées corrompues et les identifiants en double."""
    if not isinstance(donnees_brutes, list):
        return []

    vus: set[str] = set()
    resultat: list[dict] = []
    for element in donnees_brutes:
        if not isinstance(element, dict):
            continue
        identifiant = element.get("id")
        titre = _texte(element.get("titre"))
        if not isinstance(identifiant, str) or not identifiant or identifiant in vus or not titre:
            continue
        vus.add(identifiant)

        date_limite = _texte(element.get("dateLimite"))
        creee_le = element.get("creeeLe")
        resultat.append(
            {
                "id": identifiant,
                "titre": titre[:TITRE_MAX],
                "description": _texte(element.get("description"))[:DESCRIPTION_MAX],
                "dateLimite": date_limite if est_date_valide(date_limite) else "",
                "terminee": bool(element.get("terminee")),
                "creeeLe": creee_le if isinstance(creee_le, str) else "",
            }
        )
    return resultat


class StockageJSON:
    """Lecture/écriture du fichier JSON avec remplacement atomique."""

    def __init__(self, chemin: str | Path) -> None:
        self.chemin = Path(chemin)

    def lire(self) -> list[dict]:
        if not self.chemin.exists():
            return []
        try:
            with self.chemin.open("r", encoding="utf-8") as fichier:
                return normaliser(json.load(fichier))
        except (OSError, json.JSONDecodeError) as erreur:
            raise StockageError("Fichier de données illisible.") from erreur

    def ecrire(self, taches: list[dict]) -> None:
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(
            prefix=".taches-", suffix=".json", dir=str(self.chemin.parent)
        )
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
                json.dump(taches, fichier, ensure_ascii=False, indent=2)
                fichier.flush()
                os.fsync(fichier.fileno())
            os.replace(temporaire, self.chemin)
        except OSError as erreur:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise StockageError("Impossible d'enregistrer les tâches.") from erreur
