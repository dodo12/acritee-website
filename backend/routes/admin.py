"""
ACRITEE — Routes Administration
=================================
Dashboard admin : statistiques, CRUD complet de tous les contenus.
Accès restreint : @login_required + @admin_required sur chaque route.

Contenus gérés :
  - Articles (blog)
  - Publications scientifiques (workflow validation)
  - Projets de recherche
  - Événements
  - Formations
  - Partenaires
  - Messages de contact
  - Newsletter
"""

import os
from datetime import datetime, date

from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, jsonify, current_app, send_from_directory
)
from flask_login import login_required, current_user

from backend.app import db
from backend.models.user        import User
from backend.models.article     import Article, Tag
from backend.models.publication import Publication
from backend.models.models      import (
    Project, Event, Partner, Training,
    ContactMessage, NewsletterSubscriber
)
from backend.routes.auth        import admin_required
from backend.routes.public      import _secure_upload   # Utilitaire upload partagé

# ── Blueprint ────────────────────────────────────────────────
admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


# ════════════════════════════════════════════════════════════════
# DASHBOARD — Vue d'ensemble
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/')
@admin_bp.route('/dashboard')
@login_required
@admin_required
def dashboard():
    """Tableau de bord principal avec statistiques globales."""

    stats = {
        # Contenus
        'articles':       Article.query.count(),
        'articles_draft': Article.query.filter_by(status='draft').count(),
        'publications':   Publication.query.count(),
        'pubs_pending':   Publication.query.filter(
                              Publication.status.in_(['submitted','in_review'])
                          ).count(),
        'projects':       Project.query.count(),
        'events':         Event.query.count(),
        'trainings':      Training.query.count(),
        'partners':       Partner.query.count(),
        # Messages
        'messages_unread': ContactMessage.query.filter_by(is_read=False).count(),
        'subscribers':     NewsletterSubscriber.query.filter_by(is_active=True).count(),
        # Stats publications
        'pub_stats':       Publication.get_stats(),
        # Top publications
        'top_downloads':   Publication.get_most_downloaded(limit=5),
    }

    # Derniers messages non lus
    recent_messages = ContactMessage.query\
                                    .filter_by(is_read=False)\
                                    .order_by(ContactMessage.created_at.desc())\
                                    .limit(5).all()

    # Soumissions en attente
    pending_pubs = Publication.get_pending().limit(5).all()

    # Prochains événements
    upcoming = Event.get_upcoming(limit=3)

    return render_template(
        'admin/dashboard.html',
        stats           = stats,
        recent_messages = recent_messages,
        pending_pubs    = pending_pubs,
        upcoming        = upcoming,
        page_title      = 'Tableau de bord',
    )


# ════════════════════════════════════════════════════════════════
# ARTICLES — CRUD
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/articles')
@login_required
@admin_required
def articles_list():
    """Liste tous les articles avec filtres et pagination."""
    status    = request.args.get('status', 'all')
    page      = request.args.get('page', 1, type=int)

    query = Article.query.order_by(Article.created_at.desc())
    if status != 'all':
        query = query.filter_by(status=status)

    pagination = query.paginate(page=page, per_page=20, error_out=False)

    return render_template(
        'admin/articles.html',
        articles    = pagination.items,
        pagination  = pagination,
        active_status = status,
        page_title  = 'Articles',
    )


@admin_bp.route('/articles/nouveau', methods=['GET', 'POST'])
@login_required
@admin_required
def article_create():
    """Créer un nouvel article."""
    if request.method == 'POST':
        data, image_name = _extract_article_form()
        if data is None:
            return render_template('admin/article_form.html', page_title='Nouvel article')

        art = Article(
            title       = data['title'],
            slug        = Article.make_slug(data['title']),
            excerpt     = data['excerpt'],
            content     = data['content'],
            category    = data['category'],
            author      = data['author'] or current_user.name,
            author_id   = current_user.id,
            meta_title  = data['meta_title'],
            meta_desc   = data['meta_desc'],
            image       = image_name,
            is_featured = data['is_featured'],
            status      = 'draft',
        )

        # Tags
        for tag_name in data['tags']:
            art.tags.append(Tag.get_or_create(tag_name))

        db.session.add(art)
        db.session.commit()

        # Publication directe si demandée
        if data['action'] == 'publish':
            art.publish()
            flash('✅ Article créé et publié.', 'success')
        else:
            flash('✅ Article enregistré en brouillon.', 'success')

        return redirect(url_for('admin.articles_list'))

    return render_template('admin/article_form.html', page_title='Nouvel article', article=None)


