/**
 * LibraryDesk — Interactive System Map, Animated Workflows & Architecture Storyteller
 */
(function () {
  const prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // -------------------------------------------------------------------------
  // 1. 14-Module Interactive System Diagram Data
  // -------------------------------------------------------------------------
  const NODES = {
    core: {
      id: "core", title: "LibraryDesk Core", tag: "Central Engine", x: 560, y: 350, isCore: true,
      desc: "Central application engine coordinating role-based access, CSRF validation, transactional services, and real-time institutional workflows.",
      features: ["Modular Routing", "CSRF Protection", "Role-Based Access Control", "Transaction Coordination"],
      route: "/dashboard"
    },
    student: {
      id: "student", title: "Student", tag: "Borrower Role", x: 240, y: 82,
      desc: "Authenticated student portal for discovering books, reserving titles, scanning QR codes, reading PDFs, and tracking loans & fines.",
      features: ["Self-Registration & Login", "Personal Loan Dashboard", "Profile & Photo Upload", "Isolated Own-Record Access"],
      route: "/student/dashboard"
    },
    admin: {
      id: "admin", title: "Librarian / Admin", tag: "Staff Role", x: 880, y: 82,
      desc: "Authorized library staff managing book circulation, physical QR copies, reservations, fine collection, PDF uploads, and audit logs.",
      features: ["Staff RBAC Enforcement", "Issue & Return Desk", "QR Label Printing", "Activity Audit Visibility"],
      route: "/dashboard"
    },
    catalogue: {
      id: "catalogue", title: "Book Catalogue", tag: "8 Departments", x: 140, y: 215,
      desc: "400+ genuine textbooks across CSE, AI/DS, ECE, EEE, MECH, CIVIL, CHEM, and IT with live title/copy counts and cover art.",
      features: ["Department Filters & Counts", "Title / Author / ISBN Search", "Sorting & Pagination", "SVG & Custom Cover Fallbacks"],
      route: "/books"
    },
    copies: {
      id: "copies", title: "Physical Book Copies", tag: "Copy Inventory", x: 130, y: 350,
      desc: "Tracks every individual physical book copy with unique copy IDs and lifecycle statuses (AVAILABLE, ISSUED, LOST, DAMAGED).",
      features: ["Per-Copy Tracking", "Automatic Stock Sync", "Lost / Damaged Handling", "Unique Copy Verification"],
      route: "/qr/manage"
    },
    qr: {
      id: "qr", title: "QR Code Management", tag: "Scan & Labels", x: 145, y: 485,
      desc: "Generates unique cryptographic QR tokens per physical copy, multi-label printable sheets, camera scanning, and manual code lookup.",
      features: ["SVG QR Per Copy", "Printable A4 Label Sheets", "Camera + Manual Scanner", "Role-Safe Scan Results"],
      route: "/qr/scan"
    },
    recommendations: {
      id: "recommendations", title: "Book Recommendations", tag: "SQL Discovery", x: 325, y: 195,
      desc: "Recommends books from a student's own borrowing history, department, popular campus titles, and recent arrivals with clear reasons.",
      features: ["History-Based Ranking", "Department & Popular Fallback", "Related Book Cards", "Zero Cross-Student PII"],
      route: "/student/recommendations"
    },
    digital_library: {
      id: "digital_library", title: "Digital PDF Library", tag: "Protected PDFs", x: 310, y: 520,
      desc: "Department-organized PDF lecture notes, manuals, and textbooks stored in protected institutional storage with authorized viewing & downloads.",
      features: ["PDF Header & Size Validation", "Protected Server Storage", "Department & Semester Filters", "Activation Controls"],
      route: "/digital-library"
    },
    issue_return: {
      id: "issue_return", title: "Book Issue and Return", tag: "14-Day Cycle", x: 785, y: 200,
      desc: "Enforces max 3 active books, prevents duplicate active titles, locks physical copy rows during checkout, and tracks exact physical copy loans.",
      features: ["Max 3 Active Books", "No Duplicate Active Title", "14-Day Due Date Rule", "QR Copy Issue & Return"],
      route: "/loans/issue"
    },
    reservations: {
      id: "reservations", title: "Reservations", tag: "FIFO Queue", x: 970, y: 225,
      desc: "Advance pickup holds and strict FIFO waiting queues for out-of-stock titles with automatic allocation on return and 48-hour expiry.",
      features: ["48-Hour Pickup Hold", "Strict FIFO Waitlist", "Auto-Allocation on Return", "Safe Cancellation"],
      route: "/loans/reservations"
    },
    fines: {
      id: "fines", title: "Fine Management", tag: "₹2/Day Fine", x: 985, y: 360,
      desc: "Calculates overdue penalties at exact ₹2.00/day precision, supports partial or full payments, and prints unique receipts.",
      features: ["Live Overdue Estimation", "₹2.00/Day Precision", "Partial & Full Payments", "Printable Receipts"],
      route: "/fines"
    },
    email: {
      id: "email", title: "Email Notifications", tag: "SMTP Alerts", x: 965, y: 495,
      desc: "Non-blocking HTML + plain-text SMTP notifications with deduplication, category toggle preferences, and delivery audit logs.",
      features: ["HTML + Plain-Text Templates", "Duplicate Prevention", "Admin Category Toggles", "Non-Blocking Failure Logs"],
      route: "/admin/notifications"
    },
    notif_centre: {
      id: "notif_centre", title: "Student Notification Centre", tag: "Bell & Alerts", x: 795, y: 515,
      desc: "Persistent in-app notification inbox and topbar bell counter alerting students on issues, due dates, reservations, fines & announcements.",
      features: ["Unread Bell Badge", "All / Unread Filters", "Mark Read & Mark All", "Per-Student Privacy"],
      route: "/student/notifications"
    },
    analytics: {
      id: "analytics", title: "Analytics Dashboard", tag: "Live Charts", x: 395, y: 625,
      desc: "Real institutional data aggregations powering interactive charts for copy distribution, monthly trends, popular departments, and fines.",
      features: ["Date & Department Filters", "Monthly Issue/Return Chart", "Physical Copy Status Chart", "Top Books & Borrowers"],
      route: "/analytics"
    },
    mysql: {
      id: "mysql", title: "Database Engine", tag: "Relational Store", x: 725, y: 625,
      desc: "Connection-pooled relational storage across 13 normalized tables with composite indexes and foreign key integrity.",
      features: ["Connection Pooling", "Row-Level Locking", "Foreign Key Integrity", "Indexed Lookups"],
      route: "/health"
    }
  };

  const EDGES = [
    ["student", "core"], ["admin", "core"],
    ["student", "catalogue"], ["student", "recommendations"], ["student", "reservations"],
    ["student", "digital_library"], ["student", "notif_centre"],
    ["admin", "issue_return"], ["admin", "qr"], ["admin", "fines"],
    ["admin", "analytics"], ["admin", "email"], ["admin", "digital_library"],
    ["core", "catalogue"], ["core", "issue_return"], ["core", "reservations"],
    ["core", "fines"], ["core", "notif_centre"], ["core", "recommendations"],
    ["core", "digital_library"], ["core", "analytics"], ["core", "mysql"],
    ["catalogue", "copies"], ["copies", "qr"], ["qr", "issue_return"],
    ["issue_return", "fines"], ["issue_return", "reservations"],
    ["issue_return", "notif_centre"], ["issue_return", "email"],
    ["reservations", "notif_centre"], ["reservations", "email"],
    ["fines", "email"], ["fines", "notif_centre"],
    ["catalogue", "mysql"], ["copies", "mysql"], ["issue_return", "mysql"],
    ["reservations", "mysql"], ["fines", "mysql"], ["digital_library", "mysql"],
    ["mysql", "analytics"], ["mysql", "recommendations"]
  ];

  // Build curved SVG path between two nodes
  function buildCurve(a, b) {
    const mx = (a.x + b.x) / 2;
    const my = (a.y + b.y) / 2;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    // Gentle perpendicular curve offset
    const cx = mx - dy * 0.08;
    const cy = my + dx * 0.08;
    return `M ${a.x} ${a.y} Q ${cx} ${cy} ${b.x} ${b.y}`;
  }

  let selectedNodeId = "core";
  let mapFlowPaused = false;
  const edgeElements = [];
  const particles = [];

  function initSystemDiagram() {
    const svg = document.getElementById("ldSystemSvg");
    const overlay = document.getElementById("ldNodeOverlay");
    const mobileGrid = document.getElementById("ldMobileNodeGrid");
    if (!svg || !overlay) return;

    const svgNS = "http://www.w3.org/2000/svg";

    // Render SVG edges + particles
    EDGES.forEach(function ([fromId, toId], idx) {
      const n1 = NODES[fromId];
      const n2 = NODES[toId];
      if (!n1 || !n2) return;
      const d = buildCurve(n1, n2);

      const basePath = document.createElementNS(svgNS, "path");
      basePath.setAttribute("d", d);
      basePath.setAttribute("class", "ov-edge-base");

      const flowPath = document.createElementNS(svgNS, "path");
      flowPath.setAttribute("d", d);
      flowPath.setAttribute("class", "ov-edge-flow");

      svg.appendChild(basePath);
      svg.appendChild(flowPath);

      let dot = null;
      if (!prefersReduced && idx % 2 === 0) {
        dot = document.createElementNS(svgNS, "circle");
        dot.setAttribute("r", "3.8");
        dot.setAttribute("class", "ov-particle");
        svg.appendChild(dot);
        particles.push({
          dot,
          path: flowPath,
          fromId,
          toId,
          progress: (idx * 0.17) % 1,
          speed: 0.0028 + (idx % 3) * 0.0007
        });
      }

      edgeElements.push({ fromId, toId, basePath, flowPath, dot });
    });

    // Render Desktop & Mobile nodes
    Object.values(NODES).forEach(function (node) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ov-node-btn" + (node.isCore ? " is-core" : "");
      btn.dataset.nodeId = node.id;
      btn.style.left = ((node.x / 1120) * 100).toFixed(2) + "%";
      btn.style.top = ((node.y / 700) * 100).toFixed(2) + "%";
      btn.innerHTML = `<span class="ov-node-title">${node.title}</span><span class="ov-node-tag">${node.tag}</span>`;
      btn.addEventListener("click", function () { selectNode(node.id); });
      overlay.appendChild(btn);

      if (mobileGrid) {
        const mBtn = document.createElement("button");
        mBtn.type = "button";
        mBtn.className = "ov-mobile-node-card";
        mBtn.dataset.nodeId = node.id;
        mBtn.innerHTML = `<div style="font-weight:700;font-size:0.84rem;color:#101828;">${node.title}</div><div style="font-size:0.72rem;color:#667085;">${node.tag}</div>`;
        mBtn.addEventListener("click", function () { selectNode(node.id); });
        mobileGrid.appendChild(mBtn);
      }
    });

    selectNode("core");

    if (!prefersReduced && particles.length) {
      function tick() {
        if (!mapFlowPaused) {
          particles.forEach(function (p) {
            p.progress = (p.progress + p.speed) % 1;
            const len = p.path.getTotalLength();
            const pt = p.path.getPointAtLength(p.progress * len);
            p.dot.setAttribute("cx", pt.x.toFixed(1));
            p.dot.setAttribute("cy", pt.y.toFixed(1));
          });
        }
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }

    const pauseBtn = document.getElementById("toggleMapFlowBtn");
    if (pauseBtn) {
      pauseBtn.addEventListener("click", function () {
        mapFlowPaused = !mapFlowPaused;
        pauseBtn.textContent = mapFlowPaused ? "Resume Flow" : "Pause Flow";
        document.querySelectorAll(".ov-edge-flow").forEach(function (p) {
          p.style.animationPlayState = mapFlowPaused ? "paused" : "running";
        });
      });
    }
  }

  function selectNode(nodeId) {
    selectedNodeId = nodeId;
    const node = NODES[nodeId];
    if (!node) return;

    const neighbors = new Set([nodeId]);
    edgeElements.forEach(function (e) {
      const connected = e.fromId === nodeId || e.toId === nodeId;
      if (connected) {
        neighbors.add(e.fromId);
        neighbors.add(e.toId);
      }
      e.basePath.classList.toggle("is-highlighted", connected);
      e.basePath.classList.toggle("is-dimmed", !connected);
      e.flowPath.classList.toggle("is-highlighted", connected);
      e.flowPath.classList.toggle("is-dimmed", !connected);
      if (e.dot) {
        e.dot.classList.toggle("is-highlighted", connected);
        e.dot.classList.toggle("is-dimmed", !connected);
      }
    });

    document.querySelectorAll(".ov-node-btn, .ov-mobile-node-card").forEach(function (el) {
      const id = el.dataset.nodeId;
      el.classList.toggle("is-selected", id === nodeId);
      el.classList.toggle("is-connected", id !== nodeId && neighbors.has(id));
      el.classList.toggle("is-dimmed", !neighbors.has(id));
    });

    // Update Inspector Panel
    const titleEl = document.getElementById("inspTitle");
    const tagEl = document.getElementById("inspTag");
    const descEl = document.getElementById("inspDesc");
    const featEl = document.getElementById("inspFeatures");
    const connEl = document.getElementById("inspConnections");
    const linkEl = document.getElementById("inspOpenLink");

    if (titleEl) titleEl.textContent = node.title;
    if (tagEl) tagEl.textContent = node.tag;
    if (descEl) descEl.textContent = node.desc;
    if (featEl) {
      featEl.innerHTML = node.features.map(f => `<li>${f}</li>`).join("");
    }
    if (connEl) {
      connEl.innerHTML = "";
      Array.from(neighbors).filter(id => id !== nodeId).forEach(function (nid) {
        const nb = NODES[nid];
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "ov-chip-btn";
        chip.textContent = nb.title;
        chip.addEventListener("click", function () { selectNode(nid); });
        connEl.appendChild(chip);
      });
    }
    if (linkEl) {
      linkEl.href = node.route;
    }
  }

  // -------------------------------------------------------------------------
  // 2. Interactive Step-by-Step Animated Workflows (A, B, C, D)
  // -------------------------------------------------------------------------
  const WORKFLOWS = {
    issue: {
      title: "Workflow A — Book Issue (QR + Stock + Notification)",
      steps: [
        { title: "Student searches for a book", detail: "Student filters the department-wise catalogue (CSE, AI/DS, ECE, etc.) by title, author, or ISBN." },
        { title: "System checks book availability", detail: "LibraryDesk verifies available stock, the max 3 active books rule, and duplicate title prevention." },
        { title: "Librarian scans the physical book's QR code", detail: "Staff scans the unique physical copy QR label via camera or manual copy ID lookup." },
        { title: "System verifies the book copy", detail: "Row-level locking verifies the scanned copy is marked as available for issue." },
        { title: "Loan is created", detail: "Transactional loan record created with a 14-day due date linked directly to the scanned physical copy." },
        { title: "Available stock is updated", detail: "Physical copy status updates to Issued and available stock decrements atomically." },
        { title: "Student receives a notification", detail: "In-app notification alert and optional issue email confirmation are dispatched to the student." }
      ]
    },
    return: {
      title: "Workflow B — Book Return & Overdue Fine Assessment",
      steps: [
        { title: "Librarian scans the QR code", detail: "Staff scans the returning book's physical QR label on the Return or Scanner screen." },
        { title: "System identifies the physical copy", detail: "Matches the physical copy code with its active loan and borrower record." },
        { title: "Return is recorded", detail: "Loan status updates to Returned, recording the return date and processing staff member." },
        { title: "Fine is calculated if overdue", detail: "Exact server-side calculation assesses ₹2.00 per overdue day beyond the 14-day due date." },
        { title: "Book availability is updated", detail: "Physical copy returns to available stock or allocates automatically to the next queued reservation." },
        { title: "Student receives return confirmation", detail: "Student receives a return summary and fine update in their Notification Centre and via email." }
      ]
    },
    reservation: {
      title: "Workflow C — Advance Reservation & FIFO Queue",
      steps: [
        { title: "Student selects an unavailable book", detail: "Student opens an out-of-stock book in the catalogue and clicks Join FIFO Queue." },
        { title: "Reservation is created", detail: "System verifies no duplicate active loan or reservation and places the request in queue." },
        { title: "FIFO reservation queue is updated", detail: "Queue position is ordered strictly by reservation timestamp." },
        { title: "Book becomes available", detail: "When a copy is returned, the #1 student in the queue is automatically promoted to Ready for Pickup." },
        { title: "Student receives notification", detail: "Notification bell badge and email alert notify the student that their reserved copy is ready." },
        { title: "Pickup deadline is displayed", detail: "A 48-hour pickup deadline is displayed; expired holds promote the next waiting student automatically." }
      ]
    },
    digital: {
      title: "Workflow D — Digital Library & Authorized PDF Access",
      steps: [
        { title: "Admin uploads a PDF", detail: "Staff selects department, subject, category, semester, and uploads an approved PDF resource." },
        { title: "System validates the file", detail: "Validates PDF format, file size limits, and file header signature before storage." },
        { title: "Resource is stored securely", detail: "Saved with a safe randomized filename in protected non-public storage." },
        { title: "Student searches for resources", detail: "Students filter approved PDFs by department, semester, category, or search keywords." },
        { title: "Student opens or downloads an authorized PDF", detail: "Access controls verify authenticated student or staff status before opening or downloading the PDF." }
      ]
    }
  };

  let activeWfKey = "issue";
  let wfStepIdx = 0;
  let wfTimer = null;
  let wfPlaying = true;

  function renderWorkflow() {
    const wf = WORKFLOWS[activeWfKey];
    const grid = document.getElementById("wfStepsGrid");
    const fill = document.getElementById("wfProgressFill");
    const titleEl = document.getElementById("wfCurrentTitle");
    const stepLbl = document.getElementById("wfNarrationStep");
    const descLbl = document.getElementById("wfNarrationDesc");
    if (!wf || !grid) return;

    if (titleEl) titleEl.textContent = wf.title;
    grid.innerHTML = "";

    wf.steps.forEach(function (st, idx) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ov-wf-step";
      if (idx < wfStepIdx) btn.classList.add("is-done");
      if (idx === wfStepIdx) btn.classList.add("is-active");
      btn.innerHTML = `<span class="ov-wf-num">${idx + 1}</span><div class="ov-wf-step-title">${st.title}</div>`;
      btn.addEventListener("click", function () {
        wfStepIdx = idx;
        pauseWorkflow();
        renderWorkflow();
      });
      grid.appendChild(btn);
    });

    const pct = wf.steps.length > 1 ? (wfStepIdx / (wf.steps.length - 1)) * 100 : 100;
    if (fill) fill.style.width = pct.toFixed(1) + "%";

    const current = wf.steps[wfStepIdx];
    if (stepLbl) stepLbl.textContent = `Step ${wfStepIdx + 1} of ${wf.steps.length}: ${current.title}`;
    if (descLbl) descLbl.textContent = current.detail;
  }

  function startWorkflowTimer() {
    if (prefersReduced) return;
    if (wfTimer) clearInterval(wfTimer);
    wfPlaying = true;
    const playBtn = document.getElementById("wfPlayPauseBtn");
    if (playBtn) playBtn.textContent = "Pause";
    wfTimer = setInterval(function () {
      const wf = WORKFLOWS[activeWfKey];
      wfStepIdx = (wfStepIdx + 1) % wf.steps.length;
      renderWorkflow();
    }, 2200);
  }

  function pauseWorkflow() {
    wfPlaying = false;
    if (wfTimer) { clearInterval(wfTimer); wfTimer = null; }
    const playBtn = document.getElementById("wfPlayPauseBtn");
    if (playBtn) playBtn.textContent = "Play";
  }

  function initWorkflows() {
    document.querySelectorAll(".ov-wf-tab").forEach(function (tab) {
      tab.addEventListener("click", function () {
        document.querySelectorAll(".ov-wf-tab").forEach(t => t.classList.remove("active"));
        tab.classList.add("active");
        activeWfKey = tab.dataset.wf;
        wfStepIdx = 0;
        renderWorkflow();
        if (!prefersReduced) startWorkflowTimer();
      });
    });

    const playBtn = document.getElementById("wfPlayPauseBtn");
    if (playBtn) {
      playBtn.addEventListener("click", function () {
        if (wfPlaying) pauseWorkflow();
        else startWorkflowTimer();
      });
    }

    const replayBtn = document.getElementById("wfReplayBtn");
    if (replayBtn) {
      replayBtn.addEventListener("click", function () {
        wfStepIdx = 0;
        renderWorkflow();
        startWorkflowTimer();
      });
    }

    renderWorkflow();
    if (!prefersReduced) startWorkflowTimer();
  }

  // -------------------------------------------------------------------------
  // 3. Technical Architecture Interactive Layer Explainer
  // -------------------------------------------------------------------------
  const ARCH_INFO = {
    frontend: "Presentation Layer: Responsive HTML5 templates styled with emerald CSS design tokens, SVG QR labels, interactive charts, and lightweight JavaScript.",
    backend: "Application Layer: Modular Python and Flask routing protected by role-based access control and CSRF request validation.",
    services: "Service Layer: Encapsulates library workflows and atomic transactions across QR management, loans, reservations, fines, notifications, email alerts, analytics, recommendations, digital library, and activity logs.",
    database: "Persistence Layer: Pooled MySQL relational storage using row-level concurrency locks, 13 normalized tables, composite indexes, and foreign keys."
  };

  function initArchitecture() {
    const note = document.getElementById("archDetailText");
    document.querySelectorAll(".ov-arch-item").forEach(function (item) {
      item.addEventListener("click", function () {
        document.querySelectorAll(".ov-arch-item").forEach(i => i.classList.remove("active"));
        item.classList.add("active");
        const layer = item.dataset.layer;
        if (note && ARCH_INFO[layer]) {
          note.innerHTML = `<strong>${item.textContent}:</strong> ${ARCH_INFO[layer]}`;
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initSystemDiagram();
    initWorkflows();
    initArchitecture();
  });
})();
