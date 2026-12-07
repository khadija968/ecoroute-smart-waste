"""Blueprint points de collecte : F-PT-01 à F-PT-08 (enregistré sous /api dans app.py)."""
import csv
import io

from flask import Blueprint, Response, jsonify, request

from models import PointCollecte, TourneePoint, db
from routes.auth import role_required
from services.points import appliquer_point, valider_point, zone_ville
from services.priorite import charger_params

points_bp = Blueprint("points", __name__)
ECRITURE = ("admin", "operateur")
CHAMPS_CSV = ["nom", "lat", "lng", "type", "kg_estime", "niveau_remplissage", "priorite"]


def _erreur(message, code=400):
    return jsonify({"erreur": message}), code


def _trouver(pid):
    return db.session.get(PointCollecte, pid)


@points_bp.get("/points")
@role_required(*ECRITURE)
def lister_points():
    """
    Lister les points (filtres : priorite, type, niveau, q, actif)
    ---
    tags:
      - Points de collecte
    parameters:
      - {in: query, name: priorite, type: string}
      - {in: query, name: type, type: string}
      - {in: query, name: niveau, type: string}
      - {in: query, name: q, type: string, description: Recherche sur le nom}
      - {in: query, name: actif, type: string, enum: ["0", "1"]}
    responses:
      200:
        description: Liste des points
    """
    q = PointCollecte.query
    if request.args.get("priorite"):
        q = q.filter(PointCollecte.priorite == request.args["priorite"])
    if request.args.get("type"):
        q = q.filter(PointCollecte.type == request.args["type"])
    if request.args.get("niveau"):
        q = q.filter(PointCollecte.niveau_remplissage == request.args["niveau"])
    if request.args.get("q"):
        q = q.filter(PointCollecte.nom.ilike(f"%{request.args['q'].strip()}%"))
    if request.args.get("actif") in ("0", "1"):
        q = q.filter(PointCollecte.actif == (request.args["actif"] == "1"))
    return jsonify([p.to_dict() for p in q.order_by(PointCollecte.id).all()]), 200


@points_bp.post("/points")
@role_required(*ECRITURE)
def creer_point():
    """
    Créer un point (priorite = automatique | haute | moyenne | basse)
    ---
    tags:
      - Points de collecte
    responses:
      201:
        description: Point créé
      400:
        description: Données invalides
    """
    try:
        clean = valider_point(request.get_json(silent=True) or {})
    except ValueError as e:
        return _erreur(str(e))
    point = PointCollecte()
    appliquer_point(point, clean)
    db.session.add(point)
    db.session.commit()
    return jsonify(point.to_dict()), 201


@points_bp.get("/points/export")
@role_required(*ECRITURE)
def exporter_points():
    """
    Export CSV des points
    ---
    tags:
      - Points de collecte
    responses:
      200:
        description: Fichier CSV
    """
    sortie = io.StringIO()
    w = csv.writer(sortie)
    w.writerow(CHAMPS_CSV)
    for p in PointCollecte.query.order_by(PointCollecte.id):
        w.writerow([p.nom, p.lat, p.lng, p.type, p.kg_estime, p.niveau_remplissage,
                    "automatique" if p.priorite_mode == "automatique" else p.priorite])
    return Response(sortie.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=points.csv"})


@points_bp.post("/points/import")
@role_required(*ECRITURE)
def importer_points():
    """
    Import CSV (champ multipart « fichier »). Les lignes invalides sont listées sans bloquer les autres.
    ---
    tags:
      - Points de collecte
    consumes:
      - multipart/form-data
    parameters:
      - {in: formData, name: fichier, type: file, required: true}
    responses:
      201:
        description: Import effectué
      400:
        description: Fichier invalide ou aucune ligne importée
    """
    fichier = request.files.get("fichier")
    if not fichier:
        return _erreur("Aucun fichier reçu (champ « fichier »)")
    try:
        contenu = fichier.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return _erreur("Le fichier doit être encodé en UTF-8")
    lecteur = csv.DictReader(io.StringIO(contenu))
    if not lecteur.fieldnames or "nom" not in lecteur.fieldnames:
        return _erreur("En-têtes CSV attendus : " + ", ".join(CHAMPS_CSV))

    params, zone = charger_params(), zone_ville()  # lus une seule fois pour tout le fichier
    importes, erreurs = 0, []
    for n, ligne in enumerate(lecteur, start=2):  # ligne 1 = en-têtes
        try:
            clean = valider_point({k: v for k, v in ligne.items() if k and v not in (None, "")}, zone=zone)
            point = PointCollecte()
            appliquer_point(point, clean, params)
            db.session.add(point)
            importes += 1
        except ValueError as e:
            erreurs.append({"ligne": n, "erreur": str(e)})
    db.session.commit()
    return jsonify({"importes": importes, "erreurs": erreurs}), (201 if importes else 400)


@points_bp.get("/points/<int:pid>")
@role_required(*ECRITURE)
def detail_point(pid):
    """
    Détail d'un point
    ---
    tags:
      - Points de collecte
    responses:
      200:
        description: Le point
      404:
        description: Point introuvable
    """
    point = _trouver(pid)
    if not point:
        return _erreur("Point introuvable", 404)
    return jsonify(point.to_dict()), 200


@points_bp.put("/points/<int:pid>")
@role_required(*ECRITURE)
def modifier_point(pid):
    """
    Modifier un point (la priorité auto est recalculée)
    ---
    tags:
      - Points de collecte
    responses:
      200:
        description: Point modifié
      400:
        description: Données invalides
      404:
        description: Point introuvable
    """
    point = _trouver(pid)
    if not point:
        return _erreur("Point introuvable", 404)
    try:
        clean = valider_point(request.get_json(silent=True) or {}, partiel=True)
    except ValueError as e:
        return _erreur(str(e))
    appliquer_point(point, clean)
    db.session.commit()
    return jsonify(point.to_dict()), 200


@points_bp.delete("/points/<int:pid>")
@role_required(*ECRITURE)
def supprimer_point(pid):
    """
    Supprimer un point, ou le désactiver (?desactiver=1). Un point déjà présent dans une tournée est désactivé.
    ---
    tags:
      - Points de collecte
    parameters:
      - {in: query, name: desactiver, type: string, enum: ["0", "1"]}
    responses:
      200:
        description: Point supprimé ou désactivé
      404:
        description: Point introuvable
    """
    point = _trouver(pid)
    if not point:
        return _erreur("Point introuvable", 404)
    utilise = db.session.query(TourneePoint.id).filter_by(point_id=pid).first() is not None
    if request.args.get("desactiver") == "1" or utilise:
        point.actif = False
        db.session.commit()
        return jsonify({"ok": True, "desactive": True,
                        "message": "Point désactivé" + (" (présent dans l'historique des tournées)" if utilise else "")}), 200
    db.session.delete(point)
    db.session.commit()
    return jsonify({"ok": True, "desactive": False, "message": "Point supprimé"}), 200
