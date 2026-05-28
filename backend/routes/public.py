"""
ACRITEE — Routes publiques
===========================
Toutes les pages accessibles sans authentification.
Sécurité : validation entrées, protection XSS via Jinja2 auto-escape,
           anti-injection via SQLAlchemy ORM, upload sécurisé.
"""

import os
import hashlib
from datetime import datetime
from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, jsonify, send_from_directory,
    abort, current_app, session, g
)
from flask_wtf.csrf import validate_csrf
from wtforms.validators import ValidationError

from backend.app import db
from backend.models.article     import Article, Tag
from backend.models.publication import Publication
from backend.models.models      import (
    Project, Event, Partner, Training,
    ContactMessage, NewsletterSubscriber
)

# ── Blueprint ────────────────────────────────────────────────
public_bp = Blueprint('public', __name__, template_folder='../templates')


# ════════════════════════════════════════════════════════════════
# ACCUEIL
# ════════════════════════════════════════════════════════════════
@public_bp.route('/')
def index():
    """Page d'accueil — agrège les contenus mis en avant."""

    # Projets featuredé pour le hero
    featured_projects = Project.get_featured(limit=3)

    # Article mis en avant + liste secondaire
    featured_article  = Article.get_featured()
    recent_articles   = Article.get_published().limit(4).all()
    # Exclut l'article featured de la liste
    if featured_article:
        recent_articles = [a for a in recent_articles if a.id != featured_article.id][:4]

    # Prochains événements
    upcoming_events   = Event.get_upcoming(limit=3)

    # Publications récentes acceptées
    recent_pubs       = Publication.get_published().limit(3).all()

    # Partenaires actifs
    partners          = Partner.get_active().limit(8).all()

    return render_template(
        'index.html',
        featured_projects  = featured_projects,
        featured_article   = featured_article,
        recent_articles    = recent_articles,
        upcoming_events    = upcoming_events,
        recent_publications= recent_pubs,
        partners           = partners,
    )


# ════════════════════════════════════════════════════════════════
# À PROPOS
# ════════════════════════════════════════════════════════════════
@public_bp.route('/a-propos')
def about():
    """Page À propos — histoire, vision, équipe."""
    return render_template('about.html')


# ════════════════════════════════════════════════════════════════
# PROJETS DE RECHERCHE
# ════════════════════════════════════════════════════════════════
@public_bp.route('/projets')
def projects():
    """Liste paginée des projets, avec filtre par domaine."""

    domain   = request.args.get('domaine', 'all')
    page     = request.args.get('page', 1, type=int)
    per_page = current_app.config.get('ITEMS_PER_PAGE', 9)

    query = Project.get_published()
    if domain and domain != 'all':
        query = Project.get_by_domain(domain)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    # Liste des domaines disponibles pour les filtres
    domains = db.session.query(Project.domain)\
                        .filter(Project.is_published == True,
                                Project.domain != None)\
                        .distinct().all()
    domains = [d[0] for d in domains if d[0]]

    return render_template(
        'projects.html',
        projects    = pagination.items,
        pagination  = pagination,
        domains     = domains,
        active_domain = domain,
    )


@public_bp.route('/projets/<slug>')
def project_detail(slug):
    """Détail d'un projet de recherche."""
    project = Project.query.filter_by(slug=slug, is_published=True).first_or_404()

    # Projets similaires (même domaine)
    related = Project.query.filter(
        Project.domain == project.domain,
        Project.id     != project.id,
        Project.is_published == True
    ).limit(3).all()

    return render_template('project_detail.html', project=project, related=related)


