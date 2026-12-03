/*
 * Interface du gestionnaire de tâches.
 * Toutes les données passent par l'API Python ; aucune logique métier ici.
 */
(function () {
  'use strict';

  var API = '/api/taches';

  var elements = {
    formulaire: document.getElementById('formulaire-tache'),
    titre: document.getElementById('titre'),
    description: document.getElementById('description'),
    dateLimite: document.getElementById('date-limite'),
    erreurs: document.getElementById('erreurs-formulaire'),
    boutonValider: document.getElementById('bouton-valider'),
    boutonAnnuler: document.getElementById('bouton-annuler'),
    liste: document.getElementById('liste-taches'),
    etatVide: document.getElementById('etat-vide'),
    etatVideTexte: document.querySelector('#etat-vide p'),
    compteur: document.getElementById('compteur'),
    filtres: Array.prototype.slice.call(document.querySelectorAll('.bouton.filtre')),
    recherche: document.getElementById('recherche'),
    tri: document.getElementById('tri'),
    ordre: document.getElementById('ordre'),
    boutonEffacer: document.getElementById('bouton-effacer-terminees'),
    statut: document.getElementById('statut'),
    statTotal: document.getElementById('stat-total'),
    statAFaire: document.getElementById('stat-a-faire'),
    statTerminees: document.getElementById('stat-terminees'),
    pourcentage: document.getElementById('pourcentage'),
    barreProgression: document.getElementById('barre-progression'),
    barre: document.querySelector('.barre'),
    boutonTheme: document.getElementById('bouton-theme')
  };

  var filtre = 'toutes';
  var tri = 'creeeLe';
  var ordre = 'desc';
  var idEnModification = null;
  var minuteurRecherche = null;

  function afficherErreurs(donnees) {
    var message = '';
    if (typeof donnees === 'string') {
      message = donnees;
    } else if (donnees && typeof donnees === 'object') {
      message = Object.keys(donnees).map(function (cle) {
        return donnees[cle];
      }).join(' ');
    }
    elements.erreurs.textContent = message;
    elements.erreurs.hidden = !message;
  }

  async function requete(method, url, corps) {
    var options = { method: method, headers: {} };
    if (corps !== undefined) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(corps);
    }

    var reponse;
    try {
      reponse = await fetch(url, options);
    } catch (erreur) {
      throw new Error('Serveur inaccessible : vérifiez que Python est lancé.');
    }

    var donnees = null;
    if (reponse.status !== 204) {
      try {
        donnees = await reponse.json();
      } catch (erreur) {
        donnees = null;
      }
    }

    if (!reponse.ok) {
      var refus = new Error('Requête refusée par le serveur.');
      refus.donnees = donnees;
      throw refus;
    }
    return donnees;
  }

  function erreursDe(erreur) {
    if (erreur.donnees && erreur.donnees.erreurs) return erreur.donnees.erreurs;
    if (erreur.donnees && erreur.donnees.erreur) return { serveur: erreur.donnees.erreur };
    return { serveur: erreur.message };
  }

  function afficherStatut(message) {
    elements.statut.textContent = message;
    elements.statut.hidden = false;
  }

  function effacerStatut() {
    elements.statut.textContent = '';
    elements.statut.hidden = true;
  }

  /* Construit l'URL de la liste avec les quatre paramètres attendus par l'API. */
  function urlListe() {
    var parametres = new URLSearchParams();
    parametres.set('filtre', filtre);
    parametres.set('q', elements.recherche.value.trim());
    parametres.set('tri', tri);
    parametres.set('ordre', ordre);
    return API + '?' + parametres.toString();
  }

  function paragraphe(classe, texte) {
    var element = document.createElement('p');
    element.className = classe;
    element.textContent = texte;
    return element;
  }

  function bouton(libelle, classe, action) {
    var element = document.createElement('button');
    element.type = 'button';
    element.className = 'bouton ' + classe;
    element.textContent = libelle;
    element.addEventListener('click', action);
    return element;
  }

  function elementTache(tache) {
    var element = document.createElement('li');
    element.className = 'tache' + (tache.terminee ? ' terminee' : '');
    element.dataset.id = tache.id;

    var caseTerminee = document.createElement('input');
    caseTerminee.type = 'checkbox';
    caseTerminee.checked = tache.terminee;
    caseTerminee.setAttribute('aria-label', tache.terminee
      ? 'Marquer « ' + tache.titre + ' » comme à faire'
      : 'Marquer « ' + tache.titre + ' » comme terminée');
    caseTerminee.addEventListener('change', async function () {
      var identifiant = tache.id;
      var valeurPrecedente = tache.terminee;
      try {
        await requete('PATCH', API + '/' + encodeURIComponent(identifiant) + '/terminee',
          { terminee: caseTerminee.checked });
        afficherErreurs({});
        await rafraichir();
        if (!restaurerFocus(identifiant, 'input[type="checkbox"]')) {
          focusRepli();
        }
      } catch (erreur) {
        /* L'appel a échoué : la case doit revenir à son état précédent. */
        caseTerminee.checked = valeurPrecedente;
        afficherErreurs(erreursDe(erreur));
      }
    });

    var contenu = document.createElement('div');
    contenu.className = 'tache-contenu';
    contenu.appendChild(paragraphe('tache-titre', tache.titre));
    if (tache.description) {
      contenu.appendChild(paragraphe('tache-description', tache.description));
    }
    if (tache.dateLimite) {
      var aujourdhui = new Date().toISOString().slice(0, 10);
      var enRetard = !tache.terminee && tache.dateLimite < aujourdhui;
      contenu.appendChild(paragraphe(
        'tache-date' + (enRetard ? ' en-retard' : ''),
        'Échéance : ' + tache.dateLimite + (enRetard ? ' (en retard)' : '')
      ));
    }

    var actions = document.createElement('div');
    actions.className = 'tache-actions';
    actions.appendChild(bouton('Modifier', 'secondaire', function () {
      demarrerModification(tache);
    }));
    actions.appendChild(bouton('Supprimer', 'danger', async function () {
      if (!window.confirm('Supprimer la tâche « ' + tache.titre + ' » ?')) return;
      try {
        await requete('DELETE', API + '/' + encodeURIComponent(tache.id));
        afficherErreurs({});
        await rafraichir();
        var actionsRestantes = elements.liste.querySelectorAll('.tache-actions .bouton');
        if (actionsRestantes.length) actionsRestantes[0].focus();
        else elements.titre.focus();
      } catch (erreur) {
        afficherErreurs(erreursDe(erreur));
      }
    }));

    element.appendChild(caseTerminee);
    element.appendChild(contenu);
    element.appendChild(actions);
    return element;
  }

  function rendu(taches, compteurs) {
    elements.liste.replaceChildren();
    taches.forEach(function (tache) {
      elements.liste.appendChild(elementTache(tache));
    });

    elements.etatVide.hidden = taches.length > 0;
    if (elements.recherche.value.trim()) {
      elements.etatVideTexte.textContent = 'Aucune tâche ne correspond à votre recherche.';
    } else if (compteurs.toutes === 0) {
      elements.etatVideTexte.textContent = 'Aucune tâche. Ajoutez-en une avec le formulaire.';
    } else {
      elements.etatVideTexte.textContent = 'Aucune tâche pour ce filtre.';
    }

    elements.compteur.textContent = compteurs.toutes + ' tâche(s) · ' +
      compteurs.aFaire + ' à faire · ' + compteurs.terminees + ' terminée(s)';

    elements.statTotal.textContent = compteurs.toutes;
    elements.statAFaire.textContent = compteurs.aFaire;
    elements.statTerminees.textContent = compteurs.terminees;

    var pourcent = compteurs.toutes
      ? Math.round(compteurs.terminees / compteurs.toutes * 100)
      : 0;
    elements.pourcentage.textContent = pourcent + ' %';
    elements.barreProgression.style.width = pourcent + '%';
    elements.barre.setAttribute('aria-valuenow', String(pourcent));

    elements.filtres.forEach(function (boutonFiltre) {
      boutonFiltre.setAttribute('aria-pressed', String(boutonFiltre.dataset.filtre === filtre));
    });
  }

  /* Après un rendu, les éléments sont remplacés : le focus clavier doit être restauré.
     Renvoie false si la cible a disparu (par exemple à cause du filtre courant). */
  function restaurerFocus(identifiant, selecteur) {
    var candidats = elements.liste.querySelectorAll(selecteur);
    for (var i = 0; i < candidats.length; i++) {
      var element = candidats[i].closest('.tache');
      if (element && element.dataset.id === identifiant) {
        candidats[i].focus();
        return true;
      }
    }
    return false;
  }

  /* Repli quand l'élément focalisé a disparu : bouton de filtre actif, sinon champ titre. */
  function focusRepli() {
    var filtreActif = elements.filtres.filter(function (boutonFiltre) {
      return boutonFiltre.dataset.filtre === filtre;
    })[0];
    if (filtreActif) filtreActif.focus();
    else elements.titre.focus();
  }

  async function rafraichir() {
    effacerStatut();
    elements.liste.setAttribute('aria-busy', 'true');
    try {
      var donnees = await requete('GET', urlListe());
      rendu(donnees.taches || [], donnees.compteurs || { toutes: 0, aFaire: 0, terminees: 0 });
    } catch (erreur) {
      afficherErreurs(erreursDe(erreur));
    } finally {
      elements.liste.removeAttribute('aria-busy');
    }
  }

  /* Supprime toutes les tâches terminées, puis affiche le résultat dans #statut. */
  async function effacerTerminees() {
    clearTimeout(minuteurRecherche);
    effacerStatut();
    elements.boutonEffacer.disabled = true;
    try {
      var donnees = await requete('DELETE', API + '/terminees');
      afficherErreurs({});
      await rafraichir();
      var nombre = donnees && typeof donnees.supprimees === 'number' ? donnees.supprimees : 0;
      afficherStatut(nombre > 0
        ? nombre + ' tâche(s) terminée(s) supprimée(s).'
        : 'Aucune tâche terminée à supprimer.');
      elements.boutonEffacer.focus();
    } catch (erreur) {
      afficherErreurs(erreursDe(erreur));
    } finally {
      elements.boutonEffacer.disabled = false;
    }
  }

  function reinitialiserFormulaire() {
    elements.formulaire.reset();
    idEnModification = null;
    elements.boutonValider.textContent = 'Ajouter la tâche';
    elements.boutonAnnuler.hidden = true;
  }

  function demarrerModification(tache) {
    idEnModification = tache.id;
    elements.titre.value = tache.titre;
    elements.description.value = tache.description;
    elements.dateLimite.value = tache.dateLimite;
    elements.boutonValider.textContent = 'Enregistrer la modification';
    elements.boutonAnnuler.hidden = false;
    afficherErreurs({});
    effacerStatut();
    elements.titre.focus();
  }

  async function soumettreFormulaire(evenement) {
    evenement.preventDefault();
    effacerStatut();
    var donnees = {
      titre: elements.titre.value,
      description: elements.description.value,
      dateLimite: elements.dateLimite.value
    };

    /* Validation client : retour immédiat, la validation serveur reste la référence. */
    if (!donnees.titre.trim()) {
      afficherErreurs({ titre: 'Le titre est obligatoire.' });
      elements.titre.focus();
      return;
    }
    if (donnees.dateLimite && !/^\d{4}-\d{2}-\d{2}$/.test(donnees.dateLimite)) {
      afficherErreurs({ dateLimite: 'La date limite doit être au format AAAA-MM-JJ.' });
      elements.dateLimite.focus();
      return;
    }

    elements.boutonValider.disabled = true;
    try {
      if (idEnModification === null) {
        await requete('POST', API, donnees);
      } else {
        await requete('PUT', API + '/' + encodeURIComponent(idEnModification), donnees);
      }
      afficherErreurs({});
      reinitialiserFormulaire();
      await rafraichir();
    } catch (erreur) {
      afficherErreurs(erreursDe(erreur));
    } finally {
      elements.boutonValider.disabled = false;
    }
  }

  /* Thème clair/sombre : simple préférence locale, sans interaction avec l'API. */
  function initialiserTheme() {
    var theme = 'light';
    try {
      if (localStorage.getItem('tp3.theme') === 'dark') theme = 'dark';
    } catch (erreur) {
      theme = 'light';
    }

    function appliquer(valeur) {
      document.documentElement.dataset.theme = valeur;
      elements.boutonTheme.textContent = valeur === 'dark' ? '☀️' : '🌙';
      elements.boutonTheme.setAttribute('aria-label',
        valeur === 'dark' ? 'Activer le thème clair' : 'Activer le thème sombre');
    }

    appliquer(theme);
    elements.boutonTheme.addEventListener('click', function () {
      theme = theme === 'dark' ? 'light' : 'dark';
      appliquer(theme);
      try {
        localStorage.setItem('tp3.theme', theme);
      } catch (erreur) {
        /* Le thème reste actif pour cette session même sans stockage. */
      }
    });
  }

  function initialiser() {
    initialiserTheme();
    elements.formulaire.addEventListener('submit', soumettreFormulaire);
    elements.boutonAnnuler.addEventListener('click', function () {
      reinitialiserFormulaire();
      afficherErreurs({});
      effacerStatut();
    });
    elements.recherche.addEventListener('input', function () {
      effacerStatut();
      clearTimeout(minuteurRecherche);
      minuteurRecherche = setTimeout(rafraichir, 200);
    });
    elements.tri.addEventListener('change', function () {
      tri = elements.tri.value;
      rafraichir();
    });
    elements.ordre.addEventListener('change', function () {
      ordre = elements.ordre.value;
      rafraichir();
    });
    elements.boutonEffacer.addEventListener('click', effacerTerminees);
    elements.filtres.forEach(function (boutonFiltre) {
      boutonFiltre.addEventListener('click', function () {
        filtre = boutonFiltre.dataset.filtre;
        rafraichir();
      });
    });
    rafraichir();
  }

  initialiser();
})();
