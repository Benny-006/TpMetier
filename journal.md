# Journal des erreurs et corrections

Journal tenu pendant le TP. Chaque ligne correspond à une demande importante
faite à l'assistant et à la vérification qui a suivi.

| N° | Étape | Prompt envoyé (résumé) | Problème constaté dans la réponse / l'environnement | Comment je l'ai détecté | Correction apportée |
| --- | --- | --- | --- | --- | --- |
| 1 | Préparation | « Installe Python avec winget pour le backend » | `winget` échoue : sources `msstore` et `winget` indisponibles (`0x8a15000f`, erreur DNS `12007`) | Sortie de la commande d'installation | Téléchargement direct de l'installateur officiel `python-3.12.10-amd64.exe` depuis python.org, installation silencieuse (code 0) |
| 2 | Préparation | « Vérifie que python fonctionne » | `python --version` affiche « Python est introuvable » : le raccourci Microsoft Store masque l'installation réelle | `Get-Command python` pointe vers `WindowsApps\python.exe` | Réordonnancement du PATH utilisateur (entrées `Python312` avant `WindowsApps`) ; commandes lancées avec le chemin complet de `python.exe` |
| 3 | Préparation | « Trace le plan de l'application » | Juste après l'installation, Python affiche `Fatal Python error: init_fs_encoding` et cherche `Lib` dans le dossier du projet | Sortie de `python -c` avec `sys.prefix = C:\Users\HP\CoursIA\TpMetier` | Nouvelle vérification après finalisation de l'installation : `sys.prefix` correct, stdlib importable ; diagnostic confirmé avec `-E` |
| 4 | Plan | « Front HTML/CSS/JS + backend Python, persistance » | Ouvrir `index.html` en `file://` rendrait `fetch('/api/taches')` cross-origin et nécessiterait un CORS permissif | Analyse des contraintes avant génération | Le serveur Python sert aussi le frontend sur la même origine (`http://127.0.0.1:8000`) ; aucun en-tête CORS ouvert |
| 5 | Backend | « Écris la persistance des tâches en JSON » | Une écriture directe du fichier peut laisser un JSON tronqué si le processus s'arrête pendant l'écriture | Revue de sécurité avant validation | Écriture dans un fichier temporaire puis `os.replace` + `fsync` ; test vérifiant qu'aucun `.taches-*.json` ne subsiste |
| 6 | Frontend | « Affiche la liste des tâches » | `innerHTML` avec le titre d'une tâche exécuterait du HTML injecté (caractères spéciaux) | Relecture du code généré : `innerHTML` était utilisé avec des données | Rendu exclusivement avec `createElement` + `textContent` : aucune donnée n'est interprétée comme du HTML |
| 7 | Vérification | « Relie le formulaire et les filtres à l'API » | Après chaque re-rendu, les éléments sont remplacés : le focus clavier disparaît quand on coche une tâche | Test navigateur : `document.activeElement` après bascule | Fonction `restaurerFocus()` qui retrouve la tâche par `data-id` et redonne le focus à sa case à cocher ; vérifié en navigateur |
| 8 | Vérification | « Ajoute une tâche depuis le navigateur » | Un double-clic rapide sur « Ajouter » pouvait envoyer deux `POST` et créer un doublon | Revue du gestionnaire `submit` | Bouton désactivé pendant la requête (`disabled` + `finally`) ; validation client immédiate ajoutée en complément de la validation serveur |
| 9 | Tests | « Écris des tests qui prouvent que la validation marche » | Des tests tautologiques pourraient passer même avec une validation cassée | Test de mutation : `if not titre` remplacé par `if False` | 2 tests échouent (`test_titre_obligatoire`, `test_validation_serveur` : 201 au lieu de 400) puis code restauré et 22 tests verts |

## Ce que j'ai appris

- L'assistant accélère l'écriture, mais c'est la vérification (cas limites,
  tests de mutation, relecture du diff) qui fait la qualité.
- Un prompt « installe Python » ne garantit pas un environnement fonctionnel :
  il faut exécuter la commande et lire le message d'erreur exact.
- La validation doit exister des deux côtés : côté client pour le retour
  immédiat, côté serveur parce que le client peut être contourné (`fetch` direct).
