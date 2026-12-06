from collections import defaultdict
from datetime import datetime, timedelta, timezone
from models import Camion, PointCollecte, Tournee

PRIORITE_ORDRE = {"haute": 0, "moyenne": 1, "basse": 2}


def _now_naive_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_dashboard_data() -> dict:
    """Calcule les 5 KPI, la répartition par priorité, l'alerte capacité et le Top 5."""
    points_actifs = PointCollecte.query.filter_by(actif=True).all()
    camions = Camion.query.all()

    nb_points = len(points_actifs)
    kg_a_collecter = round(sum(p.kg_estime for p in points_actifs), 2)
    nb_points_prioritaires = sum(1 for p in points_actifs if p.priorite == "haute")

    camions_dispo = [c for c in camions if c.statut == "disponible"]
    nb_camions_disponibles = len(camions_dispo)
    nb_camions_total = len(camions)
    capacite_disponible_kg = round(sum(c.capacite_kg for c in camions_dispo), 2)

    # Répartition des déchets par priorité
    kg_par_prio = {"haute": 0.0, "moyenne": 0.0, "basse": 0.0}
    for p in points_actifs:
        if p.priorite in kg_par_prio:
            kg_par_prio[p.priorite] += p.kg_estime

    repartition_priorite = {}
    for prio, kg in kg_par_prio.items():
        pct = round((kg / kg_a_collecter) * 100, 1) if kg_a_collecter > 0 else 0.0
        repartition_priorite[prio] = {"kg": round(kg, 2), "pourcentage": pct}

    # Alerte capacité
    alerte_capacite = kg_a_collecter > capacite_disponible_kg
    ecart_capacite_kg = round(kg_a_collecter - capacite_disponible_kg, 2)

    # Top 5 points les plus critiques (avec déchets > 0)
    points_a_vider = [p for p in points_actifs if p.kg_estime > 0]
    points_tries = sorted(
        points_a_vider,
        key=lambda p: (
            PRIORITE_ORDRE.get(p.priorite, 9),
            -p.taux_remplissage_pct,
            -p.kg_estime,
        ),
    )
    top5_critiques = [p.to_dict() for p in points_tries[:5]]

    return {
        "kpi": {
            "nb_points": nb_points,
            "kg_a_collecter": kg_a_collecter,
            "nb_points_prioritaires": nb_points_prioritaires,
            "camions_disponibles": nb_camions_disponibles,
            "camions_total": nb_camions_total,
            "capacite_disponible_kg": capacite_disponible_kg,
        },
        "repartition_priorite": repartition_priorite,
        "alerte_capacite": alerte_capacite,
        "ecart_capacite_kg": ecart_capacite_kg,
        "top5_critiques": top5_critiques,
    }


def _calculer_kg_collectes_tournee(tournee: Tournee) -> float:
    """Somme des kg réels saisis sur les points collectés, sinon charge_kg."""
    reels = [
        tp.kg_reel
        for tp in tournee.points
        if tp.collecte and tp.kg_reel is not None
    ]
    if reels:
        return sum(reels)
    return tournee.charge_kg or 0.0


def get_stats_data(
    periode: str = "semaine",
    date_debut: datetime | None = None,
    date_fin: datetime | None = None,
) -> dict:
    """Calcule les statistiques agrégées et les séries chronologiques par période."""
    now = _now_naive_utc()

    if date_debut is None:
        if periode == "jour":
            date_debut = now - timedelta(days=1)
        elif periode == "semaine":
            date_debut = now - timedelta(days=7)
        elif periode == "mois":
            date_debut = now - timedelta(days=30)
        elif periode == "tout":
            date_debut = None
        else:
            date_debut = now - timedelta(days=7)

    query = Tournee.query
    if date_debut is not None:
        query = query.filter(Tournee.date >= date_debut)
    if date_fin is not None:
        query = query.filter(Tournee.date <= date_fin)

    tournees = query.order_by(Tournee.date.asc()).all()

    tournees_terminees = [t for t in tournees if t.statut == "terminee"]
    nb_tournees = len(tournees)
    nb_terminees = len(tournees_terminees)

    kg_collectes = round(
        sum(_calculer_kg_collectes_tournee(t) for t in tournees_terminees), 2
    )
    km_parcourus = round(sum(t.distance_km for t in tournees), 2)
    co2_total_kg = round(sum(t.co2_kg for t in tournees), 2)

    taux_moyen = (
        round(sum(t.taux_remplissage_camion for t in tournees) / nb_tournees, 1)
        if nb_tournees > 0
        else 0.0
    )

    # Regroupement chronologique par date (YYYY-MM-DD) pour Chart.js
    par_jour = defaultdict(
        lambda: {"kg": 0.0, "km": 0.0, "co2": 0.0, "taux_sum": 0.0, "count": 0}
    )
    for t in tournees:
        cle_date = t.date.strftime("%Y-%m-%d") if t.date else "inconnu"
        if t.statut == "terminee":
            par_jour[cle_date]["kg"] += _calculer_kg_collectes_tournee(t)
        par_jour[cle_date]["km"] += t.distance_km
        par_jour[cle_date]["co2"] += t.co2_kg
        par_jour[cle_date]["taux_sum"] += t.taux_remplissage_camion
        par_jour[cle_date]["count"] += 1

    evolution = []
    for label in sorted(par_jour.keys()):
        bucket = par_jour[label]
        c = bucket["count"]
        evolution.append(
            {
                "date": label,
                "kg_collectes": round(bucket["kg"], 2),
                "distance_km": round(bucket["km"], 2),
                "co2_kg": round(bucket["co2"], 2),
                "taux_remplissage_moyen": round(bucket["taux_sum"] / c, 1) if c else 0.0,
            }
        )

    return {
        "periode": periode,
        "resume": {
            "nb_tournees": nb_tournees,
            "nb_tournees_terminees": nb_terminees,
            "kg_collectes": kg_collectes,
            "km_parcourus": km_parcourus,
            "taux_remplissage_moyen": taux_moyen,
            "co2_total_kg": co2_total_kg,
        },
        "evolution": evolution,
    }