/**
 * ACRITEE — main.js
 * Script principal : navigation, animations, AOS-like, compteurs
 * Léger, sans dépendances externes (optimisé faible connexion)
 */

'use strict';

/* ══════════════════════════════════════════════════════════════
   1. NAVIGATION — Sticky scroll + burger menu
   ══════════════════════════════════════════════════════════ */
(function initNavigation() {
  const navbar = document.getElementById('navbar');
  const burger = document.getElementById('nav-burger');
  const navLinks = document.getElementById('nav-links');

  // Effet sticky au scroll
  if (navbar) {
    window.addEventListener('scroll', () => {
      navbar.classList.toggle('scrolled', window.scrollY > 20);
    }, { passive: true });
  }

  // Burger menu mobile
  if (burger && navLinks) {
    burger.addEventListener('click', () => {
      const open = navLinks.classList.toggle('open');
      burger.setAttribute('aria-expanded', String(open));
      burger.setAttribute('aria-label', open ? 'Fermer le menu' : 'Ouvrir le menu');
      // Animation des barres du burger
      const spans = burger.querySelectorAll('span');
      if (open) {
        spans[0].style.transform = 'rotate(45deg) translate(5px, 5px)';
        spans[1].style.opacity = '0';
        spans[2].style.transform = 'rotate(-45deg) translate(5px, -5px)';
      } else {
        spans.forEach(s => { s.style.transform = ''; s.style.opacity = ''; });
      }
    });

    // Fermer au clic en dehors
    document.addEventListener('click', (e) => {
      if (!navbar.contains(e.target) && navLinks.classList.contains('open')) {
        navLinks.classList.remove('open');
        burger.setAttribute('aria-expanded', 'false');
        burger.querySelectorAll('span').forEach(s => { s.style.transform = ''; s.style.opacity = ''; });
      }
    });
  }

  // Dropdowns mobile : toggle au clic sur le label
  document.querySelectorAll('.dropdown-toggle').forEach(toggle => {
    toggle.addEventListener('click', () => {
      const parent = toggle.closest('.nav-dropdown');
      if (parent) parent.classList.toggle('open');
    });
  });
})();


/* ══════════════════════════════════════════════════════════════
   2. AOS — Animation On Scroll (léger, CSS-only via classe)
   ══════════════════════════════════════════════════════════ */
(function initAOS() {
  const elements = document.querySelectorAll('[data-aos]');
  if (!elements.length) return;

  // Utilise IntersectionObserver pour de meilleures perf
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          // Respect du délai éventuel
          const delay = parseInt(entry.target.getAttribute('data-aos-delay') || '0', 10);
          setTimeout(() => {
            entry.target.classList.add('aos-animate');
          }, delay);
          observer.unobserve(entry.target); // une seule fois
        }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });

    elements.forEach(el => observer.observe(el));
  } else {
    // Fallback : tout afficher immédiatement si IO non supporté
    elements.forEach(el => el.classList.add('aos-animate'));
  }
})();


/* ══════════════════════════════════════════════════════════════
   3. COMPTEURS ANIMÉS — Section hero stats
   ══════════════════════════════════════════════════════════ */
(function initCounters() {
  const counters = document.querySelectorAll('[data-count]');
  if (!counters.length) return;

  function animateCounter(el) {
    const target = parseInt(el.getAttribute('data-count'), 10);
    if (isNaN(target)) return;
    const duration = 1800;
    const step = 16; // ~60fps
    const increment = target / (duration / step);
    let current = 0;

    const timer = setInterval(() => {
      current += increment;
      if (current >= target) {
        el.textContent = target + (el.dataset.suffix || '+');
        clearInterval(timer);
      } else {
        el.textContent = Math.floor(current) + (el.dataset.suffix || '+');
      }
    }, step);
  }

  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          animateCounter(entry.target);
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.5 });
    counters.forEach(el => observer.observe(el));
  } else {
    counters.forEach(animateCounter);
  }
})();


/* ══════════════════════════════════════════════════════════════
   4. RECHERCHE DYNAMIQUE — Filtre en temps réel
   ══════════════════════════════════════════════════════════ */
