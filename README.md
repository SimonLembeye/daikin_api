# Framboise

Petite application web pour suivre et piloter une pompe à chaleur **Daikin Altherma** depuis la maison,
sur ordinateur ou téléphone. Elle dialogue directement avec l'adaptateur réseau de la pompe, sans passer
par le cloud Daikin. « Framboise » est le nom donné à la pompe.

> **Attention :** l'adresse de la pompe est écrite dans `hello.py`. Lancée depuis le réseau de la maison,
> l'application pilote la vraie machine. Pour essayer sans risque, utiliser la [démo](#essayer-sans-risque).

## Ce qu'elle fait

- **Accueil (`/`)** : températures, états et erreurs ; marche/arrêt du chauffage, du ballon et du mode
  puissant ; décalage de la température d'eau de chauffage ; consigne du ballon.
- **Eau chaude (`/eau-chaude`)** : chauffe le ballon pendant les 3 heures les plus douces de la journée,
  d'après la météo. Les deux consignes (pendant le créneau, le reste du temps) se règlent sur la page. Le
  pilotage est arrêté tant qu'on ne l'a pas activé.
- **Historique (`/historique`)** : courbes de température, consommations, événements et export pour Excel.
- **Pannes** : si la pompe ne répond plus, l'application l'affiche et se reconnecte seule à son retour.

## Essayer sans risque

La démo remplace la pompe par un simulateur. Elle n'envoie rien à la vraie machine.

```bash
python3 -m venv venv
venv/bin/pip install Flask==3.1.0 dpath==2.2.0 websocket-client==1.8.0 websockets==15.0.1
venv/bin/python essais/demo.py
```

Ouvrir http://127.0.0.1:5055 et vérifier, en bas de la page, « Adaptateur : FAUSSE ».
`/demo/eteindre` et `/demo/allumer` simulent une panne.

Lancer les tests (quelques secondes) :

```bash
venv/bin/python -m unittest discover essais
```

## Organisation du code

| Fichier | Rôle |
|---|---|
| `hello.py` | application Flask : pages, commandes, démarrage des tâches de fond |
| `heat_pump.py` | dialogue avec la pompe, délais et reconnexion |
| `eau_chaude.py` | choix du créneau selon la météo et pilotage de la consigne du ballon |
| `historique.py` | relevés, événements et données des courbes (SQLite) |
| `templates/`, `static/` | pages, styles et scripts, sans bibliothèque externe |
| `essais/` | fausse pompe, démo et tests |
| `wsgi.py` | point d'entrée pour gunicorn |
| `fill_db.py`, `init_db.py`, `helpers_db.py`, `schema.sql` | premier essai d'historique (2022), remplacé par `historique.py` |

## Adresses

| Adresse | Méthode | Effet |
|---|---|---|
| `/`, `/eau-chaude`, `/historique` | GET | pages |
| `/data` | GET | état complet de la pompe, en JSON |
| `/historique/donnees?periode=jour&recul=0` | GET | données des courbes ; `periode` : `heure`, `jour`, `semaine`, `mois`, `annee` |
| `/historique/export.csv` | GET | toutes les mesures |
| `/startstopheater/<true\|false>` | GET | **commande** : chauffage |
| `/startstoptank/<true\|false>` | GET | **commande** : ballon |
| `/startstoptankpowerfull/<true\|false>` | GET | **commande** : mode puissant |
| `/offset/<valeur>` | GET | **commande** : décalage de la température d'eau |
| `/tanktemperature/<valeur>` | GET | **commande** : consigne du ballon |
| `/eau-chaude/activer`, `/eau-chaude/desactiver` | POST | **commande** : pilotage automatique |
| `/eau-chaude/consigne` | POST | **commande** : `periode` (`haute` ou `basse`) et `valeur` (30 à 60 °C) |

Les commandes en GET agissent dès qu'on ouvre l'adresse. Si la pompe est injoignable, la réponse est un code 503.

## Données enregistrées

Ces fichiers sont créés à côté du code et ne sont pas versionnés :

- `historique.db` : un relevé toutes les 5 minutes, les compteurs de la pompe et les événements.
- `eau_chaude_etat.json` : pilotage activé ou non, consignes choisies et créneau du jour.

Un événement est noté dès qu'une commande de l'application change un réglage. Un changement fait ailleurs, par
exemple sur la télécommande, est déduit du relevé suivant : plusieurs changements en moins de 5 minutes peuvent
donc n'en laisser qu'un.

## Installation sur un serveur

Il faut Python 3 sous Linux ou macOS, sur le même réseau que la pompe.

```bash
python3 -m venv venv
venv/bin/pip install Flask==3.1.0 dpath==2.2.0 websocket-client==1.8.0 gunicorn==23.0.0
venv/bin/gunicorn --bind 0.0.0.0:5000 wsgi:application
```

Les relevés et le pilotage ne tournent que sous gunicorn. `requirements.txt` date de 2022 et contient des
paquets inutilisés : préférer les versions ci-dessus, qui sont celles du serveur.

Pour un démarrage automatique, déclarer cette commande dans un service systemd. La mise à jour du serveur
existant a ses particularités, décrites dans [AGENTS.md](AGENTS.md#mettre-à-jour-le-serveur).

## Sécurité

L'application n'a **ni compte ni mot de passe** : toute personne connectée au réseau peut piloter la pompe. Ne
pas l'exposer sur Internet.

Une consigne basse peut laisser l'eau du ballon à une température favorable aux légionelles. Vérifier que le
cycle anti-légionelles de la pompe est actif avant d'utiliser le pilotage.
