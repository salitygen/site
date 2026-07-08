/* ТехСервис — интерактив */

(function () {
  'use strict';

  /* ---- Mobile menu ---- */
  const burger = document.getElementById('burger');
  const mobileNav = document.getElementById('mobileNav');

  if (burger && mobileNav) {
    burger.addEventListener('click', () => {
      const open = mobileNav.classList.toggle('open');
      document.body.classList.toggle('nav-open', open);
      burger.setAttribute('aria-expanded', open);
    });

    mobileNav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => {
        mobileNav.classList.remove('open');
        document.body.classList.remove('nav-open');
        burger.setAttribute('aria-expanded', 'false');
      });
    });
  }

  /* ---- Modal helpers ---- */
  function openModal(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.add('open');
    document.body.style.overflow = 'hidden';
  }

  function closeModal(el) {
    el.classList.remove('open');
    document.body.style.overflow = '';
  }

  document.querySelectorAll('[data-modal]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      openModal(btn.getAttribute('data-modal'));
    });
  });

  document.querySelectorAll('.modal-overlay').forEach((overlay) => {
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) closeModal(overlay);
    });
    const closeBtn = overlay.querySelector('.modal-close');
    if (closeBtn) {
      closeBtn.addEventListener('click', () => closeModal(overlay));
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal-overlay.open').forEach(closeModal);
    }
  });

  /* ---- Toast ---- */
  function showToast(message) {
    let toast = document.getElementById('toast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'toast';
      toast.className = 'toast';
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 3200);
  }

  /* ---- Ajax-style form submit ---- */
  function handleFormSubmit(form, successMsg) {
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const btn = form.querySelector('[type="submit"]');
      const original = btn ? btn.textContent : '';
      if (btn) {
        btn.disabled = true;
        btn.textContent = 'Отправка…';
      }

      setTimeout(() => {
        form.reset();
        if (btn) {
          btn.disabled = false;
          btn.textContent = original;
        }
        const overlay = form.closest('.modal-overlay');
        if (overlay) closeModal(overlay);
        showToast(successMsg || 'Заявка отправлена! Мы свяжемся с вами.');
      }, 700);
    });
  }

  document.querySelectorAll('form[data-ajax]').forEach((form) => {
    handleFormSubmit(form, form.getAttribute('data-success'));
  });

  /* ---- FAQ accordion ---- */
  document.querySelectorAll('.faq-question').forEach((btn) => {
    btn.addEventListener('click', () => {
      const item = btn.closest('.faq-item');
      const wasOpen = item.classList.contains('open');
      const list = item.closest('.faq-list');
      if (list) {
        list.querySelectorAll('.faq-item.open').forEach((el) => el.classList.remove('open'));
      }
      if (!wasOpen) item.classList.add('open');
    });
  });

  /* ---- Quiz ---- */
  const quiz = document.getElementById('quiz');
  if (quiz) {
    const panels = quiz.querySelectorAll('.quiz-panel');
    const indicators = quiz.querySelectorAll('.quiz-step-indicator');
    const state = {
      device: '',
      brand: '',
      problem: '',
      urgency: '',
    };
    let current = 0;

    function showStep(index) {
      current = index;
      panels.forEach((p, i) => p.classList.toggle('active', i === index));
      indicators.forEach((ind, i) => {
        ind.classList.toggle('active', i === index);
        ind.classList.toggle('done', i < index);
      });
    }

    quiz.querySelectorAll('.quiz-option').forEach((opt) => {
      opt.addEventListener('click', () => {
        const group = opt.closest('.quiz-options');
        const field = group.getAttribute('data-field');
        group.querySelectorAll('.quiz-option').forEach((o) => o.classList.remove('selected'));
        opt.classList.add('selected');
        state[field] = opt.getAttribute('data-value');
      });
    });

    quiz.querySelectorAll('[data-quiz-next]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const panel = panels[current];
        const options = panel.querySelector('.quiz-options');
        if (options) {
          const selected = options.querySelector('.quiz-option.selected');
          if (!selected) {
            showToast('Пожалуйста, выберите вариант');
            return;
          }
        }
        if (current < panels.length - 1) showStep(current + 1);
      });
    });

    quiz.querySelectorAll('[data-quiz-prev]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (current > 0) showStep(current - 1);
      });
    });

    const quizForm = quiz.querySelector('#quizForm');
    if (quizForm) {
      quizForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const name = quizForm.querySelector('[name="name"]').value.trim();
        const phone = quizForm.querySelector('[name="phone"]').value.trim();
        if (!name || !phone) {
          showToast('Укажите имя и телефон');
          return;
        }
        const btn = quizForm.querySelector('[type="submit"]');
        btn.disabled = true;
        btn.textContent = 'Отправка…';

        setTimeout(() => {
          btn.disabled = false;
          btn.textContent = 'Отправить заявку';
          quizForm.reset();
          quiz.querySelectorAll('.quiz-option.selected').forEach((o) => o.classList.remove('selected'));
          Object.keys(state).forEach((k) => (state[k] = ''));
          showStep(0);
          showToast('Заявка принята! Мастер свяжется с вами.');
        }, 800);
      });
    }

    showStep(0);
  }

  /* ---- Phone mask (simple) ---- */
  document.querySelectorAll('input[type="tel"]').forEach((input) => {
    input.addEventListener('input', () => {
      let v = input.value.replace(/\D/g, '');
      if (v.startsWith('8')) v = '7' + v.slice(1);
      if (!v.startsWith('7') && v.length > 0) v = '7' + v;
      let formatted = '';
      if (v.length > 0) formatted = '+' + v[0];
      if (v.length > 1) formatted += ' (' + v.slice(1, 4);
      if (v.length >= 4) formatted += ') ' + v.slice(4, 7);
      if (v.length >= 7) formatted += '-' + v.slice(7, 9);
      if (v.length >= 9) formatted += '-' + v.slice(9, 11);
      input.value = formatted;
    });
  });
})();