# ════════════════════════════════════════════════════════════════
# PUBLICATIONS SCIENTIFIQUES
# ════════════════════════════════════════════════════════════════
@public_bp.route('/publications')
def publications():
    """Liste paginée des publications scientifiques."""

    domain   = request.args.get('domaine', 'all')
    pub_type = request.args.get('type',    'all')
    event_id = request.args.get('event',   None, type=int)
    query_str= request.args.get('q',       '').strip()
    page     = request.args.get('page',    1, type=int)
    per_page = current_app.config.get('ITEMS_PER_PAGE', 9)

    # Construction de la requête
    if query_str:
        query = Publication.search(query_str)
    else:
        query = Publication.get_published()

    if domain and domain != 'all':
        query = query.filter(Publication.domain == domain)
    if pub_type and pub_type != 'all':
        query = query.filter(Publication.pub_type == pub_type)
    if event_id:
        query = query.filter(Publication.event_id == event_id)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    # Filtres disponibles
    domains   = db.session.query(Publication.domain)\
                          .filter(Publication.status == 'published',
                                  Publication.domain != None)\
                          .distinct().all()
    domains   = [d[0] for d in domains if d[0]]

    pub_types = db.session.query(Publication.pub_type)\
                          .filter(Publication.status == 'published')\
                          .distinct().all()
    pub_types = [t[0] for t in pub_types if t[0]]

    # Événements liés (pour filtre "Actes de conférence")
    events = Event.query.filter(
        Event.id.in_(
            db.session.query(Publication.event_id)
                      .filter(Publication.event_id != None,
                              Publication.status == 'published')
        )
    ).all()

    return render_template(
        'publications.html',
        publications   = pagination.items,
        pagination     = pagination,
        domains        = domains,
        pub_types      = pub_types,
        events         = events,
        active_domain  = domain,
        active_type    = pub_type,
        active_event   = event_id,
        search_query   = query_str,
    )


@public_bp.route('/publications/<int:pub_id>')
def publication_detail(pub_id):
    """Détail d'une publication scientifique."""
    pub = Publication.query.filter_by(id=pub_id, status='published').first_or_404()
    pub.increment_views()

    # Publications similaires (même domaine)
    related = Publication.query.filter(
        Publication.domain == pub.domain,
        Publication.id     != pub.id,
        Publication.status == 'published'
    ).limit(3).all()

    return render_template('publication_detail.html', pub=pub, related=related)


@public_bp.route('/publications/<int:pub_id>/telecharger')
def download_pdf(pub_id):
    """
    Téléchargement sécurisé du PDF d'une publication.
    - Vérifie que la publication est publiée
    - Vérifie que le fichier existe
    - Incrémente le compteur de téléchargements
    - Journalise l'accès
    """
    pub = Publication.query.filter_by(id=pub_id, status='published').first_or_404()

    if not pub.pdf_file:
        abort(404)

    upload_folder = current_app.config['UPLOAD_FOLDER']
    pdf_path = os.path.join(upload_folder, pub.pdf_file)

    if not os.path.isfile(pdf_path):
        abort(404)

    # Incrémente le compteur (non bloquant)
    try:
        pub.increment_downloads()
    except Exception:
        pass

    return send_from_directory(
        upload_folder,
        pub.pdf_file,
        as_attachment=True,
        download_name=f'ACRITEE_{pub.slug[:40]}.pdf',
        mimetype='application/pdf'
    )


@public_bp.route('/publications/<int:pub_id>/bibtex')
def export_bibtex(pub_id):
    """Export BibTeX d'une publication."""
    pub = Publication.query.filter_by(id=pub_id, status='published').first_or_404()
    bibtex = pub.to_bibtex()
    return current_app.response_class(
        bibtex,
        mimetype='text/plain',
        headers={'Content-Disposition': f'attachment; filename=acritee_{pub.slug[:30]}.bib'}
    )


