from flask import Blueprint, jsonify, request
from models import Depot, Parametre, db
from routes.auth import role_required

parametres_bp = Blueprint("parametres", __name__)

CLES_POIDS = ("poids_remplissage", "poids_jours", "poids_type", "poids_kg")
CLES_POSITIVES = ("vitesse_moyenne_kmh", "rayon_ville_km", "co2_kg_par_litre")
ALGORITHMES_VALIDES = {"ortools_vrp", "nn_2opt", "glouton_v1"}
CLES_AUTORISEES = set(CLES_POIDS) | set(CLES_POSITIVES) | {
    "seuil_haute",
    "seuil_moyenne",
    "algorithme_defaut",
}


def _charger_parametres_dict() -> dict:
    rows = Parametre.query.all()
    return {row.cle: row.valeur for row in rows}


@parametres_bp.get("/parametres")
@role_required("admin", "operateur")
def get_parametres():
    """
    Lire les paramètres globaux et le dépôt central
    ---
    tags:
      - Paramètres
    responses:
      200:
        description: Paramètres et informations du dépôt central
      401:
        description: Non authentifié
      403:
        description: Accès refusé
    """
    params = _charger_parametres_dict()
    depot = Depot.query.first()
    return (
        jsonify(
            {
                "parametres": params,
                "depot": depot.to_dict() if depot else None,
            }
        ),
        200,
    )


@parametres_bp.put("/parametres")
@role_required("admin")
def update_parametres():
    """
    Modifier les paramètres globaux et/ou le dépôt central (Admin)
    ---
    tags:
      - Paramètres
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          properties:
            parametres:
              type: object
              example:
                vitesse_moyenne_kmh: 35
                seuil_haute: 75
                seuil_moyenne: 45
            depot:
              type: object
              properties:
                nom:
                  type: string
                  example: Dépôt Central Taroudant
                ville:
                  type: string
                  example: Taroudant
                lat:
                  type: number
                  example: 30.462
                lng:
                  type: number
                  example: -8.85
    responses:
      200:
        description: Paramètres mis à jour
      400:
        description: Données invalides (seuils ou pondérations incohérents)
      403:
        description: Accès réservé à l'admin
    """
    data = request.get_json(silent=True) or {}
    if not data:
        return jsonify({"erreur": "Aucune donnée fournie"}), 400

    params_input = data.get("parametres")
    depot_input = data.get("depot")

    # 1. Validation et mise à jour des paramètres
    if params_input is not None:
        if not isinstance(params_input, dict):
            return jsonify({"erreur": "Le champ 'parametres' doit être un objet"}), 400

        actuels = _charger_parametres_dict()
        futurs = dict(actuels)

        for cle, val in params_input.items():
            if cle not in CLES_AUTORISEES:
                return jsonify({"erreur": f"Paramètre inconnu : {cle}"}), 400
            if cle == "algorithme_defaut":
                if str(val) not in ALGORITHMES_VALIDES:
                    return jsonify({"erreur": "Algorithme par défaut invalide"}), 400
                futurs[cle] = str(val)
            else:
                try:
                    num = float(val)
                except (TypeError, ValueError):
                    return jsonify({"erreur": f"La valeur de '{cle}' doit être un nombre"}), 400
                if cle in CLES_POSITIVES and num <= 0:
                    return jsonify({"erreur": f"'{cle}' doit être strictement positif"}), 400
                if cle in CLES_POIDS and (num < 0 or num > 1):
                    return jsonify({"erreur": f"'{cle}' doit être compris entre 0 et 1"}), 400
                if cle in ("seuil_haute", "seuil_moyenne") and (num < 0 or num > 100):
                    return jsonify({"erreur": f"'{cle}' doit être compris entre 0 et 100"}), 400
                futurs[cle] = str(val)

        # Vérifier que la somme des 4 poids vaut 1.0
        somme_poids = sum(float(futurs.get(k, 0)) for k in CLES_POIDS)
        if abs(somme_poids - 1.0) > 0.01:
            return jsonify({
                "erreur": f"La somme des 4 pondérations doit faire 1.0 (actuellement {somme_poids:.2f})"
            }), 400

        # Vérifier que seuil_haute > seuil_moyenne
        seuil_h = float(futurs.get("seuil_haute", 70))
        seuil_m = float(futurs.get("seuil_moyenne", 40))
        if seuil_h <= seuil_m:
            return jsonify({"erreur": "seuil_haute doit être strictement supérieur à seuil_moyenne"}), 400

        # Sauvegarde en base
        for cle, val in futurs.items():
            param = db.session.get(Parametre, cle)
            if param:
                param.valeur = str(val)
            else:
                db.session.add(Parametre(cle=cle, valeur=str(val)))

    # 2. Validation et mise à jour du dépôt central
    if depot_input is not None:
        if not isinstance(depot_input, dict):
            return jsonify({"erreur": "Le champ 'depot' doit être un objet"}), 400

        depot = Depot.query.first()
        if not depot:
            depot = Depot(nom="Dépôt Central", ville="Taroudant", lat=30.4620, lng=-8.8500)
            db.session.add(depot)

        if "nom" in depot_input:
            nom = (depot_input.get("nom") or "").strip()
            if not nom:
                return jsonify({"erreur": "Le nom du dépôt ne peut pas être vide"}), 400
            depot.nom = nom

        if "ville" in depot_input:
            ville = (depot_input.get("ville") or "").strip()
            if not ville:
                return jsonify({"erreur": "La ville du dépôt ne peut pas être vide"}), 400
            depot.ville = ville

        if "lat" in depot_input:
            try:
                lat = float(depot_input["lat"])
            except (TypeError, ValueError):
                return jsonify({"erreur": "Latitude invalide"}), 400
            if lat < -90 or lat > 90:
                return jsonify({"erreur": "Latitude doit être entre -90 et 90"}), 400
            depot.lat = lat

        if "lng" in depot_input:
            try:
                lng = float(depot_input["lng"])
            except (TypeError, ValueError):
                return jsonify({"erreur": "Longitude invalide"}), 400
            if lng < -180 or lng > 180:
                return jsonify({"erreur": "Longitude doit être entre -180 et 180"}), 400
            depot.lng = lng

    db.session.commit()
    depot_maj = Depot.query.first()
    return (
        jsonify(
            {
                "message": "Paramètres enregistrés",
                "parametres": _charger_parametres_dict(),
                "depot": depot_maj.to_dict() if depot_maj else None,
            }
        ),
        200,
    )