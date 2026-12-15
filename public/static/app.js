(() => {
  const state = {
    asset: "gold",
    direction: "buy",
    mode: "live",
    reference: 7,
    data: null,
    timer: null,
    toastTimer: null,
    needleFrames: { buy: null, sell: null },
    needleVisualAngles: { buy: null, sell: null },
    demoId: null,
    demoIndex: 0,
    demoScenarios: [],
    demoRequestId: 0,
    demoChartWindow: "focused",
  };
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];
  const isDemoPage = document.body.dataset.page === "demo";

  function number(value, fallback = 0) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function price(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    const amount = number(value);
    const decimals = 2;
    return "$" + amount.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  }

  function distance(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    const amount = number(value);
    const decimals = 2;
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
    const statusDot = $("#status-dot");
    const freshness = $("#freshness");
    if (statusDot) statusDot.classList.toggle("is-stale", stale);
    if (freshness) freshness.textContent = data.is_demo
      ? "Historical Demo · " + utcDateTime(data.price_timestamp)
      : data.is_replay
      ? "Replay · " + shortDate(data.price_timestamp)
      : (data.status === "stale" ? "Stored" : "Live") + " · " + freshnessTime(data.fetched_at);
    if (data.status === "stale") toast(data.stale_reason || "Showing stored market data.");
    updateSourceLabel(data);
  }

  function updateSourceLabel(data) {
    const label = $("#source-label");
    if (!label) return;
    if (data.is_demo) {
      label.textContent = "Real historical CoinGecko market data · " + utcDateTime(data.price_timestamp) + ".";
    } else if (data.is_replay) {
      label.textContent = "Historical replay from CoinGecko market data · " + utcDateTime(data.price_timestamp) + ".";
    } else if (data.status === "stale") {
      label.textContent = "Saved market data from " + utcDateTime(data.price_timestamp) + " · not live.";
    } else {
      label.textContent = "Live price and historical candles: CoinGecko Onchain API.";
    }
  }

  function directionalStatus(remaining, targetReached) {
    if (targetReached || remaining <= 0) return { level: "empty", color: "#ff625b", label: "At target reference", copy: "The suggested target is at or behind the current price. Further movement remains possible." };
    if (remaining >= 50) return { level: "plenty", color: "#45d69b", label: "Plenty of fuel", copy: "The selected direction still has substantial distance to its suggested TP." };
    if (remaining > 20) return { level: "running-down", color: "#f2c45c", label: "Fuel running down", copy: "The selected direction has a moderate distance left to its suggested TP." };
    return { level: "low", color: "#ff9459", label: "Low fuel", copy: "Only a short distance remains to the suggested TP in this direction." };
  }

  function directionalNeedleAngle(remaining) {
    const visual = Math.max(0, Math.min(100, number(remaining)));
    return -90 + (visual / 100) * 180;
  }

  function animateDirectionalNeedle(direction, remaining) {
    const key = direction + "-fuel";
    const needle = $("#" + key.replace("-fuel", "") + "-gauge-needle");
    if (!needle) return;
    const targetAngle = directionalNeedleAngle(remaining);
    const startAngle = state.needleVisualAngles[direction] == null ? -90 : state.needleVisualAngles[direction];
    window.cancelAnimationFrame(state.needleFrames[direction]);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      needle.style.transform = "rotate(" + targetAngle + "deg)";
      state.needleVisualAngles[direction] = targetAngle;
      return;
    }
    const startedAt = performance.now();
    const duration = 820;
    const step = (now) => {
      const progress = Math.min(1, (now - startedAt) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const angle = startAngle + (targetAngle - startAngle) * eased;
      needle.style.transform = "rotate(" + angle + "deg)";
      state.needleVisualAngles[direction] = angle;
      if (progress < 1) state.needleFrames[direction] = window.requestAnimationFrame(step);
    };
    state.needleFrames[direction] = window.requestAnimationFrame(step);
  }

  function renderDirectionalFuel(direction, info, scope = "") {
    const key = scope ? scope + "-" + direction : direction;
    const card = $("#" + key + "-fuel-card");
    if (!card) return;
    if (!info) {
      $("#" + key + "-fuel-remaining").textContent = "—";
      $("#" + key + "-fuel-distance").textContent = "Unavailable";
      $("#" + key + "-fuel-target").textContent = "—";
      $("#" + key + "-fuel-status").textContent = "Unavailable";
      $("#" + key + "-fuel-copy").textContent = "Directional target data is unavailable.";
      return;
    }
    const remaining = Math.max(0, Math.min(100, number(info.fuel_remaining_pct)));
    const status = directionalStatus(remaining, Boolean(info.target_reached));
    card.dataset.level = status.level;
    card.style.setProperty("--gauge-color", status.color);
    $("#" + key + "-fuel-remaining").textContent = percentageValue(remaining);
    $("#" + key + "-fuel-distance").textContent = price(Math.max(0, number(info.remaining_distance)));
    $("#" + key + "-fuel-target").textContent = price(info.target_price);
    $("#" + key + "-fuel-status").textContent = status.label + " · " + percentageValue(remaining) + "% left";
    $("#" + key + "-fuel-status").title = status.copy;
    $("#" + key + "-fuel-copy").textContent = status.copy;
    const svg = $("#" + key + "-fuel-gauge-svg");
    if (svg) svg.setAttribute("aria-label", percentageValue(remaining) + " percent of the " + direction + " target distance remains on a 0 to 100 percent scale. " + status.label + ". Suggested TP " + price(info.target_price) + ".");
    animateDirectionalNeedle(direction, remaining);
  }

  function setVisibleDirectionalFuel(direction, scope = "") {
    const selector = scope ? ".demo-directional-gauge-card" : ".directional-gauge-card";
    $$(selector).forEach((card) => {
      card.hidden = card.dataset.direction !== direction;
    });
  }

  function renderRange(data) {
    const analysis = data.analysis;
    const consumption = number(analysis.range_consumption_pct);
    const status = statusFor(consumption);
    const panel = $(".gauge-panel");
    panel.dataset.level = status.level;
    panel.style.setProperty("--gauge-color", status.color);
    $("#current-price").textContent = price(analysis.current_price);
    $("#overall-consumption").textContent = percentageValue(Math.max(0, consumption)) + "%";
    $("#overall-observed-range").textContent = price(analysis.observed_range);
    $("#overall-typical-range").textContent = price(analysis.historical_atr);
    $("#gauge-summary").textContent = "Based on the last " + data.reference_days + " trading days";
    $("#session-high").textContent = price(analysis.session_high);
    $("#session-low").textContent = price(analysis.session_low);
    $("#observed-range").textContent = price(analysis.observed_range);
    $("#atr-reference").textContent = price(analysis.historical_atr);
    $("#remaining").textContent = analysis.remaining_range_allowance > 0 ? price(analysis.remaining_range_allowance) : "None";
    $("#range-exceeded").textContent = analysis.remaining_range_allowance < 0 ? distance(Math.abs(analysis.remaining_range_allowance)) : "None";
    setVisibleDirectionalFuel(state.direction);
    renderDirectionalFuel(state.direction, analysis.directional_fuel?.[state.direction]);
  }

  function updateTargetDirectionCopy() {
    const intro = $("#targets-intro");
    if (!intro) return;
    intro.textContent = state.direction === "buy"
      ? "Buy targets are measured from today's low."
      : "Sell targets are measured from today's high.";
  }

  function targetName(rangePct) {
    if (rangePct < 100) return "Conservative target";
    if (rangePct === 100) return "RangeFuel suggested TP";
    if (rangePct === 120) return "Extended target";
    return "Extended reference";
  }

  function renderTargets(data) {
    updateTargetDirectionCopy();
    const list = $("#target-list");
    if (!data.targets.length) {
      list.innerHTML = "<div class='target-empty'>Profit targets will appear when enough market history is available.</div>";
      return;
    }
    const boundaryLabel = state.direction === "buy" ? "Buy target price" : "Sell target price";
    const boundary = state.direction === "buy" ? data.analysis.projected_upper_boundary : data.analysis.projected_lower_boundary;
    list.innerHTML = data.targets.map((target) => {
      const targetAhead = target.target_ahead;
      const dotClass = target.range_pct === 100 ? "standard" : target.range_pct > 100 ? "extended" : "";
      const statusClass = targetAhead ? "" : "is-behind";
      const entryDistance = targetAhead ? distance(target.directional_distance) : "Not available";
      const exceededNote = targetAhead ? "" : "<small>Already exceeded · " + distance(target.directional_distance) + "</small>";
      const currentDistance = targetAhead ? distance(target.from_current_price) : "Not available";
      return "<details class='target-row " + (target.range_pct === 100 ? "is-standard" : "") + "'>" +
        "<summary class='target-summary'>" +
          "<span class='target-range'><span class='target-dot " + dotClass + "'></span><span><strong>" + target.range_pct + "%</strong><small>" + targetName(target.range_pct) + "</small></span></span>" +
          "<span class='target-number'>" + price(target.target_price) + "</span>" +
          "<span class='target-distance " + statusClass + "'>" + currentDistance + exceededNote + "</span>" +
          "<span class='target-chevron' aria-hidden='true'>+</span>" +
        "</summary>" +
        "<div class='target-detail'>" +
          "<div><span>From current price</span><strong>" + currentDistance + "</strong></div>" +
          "<div><span>From planned entry</span><strong class='" + (targetAhead ? "" : "is-behind") + "'>" + entryDistance + "</strong></div>" +
          "<div><span>Reference distance</span><strong>" + price(target.reference_range) + "</strong></div>" +
          "<p class='target-detail-note'>" + boundaryLabel + " is " + price(boundary) + ". This is a planning distance to help you review your trade plan.</p>" +
        "</div>" +
      "</details>";
    }).join("");
  }

  function renderEvidence(data) {
    const body = $("#evidence-body");
    if (!body) return;
    body.innerHTML = (data.evidence || []).map((row) => "<tr>" +
      "<td>" + row.asset + "</td><td>" + row.target_hit_rate_label + "</td><td>" + row.baseline_label + "</td>" +
      "<td class='positive'>+" + row.delta_label + " <small>(CI lower +" + row.delta_ci_low_label + ")</small></td>" +
      "<td>" + number(row.eligible_count).toLocaleString() + " / " + number(row.event_count).toLocaleString() + "</td>" +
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
    if (isDemoPage) setVisibleDirectionalFuel(direction, "demo");
    if (!isDemoPage && state.data?.analysis?.directional_fuel) {
      setVisibleDirectionalFuel(direction);
      renderDirectionalFuel(direction, state.data.analysis.directional_fuel[direction]);
    }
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
      button.addEventListener("click", () => loadDemoScenario(scenario.id, false, true, { history: "push" }));
      button.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        const nextIndex = (index + (event.key === "ArrowRight" ? 1 : -1) + state.demoScenarios.length) % state.demoScenarios.length;
        const next = state.demoScenarios[nextIndex];
        loadDemoScenario(next.id, false, true, { history: "push" }).then(() => $("#demo-tabs").querySelector(`[data-scenario-id="${next.id}"]`)?.focus());
      });
      tabs.appendChild(button);
    });
  }

  function renderOutcomeValue(valueSelector, timeSelector, result, label) {
    const value = $(valueSelector);
    const time = $(timeSelector);
    if (!result) {
      value.textContent = "Not set";
      time.textContent = "No level set";
      return;
    }
    value.textContent = result.reached ? "Reached" : "Not reached";
    time.textContent = price(result.price) + (result.reached ? " · " + elapsed(result.hours) : " · within 24h");
    value.title = label + " at " + price(result.price);
  }

  function planLabel(plan) {
    return plan.label || ratio(number(plan.target_multiple) / Math.max(number(plan.stop_multiple), 0.000001)) + " plan";
  }

  function customerEventLabel(label) {
    return {
      "Original take-profit": "Your original TP",
      "Typical target": "RangeFuel suggested TP",
      "Extended target": "Extended target",
      "Stop-loss": "Stop-loss",
    }[label] || label;
  }

  function renderDemoPlanOptions(demo) {
    const container = $("#demo-plan-options");
    const plans = demo.plan_options || [demo.plan];
    if (plans.length <= 1) {
      container.hidden = true;
      container.innerHTML = "";
      return;
    }
    const outcomes = demo.outcome?.plan_outcomes || [];
    container.hidden = false;
    container.innerHTML = "<div class='demo-plan-options-head'><span>Same entry and stop-loss</span><span>Outcome after reveal</span></div>" + plans.map((item, index) => {
      const outcome = outcomes[index];
      const outcomeText = outcome ? (outcome.take_profit.reached ? "TP reached" : "TP not reached") : "Shown after reveal";
      return "<div class='demo-plan-option'><strong>" + planLabel(item) + "</strong><span>Your intended TP " + price(item.intended_take_profit || (demo.plan.entry + (demo.direction === "buy" ? 1 : -1) * number(item.target_multiple) * number(demo.rangefuel.typical_move))) + " · " + ratio(item.planned_reward_risk) + " reward-to-risk</span><small>" + outcomeText + "</small></div>";
    }).join("");
  }

  function renderDemoDistanceContrast(plan, rangefuel) {
    const contrast = $("#demo-distance-contrast");
    if (!contrast) return;
    const plannedDistance = number(plan.planned_reward_distance, NaN);
    const typicalDistance = number(rangefuel.typical_target_distance, NaN);
    if (!Number.isFinite(plannedDistance) || !Number.isFinite(typicalDistance)) {
      contrast.textContent = "The target distance is unavailable for this example.";
      return;
    }
    const originalText = price(Math.abs(plannedDistance));
    const typicalText = price(Math.abs(typicalDistance));
    contrast.textContent = rangefuel.typical_target_ahead
      ? "Your intended TP is " + originalText + " away. RangeFuel suggested TP is only " + typicalText + " away."
      : "Your intended TP is " + originalText + " away. RangeFuel suggested TP is " + typicalText + " behind entry.";
  }

  function chartSvgElement(name, attributes = {}) {
    const element = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, String(value)));
    return element;
  }

  function syncDemoChartWindowControls() {
    $$(".demo-chart-window").forEach((button) => {
      const active = button.dataset.chartWindow === state.demoChartWindow;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const label = $("#demo-chart-window-label");
    if (label) label.textContent = state.demoChartWindow === "full" ? "Full 24-hour window" : "Focused event window";
  }

  function renderDemoChart(demo) {
    const shell = $("#demo-chart-shell");
    const svg = $("#demo-price-chart");
    const allCandles = demo.outcome?.future_candles || [];
    if (!allCandles.length) {
      shell.hidden = true;
      return;
    }
    const crossingEvents = demo.verification?.crossing_events || [];
    const eventIndexes = crossingEvents.map((event) => allCandles.findIndex((candle) => candle.timestamp === event.timestamp)).filter((index) => index >= 0);
    const lastEventIndex = eventIndexes.length ? Math.max(...eventIndexes) : -1;
    const focusedEnd = lastEventIndex >= 0
      ? Math.min(allCandles.length, Math.max(lastEventIndex + 13, 72))
      : Math.min(allCandles.length, 72);
    const endIndex = state.demoChartWindow === "full" ? allCandles.length : focusedEnd;
    const candles = allCandles.slice(0, endIndex);
    const width = 780;
    const height = 260;
    const margin = { top: 18, right: 18, bottom: 24, left: 46 };
    const values = candles.flatMap((candle) => [number(candle.low), number(candle.high)]);
    const plans = demo.plan_options || [demo.plan];
    const valueOrNaN = (value) => value == null ? NaN : number(value, NaN);
    const levels = [
      { label: "Entry", value: valueOrNaN(demo.plan.entry), color: "#d9e5df", dash: "" },
      { label: "RangeFuel suggested TP", value: valueOrNaN(demo.rangefuel.typical_target_price), color: "#45d69b", dash: "" },
      { label: "Extended target", value: valueOrNaN(demo.rangefuel.extended_target_price), color: "#c6d65b", dash: "4 4" },
      { label: "Your original TP", value: valueOrNaN(demo.plan.intended_take_profit), color: "#f2c45c", dash: "3 3" },
      { label: "Stop-loss", value: valueOrNaN(demo.plan.intended_stop_loss), color: "#ff625b", dash: "4 4" },
    ];
    const primaryTakeProfit = valueOrNaN(demo.plan.intended_take_profit);
    plans.forEach((plan) => {
      const planTakeProfit = valueOrNaN(plan.intended_take_profit);
      if (!Number.isFinite(planTakeProfit) || Math.abs(planTakeProfit - primaryTakeProfit) < 0.0000001) return;
      levels.push({ label: planLabel(plan) + " take-profit", value: planTakeProfit, color: "#e0b96d", dash: "3 3" });
    });
    levels.forEach((level) => { if (Number.isFinite(level.value)) values.push(level.value); });
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = Math.max(max - min, 0.000001);
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const x = (index) => margin.left + (index / Math.max(candles.length - 1, 1)) * plotWidth;
    const y = (value) => margin.top + (max - value) / span * plotHeight;
    svg.innerHTML = "";
    svg.appendChild(chartSvgElement("rect", { x: 0, y: 0, width, height, fill: "transparent" }));
    [0, .5, 1].forEach((fraction) => {
      const value = max - span * fraction;
      const line = chartSvgElement("line", { x1: margin.left, x2: width - margin.right, y1: y(value), y2: y(value), class: "demo-chart-grid" });
      svg.appendChild(line);
      const label = chartSvgElement("text", { x: 4, y: y(value) + 4, class: "demo-chart-axis" });
      label.textContent = price(value);
      svg.appendChild(label);
    });
    candles.forEach((candle, index) => {
      const wick = chartSvgElement("line", { x1: x(index), x2: x(index), y1: y(number(candle.high)), y2: y(number(candle.low)), class: "demo-chart-wick" });
      svg.appendChild(wick);
    });
    const path = chartSvgElement("path", { d: candles.map((candle, index) => (index ? "L" : "M") + x(index) + " " + y(number(candle.close))).join(" "), class: "demo-chart-price" });
    svg.appendChild(path);
    levels.forEach((level) => {
      if (!Number.isFinite(level.value)) return;
      const line = chartSvgElement("line", { x1: margin.left, x2: width - margin.right, y1: y(level.value), y2: y(level.value), stroke: level.color, class: "demo-chart-level" });
      if (level.dash) line.setAttribute("stroke-dasharray", level.dash);
      svg.appendChild(line);
    });

    const labelHeight = 15;
    const labelX = width - 204;
    const labelEntries = levels.filter((level) => Number.isFinite(level.value)).sort((a, b) => y(a.value) - y(b.value));
    let labelCursor = margin.top;
    labelEntries.forEach((level) => {
      const maxTop = height - margin.bottom - labelHeight;
      const labelTop = Math.min(maxTop, Math.max(labelCursor, y(level.value) - labelHeight / 2));
      const connector = chartSvgElement("line", { x1: width - margin.right - 4, x2: labelX, y1: y(level.value), y2: labelTop + labelHeight / 2, class: "demo-chart-label-connector", stroke: level.color });
      svg.appendChild(connector);
      const background = chartSvgElement("rect", { x: labelX, y: labelTop, width: 188, height: labelHeight, rx: 2, class: "demo-chart-label-background" });
      svg.appendChild(background);
      const label = chartSvgElement("text", { x: labelX + 5, y: labelTop + 10.5, class: "demo-chart-label", fill: level.color });
      label.textContent = level.label + " · " + price(level.value);
      svg.appendChild(label);
      labelCursor = labelTop + labelHeight + 2;
    });

    const resultForLabel = {
      "Original take-profit": demo.outcome?.original_take_profit,
      "Typical target": demo.outcome?.typical_target,
      "Extended target": demo.outcome?.target_120,
      "Stop-loss": demo.outcome?.stop,
    };
    crossingEvents.forEach((event, index) => {
      const eventIndex = allCandles.findIndex((candle) => candle.timestamp === event.timestamp);
      if (eventIndex < 0 || eventIndex >= endIndex) return;
      const eventPrice = valueOrNaN(event.price);
      if (!Number.isFinite(eventPrice)) return;
      const eventResult = resultForLabel[event.label];
      const eventX = x(eventIndex);
      const eventY = y(eventPrice);
      const eventLine = chartSvgElement("line", { x1: eventX, x2: eventX, y1: margin.top, y2: height - margin.bottom, class: "demo-chart-event-line" });
      svg.appendChild(eventLine);
      const marker = chartSvgElement("circle", { cx: eventX, cy: eventY, r: 4, class: "demo-chart-event-marker" });
      svg.appendChild(marker);
      const elapsedText = eventResult?.hours != null ? " · " + elapsed(eventResult.hours) : "";
      const eventLabel = chartSvgElement("text", {
        x: Math.min(Math.max(eventX + 5, margin.left + 3), width - 202),
        y: margin.top + 12 + (index % 3) * 13,
        class: "demo-chart-event-label",
      });
      eventLabel.textContent = customerEventLabel(event.label) + elapsedText;
      svg.appendChild(eventLabel);
    });
    const legend = $("#demo-chart-legend");
    legend.innerHTML = "";
    levels.forEach((level) => {
      if (!Number.isFinite(level.value)) return;
      const item = document.createElement("span");
      const swatch = document.createElement("i");
      swatch.style.backgroundColor = level.color;
      item.append(swatch, document.createTextNode(level.label));
      legend.appendChild(item);
    });
    syncDemoChartWindowControls();
    shell.hidden = false;
  }

  function renderDemoVerification(demo) {
    const details = $("#demo-verification");
    const verification = demo.verification;
    if (!verification) {
      details.hidden = true;
      return;
    }
    const entry = verification.decision_candle?.[0];
    $("#demo-token-address").textContent = verification.token_address || "—";
    $("#demo-endpoint").textContent = verification.endpoint || "—";
    $("#demo-entry-candle").textContent = entry ? "O " + price(entry.open) + " · H " + price(entry.high) + " · L " + price(entry.low) + " · C " + price(entry.close) : "—";
    $("#demo-reference-input").textContent = verification.historical_reference ? price(verification.historical_reference.value) + " ATR-7d" : "—";
    $("#demo-candle-count").textContent = (demo.outcome?.future_candles || []).length + " five-minute candles / 24 hours";
    const crossingEvents = verification.crossing_events || [];
    const resultForLabel = {
      "Original take-profit": demo.outcome?.original_take_profit,
      "Typical target": demo.outcome?.typical_target,
      "Extended target": demo.outcome?.target_120,
      "Stop-loss": demo.outcome?.stop,
    };
    $("#demo-crossing-events").textContent = crossingEvents.length
      ? crossingEvents.map((event) => {
        const result = resultForLabel[event.label];
        const elapsedText = result?.hours != null ? " · " + elapsed(result.hours) : "";
        return customerEventLabel(event.label) + elapsedText + " · " + event.timestamp + " · level " + price(event.price) + " · candle H " + price(event.candle?.high) + " / L " + price(event.candle?.low);
      }).join("\n")
      : "No target or stop crossing was observed in the window.";
    details.hidden = false;
  }

  function renderDemoPath(outcome) {
    const original = outcome.original_take_profit;
    const typical = outcome.typical_target;
    const reversal = outcome.reversal_after_typical_target;
    if (reversal && reversal.reached) return { label: "Reversed after RangeFuel suggested TP", detail: elapsed(reversal.hours) };
    if (original && original.reached) return { label: "Your original TP reached", detail: elapsed(original.hours) };
    if (typical && typical.reached) return { label: "RangeFuel suggested TP only", detail: elapsed(typical.hours) };
    return { label: "Neither target reached", detail: "within 24h" };
  }

  function renderDemo(data) {
    const demo = data.demo;
    if (!demo) return;
    const plan = demo.plan || {};
    const rangefuel = demo.rangefuel || {};
    state.demoChartWindow = "focused";
    $("#demo-section").hidden = false;
    $("#demo-asset").textContent = demo.asset_name;
    $("#demo-timestamp").textContent = utcDateTime(demo.event_timestamp);
    $("#demo-direction").textContent = demo.direction === "buy" ? "Example Buy trade" : "Example Sell trade";
    $("#demo-scenario-title").textContent = demo.title;
    $("#demo-scenario-description").textContent = demo.description;
    $("#demo-plan-direction").textContent = demo.direction === "buy" ? "Buy" : "Sell";
    $("#demo-plan-entry").textContent = price(plan.entry);
    $("#demo-plan-take-profit").textContent = price(plan.intended_take_profit);
    $("#demo-plan-stop").textContent = price(plan.intended_stop_loss);
    $("#demo-plan-reward-risk").textContent = ratio(plan.planned_reward_risk);
    $("#demo-plan-note").textContent = planLabel(plan) + ": Your intended TP is " + price(plan.intended_take_profit) + " and your stop-loss is " + price(plan.intended_stop_loss) + " for " + ratio(plan.planned_reward_risk) + " reward-to-risk.";
    renderDemoPlanOptions(demo);
    renderDemoDistanceContrast(plan, rangefuel);
    setVisibleDirectionalFuel(demo.direction, "demo");
    renderDirectionalFuel(demo.direction, rangefuel.directional_fuel?.[demo.direction], "demo");
    $("#demo-typical-move").textContent = price(rangefuel.typical_move);
    $("#demo-covered-move").textContent = price(rangefuel.observed_range);
    $("#demo-fuel-used").textContent = percentageValue(rangefuel.fuel_used_pct) + "%";
    $("#demo-fuel-remaining").textContent = percentageValue(rangefuel.fuel_remaining_pct) + "%";
    const typicalDistance = number(rangefuel.typical_target_distance, NaN);
    $("#demo-typical-distance").textContent = Number.isFinite(typicalDistance)
      ? distance(typicalDistance) + (rangefuel.typical_target_ahead ? "" : " · behind entry")
      : "Unavailable";
    const extendedDistance = number(rangefuel.extended_target_distance, NaN);
    $("#demo-extended-distance").textContent = Number.isFinite(extendedDistance)
      ? distance(extendedDistance) + (rangefuel.extended_target_ahead ? "" : " · behind entry")
      : "Unavailable";
    $("#demo-typical-reward-risk").textContent = ratio(rangefuel.typical_reward_risk);
    $("#demo-original-move").textContent = percentageValue(rangefuel.original_target_required_pct) + "%";
    $("#demo-implication").textContent = demo.implication || "RangeFuel compares your intended TP with the room available from this entry.";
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
    $("#demo-chart-shell").hidden = true;
    $("#demo-verification").hidden = true;
    $("#demo-takeaway").textContent = "";
    syncDemoChartWindowControls();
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
      ? "Some levels crossed in the same 5-minute candle, so their exact order cannot be confirmed: " + ambiguous.join("; ") + "."
      : "Crossing times come from 5-minute market data, so the exact order inside one candle cannot be confirmed.";
    $("#demo-takeaway").textContent = demo.takeaway || "";
    renderDemoChart(demo);
    renderDemoVerification(demo);
  }

  function render(data) {
    state.data = data;
    if (isDemoPage) {
      updateStatus(data);
      renderDemo(data);
      return;
    }
    renderRange(data);
    renderTargets(data);
    renderEvidence(data);
    updateStatus(data);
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

  function isDemoRoute() {
    return window.location.pathname.replace(/\/$/, "") === "/demo";
  }

  function scenarioFromLocation() {
    const hash = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    if (!hash) return null;
    return state.demoScenarios.find((scenario) => scenario.id === hash || scenario.id.startsWith(hash + "-")) || null;
  }

  function syncDemoUrl(scenarioId, historyMode = "push") {
    if (!isDemoRoute()) return;
    const url = new URL(window.location.href);
    url.pathname = "/demo";
    url.hash = scenarioId;
    const method = historyMode === "replace" ? "replaceState" : "pushState";
    window.history[method]({}, "", url.pathname + url.search + url.hash);
  }

  async function loadDemoScenario(scenarioId, reveal = false, shouldScroll = false, options = {}) {
    const requested = state.demoScenarios.find((item) => item.id === scenarioId) || scenarioFromLocation();
    if (!requested) {
      toast("That historical demo scenario is unavailable.");
      return;
    }
    scenarioId = requested.id;
    state.demoId = scenarioId;
    state.demoIndex = state.demoScenarios.findIndex((item) => item.id === scenarioId);
    state.mode = "demo";
    setDirection(requested.direction);
    renderDemoTabs();
    $("#demo-section").hidden = false;
    $("#freshness").textContent = "Loading historical demo…";
    if (options.history) syncDemoUrl(scenarioId, options.history);
    const requestId = ++state.demoRequestId;
    try {
      const query = reveal ? "?reveal=1" : "";
      const response = await fetch("/api/demo/scenarios/" + encodeURIComponent(scenarioId) + query, { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "The historical demo is unavailable.");
      if (requestId !== state.demoRequestId) return;
      render(data);
      if (shouldScroll) $("#demo-section").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      toast(error.message);
    }
  }

  async function startDemo() {
    if (!isDemoRoute()) {
      window.location.href = "/demo";
      return;
    }
    try {
      if (!state.demoScenarios.length) await loadDemoIndex();
      const scenario = scenarioFromLocation() || state.demoScenarios[state.demoIndex] || state.demoScenarios[0];
      await loadDemoScenario(scenario.id, false, true, { history: "replace" });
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
    await loadDemoScenario(state.demoScenarios[state.demoIndex].id, false, true, { history: "push" });
  }

  function returnToLive() {
    if (!isDemoRoute()) {
      state.demoId = null;
      state.mode = "live";
      $("#demo-section").hidden = true;
      loadDashboard();
      $("#dashboard").scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    window.location.href = "/";
  }

  function handleDemoLocationChange() {
    if (!isDemoRoute() || !state.demoScenarios.length) return;
    const scenario = scenarioFromLocation() || state.demoScenarios[0];
    if (scenario.id === state.demoId) return;
    loadDemoScenario(scenario.id, false, false);
  }

  async function loadDashboard() {
    const query = new URLSearchParams({ asset: state.asset, direction: state.direction, mode: state.mode, reference: state.reference });
    const entry = $("#entry-price").value;
    const stop = $("#stop-price").value;
    if (entry) query.set("entry", entry);
    if (stop) query.set("stop", stop);
    $("#freshness").textContent = state.mode === "replay" ? "Loading replay…" : "Refreshing CoinGecko…";
    const initialLiveLoad = state.mode === "live" && state.data === null;
    let cachedPreviewTimer = null;
    if (initialLiveLoad) {
      cachedPreviewTimer = window.setTimeout(async () => {
        if (state.data !== null) return;
        try {
          const previewQuery = new URLSearchParams({ asset: state.asset, direction: state.direction, mode: "replay", reference: state.reference });
          const previewResponse = await fetch("/api/dashboard?" + previewQuery.toString(), { headers: { Accept: "application/json" } });
          const previewData = await previewResponse.json();
          if (previewResponse.ok && state.data === null) render(previewData);
        } catch (error) {
          // The live request remains the source of truth; a preview is best effort.
        }
      }, 700);
    }
    try {
      const response = await fetch("/api/dashboard?" + query.toString(), { headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Market data is unavailable.");
      render(data);
    } catch (error) {
      toast(error.message);
      $("#freshness").textContent = "Data unavailable";
    } finally {
      if (cachedPreviewTimer !== null) window.clearTimeout(cachedPreviewTimer);
    }
  }

  function queueLoad() {
    window.clearTimeout(state.timer);
    state.timer = window.setTimeout(loadDashboard, 280);
  }

  if (isDemoPage) {
    $$(".demo-chart-window").forEach((button) => button.addEventListener("click", () => {
      state.demoChartWindow = button.dataset.chartWindow === "full" ? "full" : "focused";
      syncDemoChartWindowControls();
      if (state.data?.demo?.revealed) renderDemoChart(state.data.demo);
    }));
    $("#demo-reveal-button").addEventListener("click", revealDemo);
    $("#demo-next-button").addEventListener("click", nextDemoScenario);
    $("#demo-download-button").addEventListener("click", () => {
      const candles = state.data?.demo?.outcome?.future_candles || [];
      if (!candles.length) return;
      const rows = ["timestamp,open,high,low,close"];
      candles.forEach((candle) => rows.push([candle.timestamp, candle.open, candle.high, candle.low, candle.close].join(",")));
      const blob = new Blob([rows.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = (state.demoId || "rangefuel-demo") + "-candles.csv";
      link.click();
      URL.revokeObjectURL(link.href);
    });
    window.addEventListener("hashchange", handleDemoLocationChange);
    window.addEventListener("popstate", handleDemoLocationChange);
  } else {
    $("#asset-selector").addEventListener("change", (event) => {
      state.asset = event.target.value;
      state.mode = "live";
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
      setDirection(button.dataset.direction);
      $("#target-list").innerHTML = "<div class='target-empty'>Updating " + (button.dataset.direction === "buy" ? "Buy" : "Sell") + " target references…</div>";
      queueLoad();
    }));

    [$("#entry-price"), $("#stop-price")].forEach((input) => input.addEventListener("input", queueLoad));
    $("#replay-button").addEventListener("click", () => {
      state.mode = $("#replay-button").dataset.mode || "replay";
      loadDashboard();
    });
  }

  async function boot() {
    try {
      if (isDemoRoute()) {
        await loadDemoIndex();
        const scenario = scenarioFromLocation() || state.demoScenarios[0];
        await loadDemoScenario(scenario.id, false, false, { history: "replace" });
      } else {
        await loadDashboard();
      }
    } catch (error) {
      toast(error.message);
    }
  }

  boot();
})();