(function initSearch() {
  const searchInput = document.getElementById('search-input');
  const searchTarget = document.getElementById('search-target');
  if (!searchInput || !searchTarget) return;

  const items = Array.from(searchTarget.querySelectorAll('[data-search]'));

  searchInput.addEventListener('input', debounce(() => {
    const query = searchInput.value.toLowerCase().trim();
    items.forEach(item => {
      const text = item.getAttribute('data-search').toLowerCase();
      const match = !query || text.includes(query);
      item.style.display = match ? '' : 'none';
      item.style.opacity = match ? '1' : '0';
    });
  }, 250));
})();


/* ══════════════════════════════════════════════════════════════
   5. FILTRES — Boutons de filtrage par catégorie
   ══════════════════════════════════════════════════════════ */
(function initFilters() {
  const filterBtns = document.querySelectorAll('.filter-btn[data-filter]');
  if (!filterBtns.length) return;

  filterBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      const filter = btn.getAttribute('data-filter');
      const container = btn.closest('section') || document;
      const items = container.querySelectorAll('[data-category]');

      // Mise à jour des boutons actifs
      filterBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');

      // Filtrage des éléments
      items.forEach(item => {
        const category = item.getAttribute('data-category');
        const show = filter === 'all' || category === filter;
        item.style.display = show ? '' : 'none';
        if (show) {
          setTimeout(() => { item.style.opacity = '1'; item.style.transform = ''; }, 10);
        }
      });
    });
  });
})();


/* ══════════════════════════════════════════════════════════════
   6. FORMULAIRES — Validation & soumission AJAX
   ══════════════════════════════════════════════════════════ */
(function initForms() {
  // Formulaire de contact
  const contactForm = document.getElementById('contact-form');
  if (contactForm) {
    contactForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!validateForm(contactForm)) return;

      const btn = contactForm.querySelector('[type="submit"]');
      const origText = btn.innerHTML;
      btn.innerHTML = '<span class="spinner"></span> Envoi…';
      btn.disabled = true;

      try {
        const formData = new FormData(contactForm);
        const resp = await fetch(contactForm.action, {
          method: 'POST',
          body: formData,
          headers: { 'X-Requested-With': 'XMLHttpRequest' }
        });
        const data = await resp.json();

        showAlert(contactForm, data.success ? 'success' : 'error',
          data.message || (data.success ? '✅ Message envoyé !' : '❌ Une erreur est survenue.'));

        if (data.success) contactForm.reset();
      } catch (err) {
        showAlert(contactForm, 'error', '❌ Erreur réseau. Veuillez réessayer.');
      } finally {
        btn.innerHTML = origText;
        btn.disabled = false;
      }
    });
  }

  // Newsletter (footer)
  const newsletterForm = document.getElementById('footer-newsletter');
  if (newsletterForm) {
    newsletterForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const emailInput = newsletterForm.querySelector('[name="email"]');
      if (!emailInput.value) return;

      try {
        const formData = new FormData(newsletterForm);
        const resp = await fetch(newsletterForm.action, {
          method: 'POST',
          body: formData,
          headers: { 'X-Requested-With': 'XMLHttpRequest' }
        });
        const data = await resp.json();
        alert(data.message || '✅ Inscription réussie !');
        if (data.success) newsletterForm.reset();
      } catch {
        alert('❌ Erreur. Veuillez réessayer.');
      }
    });
  }
})();

/**
 * Validation simple côté client (complétée côté serveur)
 * @param {HTMLFormElement} form
 * @returns {boolean}
 */
function validateForm(form) {
  let valid = true;
  form.querySelectorAll('[required]').forEach(field => {
    const error = field.parentElement.querySelector('.field-error');
    if (!field.value.trim()) {
      field.style.borderColor = '#e53e3e';
      if (error) error.textContent = 'Ce champ est obligatoire.';
      valid = false;
    } else {
      field.style.borderColor = '';
      if (error) error.textContent = '';
    }
  });
  // Validation email
  form.querySelectorAll('[type="email"]').forEach(field => {
    const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (field.value && !re.test(field.value)) {
      field.style.borderColor = '#e53e3e';
      valid = false;
    }
  });
  return valid;
}