@admin_bp.route('/articles/<int:art_id>/modifier', methods=['GET', 'POST'])
@login_required
@admin_required
def article_edit(art_id):
    """Modifier un article existant."""
    art = Article.query.get_or_404(art_id)

    if request.method == 'POST':
        data, image_name = _extract_article_form()
        if data is None:
            return render_template('admin/article_form.html', article=art, page_title='Modifier article')

        art.title      = data['title']
        art.excerpt    = data['excerpt']
        art.content    = data['content']
        art.category   = data['category']
        art.author     = data['author'] or current_user.name
        art.meta_title = data['meta_title']
        art.meta_desc  = data['meta_desc']
        art.is_featured= data['is_featured']
        art.updated_at = datetime.utcnow()

        if image_name:
            art.image = image_name

        # Mise à jour des tags
        art.tags.clear()
        for tag_name in data['tags']:
            art.tags.append(Tag.get_or_create(tag_name))

        db.session.commit()

        if data['action'] == 'publish' and art.status != 'published':
            art.publish()
            flash('✅ Article mis à jour et publié.', 'success')
        elif data['action'] == 'unpublish':
            art.unpublish()
            flash('⚠️ Article repassé en brouillon.', 'info')
        else:
            flash('✅ Article mis à jour.', 'success')

        return redirect(url_for('admin.articles_list'))

    return render_template('admin/article_form.html', article=art, page_title='Modifier article')


@admin_bp.route('/articles/<int:art_id>/supprimer', methods=['POST'])
@login_required
@admin_required
def article_delete(art_id):
    """Supprime un article (action irréversible)."""
    art = Article.query.get_or_404(art_id)
    db.session.delete(art)
    db.session.commit()
    flash(f'🗑 Article « {art.title[:50]} » supprimé.', 'info')
    return redirect(url_for('admin.articles_list'))


# ════════════════════════════════════════════════════════════════
# PUBLICATIONS — CRUD + Workflow validation
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/publications')
@login_required
@admin_required
def publications_list():
    """Liste toutes les publications avec filtre par statut."""
    status = request.args.get('status', 'all')
    page   = request.args.get('page', 1, type=int)

    query = Publication.query.order_by(Publication.created_at.desc())
    if status != 'all':
        query = query.filter_by(status=status)

    pagination = query.paginate(page=page, per_page=20, error_out=False)
    pub_stats  = Publication.get_stats()

    return render_template(
        'admin/publications.html',
        publications  = pagination.items,
        pagination    = pagination,
        active_status = status,
        pub_stats     = pub_stats,
        page_title    = 'Publications scientifiques',
    )


@admin_bp.route('/publications/<int:pub_id>')
@login_required
@admin_required
def publication_view(pub_id):
    """Voir le détail d'une soumission (pour évaluation)."""
    pub = Publication.query.get_or_404(pub_id)
    return render_template(
        'admin/publication_detail.html',
        pub        = pub,
        page_title = f'Publication — {pub.title[:50]}',
    )


@admin_bp.route('/publications/<int:pub_id>/valider', methods=['POST'])
@login_required
@admin_required
def publication_accept(pub_id):
    """Accepte une publication soumise."""
    pub     = Publication.query.get_or_404(pub_id)
    comment = request.form.get('comment', '').strip()
    pub.accept(comment=comment or None)
    flash(f'✅ Publication « {pub.title[:60]} » acceptée.', 'success')
    return redirect(url_for('admin.publications_list', status='accepted'))


