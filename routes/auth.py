from functools import wraps
from flask import Blueprint, jsonify, request
from flask_jwt_extended import (
    create_access_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
)
from models import User, db

auth_bp = Blueprint("auth", __name__)

ROLES_VALIDES = {"admin", "operateur", "chauffeur"}
REVOKED_TOKENS = set()


def role_required(*roles):
    """Décorateur réutilisable pour protéger une route par JWT et par rôle."""
    def wrapper(fn):
        @wraps(fn)
        @jwt_required()
        def decorator(*args, **kwargs):
            user_id = int(get_jwt_identity())
            user = db.session.get(User, user_id)
            if not user or not user.actif:
                return jsonify({"erreur": "Utilisateur inactif ou introuvable"}), 401
            if roles and user.role not in roles:
                return jsonify({"erreur": "Accès refusé : droits insuffisants"}), 403
            return fn(*args, **kwargs)

        return decorator

    return wrapper


@auth_bp.post("/auth/login")
def login():
    """
    Connexion utilisateur (retourne un token JWT)
    ---
    tags:
      - Authentification
    security: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - email
            - mot_de_passe
          properties:
            email:
              type: string
              example: admin@ecoroute.ma
            mot_de_passe:
              type: string
              example: admin123
    responses:
      200:
        description: Connexion réussie avec token JWT
      400:
        description: Champs manquants
      401:
        description: Email ou mot de passe incorrect
      403:
        description: Compte désactivé
    """
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    mot_de_passe = data.get("mot_de_passe") or ""

    if not email or not mot_de_passe:
        return jsonify({"erreur": "Email et mot de passe obligatoires"}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(mot_de_passe):
        return jsonify({"erreur": "Email ou mot de passe incorrect"}), 401

    if not user.actif:
        return jsonify({"erreur": "Compte désactivé, contactez l'administrateur"}), 403

    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role, "email": user.email},
    )
    return jsonify({"access_token": token, "user": user.to_dict()}), 200


@auth_bp.post("/auth/logout")
@jwt_required()
def logout():
    """
    Déconnexion (révoque le token JWT courant)
    ---
    tags:
      - Authentification
    responses:
      200:
        description: Déconnexion réussie
      401:
        description: Non authentifié
    """
    jti = get_jwt()["jti"]
    REVOKED_TOKENS.add(jti)
    return jsonify({"message": "Déconnexion réussie"}), 200


@auth_bp.get("/auth/me")
@role_required()
def me():
    """
    Profil de l'utilisateur connecté
    ---
    tags:
      - Authentification
    responses:
      200:
        description: Informations de l'utilisateur connecté
      401:
        description: Non authentifié
    """
    user = db.session.get(User, int(get_jwt_identity()))
    return jsonify({"user": user.to_dict()}), 200


# ---------------- CRUD UTILISATEURS (ADMIN UNIQUEMENT) ---------------- #


@auth_bp.get("/users")
@role_required("admin")
def list_users():
    """
    Lister tous les utilisateurs (Admin)
    ---
    tags:
      - Utilisateurs (Admin)
    responses:
      200:
        description: Liste des utilisateurs
      403:
        description: Accès réservé à l'admin
    """
    users = User.query.order_by(User.id.asc()).all()
    return jsonify({"users": [u.to_dict() for u in users]}), 200


