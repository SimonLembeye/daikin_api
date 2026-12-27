"""Fausse pompe à chaleur, pour essayer l'appli sans jamais toucher à la vraie.

L'adresse de la vraie pompe est écrite dans hello.py : depuis le réseau de la maison, lancer l'appli
telle quelle pilote la machine. `installer()` détourne donc toutes les connexions vers ce simulateur et
range l'historique et l'état du pilotage dans un dossier temporaire. À appeler AVANT d'importer hello.
"""
import asyncio
import json
import os
import sys
import tempfile
import threading

import websockets

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

COMPTEURS = json.dumps({"Electrical": {"Heating": {"D": [0] * 24, "W": [0] * 14, "M": [0] * 24}}})
VALEURS = {
    "MNAE/0/UnitStatus/ErrorState": 0,
    "MNAE/1/UnitStatus/WarningState": 0,
    "MNAE/1/UnitStatus/EmergencyState": 0,
    "MNAE/2/UnitStatus/WarningState": 0,
    "MNAE/2/UnitStatus/EmergencyState": 0,
    "MNAE/1/Sensor/OutdoorTemperature": 3.0,
    "MNAE/1/Sensor/LeavingWaterTemperatureCurrent": 36.0,
    "MNAE/1/Operation/Power": "on",
    "MNAE/1/Operation/LeavingWaterTemperatureOffsetHeating": 0.0,
    "MNAE/1/Consumption": COMPTEURS,
    "MNAE/2/Sensor/TankTemperature": 53.0,
    "MNAE/2/Operation/Power": "on",
    "MNAE/2/Operation/Powerful": 0,
    "MNAE/2/Operation/TargetTemperature": 56.0,
    "MNAE/2/Consumption": COMPTEURS,
}


class FaussePompe:
    def __init__(self, port):
        self.port = port
        self.valeurs = dict(VALEURS)
        self.muette = False  # True : la connexion reste ouverte mais plus rien ne répond
        self.serveur = None
        self.boucle = asyncio.new_event_loop()
        threading.Thread(target=self.boucle.run_forever, daemon=True).start()

    async def _repondre(self, connexion, *_):
        try:
            await self._dialoguer(connexion)
        except websockets.ConnectionClosed:
            pass  # l'appli a raccroché, ou on simule une panne

    async def _dialoguer(self, connexion):
        async for message in connexion:
            if self.muette:
                continue
            demande = json.loads(message)["m2m:rqp"]
            cle = demande["to"].replace("/[0]/", "").replace("/la", "")
            reponse = {"rqi": demande["rqi"], "to": demande["fr"], "rsc": 2000}
            if cle == "MNCSE-node/deviceInfo":
                reponse["pc"] = {"m2m:dvi": {"mod": "FAUSSE"}}
            elif demande["op"] == 1:
                self.valeurs[cle] = demande["pc"]["m2m:cin"]["con"]
            elif cle in self.valeurs:
                reponse["pc"] = {"m2m:cin": {"con": self.valeurs[cle]}}
            await connexion.send(json.dumps({"m2m:rsp": reponse}))

    def _attendre(self, tache):
        return asyncio.run_coroutine_threadsafe(tache, self.boucle).result(20)

    def allumer(self):
        async def demarrer():
            self.serveur = await websockets.serve(self._repondre, "127.0.0.1", self.port, close_timeout=1)

        if self.serveur is None:
            self._attendre(demarrer())

    def eteindre(self):
        async def arreter():
            self.serveur.close()
            await self.serveur.wait_closed()

        if self.serveur is not None:
            self._attendre(arreter())
            self.serveur = None


def installer(port):
    """Branche l'appli sur une fausse pompe allumée, et la renvoie."""
    if "hello" in sys.modules:
        raise RuntimeError("installer() doit être appelé avant d'importer hello")
    dossier = tempfile.mkdtemp(prefix="framboise-")
    os.environ["HISTORIQUE_BASE"] = os.path.join(dossier, "historique.db")
    os.environ["EAU_CHAUDE_ETAT"] = os.path.join(dossier, "eau_chaude_etat.json")
    import heat_pump

    connexion = heat_pump.create_connection
    heat_pump.create_connection = lambda url, **options: connexion(f"ws://127.0.0.1:{port}/mca", **options)
    pompe = FaussePompe(port)
    pompe.allumer()
    return pompe