@admin_bp.route('/publications/<int:pub_id>/publier', methods=['POST'])
@login_required
@admin_required
def publication_publish(pub_id):
    """Publie une publication acceptée (visible publiquement)."""
    pub = Publication.query.get_or_404(pub_id)
    pub.publish()
    flash(f'🌐 Publication « {pub.title[:60]} » mise en ligne. DOI : {pub.doi}', 'success')
    return redirect(url_for('admin.publications_list', status='published'))


@admin_bp.route('/publications/<int:pub_id>/rejeter', methods=['POST'])
@login_required
@admin_required
def publication_reject(pub_id):
    """Rejette une soumission avec commentaire."""
    pub     = Publication.query.get_or_404(pub_id)
    comment = request.form.get('comment', '').strip()
    if not comment:
        flash('⚠️ Un commentaire est requis pour rejeter une soumission.', 'danger')
        return redirect(url_for('admin.publication_view', pub_id=pub_id))
    pub.reject(comment=comment)
    flash(f'❌ Publication rejetée.', 'info')
    return redirect(url_for('admin.publications_list', status='rejected'))


@admin_bp.route('/publications/<int:pub_id>/supprimer', methods=['POST'])
@login_required
@admin_required
def publication_delete(pub_id):
    """Supprime définitivement une publication."""
    pub = Publication.query.get_or_404(pub_id)
    # Supprime aussi le fichier PDF si présent
    if pub.pdf_file:
        _delete_file(pub.pdf_file)
    db.session.delete(pub)
    db.session.commit()
    flash('🗑 Publication supprimée.', 'info')
    return redirect(url_for('admin.publications_list'))


# ════════════════════════════════════════════════════════════════
# PROJETS — CRUD
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/projets')
@login_required
@admin_required
def projects_list():
    page  = request.args.get('page', 1, type=int)
    query = Project.query.order_by(Project.created_at.desc())
    pagination = query.paginate(page=page, per_page=20, error_out=False)
    return render_template(
        'admin/projects.html',
        projects   = pagination.items,
        pagination = pagination,
        page_title = 'Projets de recherche',
    )


@admin_bp.route('/projets/nouveau', methods=['GET', 'POST'])
@login_required
@admin_required
def project_create():
    if request.method == 'POST':
        title  = _clean_field('title')
        if not title:
            flash('Le titre est obligatoire.', 'danger')
            return render_template('admin/project_form.html', page_title='Nouveau projet', project=None)

        image_name = _handle_image_upload('image')

        # Dates
        start = _parse_date(request.form.get('start_date', ''))
        end   = _parse_date(request.form.get('end_date',   ''))

        proj = Project(
            title          = title,
            slug           = Project.make_slug(title),
            excerpt        = _clean_field('excerpt'),
            description    = request.form.get('description', ''),
            objectives     = request.form.get('objectives', ''),
            results        = request.form.get('results', ''),
            domain         = _clean_field('domain'),
            tags_raw       = _clean_field('tags'),
            icon           = _clean_field('icon') or '🔬',
            image          = image_name,
            status         = request.form.get('status', 'active'),
            is_published   = bool(request.form.get('is_published')),
            is_featured    = bool(request.form.get('is_featured')),
            team_members   = _clean_field('team_members'),
            funding_source = _clean_field('funding_source'),
            budget         = _clean_field('budget'),
            start_date     = start,
            end_date       = end,
        )
        db.session.add(proj)
        db.session.commit()
        flash('✅ Projet créé avec succès.', 'success')
        return redirect(url_for('admin.projects_list'))

    return render_template('admin/project_form.html', page_title='Nouveau projet', project=None)


