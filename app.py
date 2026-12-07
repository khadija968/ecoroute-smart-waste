from flask import Flask, jsonify, redirect, render_template
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flasgger import Swagger
from sqlalchemy import text

from config import Config
from models import db
from routes.auth import REVOKED_TOKENS, auth_bp
from routes.camions import camions_bp
from routes.parametres import parametres_bp
from routes.plan import plan_bp
from routes.points import points_bp
from routes.stats import stats_bp

jwt = JWTManager()

SWAGGER_TEMPLATE = {
    "swagger": "2.0",
    "info": {
        "title": "EcoRoute Smart Waste API",
        "description": "API REST de planification intelligente de collecte des déchets",
        "version": "1.0.0",
    },
    "securityDefinitions": {
        "Bearer": {
            "type": "apiKey",
            "name": "Authorization",
            "in": "header",
            "description": "Entrez : Bearer <votre_token_JWT>",
        }
    },
    "security": [{"Bearer": []}],
}


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    CORS(app)
    db.init_app(app)
    jwt.init_app(app)
    Swagger(app, template=SWAGGER_TEMPLATE)

    # Enregistrement des 6 Blueprints (toute l'équipe)
    app.register_blueprint(auth_bp, url_prefix="/api")
    app.register_blueprint(parametres_bp, url_prefix="/api")
    app.register_blueprint(stats_bp, url_prefix="/api")
    app.register_blueprint(plan_bp, url_prefix="/api")
    app.register_blueprint(points_bp, url_prefix="/api")
    app.register_blueprint(camions_bp, url_prefix="/api")

    @app.get("/api/health")
    def healthcheck():
        """
        Vérifier l'état de l'API et de la base MySQL
        ---
        tags:
          - Système
        security: []
        responses:
          200:
            description: API et MySQL opérationnels
          500:
            description: Erreur de connexion MySQL
        """
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify({"status": "ok", "bdd": "mysql connecte"}), 200
        except Exception as exc:
            return jsonify({"erreur": f"Erreur MySQL : {exc}"}), 500

    # Gestion uniforme des erreurs JWT
    @jwt.token_in_blocklist_loader
    def check_if_token_revoked(jwt_header, jwt_payload):
        return jwt_payload["jti"] in REVOKED_TOKENS

    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        return jsonify({"erreur": "Session fermée, veuillez vous reconnecter"}), 401

    @jwt.unauthorized_loader
    def missing_token_callback(reason):
        return jsonify({"erreur": "Authentification requise"}), 401

    @jwt.invalid_token_loader
    def invalid_token_callback(reason):
        return jsonify({"erreur": "Token invalide"}), 401

    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return jsonify({"erreur": "Session expirée, veuillez vous reconnecter"}), 401

    # Routes des pages HTML (Frontend complet)
    @app.get("/")
    def index_page():
        return redirect("/login")

    @app.get("/login")
    def login_page():
        return render_template("login.html")

    @app.get("/dashboard")
    def dashboard_page():
        return render_template("dashboard.html")

    @app.get("/points")
    def points_page():
        return render_template("points.html")

    @app.get("/camions")
    def camions_page():
        return render_template("camions.html")

    @app.get("/planification")
    def planification_page():
        return render_template("planification.html")

    @app.get("/stats")
    def stats_page():
        return render_template("stats.html")

    @app.get("/ma-tournee")
    def ma_tournee_page():
        return render_template("ma_tournee.html")

    @app.get("/parametres")
    def parametres_page():
        return render_template("parametres.html")

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="0.0.0.0", port=5000, debug=True)