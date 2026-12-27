"""Chauffe le ballon d'eau chaude au moment le plus doux de la journée.

Principe : la pompe à chaleur garde toujours la main sur le chauffage du ballon, on ne change que
sa consigne.
  - pendant les 3 heures les plus douces de la journée : consigne haute, le ballon se remplit ;
  - le reste du temps : consigne basse, qui sert de filet de sécurité. Si la maison tire beaucoup
    d'eau, la pompe relance d'elle-même le ballon, à n'importe quelle heure.
La pompe relance quand le ballon passe sous la consigne moins l'hystérésis (réglée sur la pompe).
Le mode puissant n'est pas utilisé : il peut faire appel à la résistance électrique.

La consigne n'est écrite qu'aux changements de période : un réglage fait à la main entre-temps est
donc conservé jusqu'au changement suivant.

Le pilotage est arrêté au départ. Le bouton de la page « Eau chaude » le met en marche ou l'arrête ; ce
choix est gardé sur le disque et survit à un redémarrage. L'appli web fait tourner la boucle sous
gunicorn (voir hello.py), sans cron. `python3 eau_chaude.py` affiche la décision sans rien envoyer.
"""
import contextlib
import fcntl
import json
import os
import threading
import time
import urllib.request

import historique

# Le créneau de secours est à l'heure locale, le serveur peut être en UTC
os.environ["TZ"] = "Europe/Paris"
time.tzset()

METEO = os.environ.get(
    "API_METEO",
    "https://api.open-meteo.com/v1/forecast?latitude=45.045&longitude=5.706"
    "&hourly=temperature_2m&timezone=Europe%2FParis&forecast_days=1&timeformat=unixtime",
)
ETAT = os.environ.get(
    "EAU_CHAUDE_ETAT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "eau_chaude_etat.json"),
)

# Consignes de départ, en °C ; celles choisies sur la page « Eau chaude » sont gardées dans l'état
CONSIGNES = {"haute": 54.0, "basse": 45.0}  # pendant le créneau le plus doux / le reste du temps
CONSIGNE_MIN, CONSIGNE_MAX = 30.0, 60.0
HYSTERESIS = 5.0  # °C, valeur supposée : sert à l'affichage, le vrai réglage est sur la pompe
DUREE = 3  # heures
PREMIERE_HEURE, DERNIERE_HEURE = 9, 20  # le créneau reste entre 9 h et 20 h
SECOURS = 13  # début du créneau si la météo ne répond pas
ATTENTE = 60  # secondes entre deux vérifications


def lire_json(url):
    with urllib.request.urlopen(url, timeout=10) as reponse:
        return json.loads(reponse.read().decode("utf8"))


def meilleur_creneau(meteo):
    """Renvoie (début, fin, température moyenne) des heures consécutives les plus douces."""
    heures = meteo["hourly"]["time"]
    temperatures = meteo["hourly"]["temperature_2m"]
    decalage = meteo["utc_offset_seconds"]
    choix = []
    for i in range(len(heures) - DUREE + 1):
        heure_locale = (heures[i] + decalage) // 3600 % 24
        valeurs = temperatures[i : i + DUREE]
        if None in valeurs or not PREMIERE_HEURE <= heure_locale <= DERNIERE_HEURE - DUREE:
            continue
        choix.append((sum(valeurs) / DUREE, -heures[i]))  # à égalité, le plus tôt
    moyenne, debut = max(choix)
    return -debut, -debut + DUREE * 3600, moyenne


def lire_etat():
    try:
        with open(ETAT) as fichier:
            return json.load(fichier)
    except (OSError, ValueError):
        return {}


