/* ==========================================================================
   SpendWise Guided Tour â€” Rebuilt From Scratch
   Portaled directly to document.body, SVG cutout mask (zero blur!),
   strict viewport clamping, graceful missing-target handling, full cleanup.
   ========================================================================== */

(() => {
  function initSpendWiseTour() {
    const root = document.querySelector("[data-tour-layer]");
    if (!root) return;

    // Portal straight to document.body so NO parent transform/overflow/backdrop-filter
    // can ever clip, blur, or trap the tour underneath another layer.
    if (root.parentElement !== document.body) {
      document.body.appendChild(root);
    }

    const welcomeStage = root.querySelector("[data-tour-welcome]");
    const finishStage = root.querySelector("[data-tour-finish]");
    const card = root.querySelector("[data-tour-tooltip]");
    const ring = root.querySelector("[data-tour-ring]");
    const hole = root.querySelector("[data-tour-hole]");
    const titleEl = root.querySelector("[data-tour-title]");
    const copyEl = root.querySelector("[data-tour-copy]");
    const countEl = root.querySelector("[data-tour-count]");
    const fillEl = root.querySelector("[data-tour-progress-fill]");
    const dotsEl = root.querySelector("[data-tour-dots]");
    const backBtn = root.querySelector("[data-tour-back]");
    const nextBtn = root.querySelector("[data-tour-next]");
    const doneBtn = root.querySelector("[data-tour-done]");
    const csrfToken = document.querySelector("meta[name='csrf-token']")?.content || "";
    const triggerToRestore = document.activeElement instanceof HTMLElement ? document.activeElement : null;

    const steps = [
      {
        selector: "[data-tour='dashboard']",
        label: "Overview",
        title: "Welcome to your financial command centre",
        copy: "Check your financial activity and use the dashboard filters to explore your money.",
      },
      {
        selector: "[data-tour='summary']",
        label: "Financial Summary",
        title: "Understand your money at a glance",
        copy: "See your income, expenses and financial balance using your saved transactions.",
      },
      {
        selector: "main [data-tour='quick-add']",
        label: "Quick Add",
        title: "Record an expense in seconds",
        copy: "Use Quick Expense to record everyday spending quickly.",
      },
      {
        selector: "main [data-tour='budgets']",
        label: "Budgets",
        title: "Stay within your spending limits",
        copy: "Review your budget progress and manage your spending limits.",
      },
      {
        selector: "main [data-tour='history']",
        label: "Recent Activity",
        title: "Keep track of every transaction",
        copy: "Review your recent transactions and open full history to search your records.",
      },
      {
        selector: "[data-tour='categories']",
        label: "Categories",
        title: "Organise your spending",
        copy: "Manage the categories used to organise your income and expenses.",
      },
      {
        selector: "[data-tour='companion']",
        label: "Companion",
        title: "Meet your SpendWise Companion",
        copy: "Explore your finance companion for help understanding your spending and savings.",
      },
    ];

    let mode = "welcome"; // welcome | step | finish
    let stepIndex = 0;
    let activeTarget = null;
    let rafId = null;
    let resizeObserver = null;
    let prevBodyOverflow = "";
    let cleanedUp = false;

    const PAD = 8;
    const GAP = 16;
    const MARGIN = 16;

    function buildDots() {
      if (!dotsEl) return;
      dotsEl.replaceChildren();
      steps.forEach((_, idx) => {
        const dot = document.createElement("span");
        dot.className = "sw-tour-dot";
        dot.setAttribute("aria-hidden", "true");
        if (idx === stepIndex) dot.classList.add("is-active");
        else if (idx < stepIndex) dot.classList.add("is-done");
        dotsEl.appendChild(dot);
      });
    }

    function findVisibleTarget(selector) {
      if (!selector) return null;
      const candidates = [...document.querySelectorAll(selector)];
      return (
        candidates.find((el) => {
          const style = window.getComputedStyle(el);
          if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) {
            return false;
          }
          const rect = el.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        }) || null
      );
    }

    function setCutout(rect) {
      if (!hole || !ring) return;
      if (!rect) {
        hole.setAttribute("width", "0");
        hole.setAttribute("height", "0");
        ring.classList.add("is-hidden");
        return;
      }
      const x = Math.max(0, rect.left - PAD);
      const y = Math.max(0, rect.top - PAD);
      const w = Math.min(window.innerWidth - x, rect.width + PAD * 2);
      const h = Math.min(window.innerHeight - y, rect.height + PAD * 2);

      hole.setAttribute("x", String(x));
      hole.setAttribute("y", String(y));
      hole.setAttribute("width", String(Math.max(0, w)));
      hole.setAttribute("height", String(Math.max(0, h)));
      hole.setAttribute("rx", "12");
      hole.setAttribute("ry", "12");

      ring.style.left = `${x}px`;
      ring.style.top = `${y}px`;
      ring.style.width = `${Math.max(0, w)}px`;
      ring.style.height = `${Math.max(0, h)}px`;
      ring.classList.remove("is-hidden");
    }

    function clamp(val, min, max) {
      return Math.max(min, Math.min(val, max));
    }

    function positionCard(rect) {
      if (!card) return;
      // Mobile bottom-docked layout is handled cleanly via CSS.
      if (window.innerWidth <= 768) {
        card.style.left = "";
        card.style.top = "";
        return;
      }

      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const cRect = card.getBoundingClientRect();
      const cw = cRect.width || 390;
      const ch = cRect.height || 230;

      if (!rect) {
        card.style.left = `${clamp((vw - cw) / 2, MARGIN, vw - cw - MARGIN)}px`;
        card.style.top = `${clamp((vh - ch) / 2, MARGIN, vh - ch - MARGIN)}px`;
        return;
      }

      const spotLeft = rect.left - PAD;
      const spotRight = rect.right + PAD;
      const spotTop = rect.top - PAD;
      const spotBottom = rect.bottom + PAD;

      const spaceRight = vw - spotRight - GAP - MARGIN;
      const spaceLeft = spotLeft - GAP - MARGIN;
      const spaceBottom = vh - spotBottom - GAP - MARGIN;
      const spaceTop = spotTop - GAP - MARGIN;

      let left;
      let top;

      if (spaceRight >= cw) {
        left = spotRight + GAP;
        top = rect.top + rect.height / 2 - ch / 2;
      } else if (spaceLeft >= cw) {
        left = spotLeft - GAP - cw;
        top = rect.top + rect.height / 2 - ch / 2;
      } else if (spaceBottom >= ch) {
        left = rect.left + rect.width / 2 - cw / 2;
        top = spotBottom + GAP;
      } else if (spaceTop >= ch) {
        left = rect.left + rect.width / 2 - cw / 2;
        top = spotTop - GAP - ch;
      } else {
        // Fallback: pick whichever vertical side has more space and clamp inside viewport.
        left = vw - cw - MARGIN;
        top = spaceBottom >= spaceTop ? spotBottom + GAP : spotTop - GAP - ch;
      }

      card.style.left = `${clamp(left, MARGIN, Math.max(MARGIN, vw - cw - MARGIN))}px`;
      card.style.top = `${clamp(top, MARGIN, Math.max(MARGIN, vh - ch - MARGIN))}px`;
    }

    function updateGeometry() {
      if (cleanedUp || mode !== "step") return;
      if (!activeTarget || !document.body.contains(activeTarget)) {
        setCutout(null);
        positionCard(null);
        return;
      }
      const rect = activeTarget.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) {
        setCutout(null);
        positionCard(null);
        return;
      }
      setCutout(rect);
      positionCard(rect);
    }

    function scheduleUpdate() {
      if (rafId !== null) cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(() => {
        rafId = null;
        updateGeometry();
      });
    }

    function renderWelcome() {
      mode = "welcome";
      activeTarget = null;
      setCutout(null);
      if (welcomeStage) welcomeStage.hidden = false;
      if (finishStage) finishStage.hidden = true;
      if (card) card.hidden = true;
      root.querySelector("[data-tour-start]")?.focus();
    }

    function renderFinish() {
      mode = "finish";
      activeTarget = null;
      setCutout(null);
      if (welcomeStage) welcomeStage.hidden = true;
      if (card) card.hidden = true;
      if (finishStage) finishStage.hidden = false;
      root.querySelector("[data-tour-finish-btn]")?.focus();
    }

    function renderStep(index) {
      mode = "step";
      stepIndex = clamp(index, 0, steps.length - 1);
      const step = steps[stepIndex];

      if (welcomeStage) welcomeStage.hidden = true;
      if (finishStage) finishStage.hidden = true;
      if (card) {
        card.hidden = false;
        card.classList.remove("is-entering");
        void card.offsetWidth;
        card.classList.add("is-entering");
      }

      if (titleEl) titleEl.textContent = step.title;
      if (copyEl) copyEl.textContent = step.copy;
      if (countEl) {
        countEl.textContent = `${String(stepIndex + 1).padStart(2, "0")} / ${String(steps.length).padStart(2, "0")} Â· ${step.label}`;
      }
      if (fillEl) fillEl.style.width = `${Math.round(((stepIndex + 1) / steps.length) * 100)}%`;
      buildDots();

      if (backBtn) backBtn.disabled = stepIndex === 0;
      const isLast = stepIndex === steps.length - 1;
      if (nextBtn) nextBtn.hidden = isLast;
      if (doneBtn) doneBtn.hidden = !isLast;

      activeTarget = findVisibleTarget(step.selector);
      if (activeTarget) {
        // Scroll smoothly into view if off-screen, then measure after layout settles.
        const r = activeTarget.getBoundingClientRect();
        const isOffScreen = r.top < 40 || r.bottom > window.innerHeight - 40 || r.left < 0 || r.right > window.innerWidth;
        if (isOffScreen) {
          activeTarget.scrollIntoView({ behavior: "auto", block: "center", inline: "nearest" });
        }
        if (resizeObserver) {
          resizeObserver.disconnect();
          resizeObserver.observe(activeTarget);
        }
      } else if (resizeObserver) {
        resizeObserver.disconnect();
      }

      scheduleUpdate();
      const focusTarget = isLast ? doneBtn : nextBtn;
      focusTarget?.focus();
    }

    function cleanup() {
      if (cleanedUp) return;
      cleanedUp = true;
      if (rafId !== null) cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      window.removeEventListener("resize", scheduleUpdate);
      window.removeEventListener("scroll", scheduleUpdate, true);
      document.removeEventListener("keydown", onKeyDown);
      document.body.classList.remove("sw-tour-locked");
      document.body.style.overflow = prevBodyOverflow;
      root.remove();
      triggerToRestore?.focus?.();
    }

    async function completeAndExit() {
      try {
        await fetch("/onboarding/complete", {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
        });
      } catch {
        // Exit cleanly even if offline momentarily â€” do not trap the user inside an overlay.
      } finally {
        cleanup();
      }
    }

    function getActiveDialog() {
      if (mode === "welcome") return welcomeStage;
      if (mode === "finish") return finishStage;
      return card;
    }

    function onKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        completeAndExit();
        return;
      }
      if (mode === "step") {
        if (event.key === "ArrowRight") {
          event.preventDefault();
          if (stepIndex < steps.length - 1) renderStep(stepIndex + 1);
          else renderFinish();
          return;
        }
        if (event.key === "ArrowLeft" && stepIndex > 0) {
          event.preventDefault();
          renderStep(stepIndex - 1);
          return;
        }
      }
      if (event.key === "Tab") {
        const dialog = getActiveDialog();
        if (!dialog) return;
        const focusable = [...dialog.querySelectorAll("button:not([hidden]):not([disabled]), a[href]")];
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
          event.preventDefault();
          first.focus();
        }
      }
    }

    // Bind controls
    root.querySelector("[data-tour-start]")?.addEventListener("click", () => renderStep(0));
    root.querySelectorAll("[data-tour-skip]").forEach((btn) => btn.addEventListener("click", completeAndExit));
    root.querySelector("[data-tour-finish-btn]")?.addEventListener("click", completeAndExit);
    backBtn?.addEventListener("click", () => renderStep(stepIndex - 1));
    nextBtn?.addEventListener("click", () => {
      if (stepIndex < steps.length - 1) renderStep(stepIndex + 1);
      else renderFinish();
    });
    doneBtn?.addEventListener("click", renderFinish);

    window.addEventListener("resize", scheduleUpdate);
    window.addEventListener("scroll", scheduleUpdate, true);
    document.addEventListener("keydown", onKeyDown);
    if ("ResizeObserver" in window) {
      resizeObserver = new ResizeObserver(scheduleUpdate);
    }

    // Lock scroll & reveal tour
    prevBodyOverflow = document.body.style.overflow;
    document.body.classList.add("sw-tour-locked");
    root.hidden = false;
    renderWelcome();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initSpendWiseTour);
  } else {
    initSpendWiseTour();
  }
})();
