"""
ACRITEE — Application Flask principale
=======================================
Point d'entrée de l'application web.
Gère : configuration, sécurité, extensions, blueprints, erreurs.
"""

import os
from datetime import datetime
from flask import Flask, g, session, render_template
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_wtf.csrf import CSRFProtect
from flask_login import LoginManager
from dotenv import load_dotenv

# ── Chargement des variables d'environnement ─────────────────
load_dotenv()

# ── Initialisation des extensions (sans app, pattern factory) ─
db = SQLAlchemy()
bcrypt = Bcrypt()
csrf = CSRFProtect()
login_manager = LoginManager()


def create_app(config_name: str = None) -> Flask:
    """
    Factory function — crée et configure l'application Flask.
    Pattern recommandé pour la testabilité et la modularité.
    """
    app = Flask(
        __name__,
        template_folder='../frontend/templates',
        static_folder='../frontend/static',
        static_url_path='/static'
    )

    # ── 1. CONFIGURATION ──────────────────────────────────────
    _configure(app, config_name)

    # ── 2. EXTENSIONS ─────────────────────────────────────────
    db.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    # Redirection si non connecté
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Veuillez vous connecter pour accéder à cette page.'
    login_manager.login_message_category = 'info'

    # ── 3. BLUEPRINTS ──────────────────────────────────────────
    _register_blueprints(app)

    # ── 4. CONTEXTE GLOBAL JINJA2 ─────────────────────────────
    _register_context_processors(app)

    # ── 5. HEADERS DE SÉCURITÉ ────────────────────────────────
    _register_security_headers(app)

    # ── 6. GESTION DES ERREURS ────────────────────────────────
    _register_error_handlers(app)

    # ── 7. CRÉATION DES TABLES (dev only) ─────────────────────
    with app.app_context():
        db.create_all()
        _seed_default_admin(app)

    return app


# ════════════════════════════════════════════════════════════════
# CONFIGURATION
# ════════════════════════════════════════════════════════════════
def _configure(app: Flask, config_name: str):
    """Charge la configuration selon l'environnement."""

    # Clé secrète (JAMAIS hardcodée en prod)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'acritee-dev-secret-change-in-production')

    # Base de données
    basedir = os.path.abspath(os.path.dirname(__file__))
    db_path = os.path.join(basedir, 'database.db')
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
        'DATABASE_URL',
        f'sqlite:///{db_path}'
    )
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'pool_pre_ping': True,           # Vérifie la connexion avant usage
        'connect_args': {'timeout': 20}  # Timeout SQLite
    }

    # Upload de fichiers
    app.config['UPLOAD_FOLDER'] = os.path.join(
        os.path.dirname(__file__), '..', 'frontend', 'static', 'images', 'uploads'
    )
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 Mo maximum
    # Extensions autorisées (sécurité upload)
    app.config['ALLOWED_IMAGE_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'}
    app.config['ALLOWED_DOC_EXTENSIONS']   = {'pdf'}

    # CSRF
    app.config['WTF_CSRF_TIME_LIMIT'] = 3600  # 1 heure

    # Session sécurisée
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE']   = os.environ.get('FLASK_ENV') == 'production'
    app.config['PERMANENT_SESSION_LIFETIME'] = 3600 * 8  # 8 heures

    # Email (pour notifications futures)
    app.config['MAIL_SERVER']   = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    app.config['MAIL_PORT']     = int(os.environ.get('MAIL_PORT', 587))
    app.config['MAIL_USE_TLS']  = True
    app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', '')
    app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', '')

    # Pagination
    app.config['ITEMS_PER_PAGE'] = 9

    # Environnement
    env = os.environ.get('FLASK_ENV', 'development')
    app.config['DEBUG'] = (env == 'development')
    app.config['TESTING'] = (config_name == 'testing')


# ════════════════════════════════════════════════════════════════
# BLUEPRINTS
# ════════════════════════════════════════════════════════════════
def _register_blueprints(app: Flask):
    """Enregistre les blueprints (modules de routes)."""

    # Routes publiques
    from backend.routes.public import public_bp
    app.register_blueprint(public_bp)

    # Authentification
    from backend.routes.auth import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/auth')

    # Administration
    from backend.routes.admin import admin_bp
    app.register_blueprint(admin_bp, url_prefix='/admin')

    # API REST interne
    from backend.routes.api import api_bp
    app.register_blueprint(api_bp, url_prefix='/api/v1')


