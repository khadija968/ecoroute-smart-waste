"""Tests Membre 2 : points de collecte, priorité automatique, camions (JWT + rôles inclus)."""
import io
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from config import Config
from models import Camion, Depot, Parametre, PointCollecte, Tournee, TourneePoint, User, db
from routes.auth import REVOKED_TOKENS
from services.priorite import calcul_score, score_vers_priorite

PARAMS = {
    "poids_remplissage": "0.40", "poids_jours": "0.25", "poids_type": "0.20", "poids_kg": "0.15",
    "seuil_haute": "70", "seuil_moyenne": "40", "vitesse_moyenne_kmh": "30",
    "algorithme_defaut": "ortools_vrp", "rayon_ville_km": "25", "co2_kg_par_litre": "2.68",
}
POINT = {"nom": "Conteneur test", "lat": 30.465, "lng": -8.855, "type": "conteneur", "kg_estime": 200}
CAMION = {"nom": "Camion A", "capacite_kg": 1500, "conso_l_100km": 28, "seuil_maintenance_km": 10000}


@pytest.fixture
def ctx(tmp_path):
    REVOKED_TOKENS.clear()

    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'pc.db'}"
        SQLALCHEMY_ENGINE_OPTIONS = {}

    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        for nom, email, role in [("Admin", "admin@t.ma", "admin"), ("Op", "op@t.ma", "operateur"),
                                 ("Chauffeur", "ch@t.ma", "chauffeur")]:
            u = User(nom=nom, email=email, role=role, actif=True)
            u.set_password("pass1234")
            db.session.add(u)
        db.session.add(Depot(nom="Depot", lat=30.4620, lng=-8.8500, ville="Taroudant"))
        db.session.add_all([Parametre(cle=k, valeur=v) for k, v in PARAMS.items()])
        db.session.commit()
        client = app.test_client()
        tokens = {}
        for email in ("admin@t.ma", "op@t.ma", "ch@t.ma"):
            r = client.post("/api/auth/login", json={"email": email, "mot_de_passe": "pass1234"})
            tokens[email.split("@")[0]] = {"Authorization": "Bearer " + r.get_json()["access_token"]}
        yield client, tokens["op"], tokens
        db.session.remove()
        db.drop_all()


# ------------------------------------------------------------ points
def test_points_exigent_auth_et_role(ctx):
    client, op, tokens = ctx
    assert client.get("/api/points").status_code == 401
    assert client.get("/api/points", headers=tokens["ch"]).status_code == 403
    assert client.get("/api/points", headers=op).status_code == 200


def test_creer_point_priorite_auto_et_taux_derive(ctx):
    client, op, _ = ctx
    r = client.post("/api/points", headers=op, json={**POINT, "niveau_remplissage": "debordant", "priorite": "automatique"})
    assert r.status_code == 201
    d = r.get_json()
    assert d["priorite_mode"] == "automatique" and d["taux_remplissage_pct"] == 100.0
    assert d["priorite"] in ("haute", "moyenne", "basse")


def test_valeurs_avec_accents_acceptees(ctx):
    client, op, _ = ctx
    r = client.post("/api/points", headers=op, json={**POINT, "type": "Décharge sauvage", "niveau_remplissage": "Débordant"})
    assert r.status_code == 201
    assert r.get_json()["type"] == "decharge_sauvage" and r.get_json()["niveau_remplissage"] == "debordant"


def test_priorite_manuelle_conservee(ctx):
    client, op, _ = ctx
    d = client.post("/api/points", headers=op, json={**POINT, "priorite": "basse", "niveau_remplissage": "debordant"}).get_json()
    assert d["priorite"] == "basse" and d["priorite_mode"] == "manuelle"
    d2 = client.put(f"/api/points/{d['id']}", headers=op, json={"kg_estime": 400}).get_json()
    assert d2["priorite"] == "basse"
    d3 = client.put(f"/api/points/{d['id']}", headers=op, json={"priorite": "automatique"}).get_json()
    assert d3["priorite_mode"] == "automatique"


def test_validations(ctx):
    client, op, _ = ctx
    for kg in (0, -5, "abc"):
        r = client.post("/api/points", headers=op, json={**POINT, "kg_estime": kg})
        assert r.status_code == 400 and "erreur" in r.get_json()
    assert client.post("/api/points", headers=op, json={**POINT, "nom": "  "}).status_code == 400
    assert client.post("/api/points", headers=op, json={**POINT, "type": "piscine"}).status_code == 400
    r = client.post("/api/points", headers=op, json={**POINT, "lat": 33.57, "lng": -7.58})  # Casablanca
    assert r.status_code == 400 and "zone" in r.get_json()["erreur"]


