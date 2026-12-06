"""Règles métier des camions (F-CAM-01 à F-CAM-06)."""
from datetime import datetime, timedelta, timezone

from flask import current_app

from models import Camion, User, db

STATUTS_MANUELS = ("disponible", "maintenance")  # « en_tournee » est géré par la planification
MAINTENANCE_DELAI_JOURS = 180


def _maintenant():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def delai_maintenance_jours():
    return current_app.config.get("MAINTENANCE_DELAI_JOURS", MAINTENANCE_DELAI_JOURS)


def maintenance_requise(camion):
    """F-CAM-03 : km_total >= seuil OU date de maintenance dépassée."""
    if camion.km_total >= camion.seuil_maintenance_km:
        return True
    if camion.date_derniere_maintenance:
        return (_maintenant() - camion.date_derniere_maintenance).days > delai_maintenance_jours()
    return False


def maj_statut_auto(camion):
    """Passe en maintenance si nécessaire. Ne touche jamais un camion en tournée."""
    if camion.statut != "en_tournee" and maintenance_requise(camion):
        camion.statut = "maintenance"


def serialiser(camion):
    """to_dict() du modèle + champs utiles à l'écran Camions."""
    data = camion.to_dict()
    data["km_avant_maintenance"] = max(camion.seuil_maintenance_km - camion.km_total, 0)
    data["prochaine_maintenance_date"] = (
        (camion.date_derniere_maintenance + timedelta(days=delai_maintenance_jours())).date().isoformat()
        if camion.date_derniere_maintenance else None
    )
    return data


def _nombre(valeur, libelle):
    try:
        return float(valeur)
    except (TypeError, ValueError):
        raise ValueError(f"{libelle} invalide")


def valider_camion(data, partiel=False, camion_id=None):
    clean = {}
    if not partiel or "nom" in data:
        nom = (data.get("nom") or "").strip()
        if not nom:
            raise ValueError("Le nom est obligatoire")
        if len(nom) > 100:
            raise ValueError("Le nom dépasse 100 caractères")
        existe = Camion.query.filter(db.func.lower(Camion.nom) == nom.lower())
        if camion_id:
            existe = existe.filter(Camion.id != camion_id)
        if existe.first():
            raise ValueError("Un camion porte déjà ce nom")
        clean["nom"] = nom
    if not partiel or "capacite_kg" in data:
        cap = _nombre(data.get("capacite_kg"), "Capacité")
        if cap <= 0:
            raise ValueError("La capacité doit être supérieure à 0")
        clean["capacite_kg"] = cap
    if data.get("conso_l_100km") not in (None, ""):
        conso = _nombre(data["conso_l_100km"], "Consommation")
        if conso < 0:
            raise ValueError("La consommation ne peut pas être négative")
        clean["conso_l_100km"] = conso
    if data.get("seuil_maintenance_km") not in (None, ""):
        seuil = _nombre(data["seuil_maintenance_km"], "Seuil de maintenance")
        if seuil <= 0:
            raise ValueError("Le seuil de maintenance doit être supérieur à 0")
        clean["seuil_maintenance_km"] = seuil
    if "km_total" in data:
        km = _nombre(data["km_total"], "Kilométrage")
        if km < 0:
            raise ValueError("Le kilométrage ne peut pas être négatif")
        clean["km_total"] = km
    if "chauffeur_id" in data:
        if data["chauffeur_id"] in (None, ""):
            clean["chauffeur_id"] = None
        else:
            try:
                cid = int(data["chauffeur_id"])
            except (TypeError, ValueError):
                raise ValueError("Chauffeur invalide")
            user = db.session.get(User, cid)
            if not user or user.role != "chauffeur" or not user.actif:
                raise ValueError("Chauffeur introuvable ou inactif")
            clean["chauffeur_id"] = cid
    return clean
