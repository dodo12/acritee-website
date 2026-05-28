"""
ACRITEE — Modèles : Projet, Événement, Partenaire, Formation
=============================================================
Fichier groupé contenant les 4 modèles secondaires.
Chaque classe est indépendante et documentée.
"""

import re
from datetime import datetime
from backend.app import db


# ════════════════════════════════════════════════════════════════
# UTILITAIRE COMMUN — Slugify
# ════════════════════════════════════════════════════════════════
def _slugify(text: str) -> str:
    """Transforme un texte en slug URL-safe (partagé par tous les modèles)."""
    text = text.lower().strip()
    for src, dst in [('àáâãä','a'),('èéêë','e'),('ìíîï','i'),
                     ('òóôõö','o'),('ùúûü','u'),('ç','c'),('ñ','n')]:
        for c in src:
            text = text.replace(c, dst)
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text).strip('-')
    return re.sub(r'-+', '-', text)


# ════════════════════════════════════════════════════════════════
# MODÈLE : PROJET DE RECHERCHE
# ════════════════════════════════════════════════════════════════
class Project(db.Model):
    """
    Projets de recherche & innovation d'ACRITEE.
    Ex : systèmes photovoltaïques, cartographie éolienne, biomasse…
    """

    __tablename__ = 'projects'

    # ── Identifiants ─────────────────────────────────────────
    id           = db.Column(db.Integer,     primary_key=True)
    title        = db.Column(db.String(255), nullable=False)
    slug         = db.Column(db.String(280), unique=True, nullable=False, index=True)

    # ── Contenu ──────────────────────────────────────────────
    excerpt      = db.Column(db.String(300), nullable=True)   # Résumé court (carte)
    description  = db.Column(db.Text,        nullable=False)  # Description complète (HTML)
    objectives   = db.Column(db.Text,        nullable=True)   # Objectifs (HTML)
    results      = db.Column(db.Text,        nullable=True)   # Résultats obtenus (HTML)

    # ── Catégorisation ────────────────────────────────────────
    domain       = db.Column(db.String(80),  nullable=True)
    # Domaines : 'Énergie solaire' | 'Éolien' | 'Biomasse' |
    #            'Efficacité énergétique' | 'Environnement' | 'Eau' | 'IA'

    tags_raw     = db.Column(db.String(300), nullable=True)   # Tags séparés par virgules
    icon         = db.Column(db.String(10),  nullable=True, default='🔬')  # Emoji icône

    # ── Médias ────────────────────────────────────────────────
    image        = db.Column(db.String(255), nullable=True)
    image_alt    = db.Column(db.String(255), nullable=True)
    gallery      = db.Column(db.Text,        nullable=True)   # JSON : liste de noms de fichiers

    # ── Statut & visibilité ───────────────────────────────────
    status       = db.Column(
        db.String(20), nullable=False, default='active', index=True
    )
    # Statuts : 'active' | 'completed' | 'paused' | 'draft'

    is_published = db.Column(db.Boolean, default=True)
    is_featured  = db.Column(db.Boolean, default=False)  # Affiché sur l'accueil

    # ── Équipe & financement ──────────────────────────────────
    team_members   = db.Column(db.String(500), nullable=True)  # Noms séparés par virgules
    funding_source = db.Column(db.String(200), nullable=True)  # Source de financement
    budget         = db.Column(db.String(100), nullable=True)  # Budget indicatif

    # ── Durée ─────────────────────────────────────────────────
    start_date   = db.Column(db.Date,    nullable=True)
    end_date     = db.Column(db.Date,    nullable=True)

    # ── Dates système ─────────────────────────────────────────
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at   = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # ── Représentation ────────────────────────────────────────
    def __repr__(self):
        return f'<Project [{self.status}] {self.title[:50]}>'

    # ── Propriétés ────────────────────────────────────────────
    @property
    def tags_list(self) -> list:
        if not self.tags_raw:
            return []
        return [t.strip() for t in self.tags_raw.split(',') if t.strip()]

    @property
    def team_list(self) -> list:
        if not self.team_members:
            return []
        return [m.strip() for m in self.team_members.split(',') if m.strip()]

    @property
    def is_active(self) -> bool:
        return self.status == 'active'

    @property
    def duration_label(self) -> str:
        """Retourne la durée lisible du projet."""
        if self.start_date and self.end_date:
            return f'{self.start_date.strftime("%b %Y")} → {self.end_date.strftime("%b %Y")}'
        elif self.start_date:
            return f'Depuis {self.start_date.strftime("%b %Y")}'
        return ''

    @property
    def status_label(self) -> str:
        labels = {
            'active':    'En cours',
            'completed': 'Terminé',
            'paused':    'En pause',
            'draft':     'Brouillon',
        }
        return labels.get(self.status, self.status)

    # ── Slug auto ─────────────────────────────────────────────
    @classmethod
    def make_slug(cls, title: str) -> str:
        base = _slugify(title)[:200]
        slug, count = base, 1
        while cls.query.filter_by(slug=slug).first():
            slug = f'{base}-{count}'
            count += 1
        return slug

    # ── Requêtes ──────────────────────────────────────────────
    @classmethod
    def get_published(cls):
        return cls.query.filter_by(is_published=True)\
                        .order_by(cls.is_featured.desc(), cls.created_at.desc())

    @classmethod
    def get_featured(cls, limit: int = 3):
        return cls.query.filter_by(is_published=True, is_featured=True)\
                        .order_by(cls.created_at.desc()).limit(limit).all()

    @classmethod
    def get_by_domain(cls, domain: str):
        return cls.query.filter_by(is_published=True, domain=domain)\
                        .order_by(cls.created_at.desc())

    # ── Sérialisation ─────────────────────────────────────────
    def to_dict(self, full: bool = False) -> dict:
        data = {
            'id':           self.id,
            'title':        self.title,
            'slug':         self.slug,
            'excerpt':      self.excerpt,
            'domain':       self.domain,
            'tags':         self.tags_list,
            'icon':         self.icon,
            'image':        self.image,
            'status':       self.status,
            'status_label': self.status_label,
            'is_featured':  self.is_featured,
            'start_date':   self.start_date.isoformat() if self.start_date else None,
            'end_date':     self.end_date.isoformat()   if self.end_date   else None,
            'created_at':   self.created_at.isoformat(),
        }
        if full:
            data.update({
                'description':    self.description,
                'objectives':     self.objectives,
                'results':        self.results,
                'team_members':   self.team_list,
                'funding_source': self.funding_source,
                'budget':         self.budget,
            })
        return data


