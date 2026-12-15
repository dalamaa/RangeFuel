import re
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_dashboard_javascript_selectors_exist_in_the_template():
    template = "\n".join((ROOT / "templates" / name).read_text() for name in ("index.html", "demo.html", "partials/_demo_content.html"))
    javascript = (ROOT / "public" / "static" / "app.js").read_text()
    template_ids = set(re.findall(r'id=["\']([^"\']+)', template))
    javascript_ids = set(re.findall(r'\$\(["\']#([^"\']+)["\']\)', javascript))

    assert not (javascript_ids - template_ids)


def test_demo_invitation_and_primary_action_are_present():
    template = "\n".join((ROOT / "templates" / name).read_text() for name in ("index.html", "partials/_topbar.html"))

    assert "Before you trade, know how much room the market has left." in template
    assert "Your trading strategy tells you when to enter. RangeFuel helps you decide whether the trade is worth taking." in template
    assert "See how far the market has already moved and how much further it could typically travel" in template
    assert "A good signal doesn't always mean a good trade." in template
    assert "For intraday traders of tokenized gold and S&amp;P 500 on Solana." in template
    assert "See the idea with real historical market situations." in template
    assert "Live price and historical candles: CoinGecko Onchain API." in template
    assert "30 points in context" in template
    assert "Two assets today. A much larger market tomorrow." in template
    assert 'href="/demo" id="demo-nav-link"' in template
    assert template.index('id="demo-button"') < template.index('id="live-market-button"')
    assert 'class="hero-action hero-action-primary" id="demo-button"' in template
    assert 'class="hero-action hero-action-secondary" id="live-market-button"' in template


def test_demo_route_has_a_stable_demo_surface():
    from app import app

    client = app.test_client()
    homepage = client.get("/")
    demo_page = client.get("/demo")

    assert homepage.status_code == 200
    assert demo_page.status_code == 200
    homepage_html = homepage.get_data(as_text=True)
    demo_html = demo_page.get_data(as_text=True)

    assert 'data-page="home"' in homepage_html
    assert 'data-page="demo"' in demo_html
    assert 'id="dashboard"' in homepage_html
    assert 'id="target-list"' in homepage_html
    assert 'id="entry-price"' in homepage_html
    assert 'id="demo-section"' not in homepage_html
    assert 'id="dashboard"' not in demo_html
    assert 'id="target-list"' not in demo_html
    assert 'id="entry-price"' not in demo_html
    assert 'id="page-title"' not in demo_html
    assert 'id="demo-section"' in demo_html
    assert 'id="demo-title">See the difference RangeFuel makes' in demo_html
    assert "Assess the plan before the outcome" in demo_html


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
