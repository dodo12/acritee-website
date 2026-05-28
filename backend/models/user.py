"""
ACRITEE — Modèle Utilisateur
==============================
Gère : authentification, hachage bcrypt, rôles, Flask-Login.
"""

from datetime import datetime
from flask_login import UserMixin
from backend.app import db, bcrypt


class User(UserMixin, db.Model):
    """
    Table des utilisateurs (administrateurs uniquement pour l'instant).
    UserMixin fournit : is_authenticated, is_active, is_anonymous, get_id()
    """

    __tablename__ = 'users'

    # ── Colonnes ──────────────────────────────────────────────
    id         = db.Column(db.Integer,     primary_key=True)
    email      = db.Column(db.String(180), unique=True, nullable=False, index=True)
    name       = db.Column(db.String(120), nullable=False)
    password   = db.Column(db.String(256), nullable=False)          # Hash bcrypt
    role       = db.Column(db.String(20),  nullable=False, default='admin')
    # Rôles possibles : 'admin' | 'reviewer' | 'editor'

    is_active  = db.Column(db.Boolean, default=True,  nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)

    # Avatar (optionnel)
    avatar     = db.Column(db.String(255), nullable=True)

    # ── Relations ─────────────────────────────────────────────
    # Un admin peut rédiger des articles
    articles = db.relationship('Article', backref='author_user', lazy='dynamic')

    # ── Représentation ────────────────────────────────────────
    def __repr__(self):
        return f'<User {self.email} [{self.role}]>'

    # ── Méthodes mot de passe ─────────────────────────────────
    def set_password(self, plain_password: str):
        """
        Hache le mot de passe avec bcrypt (coût 12).
        Ne jamais stocker de mot de passe en clair.
        """
        self.password = bcrypt.generate_password_hash(
            plain_password, rounds=12
        ).decode('utf-8')

    def check_password(self, plain_password: str) -> bool:
        """
        Vérifie si le mot de passe fourni correspond au hash stocké.
        Résistant aux timing attacks grâce à bcrypt.
        """
        return bcrypt.check_password_hash(self.password, plain_password)

    # ── Méthodes rôles ────────────────────────────────────────
    @property
    def is_admin(self) -> bool:
        return self.role == 'admin'

    @property
    def is_reviewer(self) -> bool:
        return self.role in ('admin', 'reviewer')

    @property
    def is_editor(self) -> bool:
        return self.role in ('admin', 'editor')

    # ── Flask-Login : get_id ──────────────────────────────────
    def get_id(self) -> str:
        """Retourne l'ID comme string (exigé par Flask-Login)."""
        return str(self.id)

    # ── Mise à jour last_login ────────────────────────────────
    def record_login(self):
        """Enregistre la date de dernière connexion."""
        self.last_login = datetime.utcnow()
        db.session.commit()

    # ── Sérialisation (pour l'API) ────────────────────────────
    def to_dict(self) -> dict:
        return {
            'id':         self.id,
            'email':      self.email,
            'name':       self.name,
            'role':       self.role,
            'is_active':  self.is_active,
            'created_at': self.created_at.isoformat(),
            'last_login': self.last_login.isoformat() if self.last_login else None,
        }