# ════════════════════════════════════════════════════════════════
# MODÈLE : ÉVÉNEMENT
# ════════════════════════════════════════════════════════════════
class Event(db.Model):
    """
    Événements organisés ou soutenus par ACRITEE.
    Types : séminaires, colloques, ateliers, formations ponctuelles.
    """

    __tablename__ = 'events'

    # ── Identifiants ─────────────────────────────────────────
    id          = db.Column(db.Integer,     primary_key=True)
    title       = db.Column(db.String(255), nullable=False)
    slug        = db.Column(db.String(280), unique=True, nullable=False, index=True)

    # ── Contenu ──────────────────────────────────────────────
    excerpt     = db.Column(db.String(300), nullable=True)
    description = db.Column(db.Text,        nullable=False)
    program     = db.Column(db.Text,        nullable=True)   # Programme détaillé (HTML)

    # ── Type & thème ─────────────────────────────────────────
    event_type  = db.Column(
        db.String(40), nullable=False, default='seminaire', index=True
    )
    # Types : 'colloque' | 'seminaire' | 'atelier' | 'conference' | 'webinaire'

    domain      = db.Column(db.String(80), nullable=True)    # Thème scientifique

    # ── Lieu & date ──────────────────────────────────────────
    location    = db.Column(db.String(200), nullable=True)   # Ville, salle
    address     = db.Column(db.String(300), nullable=True)   # Adresse complète
    is_online   = db.Column(db.Boolean,    default=False)    # Événement en ligne
    online_link = db.Column(db.String(300), nullable=True)   # Lien Zoom/Meet

    date        = db.Column(db.Date,        nullable=False, index=True)
    end_date    = db.Column(db.Date,        nullable=True)   # Pour les événements multi-jours
    time        = db.Column(db.String(20),  nullable=True, default='09h00')
    end_time    = db.Column(db.String(20),  nullable=True)

    # ── Médias ────────────────────────────────────────────────
    image       = db.Column(db.String(255), nullable=True)
    image_alt   = db.Column(db.String(255), nullable=True)
    flyer       = db.Column(db.String(255), nullable=True)   # PDF flyer téléchargeable

    # ── Inscription ───────────────────────────────────────────
    registration_open  = db.Column(db.Boolean,    default=True)
    registration_url   = db.Column(db.String(300), nullable=True)
    registration_deadline = db.Column(db.Date,    nullable=True)
    max_participants   = db.Column(db.Integer,     nullable=True)
    current_registered = db.Column(db.Integer,     default=0)

    # ── Frais ─────────────────────────────────────────────────
    is_free     = db.Column(db.Boolean,    default=True)
    price       = db.Column(db.String(50), nullable=True)    # "15 000 FCFA"

    # ── Statut ────────────────────────────────────────────────
    is_published = db.Column(db.Boolean, default=True, index=True)
    is_featured  = db.Column(db.Boolean, default=False)

    # ── Dates système ─────────────────────────────────────────
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at  = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # ── Représentation ────────────────────────────────────────
    def __repr__(self):
        return f'<Event [{self.date}] {self.title[:50]}>'

    # ── Propriétés ────────────────────────────────────────────
    @property
    def is_past(self) -> bool:
        """L'événement est-il passé ?"""
        return self.date < datetime.utcnow().date()

    @property
    def is_upcoming(self) -> bool:
        return self.date >= datetime.utcnow().date()

    @property
    def is_full(self) -> bool:
        """Jauge de participants atteinte ?"""
        if not self.max_participants:
            return False
        return self.current_registered >= self.max_participants

    @property
    def spots_left(self) -> int | None:
        if not self.max_participants:
            return None
        return max(0, self.max_participants - (self.current_registered or 0))

    @property
    def type_label(self) -> str:
        labels = {
            'colloque':   'Colloque',
            'seminaire':  'Séminaire',
            'atelier':    'Atelier',
            'conference': 'Conférence',
            'webinaire':  'Webinaire',
        }
        return labels.get(self.event_type, self.event_type.capitalize())

    @property
    def location_display(self) -> str:
        if self.is_online:
            return '🌐 En ligne'
        return self.location or ''

    # ── Slug auto ─────────────────────────────────────────────
    @classmethod
    def make_slug(cls, title: str) -> str:
        base = _slugify(title)[:200]
        slug, count = base, 1
        while cls.query.filter_by(slug=slug).first():
            slug = f'{base}-{count}'
            count += 1
        return slug

    # ── Requêtes ──────────────────────────────────────────────
    @classmethod
    def get_upcoming(cls, limit: int = 5):
        """Prochains événements publiés."""
        return cls.query.filter(
            cls.is_published == True,
            cls.date >= datetime.utcnow().date()
        ).order_by(cls.date.asc()).limit(limit).all()

    @classmethod
    def get_past(cls):
        """Événements passés (archives)."""
        return cls.query.filter(
            cls.is_published == True,
            cls.date < datetime.utcnow().date()
        ).order_by(cls.date.desc())

    @classmethod
    def get_by_type(cls, event_type: str):
        return cls.query.filter_by(
            is_published=True, event_type=event_type
        ).order_by(cls.date.asc())

    # ── Sérialisation ─────────────────────────────────────────
    def to_dict(self, full: bool = False) -> dict:
        data = {
            'id':           self.id,
            'title':        self.title,
            'slug':         self.slug,
            'excerpt':      self.excerpt,
            'event_type':   self.event_type,
            'type_label':   self.type_label,
            'domain':       self.domain,
            'location':     self.location_display,
            'is_online':    self.is_online,
            'date':         self.date.isoformat(),
            'time':         self.time,
            'image':        self.image,
            'is_free':      self.is_free,
            'price':        self.price,
            'is_past':      self.is_past,
            'is_upcoming':  self.is_upcoming,
            'is_full':      self.is_full,
            'spots_left':   self.spots_left,
            'registration_open': self.registration_open,
        }
        if full:
            data.update({
                'description':   self.description,
                'program':       self.program,
                'address':       self.address,
                'online_link':   self.online_link,
                'end_date':      self.end_date.isoformat() if self.end_date else None,
                'end_time':      self.end_time,
                'flyer':         self.flyer,
                'registration_url':      self.registration_url,
                'registration_deadline': self.registration_deadline.isoformat()
                                         if self.registration_deadline else None,
                'max_participants':     self.max_participants,
                'current_registered':   self.current_registered,
            })
        return data


