/**
 * LibraryDesk — Lightweight UI Interactions & Count-Up Animations
 */
(function () {
  const prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 1. Subtle KPI count-up for elements marked .count-up
  function animateCountUps() {
    if (prefersReduced) return;
    document.querySelectorAll(".count-up").forEach(function (el) {
      const raw = (el.textContent || "").trim();
      if (!/^\d+$/.test(raw)) return;
      const target = parseInt(raw, 10);
      if (isNaN(target) || target <= 0) return;

      const duration = 420;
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

  // 2. Toast helper available globally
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

  // 3. Scroll-triggered reveal observer for .reveal-on-scroll sections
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
      { threshold: 0.08, rootMargin: "0px 0px -30px 0px" }
    );
    els.forEach(function (el) { io.observe(el); });
  }

  // 4. Loading indicator on POST form submit + Escape closes dropdowns/sidebar
  document.addEventListener("DOMContentLoaded", function () {
    animateCountUps();
    initScrollReveal();

    document.addEventListener("click", function (e) {
      const target = e.target.closest("[data-confirm]");
      if (target) {
        const msg = target.getAttribute("data-confirm");
        if (msg && !window.confirm(msg)) {
          e.preventDefault();
          e.stopPropagation();
        }
      }
    });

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
          btn.style.opacity = "0.85";
        }
      });
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        const dd = document.getElementById("notifDropdown");
        if (dd) dd.style.display = "none";
        const sb = document.getElementById("appSidebar");
        if (sb) sb.classList.remove("open");
      }
    });
  });
})();