@admin_bp.route('/projets/<int:proj_id>/modifier', methods=['GET', 'POST'])
@login_required
@admin_required
def project_edit(proj_id):
    proj = Project.query.get_or_404(proj_id)

    if request.method == 'POST':
        proj.title          = _clean_field('title') or proj.title
        proj.excerpt        = _clean_field('excerpt')
        proj.description    = request.form.get('description', '')
        proj.objectives     = request.form.get('objectives', '')
        proj.results        = request.form.get('results', '')
        proj.domain         = _clean_field('domain')
        proj.tags_raw       = _clean_field('tags')
        proj.icon           = _clean_field('icon') or proj.icon
        proj.status         = request.form.get('status', proj.status)
        proj.is_published   = bool(request.form.get('is_published'))
        proj.is_featured    = bool(request.form.get('is_featured'))
        proj.team_members   = _clean_field('team_members')
        proj.funding_source = _clean_field('funding_source')
        proj.budget         = _clean_field('budget')
        proj.start_date     = _parse_date(request.form.get('start_date', ''))
        proj.end_date       = _parse_date(request.form.get('end_date',   ''))
        proj.updated_at     = datetime.utcnow()

        new_image = _handle_image_upload('image')
        if new_image:
            proj.image = new_image

        db.session.commit()
        flash('✅ Projet mis à jour.', 'success')
        return redirect(url_for('admin.projects_list'))

    return render_template('admin/project_form.html', project=proj, page_title='Modifier projet')


@admin_bp.route('/projets/<int:proj_id>/supprimer', methods=['POST'])
@login_required
@admin_required
def project_delete(proj_id):
    proj = Project.query.get_or_404(proj_id)
    db.session.delete(proj)
    db.session.commit()
    flash(f'🗑 Projet « {proj.title[:50]} » supprimé.', 'info')
    return redirect(url_for('admin.projects_list'))


# ════════════════════════════════════════════════════════════════
# ÉVÉNEMENTS — CRUD
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/evenements')
@login_required
@admin_required
def events_list():
    tab  = request.args.get('tab', 'upcoming')
    page = request.args.get('page', 1, type=int)

    if tab == 'past':
        query = Event.query.filter(Event.date < date.today())
    else:
        query = Event.query.filter(Event.date >= date.today())

    pagination = query.order_by(Event.date.asc())\
                      .paginate(page=page, per_page=20, error_out=False)

    return render_template(
        'admin/events.html',
        events     = pagination.items,
        pagination = pagination,
        active_tab = tab,
        today      = date.today(),
        page_title = 'Événements',
    )


@admin_bp.route('/evenements/nouveau', methods=['GET', 'POST'])
@login_required
@admin_required
def event_create():
    if request.method == 'POST':
        title    = _clean_field('title')
        evt_date = _parse_date(request.form.get('date', ''))

        if not title or not evt_date:
            flash('Titre et date sont obligatoires.', 'danger')
            return render_template('admin/event_form.html', page_title='Nouvel événement', event=None)

        image_name = _handle_image_upload('image')
        flyer_name = _handle_pdf_upload('flyer')

        evt = Event(
            title              = title,
            slug               = Event.make_slug(title),
            excerpt            = _clean_field('excerpt'),
            description        = request.form.get('description', ''),
            program            = request.form.get('program', ''),
            event_type         = request.form.get('event_type', 'seminaire'),
            domain             = _clean_field('domain'),
            location           = _clean_field('location'),
            address            = _clean_field('address'),
            is_online          = bool(request.form.get('is_online')),
            online_link        = _clean_field('online_link'),
            date               = evt_date,
            end_date           = _parse_date(request.form.get('end_date', '')),
            time               = _clean_field('time') or '09h00',
            end_time           = _clean_field('end_time'),
            image              = image_name,
            flyer              = flyer_name,
            registration_open  = bool(request.form.get('registration_open')),
            registration_url   = _clean_field('registration_url'),
            registration_deadline = _parse_date(request.form.get('registration_deadline', '')),
            max_participants   = request.form.get('max_participants', None, type=int),
            is_free            = bool(request.form.get('is_free')),
            price              = _clean_field('price'),
            is_published       = bool(request.form.get('is_published')),
            is_featured        = bool(request.form.get('is_featured')),
        )
        db.session.add(evt)
        db.session.commit()
        flash('✅ Événement créé.', 'success')
        return redirect(url_for('admin.events_list'))

    return render_template('admin/event_form.html', page_title='Nouvel événement', event=None)


