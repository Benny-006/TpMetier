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
    compteur: document.getElementById('compteur'),
    filtres: Array.prototype.slice.call(document.querySelectorAll('.bouton.filtre'))
  };

  var filtre = 'toutes';
  var idEnModification = null;

  function afficherErreurs(donnees) {
    if (typeof donnees === 'string') {
      elements.erreurs.textContent = donnees;
    } else if (donnees && typeof donnees === 'object') {
      elements.erreurs.textContent = Object.keys(donnees).map(function (cle) {
        return donnees[cle];
      }).join(' ');
    } else {
      elements.erreurs.textContent = '';
    }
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
      try {
        await requete('PATCH', API + '/' + encodeURIComponent(identifiant) + '/terminee',
          { terminee: caseTerminee.checked });
        afficherErreurs({});
        await rafraichir();
        restaurerFocus(identifiant, 'input[type="checkbox"]');
      } catch (erreur) {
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
    elements.etatVide.textContent = compteurs.toutes === 0
      ? 'Aucune tâche. Ajoutez-en une avec le formulaire.'
      : 'Aucune tâche pour ce filtre.';

    elements.compteur.textContent = compteurs.toutes + ' tâche(s) · ' +
      compteurs.aFaire + ' à faire · ' + compteurs.terminees + ' terminée(s)';

    elements.filtres.forEach(function (boutonFiltre) {
      boutonFiltre.setAttribute('aria-pressed', String(boutonFiltre.dataset.filtre === filtre));
    });
  }

  /* Après un rendu, les éléments sont remplacés : le focus clavier doit être restauré. */
  function restaurerFocus(identifiant, selecteur) {
    var candidats = elements.liste.querySelectorAll(selecteur);
    for (var i = 0; i < candidats.length; i++) {
      var element = candidats[i].closest('.tache');
      if (element && element.dataset.id === identifiant) {
        candidats[i].focus();
        return;
      }
    }
  }

  async function rafraichir() {
    elements.liste.setAttribute('aria-busy', 'true');
    try {
      var donnees = await requete('GET', API + '?filtre=' + encodeURIComponent(filtre));
      rendu(donnees.taches || [], donnees.compteurs || { toutes: 0, aFaire: 0, terminees: 0 });
    } catch (erreur) {
      afficherErreurs(erreursDe(erreur));
    } finally {
      elements.liste.removeAttribute('aria-busy');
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
    elements.titre.focus();
  }

  async function soumettreFormulaire(evenement) {
    evenement.preventDefault();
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

  function initialiser() {
    elements.formulaire.addEventListener('submit', soumettreFormulaire);
    elements.boutonAnnuler.addEventListener('click', function () {
      reinitialiserFormulaire();
      afficherErreurs({});
    });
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
