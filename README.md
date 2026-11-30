# Gestionnaire de tâches — Module 3, séance 4 (TP)

Application web de gestion de tâches réalisée avec un assistant de code,
selon la boucle **Planifier → Générer → Vérifier → Corriger → Valider**.

- Frontend : HTML, CSS, JavaScript (fetch API)
- Backend : Python 3.12, bibliothèque standard uniquement (`http.server`, `json`)
- Persistance : fichier `donnees/taches.json`

## Lancement

```powershell
python serveur.py
```

Puis ouvrir <http://127.0.0.1:8000>.

> Sur cette machine, si `python` pointe encore vers le raccourci Microsoft Store,
> utiliser le chemin complet :
> `& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" serveur.py`

Option `--port` pour changer le port : `python serveur.py --port 8080`.

## Structure

| Fichier | Rôle |
| --- | --- |
| `modele.py` | Validation, CRUD et persistance JSON |
| `serveur.py` | API REST et servage du frontend |
| `static/index.html` | Formulaire, filtres, liste |
| `static/styles.css` | Mise en forme responsive |
| `static/app.js` | Appels API et rendu DOM |
| `tests/` | Tests unitaires et d'intégration |
| `journal.md` | Journal des erreurs et corrections |

## API

| Méthode | Route | Rôle |
| --- | --- | --- |
| GET | `/api/taches?filtre=toutes\|aFaire\|terminees` | Liste filtrée + compteurs |
| POST | `/api/taches` | Création (201) |
| GET | `/api/taches/{id}` | Détail (404 si absent) |
| PUT | `/api/taches/{id}` | Modification |
| PATCH | `/api/taches/{id}/terminee` | Marquer terminée / à faire |
| DELETE | `/api/taches/{id}` | Suppression (204) |

## Modèle de données

```json
{
  "id": "uuid",
  "titre": "Rédiger le rapport",
  "description": "",
  "dateLimite": "2026-12-15",
  "terminee": false,
  "creeeLe": "2026-11-30T14:00:00Z"
}
```

## Tests

```powershell
python -m unittest discover -s tests -v
```

Résultat : **22 tests réussis** (9 tests d'intégration HTTP, 13 tests unitaires).
Vérification de pertinence : en remplaçant temporairement `if not titre` par
`if False` dans `modele.py`, 2 tests échouent (dont `test_validation_serveur`,
qui reçoit 201 au lieu de 400). Le code a ensuite été restauré.

## Vérification manuelle effectuée

- ajout, modification, suppression, bascule et filtres depuis le navigateur ;
- persistance confirmée après rechargement de la page (fichier `donnees/taches.json`) ;
- titre vide refusé côté client **et** côté serveur (400) ;
- tâche inexistante → 404, JSON invalide → 400, fichier corrompu → 500 ;
- tentative de traversal `/static/%2e%2e/modele.py` → 403 ;
- focus clavier conservé après bascule d'une case à cocher.

Le détail des erreurs rencontrées et des corrections est dans [`journal.md`](journal.md).

## Avancement

- [x] Étape 1 — squelette, structure et documentation
- [x] Étape 2 — backend Python (modèle + API)
- [x] Étape 3 — frontend HTML/CSS/JS relié à l'API
- [x] Étape 4 — validation, cas limites et accessibilité
- [x] Étape 5 — tests, journal et relecture finale
