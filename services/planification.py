from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from services.routage import construire_matrice_distances

# Pénalités en mètres (proportionnelles 100 : 10 : 1 comme dans le cahier des charges)
PENALITES_PRIORITE = {
    "haute": 10_000_000,
    "moyenne": 1_000_000,
    "basse": 100_000,
}

ORDRE_PRIORITE_V1 = {"haute": 0, "moyenne": 1, "basse": 2}


def _calculer_indicateurs_trajet(
    distance_km: float,
    charge_kg: float,
    camion,
    vitesse_moyenne_kmh: float,
    co2_kg_par_litre: float,
) -> dict:
    taux = round((charge_kg / camion.capacite_kg) * 100, 1) if camion.capacite_kg > 0 else 0.0
    duree_min = round((distance_km / vitesse_moyenne_kmh) * 60, 0) if vitesse_moyenne_kmh > 0 else 0.0
    litres = (distance_km * camion.conso_l_100km) / 100.0
    co2_kg = round(litres * co2_kg_par_litre, 2)
    return {
        "distance_km": round(distance_km, 2),
        "charge_kg": round(charge_kg, 2),
        "taux_remplissage_camion": taux,
        "duree_estimee_min": int(duree_min),
        "co2_kg": co2_kg,
    }


def planifier_ortools(
    depot,
    points: list,
    camions: list,
    multi_voyages: bool = False,
    mode_routage: str = "osrm",
    vitesse_moyenne_kmh: float = 30.0,
    co2_kg_par_litre: float = 2.68,
) -> dict:
    """
    Moteur principal de planification via Google OR-Tools VRP.
    """
    if not points:
        return {
            "algorithme": "ortools_vrp",
            "routage_utilise": mode_routage,
            "tournees": [],
            "non_collectes": [],
            "distance_totale": 0.0,
            "co2_total_kg": 0.0,
        }

    if not camions:
        return {
            "algorithme": "ortools_vrp",
            "routage_utilise": "aucun",
            "tournees": [],
            "non_collectes": [
                {**p.to_dict(), "raison": "Aucun camion disponible"} for p in points
            ],
            "distance_totale": 0.0,
            "co2_total_kg": 0.0,
        }

    capacite_max = max(c.capacite_kg for c in camions)
    points_valides = []
    non_collectes = []

    for p in points:
        if p.kg_estime > capacite_max:
            non_collectes.append(
                {
                    **p.to_dict(),
                    "raison": f"Quantité ({p.kg_estime} kg) > capacité max ({capacite_max} kg)",
                }
            )
        else:
            points_valides.append(p)

    if not points_valides:
        return {
            "algorithme": "ortools_vrp",
            "routage_utilise": "aucun",
            "tournees": [],
            "non_collectes": non_collectes,
            "distance_totale": 0.0,
            "co2_total_kg": 0.0,
        }

    # Construction des nœuds : index 0 = dépôt, index 1..N = points_valides
    coordonnees = [(depot.lat, depot.lng)] + [(p.lat, p.lng) for p in points_valides]
    matrice_km, routage_utilise = construire_matrice_distances(
        coordonnees, mode_routage=mode_routage
    )

    # Véhicules virtuels (1 voyage par camion, ou jusqu'à 3 si multi_voyages=True)
    max_voyages = 3 if multi_voyages else 1
    vehicules = []
    for voyage_num in range(1, max_voyages + 1):
        for c in camions:
            vehicules.append({"camion": c, "voyage_num": voyage_num})

    num_nodes = len(coordonnees)
    num_vehicles = len(vehicules)

    manager = pywrapcp.RoutingIndexManager(num_nodes, num_vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)

    # Coût de trajet en mètres (entiers)
    def distance_callback(from_index, to_index):
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        return int(round(matrice_km[from_node][to_node] * 1000))

    transit_cb_idx = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    # Coût fixe croissant sur les voyages 2 et 3 pour privilégier le voyage 1
    for v_idx, v_info in enumerate(vehicules):
        if v_info["voyage_num"] > 1:
            routing.SetFixedCostOfVehicle((v_info["voyage_num"] - 1) * 5000, v_idx)

    # Contrainte de capacité (en dixièmes de kg pour garder 1 décimale)
    demands = [0] + [int(round(p.kg_estime * 10)) for p in points_valides]

    def demand_callback(from_index):
        node = manager.IndexToNode(from_index)
        return demands[node]

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    capacities = [int(round(v["camion"].capacite_kg * 10)) for v in vehicules]
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        capacities,
        True,
        "Capacity",
    )

    # Disjonctions : autorise l'abandon seulement si capacité insuffisante, avec pénalité de priorité
    for idx, pt in enumerate(points_valides, start=1):
        penalite = PENALITES_PRIORITE.get(pt.priorite, 100_000)
        routing.AddDisjunction([manager.NodeToIndex(idx)], penalite)

    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    search_params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    search_params.time_limit.seconds = 3

    solution = routing.SolveWithParameters(search_params)

    if not solution:
        for p in points_valides:
            non_collectes.append({**p.to_dict(), "raison": "Capacité insuffisante"})
        return {
            "algorithme": "ortools_vrp",
            "routage_utilise": routage_utilise,
            "tournees": [],
            "non_collectes": non_collectes,
            "distance_totale": 0.0,
            "co2_total_kg": 0.0,
        }

    tournees = []
    visites_indices = set()
    distance_totale = 0.0
    co2_total = 0.0

    for v_idx, v_info in enumerate(vehicules):
        index = routing.Start(v_idx)
        ordre = 1
        points_trajet = []
        charge_kg = 0.0
        dist_m = 0

        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node != 0:
                pt = points_valides[node - 1]
                visites_indices.add(node - 1)
                charge_kg += pt.kg_estime
                points_trajet.append({**pt.to_dict(), "ordre": ordre})
                ordre += 1
            next_index = solution.Value(routing.NextVar(index))
            dist_m += routing.GetArcCostForVehicle(index, next_index, v_idx)
            index = next_index

        if not points_trajet:
            continue

        dist_km = dist_m / 1000.0
        ind = _calculer_indicateurs_trajet(
            dist_km, charge_kg, v_info["camion"], vitesse_moyenne_kmh, co2_kg_par_litre
        )
        distance_totale += ind["distance_km"]
        co2_total += ind["co2_kg"]

        tournees.append(
            {
                "camion": v_info["camion"].to_dict(),
                "voyage_num": v_info["voyage_num"],
                "points": points_trajet,
                "charge": ind["charge_kg"],
                "taux": ind["taux_remplissage_camion"],
                "distance_km": ind["distance_km"],
                "duree_min": ind["duree_estimee_min"],
                "co2_kg": ind["co2_kg"],
            }
        )

    for idx, pt in enumerate(points_valides):
        if idx not in visites_indices:
            non_collectes.append({**pt.to_dict(), "raison": "Capacité insuffisante"})

    return {
        "algorithme": "ortools_vrp",
        "routage_utilise": routage_utilise,
        "tournees": tournees,
        "non_collectes": non_collectes,
        "distance_totale": round(distance_totale, 2),
        "co2_total_kg": round(co2_total, 2),
    }


