# Consignes pour les agents

Application Flask qui pilote une vraie pompe à chaleur, dans une maison habitée. Une erreur peut couper le
chauffage ou l'eau chaude de quelqu'un. Lire d'abord le [README](README.md) : fonctions, fichiers, adresses.

Les utilisateurs parlent français : interface, réponses et documentation en français.

## Règles impératives

1. **Ne jamais lancer `hello.py`, `flask run`, `gunicorn`, `heat_pump.py` ou `fill_db.py` pour essayer.**
   L'adresse de la vraie pompe est dans le code. `python3 heat_pump.py` allume le chauffage et le ballon, remet
   le décalage à 0 et la consigne à 50 °C. Utiliser `essais/demo.py` et les tests.
2. **Sur la vraie application, lire seulement**, sauf demande explicite : `/`, `/data`, `/eau-chaude`,
   `/historique`. Toutes les adresses marquées « commande » dans le README agissent aussitôt, même en GET :
   ne pas les ouvrir et ne pas parcourir le site avec un robot. Éviter `/read_database`, qui échoue et crée une
   base vide.
3. **Avant de cliquer dans un navigateur**, vérifier que le bas de l'accueil affiche « Adaptateur : FAUSSE ».
   Avec « BRP069A62 », c'est la vraie pompe.
4. **Le dépôt est public.** N'y écrire ni mot de passe, ni compte ou adresse du serveur, ni donnée personnelle.
   Ne pas versionner `historique.db` ni `eau_chaude_etat.json`.
5. **Ne pas déployer sans accord.** Le redémarrage demande le mot de passe administrateur : préparer la
   commande et laisser l'utilisateur la lancer.

## Vérifier une modification

```bash
venv/bin/python -m unittest discover essais   # installation du venv : voir le README
venv/bin/python essais/demo.py                # puis http://127.0.0.1:5055
```

Tester aussi l'affichage à la largeur d'un téléphone (375 px). Une nouvelle lecture sur la pompe doit être
ajoutée à `VALEURS` dans `essais/fausse_pompe.py`. Le simulateur accepte tout : il ne prouve pas que la vraie
pompe connaît cette donnée. Le vérifier par une lecture seule, car une valeur absente rend `/data`
indisponible (503) et arrête les relevés.

## Ce qu'il faut savoir avant de modifier

**Connexion (`heat_pump.py`)**
- Une seule connexion websocket par processus, ouverte à la première demande. Un verrou fait passer les
  échanges un par un, sinon les réponses se mélangent.
- Après un échec, la connexion est jetée puis l'échange retenté une fois. Une réponse en retard ne doit jamais
  être lue comme la réponse suivante.
- `TIMEOUT × ATTEMPTS`, connexion comprise, doit rester sous les 30 s après lesquelles gunicorn tue le processus.
- Une panne lève `HeatPumpUnavailable`, que `hello.py` transforme en 503.

**Tâches de fond**
- Relevés et pilotage ne démarrent que sous gunicorn (`start_background_tasks`), pour qu'un essai sur un autre
  poste n'agisse pas. La démo les lance elle-même.
- Ils sont liés au numéro de processus, car les fils d'exécution ne survivent pas à un `fork`.

**Eau chaude (`eau_chaude.py`)**
- On ne change que la consigne ; la pompe décide seule de chauffer. Ne pas utiliser le mode puissant, qui peut
  faire appel à la résistance électrique.
- La consigne n'est écrite qu'au changement de période, pour respecter un réglage fait à la main entre-temps.
- L'arrêt du pilotage remet la consigne d'avant l'activation, sauf si quelqu'un l'a changée depuis.
- Modifier l'état seulement par `modifier_etat()` (verrou et écriture atomique). `resume()` n'écrit rien.
- L'hystérésis de 5 °C est une supposition, utilisée pour l'affichage seulement.

**Historique (`historique.py`)**
- Toute nouvelle commande doit être notée : `send_and_log()` dans `hello.py`, ou `historique.noter()`. Une
  erreur d'enregistrement ne doit jamais faire échouer la commande.
- `journal()` fusionne commandes et relevés sans doublon. Un relevé porte l'heure de son créneau de 5 minutes,
  parfois antérieure à sa lecture : d'où `deja_note()`.
- La base du serveur contient de vraies données. Faire évoluer le schéma sans rien supprimer, et essayer sur
  une copie.
- Les compteurs de la pompe sont en kWh entiers. Celui du chauffage paraît anormalement bas ; la cause n'est
  pas connue.

**Interface**
- Pas de bibliothèque externe ni de CDN : la page doit s'afficher sans Internet.
- Couleurs définies en tête de `static/style.css`, inspirées de Daikin. Ne pas ajouter leur logo.

## Style

- `heat_pump.py` et `hello.py` sont surtout en anglais, `eau_chaude.py`, `historique.py` et `essais/` en
  français : garder la langue du fichier. Les commentaires expliquent le pourquoi.
- `eau_chaude.py` et `historique.py` n'utilisent que la bibliothèque standard. Ne pas ajouter de dépendance sans
  raison : il faudrait aussi l'installer sur le serveur.
- Messages de commit en anglais : `new:`, `fix:` ou `chg:`.
- D'autres agents peuvent travailler dans le même dossier : regarder `git status` avant de commencer et ne
  versionner que ses propres changements.

## Mettre à jour le serveur

Le service systemd s'appelle `flaskapp`. À savoir :

- **Le dossier du serveur n'est pas un clone Git** : `git pull` n'y marche pas.
- **Ne pas y copier `wsgi.py`.** Le service lance `wsgi:app`, alors que celui du dépôt expose `application`.
- Les fichiers appartiennent à `root` : les remplacer demande `sudo`.
- Garder `venv`, `historique.db` et `eau_chaude_etat.json`.

Marche à suivre :

1. Vérifier que le commit à installer est bien le dernier de `origin/master`, et que les fichiers du serveur
   correspondent à la version précédente. Sinon, quelqu'un les a modifiés sur place : demander.
2. Déposer les nouveaux fichiers dans un dossier à part, avec un script qui sauvegarde les anciens, copie les
   nouveaux avec les mêmes droits, redémarre le service, puis remet l'ancienne version si `/` ne répond ni 200
   ni 503. Les dossiers `maj-framboise-*` du compte du serveur contiennent des exemples.
3. Essayer le script sur une copie de l'application, en cas de succès et d'échec, sans supprimer de fichier.
4. Donner la commande `sudo bash …/installer.sh` à l'utilisateur, avec celle du retour en arrière.
5. Après l'installation, contrôler en lecture seule : service actif, fichiers identiques, `/data` en 200,
   pilotage dans le même état qu'avant, nouveau relevé dans l'historique.

## Points connus, non corrigés

- gunicorn tourne avec un seul processus qui traite une demande à la fois. Un blocage de 30 s a été constaté le
  27/12/2026. Hypothèse non vérifiée : un navigateur garde une connexion ouverte sans rien demander. Piste :
  `--threads 4`.
- Les commandes historiques sont en GET. Les passer en POST serait plus sûr, après avoir vérifié que la
  domotique de la maison ne les appelle pas.
- `/read_database`, `fill_db.py`, `init_db.py`, `helpers_db.py` et `schema.sql` sont des restes de 2022.
- `requirements.txt` ne correspond pas aux versions du serveur, et deux fichiers `__pycache__` sont versionnés.
- La plage de consigne (30 à 60 °C) et celle du décalage (−10 à +10) n'ont pas été vérifiées dans la notice.
