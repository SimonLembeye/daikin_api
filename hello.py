from flask import Flask, render_template, jsonify, make_response, request
from heat_pump import DaikinAltherma, HeatPumpUnavailable
from helpers_db import query_db
import eau_chaude
import historique
import json
import sys

framboise = DaikinAltherma("192.168.1.97", "Framboise")

app = Flask(__name__, static_folder="static", template_folder="templates")


app = Flask(__name__)


@app.errorhandler(HeatPumpUnavailable)
def heat_pump_unavailable(error):
    if request.path == "/":
        return render_template("unavailable.html"), 503
    return make_response(jsonify({"error": str(error)}), 503)


@app.route("/")
def index():
    return render_template(
        "index.html",
        tank_temperature=framboise.tank_temperature,
        tank_temperature_target=framboise.tank_temperature_value,
        tank_power_state=framboise.tank_power_state,
        tank_powerful_state=framboise.tank_powerful_state,
        leaving_water_temperature=framboise.leaving_water_temperature,
        offset_leaving_temperature=framboise.offset_value,
        heater_power_state=framboise.power_state,
        error_state=framboise.error_state,
        outdoor_temperature=framboise.outdoor_temperature,
        adapter_model=framboise.adapter_model,
    )


def read_heat_pump():
    return {
        "name": "Framboise",
        "adapter_model": framboise.adapter_model,
        "outdoor_temperature": framboise.outdoor_temperature,
        "error_state": framboise.error_state,
        "heater_power_state": framboise.power_state,
        "leaving_water_temperature": framboise.leaving_water_temperature,
        "offset_leaving_temperature": framboise.offset_value,
        "heater_power_consumption": framboise.power_consumption,
        "tank_power_state": framboise.tank_power_state,
        "tank_powerful_state": framboise.tank_powerful_state,
        "tank_temperature_target": framboise.tank_temperature_value,
        "tank_temperature": framboise.tank_temperature,
        "tank_power_consumption": framboise.power_consumption_tank,
        "alerts": framboise.alerts,
    }


@app.route("/data")
def data():
    return make_response(jsonify(read_heat_pump()), 200)


# Sur le serveur seulement : un essai sur un autre poste ne doit ni remplir l'historique ni piloter
@app.before_request
def start_background_tasks():
    if "gunicorn" in sys.modules:
        historique.demarrer_collecte(read_heat_pump)
        eau_chaude.demarrer_pilotage(framboise)


start_background_tasks()


@app.route("/eau-chaude")
def page_eau_chaude():
    return render_template("eau_chaude.html", r=eau_chaude.resume())


# En POST : ouvrir une adresse ne doit pas suffire à mettre le pilotage en marche
@app.route("/eau-chaude/<action>", methods=["POST"])
def piloter_eau_chaude(action):
    if action == "activer":
        eau_chaude.activer(framboise)
    elif action == "desactiver":
        eau_chaude.desactiver(framboise)
    elif action == "consigne":
        try:
            valeur = float(request.form.get("valeur", ""))
            eau_chaude.choisir_consigne(framboise, request.form.get("periode"), valeur)
        except ValueError as error:
            return make_response(jsonify({"error": str(error)}), 400)
    else:
        return make_response(jsonify({"error": "action inconnue"}), 404)
    return make_response(jsonify({"actif": eau_chaude.resume()["actif"]}), 200)


@app.route("/historique")
def page_historique():
    return render_template("historique.html")


@app.route("/historique/donnees")
def donnees_historique():
    periode = request.args.get("periode", "jour")
    recul = request.args.get("recul", 0, type=int)
    if periode not in historique.FINESSE or not 0 <= recul <= 100000:
        return make_response(jsonify({"error": "période inconnue"}), 400)
    try:
        return make_response(jsonify(historique.consulter(periode, recul)), 200)
    except (ValueError, OverflowError):
        return make_response(jsonify({"error": "date hors limites"}), 400)


@app.route("/historique/export.csv")
def export_historique():
    return app.response_class(
        historique.export_csv(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=pompe-a-chaleur.csv"},
    )


@app.route("/read_database")
def read_database():
    my_query = query_db("select * from measurements")
    json_output = json.dumps(my_query)
    return make_response(json_output, 200)


def send_and_log(column, before, write, value):
    """ Sends a command, then writes it down in the event list """
    write(value)
    historique.noter(column, before, value)


@app.route("/startstopheater/<go>", methods=["GET"])
def startstopheater(go):
    if go in ["TRUE", "True", "1", "ON", "on", "true"]:
        send_and_log("chauffage", framboise.power_state, framboise.set_heating, True)
    elif go in ["FALSE", "False", "0", "OFF", "off", "false", "stanby", "Standby"]:
        send_and_log("chauffage", framboise.power_state, framboise.set_heating, False)
    else:
        return "NOOOOOON PAS bien"

    return f"Framboise are you ok ? : {framboise.power_state}"


@app.route("/startstoptank/<go>", methods=["GET"])
def startstoptank(go):
    if go in ["TRUE", "True", "1", "ON", "on", "true"]:
        send_and_log("ballon_marche", framboise.tank_power_state, framboise.set_tank_heating, True)
    elif go in ["FALSE", "False", "0", "OFF", "off", "false", "stanby", "Standby"]:
        send_and_log("ballon_marche", framboise.tank_power_state, framboise.set_tank_heating, False)
    else:
        return "NOOOOOON PAS bien"

    return f"Framboise tank are you ok ? : {framboise.tank_power_state}"


@app.route("/startstoptankpowerfull/<go>", methods=["GET"])
def startstoptankpowerfull(go):
    if go in ["TRUE", "True", "1", "ON", "on", "true"]:
        send_and_log("puissant", framboise.tank_powerful_state, framboise.set_tank_heating_powerfull, True)
    elif go in ["FALSE", "False", "0", "OFF", "off", "false", "stanby", "Standby"]:
        send_and_log("puissant", framboise.tank_powerful_state, framboise.set_tank_heating_powerfull, False)
    else:
        return "NOOOOOON PAS bien"

    return f"Framboise tank are you powerfull ? : {framboise.tank_powerful_state}"


@app.route("/offset/<value>", methods=["GET"])
def set_offset(value):
    val = float(value)
    send_and_log("decalage", framboise.offset_value, framboise.set_offset, val)
    return f"Offset : {value}"


@app.route("/tanktemperature/<temperature>", methods=["GET"])
def set_tank_temperature(temperature):
    val = float(temperature)
    send_and_log("consigne", framboise.tank_temperature_value, framboise.set_tank_temperature, val)
    return f"Tank Temperature Target : {temperature}"



