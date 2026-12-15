import re
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_dashboard_javascript_selectors_exist_in_the_template():
    template = "\n".join((ROOT / "templates" / name).read_text() for name in ("index.html", "app.html", "demo.html", "partials/_live_app.html", "partials/_demo_content.html"))
    javascript = (ROOT / "public" / "static" / "app.js").read_text()
    template_ids = set(re.findall(r'id=["\']([^"\']+)', template))
    javascript_ids = set(re.findall(r'\$\(["\']#([^"\']+)["\']\)', javascript))

    assert not ((javascript_ids - template_ids) - {"evidence-body"})


def test_benefit_led_landing_copy_and_actions_are_present():
    template = "\n".join((ROOT / "templates" / name).read_text() for name in ("index.html", "partials/_topbar.html"))
    app_template = "\n".join(
        (ROOT / "templates" / name).read_text()
        for name in ("app.html", "partials/_live_app.html")
    )
    how_template = (ROOT / "templates" / "how_it_works.html").read_text()

    assert "Before you trade, know how much room the market has left." in template
    assert "Avoid unnecessary losses. Set realistic profit targets. Know when a trade is worth taking." in template
    assert "Ever watched a profitable trade turn into a loss because your take-profit was never reached?" in template
    assert "RangeFuel helps you assess how much further the market could typically move" in template
    assert "For intraday traders of tokenized gold and S&amp;P 500 on Solana." in template
    assert "Powered by CoinGecko. Built for Solana." in template
    assert "You can get the direction right and still lose money." in template
    assert "60 points" in template
    assert "0.33:1 reward-to-risk" in template
    assert "One tool. Multiple ways to trade smarter." in template
    assert "Built for traders who already have a strategy." in template
    assert "See RangeFuel in action." in template
    assert "Powered by CoinGecko. Built for Solana." in template
    assert "Two assets today. A much larger market tomorrow." in template
    assert 'href="/"' in template
    assert 'href="/how-it-works"' in template
    assert 'href="/demo" id="demo-nav-link"' in template
    assert 'href="/app" id="use-rangefuel-nav-link"' in template
    assert 'class="hero-action hero-action-primary" id="live-market-button" href="/app"' in template
    assert 'class="hero-action hero-action-secondary" id="demo-button"' in template
    assert "Use RangeFuel Now" in template
    assert "Try the Demo" in template
    assert "Live price and historical candles: CoinGecko Onchain API." in app_template
    assert "How RangeFuel works" in how_template
    assert "Keep your strategy. Add range context." in how_template
    assert "What the historical check found." in how_template


def test_demo_route_has_a_stable_demo_surface():
    from app import app

    client = app.test_client()
    homepage = client.get("/")
    app_page = client.get("/app")
    how_page = client.get("/how-it-works")
    demo_page = client.get("/demo")

    assert homepage.status_code == 200
    assert app_page.status_code == 200
    assert how_page.status_code == 200
    assert demo_page.status_code == 200
    homepage_html = homepage.get_data(as_text=True)
    app_html = app_page.get_data(as_text=True)
    how_html = how_page.get_data(as_text=True)
    demo_html = demo_page.get_data(as_text=True)

    assert 'data-page="home"' in homepage_html
    assert 'data-page="app"' in app_html
    assert 'data-page="how-it-works"' in how_html
    assert 'data-page="demo"' in demo_html
    assert 'id="dashboard"' not in homepage_html
    assert 'id="dashboard"' in app_html
    assert 'id="target-list"' in app_html
    assert 'id="entry-price"' in app_html
    assert 'id="trade-context"' in homepage_html
    assert 'id="evidence"' in how_html
    assert 'id="demo-section"' not in homepage_html
    assert 'id="dashboard"' not in demo_html
    assert 'id="target-list"' not in demo_html
    assert 'id="entry-price"' not in demo_html
    assert 'id="page-title"' not in demo_html
    assert 'id="demo-section"' in demo_html
    assert 'id="demo-title">See the difference RangeFuel makes' in demo_html
    assert "Assess the plan before the outcome" in demo_html
    assert 'href="/how-it-works"' in demo_html
    assert 'href="/app" id="use-rangefuel-nav-link"' in demo_html
    assert "Use RangeFuel" in demo_html


def test_landing_metadata_uses_approved_positioning():
    template = (ROOT / "templates" / "index.html").read_text()

    assert 'name="description"' in template
    assert "Remaining-range trading intelligence" in template
    assert "How much fuel is left in today's move?" not in template
    assert "avoid losing trades" not in template


def test_demo_readability_contract_is_present():
    demo_template = (ROOT / "templates" / "partials" / "_demo_content.html").read_text()
    javascript = (ROOT / "public" / "static" / "app.js").read_text()

    assert 'id="demo-distance-contrast"' in demo_template
    assert 'data-chart-window="focused"' in demo_template
    assert 'data-chart-window="full"' in demo_template
    assert 'id="demo-chart-window-label"' in demo_template
    assert 'Typical target' in javascript
    assert 'Extended target' in javascript
    assert 'Original take-profit' in javascript
    assert 'demo-chart-event-label' in javascript
