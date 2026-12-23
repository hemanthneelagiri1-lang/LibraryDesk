/**
 * LibraryDesk — Unified UI Animations, Modals, Count-Ups & Micro-Interactions
 */
(function () {
  const prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 1. Subtle KPI count-up for elements marked .count-up (matches Home & Overview easing)
  function animateCountUps() {
    if (prefersReduced) return;
    document.querySelectorAll(".count-up").forEach(function (el) {
      const raw = (el.textContent || "").trim();
      if (!/^\d+$/.test(raw)) return;
      const target = parseInt(raw, 10);
      if (isNaN(target) || target <= 0) return;

      const duration = 450;
      const startTime = performance.now();
      function step(now) {
        const progress = Math.min(1, (now - startTime) / duration);
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = String(Math.round(target * eased));
        if (progress < 1) {
          requestAnimationFrame(step);
        } else {
          el.textContent = String(target);
        }
      }
      requestAnimationFrame(step);
    });
  }

  // 2. Smooth animated progress fill bars (.ld-progress-fill[data-progress])
  function initProgressBars() {
    const bars = document.querySelectorAll(".ld-progress-fill[data-progress]");
    if (!bars.length) return;
    bars.forEach(function (bar) {
      const pct = Math.max(0, Math.min(100, parseFloat(bar.dataset.progress || "0")));
      if (prefersReduced) {
        bar.style.width = pct + "%";
      } else {
        bar.style.width = "0%";
        requestAnimationFrame(function () {
          requestAnimationFrame(function () {
            bar.style.width = pct + "%";
          });
        });
      }
    });
  }

  // 3. Toast notification helper
  window.showLibraryToast = function (message, tone) {
    let stack = document.getElementById("ldToastStack");
    if (!stack) {
      stack = document.createElement("div");
      stack.id = "ldToastStack";
      stack.className = "toast-stack";
      document.body.appendChild(stack);
    }
    const toast = document.createElement("div");
    toast.className = "toast-item";
    if (tone === "danger") toast.style.borderLeftColor = "#B42318";
    toast.textContent = message;
    stack.appendChild(toast);
    setTimeout(function () {
      toast.style.opacity = "0";
      toast.style.transition = "opacity 0.3s ease";
      setTimeout(function () { toast.remove(); }, 300);
    }, 3500);
  };

  // 4. Scroll-triggered reveal observer for .reveal-on-scroll sections
  function initScrollReveal() {
    const els = document.querySelectorAll(".reveal-on-scroll");
    if (!els.length) return;
    if (prefersReduced || !("IntersectionObserver" in window)) {
      els.forEach(function (el) { el.classList.add("is-visible"); });
      return;
    }
    const io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.06, rootMargin: "0px 0px -20px 0px" }
    );
    els.forEach(function (el) { io.observe(el); });
  }

  // 5. Accessible Vista Blue / Blue Oxford Confirmation Modal for [data-confirm]
  function initConfirmModal() {
    const modal = document.getElementById("ldConfirmModal");
    const msgEl = document.getElementById("ldConfirmMessage");
    const cancelBtn = document.getElementById("ldConfirmCancelBtn");
    const proceedBtn = document.getElementById("ldConfirmProceedBtn");
    let pendingTrigger = null;

    function closeModal() {
      if (!modal) return;
      modal.classList.remove("is-open");
      modal.setAttribute("aria-hidden", "true");
      pendingTrigger = null;
    }

    function openModal(message, triggerEl) {
      if (!modal || !msgEl) return false;
      pendingTrigger = triggerEl;
      msgEl.textContent = message;
      modal.classList.add("is-open");
      modal.setAttribute("aria-hidden", "false");
      if (cancelBtn) cancelBtn.focus();
      return true;
    }

    if (cancelBtn) cancelBtn.addEventListener("click", closeModal);
    if (modal) {
      modal.addEventListener("click", function (e) {
        if (e.target === modal) closeModal();
      });
    }
    if (proceedBtn) {
      proceedBtn.addEventListener("click", function () {
        const el = pendingTrigger;
        closeModal();
        if (!el) return;
        el.dataset.confirmBypass = "1";
        if (el.tagName === "A" && el.href) {
          window.location.href = el.href;
        } else if (el.form) {
          if (typeof el.form.requestSubmit === "function") {
            el.form.requestSubmit(el);
          } else {
            el.form.submit();
          }
        } else {
          el.click();
        }
      });
    }

    document.addEventListener("click", function (e) {
      const target = e.target.closest("[data-confirm]");
      if (!target) return;
      if (target.dataset.confirmBypass === "1") {
        delete target.dataset.confirmBypass;
        return;
      }
      const msg = target.getAttribute("data-confirm");
      if (!msg) return;
      e.preventDefault();
      e.stopPropagation();
      if (!openModal(msg, target)) {
        if (window.confirm(msg)) {
          target.dataset.confirmBypass = "1";
          target.click();
        }
      }
    });

    return closeModal;
  }

  // 6. Initialize on DOM ready + Escape handler + Submit Loading Feedback
  document.addEventListener("DOMContentLoaded", function () {
    animateCountUps();
    initProgressBars();
    initScrollReveal();
    const closeConfirmModal = initConfirmModal();

    document.querySelectorAll('form[method="POST"], form[method="post"]').forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (e.defaultPrevented) return;
        const btn = form.querySelector('button[type="submit"]');
        if (btn && !btn.disabled && !btn.dataset.loadingApplied) {
          btn.dataset.loadingApplied = "1";
          const spinner = document.createElement("span");
          spinner.className = "btn-spinner";
          spinner.setAttribute("aria-hidden", "true");
          btn.prepend(spinner);
          btn.style.opacity = "0.88";
        }
      });
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (typeof closeConfirmModal === "function") closeConfirmModal();
        const dd = document.getElementById("notifDropdown");
        if (dd) dd.classList.remove("is-open");
        const sb = document.getElementById("appSidebar");
        if (sb) sb.classList.remove("open");
        const sbb = document.getElementById("sidebarBackdrop");
        if (sbb) sbb.classList.remove("is-open");
      }
    });
  });
})();
