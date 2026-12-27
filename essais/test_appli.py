"""Tests de l'appli contre la fausse pompe : python3 -m unittest discover essais"""
import os
import time
import unittest

import fausse_pompe

pompe = fausse_pompe.installer(18766)

import eau_chaude  # noqa: E402
import heat_pump  # noqa: E402
import historique  # noqa: E402
from hello import app, read_heat_pump  # noqa: E402

heat_pump.DaikinAltherma.TIMEOUT = 1
eau_chaude.lire_json = lambda url: {  # météo fixe : les heures les plus douces sont 13 h, 14 h et 15 h
    "utc_offset_seconds": 0,
    "hourly": {"time": [h * 3600 for h in range(24)], "temperature_2m": [10 - abs(h - 14) / 2 for h in range(24)]},
}
CONSIGNE = "MNAE/2/Operation/TargetTemperature"
DECALAGE = "MNAE/1/Operation/LeavingWaterTemperatureOffsetHeating"


class Base(unittest.TestCase):
    def setUp(self):
        pompe.muette = False
        pompe.allumer()
        pompe.valeurs = dict(fausse_pompe.VALEURS)
        for chemin in (historique.BASE, eau_chaude.ETAT):
            if os.path.exists(chemin):
                os.remove(chemin)
        historique._collecte["pid"] = os.getpid()  # autorise l'enregistrement, sans la tâche de fond
        self.client = app.test_client()

    def code(self, url):
        return self.client.get(url).status_code

    def evenements(self):
        donnees = self.client.get("/historique/donnees?periode=jour").get_json()
        return [e["texte"] for e in donnees["journal"]][::-1]


class Connexion(Base):
    def test_pages(self):
        for url in ("/", "/data", "/eau-chaude", "/historique", "/historique/export.csv"):
            self.assertEqual(self.code(url), 200, url)

    def test_reprise_apres_panne(self):
        self.assertEqual(self.code("/data"), 200)
        pompe.eteindre()
        self.assertEqual(self.code("/"), 503)
        pompe.allumer()
        self.assertEqual(self.code("/"), 200)

    def test_coupure_breve_invisible(self):
        self.assertEqual(self.code("/data"), 200)
        pompe.eteindre()
        pompe.allumer()
        self.assertEqual(self.code("/offset/4"), 200)
        self.assertEqual(pompe.valeurs[DECALAGE], 4.0)

    def test_pompe_muette(self):
        pompe.muette = True
        self.assertEqual(self.code("/data"), 503)
        pompe.muette = False
        self.assertEqual(self.code("/data"), 200)


class Evenements(Base):
    def test_chaque_commande_est_notee(self):
        for url in ("/offset/1", "/offset/0", "/offset/0", "/startstopheater/false", "/tanktemperature/50"):
            self.assertEqual(self.code(url), 200)
        self.assertEqual(self.evenements(), [
            "Décalage du chauffage : 0 → 1 (appli)",
            "Décalage du chauffage : 1 → 0 (appli)",
            "Chauffage arrêté (appli)",
            "Consigne du ballon : 56 → 50 °C (appli)",
        ])

    def test_fusion_avec_les_releves(self):
        def releve(instant, decalage):
            return dict(instant=instant, joignable=1, chauffage=1, ballon_marche=1, puissant=0, erreur=0,
                        consigne=56.0, decalage=decalage, alertes="")

        commande = dict(instant=120, colonne="decalage", avant=0.0, apres=1.0, texte=None, auteur="appli")
        textes = lambda *a: [e["texte"] for e in historique.journal(*a)][::-1]
        note = "Décalage du chauffage : 0 → 1 (appli)"
        self.assertEqual(textes([releve(0, 0.0), releve(300, 1.0)], [commande]), [note])
        self.assertEqual(textes([releve(0, 0.0), releve(300, 5.0)], [commande]), [note, "Décalage du chauffage : 1 → 5"])
        # Relevé lu après la commande mais daté du début de son créneau de 5 minutes
        self.assertEqual(textes([releve(0, 0.0), releve(300, 1.0)], [dict(commande, instant=400)]), [note])

    def test_releve(self):
        historique.enregistrer(read_heat_pump)
        donnees = self.client.get("/historique/donnees?periode=jour").get_json()
        self.assertEqual(donnees["points"][0]["ballon"], 53.0)


class EauChaude(Base):
    def poster(self, action, **valeurs):
        return self.client.post("/eau-chaude/" + action, data=valeurs).status_code

    def test_creneau_le_plus_doux(self):
        debut, fin, _ = eau_chaude.meilleur_creneau(eau_chaude.lire_json(""))
        self.assertEqual((debut // 3600, fin // 3600), (13, 16))

    def test_consigne_selon_la_periode(self):
        maintenant = time.time()
        etat = {"jour": time.strftime("%Y-%m-%d"), "meteo": {}, "consignes": {"haute": 52.0, "basse": 47.0}}
        pendant = dict(etat, debut=maintenant - 60, fin=maintenant + 60)
        apres = dict(etat, debut=maintenant - 120, fin=maintenant - 60)
        self.assertEqual(eau_chaude.decision(pendant, maintenant), ("haute", 52.0))
        self.assertEqual(eau_chaude.decision(apres, maintenant), ("basse", 47.0))

    def test_arret_au_depart_et_retour_a_la_consigne_d_avant(self):
        self.assertFalse(eau_chaude.resume()["actif"])
        self.assertEqual(self.code("/eau-chaude/activer"), 405)  # un simple lien ne doit rien activer
        self.assertEqual(self.poster("activer"), 200)
        self.assertIn(pompe.valeurs[CONSIGNE], (54.0, 45.0))
        self.assertEqual(self.poster("desactiver"), 200)
        self.assertEqual(pompe.valeurs[CONSIGNE], 56.0)

    def test_consignes_refusees(self):
        for periode, valeur in (("haute", 75), ("basse", 58), ("basse", "abc"), ("autre", 50)):
            self.assertEqual(self.poster("consigne", periode=periode, valeur=valeur), 400)
        self.assertEqual(self.poster("consigne", periode="basse", valeur=48), 200)
        self.assertEqual(eau_chaude.resume()["basse"], 48.0)


if __name__ == "__main__":
    unittest.main()