def planifier_glouton_v1(
    depot,
    points: list,
    camions: list,
    mode_routage: str = "haversine",
    vitesse_moyenne_kmh: float = 30.0,
    co2_kg_par_litre: float = 2.68,
) -> dict:
    """
    Algorithme Glouton v1 (référence uniquement pour le benchmark de comparaison).
    Trie par priorité puis distance au dépôt, et remplit les camions séquentiellement.
    """
    if not points or not camions:
        return {"algorithme": "glouton_v1", "tournees": [], "non_collectes": [], "distance_totale": 0.0}

    coordonnees = [(depot.lat, depot.lng)] + [(p.lat, p.lng) for p in points]
    matrice_km, routage_utilise = construire_matrice_distances(
        coordonnees, mode_routage=mode_routage
    )

    index_map = {p.id: idx for idx, p in enumerate(points, start=1)}
    points_tries = sorted(
        points,
        key=lambda p: (ORDRE_PRIORITE_V1.get(p.priorite, 9), matrice_km[0][index_map[p.id]]),
    )

    restants = list(points_tries)
    tournees = []
    distance_totale = 0.0

    for camion in camions:
        charge = 0.0
        trajet = []
        nouveau_restants = []
        for p in restants:
            if charge + p.kg_estime <= camion.capacite_kg:
                charge += p.kg_estime
                trajet.append(p)
            else:
                nouveau_restants.append(p)
        restants = nouveau_restants

        if not trajet:
            continue

        # Calcul distance dépôt -> p1 -> p2 ... -> dépôt
        dist_km = 0.0
        prev_idx = 0
        points_ord = []
        for ordre, pt in enumerate(trajet, start=1):
            cur_idx = index_map[pt.id]
            dist_km += matrice_km[prev_idx][cur_idx]
            prev_idx = cur_idx
            points_ord.append({**pt.to_dict(), "ordre": ordre})
        dist_km += matrice_km[prev_idx][0]

        ind = _calculer_indicateurs_trajet(
            dist_km, charge, camion, vitesse_moyenne_kmh, co2_kg_par_litre
        )
        distance_totale += ind["distance_km"]
        tournees.append(
            {
                "camion": camion.to_dict(),
                "voyage_num": 1,
                "points": points_ord,
                "charge": ind["charge_kg"],
                "taux": ind["taux_remplissage_camion"],
                "distance_km": ind["distance_km"],
                "duree_min": ind["duree_estimee_min"],
                "co2_kg": ind["co2_kg"],
            }
        )

    return {
        "algorithme": "glouton_v1",
        "routage_utilise": routage_utilise,
        "tournees": tournees,
        "non_collectes": [{**p.to_dict(), "raison": "Capacité insuffisante"} for p in restants],
        "distance_totale": round(distance_totale, 2),
    }