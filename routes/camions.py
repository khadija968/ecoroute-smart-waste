"""Blueprint camions : F-CAM-01 à F-CAM-06 (enregistré sous /api dans app.py)."""
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from models import Camion, Tournee, User, db
from routes.auth import role_required
from services.camions import STATUTS_MANUELS, maj_statut_auto, serialiser, valider_camion

camions_bp = Blueprint("camions", __name__)
ECRITURE = ("admin", "operateur")


def _erreur(message, code=400):
    return jsonify({"erreur": message}), code


@camions_bp.get("/trucks")
@role_required(*ECRITURE)
def lister_camions():
    """
    Lister les camions (le statut automatique de maintenance est appliqué)
    ---
    tags:
      - Camions
    responses:
      200:
        description: Liste des camions
    """
    camions = Camion.query.order_by(Camion.id).all()
    for c in camions:
        maj_statut_auto(c)
    db.session.commit()
    return jsonify([serialiser(c) for c in camions]), 200


@camions_bp.get("/trucks/chauffeurs")
@role_required(*ECRITURE)
def lister_chauffeurs():
    """
    Chauffeurs actifs affectables à un camion (accessible à l'opérateur, contrairement à /api/users)
    ---
    tags:
      - Camions
    responses:
      200:
        description: Liste {id, nom}
    """
    chauffeurs = User.query.filter_by(role="chauffeur", actif=True).order_by(User.nom).all()
    return jsonify([{"id": u.id, "nom": u.nom} for u in chauffeurs]), 200


@camions_bp.post("/trucks")
@role_required(*ECRITURE)
def creer_camion():
    """
    Créer un camion
    ---
    tags:
      - Camions
    responses:
      201:
        description: Camion créé
      400:
        description: Données invalides (nom unique, capacité > 0...)
    """
    try:
        clean = valider_camion(request.get_json(silent=True) or {})
    except ValueError as e:
        return _erreur(str(e))
    camion = Camion(**clean)
    db.session.add(camion)
    db.session.commit()
    return jsonify(serialiser(camion)), 201


@camions_bp.put("/trucks/<int:cid>")
@role_required(*ECRITURE)
def modifier_camion(cid):
    """
    Modifier un camion (statut manuel autorisé : disponible ou maintenance)
    ---
    tags:
      - Camions
    responses:
      200:
        description: Camion modifié
      400:
        description: Données invalides
      404:
        description: Camion introuvable
    """
    camion = db.session.get(Camion, cid)
    if not camion:
        return _erreur("Camion introuvable", 404)
    data = request.get_json(silent=True) or {}
    try:
        clean = valider_camion(data, partiel=True, camion_id=cid)
        nouveau = data.get("statut")
        if nouveau is not None:
            if nouveau not in STATUTS_MANUELS:
                raise ValueError("Statut manuel autorisé : disponible ou maintenance")
            if camion.statut == "en_tournee":
                raise ValueError("Le camion est en tournée : statut non modifiable")
    except ValueError as e:
        return _erreur(str(e))

    for cle, val in clean.items():
        setattr(camion, cle, val)

    if nouveau == "disponible":
        # Remise en service = maintenance effectuée aujourd'hui, mais pas si le seuil km reste dépassé.
        if camion.km_total >= camion.seuil_maintenance_km:
            db.session.rollback()
            return _erreur("Seuil de maintenance atteint : relevez le seuil (km) avant la remise en service")
        camion.date_derniere_maintenance = datetime.now(timezone.utc).replace(tzinfo=None)
    if nouveau:
        camion.statut = nouveau
    maj_statut_auto(camion)
    db.session.commit()
    return jsonify(serialiser(camion)), 200


@camions_bp.delete("/trucks/<int:cid>")
@role_required(*ECRITURE)
def supprimer_camion(cid):
    """
    Supprimer un camion (refusé s'il est en tournée ou a un historique de tournées)
    ---
    tags:
      - Camions
    responses:
      200:
        description: Camion supprimé
      400:
        description: Suppression impossible
      404:
        description: Camion introuvable
    """
    camion = db.session.get(Camion, cid)
    if not camion:
        return _erreur("Camion introuvable", 404)
    if camion.statut == "en_tournee":
        return _erreur("Impossible de supprimer un camion en tournée")
    if db.session.query(Tournee.id).filter_by(camion_id=cid).first():
        return _erreur("Ce camion a un historique de tournées : mettez-le en maintenance plutôt que de le supprimer")
    db.session.delete(camion)
    db.session.commit()
    return jsonify({"ok": True}), 200


@camions_bp.get("/trucks/<int:cid>/historique")
@role_required(*ECRITURE)
def historique_camion(cid):
    """
    Historique des tournées d'un camion (F-CAM-05)
    ---
    tags:
      - Camions
    responses:
      200:
        description: Tournées du camion, la plus récente d'abord
      404:
        description: Camion introuvable
    """
    if not db.session.get(Camion, cid):
        return _erreur("Camion introuvable", 404)
    tournees = Tournee.query.filter_by(camion_id=cid).order_by(Tournee.date.desc()).all()
    return jsonify([t.to_dict() for t in tournees]), 200