def test_zone_suit_les_parametres(ctx):
    client, op, tokens = ctx
    lointain = {**POINT, "lat": 30.60, "lng": -8.85}  # ~15,5 km du dépôt
    assert client.post("/api/points", headers=op, json=lointain).status_code == 201
    client.put("/api/parametres", headers=tokens["admin"], json={"parametres": {"rayon_ville_km": 5}})
    assert client.post("/api/points", headers=op, json=lointain).status_code == 400


def test_seuils_lus_dans_parametres(ctx):
    client, op, tokens = ctx
    base = {**POINT, "type": "marche", "kg_estime": 450, "niveau_remplissage": "plein"}
    avant = client.post("/api/points", headers=op, json=base).get_json()["priorite"]
    client.put("/api/parametres", headers=tokens["admin"], json={"parametres": {"seuil_haute": 99, "seuil_moyenne": 98}})
    apres = client.post("/api/points", headers=op, json=base).get_json()["priorite"]
    assert avant == "haute" and apres == "basse"


def test_modifier_supprimer_404_json(ctx):
    client, op, _ = ctx
    pid = client.post("/api/points", headers=op, json=POINT).get_json()["id"]
    assert client.put(f"/api/points/{pid}", headers=op, json={"nom": "Nouveau"}).get_json()["nom"] == "Nouveau"
    assert client.delete(f"/api/points/{pid}", headers=op).get_json()["desactive"] is False
    r = client.get(f"/api/points/{pid}", headers=op)
    assert r.status_code == 404 and r.get_json() == {"erreur": "Point introuvable"}


def test_desactiver_et_point_deja_en_tournee(ctx):
    client, op, _ = ctx
    pid = client.post("/api/points", headers=op, json=POINT).get_json()["id"]
    client.delete(f"/api/points/{pid}?desactiver=1", headers=op)
    assert client.get(f"/api/points/{pid}", headers=op).get_json()["actif"] is False

    pid2 = client.post("/api/points", headers=op, json=POINT).get_json()["id"]
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    t = Tournee(camion_id=cid, depot_id=Depot.query.first().id, cree_par=User.query.first().id)
    db.session.add(t)
    db.session.flush()
    db.session.add(TourneePoint(tournee_id=t.id, point_id=pid2, ordre=1))
    db.session.commit()
    r = client.delete(f"/api/points/{pid2}", headers=op)
    assert r.status_code == 200 and r.get_json()["desactive"] is True  # pas d'IntegrityError
    assert db.session.get(PointCollecte, pid2).actif is False


def test_filtres(ctx):
    client, op, _ = ctx
    client.post("/api/points", headers=op, json={**POINT, "nom": "Marché Nord", "type": "marché", "priorite": "haute"})
    client.post("/api/points", headers=op, json={**POINT, "nom": "Ecole Sud", "type": "école", "priorite": "basse"})
    assert len(client.get("/api/points?type=marche", headers=op).get_json()) == 1
    assert len(client.get("/api/points?priorite=basse", headers=op).get_json()) == 1
    assert len(client.get("/api/points?q=nord", headers=op).get_json()) == 1


def test_import_export_csv(ctx):
    client, op, _ = ctx
    csv_txt = ("nom,lat,lng,type,kg_estime,niveau_remplissage,priorite\n"
               "A,30.46,-8.85,conteneur,100,plein,automatique\n"
               "B,30.46,-8.85,conteneur,-3,plein,haute\n"
               "C,30.46,-8.85,marché,80,débordant,haute\n")
    r = client.post("/api/points/import", headers=op, content_type="multipart/form-data",
                    data={"fichier": (io.BytesIO(csv_txt.encode()), "p.csv")})
    assert r.status_code == 201
    assert r.get_json()["importes"] == 2 and r.get_json()["erreurs"][0]["ligne"] == 3
    exp = client.get("/api/points/export", headers=op)
    assert exp.mimetype == "text/csv" and "A,30.46" in exp.get_data(as_text=True)
    assert client.post("/api/points/import", headers=op, content_type="multipart/form-data",
                       data={"fichier": (io.BytesIO(b"x,y\n1,2\n"), "p.csv")}).status_code == 400


def test_score_pur():
    hopital = PointCollecte(type="hopital", kg_estime=400, taux_remplissage_pct=100, derniere_collecte=None)
    assert score_vers_priorite(calcul_score(hopital)) == "haute"
    vide = PointCollecte(type="conteneur", kg_estime=10, taux_remplissage_pct=5,
                         derniere_collecte=datetime.now(timezone.utc) - timedelta(days=1))
    assert score_vers_priorite(calcul_score(vide)) == "basse"
    assert 0 <= calcul_score(PointCollecte(type="hopital", kg_estime=9999, taux_remplissage_pct=100)) <= 100


