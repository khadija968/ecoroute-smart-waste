from datetime import datetime
from flask import Blueprint, jsonify, request
from routes.auth import role_required
from services.stats import get_dashboard_data, get_stats_data

stats_bp = Blueprint("stats", __name__)

PERIODES_VALIDES = {"jour", "semaine", "mois", "tout"}


@stats_bp.get("/dashboard")
@role_required("admin", "operateur")
def dashboard():
    """
    KPI et alertes du tableau de bord
    ---
    tags:
      - Tableau de bord & Stats
    responses:
      200:
        description: KPI, répartition par priorité, alerte capacité et Top 5 critique
      401:
        description: Non authentifié
      403:
        description: Accès refusé
    """
    data = get_dashboard_data()
    return jsonify(data), 200


@stats_bp.get("/stats")
@role_required("admin", "operateur")
def stats():
    """
    Statistiques par période (kg collectés, km, taux moyen, CO2)
    ---
    tags:
      - Tableau de bord & Stats
    parameters:
      - in: query
        name: periode
        type: string
        enum: [jour, semaine, mois, tout]
        default: semaine
      - in: query
        name: debut
        type: string
        description: Date début au format YYYY-MM-DD (optionnel)
      - in: query
        name: fin
        type: string
        description: Date fin au format YYYY-MM-DD (optionnel)
    responses:
      200:
        description: Résumé et série chronologique pour les graphiques
      400:
        description: Paramètre de période ou format de date invalide
    """
    periode = (request.args.get("periode") or "semaine").strip().lower()
    if periode not in PERIODES_VALIDES:
        return jsonify({"erreur": "Période invalide (jour, semaine, mois, tout)"}), 400

    debut_str = request.args.get("debut")
    fin_str = request.args.get("fin")
    date_debut = None
    date_fin = None

    try:
        if debut_str:
            date_debut = datetime.strptime(debut_str.strip(), "%Y-%m-%d")
        if fin_str:
            date_fin = datetime.strptime(fin_str.strip(), "%Y-%m-%d").replace(
                hour=23, minute=59, second=59
            )
    except ValueError:
        return jsonify({"erreur": "Format de date invalide (attendu YYYY-MM-DD)"}), 400

    if date_debut and date_fin and date_debut > date_fin:
        return jsonify({"erreur": "La date de début doit précéder la date de fin"}), 400

    data = get_stats_data(periode=periode, date_debut=date_debut, date_fin=date_fin)
    return jsonify(data), 200