/**
 * Affiche une alerte dans le formulaire
 */
function showAlert(form, type, message) {
  let alert = form.querySelector('.form-alert');
  if (!alert) {
    alert = document.createElement('div');
    alert.className = 'form-alert';
    form.prepend(alert);
  }
  alert.className = `alert alert-${type} form-alert`;
  alert.textContent = message;
  alert.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  setTimeout(() => { if (alert.parentElement) alert.remove(); }, 6000);
}


/* ══════════════════════════════════════════════════════════════
   7. UTILITAIRES
   ══════════════════════════════════════════════════════════ */

/** Debounce : limite la fréquence d'appel d'une fonction */
function debounce(fn, delay) {
  let timer;
  return function(...args) {
    clearTimeout(timer);
    timer = setTimeout(() => fn.apply(this, args), delay);
  };
}

/** Copie un texte dans le presse-papier */
function copyToClipboard(text) {
  navigator.clipboard.writeText(text)
    .then(() => alert('✅ Copié dans le presse-papier !'))
    .catch(() => {
      // Fallback pour anciens navigateurs
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    });
}

/** Formate une date ISO en français */
function formatDate(isoStr, options = {}) {
  const opts = { day: 'numeric', month: 'long', year: 'numeric', ...options };
  return new Date(isoStr).toLocaleDateString('fr-FR', opts);
}


/* ══════════════════════════════════════════════════════════════
   8. PWA — Service Worker Registration
   ══════════════════════════════════════════════════════════ */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/static/sw.js')
      .catch(() => {}); // Silencieux si non disponible
  });
}


/* ══════════════════════════════════════════════════════════════
   9. ACCESSIBILITÉ — Skip link et focus visible
   ══════════════════════════════════════════════════════════ */
(function initA11y() {
  // Ajoute un "skip to content" si absent
  if (!document.querySelector('.skip-link')) {
    const skip = document.createElement('a');
    skip.href = '#main-content';
    skip.className = 'skip-link';
    skip.textContent = 'Aller au contenu principal';
    skip.style.cssText = `
      position:fixed;top:-40px;left:0;background:var(--green-500);
      color:#fff;padding:8px 16px;z-index:9999;font-size:14px;
      transition:top 0.2s;border-radius:0 0 8px 0;
    `;
    skip.addEventListener('focus', () => { skip.style.top = '0'; });
    skip.addEventListener('blur',  () => { skip.style.top = '-40px'; });
    document.body.prepend(skip);
  }
})();


/* ══════════════════════════════════════════════════════════════
   10. PARTAGE & CITATION — Pages publications
   ══════════════════════════════════════════════════════════ */
window.sharePage = function(platform) {
  const url = encodeURIComponent(window.location.href);
  const title = encodeURIComponent(document.title);
  const urls = {
    twitter:  `https://twitter.com/intent/tweet?url=${url}&text=${title}`,
    facebook: `https://www.facebook.com/sharer/sharer.php?u=${url}`,
    linkedin: `https://www.linkedin.com/sharing/share-offsite/?url=${url}`,
    whatsapp: `https://wa.me/?text=${title}%20${url}`,
    copy:     null
  };
  if (platform === 'copy') {
    copyToClipboard(window.location.href);
  } else if (urls[platform]) {
    window.open(urls[platform], '_blank', 'width=600,height=400,noopener');
  }
};

/**
 * Génère une citation au format texte
 * @param {string} title
 * @param {string} authors
 * @param {number} year
 * @param {string} organization
 */
window.generateCitation = function(title, authors, year, organization = 'ACRITEE') {
  const url = window.location.href;
  const apa = `${authors} (${year}). ${title}. ${organization}. Récupéré de ${url}`;
  copyToClipboard(apa);
};

// Expose copyToClipboard globalement
window.copyToClipboard = copyToClipboard;
window.formatDate = formatDate;