@admin_bp.route('/evenements/<int:evt_id>/modifier', methods=['GET', 'POST'])
@login_required
@admin_required
def event_edit(evt_id):
    evt = Event.query.get_or_404(evt_id)

    if request.method == 'POST':
        evt.title              = _clean_field('title') or evt.title
        evt.excerpt            = _clean_field('excerpt')
        evt.description        = request.form.get('description', '')
        evt.program            = request.form.get('program', '')
        evt.event_type         = request.form.get('event_type', evt.event_type)
        evt.domain             = _clean_field('domain')
        evt.location           = _clean_field('location')
        evt.address            = _clean_field('address')
        evt.is_online          = bool(request.form.get('is_online'))
        evt.online_link        = _clean_field('online_link')
        evt.date               = _parse_date(request.form.get('date', '')) or evt.date
        evt.end_date           = _parse_date(request.form.get('end_date', ''))
        evt.time               = _clean_field('time') or evt.time
        evt.end_time           = _clean_field('end_time')
        evt.registration_open  = bool(request.form.get('registration_open'))
        evt.registration_url   = _clean_field('registration_url')
        evt.registration_deadline = _parse_date(request.form.get('registration_deadline', ''))
        evt.max_participants   = request.form.get('max_participants', None, type=int)
        evt.is_free            = bool(request.form.get('is_free'))
        evt.price              = _clean_field('price')
        evt.is_published       = bool(request.form.get('is_published'))
        evt.is_featured        = bool(request.form.get('is_featured'))
        evt.updated_at         = datetime.utcnow()

        new_image = _handle_image_upload('image')
        new_flyer = _handle_pdf_upload('flyer')
        if new_image: evt.image = new_image
        if new_flyer: evt.flyer = new_flyer

        db.session.commit()
        flash('✅ Événement mis à jour.', 'success')
        return redirect(url_for('admin.events_list'))

    return render_template('admin/event_form.html', event=evt, page_title='Modifier événement')


@admin_bp.route('/evenements/<int:evt_id>/supprimer', methods=['POST'])
@login_required
@admin_required
def event_delete(evt_id):
    evt = Event.query.get_or_404(evt_id)
    db.session.delete(evt)
    db.session.commit()
    flash(f'🗑 Événement supprimé.', 'info')
    return redirect(url_for('admin.events_list'))


# ════════════════════════════════════════════════════════════════
# FORMATIONS — CRUD
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/formations')
@login_required
@admin_required
def trainings_list():
    page  = request.args.get('page', 1, type=int)
    query = Training.query.order_by(Training.created_at.desc())
    pagination = query.paginate(page=page, per_page=20, error_out=False)
    return render_template(
        'admin/trainings.html',
        trainings  = pagination.items,
        pagination = pagination,
        page_title = 'Formations',
    )


@admin_bp.route('/formations/nouvelle', methods=['GET', 'POST'])
@login_required
@admin_required
def training_create():
    if request.method == 'POST':
        title = _clean_field('title')
        if not title:
            flash('Le titre est obligatoire.', 'danger')
            return render_template('admin/training_form.html', page_title='Nouvelle formation', training=None)

        image_name    = _handle_image_upload('image')
        brochure_name = _handle_pdf_upload('brochure')

        t = Training(
            title            = title,
            slug             = Training.make_slug(title),
            excerpt          = _clean_field('excerpt'),
            description      = request.form.get('description', ''),
            objectives       = request.form.get('objectives', ''),
            prerequisites    = request.form.get('prerequisites', ''),
            category         = request.form.get('category', 'technique'),
            level            = request.form.get('level', 'intermediaire'),
            domain           = _clean_field('domain'),
            format           = request.form.get('format', 'presentiel'),
            duration         = _clean_field('duration'),
            language         = _clean_field('language') or 'Français',
            is_free          = bool(request.form.get('is_free')),
            price            = _clean_field('price'),
            is_certified     = bool(request.form.get('is_certified')),
            image            = image_name,
            brochure         = brochure_name,
            registration_url = _clean_field('registration_url'),
            next_session     = _parse_date(request.form.get('next_session', '')),
            max_participants = request.form.get('max_participants', None, type=int),
            trainer_name     = _clean_field('trainer_name'),
            trainer_bio      = request.form.get('trainer_bio', ''),
            is_published     = bool(request.form.get('is_published')),
            is_featured      = bool(request.form.get('is_featured')),
        )
        db.session.add(t)
        db.session.commit()
        flash('✅ Formation créée.', 'success')
        return redirect(url_for('admin.trainings_list'))

    return render_template('admin/training_form.html', page_title='Nouvelle formation', training=None)


