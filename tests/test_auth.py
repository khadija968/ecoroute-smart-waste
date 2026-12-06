import pytest
from app import create_app
from config import Config
from models import Camion, Depot, Parametre, PointCollecte, User, db
from routes.auth import REVOKED_TOKENS


@pytest.fixture
def client(tmp_path):
    REVOKED_TOKENS.clear()

    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'test.db'}"
        SQLALCHEMY_ENGINE_OPTIONS = {}

    app = create_app(TestConfig)

    with app.app_context():
        db.create_all()

        admin = User(nom="Admin Test", email="admin@test.ma", role="admin", actif=True)
        admin.set_password("admin123")

        operateur = User(nom="Operateur Test", email="op@test.ma", role="operateur", actif=True)
        operateur.set_password("op1234")

        chauffeur = User(nom="Chauffeur Test", email="ch@test.ma", role="chauffeur", actif=True)
        chauffeur.set_password("ch1234")

        inactif = User(nom="Inactif", email="inactif@test.ma", role="operateur", actif=False)
        inactif.set_password("inactif123")

        depot = Depot(nom="Depot Test", lat=30.4620, lng=-8.8500, ville="Taroudant")
        p1 = PointCollecte(
            nom="Hopital", lat=30.47, lng=-8.87, type="hopital",
            kg_estime=300, niveau_remplissage="plein", priorite="haute",
            taux_remplissage_pct=85, actif=True,
        )
        p2 = PointCollecte(
            nom="Quartier", lat=30.46, lng=-8.86, type="quartier",
            kg_estime=150, niveau_remplissage="moyen", priorite="moyenne",
            taux_remplissage_pct=50, actif=True,
        )
        camion = Camion(
            nom="Camion 01", capacite_kg=1000, statut="disponible",
            km_total=1000, seuil_maintenance_km=10000, conso_l_100km=25,
        )

        params = {
            "poids_remplissage": "0.40",
            "poids_jours": "0.25",
            "poids_type": "0.20",
            "poids_kg": "0.15",
            "seuil_haute": "70",
            "seuil_moyenne": "40",
            "vitesse_moyenne_kmh": "30",
            "algorithme_defaut": "ortools_vrp",
            "rayon_ville_km": "25",
            "co2_kg_par_litre": "2.68",
        }
        db.session.add_all([admin, operateur, chauffeur, inactif, depot, p1, p2, camion])
        for k, v in params.items():
            db.session.add(Parametre(cle=k, valeur=v))
        db.session.commit()

        yield app.test_client()

        db.session.remove()
        db.drop_all()


def _login(client, email, mot_de_passe):
    res = client.post(
        "/api/auth/login",
        json={"email": email, "mot_de_passe": mot_de_passe},
    )
    return res


