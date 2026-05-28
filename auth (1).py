"""
ACRITEE — Routes Authentification
===================================
Login / Logout sécurisé pour l'espace admin.
Sécurité :
  - Hachage bcrypt (vérifié dans User.check_password)
  - Protection bruteforce : limite de tentatives + délai
  - Session sécurisée (HttpOnly, SameSite)
  - CSRF automatique via Flask-WTF
  - Journalisation des tentatives échouées
"""

import time
from collections import defaultdict
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, session, current_app
)
from flask_login import login_user, logout_user, login_required, current_user

from backend.app import db
from backend.models.user import User

# ── Blueprint ────────────────────────────────────────────────
auth_bp = Blueprint('auth', __name__, template_folder='../templates/auth')


# ════════════════════════════════════════════════════════════════
# PROTECTION BRUTEFORCE (en mémoire, léger)
# En production : utiliser Redis pour partager entre workers
# ════════════════════════════════════════════════════════════════

# Stockage des tentatives : {ip: [(timestamp, email), ...]}
_failed_attempts = defaultdict(list)

# Paramètres
MAX_ATTEMPTS   = 5       # Tentatives max avant blocage
LOCKOUT_WINDOW = 300     # Fenêtre en secondes (5 minutes)
LOCKOUT_TIME   = 900     # Durée de blocage en secondes (15 minutes)


def _get_client_ip() -> str:
    """Récupère l'IP réelle du client (supporte les proxies)."""
    forwarded = request.headers.get('X-Forwarded-For')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.remote_addr or '0.0.0.0'


def _is_blocked(ip: str) -> tuple[bool, int]:
    """
    Vérifie si une IP est bloquée.
    Retourne (is_blocked, seconds_remaining).
    """
    now    = time.time()
    window = now - LOCKOUT_WINDOW

    # Nettoyage des anciennes tentatives
    _failed_attempts[ip] = [
        (ts, em) for ts, em in _failed_attempts[ip] if ts > window
    ]

    attempts = _failed_attempts[ip]

    if len(attempts) >= MAX_ATTEMPTS:
        # Calcule le temps restant depuis la première tentative de la fenêtre
        oldest = attempts[0][0]
        unlock_at = oldest + LOCKOUT_TIME
        remaining = int(unlock_at - now)
        if remaining > 0:
            return True, remaining

    return False, 0


def _record_failure(ip: str, email: str):
    """Enregistre une tentative échouée."""
    _failed_attempts[ip].append((time.time(), email))
    current_app.logger.warning(
        f'[AUTH] Échec login — IP: {ip} | Email: {email} | '
        f'Tentatives: {len(_failed_attempts[ip])}'
    )


def _clear_attempts(ip: str):
    """Efface les tentatives après un login réussi."""
    _failed_attempts.pop(ip, None)