@admin_bp.route('/formations/<int:tid>/modifier', methods=['GET', 'POST'])
@login_required
@admin_required
def training_edit(tid):
    t = Training.query.get_or_404(tid)

    if request.method == 'POST':
        t.title            = _clean_field('title') or t.title
        t.excerpt          = _clean_field('excerpt')
        t.description      = request.form.get('description', '')
        t.objectives       = request.form.get('objectives', '')
        t.prerequisites    = request.form.get('prerequisites', '')
        t.category         = request.form.get('category', t.category)
        t.level            = request.form.get('level', t.level)
        t.domain           = _clean_field('domain')
        t.format           = request.form.get('format', t.format)
        t.duration         = _clean_field('duration')
        t.language         = _clean_field('language') or t.language
        t.is_free          = bool(request.form.get('is_free'))
        t.price            = _clean_field('price')
        t.is_certified     = bool(request.form.get('is_certified'))
        t.registration_url = _clean_field('registration_url')
        t.next_session     = _parse_date(request.form.get('next_session', ''))
        t.max_participants = request.form.get('max_participants', None, type=int)
        t.trainer_name     = _clean_field('trainer_name')
        t.trainer_bio      = request.form.get('trainer_bio', '')
        t.is_published     = bool(request.form.get('is_published'))
        t.is_featured      = bool(request.form.get('is_featured'))
        t.updated_at       = datetime.utcnow()

        new_img = _handle_image_upload('image')
        new_bro = _handle_pdf_upload('brochure')
        if new_img: t.image    = new_img
        if new_bro: t.brochure = new_bro

        db.session.commit()
        flash('✅ Formation mise à jour.', 'success')
        return redirect(url_for('admin.trainings_list'))

    return render_template('admin/training_form.html', training=t, page_title='Modifier formation')


@admin_bp.route('/formations/<int:tid>/supprimer', methods=['POST'])
@login_required
@admin_required
def training_delete(tid):
    t = Training.query.get_or_404(tid)
    db.session.delete(t)
    db.session.commit()
    flash('🗑 Formation supprimée.', 'info')
    return redirect(url_for('admin.trainings_list'))


# ════════════════════════════════════════════════════════════════
# PARTENAIRES — CRUD
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/partenaires')
@login_required
@admin_required
def partners_list():
    partners = Partner.query.order_by(Partner.order.asc(), Partner.name.asc()).all()
    return render_template(
        'admin/partners.html',
        partners   = partners,
        page_title = 'Partenaires',
    )


@admin_bp.route('/partenaires/nouveau', methods=['GET', 'POST'])
@login_required
@admin_required
def partner_create():
    if request.method == 'POST':
        logo_name = _handle_image_upload('logo')
        p = Partner(
            name        = _clean_field('name'),
            description = request.form.get('description', ''),
            category    = request.form.get('category', 'académique'),
            country     = _clean_field('country') or 'Cameroun',
            website     = _clean_field('website'),
            logo        = logo_name,
            is_featured = bool(request.form.get('is_featured')),
            order       = request.form.get('order', 0, type=int),
        )
        db.session.add(p)
        db.session.commit()
        flash('✅ Partenaire ajouté.', 'success')
        return redirect(url_for('admin.partners_list'))

    return render_template('admin/partner_form.html', page_title='Nouveau partenaire', partner=None)


