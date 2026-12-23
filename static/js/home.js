/**
 * LibraryDesk — Animated Landing Page Interactions (Parallax, Rotating Quotes, Workflow Pulse)
 */
(function () {
  const prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 1. Rotating Reading Quotations
  const QUOTES = [
    "Today a reader, tomorrow a leader.",
    "Reading is the gateway to knowledge.",
    "Books are uniquely portable magic.",
    "Learn more. Dream bigger. Achieve greater."
  ];

  function initQuoteRotator() {
    const textEl = document.getElementById("ldRotatingQuote");
    const dots = document.querySelectorAll(".ld-quote-dot");
    if (!textEl || !dots.length) return;

    let idx = 0;
    function setQuote(nextIdx) {
      idx = nextIdx % QUOTES.length;
      if (!prefersReduced) {
        textEl.classList.add("is-fading");
        setTimeout(function () {
          textEl.textContent = `"${QUOTES[idx]}"`;
          textEl.classList.remove("is-fading");
        }, 220);
      } else {
        textEl.textContent = `"${QUOTES[idx]}"`;
      }
      dots.forEach((d, i) => d.classList.toggle("active", i === idx));
    }

    dots.forEach(function (dot, i) {
      dot.addEventListener("click", function () {
        setQuote(i);
      });
    });

    if (!prefersReduced) {
      setInterval(function () {
        setQuote((idx + 1) % QUOTES.length);
      }, 4500);
    }
  }

  // 2. Subtle Mouse-Responsive Parallax on Hero Book Visual
  function initHeroParallax() {
    if (prefersReduced || window.innerWidth < 860) return;
    const stage = document.getElementById("ldHeroVisual");
    if (!stage) return;

    const pills = stage.querySelectorAll(".ld-float-pill");
    const svg = stage.querySelector(".ld-scene-svg");

    stage.addEventListener("mousemove", function (e) {
      const rect = stage.getBoundingClientRect();
      const nx = (e.clientX - rect.left) / rect.width - 0.5;
      const ny = (e.clientY - rect.top) / rect.height - 0.5;
      if (svg) {
        svg.style.transform = `translate3d(${(nx * 10).toFixed(1)}px, ${(ny * 10).toFixed(1)}px, 0)`;
      }
      pills.forEach(function (pill, i) {
        const factor = (i % 2 === 0 ? 1 : -1) * 14;
        pill.style.marginLeft = `${(nx * factor).toFixed(1)}px`;
        pill.style.marginTop = `${(ny * factor).toFixed(1)}px`;
      });
    });

    stage.addEventListener("mouseleave", function () {
      if (svg) svg.style.transform = "";
      pills.forEach(function (pill) {
        pill.style.marginLeft = "";
        pill.style.marginTop = "";
      });
    });
  }

  // 3. How LibraryDesk Works 5-Step Animated Highlight Loop
  function initHowItWorksSteps() {
    const cards = document.querySelectorAll(".ld-step-card");
    if (!cards.length || prefersReduced) return;

    let active = 0;
    setInterval(function () {
      active = (active + 1) % cards.length;
      cards.forEach((c, i) => c.classList.toggle("is-active", i === active));
    }, 2400);
  }

  // 4. Mobile Menu Toggle & Active Nav Link Indicator
  function initNavigation() {
    const btn = document.getElementById("ldMobileMenuBtn");
    const drawer = document.getElementById("ldMobileDrawer");
    if (btn && drawer) {
      btn.addEventListener("click", function () {
        drawer.classList.toggle("open");
      });
      drawer.querySelectorAll("a").forEach(function (a) {
        a.addEventListener("click", function () {
          drawer.classList.remove("open");
        });
      });
    }

    const navLinks = document.querySelectorAll(".ld-home-link[data-section]");
    if ("IntersectionObserver" in window && navLinks.length) {
      const obs = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (entry.isIntersecting) {
              const id = entry.target.getAttribute("id");
              navLinks.forEach(l => l.classList.toggle("is-active", l.dataset.section === id));
            }
          });
        },
        { rootMargin: "-35% 0px -55% 0px" }
      );
      document.querySelectorAll("section[id]").forEach(sec => obs.observe(sec));
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initQuoteRotator();
    initHeroParallax();
    initHowItWorksSteps();
    initNavigation();
  });
})();
