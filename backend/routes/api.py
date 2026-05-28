"""
ACRITEE — API REST Interne v1
==============================
Endpoints JSON consommés par le frontend (recherche, filtres,
stats, autocomplétion) et potentiellement par des apps mobiles.

Sécurité :
  - Rate limiting basique par IP
  - Validation stricte des paramètres
  - Pas d'exposition de données sensibles
  - CORS limité à l'origine du site
"""

import time
from collections import defaultdict
from functools import wraps

from flask import (
    Blueprint, jsonify, request, current_app, url_for
)
from flask_login import current_user

from backend.app import db
from backend.models.article     import Article, Tag
from backend.models.publication import Publication
from backend.models.models      import (
    Project, Event, Partner, Training
)

# ── Blueprint ────────────────────────────────────────────────
api_bp = Blueprint('api', __name__)

# ── Rate limiting simple (en mémoire) ────────────────────────
# Production : utiliser Flask-Limiter + Redis
_api_calls = defaultdict(list)
API_LIMIT   = 60    # requêtes max
API_WINDOW  = 60    # par fenêtre de 60 secondes


def rate_limit(f):
    """Décorateur : limite les appels API par IP."""
    @wraps(f)
    def decorated(*args, **kwargs):
        ip  = request.headers.get('X-Forwarded-For', request.remote_addr or '0.0.0.0').split(',')[0].strip()
        now = time.time()

        # Nettoyage des anciens appels
        _api_calls[ip] = [t for t in _api_calls[ip] if t > now - API_WINDOW]

        if len(_api_calls[ip]) >= API_LIMIT:
            return jsonify({
                'error':   'Trop de requêtes.',
                'message': f'Limite : {API_LIMIT} requêtes / {API_WINDOW}s.',
                'retry_after': API_WINDOW
            }), 429

        _api_calls[ip].append(now)
        return f(*args, **kwargs)
    return decorated


def api_response(data=None, message='OK', status=200, meta=None):
    """Format de réponse JSON standardisé."""
    resp = {'success': status < 400, 'message': message}
    if data is not None:
        resp['data'] = data
    if meta:
        resp['meta'] = meta
    return jsonify(resp), status


def _get_int(key: str, default: int = 1, min_val: int = 1, max_val: int = 100) -> int:
    """Récupère un entier depuis les query params avec bornes."""
    try:
        val = int(request.args.get(key, default))
        return max(min_val, min(val, max_val))
    except (ValueError, TypeError):
        return default


# ════════════════════════════════════════════════════════════════
# SANTÉ / INFO
# ════════════════════════════════════════════════════════════════
@api_bp.route('/ping')
def ping():
    """Vérification que l'API est en ligne."""
    return api_response(data={'status': 'online', 'version': '1.0'}, message='pong')


@api_bp.route('/stats')
@rate_limit
def stats():
    """Statistiques publiques du site."""
    data = {
        'articles':     Article.query.filter_by(status='published').count(),
        'publications': Publication.query.filter_by(status='published').count(),
        'projects':     Project.query.filter_by(is_published=True).count(),
        'events':       Event.query.filter_by(is_published=True).count(),
        'trainings':    Training.query.filter_by(is_published=True).count(),
        'partners':     Partner.query.filter_by(is_active=True).count(),
        'total_downloads': db.session.query(
            db.func.sum(Publication.downloads)
        ).scalar() or 0,
    }
    return api_response(data=data)


# ════════════════════════════════════════════════════════════════
# RECHERCHE GLOBALE (autocomplétion)
# ════════════════════════════════════════════════════════════════
@api_bp.route('/search')
@rate_limit
def search():
    """
    Recherche unifiée dans tous les types de contenu.
    Utilisée pour l'autocomplétion dans la barre de recherche.
    ?q=énergie&types=article,publication&limit=5
    """
    q     = request.args.get('q', '').strip()[:100]
    types = request.args.get('types', 'article,publication,project,training').split(',')
    limit = _get_int('limit', default=5, max_val=20)

    if len(q) < 2:
        return api_response(data=[], message='Requête trop courte (min 2 caractères)')

    results = []

    if 'article' in types:
        for a in Article.search(q).limit(limit).all():
            results.append({
                'type':    'article',
                'id':      a.id,
                'title':   a.title,
                'excerpt': (a.excerpt or '')[:120],
                'url':     url_for('public.article', slug=a.slug, _external=False),
                'badge':   a.category,
                'date':    a.published_at.strftime('%d/%m/%Y') if a.published_at else '',
            })

    if 'publication' in types:
        for p in Publication.search(q).limit(limit).all():
            results.append({
                'type':    'publication',
                'id':      p.id,
                'title':   p.title,
                'excerpt': (p.abstract or '')[:120],
                'url':     url_for('public.publication_detail', pub_id=p.id, _external=False),
                'badge':   p.type_label,
                'authors': p.authors,
            })

    if 'project' in types:
        for pr in Project.query.filter(
            Project.is_published == True,
            db.or_(
                Project.title.ilike(f'%{q}%'),
                Project.description.ilike(f'%{q}%'),
                Project.domain.ilike(f'%{q}%'),
            )
        ).limit(limit).all():
            results.append({
                'type':    'project',
                'id':      pr.id,
                'title':   pr.title,
                'excerpt': (pr.excerpt or '')[:120],
                'url':     url_for('public.project_detail', slug=pr.slug, _external=False),
                'badge':   pr.domain or 'Recherche',
            })

    if 'training' in types:
        for t in Training.search(q).limit(limit).all():
            results.append({
                'type':    'training',
                'id':      t.id,
                'title':   t.title,
                'excerpt': (t.excerpt or '')[:120],
                'url':     url_for('public.training_detail', slug=t.slug, _external=False),
                'badge':   'Formation',
                'level':   t.level_label,
            })

    return api_response(
        data=results,
        meta={'query': q, 'count': len(results)}
    )