def _auth_header(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------- TESTS AUTH ---------------- #


def test_healthcheck(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "ok"


def test_login_succes_et_echecs(client):
    # Succès admin
    res = _login(client, "admin@test.ma", "admin123")
    assert res.status_code == 200
    data = res.get_json()
    assert "access_token" in data
    assert data["user"]["role"] == "admin"

    # Mauvais mot de passe -> 401
    res_bad = _login(client, "admin@test.ma", "faux_mdp")
    assert res_bad.status_code == 401
    assert "erreur" in res_bad.get_json()

    # Compte désactivé -> 403
    res_inactif = _login(client, "inactif@test.ma", "inactif123")
    assert res_inactif.status_code == 403

    # Champs vides -> 400
    res_vide = _login(client, "", "")
    assert res_vide.status_code == 400


def test_me_et_logout_revocation(client):
    # Sans token -> 401
    assert client.get("/api/auth/me").status_code == 401

    token = _login(client, "op@test.ma", "op1234").get_json()["access_token"]
    headers = _auth_header(token)

    # Profil OK
    res_me = client.get("/api/auth/me", headers=headers)
    assert res_me.status_code == 200
    assert res_me.get_json()["user"]["email"] == "op@test.ma"

    # Déconnexion -> révoque le token
    res_out = client.post("/api/auth/logout", headers=headers)
    assert res_out.status_code == 200

    # Réutilisation du même token -> 401
    res_after = client.get("/api/auth/me", headers=headers)
    assert res_after.status_code == 401


# ---------------- TESTS ROLES & USERS ---------------- #


def test_crud_users_admin_et_droits(client):
    token_ch = _login(client, "ch@test.ma", "ch1234").get_json()["access_token"]
    token_admin = _login(client, "admin@test.ma", "admin123").get_json()["access_token"]

    # Chauffeur interdit sur /api/users -> 403
    assert client.get("/api/users", headers=_auth_header(token_ch)).status_code == 403

    # Admin liste -> 200
    res_list = client.get("/api/users", headers=_auth_header(token_admin))
    assert res_list.status_code == 200
    assert len(res_list.get_json()["users"]) == 4

    # Admin crée un utilisateur -> 201
    res_create = client.post(
        "/api/users",
        headers=_auth_header(token_admin),
        json={
            "nom": "Nouveau Op",
            "email": "nouveau@test.ma",
            "mot_de_passe": "secret123",
            "role": "operateur",
        },
    )
    assert res_create.status_code == 201
    new_id = res_create.get_json()["user"]["id"]

    # Doublon email -> 400
    res_dup = client.post(
        "/api/users",
        headers=_auth_header(token_admin),
        json={
            "nom": "Doublon",
            "email": "nouveau@test.ma",
            "mot_de_passe": "secret123",
            "role": "operateur",
        },
    )
    assert res_dup.status_code == 400

    # Modification -> 200
    res_put = client.put(
        f"/api/users/{new_id}",
        headers=_auth_header(token_admin),
        json={"nom": "Op Modifie"},
    )
    assert res_put.status_code == 200
    assert res_put.get_json()["user"]["nom"] == "Op Modifie"

    # Désactivation -> 200
    res_del = client.delete(f"/api/users/{new_id}", headers=_auth_header(token_admin))
    assert res_del.status_code == 200
    assert res_del.get_json()["user"]["actif"] is False


# ---------------- TESTS PARAMETRES ---------------- #


def test_parametres_lecture_et_modification(client):
    token_op = _login(client, "op@test.ma", "op1234").get_json()["access_token"]
    token_admin = _login(client, "admin@test.ma", "admin123").get_json()["access_token"]

    # Opérateur peut lire (200) mais pas modifier (403)
    assert client.get("/api/parametres", headers=_auth_header(token_op)).status_code == 200
    assert (
        client.put(
            "/api/parametres",
            headers=_auth_header(token_op),
            json={"parametres": {"vitesse_moyenne_kmh": 40}},
        ).status_code
        == 403
    )

    # Admin modifie -> 200
    res_ok = client.put(
        "/api/parametres",
        headers=_auth_header(token_admin),
        json={"parametres": {"vitesse_moyenne_kmh": 35}},
    )
    assert res_ok.status_code == 200
    assert res_ok.get_json()["parametres"]["vitesse_moyenne_kmh"] == "35"

    # Seuils incohérents -> 400
    res_seuils = client.put(
        "/api/parametres",
        headers=_auth_header(token_admin),
        json={"parametres": {"seuil_haute": 30, "seuil_moyenne": 50}},
    )
    assert res_seuils.status_code == 400

    # Somme pondérations != 1 -> 400
    res_poids = client.put(
        "/api/parametres",
        headers=_auth_header(token_admin),
        json={"parametres": {"poids_remplissage": 0.90}},
    )
    assert res_poids.status_code == 400


# ---------------- TESTS DASHBOARD & STATS ---------------- #


def test_dashboard_et_stats(client):
    token_ch = _login(client, "ch@test.ma", "ch1234").get_json()["access_token"]
    token_op = _login(client, "op@test.ma", "op1234").get_json()["access_token"]

    # Chauffeur interdit -> 403
    assert client.get("/api/dashboard", headers=_auth_header(token_ch)).status_code == 403

    # Opérateur -> 200 et valeurs exactes
    res_dash = client.get("/api/dashboard", headers=_auth_header(token_op))
    assert res_dash.status_code == 200
    dash = res_dash.get_json()
    assert dash["kpi"]["nb_points"] == 2
    assert dash["kpi"]["kg_a_collecter"] == 450.0
    assert dash["kpi"]["capacite_disponible_kg"] == 1000.0
    assert dash["alerte_capacite"] is False
    assert len(dash["top5_critiques"]) == 2

    # Stats période
    res_stats = client.get("/api/stats?periode=semaine", headers=_auth_header(token_op))
    assert res_stats.status_code == 200
    assert "resume" in res_stats.get_json()

    # Période invalide -> 400
    assert client.get("/api/stats?periode=invalide", headers=_auth_header(token_op)).status_code == 400