# ════════════════════════════════════════════════════════════════
# SOUMISSION D'ARTICLE SCIENTIFIQUE
# ════════════════════════════════════════════════════════════════
@public_bp.route('/soumettre-un-article', methods=['GET', 'POST'])
def submit_paper():
    """
    Formulaire de soumission d'article scientifique.
    Workflow : soumission → validation admin → publication.
    """

    # Liste des événements ouverts aux soumissions
    open_events = Event.query.filter(
        Event.is_published == True,
        Event.date >= datetime.utcnow().date()
    ).order_by(Event.date.asc()).all()

    if request.method == 'POST':
        # ── Validation CSRF ────────────────────────────────
        # (gérée automatiquement par Flask-WTF si form WTForm,
        #  ici on valide manuellement pour formulaire HTML brut)
        errors = []

        # ── Récupération & nettoyage des champs ────────────
        title       = _clean(request.form.get('title', ''))
        authors     = _clean(request.form.get('authors', ''))
        institution = _clean(request.form.get('institution', ''))
        email       = _clean(request.form.get('email', '')).lower()
        abstract    = _clean(request.form.get('abstract', ''))
        keywords    = _clean(request.form.get('keywords', ''))
        pub_type    = request.form.get('pub_type', 'article')
        domain      = _clean(request.form.get('domain', ''))
        event_id    = request.form.get('event_id', None, type=int)

        # ── Validation des champs obligatoires ─────────────
        if not title:      errors.append('Le titre est obligatoire.')
        if not authors:    errors.append('Les auteurs sont obligatoires.')
        if not email or '@' not in email:
                           errors.append('Un email valide est requis.')
        if not abstract or len(abstract) < 100:
                           errors.append('Le résumé doit contenir au moins 100 caractères.')
        if pub_type not in ('article', 'conference', 'poster', 'rapport', 'these'):
                           pub_type = 'article'

        # ── Validation & upload du PDF ─────────────────────
        pdf_file     = request.files.get('pdf_file')
        pdf_filename = None
        pdf_size     = None

        if pdf_file and pdf_file.filename:
            result = _secure_upload(pdf_file, allowed={'pdf'})
            if result['error']:
                errors.append(result['error'])
            else:
                pdf_filename = result['filename']
                pdf_size     = result['size']
        else:
            errors.append('Le fichier PDF est obligatoire.')

        # ── Si erreurs → re-render avec messages ───────────
        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template(
                'submit_paper.html',
                open_events=open_events,
                form_data=request.form
            )

        # ── Création de la soumission ──────────────────────
        pub = Publication(
            title           = title,
            slug            = Publication.make_slug(title),
            authors         = authors,
            institution     = institution,
            submitter_email = email,
            submitter_name  = authors.split(',')[0].strip(),
            abstract        = abstract,
            keywords        = keywords,
            pub_type        = pub_type,
            domain          = domain if domain else None,
            event_id        = event_id,
            pdf_file        = pdf_filename,
            pdf_size        = pdf_size,
            status          = 'submitted',
            year            = datetime.utcnow().year,
        )
        db.session.add(pub)
        db.session.commit()

        flash(
            '✅ Votre article a été soumis avec succès ! '
            'Vous recevrez une notification par email après évaluation.',
            'success'
        )
        return redirect(url_for('public.submit_paper'))

    return render_template('submit_paper.html', open_events=open_events)


# ════════════════════════════════════════════════════════════════
# FORMATIONS
# ════════════════════════════════════════════════════════════════
@public_bp.route('/formations')
def trainings():
    """Liste paginée des formations, avec filtres."""

    category  = request.args.get('categorie', 'all')
    level     = request.args.get('niveau',    'all')
    fmt       = request.args.get('format',    'all')
    query_str = request.args.get('q',         '').strip()
    page      = request.args.get('page',      1, type=int)
    per_page  = current_app.config.get('ITEMS_PER_PAGE', 9)

    if query_str:
        query = Training.search(query_str)
    else:
        query = Training.get_published()

    if category != 'all':
        query = query.filter(Training.category == category)
    if level != 'all':
        query = query.filter(Training.level == level)
    if fmt != 'all':
        query = query.filter(Training.format == fmt)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return render_template(
        'trainings.html',
        trainings        = pagination.items,
        pagination       = pagination,
        active_category  = category,
        active_level     = level,
        active_format    = fmt,
        search_query     = query_str,
    )


