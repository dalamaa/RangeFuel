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

  function shortDate(value) {
    if (!value) return "—";
    return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(value));
  }

  function freshnessTime(value) {
    if (!value) return "—";
    return new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", timeZoneName: "short" }).format(new Date(value));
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
    const stale = data.status === "stale" || data.status === "replay";
    $("#status-dot").classList.toggle("is-stale", stale);
    $("#freshness").textContent = data.is_replay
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

  function render(data) {
    state.data = data;
    renderRange(data);
    renderTargets(data);
    renderEvidence(data);
    updateStatus(data);
    $("#explanation").textContent = data.explanation;
    const entry = $("#entry-price");
    if (document.activeElement !== entry) entry.value = number(data.entry).toFixed(number(data.entry) >= 1 ? 2 : 5);
    if (data.stop != null && document.activeElement !== $("#stop-price")) $("#stop-price").value = data.stop;
    const stopError = $("#stop-error");
    stopError.hidden = !data.stop_error;
    stopError.textContent = data.stop_error || "";
    $("#replay-button").textContent = data.is_replay ? "Return to live data ↗" : "Load historical replay ↗";
    $("#replay-button").dataset.mode = data.is_replay ? "live" : "replay";
  }

  function toast(message) {
    const element = $("#toast");
    element.textContent = message;
    element.classList.add("is-visible");
    window.clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(() => element.classList.remove("is-visible"), 4500);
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
    state.asset = event.target.value;
    $("#entry-price").value = "";
    $("#stop-price").value = "";
    loadDashboard();
  });

  $$(".reference-button").forEach((button) => button.addEventListener("click", () => {
    state.reference = Number(button.dataset.reference);
    $$(".reference-button").forEach((item) => item.classList.toggle("is-active", item === button));
    queueLoad();
  }));

  $$(".direction-button").forEach((button) => button.addEventListener("click", () => {
    state.direction = button.dataset.direction;
    updateTargetDirectionCopy();
    $$(".direction-button").forEach((item) => {
      const active = item === button;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-pressed", active ? "true" : "false");
    });
    queueLoad();
  }));

  [$("#entry-price"), $("#stop-price")].forEach((input) => input.addEventListener("input", queueLoad));
  $("#replay-button").addEventListener("click", () => {
    state.mode = $("#replay-button").dataset.mode || "replay";
    loadDashboard();
  });
  loadDashboard();
})();
