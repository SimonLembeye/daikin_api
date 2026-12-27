"""Historique de la pompe à chaleur : enregistre les mesures et prépare les courbes.

La collecte démarre toute seule avec l'appli web sous gunicorn (voir hello.py), sans cron. On peut
aussi faire un relevé à la main : `python3 historique.py`. Lecture seule côté pompe.

Les commandes envoyées par l'appli sont notées au moment où elles partent (table `evenements`) : entre
deux relevés, plusieurs changements de suite passeraient sinon inaperçus. Les relevés complètent la
liste avec les changements faits ailleurs, par exemple sur la télécommande de la pompe.

Deux sources de mesures, car elles n'ont pas la même profondeur :
  - `mesures` : températures, consignes et états au moment du passage. L'historique commence au
    premier lancement ;
  - `consommations` : compteurs tenus par la pompe elle-même (par 2 h, par jour, par mois). Elle
    garde 24 mois, l'historique mensuel est donc disponible dès le premier passage.
Ne dépend que de la bibliothèque standard.
"""
import calendar
import datetime
import json
import os
import sqlite3
import threading
import time
import urllib.request

# Les compteurs de la pompe sont à l'heure locale, le serveur peut être en UTC
os.environ["TZ"] = "Europe/Paris"
time.tzset()

APPLI = os.environ.get("APPLI_PAC", "http://127.0.0.1:5000")
BASE = os.environ.get(
    "HISTORIQUE_BASE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "historique.db"),
)
PAS = 300  # secondes entre deux mesures

SCHEMA = """
CREATE TABLE IF NOT EXISTS mesures (
    instant INTEGER PRIMARY KEY,  -- secondes Unix, arrondies à 5 min : pas de doublon possible
    joignable INTEGER NOT NULL,   -- 0 : la pompe ou l'appli n'a pas répondu
    exterieur REAL, depart REAL, ballon REAL, consigne REAL, decalage REAL,
    chauffage INTEGER, ballon_marche INTEGER, puissant INTEGER, erreur INTEGER, alertes TEXT
);
CREATE TABLE IF NOT EXISTS consommations (
    poste TEXT NOT NULL,          -- chauffage ou ballon
    pas TEXT NOT NULL,            -- 2h, jour ou mois
    debut TEXT NOT NULL,          -- heure locale, AAAA-MM-JJTHH
    kwh REAL NOT NULL,
    PRIMARY KEY (poste, pas, debut)
);
CREATE TABLE IF NOT EXISTS evenements (
    instant REAL NOT NULL,        -- secondes Unix, au moment de la commande
    colonne TEXT,                 -- colonne de mesures concernée ; NULL : événement décrit par texte
    avant REAL, apres REAL, texte TEXT,
    auteur TEXT NOT NULL          -- appli ou pilotage automatique
);
"""
# colonne -> clé dans /data
CHAMPS = {
    "exterieur": "outdoor_temperature",
    "depart": "leaving_water_temperature",
    "ballon": "tank_temperature",
    "consigne": "tank_temperature_target",
    "decalage": "offset_leaving_temperature",
    "chauffage": "heater_power_state",
    "ballon_marche": "tank_power_state",
    "puissant": "tank_powerful_state",
    "erreur": "error_state",
}
TEMPERATURES = ["exterieur", "depart", "ballon", "consigne"]


def ouvrir():
    base = sqlite3.connect(BASE, timeout=10)
    base.row_factory = sqlite3.Row
    base.executescript(SCHEMA)
    return base


# ---------------------------- Enregistrement ----------------------------


