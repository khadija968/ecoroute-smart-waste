import csv
import io
from datetime import datetime, timezone
from flask import Blueprint, Response, jsonify, request
from flask_jwt_extended import get_jwt_identity
from models import (
    Camion,
    Depot,
    Parametre,
    PointCollecte,
    Tournee,
    TourneePoint,
    User,
    db,
)
from routes.auth import role_required
from services.planification import planifier_glouton_v1, planifier_ortools

plan_bp = Blueprint("plan", __name__)


def _now_naive_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _get_param_float(cle: str, defaut: float) -> float:
    p = db.session.get(Parametre, cle)
    try:
        return float(p.valeur) if p else defaut
    except ValueError:
        return defaut


@plan_bp.post("/plan")
@role_required("admin", "operateur")
def calculer_planification():
    """
    Calculer une simulation de planification (OR-Tools VRP)
    ---
    tags:
      - Planification
    parameters:
      - in: body
        name: body
        required: false
        schema:
          type: object
          properties:
            multi_voyages:
              type: boolean
              example: false
            routage:
              type: string
              enum: [osrm, haversine]
              example: osrm
            priorites:
              type: array
              items:
                type: string
              example: [haute, moyenne, basse]
            comparer_v1:
              type: boolean
              example: false
    responses:
      200:
        description: Tournées optimisées calculées (non enregistrées)
      400:
        description: Dépôt manquant ou paramètres invalides
    """
    data = request.get_json(silent=True) or {}
    multi_voyages = bool(data.get("multi_voyages", False))
    routage = (data.get("routage") or "osrm").strip().lower()
    if routage not in {"osrm", "haversine"}:
        return jsonify({"erreur": "Routage invalide (osrm ou haversine)"}), 400

    priorites_filtre = data.get("priorites")
    comparer_v1 = bool(data.get("comparer_v1", False))

    depot = Depot.query.first()
    if not depot:
        return jsonify({"erreur": "Aucun dépôt central configuré"}), 400

    query_pts = PointCollecte.query.filter(
        PointCollecte.actif.is_(True), PointCollecte.kg_estime > 0
    )
    if isinstance(priorites_filtre, list) and priorites_filtre:
        query_pts = query_pts.filter(PointCollecte.priorite.in_(priorites_filtre))

    points = query_pts.all()
    camions = Camion.query.filter_by(statut="disponible").all()

    vitesse = _get_param_float("vitesse_moyenne_kmh", 30.0)
    co2_litre = _get_param_float("co2_kg_par_litre", 2.68)

    resultat = planifier_ortools(
        depot=depot,
        points=points,
        camions=camions,
        multi_voyages=multi_voyages,
        mode_routage=routage,
        vitesse_moyenne_kmh=vitesse,
        co2_kg_par_litre=co2_litre,
    )

    if comparer_v1:
        res_v1 = planifier_glouton_v1(
            depot=depot,
            points=points,
            camions=camions,
            mode_routage="haversine",
            vitesse_moyenne_kmh=vitesse,
            co2_kg_par_litre=co2_litre,
        )
        dist_v1 = res_v1["distance_totale"]
        dist_v2 = resultat["distance_totale"]
        gain_pct = round(((dist_v1 - dist_v2) / dist_v1) * 100, 1) if dist_v1 > 0 else 0.0
        resultat["comparaison_v1"] = {
            "distance_v1_km": dist_v1,
            "non_collectes_v1": len(res_v1["non_collectes"]),
            "gain_distance_pct": gain_pct,
        }

    return jsonify(resultat), 200


