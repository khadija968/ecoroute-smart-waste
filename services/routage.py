import math
import requests
from flask import current_app


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distance à vol d'oiseau en kilomètres entre deux points GPS."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _matrice_haversine(coordonnees: list[tuple[float, float]]) -> list[list[float]]:
    n = len(coordonnees)
    matrice = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d = haversine_km(
                coordonnees[i][0],
                coordonnees[i][1],
                coordonnees[j][0],
                coordonnees[j][1],
            )
            matrice[i][j] = d
            matrice[j][i] = d
    return matrice


def construire_matrice_distances(
    coordonnees: list[tuple[float, float]], mode_routage: str = "osrm"
) -> tuple[list[list[float]], str]:
    """
    Construit la matrice des distances (en km) entre une liste de (lat, lng).
    Retourne (matrice_km, routage_effectivement_utilise).
    """
    n = len(coordonnees)
    if n <= 1:
        return [[0.0] * n for _ in range(n)], "haversine"

    if mode_routage != "osrm" or n > 95:
        return _matrice_haversine(coordonnees), "haversine"

    try:
        base_url = current_app.config.get("OSRM_URL", "https://router.project-osrm.org")
        timeout = current_app.config.get("OSRM_TIMEOUT_SEC", 4)
    except RuntimeError:
        base_url = "https://router.project-osrm.org"
        timeout = 4

    # OSRM attend lng,lat séparés par des points-virgules
    coords_str = ";".join(f"{lng},{lat}" for lat, lng in coordonnees)
    url = f"{base_url.rstrip('/')}/table/v1/driving/{coords_str}?annotations=distance"

    try:
        resp = requests.get(url, timeout=timeout)
        if resp.status_code != 200:
            return _matrice_haversine(coordonnees), "haversine"
        data = resp.json()
        if data.get("code") != "Ok" or "distances" not in data:
            return _matrice_haversine(coordonnees), "haversine"

        distances_m = data["distances"]
        matrice_km = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                val = distances_m[i][j]
                if val is None:
                    matrice_km[i][j] = haversine_km(
                        coordonnees[i][0],
                        coordonnees[i][1],
                        coordonnees[j][0],
                        coordonnees[j][1],
                    )
                else:
                    matrice_km[i][j] = float(val) / 1000.0
        return matrice_km, "osrm"
    except Exception:
        return _matrice_haversine(coordonnees), "haversine"