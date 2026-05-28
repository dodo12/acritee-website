"""
ACRITEE — Modèle Article (Blog & Actualités)
=============================================
Gère : articles de blog, actualités, slugs uniques,
       catégories, statuts (brouillon/publié), SEO.
"""

import re
from datetime import datetime
from backend.app import db


# ── Table de liaison : Article ↔ Tags ────────────────────────
article_tags = db.Table(
    'article_tags',
    db.Column('article_id', db.Integer, db.ForeignKey('articles.id'), primary_key=True),
    db.Column('tag_id',     db.Integer, db.ForeignKey('tags.id'),     primary_key=True)
)


class Tag(db.Model):
    """Tags / mots-clés partagés entre articles et publications."""

    __tablename__ = 'tags'

    id   = db.Column(db.Integer,    primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    slug = db.Column(db.String(60), unique=True, nullable=False)

    def __repr__(self):
        return f'<Tag {self.name}>'

    @staticmethod
    def slugify(text: str) -> str:
        """Génère un slug propre depuis un texte."""
        text = text.lower().strip()
        text = re.sub(r'[àáâãäå]', 'a', text)
        text = re.sub(r'[èéêë]',   'e', text)
        text = re.sub(r'[ìíîï]',   'i', text)
        text = re.sub(r'[òóôõö]',  'o', text)
        text = re.sub(r'[ùúûü]',   'u', text)
        text = re.sub(r'[ç]',      'c', text)
        text = re.sub(r'[^a-z0-9\s-]', '', text)
        text = re.sub(r'[\s_]+', '-', text)
        text = re.sub(r'-+', '-', text)
        return text.strip('-')

    @classmethod
    def get_or_create(cls, name: str):
        """Retourne le tag existant ou en crée un nouveau."""
        slug = cls.slugify(name)
        tag  = cls.query.filter_by(slug=slug).first()
        if not tag:
            tag = cls(name=name.strip(), slug=slug)
            db.session.add(tag)
        return tag


class Article(db.Model):
    """
    Articles de blog / actualités ACRITEE.
    Supporte : brouillons, publication planifiée, SEO, compteur de vues.
    """

    __tablename__ = 'articles'

    # ── Colonnes principales ──────────────────────────────────
    id          = db.Column(db.Integer,     primary_key=True)
    title       = db.Column(db.String(255), nullable=False)
    slug        = db.Column(db.String(280), unique=True, nullable=False, index=True)
    excerpt     = db.Column(db.Text,        nullable=True)   # Résumé court
    content     = db.Column(db.Text,        nullable=False)  # HTML (WYSIWYG)

    # ── Catégorisation ────────────────────────────────────────
    category    = db.Column(
        db.String(60),
        nullable=False,
        default='Actualité'
    )
    # Catégories possibles :
    # 'Actualité' | 'Recherche' | 'Formation' | 'Événement' | 'Partenariat'

    # ── Médias ────────────────────────────────────────────────
    image       = db.Column(db.String(255), nullable=True)   # Nom du fichier image
    image_alt   = db.Column(db.String(255), nullable=True)   # Texte alternatif (accessibilité)

    # ── Statut ────────────────────────────────────────────────
    status      = db.Column(
        db.String(20),
        nullable=False,
        default='draft',
        index=True
    )
    # Statuts : 'draft' | 'published' | 'archived'
    is_featured = db.Column(db.Boolean, default=False)       # Article mis en avant

    # ── Auteur ────────────────────────────────────────────────
    author_id   = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    author      = db.Column(db.String(120), nullable=True)   # Nom affiché (libre)

    # ── SEO ───────────────────────────────────────────────────
    meta_title  = db.Column(db.String(70),  nullable=True)
    meta_desc   = db.Column(db.String(160), nullable=True)

    # ── Statistiques ──────────────────────────────────────────
    views       = db.Column(db.Integer, default=0)

    # ── Dates ─────────────────────────────────────────────────
    created_at  = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at  = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    published_at = db.Column(db.DateTime, nullable=True)

    # ── Relations ─────────────────────────────────────────────
    tags = db.relationship(
        'Tag',
        secondary=article_tags,
        backref=db.backref('articles', lazy='dynamic'),
        lazy='subquery'
    )

    # ── Représentation ────────────────────────────────────────
    def __repr__(self):
        return f'<Article [{self.status}] {self.title[:50]}>'

    # ── Génération automatique du slug ───────────────────────
    @staticmethod
    def make_slug(title: str) -> str:
        """Transforme un titre en slug URL-safe."""
        slug = Tag.slugify(title)
        # Garantit l'unicité en ajoutant un suffixe si nécessaire
        base  = slug
        count = 1
        while Article.query.filter_by(slug=slug).first():
            slug = f'{base}-{count}'
            count += 1
        return slug

    # ── Publication ───────────────────────────────────────────
    def publish(self):
        """Publie l'article et enregistre la date."""
        self.status       = 'published'
        self.published_at = datetime.utcnow()
        db.session.commit()

    def unpublish(self):
        """Repasse l'article en brouillon."""
        self.status = 'draft'
        db.session.commit()

    def archive(self):
        """Archive l'article (non visible publiquement)."""
        self.status = 'archived'
        db.session.commit()

    # ── Incrément des vues ────────────────────────────────────
    def increment_views(self):
        """Incrémente le compteur de vues (appelé à chaque lecture)."""
        self.views = (self.views or 0) + 1
        db.session.commit()

    # ── Propriétés calculées ──────────────────────────────────
    @property
    def is_published(self) -> bool:
        return self.status == 'published'

    @property
    def reading_time(self) -> int:
        """Estime le temps de lecture en minutes (250 mots/min)."""
        if not self.content:
            return 1
        word_count = len(re.sub(r'<[^>]+>', '', self.content).split())
        return max(1, round(word_count / 250))

    @property
    def tags_list(self) -> list:
        """Retourne les noms des tags sous forme de liste."""
        return [t.name for t in self.tags]

    @property
    def effective_meta_title(self) -> str:
        return self.meta_title or self.title

    @property
    def effective_meta_desc(self) -> str:
        if self.meta_desc:
            return self.meta_desc
        if self.excerpt:
            return self.excerpt[:160]
        # Génère depuis le contenu brut (sans HTML)
        plain = re.sub(r'<[^>]+>', '', self.content or '')
        return plain[:160]

    # ── Sérialisation (API REST) ──────────────────────────────
    def to_dict(self, full: bool = False) -> dict:
        """
        Sérialise l'article en dictionnaire JSON.
        full=True : inclut le contenu complet.
        """
        data = {
            'id':          self.id,
            'title':       self.title,
            'slug':        self.slug,
            'excerpt':     self.excerpt,
            'category':    self.category,
            'image':       self.image,
            'status':      self.status,
            'is_featured': self.is_featured,
            'author':      self.author,
            'views':       self.views,
            'reading_time': self.reading_time,
            'tags':        self.tags_list,
            'created_at':  self.created_at.isoformat(),
            'published_at': self.published_at.isoformat() if self.published_at else None,
        }
        if full:
            data['content']   = self.content
            data['meta_title'] = self.effective_meta_title
            data['meta_desc']  = self.effective_meta_desc
        return data

    # ── Requêtes courantes ────────────────────────────────────
    @classmethod
    def get_published(cls):
        """Retourne les articles publiés, du plus récent au plus ancien."""
        return cls.query.filter_by(status='published')\
                        .order_by(cls.published_at.desc())

    @classmethod
    def get_featured(cls):
        """Retourne l'article mis en avant (le plus récent)."""
        return cls.query.filter_by(status='published', is_featured=True)\
                        .order_by(cls.published_at.desc())\
                        .first()

    @classmethod
    def get_by_category(cls, category: str):
        """Filtre les articles publiés par catégorie."""
        return cls.query.filter_by(status='published', category=category)\
                        .order_by(cls.published_at.desc())

    @classmethod
    def search(cls, query: str):
        """
        Recherche full-text simple dans titre, résumé et contenu.
        Protection SQL injection assurée par SQLAlchemy (paramètres liés).
        """
        term = f'%{query}%'
        return cls.query.filter(
            cls.status == 'published',
            db.or_(
                cls.title.ilike(term),
                cls.excerpt.ilike(term),
                cls.content.ilike(term),
                cls.author.ilike(term)
            )
        ).order_by(cls.published_at.desc())