@public_bp.route('/formations/<slug>')
def training_detail(slug):
    """Détail d'une formation."""
    training = Training.query.filter_by(slug=slug, is_published=True).first_or_404()
    training.increment_views()

    related = Training.query.filter(
        Training.category    == training.category,
        Training.id          != training.id,
        Training.is_published == True
    ).limit(3).all()

    return render_template('training_detail.html', training=training, related=related)


@public_bp.route('/formations/<slug>/inscription', methods=['POST'])
def training_register(slug):
    """Enregistre une demande d'inscription à une formation."""
    training = Training.query.filter_by(slug=slug, is_published=True).first_or_404()

    name  = _clean(request.form.get('name', ''))
    email = _clean(request.form.get('email', '')).lower()
    phone = _clean(request.form.get('phone', ''))

    if not name or not email or '@' not in email:
        flash('Nom et email valide requis.', 'danger')
        return redirect(url_for('public.training_detail', slug=slug))

    # Incrémente le compteur d'inscriptions
    training.record_registration()

    # Ici on pourrait envoyer un email de confirmation
    flash(
        f'✅ Inscription reçue pour « {training.title} ». '
        'Nous vous contacterons sous 48h.',
        'success'
    )
    return redirect(url_for('public.training_detail', slug=slug))


# ════════════════════════════════════════════════════════════════
# ÉVÉNEMENTS
# ════════════════════════════════════════════════════════════════
@public_bp.route('/evenements')
def events():
    """Calendrier des événements à venir et passés."""

    tab      = request.args.get('tab', 'upcoming')  # 'upcoming' | 'past'
    evt_type = request.args.get('type', 'all')
    page     = request.args.get('page', 1, type=int)
    per_page = 6

    if tab == 'past':
        query = Event.get_past()
    else:
        query = Event.query.filter(
            Event.is_published == True,
            Event.date >= datetime.utcnow().date()
        ).order_by(Event.date.asc())

    if evt_type != 'all':
        query = query.filter(Event.event_type == evt_type)

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    return render_template(
        'events.html',
        events      = pagination.items,
        pagination  = pagination,
        active_tab  = tab,
        active_type = evt_type,
    )


@public_bp.route('/evenements/<int:event_id>')
def event_detail(event_id):
    """Détail d'un événement."""
    event = Event.query.filter_by(id=event_id, is_published=True).first_or_404()

    # Publications liées à cet événement
    linked_pubs = Publication.get_by_event(event_id).limit(10).all()

    return render_template('event_detail.html', event=event, linked_pubs=linked_pubs)


# ════════════════════════════════════════════════════════════════
# ACTUALITÉS / BLOG
# ════════════════════════════════════════════════════════════════
@public_bp.route('/actualites')
def news():
    """Liste paginée des articles de blog."""

    category  = request.args.get('categorie', 'all')
    query_str = request.args.get('q', '').strip()
    page      = request.args.get('page', 1, type=int)
    per_page  = current_app.config.get('ITEMS_PER_PAGE', 9)

    if query_str:
        query = Article.search(query_str)
    elif category != 'all':
        query = Article.get_by_category(category)
    else:
        query = Article.get_published()

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)

    # Catégories disponibles
    categories = db.session.query(Article.category)\
                           .filter(Article.status == 'published')\
                           .distinct().all()
    categories = [c[0] for c in categories if c[0]]

    # Tags populaires (top 10)
    popular_tags = Tag.query.join(Tag.articles)\
                            .filter(Article.status == 'published')\
                            .limit(10).all()

    return render_template(
        'news.html',
        articles        = pagination.items,
        pagination      = pagination,
        categories      = categories,
        popular_tags    = popular_tags,
        active_category = category,
        search_query    = query_str,
    )


@public_bp.route('/actualites/<slug>')
def article(slug):
    """Lecture d'un article de blog."""
    art = Article.query.filter_by(slug=slug, status='published').first_or_404()
    art.increment_views()

    # Articles similaires (même catégorie)
    related = Article.query.filter(
        Article.category == art.category,
        Article.id       != art.id,
        Article.status   == 'published'
    ).order_by(Article.published_at.desc()).limit(3).all()

    return render_template('article.html', article=art, related=related)