# ════════════════════════════════════════════════════════════════
# ARTICLES
# ════════════════════════════════════════════════════════════════
@api_bp.route('/articles')
@rate_limit
def articles_list():
    """
    Liste paginée des articles publiés.
    ?page=1&per_page=9&category=Recherche&q=texte
    """
    page     = _get_int('page',     default=1,  max_val=500)
    per_page = _get_int('per_page', default=9,  max_val=50)
    category = request.args.get('category', '').strip()
    q        = request.args.get('q', '').strip()[:100]

    if q:
        query = Article.search(q)
    elif category:
        query = Article.get_by_category(category)
    else:
        query = Article.get_published()

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return api_response(
        data=[a.to_dict() for a in pagination.items],
        meta={
            'page':       pagination.page,
            'per_page':   per_page,
            'total':      pagination.total,
            'pages':      pagination.pages,
            'has_next':   pagination.has_next,
            'has_prev':   pagination.has_prev,
        }
    )


@api_bp.route('/articles/<slug>')
@rate_limit
def article_detail(slug):
    """Détail d'un article par son slug."""
    art = Article.query.filter_by(slug=slug, status='published').first()
    if not art:
        return api_response(message='Article introuvable.', status=404)
    art.increment_views()
    return api_response(data=art.to_dict(full=True))


@api_bp.route('/articles/categories')
@rate_limit
def article_categories():
    """Liste des catégories d'articles disponibles avec comptage."""
    rows = db.session.query(
        Article.category,
        db.func.count(Article.id).label('count')
    ).filter_by(status='published')\
     .group_by(Article.category)\
     .order_by(db.text('count DESC'))\
     .all()

    return api_response(data=[{'name': r[0], 'count': r[1]} for r in rows])


# ════════════════════════════════════════════════════════════════
# PUBLICATIONS
# ════════════════════════════════════════════════════════════════
@api_bp.route('/publications')
@rate_limit
def publications_list():
    """
    Liste paginée des publications publiées.
    ?page=1&domain=Énergie solaire&type=article&event_id=2
    """
    page     = _get_int('page',     default=1, max_val=500)
    per_page = _get_int('per_page', default=9, max_val=50)
    domain   = request.args.get('domain',   '').strip()
    pub_type = request.args.get('type',     '').strip()
    event_id = request.args.get('event_id', None, type=int)
    q        = request.args.get('q',        '').strip()[:100]

    query = Publication.search(q) if q else Publication.get_published()

    if domain:
        query = query.filter(Publication.domain == domain)
    if pub_type:
        query = query.filter(Publication.pub_type == pub_type)
    if event_id:
        query = query.filter(Publication.event_id == event_id)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return api_response(
        data=[p.to_dict() for p in pagination.items],
        meta={
            'page':     pagination.page,
            'per_page': per_page,
            'total':    pagination.total,
            'pages':    pagination.pages,
        }
    )


@api_bp.route('/publications/<int:pub_id>')
@rate_limit
def publication_detail(pub_id):
    """Détail d'une publication avec BibTeX et citation APA."""
    pub = Publication.query.filter_by(id=pub_id, status='published').first()
    if not pub:
        return api_response(message='Publication introuvable.', status=404)
    pub.increment_views()
    return api_response(data=pub.to_dict(full=True))


@api_bp.route('/publications/domaines')
@rate_limit
def publication_domains():
    """Domaines scientifiques disponibles avec comptage."""
    rows = db.session.query(
        Publication.domain,
        db.func.count(Publication.id).label('count')
    ).filter_by(status='published')\
     .filter(Publication.domain != None)\
     .group_by(Publication.domain)\
     .order_by(db.text('count DESC'))\
     .all()

    return api_response(data=[{'name': r[0], 'count': r[1]} for r in rows])


@api_bp.route('/publications/top-telechargements')
@rate_limit
def top_downloads():
    """Top 10 des publications les plus téléchargées."""
    pubs = Publication.get_most_downloaded(limit=10)
    return api_response(data=[p.to_dict() for p in pubs])


