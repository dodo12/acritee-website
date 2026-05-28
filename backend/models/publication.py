"""
ACRITEE — Modèle Publication Scientifique
==========================================
Gère : soumission d'articles, workflow de validation,
       DOI interne, export BibTeX, statistiques de téléchargement.

Workflow complet :
  soumis → en_revision → accepté → publié
                       → rejeté
"""

import re
import uuid
from datetime import datetime
from backend.app import db


# ── Table de liaison : Publication ↔ Tags ────────────────────
publication_tags = db.Table(
    'publication_tags',
    db.Column('publication_id', db.Integer, db.ForeignKey('publications.id'), primary_key=True),
    db.Column('tag_id',         db.Integer, db.ForeignKey('tags.id'),         primary_key=True)
)


class Publication(db.Model):
    """
    Articles scientifiques soumis, validés et publiés par ACRITEE.
    Couvre : articles complets, communications orales, posters,
             actes de conférence, rapports techniques.
    """

    __tablename__ = 'publications'

    # ─────────────────────────────────────────────────────────
    # IDENTIFIANTS
    # ─────────────────────────────────────────────────────────
    id         = db.Column(db.Integer,    primary_key=True)

    # Identifiant unique interne (type DOI simplifié)
    # Format : ACRITEE-YYYY-XXXX  ex: ACRITEE-2025-0042
    doi        = db.Column(db.String(40), unique=True, nullable=True, index=True)

    # ─────────────────────────────────────────────────────────
    # INFORMATIONS BIBLIOGRAPHIQUES
    # ─────────────────────────────────────────────────────────
    title      = db.Column(db.String(500), nullable=False)
    slug       = db.Column(db.String(520), unique=True, nullable=False, index=True)

    # Auteurs (texte libre : "Jean Mbarga, Paul Nkomo, Dr Astrid Fono")
    authors    = db.Column(db.String(500), nullable=False)

    # Institution(s) des auteurs
    institution = db.Column(db.String(300), nullable=True)

    # Résumé scientifique
    abstract   = db.Column(db.Text, nullable=False)

    # Mots-clés (texte libre séparé par virgules, + relation tags)
    keywords   = db.Column(db.String(300), nullable=True)

    # Année de publication / soumission
    year       = db.Column(db.Integer, default=lambda: datetime.utcnow().year)

    # ─────────────────────────────────────────────────────────
    # TYPE & DOMAINE
    # ─────────────────────────────────────────────────────────
    pub_type   = db.Column(
        db.String(40),
        nullable=False,
        default='article',
        index=True
    )
    # Types : 'article' | 'conference' | 'poster' | 'rapport' | 'these'

    domain     = db.Column(
        db.String(80),
        nullable=True,
        index=True
    )
    # Domaines : 'Énergie solaire' | 'Éolien' | 'Biomasse' |
    #            'Environnement' | 'IA & Énergie' | 'Eau' | 'Autre'

    # ─────────────────────────────────────────────────────────
    # LIEN ÉVÉNEMENT (conférence / colloque)
    # ─────────────────────────────────────────────────────────
    event_id   = db.Column(db.Integer, db.ForeignKey('events.id'), nullable=True)
    event      = db.relationship('Event', backref='publications', lazy='joined')

    # ─────────────────────────────────────────────────────────
    # FICHIER PDF
    # ─────────────────────────────────────────────────────────
    pdf_file   = db.Column(db.String(255), nullable=True)   # Nom du fichier
    pdf_size   = db.Column(db.Integer,     nullable=True)   # Taille en octets

    # ─────────────────────────────────────────────────────────
    # WORKFLOW DE VALIDATION
    # ─────────────────────────────────────────────────────────
    status     = db.Column(
        db.String(20),
        nullable=False,
        default='submitted',
        index=True
    )
    # Statuts :
    #   'submitted'   → soumis par l'auteur, en attente
    #   'in_review'   → en cours de relecture
    #   'accepted'    → accepté, en attente de publication
    #   'published'   → publié et visible publiquement
    #   'rejected'    → rejeté avec commentaires

    # Commentaires du reviewer / comité scientifique
    review_comment = db.Column(db.Text, nullable=True)

    # Reviewer assigné (admin/reviewer)
    reviewer_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewer       = db.relationship('User', foreign_keys=[reviewer_id],
                                     backref='reviews_assigned')

    # ─────────────────────────────────────────────────────────
    # SOUMETTEUR (peut être externe, pas forcément un User)
    # ─────────────────────────────────────────────────────────
    submitter_name  = db.Column(db.String(120), nullable=True)
    submitter_email = db.Column(db.String(180), nullable=True)
    submitter_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    submitter       = db.relationship('User', foreign_keys=[submitter_id],
                                      backref='submissions')

    # ─────────────────────────────────────────────────────────
    # STATISTIQUES
    # ─────────────────────────────────────────────────────────
    views      = db.Column(db.Integer, default=0)
    downloads  = db.Column(db.Integer, default=0)

    # ─────────────────────────────────────────────────────────
    # DATES
    # ─────────────────────────────────────────────────────────
    created_at   = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at   = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)
    accepted_at  = db.Column(db.DateTime, nullable=True)
    published_at = db.Column(db.DateTime, nullable=True)

    # ─────────────────────────────────────────────────────────
    # RELATIONS TAGS
    # ─────────────────────────────────────────────────────────
    tags = db.relationship(
        'Tag',
        secondary=publication_tags,
        backref=db.backref('publications', lazy='dynamic'),
        lazy='subquery'
    )

    # ─────────────────────────────────────────────────────────
    def __repr__(self):
        return f'<Publication [{self.status}] {self.title[:60]}>'

    # ══════════════════════════════════════════════════════════
    # MÉTHODES DE GÉNÉRATION
    # ══════════════════════════════════════════════════════════

    @staticmethod
    def _slugify(text: str) -> str:
        """Génère un slug URL-safe depuis un texte."""
        text = text.lower().strip()
        for src, dst in [('àáâã','a'),('èéêë','e'),('ìíîï','i'),
                          ('òóôõ','o'),('ùúûü','u'),('ç','c')]:
            for c in src:
                text = text.replace(c, dst)
        text = re.sub(r'[^a-z0-9\s-]', '', text)
        text = re.sub(r'[\s_]+', '-', text).strip('-')
        return re.sub(r'-+', '-', text)

    @classmethod
    def make_slug(cls, title: str) -> str:
        """Slug unique garanti."""
        base  = cls._slugify(title)[:200]
        slug  = base
        count = 1
        while cls.query.filter_by(slug=slug).first():
            slug = f'{base}-{count}'
            count += 1
        return slug

    def generate_doi(self) -> str:
        """
        Génère un identifiant interne unique.
        Format : ACRITEE-2025-0042
        """
        year     = datetime.utcnow().year
        sequence = str(self.id).zfill(4)
        doi      = f'ACRITEE-{year}-{sequence}'
        self.doi = doi
        db.session.commit()
        return doi

    # ══════════════════════════════════════════════════════════
    # WORKFLOW DE VALIDATION
    # ══════════════════════════════════════════════════════════

    def start_review(self, reviewer_id: int = None):
        """Passe la publication en phase de relecture."""
        self.status      = 'in_review'
        self.reviewer_id = reviewer_id
        self.updated_at  = datetime.utcnow()
        db.session.commit()

    def accept(self, comment: str = None):
        """
        Accepte la publication.
        Elle reste non-visible jusqu'à publication explicite.
        """
        self.status         = 'accepted'
        self.accepted_at    = datetime.utcnow()
        self.review_comment = comment
        db.session.commit()

    def publish(self):
        """
        Publie la publication (visible publiquement).
        Génère le DOI si absent.
        """
        self.status       = 'published'
        self.published_at = datetime.utcnow()
        if not self.doi:
            self.generate_doi()
        db.session.commit()

    def reject(self, comment: str = None):
        """Rejette la publication avec commentaires."""
        self.status         = 'rejected'
        self.review_comment = comment
        self.updated_at     = datetime.utcnow()
        db.session.commit()

    # ══════════════════════════════════════════════════════════
    # STATISTIQUES
    # ══════════════════════════════════════════════════════════

    def increment_views(self):
        """Incrémente le compteur de consultations."""
        self.views = (self.views or 0) + 1
        db.session.commit()

    def increment_downloads(self):
        """Incrémente le compteur de téléchargements PDF."""
        self.downloads = (self.downloads or 0) + 1
        db.session.commit()

    # ══════════════════════════════════════════════════════════
    # EXPORT BIBTEX
    # ══════════════════════════════════════════════════════════

    def to_bibtex(self) -> str:
        """
        Génère l'entrée BibTeX de la publication.
        Exemple :
          @article{Mbarga2025,
            title  = {Optimisation des systèmes PV hybrides},
            author = {Mbarga, Jean and Nkomo, Paul},
            year   = {2025},
            ...
          }
        """
        # Clé BibTeX : PremierAuteur + Année
        first_author = self.authors.split(',')[0].strip().split()[-1]  # Nom de famille
        key = f'{first_author}{self.year}'

        # Type BibTeX selon pub_type
        bib_types = {
            'article':    '@article',
            'conference': '@inproceedings',
            'poster':     '@misc',
            'rapport':    '@techreport',
            'these':      '@phdthesis',
        }
        bib_type = bib_types.get(self.pub_type, '@misc')

        # Construction des champs
        fields = {
            'title':        self.title,
            'author':       self.authors.replace(', ', ' and '),
            'year':         str(self.year),
            'institution':  self.institution or 'ACRITEE',
            'abstract':     (self.abstract or '')[:300],
            'keywords':     self.keywords or '',
            'url':          f'https://acritee.org/publications/{self.slug}',
        }
        if self.doi:
            fields['note'] = f'DOI: {self.doi}'
        if self.event:
            fields['booktitle'] = self.event.title

        lines = [f'{bib_type}{{{key},']
        for field, value in fields.items():
            if value:
                # Échappe les accolades dans les valeurs
                value = value.replace('{', r'\{').replace('}', r'\}')
                lines.append(f'  {field} = {{{value}}},')
        lines.append('}')
        return '\n'.join(lines)

    # ══════════════════════════════════════════════════════════
    # CITATION APA
    # ══════════════════════════════════════════════════════════

    def to_apa(self) -> str:
        """
        Génère la citation au format APA 7.
        Ex: Mbarga, J., & Nkomo, P. (2025). Titre. ACRITEE.
        """
        authors_list = [a.strip() for a in self.authors.split(',')]
        if len(authors_list) > 6:
            authors_apa = ', '.join(authors_list[:6]) + ', ... ' + authors_list[-1]
        elif len(authors_list) > 1:
            authors_apa = ', '.join(authors_list[:-1]) + ', & ' + authors_list[-1]
        else:
            authors_apa = authors_list[0]

        citation = f'{authors_apa} ({self.year}). {self.title}.'
        if self.event:
            citation += f' In {self.event.title}.'
        citation += f' ACRITEE.'
        if self.doi:
            citation += f' {self.doi}'
        return citation

    # ══════════════════════════════════════════════════════════
    # PROPRIÉTÉS
    # ══════════════════════════════════════════════════════════

    @property
    def is_published(self) -> bool:
        return self.status == 'published'

    @property
    def status_label(self) -> str:
        """Libellé français du statut."""
        labels = {
            'submitted':  'En attente',
            'in_review':  'En révision',
            'accepted':   'Accepté',
            'published':  'Publié',
            'rejected':   'Rejeté',
        }
        return labels.get(self.status, self.status)

    @property
    def status_color(self) -> str:
        """Couleur badge selon statut."""
        colors = {
            'submitted':  'gold',
            'in_review':  'blue',
            'accepted':   'green',
            'published':  'green',
            'rejected':   'red',
        }
        return colors.get(self.status, 'gray')

    @property
    def type_label(self) -> str:
        """Libellé du type de publication."""
        labels = {
            'article':    'Article',
            'conference': 'Communication',
            'poster':     'Poster',
            'rapport':    'Rapport',
            'these':      'Thèse',
        }
        return labels.get(self.pub_type, self.pub_type.capitalize())

    @property
    def pdf_size_readable(self) -> str:
        """Taille du PDF en format lisible (Ko / Mo)."""
        if not self.pdf_size:
            return ''
        if self.pdf_size < 1024 * 1024:
            return f'{self.pdf_size // 1024} Ko'
        return f'{self.pdf_size / (1024 * 1024):.1f} Mo'

    @property
    def tags_list(self) -> list:
        return [t.name for t in self.tags]

    @property
    def keywords_list(self) -> list:
        """Retourne les mots-clés sous forme de liste."""
        if not self.keywords:
            return []
        return [k.strip() for k in self.keywords.split(',') if k.strip()]

    # ══════════════════════════════════════════════════════════
    # SÉRIALISATION API
    # ══════════════════════════════════════════════════════════

    def to_dict(self, full: bool = False) -> dict:
        data = {
            'id':           self.id,
            'doi':          self.doi,
            'title':        self.title,
            'slug':         self.slug,
            'authors':      self.authors,
            'institution':  self.institution,
            'year':         self.year,
            'pub_type':     self.pub_type,
            'type_label':   self.type_label,
            'domain':       self.domain,
            'status':       self.status,
            'status_label': self.status_label,
            'keywords':     self.keywords_list,
            'tags':         self.tags_list,
            'views':        self.views,
            'downloads':    self.downloads,
            'has_pdf':      bool(self.pdf_file),
            'pdf_size':     self.pdf_size_readable,
            'event':        self.event.title if self.event else None,
            'created_at':   self.created_at.isoformat(),
            'published_at': self.published_at.isoformat() if self.published_at else None,
        }
        if full:
            data['abstract']        = self.abstract
            data['review_comment']  = self.review_comment
            data['bibtex']          = self.to_bibtex()
            data['citation_apa']    = self.to_apa()
            data['submitter_email'] = self.submitter_email
        return data

    # ══════════════════════════════════════════════════════════
    # REQUÊTES COURANTES
    # ══════════════════════════════════════════════════════════

    @classmethod
    def get_published(cls):
        """Publications visibles publiquement, les plus récentes d'abord."""
        return cls.query.filter_by(status='published')\
                        .order_by(cls.published_at.desc())

    @classmethod
    def get_pending(cls):
        """Soumissions en attente de validation (dashboard admin)."""
        return cls.query.filter(
            cls.status.in_(['submitted', 'in_review'])
        ).order_by(cls.submitted_at.asc())

    @classmethod
    def get_by_domain(cls, domain: str):
        """Filtre par domaine scientifique."""
        return cls.query.filter_by(status='published', domain=domain)\
                        .order_by(cls.published_at.desc())

    @classmethod
    def get_by_event(cls, event_id: int):
        """Toutes les publications liées à un événement."""
        return cls.query.filter_by(status='published', event_id=event_id)\
                        .order_by(cls.title)

    @classmethod
    def search(cls, query: str):
        """Recherche dans titre, auteurs, résumé et mots-clés."""
        term = f'%{query}%'
        return cls.query.filter(
            cls.status == 'published',
            db.or_(
                cls.title.ilike(term),
                cls.authors.ilike(term),
                cls.abstract.ilike(term),
                cls.keywords.ilike(term),
                cls.domain.ilike(term),
            )
        ).order_by(cls.published_at.desc())

    @classmethod
    def get_most_downloaded(cls, limit: int = 5):
        """Top publications par nombre de téléchargements."""
        return cls.query.filter_by(status='published')\
                        .order_by(cls.downloads.desc())\
                        .limit(limit).all()

    @classmethod
    def get_stats(cls) -> dict:
        """Statistiques globales pour le dashboard admin."""
        return {
            'total':      cls.query.count(),
            'submitted':  cls.query.filter_by(status='submitted').count(),
            'in_review':  cls.query.filter_by(status='in_review').count(),
            'accepted':   cls.query.filter_by(status='accepted').count(),
            'published':  cls.query.filter_by(status='published').count(),
            'rejected':   cls.query.filter_by(status='rejected').count(),
            'total_downloads': db.session.query(
                db.func.sum(cls.downloads)
            ).scalar() or 0,
        }