# ════════════════════════════════════════════════════════════════
# MODÈLE : PARTENAIRE
# ════════════════════════════════════════════════════════════════
class Partner(db.Model):
    """
    Partenaires institutionnels, académiques et privés d'ACRITEE.
    Affichés sur la page Partenaires et le bandeau d'accueil.
    """

    __tablename__ = 'partners'

    # ── Identifiants ─────────────────────────────────────────
    id          = db.Column(db.Integer,     primary_key=True)
    name        = db.Column(db.String(200), nullable=False)

    # ── Informations ─────────────────────────────────────────
    description = db.Column(db.Text,        nullable=True)
    category    = db.Column(
        db.String(60), nullable=False, default='académique'
    )
    # Catégories : 'académique' | 'institutionnel' | 'entreprise' | 'ong' | 'international'

    country     = db.Column(db.String(80),  nullable=True, default='Cameroun')
    website     = db.Column(db.String(300), nullable=True)

    # ── Médias ────────────────────────────────────────────────
    logo        = db.Column(db.String(255), nullable=True)   # Nom du fichier logo

    # ── Visibilité ────────────────────────────────────────────
    is_active   = db.Column(db.Boolean, default=True, index=True)
    is_featured = db.Column(db.Boolean, default=False)  # Affiché en priorité
    order       = db.Column(db.Integer, default=0)       # Ordre d'affichage

    # ── Dates ─────────────────────────────────────────────────
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    # ── Représentation ────────────────────────────────────────
    def __repr__(self):
        return f'<Partner {self.name} [{self.category}]>'

    @property
    def category_label(self) -> str:
        labels = {
            'académique':      'Académique',
            'institutionnel':  'Institutionnel',
            'entreprise':      'Entreprise',
            'ong':             'ONG / Société civile',
            'international':   'Organisation internationale',
        }
        return labels.get(self.category, self.category.capitalize())

    # ── Requêtes ──────────────────────────────────────────────
    @classmethod
    def get_active(cls):
        """Partenaires actifs, par ordre d'affichage."""
        return cls.query.filter_by(is_active=True)\
                        .order_by(cls.is_featured.desc(), cls.order.asc(), cls.name.asc())

    @classmethod
    def get_by_category(cls, category: str):
        return cls.query.filter_by(is_active=True, category=category)\
                        .order_by(cls.order.asc())

    # ── Sérialisation ─────────────────────────────────────────
    def to_dict(self) -> dict:
        return {
            'id':          self.id,
            'name':        self.name,
            'description': self.description,
            'category':    self.category,
            'category_label': self.category_label,
            'country':     self.country,
            'website':     self.website,
            'logo':        self.logo,
            'is_featured': self.is_featured,
        }