@contextlib.contextmanager
def modifier_etat():
    """Donne l'état à modifier puis l'enregistre. Un seul processus gunicorn à la fois."""
    with open(ETAT + ".lock", "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        etat = lire_etat()
        avant = json.dumps(etat)
        yield etat
        if json.dumps(etat) != avant:
            with open(ETAT + ".tmp", "w") as fichier:
                json.dump(etat, fichier)
            os.replace(ETAT + ".tmp", ETAT)


def creneau_du_jour(etat, maintenant):
    """Le créneau est fixé une fois par jour, pour ne pas bouger avec les prévisions."""
    jour = time.strftime("%Y-%m-%d", time.localtime(maintenant))
    if etat.get("jour") != jour or "meteo" not in etat:
        try:
            meteo = lire_json(METEO)
            debut, fin, moyenne = meilleur_creneau(meteo)
            etat.update(jour=jour, debut=debut, fin=fin, temperature=round(moyenne, 1))
            etat.update(meteo=meteo, meteo_recue=maintenant)
        except (OSError, ValueError, KeyError, TypeError) as erreur:
            # Non mémorisé : la météo sera redemandée au prochain passage
            print(f"Météo indisponible ({erreur!r}), créneau de secours à {SECOURS} h")
            t = time.localtime(maintenant)
            debut = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, SECOURS, 0, 0, 0, 0, -1))
            return debut, debut + DUREE * 3600
    return etat["debut"], etat["fin"]


def resume():
    """Ce que montre la page web. Lecture seule : n'écrit ni sur le disque ni sur la pompe."""
    etat = lire_etat()
    maintenant = time.time()
    deja_recue = etat.get("meteo_recue")
    debut, fin = creneau_du_jour(etat, maintenant)
    # Une météo d'un autre jour n'a pas de sens sur la courbe : on est alors en créneau de secours
    a_jour = etat.get("debut") == debut
    meteo = etat["meteo"] if a_jour else None
    decalage = meteo["utc_offset_seconds"] if meteo else time.localtime(maintenant).tm_gmtoff
    heure = lambda t: round((t + decalage) % 86400 / 3600, 2)
    texte = lambda t, forme="%H:%M": time.strftime(forme, time.gmtime(t + decalage))
    return {
        "points": [
            {"heure": heure(t), "temperature": v}
            for t, v in zip(meteo["hourly"]["time"], meteo["hourly"]["temperature_2m"])
            if v is not None
        ] if meteo else [],
        "debut": heure(debut),
        "fin": heure(fin),
        "maintenant": heure(maintenant),
        "creneau": f"{texte(debut)} – {texte(fin)}",
        "jour": texte(maintenant, "%d/%m/%Y"),
        "temperature": etat["temperature"] if a_jour else None,
        "meteo_recue": texte(etat["meteo_recue"], "%d/%m à %H:%M") if a_jour else None,
        "apercu": etat.get("meteo_recue") != deja_recue,
        "haute": consigne_choisie(etat, "haute"),
        "basse": consigne_choisie(etat, "basse"),
        "mini": CONSIGNE_MIN,
        "maxi": CONSIGNE_MAX,
        "hysteresis": HYSTERESIS,
        "actif": etat.get("actif", False),
        "avant": etat.get("consigne_avant"),
        "a_remettre": etat.get("a_remettre"),
        "consigne": etat.get("consigne"),
        "consigne_envoyee": texte(etat["consigne_envoyee"], "%d/%m à %H:%M")
        if "consigne_envoyee" in etat else None,
    }


def consigne_choisie(etat, periode):
    return etat.get("consignes", {}).get(periode, CONSIGNES[periode])


def decision(etat, maintenant):
    """Renvoie la période en cours et la consigne qui lui correspond."""
    debut, fin = creneau_du_jour(etat, maintenant)
    periode = "haute" if debut <= maintenant < fin else "basse"
    return periode, consigne_choisie(etat, periode)


def regler(pompe, consigne, auteur="pilotage automatique"):
    """Écrit la consigne si besoin et vérifie que la pompe l'a prise."""
    avant = float(pompe.tank_temperature_value)
    if avant != consigne:
        pompe.set_tank_temperature(consigne)
        if float(pompe.tank_temperature_value) != consigne:
            raise ValueError("consigne non prise en compte par la pompe")
        historique.noter("consigne", avant, consigne, auteur=auteur)
    print(f"{time.strftime('%d/%m %H:%M')} consigne du ballon : {consigne} °C", flush=True)


def appliquer(etat, pompe):
    maintenant = time.time()
    periode, consigne = decision(etat, maintenant)
    if etat.get("periode") != periode:
        regler(pompe, consigne)
        etat.update(periode=periode, consigne=consigne, consigne_envoyee=maintenant)