@plan_bp.post("/plan/valider")
@role_required("admin", "operateur")
def valider_planification():
    """
    Valider et enregistrer les tournées calculées en base de données
    ---
    tags:
      - Planification
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - tournees
          properties:
            algorithme:
              type: string
              example: ortools_vrp
            tournees:
              type: array
              items:
                type: object
    responses:
      201:
        description: Tournées enregistrées
      400:
        description: Liste de tournées invalide ou vide
    """
    data = request.get_json(silent=True) or {}
    tournees_data = data.get("tournees")
    algorithme = (data.get("algorithme") or "ortools_vrp").strip()

    if not isinstance(tournees_data, list) or len(tournees_data) == 0:
        return jsonify({"erreur": "Aucune tournée à enregistrer"}), 400

    depot = Depot.query.first()
    if not depot:
        return jsonify({"erreur": "Aucun dépôt central configuré"}), 400

    user_id = int(get_jwt_identity())
    creees = []

    for item in tournees_data:
        camion_info = item.get("camion") or {}
        camion_id = camion_info.get("id") or item.get("camion_id")
        camion = db.session.get(Camion, camion_id)
        if not camion:
            db.session.rollback()
            return jsonify({"erreur": f"Camion #{camion_id} introuvable"}), 400

        pts = item.get("points") or []
        if not pts:
            continue

        tournee = Tournee(
            date=_now_naive_utc(),
            camion_id=camion.id,
            depot_id=depot.id,
            distance_km=float(item.get("distance_km", 0)),
            charge_kg=float(item.get("charge", 0)),
            taux_remplissage_camion=float(item.get("taux", 0)),
            duree_estimee_min=float(item.get("duree_min", 0)),
            co2_kg=float(item.get("co2_kg", 0)),
            statut="planifiee",
            algorithme=algorithme,
            cree_par=user_id,
        )
        db.session.add(tournee)
        db.session.flush()

        for idx, pt_data in enumerate(pts, start=1):
            pt_id = pt_data.get("id") or pt_data.get("point_id")
            if not db.session.get(PointCollecte, pt_id):
                db.session.rollback()
                return jsonify({"erreur": f"Point #{pt_id} introuvable"}), 400
            db.session.add(
                TourneePoint(
                    tournee_id=tournee.id,
                    point_id=pt_id,
                    ordre=int(pt_data.get("ordre", idx)),
                    collecte=False,
                )
            )
        creees.append(tournee)

    if not creees:
        db.session.rollback()
        return jsonify({"erreur": "Aucune tournée valide avec des points"}), 400

    db.session.commit()
    return (
        jsonify(
            {
                "message": f"{len(creees)} tournée(s) enregistrée(s)",
                "tournees": [t.to_dict(include_points=True) for t in creees],
            }
        ),
        201,
    )


# ---------------- HISTORIQUE & EXPORT ---------------- #


@plan_bp.get("/tournees")
@role_required("admin", "operateur")
def list_tournees():
    """
    Lister l'historique des tournées
    ---
    tags:
      - Tournées & Chauffeur
    parameters:
      - in: query
        name: date_debut
        type: string
      - in: query
        name: date_fin
        type: string
      - in: query
        name: camion_id
        type: integer
      - in: query
        name: statut
        type: string
    responses:
      200:
        description: Liste des tournées
    """
    query = Tournee.query

    date_debut = request.args.get("date_debut")
    date_fin = request.args.get("date_fin")
    camion_id = request.args.get("camion_id")
    statut = request.args.get("statut")

    try:
        if date_debut:
            d1 = datetime.strptime(date_debut.strip(), "%Y-%m-%d")
            query = query.filter(Tournee.date >= d1)
        if date_fin:
            d2 = datetime.strptime(date_fin.strip(), "%Y-%m-%d").replace(
                hour=23, minute=59, second=59
            )
            query = query.filter(Tournee.date <= d2)
    except ValueError:
        return jsonify({"erreur": "Format de date invalide (YYYY-MM-DD)"}), 400

    if camion_id:
        query = query.filter(Tournee.camion_id == int(camion_id))
    if statut:
        query = query.filter(Tournee.statut == statut.strip())

    tournees = query.order_by(Tournee.date.desc(), Tournee.id.desc()).all()
    return jsonify({"tournees": [t.to_dict() for t in tournees]}), 200