# ════════════════════════════════════════════════════════════════
# CONTEXT PROCESSORS — Variables disponibles dans tous les templates
# ════════════════════════════════════════════════════════════════
def _register_context_processors(app: Flask):

    @app.context_processor
    def inject_globals():
        """Injecte des variables globales dans tous les templates Jinja2."""
        from backend.models.article  import Article
        from backend.models.models   import Event, Partner, Project, Training
        from backend.models.models   import ContactMessage, NewsletterSubscriber

        # Statistiques globales (publiques + admin)
        try:
            from backend.models.publication import Publication
            from backend.models.user        import User
            from backend.models.article     import Article as Art

            stats = {
                # Stats publiques (hero accueil)
                'projects':          Project.query.filter_by(is_published=True).count(),
                'publications':      Publication.query.filter_by(status='published').count(),
                'members':           User.query.filter_by(is_active=True).count() or 120,
                'partners':          Partner.query.count(),
                # Stats admin (dashboard)
                'articles':          Art.query.count(),
                'articles_draft':    Art.query.filter_by(status='draft').count(),
                'pubs_pending':      Publication.query.filter(
                                         Publication.status.in_(['submitted', 'in_review'])
                                     ).count(),
                'events':            Event.query.count(),
                'trainings':         Training.query.count(),
                'messages_unread':   ContactMessage.query.filter_by(is_read=False).count(),
                'subscribers':       NewsletterSubscriber.query.filter_by(is_active=True).count(),
                'pub_stats':         Publication.get_stats(),
            }
        except Exception:
            stats = {
                'projects': 0, 'publications': 0, 'members': 0, 'partners': 0,
                'articles': 0, 'articles_draft': 0, 'pubs_pending': 0,
                'events': 0, 'trainings': 0, 'messages_unread': 0,
                'subscribers': 0,
                'pub_stats': {
                    'total': 0, 'submitted': 0, 'in_review': 0,
                    'accepted': 0, 'published': 0, 'rejected': 0,
                    'total_downloads': 0
                },
            }

        return {
            'current_year':    datetime.now().year,
            'site_name':       'ACRITEE',
            'site_description': 'Association Camerounaise pour la Recherche et l\'Innovation en Technologie de l\'Énergie et de l\'Environnement',
            'g':               g,
            'stats':           stats,
        }

    @app.before_request
    def set_language():
        """Détecte la langue active (FR par défaut)."""
        g.lang = session.get('lang', 'fr')

    # Route pour changer de langue
    from flask import Blueprint, redirect, request as flask_request
    lang_bp = Blueprint('lang', __name__)

    @lang_bp.route('/set-lang/<lang>')
    def set_lang(lang):
        if lang in ('fr', 'en'):
            session['lang'] = lang
        return redirect(flask_request.referrer or '/')

    app.register_blueprint(lang_bp)


# ════════════════════════════════════════════════════════════════
# HEADERS DE SÉCURITÉ
# ════════════════════════════════════════════════════════════════
def _register_security_headers(app: Flask):
    """
    Ajoute les headers de sécurité HTTP à chaque réponse.
    Conformité : OWASP Secure Headers Project.
    """

    @app.after_request
    def add_security_headers(response):
        # Content Security Policy
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://fonts.gstatic.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob: https:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self';"
        )
        response.headers['Content-Security-Policy']   = csp
        response.headers['X-Content-Type-Options']    = 'nosniff'
        response.headers['X-Frame-Options']           = 'DENY'
        response.headers['X-XSS-Protection']          = '1; mode=block'
        response.headers['Referrer-Policy']           = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy']        = 'geolocation=(), microphone=(), camera=()'

        # HSTS (HTTP Strict Transport Security) — activer en prod uniquement
        if not app.debug:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'

        return response


# ════════════════════════════════════════════════════════════════
# GESTION DES ERREURS
# ════════════════════════════════════════════════════════════════
def _register_error_handlers(app: Flask):

    @app.errorhandler(400)
    def bad_request(e):
        return render_template('errors/400.html'), 400

    @app.errorhandler(403)
    def forbidden(e):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(413)
    def file_too_large(e):
        return render_template('errors/413.html', max_size='16 Mo'), 413

    @app.errorhandler(500)
    def server_error(e):
        app.logger.error(f'Erreur serveur : {e}')
        return render_template('errors/500.html'), 500


# ════════════════════════════════════════════════════════════════
# SEED — Création du compte admin par défaut
# ════════════════════════════════════════════════════════════════
def _seed_default_admin(app: Flask):
    """
    Crée le compte administrateur par défaut si absent.
    Identifiants : admin@acritee.org / admin123
    ⚠️  Changer le mot de passe en production !
    """
    try:
        from backend.models.user import User

        existing = User.query.filter_by(email='admin@acritee.org').first()
        if not existing:
            admin = User(
                email='admin@acritee.org',
                name='Administrateur ACRITEE',
                role='admin',
                is_active=True
            )
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
            app.logger.info('✅ Compte admin créé : admin@acritee.org / admin123')
    except Exception as e:
        app.logger.warning(f'Seed admin ignoré : {e}')


# ════════════════════════════════════════════════════════════════
# USER LOADER — Flask-Login
# ════════════════════════════════════════════════════════════════
@login_manager.user_loader
def load_user(user_id: str):
    """Charge l'utilisateur depuis la session (Flask-Login)."""
    try:
        from backend.models.user import User
        return User.query.get(int(user_id))
    except Exception:
        return None


# ════════════════════════════════════════════════════════════════
# POINT D'ENTRÉE
# ════════════════════════════════════════════════════════════════
if __name__ == '__main__':
    flask_app = create_app()
    flask_app.run(
        host='0.0.0.0',
        port=int(os.environ.get('PORT', 5000)),
        debug=os.environ.get('FLASK_ENV') == 'development'
    )