def choisir_consigne(pompe, periode, valeur):
    """Garde la consigne choisie pour une période, jusqu'au prochain changement.

    Si le pilotage est en marche et que cette période est en cours, la pompe est réglée tout de suite.
    Si elle ne répond pas, l'erreur remonte et l'ancien choix est conservé.
    """
    if periode not in CONSIGNES or not CONSIGNE_MIN <= valeur <= CONSIGNE_MAX:
        raise ValueError(f"La consigne doit être entre {CONSIGNE_MIN:g} et {CONSIGNE_MAX:g} °C.")
    instant = time.time()
    with modifier_etat() as etat:
        choix = {p: consigne_choisie(etat, p) for p in CONSIGNES}
        avant = choix[periode]
        choix[periode] = valeur
        if choix["basse"] > choix["haute"]:
            raise ValueError("La consigne du créneau doit être au moins égale à celle du reste du temps.")
        etat["consignes"] = choix
        if etat.get("actif") and etat.get("periode") == periode:
            regler(pompe, valeur, auteur="appli")
            etat.update(consigne=valeur, consigne_envoyee=time.time())
    if avant != valeur:
        nom = {"haute": "pendant le créneau", "basse": "le reste du temps"}[periode]
        texte = f"Consigne choisie {nom} : {avant:g} → {valeur:g} °C".replace(".", ",")
        historique.noter(texte=texte, instant=instant)


def activer(pompe):
    """Met le pilotage en marche. Si la pompe ne répond pas, l'erreur remonte et rien n'est activé."""
    instant = time.time()
    with modifier_etat() as etat:
        if etat.get("actif"):
            return
        # Si la consigne d'avant n'a pas encore été remise, c'est toujours elle qu'il faudra remettre
        avant = etat.pop("a_remettre", None) or float(pompe.tank_temperature_value)
        etat.update(actif=True, consigne_avant=avant, periode=None)
        appliquer(etat, pompe)
    historique.noter(texte="Pilotage de l'eau chaude activé", instant=instant)


def remettre(etat, pompe):
    """Remet la consigne d'avant l'activation, sauf si quelqu'un l'a changée à la main depuis."""
    if float(pompe.tank_temperature_value) == etat.get("consigne"):
        regler(pompe, etat["a_remettre"])
        etat.update(consigne=etat["a_remettre"], consigne_envoyee=time.time())
    del etat["a_remettre"]


def desactiver(pompe):
    """Arrête le pilotage dans tous les cas ; si la pompe ne répond pas, la boucle finira le travail."""
    with modifier_etat() as etat:
        if not etat.get("actif"):
            return
        historique.noter(texte="Pilotage de l'eau chaude désactivé")
        etat.update(actif=False, periode=None, a_remettre=etat["consigne_avant"])
        try:
            remettre(etat, pompe)
        except Exception as erreur:
            print(f"{time.strftime('%d/%m %H:%M')} consigne pas encore remise : {erreur!r}", flush=True)


def passage(pompe):
    etat = lire_etat()
    if not etat.get("actif") and "a_remettre" not in etat:
        return
    with modifier_etat() as etat:
        if etat.get("actif"):
            appliquer(etat, pompe)
        elif "a_remettre" in etat:
            remettre(etat, pompe)


_pilotage = {"pid": None}


def demarrer_pilotage(pompe):
    """Lance la boucle en tâche de fond. Tant que le pilotage est arrêté, elle ne fait rien."""
    # Un processus créé par fork n'hérite pas des tâches de fond de son parent, d'où le pid
    if _pilotage["pid"] == os.getpid():
        return
    _pilotage["pid"] = os.getpid()

    def boucle():
        while True:
            try:
                passage(pompe)
            except Exception as erreur:  # pompe muette, disque plein… : nouvel essai dans une minute
                print(f"{time.strftime('%d/%m %H:%M')} pilotage du ballon : {erreur!r}", flush=True)
            time.sleep(ATTENTE)

    threading.Thread(target=boucle, name="eau-chaude", daemon=True).start()


if __name__ == "__main__":
    etat = lire_etat()
    periode, consigne = decision(etat, time.time())
    print(f"Période {periode}, consigne {consigne} °C (rien n'est envoyé)")