@plan_bp.get("/tournees/ma-tournee")
@role_required("chauffeur", "admin")
def ma_tournee():
    """
    Récupérer la tournée du jour du chauffeur connecté
    ---
    tags:
      - Tournées & Chauffeur
    responses:
      200:
        description: Tournée active ou null si aucune tournée
    """
    user = db.session.get(User, int(get_jwt_identity()))

    if user.role == "chauffeur":
        camion = Camion.query.filter_by(chauffeur_id=user.id).first()
        if not camion:
            return jsonify({"tournee": None, "message": "Aucun camion affecté à votre compte"}), 200
        tournee = (
            Tournee.query.filter(
                Tournee.camion_id == camion.id,
                Tournee.statut.in_(["planifiee", "en_cours"]),
            )
            .order_by(Tournee.date.asc(), Tournee.id.asc())
            .first()
        )
    else:
        # Mode test Admin : première tournée active
        tournee = (
            Tournee.query.filter(Tournee.statut.in_(["planifiee", "en_cours"]))
            .order_by(Tournee.date.asc(), Tournee.id.asc())
            .first()
        )

    return jsonify({"tournee": tournee.to_dict(include_points=True) if tournee else None}), 200


@plan_bp.get("/tournees/<int:tournee_id>")
@role_required("admin", "operateur", "chauffeur")
def detail_tournee(tournee_id):
    """
    Détail d'une tournée et liste ordonnée de ses points
    ---
    tags:
      - Tournées & Chauffeur
    parameters:
      - in: path
        name: tournee_id
        type: integer
        required: true
    responses:
      200:
        description: Détail de la tournée
      403:
        description: Accès refusé
      404:
        description: Tournée introuvable
    """
    tournee = db.session.get(Tournee, tournee_id)
    if not tournee:
        return jsonify({"erreur": "Tournée introuvable"}), 404

    user = db.session.get(User, int(get_jwt_identity()))
    if user.role == "chauffeur" and (not tournee.camion or tournee.camion.chauffeur_id != user.id):
        return jsonify({"erreur": "Cette tournée ne vous est pas affectée"}), 403

    return jsonify({"tournee": tournee.to_dict(include_points=True)}), 200


@plan_bp.get("/tournees/<int:tournee_id>/export")
@role_required("admin", "operateur")
def export_tournee_csv(tournee_id):
    """
    Exporter la feuille de route d'une tournée en CSV
    ---
    tags:
      - Planification
    parameters:
      - in: path
        name: tournee_id
        type: integer
        required: true
    responses:
      200:
        description: Fichier CSV
      404:
        description: Tournée introuvable
    """
    tournee = db.session.get(Tournee, tournee_id)
    if not tournee:
        return jsonify({"erreur": "Tournée introuvable"}), 404

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["Ordre", "Point", "Lat", "Lng", "Kg estime", "Priorite", "Collecte", "Kg reel"])
    for tp in tournee.points:
        writer.writerow(
            [
                tp.ordre,
                tp.point.nom if tp.point else "",
                tp.point.lat if tp.point else "",
                tp.point.lng if tp.point else "",
                tp.point.kg_estime if tp.point else "",
                tp.point.priorite if tp.point else "",
                "Oui" if tp.collecte else "Non",
                tp.kg_reel if tp.kg_reel is not None else "",
            ]
        )

    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=tournee_{tournee_id}.csv"},
    )


# ---------------- ACTIONS CHAUFFEUR ---------------- #


