"""Démo de l'interface avec la fausse pompe : http://127.0.0.1:5055 (ce poste seulement).

En bas de la page d'accueil, « Adaptateur : FAUSSE » confirme que la vraie pompe n'est pas concernée.
/demo/eteindre et /demo/allumer simulent une panne. Tout est oublié à l'arrêt.
"""
import fausse_pompe

pompe = fausse_pompe.installer(18765)

import eau_chaude  # noqa: E402
import historique  # noqa: E402
from hello import app, framboise, read_heat_pump  # noqa: E402


@app.route("/demo/<action>")
def demo(action):
    pompe.eteindre() if action == "eteindre" else pompe.allumer()
    return f"Fausse pompe {'éteinte' if pompe.serveur is None else 'allumée'}. <a href='/'>Retour</a>"


if __name__ == "__main__":
    # Hors gunicorn, hello.py ne lance pas ces deux tâches de fond
    historique.demarrer_collecte(read_heat_pump)
    eau_chaude.demarrer_pilotage(framboise)
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.run(host="127.0.0.1", port=5055)