def decoder_consommation(brut, maintenant):
    """Traduit les compteurs Daikin en (pas, début, kWh).

    D : 12 tranches de 2 h d'hier puis d'aujourd'hui ; W : 7 jours de la semaine passée (dès lundi)
    puis de celle en cours ; M : 12 mois de l'an passé puis de cette année. L'avenir vaut null : s'il
    contient une valeur, la pompe n'a pas encore changé de jour et on n'enregistre pas la série.
    """
    if isinstance(brut, str):
        brut = json.loads(brut)
    series = brut["Electrical"]["Heating"]
    jour = maintenant.date()
    lundi = jour - datetime.timedelta(days=jour.weekday() + 7)
    hier = jour - datetime.timedelta(days=1)
    plans = {
        "D": ("2h", 12 + maintenant.hour // 2, lambda i: f"{hier + datetime.timedelta(days=i // 12)}T{i % 12 * 2:02}"),
        "W": ("jour", 7 + jour.weekday(), lambda i: f"{lundi + datetime.timedelta(days=i)}T00"),
        "M": ("mois", 11 + jour.month, lambda i: f"{jour.year - 1 + i // 12}-{i % 12 + 1:02}-01T00"),
    }
    lignes = []
    for cle, (pas, courant, debut) in plans.items():
        valeurs = series.get(cle, [])
        # M remplit les mois à venir avec null ou 0 selon les modèles
        futur = [v for v in valeurs[courant + 1 :] if v]
        if futur or (cle == "W" and valeurs[courant] is None):
            continue
        lignes += [(pas, debut(i), v) for i, v in enumerate(valeurs[: courant + 1]) if v is not None]
    return lignes


def lire_appli():
    with urllib.request.urlopen(APPLI + "/data", timeout=40) as reponse:
        return json.loads(reponse.read().decode("utf8"))


def enregistrer(lire=lire_appli):
    instant = int(time.time()) // PAS * PAS
    base = ouvrir()
    try:
        _enregistrer(base, instant, lire)
    finally:
        base.close()


def _enregistrer(base, instant, lire):
    # Réserve l'instant : si gunicorn a plusieurs processus, un seul interroge la pompe. La ligne
    # reste à « injoignable » si la lecture échoue.
    with base:
        reserve = base.execute("INSERT OR IGNORE INTO mesures (instant, joignable) VALUES (?, 0)", (instant,))
    if not reserve.rowcount:
        return
    try:
        donnees = lire()
        valeurs = {colonne: donnees[cle] for colonne, cle in CHAMPS.items()}
        valeurs["alertes"] = ", ".join(donnees.get("alerts", []))
    except Exception as erreur:  # panne réseau, pompe muette, réponse incomplète…
        print(f"{time.strftime('%d/%m %H:%M')} pompe injoignable : {erreur!r}", flush=True)
        return
    with base:
        base.execute(
            f"INSERT OR REPLACE INTO mesures (instant, joignable, {', '.join(valeurs)})"
            f" VALUES (?, 1, {', '.join('?' * len(valeurs))})",
            [instant, *valeurs.values()],
        )
        maintenant = datetime.datetime.now()
        for poste, cle in (("chauffage", "heater_power_consumption"), ("ballon", "tank_power_consumption")):
            try:
                lignes = decoder_consommation(donnees[cle], maintenant)
            except (ValueError, KeyError, TypeError, IndexError) as erreur:
                print(f"{time.strftime('%d/%m %H:%M')} compteur {poste} illisible : {erreur!r}")
                continue
            base.executemany(
                "INSERT OR REPLACE INTO consommations VALUES (?, ?, ?, ?)",
                [(poste, *ligne) for ligne in lignes],
            )


def noter(colonne=None, avant=None, apres=None, texte=None, auteur="appli", instant=None):
    """Note une commande envoyée à la pompe. Ne fait jamais échouer la commande elle-même."""
    # Comme les relevés, seulement sur le serveur ; et une commande qui ne change rien n'est pas notée
    if _collecte["pid"] != os.getpid() or (colonne and avant == apres):
        return
    try:
        base = ouvrir()
        try:
            with base:
                base.execute(
                    "INSERT INTO evenements VALUES (?, ?, ?, ?, ?, ?)",
                    (instant or time.time(), colonne, avant, apres, texte, auteur),
                )
        finally:
            base.close()
    except (sqlite3.Error, OSError) as erreur:
        print(f"{time.strftime('%d/%m %H:%M')} événement non noté : {erreur!r}", flush=True)


_collecte = {"pid": None}


def demarrer_collecte(lire):
    """Lance un relevé toutes les 5 minutes en tâche de fond. Sans effet si elle tourne déjà."""
    # Un processus créé par fork n'hérite pas des tâches de fond de son parent, d'où le pid
    if _collecte["pid"] == os.getpid():
        return
    _collecte["pid"] = os.getpid()

    def boucle():
        while True:
            try:
                enregistrer(lire)
            except Exception as erreur:  # disque plein, base occupée… : on retente au relevé suivant
                print(f"{time.strftime('%d/%m %H:%M')} relevé non enregistré : {erreur!r}", flush=True)
            time.sleep(PAS - time.time() % PAS + 1)

    threading.Thread(target=boucle, name="historique", daemon=True).start()


# ------------------------------ Consultation ------------------------------


def bornes(periode, recul, maintenant):
    """Début et fin de l'heure, du jour, de la semaine, du mois ou de l'année demandés."""
    minuit = maintenant.replace(hour=0, minute=0, second=0, microsecond=0)
    if periode == "heure":
        debut = maintenant.replace(minute=0, second=0, microsecond=0) - datetime.timedelta(hours=recul)
        return debut, debut + datetime.timedelta(hours=1)
    if periode == "jour":
        debut = minuit - datetime.timedelta(days=recul)
        return debut, debut + datetime.timedelta(days=1)
    if periode == "semaine":
        debut = minuit - datetime.timedelta(days=minuit.weekday() + 7 * recul)
        return debut, debut + datetime.timedelta(days=7)
    if periode == "mois":
        mois = minuit.year * 12 + minuit.month - 1 - recul
        debut = minuit.replace(year=mois // 12, month=mois % 12 + 1, day=1)
        return debut, debut + datetime.timedelta(days=calendar.monthrange(debut.year, debut.month)[1])
    debut = minuit.replace(year=minuit.year - recul, month=1, day=1)
    return debut, debut.replace(year=debut.year + 1)


# période -> (secondes par point de courbe, pas des compteurs)
FINESSE = {
    "heure": (300, None),
    "jour": (300, "2h"),
    "semaine": (3600, "jour"),
    "mois": (3 * 3600, "jour"),
    "annee": (24 * 3600, "mois"),
}


def journal(lignes, commandes=()):
    """Changements d'état et de réglage, le plus récent en premier.

    `lignes` : les relevés ; `commandes` : ce que l'appli a noté en l'envoyant.
    """
    libelles = {
        "joignable": ("Pompe injoignable", "Pompe de nouveau joignable"),
        "chauffage": ("Chauffage arrêté", "Chauffage démarré"),
        "ballon_marche": ("Ballon arrêté", "Ballon démarré"),
        "puissant": ("Mode puissant arrêté", "Mode puissant démarré"),
        "erreur": ("Fin de l'erreur", "Erreur signalée par la pompe"),
    }
    nombre = lambda v: f"{v:g}".replace(".", ",")

    def decrire(colonne, avant, valeur):
        if colonne in libelles:
            return libelles[colonne][int(valeur)]
        if colonne == "alertes":
            return f"Alerte : {valeur}" if valeur else "Fin de l'alerte"
        nom, unite = ("Consigne du ballon", " °C") if colonne == "consigne" else ("Décalage du chauffage", "")
        return f"{nom} : {nombre(avant)} → {nombre(valeur)}{unite}"

    def deja_note(colonne, valeur, instant):
        # Un relevé porte l'heure de son créneau de 5 min mais peut être lu plus tard (démarrage de
        # l'appli) : il montre alors une commande notée juste après son heure
        return any(
            c["colonne"] == colonne and c["apres"] == valeur and instant <= c["instant"] < instant + PAS
            for c in commandes
        )

    evenements, connu = [], {}
    for ligne in sorted([*lignes, *commandes], key=lambda x: x["instant"]):
        if "auteur" in ligne.keys():
            texte = ligne["texte"]
            if ligne["colonne"]:
                texte = decrire(ligne["colonne"], ligne["avant"], ligne["apres"])
                connu[ligne["colonne"]] = ligne["apres"]
            evenements.append({"instant": ligne["instant"], "texte": f"{texte} ({ligne['auteur']})"})
            continue
        for colonne in (*libelles, "consigne", "decalage", "alertes"):
            valeur = ligne[colonne]
            if valeur is None:
                continue
            avant = connu.get(colonne)
            connu[colonne] = valeur
            if avant is None or avant == valeur or deja_note(colonne, valeur, ligne["instant"]):
                continue
            evenements.append({"instant": ligne["instant"], "texte": decrire(colonne, avant, valeur)})
    return evenements[::-1]


def consulter(periode, recul):
    debut, fin = bornes(periode, recul, datetime.datetime.now())
    d, f = int(debut.timestamp()), int(fin.timestamp())
    finesse, pas = FINESSE[periode]
    base = ouvrir()
    moyennes = ", ".join(f"ROUND(AVG({c}), 1) AS {c}" for c in TEMPERATURES)
    points = base.execute(
        f"SELECT ? + (instant - ?) / ? * ? AS t, {moyennes} FROM mesures"
        " WHERE instant >= ? AND instant < ? AND joignable = 1 GROUP BY t ORDER BY t",
        (d, d, finesse, finesse, d, f),
    ).fetchall()
    colonnes = [*TEMPERATURES, "decalage"]
    extremes = ", ".join(f"MIN({c}) {c}_min, ROUND(AVG({c}), 1) {c}_moy, MAX({c}) {c}_max" for c in colonnes)
    bilan = base.execute(
        f"SELECT COUNT(*) n, {extremes} FROM mesures WHERE instant >= ? AND instant < ? AND joignable = 1", (d, f)
    ).fetchone()
    etats = "instant, joignable, chauffage, ballon_marche, puissant, erreur, consigne, decalage, alertes"
    # La dernière mesure d'avant la période sert de point de comparaison
    lignes = base.execute(
        f"SELECT {etats} FROM mesures WHERE instant >= (SELECT COALESCE(MAX(instant), 0) FROM mesures"
        " WHERE instant < ? AND joignable = 1) AND instant < ? ORDER BY instant",
        (d, f),
    ).fetchall()
    commandes = base.execute(
        "SELECT * FROM evenements WHERE instant >= ? AND instant < ? ORDER BY instant",
        (lignes[0]["instant"] if lignes else d, f),
    ).fetchall()
    conso = {}
    if pas:
        for ligne in base.execute(
            "SELECT * FROM consommations WHERE pas = ? AND debut >= ? AND debut < ? ORDER BY debut",
            (pas, debut.strftime("%Y-%m-%dT%H"), fin.strftime("%Y-%m-%dT%H")),
        ):
            conso.setdefault(ligne["debut"], {})[ligne["poste"]] = ligne["kwh"]
    mesures = base.execute("SELECT MIN(instant) a, MAX(instant) b FROM mesures WHERE joignable = 1").fetchone()
    base.close()
    return {
        "periode": periode,
        "debut": d,
        "fin": f,
        "finesse": finesse,
        "points": [dict(p) for p in points],
        "bilan": dict(bilan) if bilan["n"] else None,
        "journal": [e for e in journal(lignes, commandes) if e["instant"] >= d][:200],
        "pas": pas,
        "consommations": [{"debut": c, **v} for c, v in conso.items()],
        "premiere": mesures["a"],
        "derniere": mesures["b"],
    }


def export_csv():
    """Toutes les mesures, au format attendu par Excel en français."""
    base = ouvrir()
    curseur = base.execute("SELECT * FROM mesures ORDER BY instant")
    noms = [c[0] for c in curseur.description]
    yield "\ufeffdate;" + ";".join(noms[1:]) + "\r\n"
    for ligne in curseur:
        valeurs = ["" if v is None else str(v).replace(".", ",") for v in list(ligne)[1:]]
        yield time.strftime("%d/%m/%Y %H:%M", time.localtime(ligne["instant"])) + ";" + ";".join(valeurs) + "\r\n"
    base.close()


if __name__ == "__main__":
    enregistrer()