@admin_bp.route('/partenaires/<int:pid>/modifier', methods=['GET', 'POST'])
@login_required
@admin_required
def partner_edit(pid):
    p = Partner.query.get_or_404(pid)

    if request.method == 'POST':
        p.name        = _clean_field('name') or p.name
        p.description = request.form.get('description', '')
        p.category    = request.form.get('category', p.category)
        p.country     = _clean_field('country') or p.country
        p.website     = _clean_field('website')
        p.is_featured = bool(request.form.get('is_featured'))
        p.is_active   = bool(request.form.get('is_active'))
        p.order       = request.form.get('order', p.order, type=int)

        new_logo = _handle_image_upload('logo')
        if new_logo: p.logo = new_logo

        db.session.commit()
        flash('✅ Partenaire mis à jour.', 'success')
        return redirect(url_for('admin.partners_list'))

    return render_template('admin/partner_form.html', partner=p, page_title='Modifier partenaire')


@admin_bp.route('/partenaires/<int:pid>/supprimer', methods=['POST'])
@login_required
@admin_required
def partner_delete(pid):
    p = Partner.query.get_or_404(pid)
    db.session.delete(p)
    db.session.commit()
    flash('🗑 Partenaire supprimé.', 'info')
    return redirect(url_for('admin.partners_list'))


# ════════════════════════════════════════════════════════════════
# MESSAGES DE CONTACT
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/messages')
@login_required
@admin_required
def messages_list():
    page   = request.args.get('page', 1, type=int)
    unread = request.args.get('unread', False, type=bool)

    query = ContactMessage.query.order_by(ContactMessage.created_at.desc())
    if unread:
        query = query.filter_by(is_read=False)

    pagination = query.paginate(page=page, per_page=20, error_out=False)
    return render_template(
        'admin/messages.html',
        messages   = pagination.items,
        pagination = pagination,
        page_title = 'Messages de contact',
    )


@admin_bp.route('/messages/<int:msg_id>')
@login_required
@admin_required
def message_view(msg_id):
    msg = ContactMessage.query.get_or_404(msg_id)
    msg.mark_read()
    return render_template('admin/message_detail.html', msg=msg, page_title='Message')


@admin_bp.route('/messages/<int:msg_id>/supprimer', methods=['POST'])
@login_required
@admin_required
def message_delete(msg_id):
    msg = ContactMessage.query.get_or_404(msg_id)
    db.session.delete(msg)
    db.session.commit()
    flash('🗑 Message supprimé.', 'info')
    return redirect(url_for('admin.messages_list'))


# ════════════════════════════════════════════════════════════════
# NEWSLETTER
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/newsletter')
@login_required
@admin_required
def newsletter_list():
    page  = request.args.get('page', 1, type=int)
    subs  = NewsletterSubscriber.query\
                                .filter_by(is_active=True)\
                                .order_by(NewsletterSubscriber.created_at.desc())\
                                .paginate(page=page, per_page=50, error_out=False)
    count = NewsletterSubscriber.query.filter_by(is_active=True).count()
    return render_template(
        'admin/newsletter.html',
        subscribers = subs.items,
        pagination  = subs,
        count       = count,
        page_title  = 'Newsletter',
    )


@admin_bp.route('/newsletter/exporter')
@login_required
@admin_required
def newsletter_export():
    """Export CSV des abonnés actifs."""
    import csv, io
    from flask import Response

    subs = NewsletterSubscriber.query.filter_by(is_active=True).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Email', 'Nom', 'Date inscription'])
    for s in subs:
        writer.writerow([s.email, s.name or '', s.created_at.strftime('%Y-%m-%d')])

    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=newsletter_acritee.csv'}
    )