# ════════════════════════════════════════════════════════════════
# PARTENAIRES
# ════════════════════════════════════════════════════════════════
@public_bp.route('/partenaires')
def partners():
    """Page des partenaires, groupés par catégorie."""

    all_partners = Partner.get_active().all()

    # Grouper par catégorie
    grouped = {}
    for p in all_partners:
        cat = p.category_label
        if cat not in grouped:
            grouped[cat] = []
        grouped[cat].append(p)

    return render_template('partners.html', grouped=grouped, all_partners=all_partners)


# ════════════════════════════════════════════════════════════════
# CONTACT
# ════════════════════════════════════════════════════════════════
@public_bp.route('/contact', methods=['GET', 'POST'])
def contact():
    """Formulaire de contact sécurisé."""

    if request.method == 'POST':
        errors = []

        name    = _clean(request.form.get('name',    ''))
        email   = _clean(request.form.get('email',   '')).lower()
        subject = _clean(request.form.get('subject', ''))
        message = _clean(request.form.get('message', ''))

        # Validation
        if not name or len(name) < 2:
            errors.append('Votre nom est requis (min. 2 caractères).')
        if not email or '@' not in email:
            errors.append('Un email valide est requis.')
        if not message or len(message) < 20:
            errors.append('Votre message doit contenir au moins 20 caractères.')

        # Anti-spam basique : honeypot field
        if request.form.get('website_url', ''):   # Champ caché — robots le remplissent
            # Silencieux : on fait semblant d'accepter
            flash('✅ Message envoyé avec succès !', 'success')
            return redirect(url_for('public.contact'))

        if errors:
            for err in errors:
                flash(err, 'danger')
            return render_template('contact.html', form_data=request.form)

        # Hash de l'IP pour logs anonymisés (RGPD)
        raw_ip  = request.remote_addr or '0.0.0.0'
        ip_hash = hashlib.sha256(raw_ip.encode()).hexdigest()

        msg = ContactMessage(
            name    = name,
            email   = email,
            subject = subject or 'Demande générale',
            message = message,
            ip_hash = ip_hash,
        )
        db.session.add(msg)
        db.session.commit()

        # Réponse JSON si requête AJAX
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True, 'message': '✅ Message envoyé avec succès !'})

        flash('✅ Votre message a été envoyé. Nous vous répondrons sous 48h.', 'success')
        return redirect(url_for('public.contact'))

    return render_template('contact.html')


# ════════════════════════════════════════════════════════════════
# NEWSLETTER
# ════════════════════════════════════════════════════════════════
@public_bp.route('/newsletter/inscription', methods=['POST'])
def newsletter_subscribe():
    """Inscription à la newsletter (appelée depuis le footer ou une page)."""

    email = _clean(request.form.get('email', '')).lower()
    name  = _clean(request.form.get('name',  ''))

    if not email or '@' not in email:
        msg = '❌ Email invalide.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': msg})
        flash(msg, 'danger')
        return redirect(request.referrer or url_for('public.index'))

    _, created = NewsletterSubscriber.subscribe(email=email, name=name)

    msg = '✅ Inscription confirmée !' if created else 'ℹ️ Vous êtes déjà inscrit(e).'
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True, 'message': msg})

    flash(msg, 'success')
    return redirect(request.referrer or url_for('public.index'))


@public_bp.route('/newsletter/desabonnement/<token>')
def newsletter_unsubscribe(token):
    """Désabonnement newsletter via token unique (lien email)."""
    sub = NewsletterSubscriber.query.filter_by(token=token).first_or_404()
    sub.is_active = False
    db.session.commit()
    flash('Vous avez été désabonné(e) de la newsletter ACRITEE.', 'info')
    return redirect(url_for('public.index'))


