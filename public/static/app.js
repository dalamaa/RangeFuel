(() => {
  const state = {
    asset: "gold",
    direction: "buy",
    mode: "live",
    reference: 7,
    data: null,
    timer: null,
    toastTimer: null,
    needleFrame: null,
    needleVisualAngle: null,
    demoId: null,
    demoIndex: 0,
    demoScenarios: [],
  };
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];

  function number(value, fallback = 0) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function price(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    const amount = number(value);
    const decimals = Math.abs(amount) >= 1 ? 2 : 5;
    return "$" + amount.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  function distance(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    const amount = number(value);
    const decimals = Math.abs(amount) >= 1 ? 2 : 5;
    return (amount >= 0 ? "+" : "−") + "$" + Math.abs(amount).toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  function percent(value, decimals = 1) {
    return number(value).toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) + "%";
  }

  function percentageValue(value) {
    return number(value).toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }

  function ratio(value) {
    if (value == null || !Number.isFinite(Number(value))) return "No positive reward";
    return number(value).toFixed(2) + ":1";
  }

  function shortDate(value) {
    if (!value) return "—";
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(value));
  }

  function freshnessTime(value) {
    if (!value) return "—";
    return new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", timeZoneName: "short" }).format(new Date(value));
  }

  function utcDateTime(value) {
    if (!value) return "—";
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC", timeZoneName: "short" }).format(new Date(value));
  }

  function elapsed(hours) {
    if (hours == null || !Number.isFinite(Number(hours))) return "—";
    const value = number(hours);
    if (value < 1) return Math.round(value * 60) + " min after";
    return value.toFixed(1) + " hr after";
  }

  function statusFor(consumption) {
    if (consumption < 50) return { level: "plenty", color: "#45d69b", label: "Plenty of fuel", copy: "Today's range is still well below its typical daily range." };
    if (consumption < 80) return { level: "running-down", color: "#c6d65b", label: "Fuel running down", copy: "Today's range is using a meaningful part of its typical daily movement." };
    if (consumption < 90) return { level: "low", color: "#f2c45c", label: "Low fuel", copy: "Today's range is approaching its typical daily range." };
    if (consumption < 100) return { level: "nearly-empty", color: "#ff9459", label: "Nearly empty", copy: "Most of today's typical daily range has already been used." };
    if (consumption < 120) return { level: "reserve", color: "#ff625b", label: "Running on reserve", copy: "Today's price range has already exceeded its typical daily range." };
    return { level: "beyond-reserve", color: "#c74250", label: "Beyond reserve", copy: "Today's price range is well beyond its typical daily range." };
  }

  function updateStatus(data) {
    const stale = data.status === "stale" || data.status === "replay" || data.is_demo;
    $("#status-dot").classList.toggle("is-stale", stale);
    $("#freshness").textContent = data.is_demo
      ? "Historical Demo · " + utcDateTime(data.price_timestamp)
      : data.is_replay
      ? "Replay · " + shortDate(data.price_timestamp)
      : (data.status === "stale" ? "Stored" : "Live") + " · " + freshnessTime(data.fetched_at);
    if (data.status === "stale") toast(data.stale_reason || "Showing stored market data.");
  }

  function animateNeedle(consumption) {
    const needle = $("#gauge-needle");
    if (!needle) return;
    const visual = Math.max(0, Math.min(120, consumption));
    const targetAngle = -90 + (visual / 120) * 180;
    const startAngle = state.needleVisualAngle == null ? -90 : state.needleVisualAngle;
    window.cancelAnimationFrame(state.needleFrame);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      needle.style.transform = "rotate(" + targetAngle + "deg)";
      state.needleVisualAngle = targetAngle;
      return;
    }
    const startedAt = performance.now();
    const duration = 820;
    const step = (now) => {
      const progress = Math.min(1, (now - startedAt) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const angle = startAngle + (targetAngle - startAngle) * eased;
      needle.style.transform = "rotate(" + angle + "deg)";
      state.needleVisualAngle = angle;
      if (progress < 1) state.needleFrame = window.requestAnimationFrame(step);
    };
    state.needleFrame = window.requestAnimationFrame(step);
  }

  function renderRange(data) {
    const analysis = data.analysis;
    const consumption = number(analysis.range_consumption_pct);
    const status = statusFor(consumption);
    const remainingFuel = Math.max(0, 100 - consumption);
    const panel = $(".gauge-panel");
    panel.dataset.level = status.level;
    panel.style.setProperty("--gauge-color", status.color);
    $("#current-price").textContent = price(analysis.current_price);
    $("#consumption").textContent = percentageValue(Math.max(0, consumption));
    $("#fuel-status").textContent = status.label + " · " + percentageValue(remainingFuel) + "% left";
    $("#fuel-status").title = status.copy;
    $("#gauge-summary").textContent = "Compared with the " + data.reference_days + "-day average";
    $("#fuel-remaining").textContent = percentageValue(remainingFuel) + "%";
    $("#session-high").textContent = price(analysis.session_high);
    $("#session-low").textContent = price(analysis.session_low);
    $("#observed-range").textContent = price(analysis.observed_range);
    $("#atr-reference").textContent = price(analysis.historical_atr);
    $("#remaining").textContent = analysis.remaining_range_allowance > 0 ? price(analysis.remaining_range_allowance) : "None";
    $("#range-exceeded").textContent = analysis.remaining_range_allowance < 0 ? distance(Math.abs(analysis.remaining_range_allowance)) : "None";
    animateNeedle(consumption);
    $("#fuel-gauge-svg").setAttribute("aria-label", percentageValue(Math.max(0, consumption)) + " percent of the typical daily move already covered. " + status.label + ".");
  }

  function updateTargetDirectionCopy() {
    $("#targets-intro").textContent = state.direction === "buy"
      ? "Buy targets are measured from today's low."
      : "Sell targets are measured from today's high.";
  }

  function targetName(rangePct) {
    if (rangePct < 100) return "Conservative reference";
    if (rangePct === 100) return "Standard reference";
    return "Extended reference";
  }

  function renderTargets(data) {
    updateTargetDirectionCopy();
    const list = $("#target-list");
    if (!data.targets.length) {
      list.innerHTML = "<div class='target-empty'>Target references are unavailable until enough completed daily candles are loaded.</div>";
      return;
    }
    const directionLabel = state.direction === "buy" ? "Buy" : "Sell";
    const boundaryLabel = state.direction === "buy" ? "Projected upper boundary" : "Projected lower boundary";
    const boundary = state.direction === "buy" ? data.analysis.projected_upper_boundary : data.analysis.projected_lower_boundary;
    list.innerHTML = data.targets.map((target) => {
      const targetAhead = target.target_ahead;
      const dotClass = target.range_pct === 100 ? "standard" : target.range_pct > 100 ? "extended" : "";
      const statusClass = targetAhead ? "" : "is-behind";
      const entryDistance = targetAhead ? distance(target.directional_distance) : "Not available";
      const exceededNote = targetAhead ? "" : "<small>Already exceeded · " + distance(target.directional_distance) + "</small>";
      const currentDistance = distance(target.from_current_price);
      return "<details class='target-row " + (target.range_pct === 100 ? "is-standard" : "") + "'>" +
        "<summary class='target-summary'>" +
          "<span class='target-range'><span class='target-dot " + dotClass + "'></span><span><strong>" + target.range_pct + "%</strong><small>" + targetName(target.range_pct) + "</small></span></span>" +
          "<span class='target-number'>" + price(target.target_price) + "</span>" +
          "<span class='target-distance " + statusClass + "'>" + entryDistance + exceededNote + "</span>" +
          "<span class='target-chevron' aria-hidden='true'>+</span>" +
        "</summary>" +
        "<div class='target-detail'>" +
          "<div><span>From current price</span><strong>" + currentDistance + "</strong></div>" +
          "<div><span>From planned entry</span><strong class='" + (targetAhead ? "" : "is-behind") + "'>" + entryDistance + "</strong></div>" +
          "<div><span>Reference distance</span><strong>" + price(target.reference_range) + "</strong></div>" +
          "<p class='target-detail-note'>" + boundaryLabel + " is " + price(boundary) + ". This " + target.range_pct + "% " + directionLabel.toLowerCase() + " reference is a planning distance, not a guaranteed limit.</p>" +
        "</div>" +
      "</details>";
    }).join("");
  }

  function renderEvidence(data) {
    const body = $("#evidence-body");
    body.innerHTML = (data.evidence || []).map((row) => "<tr>" +
      "<td>" + row.asset + "</td><td>" + percent(row.target_hit_rate_pct) + "</td><td>" + percent(row.baseline_pct) + "</td>" +
      "<td class='positive'>+" + number(row.delta_pp).toFixed(1) + " pp <small>(CI +" + number(row.delta_ci_low_pp).toFixed(1) + ")</small></td>" +
      "<td>" + number(row.eligible_count).toLocaleString() + " / " + number(row.event_count).toLocaleString() + "</td><td>" + percent(row.overshoot_pct) + "</td>" +
    "</tr>").join("");
  }

  function setDirection(direction) {
    state.direction = direction;
    updateTargetDirectionCopy();
    $$(".direction-button").forEach((button) => {
      const active = button.dataset.direction === direction;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function renderDemoTabs() {
    const tabs = $("#demo-tabs");
    tabs.innerHTML = "";
    state.demoScenarios.forEach((scenario, index) => {
      const button = document.createElement("button");
      button.className = "demo-tab";
      button.type = "button";
      button.role = "tab";
      button.dataset.scenarioId = scenario.id;
      button.setAttribute("aria-selected", scenario.id === state.demoId ? "true" : "false");
      button.setAttribute("aria-controls", "demo-scenario-title");
      button.tabIndex = scenario.id === state.demoId ? 0 : -1;
      button.textContent = scenario.tab_label;
      button.addEventListener("click", () => loadDemoScenario(scenario.id, false, true));
      button.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        const nextIndex = (index + (event.key === "ArrowRight" ? 1 : -1) + state.demoScenarios.length) % state.demoScenarios.length;
        const next = state.demoScenarios[nextIndex];
        loadDemoScenario(next.id, false, true).then(() => $("#demo-tabs").querySelector(`[data-scenario-id="${next.id}"]`)?.focus());
      });
      tabs.appendChild(button);
    });
  }

  function renderOutcomeValue(valueSelector, timeSelector, result, label) {
    const value = $(valueSelector);
    const time = $(timeSelector);
    if (!result) {
      value.textContent = "Not set";
      time.textContent = "No illustrative level";
      return;
    }
    value.textContent = result.reached ? "Reached" : "Not reached";
    time.textContent = price(result.price) + (result.reached ? " · " + elapsed(result.hours) : " · within 24h");
    value.title = label + " at " + price(result.price);
  }

  function renderDemoPath(outcome) {
    const original = outcome.original_take_profit;
    const typical = outcome.typical_target;
    const reversal = outcome.reversal_after_typical_target;
    if (reversal && reversal.reached) return { label: "Reversed after typical target", detail: elapsed(reversal.hours) };
    if (original && original.reached) return { label: "Original target reached", detail: elapsed(original.hours) };
    if (typical && typical.reached) return { label: "Typical target only", detail: elapsed(typical.hours) };
    return { label: "Neither target reached", detail: "within 24h" };
  }

  function renderDemo(data) {
    const demo = data.demo;
    if (!demo) return;
    const plan = demo.plan || {};
    const rangefuel = demo.rangefuel || {};
    $("#demo-section").hidden = false;
    $("#demo-asset").textContent = demo.asset_name;
    $("#demo-timestamp").textContent = utcDateTime(demo.event_timestamp);
    $("#demo-direction").textContent = demo.direction === "buy" ? "Illustrative Buy" : "Illustrative Sell";
    $("#demo-scenario-title").textContent = demo.title;
    $("#demo-scenario-description").textContent = demo.description;
    $("#demo-plan-direction").textContent = demo.direction === "buy" ? "Buy" : "Sell";
    $("#demo-plan-entry").textContent = price(plan.entry);
    $("#demo-plan-take-profit").textContent = price(plan.intended_take_profit);
    $("#demo-plan-stop").textContent = price(plan.intended_stop_loss);
    $("#demo-plan-reward-risk").textContent = ratio(plan.planned_reward_risk);
    $("#demo-plan-note").textContent = "Plan assumes a " + percentageValue(number(plan.target_multiple) * 100) + "% typical-move take-profit and a " + percentageValue(number(plan.stop_multiple) * 100) + "% typical-move stop distance.";
    $("#demo-fuel-used").textContent = percentageValue(rangefuel.fuel_used_pct) + "%";
    $("#demo-fuel-remaining").textContent = percentageValue(rangefuel.fuel_remaining_pct) + "%";
    const typicalDistance = number(rangefuel.typical_target_distance, NaN);
    $("#demo-typical-distance").textContent = Number.isFinite(typicalDistance)
      ? distance(typicalDistance) + (rangefuel.typical_target_ahead ? "" : " · behind entry")
      : "Unavailable";
    $("#demo-typical-reward-risk").textContent = ratio(rangefuel.typical_reward_risk);
    $("#demo-original-move").textContent = percentageValue(rangefuel.original_target_required_pct) + "%";
    $("#demo-implication").textContent = demo.implication || "RangeFuel compares the hypothetical plan with the typical directional target available at this historical timestamp.";
    $$(".demo-tab").forEach((tab) => {
      const active = tab.dataset.scenarioId === demo.id;
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.tabIndex = active ? 0 : -1;
    });
    const revealButton = $("#demo-reveal-button");
    revealButton.disabled = demo.revealed;
    revealButton.textContent = demo.revealed ? "Outcome revealed" : "Reveal what happened →";
    const outcome = $("#demo-outcome");
    outcome.hidden = !demo.revealed;
    if (!demo.revealed || !demo.outcome) return;

    $("#demo-window").textContent = demo.window;
    $("#demo-lesson").textContent = demo.lesson;
    renderOutcomeValue("#demo-original-target", "#demo-original-target-time", demo.outcome.original_take_profit, "Original take-profit");
    renderOutcomeValue("#demo-typical-target", "#demo-typical-target-time", demo.outcome.typical_target, "Typical target");
    renderOutcomeValue("#demo-stop", "#demo-stop-time", demo.outcome.stop, "Stop");
    const path = renderDemoPath(demo.outcome);
    $("#demo-path").textContent = path.label;
    $("#demo-path-time").textContent = path.detail;
    $("#demo-movement").textContent = "+" + price(demo.outcome.max_favorable_move) + " / −" + price(demo.outcome.max_adverse_move);
    const ambiguous = demo.outcome.ambiguous_events || [];
    $("#demo-ambiguity").textContent = ambiguous.length
      ? "Ambiguous order: " + ambiguous.join("; ") + " crossed in the same 5-minute candle. Their intrabar order is unknown."
      : "First-crossing times use cached 5-minute candles; order inside one candle is unknown.";
  }

  function render(data) {
    state.data = data;
    if (data.is_demo) {
      $("#asset-selector").value = data.asset.key;
      setDirection(data.direction);
    }
    renderRange(data);
    renderTargets(data);
    renderEvidence(data);
    updateStatus(data);
    renderDemo(data);
    $("#explanation").textContent = data.explanation;
    const entry = $("#entry-price");
    if (document.activeElement !== entry) entry.value = number(data.entry).toFixed(number(data.entry) >= 1 ? 2 : 5);
    if (data.stop != null && document.activeElement !== $("#stop-price")) $("#stop-price").value = data.stop;
    if (data.is_demo && data.stop == null && document.activeElement !== $("#stop-price")) $("#stop-price").value = "";
    const stopError = $("#stop-error");
    stopError.hidden = !data.stop_error;
    stopError.textContent = data.stop_error || "";
    $("#replay-button").textContent = data.is_demo ? "Return to live market ↗" : data.is_replay ? "Return to live data ↗" : "Load historical replay ↗";
    $("#replay-button").dataset.mode = data.is_replay ? "live" : "replay";
  }

  function toast(message) {
    const element = $("#toast");
    element.textContent = message;
    element.classList.add("is-visible");
    window.clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(() => element.classList.remove("is-visible"), 4500);
  }

  async function loadDemoIndex() {
    const response = await fetch("/api/demo/scenarios", { headers: { Accept: "application/json" } });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The historical demo is unavailable.");
    state.demoScenarios = data.scenarios || [];
    if (!state.demoScenarios.length) throw new Error("The historical demo has no scenarios.");
    renderDemoTabs();
  }

  async function loadDemoScenario(scenarioId, reveal = false, shouldScroll = false) {
    state.demoId = scenarioId;
    state.mode = "demo";
    const scenario = state.demoScenarios.find((item) => item.id === scenarioId);
    if (scenario) setDirection(scenario.direction);
    renderDemoTabs();
    $("#demo-section").hidden = false;
    $("#freshness").textContent = "Loading historical demo…";
    try {
      const query = reveal ? "?reveal=1" : "";
      const response = await fetch("/api/demo/scenarios/" + encodeURIComponent(scenarioId) + query, { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "The historical demo is unavailable.");
      render(data);
      if (shouldScroll) $("#demo-section").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      toast(error.message);
    }
  }

  async function startDemo() {
    try {
      if (!state.demoScenarios.length) await loadDemoIndex();
      const scenario = state.demoScenarios[state.demoIndex] || state.demoScenarios[0];
      await loadDemoScenario(scenario.id, false, true);
    } catch (error) {
      toast(error.message);
    }
  }

  async function revealDemo() {
    if (!state.demoId) return;
    await loadDemoScenario(state.demoId, true, false);
  }

  async function nextDemoScenario() {
    if (!state.demoScenarios.length) return;
    state.demoIndex = (state.demoScenarios.findIndex((scenario) => scenario.id === state.demoId) + 1) % state.demoScenarios.length;
    await loadDemoScenario(state.demoScenarios[state.demoIndex].id, false, true);
  }

  function returnToLive() {
    state.demoId = null;
    state.mode = "live";
    $("#demo-section").hidden = true;
    loadDashboard();
    $("#dashboard").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function loadDashboard() {
    const query = new URLSearchParams({ asset: state.asset, direction: state.direction, mode: state.mode, reference: state.reference });
    const entry = $("#entry-price").value;
    const stop = $("#stop-price").value;
    if (entry) query.set("entry", entry);
    if (stop) query.set("stop", stop);
    $("#freshness").textContent = state.mode === "replay" ? "Loading replay…" : "Refreshing CoinGecko…";
    try {
      const response = await fetch("/api/dashboard?" + query.toString(), { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Market data is unavailable.");
      render(data);
    } catch (error) {
      toast(error.message);
      $("#freshness").textContent = "Data unavailable";
    }
  }

  function queueLoad() {
    window.clearTimeout(state.timer);
    state.timer = window.setTimeout(loadDashboard, 280);
  }

  $("#asset-selector").addEventListener("change", (event) => {
    if (state.demoId) {
      state.demoId = null;
      $("#demo-section").hidden = true;
    }
    state.asset = event.target.value;
    state.mode = "live";
    $("#entry-price").value = "";
    $("#stop-price").value = "";
    loadDashboard();
  });

  $$(".reference-button").forEach((button) => button.addEventListener("click", () => {
    if (state.demoId) {
      state.demoId = null;
      state.mode = "live";
      $("#demo-section").hidden = true;
    }
    state.reference = Number(button.dataset.reference);
    $$(".reference-button").forEach((item) => item.classList.toggle("is-active", item === button));
    queueLoad();
  }));

  $$(".direction-button").forEach((button) => button.addEventListener("click", () => {
    if (state.demoId) {
      state.demoId = null;
      $("#demo-section").hidden = true;
      state.mode = "live";
    }
    setDirection(button.dataset.direction);
    queueLoad();
  }));

  [$("#entry-price"), $("#stop-price")].forEach((input) => input.addEventListener("input", () => {
    if (!state.demoId) queueLoad();
  }));
  $("#replay-button").addEventListener("click", () => {
    if (state.demoId) {
      returnToLive();
      return;
    }
    state.mode = $("#replay-button").dataset.mode || "replay";
    loadDashboard();
  });
  $("#demo-button").addEventListener("click", startDemo);
  $("#demo-nav-link").addEventListener("click", (event) => {
    event.preventDefault();
    startDemo();
  });
  $("#live-market-button").addEventListener("click", returnToLive);
  $("#demo-live-button").addEventListener("click", returnToLive);
  $("#demo-reveal-button").addEventListener("click", revealDemo);
  $("#demo-next-button").addEventListener("click", nextDemoScenario);
  loadDashboard();
})();