# ════════════════════════════════════════════════════════════════
# API ADMIN — Endpoints JSON pour l'interface dynamique
# ════════════════════════════════════════════════════════════════
@admin_bp.route('/api/stats')
@login_required
@admin_required
def api_stats():
    """Retourne les statistiques du dashboard en JSON."""
    return jsonify({
        'articles':     Article.query.count(),
        'publications': Publication.query.count(),
        'pubs_pending': Publication.query.filter(
                            Publication.status.in_(['submitted', 'in_review'])
                        ).count(),
        'messages':     ContactMessage.query.filter_by(is_read=False).count(),
        'subscribers':  NewsletterSubscriber.query.filter_by(is_active=True).count(),
    })


@admin_bp.route('/api/toggle-featured/<string:model>/<int:item_id>', methods=['POST'])
@login_required
@admin_required
def toggle_featured(model, item_id):
    """Toggle rapide 'is_featured' depuis le tableau de bord."""
    model_map = {
        'article':  Article,
        'project':  Project,
        'event':    Event,
        'training': Training,
        'partner':  Partner,
    }
    ModelClass = model_map.get(model)
    if not ModelClass:
        return jsonify({'error': 'Modèle inconnu'}), 400

    item = ModelClass.query.get_or_404(item_id)
    item.is_featured = not item.is_featured
    db.session.commit()
    return jsonify({'is_featured': item.is_featured})


# ════════════════════════════════════════════════════════════════
# UTILITAIRES PRIVÉS
# ════════════════════════════════════════════════════════════════
def _clean_field(field_name: str) -> str:
    """Récupère et nettoie un champ du formulaire."""
    import re
    value = request.form.get(field_name, '').strip()
    value = re.sub(r'<script[^>]*>.*?</script>', '', value, flags=re.DOTALL | re.IGNORECASE)
    return value


def _parse_date(date_str: str):
    """Parse une date ISO (YYYY-MM-DD) ou retourne None."""
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        return None


def _handle_image_upload(field_name: str) -> str | None:
    """Gère l'upload d'une image depuis un formulaire admin."""
    file_obj = request.files.get(field_name)
    if not file_obj or not file_obj.filename:
        return None
    allowed = current_app.config.get('ALLOWED_IMAGE_EXTENSIONS', {'png','jpg','jpeg','gif','webp','svg'})
    result  = _secure_upload(file_obj, allowed=allowed)
    if result['error']:
        flash(f'⚠️ Image : {result["error"]}', 'danger')
        return None
    return result['filename']


def _handle_pdf_upload(field_name: str) -> str | None:
    """Gère l'upload d'un PDF depuis un formulaire admin."""
    file_obj = request.files.get(field_name)
    if not file_obj or not file_obj.filename:
        return None
    result = _secure_upload(file_obj, allowed={'pdf'})
    if result['error']:
        flash(f'⚠️ PDF : {result["error"]}', 'danger')
        return None
    return result['filename']


def _delete_file(filename: str):
    """Supprime un fichier uploadé du serveur."""
    if not filename:
        return
    try:
        path = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
        if os.path.isfile(path):
            os.remove(path)
    except Exception as e:
        current_app.logger.warning(f'Impossible de supprimer {filename} : {e}')


def _extract_article_form() -> tuple:
    """
    Extrait et valide les champs du formulaire article.
    Retourne (data_dict, image_filename) ou (None, None) si invalide.
    """
    title   = _clean_field('title')
    content = request.form.get('content', '').strip()

    if not title:
        flash('Le titre est obligatoire.', 'danger')
        return None, None
    if not content:
        flash('Le contenu est obligatoire.', 'danger')
        return None, None

    image_name = _handle_image_upload('image')

    tags_raw = _clean_field('tags')
    tags     = [t.strip() for t in tags_raw.split(',') if t.strip()] if tags_raw else []

    data = {
        'title':      title,
        'excerpt':    _clean_field('excerpt'),
        'content':    content,
        'category':   _clean_field('category') or 'Actualité',
        'author':     _clean_field('author'),
        'meta_title': _clean_field('meta_title'),
        'meta_desc':  _clean_field('meta_desc'),
        'is_featured': bool(request.form.get('is_featured')),
        'tags':       tags,
        'action':     request.form.get('action', 'save'),  # 'save' | 'publish' | 'unpublish'
    }
    return data, image_name
