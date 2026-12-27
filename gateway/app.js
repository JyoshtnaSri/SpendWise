(() => {
  const defaults = {
    backendUrl: "https://spendwise-app.onrender.com",
    healthPath: "/healthz",
    requestTimeoutMs: 8000,
    initialDelayMs: 1200,
    maxDelayMs: 8000,
    maxAttempts: 18,
    redirectDelayMs: 650,
  };
  const cfg = { ...defaults, ...(window.SPENDWISE_GATEWAY || {}) };
  const params = new URLSearchParams(window.location.search);
  const previewMode = params.get("preview") === "1";

  const stage = document.querySelector("[data-gateway-stage]");
  const pill = document.querySelector("[data-status-pill]");
  const pillText = document.querySelector("[data-status-pill-text]");
  const headline = document.querySelector("[data-headline]");
  const stageMsg = document.querySelector("[data-stage-message]");
  const progressBar = document.querySelector("[data-progress-bar]");
  const attemptNote = document.querySelector("[data-attempt-note]");
  const elapsedNote = document.querySelector("[data-elapsed-note]");
  const errorActions = document.querySelector("[data-error-actions]");
  const retryBtn = document.querySelector("[data-retry-btn]");
  const openDirect = document.querySelector("[data-open-direct]");
  const tileReveal = document.querySelector("[data-tile-reveal]");
  const tileRevealTitle = document.querySelector("[data-tile-reveal-title]");
  const tileRevealCopy = document.querySelector("[data-tile-reveal-copy]");

  const cleanBase = String(cfg.backendUrl || "").replace(/\/+$/, "");
  const healthUrl = `${cleanBase}${cfg.healthPath.startsWith("/") ? cfg.healthPath : `/${cfg.healthPath}`}`;
  if (openDirect) openDirect.href = cleanBase || "/";

  const stageMessages = [
    {
      title: "Preparing your financial workspace",
      body: "Your private SpendWise server sleeps when idle to stay free. It is waking up now — usually about a minute.",
    },
    {
      title: "Organising your financial overview",
      body: "Establishing a secure HTTPS connection and verifying the application health endpoint.",
    },
    {
      title: "Getting your dashboard ready",
      body: "Cold starts on free hosting take a little patience. You will be redirected automatically the moment SpendWise responds.",
    },
    {
      title: "Almost there. Your workspace is waking up.",
      body: "Thank you for waiting — we are confirming the server is ready before handing you over.",
    },
  ];

  const tileInfo = {
    income: {
      title: "Income Tracking",
      copy: "Record salary, scholarships, gifts, and freelance income in their exact original currency.",
    },
    expenses: {
      title: "Expense Control",
      copy: "Categorize spending with custom icons and colours, search notes instantly, and export clean CSVs.",
    },
    savings: {
      title: "Savings Goals",
      copy: "Create dedicated targets, track contributions, and keep every goal isolated in its own currency.",
    },
    budgets: {
      title: "Monthly Budgets",
      copy: "Set overall and category spending caps with clear 75%, 90%, and over-budget indicators.",
    },
  };

  let attempt = 0;
  let timerId = null;
  let stageIdx = 0;
  let startedAt = Date.now();
  let stopped = false;

  function setStageCopy(index) {
    const item = stageMessages[index % stageMessages.length];
    if (headline) headline.textContent = item.title;
    if (stageMsg) stageMsg.textContent = item.body;
  }

  function updateElapsed() {
    if (!elapsedNote || stopped) return;
    const secs = Math.floor((Date.now() - startedAt) / 1000);
    elapsedNote.textContent = secs > 0 ? `Waiting ${secs}s for ready signal` : "Waiting for ready signal";
  }

  function showReady() {
    stopped = true;
    clearTimeout(timerId);
    stage?.classList.add("is-ready");
    pill?.classList.remove("is-error");
    pill?.classList.add("is-ready");
    if (pillText) pillText.textContent = "Workspace ready";
    if (headline) headline.textContent = "SpendWise is awake";
    if (stageMsg) stageMsg.textContent = "Opening your personal finance workspace now…";
    if (attemptNote) attemptNote.textContent = "Health check confirmed.";
    if (elapsedNote) elapsedNote.textContent = "Redirecting…";
    progressBar?.classList.add("is-ready");
    if (errorActions) errorActions.hidden = true;

    window.setTimeout(() => {
      stage?.classList.add("is-leaving");
      window.setTimeout(() => {
        window.location.replace(cleanBase || "/");
      }, 380);
    }, cfg.redirectDelayMs);
  }

  function showFailure() {
    stopped = true;
    clearTimeout(timerId);
    pill?.classList.remove("is-ready");
    pill?.classList.add("is-error");
    if (pillText) pillText.textContent = "Still unavailable";
    if (headline) headline.textContent = "We could not reach SpendWise yet";
    if (stageMsg) {
      stageMsg.textContent =
        "The backend did not confirm it is ready after several attempts. It may still be starting up or temporarily unreachable.";
    }
    if (attemptNote) attemptNote.textContent = `Checked ${attempt} times without a ready JSON response.`;
    progressBar?.classList.add("is-paused");
    if (errorActions) errorActions.hidden = false;
  }

  async function checkHealthOnce() {
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), cfg.requestTimeoutMs);
    try {
      const response = await fetch(healthUrl, {
        method: "GET",
        mode: "cors",
        cache: "no-store",
        credentials: "omit",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      if (!response.ok) return false;
      const contentType = response.headers.get("content-type") || "";
      if (!contentType.includes("application/json")) {
        // Render cold-start interstitials often return HTML 200/503 pages — ignore them.
        return false;
      }
      const data = await response.json();
      return data && data.status === "ok";
    } catch {
      return false;
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  async function poll() {
    if (stopped || previewMode) return;
    attempt += 1;
    updateElapsed();

    // Rotate presentation copy every couple of attempts (not fake percentages).
    if (attempt > 1 && attempt % 3 === 1) {
      stageIdx = Math.min(stageIdx + 1, stageMessages.length - 1);
      setStageCopy(stageIdx);
    }
    if (attemptNote) {
      attemptNote.textContent =
        attempt === 1
          ? "Sending wake-up request to SpendWise…"
          : `Checking backend availability (attempt ${attempt} of ${cfg.maxAttempts})…`;
    }

    const ready = await checkHealthOnce();
    if (ready) {
      showReady();
      return;
    }

    if (attempt >= cfg.maxAttempts) {
      showFailure();
      return;
    }

    // Gentle progressive backoff so we never hammer Render during cold start.
    const nextDelay = Math.min(
      cfg.maxDelayMs,
      Math.round(cfg.initialDelayMs * Math.pow(1.45, Math.min(attempt, 6)))
    );
    timerId = window.setTimeout(poll, nextDelay);
  }

  function startChecking() {
    stopped = false;
    attempt = 0;
    stageIdx = 0;
    startedAt = Date.now();
    pill?.classList.remove("is-ready", "is-error");
    stage?.classList.remove("is-ready", "is-leaving");
    progressBar?.classList.remove("is-ready", "is-paused");
    if (pillText) pillText.textContent = "Starting up";
    if (errorActions) errorActions.hidden = true;
    setStageCopy(0);
    if (previewMode) {
      if (attemptNote) attemptNote.textContent = "Preview mode — automatic backend polling paused.";
      if (elapsedNote) elapsedNote.textContent = "Preview active";
      return;
    }
    poll();
  }

  document.querySelectorAll("[data-tile]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const info = tileInfo[btn.dataset.tile];
      if (!info || !tileReveal) return;
      document.querySelectorAll("[data-tile]").forEach((el) => el.classList.remove("is-selected"));
      btn.classList.add("is-selected");
      tileRevealTitle.textContent = info.title;
      tileRevealCopy.textContent = info.copy;
      tileReveal.hidden = false;
    });
  });

  retryBtn?.addEventListener("click", startChecking);
  window.setInterval(updateElapsed, 1000);
  startChecking();
})();