# ════════════════════════════════════════════════════════════════
# PROJETS
# ════════════════════════════════════════════════════════════════
@api_bp.route('/projets')
@rate_limit
def projects_list():
    """
    Liste paginée des projets publiés.
    ?domain=Énergie solaire&featured=true
    """
    page     = _get_int('page',     default=1, max_val=200)
    per_page = _get_int('per_page', default=9, max_val=50)
    domain   = request.args.get('domain',   '').strip()
    featured = request.args.get('featured', '').lower() == 'true'

    query = Project.get_published()
    if domain:
        query = Project.get_by_domain(domain)
    if featured:
        query = query.filter(Project.is_featured == True)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return api_response(
        data=[p.to_dict() for p in pagination.items],
        meta={'total': pagination.total, 'pages': pagination.pages}
    )


@api_bp.route('/projets/<slug>')
@rate_limit
def project_detail(slug):
    """Détail d'un projet."""
    proj = Project.query.filter_by(slug=slug, is_published=True).first()
    if not proj:
        return api_response(message='Projet introuvable.', status=404)
    return api_response(data=proj.to_dict(full=True))


# ════════════════════════════════════════════════════════════════
# ÉVÉNEMENTS
# ════════════════════════════════════════════════════════════════
@api_bp.route('/evenements')
@rate_limit
def events_list():
    """
    Liste des événements.
    ?tab=upcoming|past&type=colloque
    """
    tab      = request.args.get('tab',  'upcoming')
    evt_type = request.args.get('type', '').strip()
    limit    = _get_int('limit', default=10, max_val=50)

    from datetime import date as date_type
    today = date_type.today()

    if tab == 'past':
        query = Event.query.filter(
            Event.is_published == True,
            Event.date < today
        ).order_by(Event.date.desc())
    else:
        query = Event.query.filter(
            Event.is_published == True,
            Event.date >= today
        ).order_by(Event.date.asc())

    if evt_type:
        query = query.filter(Event.event_type == evt_type)

    events = query.limit(limit).all()
    return api_response(data=[e.to_dict() for e in events])


@api_bp.route('/evenements/<int:evt_id>')
@rate_limit
def event_detail(evt_id):
    """Détail d'un événement."""
    evt = Event.query.filter_by(id=evt_id, is_published=True).first()
    if not evt:
        return api_response(message='Événement introuvable.', status=404)
    return api_response(data=evt.to_dict(full=True))


# ════════════════════════════════════════════════════════════════
# FORMATIONS
# ════════════════════════════════════════════════════════════════
@api_bp.route('/formations')
@rate_limit
def trainings_list():
    """
    Liste paginée des formations.
    ?category=technique&level=intermediaire&format=enligne
    """
    page     = _get_int('page',     default=1, max_val=200)
    per_page = _get_int('per_page', default=9, max_val=50)
    category = request.args.get('category', '').strip()
    level    = request.args.get('level',    '').strip()
    fmt      = request.args.get('format',   '').strip()
    q        = request.args.get('q',        '').strip()[:100]

    query = Training.search(q) if q else Training.get_published()

    if category: query = query.filter(Training.category == category)
    if level:    query = query.filter(Training.level    == level)
    if fmt:      query = query.filter(Training.format   == fmt)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return api_response(
        data=[t.to_dict() for t in pagination.items],
        meta={'total': pagination.total, 'pages': pagination.pages}
    )


@api_bp.route('/formations/<slug>')
@rate_limit
def training_detail(slug):
    """Détail d'une formation."""
    t = Training.query.filter_by(slug=slug, is_published=True).first()
    if not t:
        return api_response(message='Formation introuvable.', status=404)
    t.increment_views()
    return api_response(data=t.to_dict(full=True))


# ════════════════════════════════════════════════════════════════
# PARTENAIRES
# ════════════════════════════════════════════════════════════════
@api_bp.route('/partenaires')
@rate_limit
def partners_list():
    """Liste des partenaires actifs."""
    category = request.args.get('category', '').strip()

    if category:
        partners = Partner.get_by_category(category).all()
    else:
        partners = Partner.get_active().all()

    return api_response(data=[p.to_dict() for p in partners])


# ════════════════════════════════════════════════════════════════
# TAGS
# ════════════════════════════════════════════════════════════════
@api_bp.route('/tags')
@rate_limit
def tags_list():
    """Tags disponibles avec comptage d'articles associés."""
    tags = Tag.query.join(Tag.articles)\
                    .filter(Article.status == 'published')\
                    .add_columns(db.func.count(Article.id).label('count'))\
                    .group_by(Tag.id)\
                    .order_by(db.text('count DESC'))\
                    .limit(30).all()

    return api_response(data=[
        {'id': t.Tag.id, 'name': t.Tag.name, 'slug': t.Tag.slug, 'count': t.count}
        for t in tags
    ])


# ════════════════════════════════════════════════════════════════
# GESTION DES ERREURS API
# ════════════════════════════════════════════════════════════════
@api_bp.errorhandler(404)
def api_not_found(e):
    return api_response(message='Ressource introuvable.', status=404)


@api_bp.errorhandler(405)
def api_method_not_allowed(e):
    return api_response(message='Méthode HTTP non autorisée.', status=405)


@api_bp.errorhandler(500)
def api_server_error(e):
    return api_response(message='Erreur serveur interne.', status=500)