# ════════════════════════════════════════════════════════════════
# MODÈLE : FORMATION
# ════════════════════════════════════════════════════════════════
class Training(db.Model):
    """
    Formations proposées par ACRITEE.
    Certifiantes ou non, en présentiel ou en ligne.
    """

    __tablename__ = 'trainings'

    # ── Identifiants ─────────────────────────────────────────
    id          = db.Column(db.Integer,     primary_key=True)
    title       = db.Column(db.String(255), nullable=False)
    slug        = db.Column(db.String(280), unique=True, nullable=False, index=True)

    # ── Contenu ──────────────────────────────────────────────
    excerpt     = db.Column(db.String(300), nullable=True)
    description = db.Column(db.Text,        nullable=False)  # Programme complet (HTML)
    objectives  = db.Column(db.Text,        nullable=True)   # Objectifs pédagogiques
    prerequisites = db.Column(db.Text,      nullable=True)   # Prérequis

    # ── Catégorisation ────────────────────────────────────────
    category    = db.Column(
        db.String(60), nullable=False, default='technique', index=True
    )
    # Catégories : 'technique' | 'management' | 'recherche' | 'entrepreneuriat'

    level       = db.Column(
        db.String(30), nullable=False, default='intermediaire'
    )
    # Niveaux : 'debutant' | 'intermediaire' | 'avance' | 'expert'

    domain      = db.Column(db.String(80), nullable=True)

    # ── Format ────────────────────────────────────────────────
    format      = db.Column(
        db.String(30), nullable=False, default='presentiel'
    )
    # Formats : 'presentiel' | 'enligne' | 'hybride'

    duration    = db.Column(db.String(60), nullable=True)    # "3 jours", "40 heures"
    language    = db.Column(db.String(20), nullable=True, default='Français')

    # ── Tarification ─────────────────────────────────────────
    is_free     = db.Column(db.Boolean,    default=False)
    price       = db.Column(db.String(80), nullable=True)    # "50 000 FCFA"
    is_certified = db.Column(db.Boolean,   default=False)    # Délivre un certificat

    # ── Médias ────────────────────────────────────────────────
    image       = db.Column(db.String(255), nullable=True)
    image_alt   = db.Column(db.String(255), nullable=True)
    brochure    = db.Column(db.String(255), nullable=True)   # PDF brochure

    # ── Inscription ───────────────────────────────────────────
    registration_url  = db.Column(db.String(300), nullable=True)
    next_session      = db.Column(db.Date,         nullable=True)
    max_participants  = db.Column(db.Integer,       nullable=True)

    # ── Formateur ─────────────────────────────────────────────
    trainer_name  = db.Column(db.String(150), nullable=True)
    trainer_bio   = db.Column(db.Text,        nullable=True)

    # ── Visibilité ────────────────────────────────────────────
    is_published  = db.Column(db.Boolean, default=True, index=True)
    is_featured   = db.Column(db.Boolean, default=False)

    # ── Statistiques ─────────────────────────────────────────
    views         = db.Column(db.Integer, default=0)
    registrations = db.Column(db.Integer, default=0)  # Nb d'inscriptions reçues

    # ── Dates système ─────────────────────────────────────────
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at    = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # ── Représentation ────────────────────────────────────────
    def __repr__(self):
        return f'<Training [{self.category}] {self.title[:50]}>'

    # ── Propriétés ────────────────────────────────────────────
    @property
    def level_label(self) -> str:
        labels = {
            'debutant':      '🟢 Débutant',
            'intermediaire': '🟡 Intermédiaire',
            'avance':        '🟠 Avancé',
            'expert':        '🔴 Expert',
        }
        return labels.get(self.level, self.level.capitalize())

    @property
    def format_label(self) -> str:
        labels = {
            'presentiel': '🏫 Présentiel',
            'enligne':    '💻 En ligne',
            'hybride':    '🔀 Hybride',
        }
        return labels.get(self.format, self.format.capitalize())

    @property
    def category_label(self) -> str:
        labels = {
            'technique':        'Technique',
            'management':       'Management',
            'recherche':        'Recherche',
            'entrepreneuriat':  'Entrepreneuriat',
        }
        return labels.get(self.category, self.category.capitalize())

    @property
    def next_session_display(self) -> str:
        if not self.next_session:
            return 'Date à confirmer'
        return self.next_session.strftime('%d %B %Y')

    def increment_views(self):
        self.views = (self.views or 0) + 1
        db.session.commit()

    def record_registration(self):
        self.registrations = (self.registrations or 0) + 1
        db.session.commit()

    # ── Slug auto ─────────────────────────────────────────────
    @classmethod
    def make_slug(cls, title: str) -> str:
        base = _slugify(title)[:200]
        slug, count = base, 1
        while cls.query.filter_by(slug=slug).first():
            slug = f'{base}-{count}'
            count += 1
        return slug

    # ── Requêtes ──────────────────────────────────────────────
    @classmethod
    def get_published(cls):
        return cls.query.filter_by(is_published=True)\
                        .order_by(cls.is_featured.desc(), cls.created_at.desc())

    @classmethod
    def get_featured(cls, limit: int = 3):
        return cls.query.filter_by(is_published=True, is_featured=True)\
                        .order_by(cls.created_at.desc()).limit(limit).all()

    @classmethod
    def get_by_category(cls, category: str):
        return cls.query.filter_by(is_published=True, category=category)\
                        .order_by(cls.created_at.desc())

    @classmethod
    def search(cls, query: str):
        term = f'%{query}%'
        return cls.query.filter(
            cls.is_published == True,
            db.or_(
                cls.title.ilike(term),
                cls.excerpt.ilike(term),
                cls.domain.ilike(term),
                cls.trainer_name.ilike(term),
            )
        ).order_by(cls.created_at.desc())

    # ── Sérialisation ─────────────────────────────────────────
    def to_dict(self, full: bool = False) -> dict:
        data = {
            'id':            self.id,
            'title':         self.title,
            'slug':          self.slug,
            'excerpt':       self.excerpt,
            'category':      self.category,
            'category_label': self.category_label,
            'level':         self.level,
            'level_label':   self.level_label,
            'format':        self.format,
            'format_label':  self.format_label,
            'domain':        self.domain,
            'duration':      self.duration,
            'language':      self.language,
            'is_free':       self.is_free,
            'price':         self.price,
            'is_certified':  self.is_certified,
            'image':         self.image,
            'is_featured':   self.is_featured,
            'next_session':  self.next_session_display,
            'trainer_name':  self.trainer_name,
            'views':         self.views,
            'registrations': self.registrations,
        }
        if full:
            data.update({
                'description':    self.description,
                'objectives':     self.objectives,
                'prerequisites':  self.prerequisites,
                'trainer_bio':    self.trainer_bio,
                'brochure':       self.brochure,
                'registration_url': self.registration_url,
                'max_participants': self.max_participants,
            })
        return data