@auth_bp.post("/users")
@role_required("admin")
def create_user():
    """
    Créer un nouvel utilisateur (Admin)
    ---
    tags:
      - Utilisateurs (Admin)
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required:
            - nom
            - email
            - mot_de_passe
            - role
          properties:
            nom:
              type: string
              example: Nadia Tazi
            email:
              type: string
              example: nadia@ecoroute.ma
            mot_de_passe:
              type: string
              example: secret123
            role:
              type: string
              enum: [admin, operateur, chauffeur]
              example: operateur
    responses:
      201:
        description: Utilisateur créé
      400:
        description: Données invalides ou email déjà utilisé
      403:
        description: Accès réservé à l'admin
    """
    data = request.get_json(silent=True) or {}
    nom = (data.get("nom") or "").strip()
    email = (data.get("email") or "").strip().lower()
    mot_de_passe = data.get("mot_de_passe") or ""
    role = (data.get("role") or "").strip()

    if not nom or not email or not mot_de_passe or not role:
        return jsonify({"erreur": "Tous les champs (nom, email, mot_de_passe, role) sont obligatoires"}), 400
    if "@" not in email:
        return jsonify({"erreur": "Format d'email invalide"}), 400
    if len(mot_de_passe) < 6:
        return jsonify({"erreur": "Le mot de passe doit contenir au moins 6 caractères"}), 400
    if role not in ROLES_VALIDES:
        return jsonify({"erreur": "Rôle invalide (admin, operateur, chauffeur)"}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"erreur": "Cet email est déjà utilisé"}), 400

    user = User(nom=nom, email=email, role=role, actif=True)
    user.set_password(mot_de_passe)
    db.session.add(user)
    db.session.commit()
    return jsonify({"user": user.to_dict()}), 201


@auth_bp.put("/users/<int:user_id>")
@role_required("admin")
def update_user(user_id):
    """
    Modifier un utilisateur (Admin)
    ---
    tags:
      - Utilisateurs (Admin)
    parameters:
      - in: path
        name: user_id
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          properties:
            nom:
              type: string
            email:
              type: string
            role:
              type: string
              enum: [admin, operateur, chauffeur]
            actif:
              type: boolean
            mot_de_passe:
              type: string
    responses:
      200:
        description: Utilisateur modifié
      400:
        description: Données invalides
      404:
        description: Utilisateur introuvable
    """
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"erreur": "Utilisateur introuvable"}), 404

    data = request.get_json(silent=True) or {}
    current_user_id = int(get_jwt_identity())

    if "nom" in data:
        nom = (data.get("nom") or "").strip()
        if not nom:
            return jsonify({"erreur": "Le nom ne peut pas être vide"}), 400
        user.nom = nom

    if "email" in data:
        email = (data.get("email") or "").strip().lower()
        if "@" not in email:
            return jsonify({"erreur": "Format d'email invalide"}), 400
        existant = User.query.filter_by(email=email).first()
        if existant and existant.id != user.id:
            return jsonify({"erreur": "Cet email est déjà utilisé"}), 400
        user.email = email

    if "role" in data:
        role = (data.get("role") or "").strip()
        if role not in ROLES_VALIDES:
            return jsonify({"erreur": "Rôle invalide"}), 400
        user.role = role

    if "actif" in data:
        actif = bool(data["actif"])
        if current_user_id == user.id and not actif:
            return jsonify({"erreur": "Vous ne pouvez pas désactiver votre propre compte"}), 400
        user.actif = actif

    if data.get("mot_de_passe"):
        if len(data["mot_de_passe"]) < 6:
            return jsonify({"erreur": "Le mot de passe doit contenir au moins 6 caractères"}), 400
        user.set_password(data["mot_de_passe"])

    db.session.commit()
    return jsonify({"user": user.to_dict()}), 200


@auth_bp.delete("/users/<int:user_id>")
@role_required("admin")
def delete_user(user_id):
    """
    Désactiver un utilisateur (Admin)
    ---
    tags:
      - Utilisateurs (Admin)
    parameters:
      - in: path
        name: user_id
        type: integer
        required: true
    responses:
      200:
        description: Utilisateur désactivé
      400:
        description: Action impossible sur son propre compte
      404:
        description: Utilisateur introuvable
    """
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"erreur": "Utilisateur introuvable"}), 404

    if int(get_jwt_identity()) == user.id:
        return jsonify({"erreur": "Vous ne pouvez pas désactiver votre propre compte"}), 400

    user.actif = False
    db.session.commit()
    return jsonify({"message": "Utilisateur désactivé", "user": user.to_dict()}), 200