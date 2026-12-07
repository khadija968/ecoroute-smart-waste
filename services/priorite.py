"""Score de priorité (cahier des charges §7.3).

Les pondérations et seuils sont lus dans la table `parametres` (écran Paramètres du Membre 1) ;
PARAMS_DEFAUT sert de repli si une clé manque.
"""
from datetime import datetime, timezone

from models import Parametre

PARAMS_DEFAUT = {
    "poids_remplissage": 0.40,
    "poids_jours": 0.25,
    "poids_type": 0.20,
    "poids_kg": 0.15,
    "seuil_haute": 70.0,
    "seuil_moyenne": 40.0,
    "jours_max": 7,   # au-delà : jours depuis la dernière collecte normalisés = 1
    "kg_max": 450,    # kg normalisés = kg / kg_max (plafonné à 1)
}

# Valeurs de l'enum `type` du modèle PointCollecte (sans accents).
POIDS_TYPE_LIEU = {"hopital": 1.0, "marche": 0.9, "ecole": 0.6, "gare": 0.6, "quartier": 0.5}
POIDS_TYPE_AUTRE = 0.3

# Taux de remplissage (%) déduit du niveau quand le taux n'est pas fourni.
TAUX_PAR_NIVEAU = {"vide": 10.0, "moyen": 40.0, "plein": 75.0, "debordant": 100.0}


def charger_params():
    """Lit les paramètres en base (table parametres) par-dessus les valeurs par défaut."""
    params = dict(PARAMS_DEFAUT)
    for ligne in Parametre.query.filter(Parametre.cle.in_(list(PARAMS_DEFAUT))).all():
        try:
            params[ligne.cle] = float(ligne.valeur)
        except (TypeError, ValueError):
            pass
    return params


def calcul_score(point, params=None, maintenant=None):
    """Score 0-100. Formule du cahier : 0,40 remplissage + 0,25 jours + 0,20 type + 0,15 kg."""
    p = {**PARAMS_DEFAUT, **(params or {})}
    maintenant = maintenant or datetime.now(timezone.utc).replace(tzinfo=None)

    remplissage = min(max((point.taux_remplissage_pct or 0) / 100.0, 0), 1)
    if point.derniere_collecte:
        derniere = point.derniere_collecte.replace(tzinfo=None)
        jours_norm = min(max((maintenant - derniere).days, 0) / p["jours_max"], 1)
    else:
        jours_norm = 1.0  # jamais collecté
    poids_lieu = POIDS_TYPE_LIEU.get(point.type, POIDS_TYPE_AUTRE)
    kg_norm = min(max(point.kg_estime or 0, 0) / p["kg_max"], 1)

    score = (
        p["poids_remplissage"] * remplissage
        + p["poids_jours"] * jours_norm
        + p["poids_type"] * poids_lieu
        + p["poids_kg"] * kg_norm
    ) * 100
    return round(score, 1)


def score_vers_priorite(score, params=None):
    p = {**PARAMS_DEFAUT, **(params or {})}
    if score >= p["seuil_haute"]:
        return "haute"
    if score >= p["seuil_moyenne"]:
        return "moyenne"
    return "basse"


def appliquer_priorite(point, params=None):
    """F-PRIO-02 : ne recalcule que si priorite_mode == 'automatique'."""
    if point.priorite_mode == "automatique":
        params = params or charger_params()
        point.priorite = score_vers_priorite(calcul_score(point, params), params)
    return point.priorite