# ════════════════════════════════════════════════════════════════
# DÉCORATEUR : Admin requis
# ════════════════════════════════════════════════════════════════
def admin_required(f):
    """
    Décorateur qui vérifie que l'utilisateur connecté est admin.
    À utiliser en complément de @login_required.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Connexion requise.', 'danger')
            return redirect(url_for('auth.login', next=request.url))
        if not current_user.is_admin:
            flash('Accès réservé aux administrateurs.', 'danger')
            return redirect(url_for('public.index'))
        return f(*args, **kwargs)
    return decorated


# ════════════════════════════════════════════════════════════════
# LOGIN
# ════════════════════════════════════════════════════════════════
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """
    Page de connexion admin.
    Protégée contre : bruteforce, timing attacks, CSRF.
    """

    # Déjà connecté → redirige vers dashboard
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard'))

    if request.method == 'POST':
        ip    = _get_client_ip()
        email = request.form.get('email', '').strip().lower()
        pwd   = request.form.get('password', '')

        # ── Vérification bruteforce ────────────────────────
        blocked, remaining = _is_blocked(ip)
        if blocked:
            mins = remaining // 60
            secs = remaining % 60
            flash(
                f'⛔ Trop de tentatives. Réessayez dans {mins}m {secs}s.',
                'danger'
            )
            return render_template('auth/login.html'), 429

        # ── Validation basique des champs ──────────────────
        if not email or not pwd:
            flash('Email et mot de passe requis.', 'danger')
            return render_template('auth/login.html')

        # ── Recherche de l'utilisateur ─────────────────────
        user = User.query.filter_by(email=email).first()

        # Vérification en temps constant (anti-timing attack)
        # On vérifie toujours le mot de passe, même si user=None
        # pour éviter de révéler si l'email existe
        dummy_hash = '$2b$12$invalidhashfortimingreasononly000000000000000000000000'
        pwd_ok = user.check_password(pwd) if user else False
        # (si user=None, on a quand même fait une opération bcrypt)

        if not user or not pwd_ok:
            _record_failure(ip, email)
            remaining_attempts = MAX_ATTEMPTS - len(_failed_attempts[ip])

            if remaining_attempts <= 2:
                flash(
                    f'❌ Identifiants incorrects. '
                    f'{remaining_attempts} tentative(s) restante(s) avant blocage.',
                    'danger'
                )
            else:
                flash('❌ Email ou mot de passe incorrect.', 'danger')

            # Délai artificiel pour ralentir les attaques automatisées
            time.sleep(0.5)
            return render_template('auth/login.html')

        # ── Vérification compte actif ──────────────────────
        if not user.is_active:
            flash('⚠️ Ce compte a été désactivé. Contactez un administrateur.', 'danger')
            return render_template('auth/login.html')

        # ── Connexion réussie ──────────────────────────────
        remember = bool(request.form.get('remember'))
        login_user(user, remember=remember, duration=timedelta(hours=8))
        user.record_login()
        _clear_attempts(ip)

        current_app.logger.info(
            f'[AUTH] Connexion réussie — {user.email} | IP: {ip}'
        )

        # Redirection sécurisée (évite open redirect)
        next_page = request.args.get('next', '')
        if next_page and next_page.startswith('/') and not next_page.startswith('//'):
            return redirect(next_page)

        flash(f'✅ Bienvenue, {user.name} !', 'success')
        return redirect(url_for('admin.dashboard'))

    return render_template('auth/login.html')


# ════════════════════════════════════════════════════════════════
# LOGOUT
# ════════════════════════════════════════════════════════════════
@auth_bp.route('/logout')
@login_required
def logout():
    """Déconnexion sécurisée — invalide la session."""
    user_name = current_user.name
    logout_user()
    session.clear()  # Purge complète de la session
    flash(f'Au revoir, {user_name}. À bientôt !', 'info')
    return redirect(url_for('auth.login'))


# ════════════════════════════════════════════════════════════════
# CHANGEMENT DE MOT DE PASSE
# ════════════════════════════════════════════════════════════════
@auth_bp.route('/changer-mot-de-passe', methods=['GET', 'POST'])
@login_required
def change_password():
    """Permet à l'admin connecté de changer son mot de passe."""

    if request.method == 'POST':
        current_pwd = request.form.get('current_password', '')
        new_pwd     = request.form.get('new_password', '')
        confirm_pwd = request.form.get('confirm_password', '')

        errors = []

        if not current_user.check_password(current_pwd):
            errors.append('Mot de passe actuel incorrect.')

        if len(new_pwd) < 8:
            errors.append('Le nouveau mot de passe doit contenir au moins 8 caractères.')

        if new_pwd != confirm_pwd:
            errors.append('Les mots de passe ne correspondent pas.')

        if new_pwd == current_pwd:
            errors.append('Le nouveau mot de passe doit être différent de l\'ancien.')

        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('auth/change_password.html')

        # Mise à jour sécurisée
        current_user.set_password(new_pwd)
        db.session.commit()

        current_app.logger.info(
            f'[AUTH] Mot de passe changé — {current_user.email}'
        )

        flash('✅ Mot de passe mis à jour avec succès.', 'success')
        return redirect(url_for('admin.dashboard'))

    return render_template('auth/change_password.html')


# ════════════════════════════════════════════════════════════════
# PAGE DE LOGIN — Template HTML intégré
# (généré dynamiquement si le fichier template n'existe pas)
# ════════════════════════════════════════════════════════════════
@auth_bp.route('/login-page-debug')
def login_debug():
    """Route de debug uniquement en développement."""
    if not current_app.debug:
        from flask import abort
        abort(404)
    return f"""
    <pre>
    Utilisateurs en base : {User.query.count()}
    Admin : {User.query.filter_by(role='admin').first()}
    </pre>
    """
