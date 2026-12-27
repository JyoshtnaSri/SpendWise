/* SpendWise client interactions — strictly offline, no external calls */

(() => {
  const root = document.documentElement;
  const themeKey = "spendwise-theme";

  /* ---------- Currency Metadata ---------- */
  function getCurrencyMetaMap() {
    const node = document.getElementById("sw-currency-meta");
    if (!node) return {};
    try {
      return JSON.parse(node.textContent || "{}");
    } catch {
      return {};
    }
  }
  const currencyMeta = getCurrencyMetaMap();

  /* ---------- Theme Toggle ---------- */
  function applyTheme(theme) {
    root.dataset.theme = theme;
    const metaTheme = document.querySelector("meta[name='theme-color']");
    if (metaTheme) metaTheme.setAttribute("content", theme === "dark" ? "#070d18" : "#0b1222");
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      const label = `Switch to ${theme === "dark" ? "light" : "dark"} theme`;
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
    });
    window.dispatchEvent(new CustomEvent("spendwise:theme-change"));
  }

  applyTheme(localStorage.getItem(themeKey) || root.dataset.theme || "light");
  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
      localStorage.setItem(themeKey, nextTheme);
      applyTheme(nextTheme);
    });
  });

  /* ---------- Sidebar Collapse ---------- */
  document.querySelectorAll("[data-sidebar-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const collapsed = document.body.classList.toggle("sidebar-collapsed");
      localStorage.setItem("spendwise-sidebar", collapsed ? "collapsed" : "expanded");
      button.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
    });
  });
  if (localStorage.getItem("spendwise-sidebar") === "collapsed") {
    document.body.classList.add("sidebar-collapsed");
  }

  /* ---------- Mobile Drawer ---------- */
  function initMobileDrawer() {
    const drawer = document.querySelector("[data-mobile-drawer]");
    const backdrop = document.querySelector("[data-mobile-drawer-backdrop]");
    const openers = document.querySelectorAll("[data-mobile-drawer-open]");
    const closers = document.querySelectorAll("[data-mobile-drawer-close]");
    if (!drawer || !backdrop) return;

    const setOpen = (open) => {
      drawer.classList.toggle("open", open);
      backdrop.classList.toggle("open", open);
      drawer.setAttribute("aria-hidden", String(!open));
      openers.forEach((btn) => btn.setAttribute("aria-expanded", String(open)));
      if (open) drawer.querySelector("a, button")?.focus();
    };
    openers.forEach((btn) => btn.addEventListener("click", () => setOpen(true)));
    closers.forEach((btn) => btn.addEventListener("click", () => setOpen(false)));
    backdrop.addEventListener("click", () => setOpen(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && drawer.classList.contains("open")) setOpen(false);
    });
  }

  /* ---------- Dismissible Flash Messages ---------- */
  document.querySelectorAll("[data-flash-dismiss]").forEach((button) => {
    button.addEventListener("click", () => {
      button.closest(".flash")?.remove();
    });
  });

  /* ---------- Accessible Confirmation Modal (replaces native window.confirm) ---------- */
  function openConfirmModal(message, onConfirm) {
    const existing = document.querySelector(".sw-modal-backdrop");
    if (existing) existing.remove();

    const backdrop = document.createElement("div");
    backdrop.className = "sw-modal-backdrop";
    const modal = document.createElement("div");
    modal.className = "sw-modal";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "sw-confirm-title");

    const title = document.createElement("h3");
    title.id = "sw-confirm-title";
    title.textContent = "Please confirm";
    const body = document.createElement("p");
    body.textContent = message;

    const actions = document.createElement("div");
    actions.className = "sw-modal-actions";
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "button button-quiet button-small";
    cancel.textContent = "Cancel";
    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.className = "button button-danger button-small";
    confirmBtn.textContent = "Confirm";

    const close = () => {
      backdrop.remove();
      document.removeEventListener("keydown", onKey);
    };
    const onKey = (e) => {
      if (e.key === "Escape") close();
    };
    cancel.addEventListener("click", close);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) close();
    });
    confirmBtn.addEventListener("click", () => {
      close();
      onConfirm();
    });
    document.addEventListener("keydown", onKey);

    actions.append(cancel, confirmBtn);
    modal.append(title, body, actions);
    backdrop.append(modal);
    document.body.append(backdrop);
    confirmBtn.focus();
  }

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-confirm]");
    if (!form || form.dataset.confirmed === "true") return;
    event.preventDefault();
    openConfirmModal(form.dataset.confirm, () => {
      form.dataset.confirmed = "true";
      form.submit();
    });
  });

  /* ---------- Password Visibility Toggle ---------- */
  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.getAttribute("aria-controls"));
      if (!input) return;
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      button.setAttribute("aria-pressed", String(visible));
      const label = visible ? "Hide password" : "Show password";
      button.setAttribute("aria-label", label);
      button.title = label;
    });
  });

  /* ---------- Dynamic Transaction Category Filter ---------- */
  document.addEventListener("change", (event) => {
    if (event.target.name !== "type" || !event.target.form) return;
    const categorySelect = event.target.form.querySelector("select[name='category_id']");
    if (!categorySelect) return;

    const options = JSON.parse(categorySelect.dataset.categoryOptions || "[]");
    const type = event.target.value;
    const previousValue = categorySelect.value;
    const matching = options.filter((option) => option.type === type);
    categorySelect.replaceChildren(new Option("Choose a category", "0"));
    for (const option of matching) {
      categorySelect.add(new Option(option.name, String(option.id)));
    }
    if (matching.some((option) => String(option.id) === previousValue)) {
      categorySelect.value = previousValue;
    }
  });

  /* ---------- Live Currency Symbol / Precision Preview on Forms ---------- */
  function initDynamicCurrencyFields() {
    document.querySelectorAll("select[data-currency-live]").forEach((select) => {
      const update = () => {
        const meta = currencyMeta[select.value];
        if (!meta) return;
        const symbolEl = document.querySelector("[data-currency-symbol]");
        const codeEl = document.querySelector("[data-currency-code-label]");
        const hintEl = document.querySelector("[data-currency-decimals-hint]");
        const amountInput = document.querySelector("[data-currency-amount-input]");
        if (symbolEl) symbolEl.textContent = meta.symbol;
        if (codeEl) codeEl.textContent = meta.code;
        if (hintEl) {
          const plural = meta.minor_units === 1 ? "" : "s";
          hintEl.textContent =
            meta.minor_units === 0
              ? `${meta.code} uses whole units (no decimal places).`
              : `Enter an amount using up to ${meta.minor_units} decimal place${plural}.`;
        }
        if (amountInput) {
          amountInput.placeholder =
            meta.minor_units === 0 ? "0" : `0.${"0".repeat(meta.minor_units)}`;
        }
      };
      select.addEventListener("change", update);
      update();
    });
  }

  /* ---------- Searchable Country & Currency Selects ---------- */
  function initRegionalControls() {
    document.querySelectorAll("[data-filter-select]").forEach((search) => {
      const select = document.getElementById(search.dataset.filterSelect);
      if (!select) return;
      const allOptions = [...select.options].map((opt) => ({
        value: opt.value,
        text: opt.textContent,
      }));
      search.addEventListener("input", () => {
        const query = search.value.trim().toLocaleLowerCase();
        const currentValue = select.value;
        const filtered = query
          ? allOptions.filter(
              (opt) =>
                opt.text.toLocaleLowerCase().includes(query) ||
                opt.value.toLocaleLowerCase().includes(query)
            )
          : allOptions;
        select.replaceChildren();
        if (!filtered.length) {
          const empty = new Option("No matching options", "");
          empty.disabled = true;
          select.add(empty);
          return;
        }
        for (const opt of filtered) {
          const node = new Option(opt.text, opt.value);
          if (opt.value === currentValue) node.selected = true;
          select.add(node);
        }
        if (!filtered.some((opt) => opt.value === currentValue)) {
          select.selectedIndex = 0;
          select.dispatchEvent(new Event("change", { bubbles: true }));
        }
      });
    });

    const countrySelect = document.querySelector("select[data-country-currency]");
    const currencySelect = document.querySelector("select[name='currency_code']");
    const preview = document.querySelector("[data-currency-preview]");
    if (!currencySelect) return;

    let mapping = {};
    if (countrySelect?.dataset.countryCurrency) {
      try {
        mapping = JSON.parse(countrySelect.dataset.countryCurrency);
      } catch {
        mapping = {};
      }
    }
    function updatePreview() {
      if (!preview) return;
      const meta = currencyMeta[currencySelect.value];
      const detail = meta
        ? `${meta.name} (${meta.code}) ${meta.symbol} · ${meta.minor_units} decimal${meta.minor_units === 1 ? "" : "s"}`
        : currencySelect.selectedOptions[0]?.textContent || currencySelect.value;
      preview.textContent = `New records will default to ${detail}. Existing records keep their recorded currency.`;
    }
    countrySelect?.addEventListener("change", () => {
      const suggested = mapping[countrySelect.value];
      if (suggested && [...currencySelect.options].some((option) => option.value === suggested)) {
        currencySelect.value = suggested;
      }
      updatePreview();
    });
    currencySelect.addEventListener("change", updatePreview);
    updatePreview();
  }

  /* ---------- Interactive Category Icon & Colour Picker ---------- */
  function initCategoryPicker() {
    const iconSelect = document.getElementById("icon");
    const colorInput = document.getElementById("color");
    const nameInput = document.getElementById("name");
    const previewIcon = document.querySelector("[data-picker-preview-icon]");
    const previewName = document.querySelector("[data-picker-preview-name]");
    if (!iconSelect && !colorInput) return;

    const updatePreview = () => {
      const color = colorInput?.value || "#6366f1";
      const icon = iconSelect?.value || "📦";
      if (previewIcon) {
        previewIcon.textContent = icon;
        previewIcon.style.background = `${color}28`;
        previewIcon.style.color = color;
      }
      if (previewName && nameInput) {
        previewName.textContent = nameInput.value.trim() || "Category preview";
      }
      document.querySelectorAll("[data-icon-choice]").forEach((btn) => {
        btn.classList.toggle("selected", btn.dataset.iconChoice === icon);
      });
      document.querySelectorAll("[data-swatch-color]").forEach((btn) => {
        btn.classList.toggle(
          "selected",
          btn.dataset.swatchColor.toLowerCase() === color.toLowerCase()
        );
      });
    };

    document.querySelectorAll("[data-icon-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (iconSelect) {
          iconSelect.value = btn.dataset.iconChoice;
          updatePreview();
        }
      });
    });
    document.querySelectorAll("[data-swatch-color]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (colorInput) {
          colorInput.value = btn.dataset.swatchColor;
          updatePreview();
        }
      });
    });
    iconSelect?.addEventListener("change", updatePreview);
    colorInput?.addEventListener("input", updatePreview);
    nameInput?.addEventListener("input", updatePreview);
    updatePreview();
  }

  /* ---------- SpendWise Offline Companion ---------- */
  function initCompanion() {
    const form = document.querySelector("[data-companion-form]");
    if (!form) return;
    const input = form.querySelector("textarea[name='question']");
    const output = document.querySelector("[data-companion-output]");
    const token = document.querySelector("meta[name='csrf-token']")?.content;
    const isThreadMode = output?.dataset.companionMode === "thread";

    function getActiveCurrency() {
      const selector = document.querySelector("[data-companion-currency]");
      if (selector?.value) return selector.value;
      const dashCurrency = document.getElementById("dashboard-currency");
      if (dashCurrency?.value) return dashCurrency.value;
      return form.dataset.defaultCurrency || "";
    }

    async function ask(question) {
      if (!question.trim()) return;
      const currencyCode = getActiveCurrency();
      const submitBtn = form.querySelector("button[type='submit']");
      submitBtn.disabled = true;

      if (!isThreadMode) {
        output.replaceChildren();
        const loading = document.createElement("p");
        loading.className = "companion-loading";
        loading.textContent = "Checking your saved records…";
        output.append(loading);
      }

      try {
        const response = await fetch("/companion/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": token },
          body: JSON.stringify({ question, currency_code: currencyCode }),
        });
        const result = await response.json();

        const answerWrap = isThreadMode ? document.createElement("div") : output;
        if (isThreadMode) {
          output.querySelector(".companion-intro")?.remove();
          const userBubble = document.createElement("div");
          userBubble.className = "companion-bubble-user";
          userBubble.textContent = question;
          output.append(userBubble);
          answerWrap.className = "companion-bubble-bot";
        } else {
          output.replaceChildren();
        }

        const answer = document.createElement("p");
        answer.className = "companion-answer";
        answer.textContent =
          result.answer || result.error || "The request could not be completed.";
        answerWrap.append(answer);

        if (result.basis) {
          const basis = document.createElement("details");
          basis.className = "companion-basis";
          const summary = document.createElement("summary");
          summary.textContent = `Data and rule used (${result.currency_code || currencyCode})`;
          const source = document.createElement("p");
          source.textContent = result.basis;
          basis.append(summary, source);
          answerWrap.append(basis);
        }

        if (isThreadMode) {
          output.append(answerWrap);
          output.scrollTop = output.scrollHeight;
        }
        output.classList.toggle("has-error", !response.ok);
      } catch {
        if (!isThreadMode) output.replaceChildren();
        const error = document.createElement("p");
        error.className = "companion-answer companion-error";
        error.textContent =
          "I couldn't reach the local SpendWise app. Check that it is running and try again.";
        output.append(error);
      } finally {
        submitBtn.disabled = false;
      }
    }

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const question = input.value;
      input.value = "";
      ask(question);
    });
    document.querySelectorAll("[data-companion-question]").forEach((button) => {
      button.addEventListener("click", () => {
        input.value = button.dataset.companionQuestion;
        ask(input.value);
      });
    });

    /* Meal-price helper form on Companion page */
    const mealForm = document.querySelector("[data-meal-helper-form]");
    mealForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      const prices = mealForm.querySelector("input[name='meal_prices']").value.trim();
      if (!prices) return;
      const currency = getActiveCurrency();
      const prompt = `I want to order food from a restaurant. Menu prices in ${currency}: ${prices}`;
      ask(prompt);
    });

    document.querySelector("[data-companion-expand]")?.addEventListener("click", (event) => {
      const card = document.querySelector(".companion-card");
      const expanded = card.classList.toggle("companion-expanded");
      document.body.classList.toggle("companion-modal-open", expanded && window.innerWidth <= 900);
      event.currentTarget.setAttribute("aria-expanded", String(expanded));
      const label = expanded ? "Collapse Companion panel" : "Expand Companion panel";
      event.currentTarget.setAttribute("aria-label", label);
      event.currentTarget.title = label;
    });
  }

  /* ---------- Chart Helpers & Colour Palette ---------- */
  const chartPalette = [
    "#10b981", "#6366f1", "#f43f5e", "#f59e0b", "#0ea5e9",
    "#8b5cf6", "#ec4899", "#14b8a6", "#f97316", "#84cc16",
  ];
  let dashboardChartInstances = [];
  let reportChartInstances = [];

  function makeCurrencyFormatter(data) {
    const currencyCode = data.currencyCode || "INR";
    const minorUnits = Number(data.minorUnits ?? 2);
    const formatter = new Intl.NumberFormat((data.currencyLocale || "en_IN").replaceAll("_", "-"), {
      style: "currency",
      currency: currencyCode,
      minimumFractionDigits: minorUnits,
      maximumFractionDigits: minorUnits,
    });
    return {
      minorUnits,
      fmt: (raw) => formatter.format((raw || 0) / 10 ** minorUnits),
    };
  }

  function chartColors() {
    const cs = getComputedStyle(root);
    return {
      grid: cs.getPropertyValue("--sw-chart-grid").trim() || "rgba(148,163,184,0.2)",
      label: cs.getPropertyValue("--sw-muted").trim() || "#64748b",
      surface: cs.getPropertyValue("--sw-surface").trim() || "#ffffff",
    };
  }

  function renderDashboardCharts() {
    dashboardChartInstances.forEach((c) => c.destroy());
    dashboardChartInstances = [];
    const dataNode = document.getElementById("dashboard-chart-data");
    if (!dataNode || !window.Chart) return;
    let data;
    try {
      data = JSON.parse(dataNode.textContent);
    } catch {
      return;
    }

    const { fmt } = makeCurrencyFormatter(data);
    const { grid, label, surface } = chartColors();
    const categoryColors =
      data.categoryColors?.length
        ? data.categoryColors.map((c, i) => (c === "#64748B" ? chartPalette[i % chartPalette.length] : c))
        : data.categoryLabels.map((_, i) => chartPalette[i % chartPalette.length]);

    const baseOptions = {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 420 },
      plugins: {
        legend: {
          labels: { color: label, usePointStyle: true, boxWidth: 9, padding: 14, font: { size: 12, weight: "600" } },
        },
        tooltip: {
          backgroundColor: "#0f172a",
          titleColor: "#f8fafc",
          bodyColor: "#e2e8f0",
          padding: 11,
          cornerRadius: 8,
          callbacks: {
            label: (ctx) => `${ctx.label || ctx.dataset.label}: ${fmt(ctx.raw)}`,
          },
        },
      },
    };

    const configs = [
      {
        id: "category-chart",
        empty: "category",
        values: data.categoryValues,
        config: {
          type: "doughnut",
          data: {
            labels: data.categoryLabels,
            datasets: [{ data: data.categoryValues, backgroundColor: categoryColors, borderColor: surface, borderWidth: 3, hoverOffset: 8 }],
          },
          options: { ...baseOptions, cutout: "66%" },
        },
      },
      {
        id: "cashflow-chart",
        empty: "cashflow",
        values: data.cashflowValues,
        config: {
          type: "bar",
          data: {
            labels: data.cashflowLabels,
            datasets: [{ label: "Amount", data: data.cashflowValues, backgroundColor: ["#10b981", "#f43f5e"], borderRadius: 9, maxBarThickness: 64 }],
          },
          options: {
            ...baseOptions,
            plugins: { ...baseOptions.plugins, legend: { display: false } },
            scales: {
              x: { grid: { display: false }, ticks: { color: label, font: { size: 12, weight: "600" } } },
              y: { beginAtZero: true, grid: { color: grid }, ticks: { color: label, callback: (v) => fmt(v) } },
            },
          },
        },
      },
      {
        id: "daily-chart",
        empty: "daily",
        values: data.dailyValues,
        config: {
          type: "line",
          data: {
            labels: data.dailyLabels,
            datasets: [
              {
                label: "Expenses",
                data: data.dailyValues,
                borderColor: "#6366f1",
                backgroundColor: "rgba(99, 102, 241, 0.14)",
                pointBackgroundColor: "#6366f1",
                pointBorderColor: surface,
                pointBorderWidth: 2,
                pointRadius: data.dailyValues.length > 45 ? 0 : 4,
                borderWidth: 2.5,
                fill: true,
                tension: 0.35,
              },
            ],
          },
          options: {
            ...baseOptions,
            plugins: { ...baseOptions.plugins, legend: { display: false } },
            scales: {
              x: { grid: { display: false }, ticks: { color: label, maxTicksLimit: 7 } },
              y: { beginAtZero: true, grid: { color: grid }, ticks: { color: label, callback: (v) => fmt(v) } },
            },
          },
        },
      },
      {
        id: "monthly-chart",
        empty: "monthly",
        values: data.monthlyValues,
        config: {
          type: "bar",
          data: {
            labels: data.monthlyLabels,
            datasets: [{ label: "Expenses", data: data.monthlyValues, backgroundColor: "#0ea5e9", borderRadius: 8, maxBarThickness: 46 }],
          },
          options: {
            ...baseOptions,
            plugins: { ...baseOptions.plugins, legend: { display: false } },
            scales: {
              x: { grid: { display: false }, ticks: { color: label } },
              y: { beginAtZero: true, grid: { color: grid }, ticks: { color: label, callback: (v) => fmt(v) } },
            },
          },
        },
      },
      {
        id: "comparison-chart",
        empty: "comparison",
        values: data.comparisonValues,
        config: {
          type: "bar",
          data: {
            labels: data.comparisonLabels,
            datasets: [
              {
                label: "Expenses",
                data: data.comparisonValues,
                backgroundColor: categoryColors.slice(0, data.comparisonValues.length),
                borderRadius: 7,
                maxBarThickness: 28,
              },
            ],
          },
          options: {
            ...baseOptions,
            indexAxis: "y",
            plugins: { ...baseOptions.plugins, legend: { display: false } },
            scales: {
              x: { beginAtZero: true, grid: { color: grid }, ticks: { color: label, callback: (v) => fmt(v) } },
              y: { grid: { display: false }, ticks: { color: label, font: { weight: "600" } } },
            },
          },
        },
      },
    ];

    for (const item of configs) {
      const canvas = document.getElementById(item.id);
      const empty = document.querySelector(`[data-chart-empty='${item.empty}']`);
      const hasData = item.values?.some((value) => value > 0);
      if (canvas) canvas.hidden = !hasData;
      if (empty) empty.hidden = Boolean(hasData);
      if (canvas && hasData) dashboardChartInstances.push(new Chart(canvas, item.config));
    }
  }

  function renderReportCharts() {
    reportChartInstances.forEach((c) => c.destroy());
    reportChartInstances = [];
    const dataNode = document.getElementById("reports-chart-data");
    if (!dataNode || !window.Chart) return;
    let data;
    try {
      data = JSON.parse(dataNode.textContent);
    } catch {
      return;
    }

    const { fmt } = makeCurrencyFormatter(data);
    const { grid, label, surface } = chartColors();
    const categoryColors = data.categoryColors.map((c, i) =>
      c === "#64748B" ? chartPalette[i % chartPalette.length] : c
    );

    const common = {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 420 },
      plugins: {
        legend: { labels: { color: label, usePointStyle: true, padding: 14, font: { size: 12, weight: "600" } } },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 11,
          cornerRadius: 8,
          callbacks: { label: (ctx) => `${ctx.dataset.label || ctx.label}: ${fmt(ctx.raw)}` },
        },
      },
    };

    const hasMonthly = data.monthlyIncome?.some((v) => v > 0) || data.monthlyExpenses?.some((v) => v > 0);
    const monthlyCanvas = document.getElementById("report-monthly-chart");
    const monthlyEmpty = document.querySelector("[data-chart-empty='report-monthly']");
    if (monthlyCanvas) monthlyCanvas.hidden = !hasMonthly;
    if (monthlyEmpty) monthlyEmpty.hidden = Boolean(hasMonthly);
    if (monthlyCanvas && hasMonthly) {
      reportChartInstances.push(
        new Chart(monthlyCanvas, {
          type: "bar",
          data: {
            labels: data.monthlyLabels,
            datasets: [
              { label: "Income", data: data.monthlyIncome, backgroundColor: "#10b981", borderRadius: 7, maxBarThickness: 32 },
              { label: "Expenses", data: data.monthlyExpenses, backgroundColor: "#f43f5e", borderRadius: 7, maxBarThickness: 32 },
            ],
          },
          options: {
            ...common,
            scales: {
              x: { grid: { display: false }, ticks: { color: label } },
              y: { beginAtZero: true, grid: { color: grid }, ticks: { color: label, callback: (v) => fmt(v) } },
            },
          },
        })
      );
    }

    const hasCat = data.categoryValues?.some((v) => v > 0);
    const catCanvas = document.getElementById("report-category-chart");
    const catEmpty = document.querySelector("[data-chart-empty='report-category']");
    if (catCanvas) catCanvas.hidden = !hasCat;
    if (catEmpty) catEmpty.hidden = Boolean(hasCat);
    if (catCanvas && hasCat) {
      reportChartInstances.push(
        new Chart(catCanvas, {
          type: "doughnut",
          data: {
            labels: data.categoryLabels,
            datasets: [{ data: data.categoryValues, backgroundColor: categoryColors, borderColor: surface, borderWidth: 3, hoverOffset: 8 }],
          },
          options: { ...common, cutout: "64%" },
        })
      );
    }

    const hasDaily = data.dailyValues?.some((v) => v > 0);
    const dailyCanvas = document.getElementById("report-daily-chart");
    const dailyEmpty = document.querySelector("[data-chart-empty='report-daily']");
    if (dailyCanvas) dailyCanvas.hidden = !hasDaily;
    if (dailyEmpty) dailyEmpty.hidden = Boolean(hasDaily);
    if (dailyCanvas && hasDaily) {
      reportChartInstances.push(
        new Chart(dailyCanvas, {
          type: "line",
          data: {
            labels: data.dailyLabels,
            datasets: [
              {
                label: "Daily spending",
                data: data.dailyValues,
                borderColor: "#8b5cf6",
                backgroundColor: "rgba(139, 92, 246, 0.14)",
                pointRadius: data.dailyValues.length > 45 ? 0 : 3.5,
                borderWidth: 2.5,
                fill: true,
                tension: 0.35,
              },
            ],
          },
          options: {
            ...common,
            plugins: { ...common.plugins, legend: { display: false } },
            scales: {
              x: { grid: { display: false }, ticks: { color: label, maxTicksLimit: 8 } },
              y: { beginAtZero: true, grid: { color: grid }, ticks: { color: label, callback: (v) => fmt(v) } },
            },
          },
        })
      );
    }
  }

  window.addEventListener("spendwise:theme-change", () => {
    renderDashboardCharts();
    renderReportCharts();
  });

  /* ---------- Guided Onboarding Tour ---------- */
  function initTour() {
    const layer = document.querySelector("[data-tour-layer]");
    if (!layer) return;
    const welcome = layer.querySelector("[data-tour-welcome]");
    const tooltip = layer.querySelector("[data-tour-tooltip]");
    const title = tooltip.querySelector("[data-tour-title]");
    const copy = tooltip.querySelector("[data-tour-copy]");
    const count = tooltip.querySelector("[data-tour-count]");
    const steps = [
      { selector: "[data-tour='dashboard']", title: "Your financial overview", copy: "See real totals, spending trends, category breakdowns, and your budget pulse. Switch the date range or currency anytime." },
      { selector: "[data-tour='summary']", title: "Income, expenses & net flow", copy: "These cards come strictly from transactions recorded in the selected currency. SpendWise never silently mixes currencies." },
      { selector: "[data-tour='quick-add']", title: "Add in a few taps", copy: "Use Quick Expense for a fast daily entry, or Add Transaction to record income, notes, or another currency." },
      { selector: "[data-tour='history']", title: "Search, filter & export", copy: "Open Transactions to search notes, filter by date, type, category, payment method, or currency, and export to CSV." },
      { selector: "[data-tour='categories']", title: "Customize your categories", copy: "Create custom categories with icons and colours. Archive old categories safely without losing any history." },
      { selector: "[data-tour='budgets']", title: "Budgets & savings goals", copy: "Track monthly overall and category budgets alongside your dedicated Savings Goals in each currency." },
      { selector: "[data-tour='companion']", title: "SpendWise Companion", copy: "Your offline, deterministic money helper analyzes your saved records with clear rules — no AI or external APIs. Restart this tour anytime in Settings." },
    ];
    let index = 0;
    let activeTarget = null;
    const csrfToken = document.querySelector("meta[name='csrf-token']")?.content;

    function visibleTarget(selector) {
      return [...document.querySelectorAll(selector)].find((el) => el.getClientRects().length);
    }

    function positionTooltip() {
      if (!activeTarget || window.innerWidth <= 900) return;
      const rect = activeTarget.getBoundingClientRect();
      const tRect = tooltip.getBoundingClientRect();
      const left = Math.max(16, Math.min(window.innerWidth - tRect.width - 16, rect.left + rect.width / 2 - tRect.width / 2));
      const below = rect.bottom + tRect.height + 18 < window.innerHeight;
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${below ? rect.bottom + 14 : Math.max(16, rect.top - tRect.height - 14)}px`;
    }

    function showStep(nextIndex) {
      index = Math.max(0, Math.min(nextIndex, steps.length - 1));
      activeTarget?.classList.remove("tour-target-active");
      document.querySelector(".sidebar")?.classList.remove("tour-parent-active");
      const step = steps[index];
      activeTarget = visibleTarget(step.selector);
      if (!activeTarget) {
        if (nextIndex < steps.length - 1) showStep(nextIndex + 1);
        return;
      }
      activeTarget.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      activeTarget.classList.add("tour-target-active");
      if (activeTarget.closest(".sidebar")) document.querySelector(".sidebar")?.classList.add("tour-parent-active");
      welcome.hidden = true;
      tooltip.hidden = false;
      title.textContent = step.title;
      copy.textContent = step.copy;
      count.textContent = `${index + 1} of ${steps.length}`;
      tooltip.querySelector("[data-tour-back]").disabled = index === 0;
      tooltip.querySelector("[data-tour-next]").hidden = index === steps.length - 1;
      tooltip.querySelector("[data-tour-done]").hidden = index !== steps.length - 1;
      layer.classList.add("tour-active");
      document.body.classList.add("tour-running");
      requestAnimationFrame(positionTooltip);
      tooltip.querySelector("[data-tour-next]:not([hidden]), [data-tour-done]:not([hidden])")?.focus();
    }

    async function finishTour() {
      try {
        const response = await fetch("/onboarding/complete", {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
        });
        if (!response.ok) throw new Error("Could not save tour status");
        activeTarget?.classList.remove("tour-target-active");
        document.querySelector(".sidebar")?.classList.remove("tour-parent-active");
        document.body.classList.remove("tour-running");
        layer.remove();
      } catch {
        copy.textContent = "I couldn't save your tour progress. Check the local app connection and try again.";
      }
    }

    layer.hidden = false;
    layer.querySelector("[data-tour-start]")?.focus();
    layer.querySelector("[data-tour-start]")?.addEventListener("click", () => showStep(0));
    layer.querySelectorAll("[data-tour-skip]").forEach((btn) => btn.addEventListener("click", finishTour));
    tooltip.querySelector("[data-tour-next]")?.addEventListener("click", () => showStep(index + 1));
    tooltip.querySelector("[data-tour-back]")?.addEventListener("click", () => showStep(index - 1));
    tooltip.querySelector("[data-tour-done]")?.addEventListener("click", finishTour);
    document.addEventListener("keydown", (event) => {
      if (layer.hidden) return;
      if (event.key === "Escape") finishTour();
      if (!tooltip.hidden && event.key === "ArrowRight") showStep(index + 1);
      if (!tooltip.hidden && event.key === "ArrowLeft" && index > 0) showStep(index - 1);
      if (event.key === "Tab") {
        const activeDialog = welcome.hidden ? tooltip : welcome;
        const focusable = [...activeDialog.querySelectorAll("button:not([hidden]):not([disabled])")];
        const first = focusable[0];
        const last = focusable.at(-1);
        if (event.shiftKey && (document.activeElement === first || !activeDialog.contains(document.activeElement))) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && (document.activeElement === last || !activeDialog.contains(document.activeElement))) {
          event.preventDefault();
          first?.focus();
        }
      }
    });
    window.addEventListener("resize", positionTooltip);
    window.addEventListener("scroll", positionTooltip, { passive: true });
  }

  initMobileDrawer();
  initRegionalControls();
  initDynamicCurrencyFields();
  initCategoryPicker();
  initCompanion();
  renderDashboardCharts();
  renderReportCharts();
  initTour();
})();