@plan_bp.put("/tournees/<int:tournee_id>/points/<int:point_id>")
@role_required("chauffeur", "admin")
def marquer_point_collecte(tournee_id, point_id):
    """
    Marquer un point comme collecté et saisir le poids réel
    ---
    tags:
      - Tournées & Chauffeur
    parameters:
      - in: path
        name: tournee_id
        type: integer
        required: true
      - in: path
        name: point_id
        type: integer
        required: true
      - in: body
        name: body
        schema:
          type: object
          properties:
            collecte:
              type: boolean
              example: true
            kg_reel:
              type: number
              example: 310
    responses:
      200:
        description: Point mis à jour
      400:
        description: Tournée déjà terminée ou poids invalide
      403:
        description: Tournée non affectée à ce chauffeur
      404:
        description: Tournée ou point introuvable
    """
    tournee = db.session.get(Tournee, tournee_id)
    if not tournee:
        return jsonify({"erreur": "Tournée introuvable"}), 404

    user = db.session.get(User, int(get_jwt_identity()))
    if user.role == "chauffeur" and (not tournee.camion or tournee.camion.chauffeur_id != user.id):
        return jsonify({"erreur": "Cette tournée ne vous est pas affectée"}), 403

    if tournee.statut == "terminee":
        return jsonify({"erreur": "Cette tournée est déjà terminée"}), 400

    tp = TourneePoint.query.filter_by(tournee_id=tournee_id, point_id=point_id).first()
    if not tp:
        return jsonify({"erreur": "Point introuvable dans cette tournée"}), 404

    data = request.get_json(silent=True) or {}
    collecte = bool(data.get("collecte", True))

    if "kg_reel" in data and data["kg_reel"] is not None and data["kg_reel"] != "":
        try:
            kg_reel = float(data["kg_reel"])
        except (TypeError, ValueError):
            return jsonify({"erreur": "Poids réel invalide"}), 400
        if kg_reel < 0:
            return jsonify({"erreur": "Le poids réel doit être >= 0"}), 400
        tp.kg_reel = kg_reel

    tp.collecte = collecte
    tp.heure_passage = _now_naive_utc() if collecte else None

    if collecte and tournee.statut == "planifiee":
        tournee.statut = "en_cours"
        if tournee.camion:
            tournee.camion.statut = "en_tournee"

    db.session.commit()
    return jsonify({"point": tp.to_dict(), "tournee_statut": tournee.statut}), 200


@plan_bp.post("/tournees/<int:tournee_id>/terminer")
@role_required("chauffeur", "admin")
def terminer_tournee(tournee_id):
    """
    Clôturer une tournée (met à jour derniere_collecte, km_total et statut camion)
    ---
    tags:
      - Tournées & Chauffeur
    parameters:
      - in: path
        name: tournee_id
        type: integer
        required: true
    responses:
      200:
        description: Tournée clôturée
      400:
        description: Déjà terminée
      403:
        description: Tournée non affectée
      404:
        description: Tournée introuvable
    """
    tournee = db.session.get(Tournee, tournee_id)
    if not tournee:
        return jsonify({"erreur": "Tournée introuvable"}), 404

    user = db.session.get(User, int(get_jwt_identity()))
    if user.role == "chauffeur" and (not tournee.camion or tournee.camion.chauffeur_id != user.id):
        return jsonify({"erreur": "Cette tournée ne vous est pas affectée"}), 403

    if tournee.statut == "terminee":
        return jsonify({"erreur": "Cette tournée est déjà terminée"}), 400

    now = _now_naive_utc()
    tournee.statut = "terminee"

    # Mise à jour des points collectés
    for tp in tournee.points:
        if tp.collecte and tp.point:
            tp.point.derniere_collecte = now
            tp.point.taux_remplissage_pct = 0.0
            tp.point.niveau_remplissage = "vide"
            tp.point.kg_estime = 0.0
            if tp.point.priorite_mode == "automatique":
                tp.point.priorite = "basse"

    # Mise à jour du camion (kilométrage + statut auto maintenance)
    camion = tournee.camion
    if camion:
        camion.km_total = round((camion.km_total or 0.0) + (tournee.distance_km or 0.0), 2)
        if camion.km_total >= camion.seuil_maintenance_km:
            camion.statut = "maintenance"
        else:
            camion.statut = "disponible"

    db.session.commit()
    return (
        jsonify(
            {
                "message": "Tournée clôturée avec succès",
                "tournee": tournee.to_dict(include_points=True),
                "camion": camion.to_dict() if camion else None,
            }
        ),
        200,
    )