# ------------------------------------------------------------ camions
def test_camions_auth_et_creation(ctx):
    client, op, tokens = ctx
    assert client.get("/api/trucks").status_code == 401
    assert client.get("/api/trucks", headers=tokens["ch"]).status_code == 403
    r = client.post("/api/trucks", headers=op, json=CAMION)
    assert r.status_code == 201 and r.get_json()["statut"] == "disponible"


def test_capacite_positive_et_nom_unique(ctx):
    client, op, _ = ctx
    assert client.post("/api/trucks", headers=op, json={**CAMION, "capacite_kg": 0}).status_code == 400
    client.post("/api/trucks", headers=op, json=CAMION)
    r = client.post("/api/trucks", headers=op, json={**CAMION, "nom": "camion a"})
    assert r.status_code == 400 and "nom" in r.get_json()["erreur"]


def test_chauffeur_doit_etre_un_chauffeur_actif(ctx):
    client, op, _ = ctx
    ids = {u.role: u.id for u in User.query.all()}
    r = client.post("/api/trucks", headers=op, json={**CAMION, "chauffeur_id": ids["chauffeur"]})
    assert r.status_code == 201 and r.get_json()["chauffeur_nom"] == "Chauffeur"
    r = client.post("/api/trucks", headers=op, json={**CAMION, "nom": "B", "chauffeur_id": ids["admin"]})
    assert r.status_code == 400
    assert [c["nom"] for c in client.get("/api/trucks/chauffeurs", headers=op).get_json()] == ["Chauffeur"]


def test_statut_manuel_et_refus_en_tournee(ctx):
    client, op, _ = ctx
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    assert client.put(f"/api/trucks/{cid}", headers=op, json={"statut": "maintenance"}).get_json()["statut"] == "maintenance"
    assert client.put(f"/api/trucks/{cid}", headers=op, json={"statut": "en_tournee"}).status_code == 400


def test_statut_auto_km_et_date(ctx):
    client, op, _ = ctx
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    client.put(f"/api/trucks/{cid}", headers=op, json={"km_total": 10050})
    assert client.get("/api/trucks", headers=op).get_json()[0]["statut"] == "maintenance"

    cid2 = client.post("/api/trucks", headers=op, json={**CAMION, "nom": "Camion B"}).get_json()["id"]
    db.session.get(Camion, cid2).date_derniere_maintenance = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=400)
    db.session.commit()
    statuts = {c["nom"]: c["statut"] for c in client.get("/api/trucks", headers=op).get_json()}
    assert statuts["Camion B"] == "maintenance"


def test_en_tournee_protege(ctx):
    client, op, _ = ctx
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    c = db.session.get(Camion, cid)
    c.statut, c.km_total = "en_tournee", 99999
    db.session.commit()
    assert client.get("/api/trucks", headers=op).get_json()[0]["statut"] == "en_tournee"
    assert client.delete(f"/api/trucks/{cid}", headers=op).status_code == 400


def test_remise_en_service(ctx):
    client, op, _ = ctx
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    client.put(f"/api/trucks/{cid}", headers=op, json={"km_total": 10050})
    assert client.put(f"/api/trucks/{cid}", headers=op, json={"statut": "disponible"}).status_code == 400
    r = client.put(f"/api/trucks/{cid}", headers=op, json={"statut": "disponible", "seuil_maintenance_km": 20000})
    assert r.status_code == 200 and r.get_json()["statut"] == "disponible"


def test_historique_et_suppression_avec_tournees(ctx):
    client, op, _ = ctx
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    assert client.get(f"/api/trucks/{cid}/historique", headers=op).get_json() == []
    db.session.add(Tournee(camion_id=cid, depot_id=Depot.query.first().id, cree_par=User.query.first().id,
                           distance_km=12.5, charge_kg=800))
    db.session.commit()
    histo = client.get(f"/api/trucks/{cid}/historique", headers=op).get_json()
    assert len(histo) == 1 and histo[0]["distance_km"] == 12.5
    r = client.delete(f"/api/trucks/{cid}", headers=op)
    assert r.status_code == 400 and "historique" in r.get_json()["erreur"]


def test_supprimer_camion_sans_historique_et_404(ctx):
    client, op, _ = ctx
    cid = client.post("/api/trucks", headers=op, json=CAMION).get_json()["id"]
    assert client.delete(f"/api/trucks/{cid}", headers=op).status_code == 200
    assert client.put("/api/trucks/999", headers=op, json={"nom": "x"}).get_json() == {"erreur": "Camion introuvable"}
