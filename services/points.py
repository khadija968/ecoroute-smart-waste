"""Validation et règles métier des points de collecte (F-PT-08, F-PRIO-02)."""
import unicodedata

from models import Depot, Parametre, db
from services.geo import haversine_km
from services.priorite import TAUX_PAR_NIVEAU, appliquer_priorite

# Valeurs des enums du modèle PointCollecte (sans accents, comme dans seed.py).
TYPES = ["conteneur", "marche", "hopital", "ecole", "gare", "quartier", "decharge_sauvage"]
NIVEAUX = ["vide", "moyen", "plein", "debordant"]
PRIORITES = ["haute", "moyenne", "basse"]

DEPOT_DEFAUT = (30.4620, -8.8500)
RAYON_DEFAUT_KM = 25.0


def normaliser(valeur):
    """'Décharge sauvage' -> 'decharge_sauvage', 'Débordant' -> 'debordant' (CSV et saisies libres)."""
    if valeur is None:
        return None
    ascii_ = unicodedata.normalize("NFKD", str(valeur)).encode("ascii", "ignore").decode()
    return ascii_.strip().lower().replace(" ", "_").replace("-", "_")


def zone_ville():
    """(lat, lng, rayon_km) : dépôt et rayon_ville_km configurés dans l'écran Paramètres."""
    depot = Depot.query.first()
    lat, lng = (depot.lat, depot.lng) if depot else DEPOT_DEFAUT
    param = db.session.get(Parametre, "rayon_ville_km")
    try:
        rayon = float(param.valeur) if param else RAYON_DEFAUT_KM
    except ValueError:
        rayon = RAYON_DEFAUT_KM
    return lat, lng, rayon


def _nombre(valeur, libelle):
    try:
        return float(valeur)
    except (TypeError, ValueError):
        raise ValueError(f"{libelle} invalide")


def valider_point(data, partiel=False, zone=None):
    """Retourne les champs nettoyés ou lève ValueError(message clair)."""
    clean = {}

    if not partiel or "nom" in data:
        nom = (data.get("nom") or "").strip()
        if not nom:
            raise ValueError("Le nom est obligatoire")
        if len(nom) > 150:
            raise ValueError("Le nom dépasse 150 caractères")
        clean["nom"] = nom

    if not partiel or "lat" in data or "lng" in data:
        if "lat" not in data or "lng" not in data:
            raise ValueError("La position (lat, lng) est obligatoire")
        lat, lng = _nombre(data["lat"], "Latitude"), _nombre(data["lng"], "Longitude")
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError("Coordonnées hors limites")
        d_lat, d_lng, rayon = zone or zone_ville()
        if haversine_km(d_lat, d_lng, lat, lng) > rayon:
            raise ValueError("Le point est hors de la zone de la ville")
        clean["lat"], clean["lng"] = lat, lng

    if not partiel or "type" in data:
        t = normaliser(data.get("type")) or "conteneur"
        if t not in TYPES:
            raise ValueError("Type invalide")
        clean["type"] = t

    if not partiel or "kg_estime" in data:
        kg = _nombre(data.get("kg_estime"), "Quantité (kg)")
        if kg <= 0:
            raise ValueError("La quantité doit être supérieure à 0")
        clean["kg_estime"] = kg

    if data.get("niveau_remplissage") not in (None, ""):
        n = normaliser(data["niveau_remplissage"])
        if n not in NIVEAUX:
            raise ValueError("Niveau de remplissage invalide")
        clean["niveau_remplissage"] = n

    if data.get("taux_remplissage_pct") not in (None, ""):
        taux = _nombre(data["taux_remplissage_pct"], "Taux de remplissage")
        if not 0 <= taux <= 100:
            raise ValueError("Le taux de remplissage doit être entre 0 et 100")
        clean["taux_remplissage_pct"] = taux

    prio = normaliser(data.get("priorite"))
    if prio:
        if prio == "automatique":
            clean["priorite_mode"] = "automatique"
        elif prio in PRIORITES:
            clean["priorite_mode"], clean["priorite"] = "manuelle", prio
        else:
            raise ValueError("Priorité invalide")
    elif not partiel:
        clean["priorite_mode"] = "automatique"

    if "actif" in data:
        clean["actif"] = bool(data["actif"])
    return clean


def appliquer_point(point, clean, params=None):
    """Applique les champs validés, dérive le taux depuis le niveau, puis recalcule la priorité (mode auto)."""
    for cle, val in clean.items():
        setattr(point, cle, val)
    # Les défauts de colonne ne s'appliquent qu'au flush : on les fixe ici pour que le score soit juste.
    if point.type is None:
        point.type = "conteneur"
    if point.niveau_remplissage is None:
        point.niveau_remplissage = "moyen"
    if point.taux_remplissage_pct is None or (
        "niveau_remplissage" in clean and "taux_remplissage_pct" not in clean
    ):
        point.taux_remplissage_pct = TAUX_PAR_NIVEAU[point.niveau_remplissage]
    appliquer_priorite(point, params)