# ════════════════════════════════════════════════════════════════
# MODÈLE : SOUMISSION DE CONTACT / NEWSLETTER
# ════════════════════════════════════════════════════════════════
class ContactMessage(db.Model):
    """Messages reçus via le formulaire de contact."""

    __tablename__ = 'contact_messages'

    id         = db.Column(db.Integer,     primary_key=True)
    name       = db.Column(db.String(120), nullable=False)
    email      = db.Column(db.String(180), nullable=False)
    subject    = db.Column(db.String(200), nullable=True)
    message    = db.Column(db.Text,        nullable=False)
    is_read    = db.Column(db.Boolean,     default=False, index=True)
    created_at = db.Column(db.DateTime,    default=datetime.utcnow)

    # Protection anti-spam : IP source (hashée)
    ip_hash    = db.Column(db.String(64),  nullable=True)

    def __repr__(self):
        return f'<ContactMessage from={self.email} read={self.is_read}>'

    def mark_read(self):
        self.is_read = True
        db.session.commit()

    def to_dict(self) -> dict:
        return {
            'id':         self.id,
            'name':       self.name,
            'email':      self.email,
            'subject':    self.subject,
            'message':    self.message,
            'is_read':    self.is_read,
            'created_at': self.created_at.isoformat(),
        }


class NewsletterSubscriber(db.Model):
    """Abonnés à la newsletter ACRITEE."""

    __tablename__ = 'newsletter_subscribers'

    id         = db.Column(db.Integer,     primary_key=True)
    email      = db.Column(db.String(180), unique=True, nullable=False, index=True)
    name       = db.Column(db.String(120), nullable=True)
    is_active  = db.Column(db.Boolean,     default=True)
    created_at = db.Column(db.DateTime,    default=datetime.utcnow)
    token      = db.Column(db.String(64),  nullable=True)  # Token de désabonnement

    def __repr__(self):
        return f'<NewsletterSubscriber {self.email}>'

    @classmethod
    def subscribe(cls, email: str, name: str = None):
        """Abonne un email (idempotent : réactive si déjà existant)."""
        import secrets
        existing = cls.query.filter_by(email=email.lower().strip()).first()
        if existing:
            existing.is_active = True
            db.session.commit()
            return existing, False  # (objet, created)
        sub = cls(
            email=email.lower().strip(),
            name=name,
            token=secrets.token_urlsafe(32)
        )
        db.session.add(sub)
        db.session.commit()
        return sub, True