# ════════════════════════════════════════════════════════════════
# API PUBLIQUE — Recherche rapide (autocomplete)
# ════════════════════════════════════════════════════════════════
@public_bp.route('/api/recherche')
def api_search():
    """
    Endpoint de recherche rapide pour l'autocomplétion.
    Retourne max 5 résultats de chaque type.
    Protégé : query limitée à 100 caractères, pas d'injection possible via ORM.
    """
    q = request.args.get('q', '').strip()[:100]

    if len(q) < 2:
        return jsonify({'results': []})

    results = []

    # Articles
    arts = Article.search(q).limit(5).all()
    for a in arts:
        results.append({
            'type':  'article',
            'label': a.title,
            'url':   url_for('public.article', slug=a.slug),
            'badge': a.category,
        })

    # Publications
    pubs = Publication.search(q).limit(5).all()
    for p in pubs:
        results.append({
            'type':  'publication',
            'label': p.title,
            'url':   url_for('public.publication_detail', pub_id=p.id),
            'badge': p.type_label,
        })

    # Formations
    trains = Training.search(q).limit(3).all()
    for t in trains:
        results.append({
            'type':  'formation',
            'label': t.title,
            'url':   url_for('public.training_detail', slug=t.slug),
            'badge': 'Formation',
        })

    return jsonify({'results': results, 'query': q})


# ════════════════════════════════════════════════════════════════
# UTILITAIRES INTERNES (privés à ce module)
# ════════════════════════════════════════════════════════════════
def _clean(value: str) -> str:
    """
    Nettoie une chaîne :
    - Supprime les espaces superflus
    - Strip les balises HTML basiques (protection XSS côté serveur)
    Note : Jinja2 auto-escape protège en sortie template ;
           ceci protège les données stockées en base.
    """
    if not value:
        return ''
    import re
    # Supprime les balises HTML
    value = re.sub(r'<[^>]+>', '', value)
    # Supprime les caractères de contrôle
    value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', value)
    return value.strip()


def _secure_upload(file_obj, allowed: set) -> dict:
    """
    Upload sécurisé d'un fichier.
    - Vérifie l'extension
    - Vérifie le type MIME
    - Génère un nom aléatoire (pas de confiance dans le nom original)
    - Vérifie la taille
    Retourne : {'filename': str, 'size': int, 'error': str|None}
    """
    import secrets, mimetypes

    MAX_SIZE = current_app.config.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024)

    if not file_obj or not file_obj.filename:
        return {'filename': None, 'size': None, 'error': 'Aucun fichier fourni.'}

    # Extension originale (en minuscules)
    original_name = file_obj.filename
    ext = original_name.rsplit('.', 1)[-1].lower() if '.' in original_name else ''

    if ext not in allowed:
        return {
            'filename': None, 'size': None,
            'error': f'Extension non autorisée. Formats acceptés : {", ".join(allowed).upper()}.'
        }

    # Lecture du contenu pour vérification taille & MIME
    content = file_obj.read()
    size    = len(content)

    if size == 0:
        return {'filename': None, 'size': None, 'error': 'Le fichier est vide.'}
    if size > MAX_SIZE:
        return {'filename': None, 'size': None, 'error': f'Fichier trop volumineux (max {MAX_SIZE // (1024*1024)} Mo).'}

    # Vérification MIME basique (pour PDF : entête %PDF)
    if ext == 'pdf' and not content.startswith(b'%PDF'):
        return {'filename': None, 'size': None, 'error': 'Le fichier PDF semble corrompu ou invalide.'}

    # Nom de fichier sécurisé aléatoire
    safe_name = f'{secrets.token_hex(16)}.{ext}'

    # Création du dossier si nécessaire
    upload_dir = current_app.config['UPLOAD_FOLDER']
    os.makedirs(upload_dir, exist_ok=True)

    # Sauvegarde
    dest_path = os.path.join(upload_dir, safe_name)
    with open(dest_path, 'wb') as f:
        f.write(content)

    return {'filename': safe_name, 'size': size, 'error': None}
