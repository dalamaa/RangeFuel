import re
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_dashboard_javascript_selectors_exist_in_the_template():
    template = (ROOT / "templates" / "index.html").read_text()
    javascript = (ROOT / "public" / "static" / "app.js").read_text()
    template_ids = set(re.findall(r'id=["\']([^"\']+)', template))
    javascript_ids = set(re.findall(r'\$\(["\']#([^"\']+)["\']\)', javascript))

    assert not (javascript_ids - template_ids)


def test_demo_invitation_and_primary_action_are_present():
    template = (ROOT / "templates" / "index.html").read_text()

    assert "See how RangeFuel could have helped you avoid losing trades and take profit before a reversal." in template
    assert "Explore real historical market situations using CoinGecko data." in template
    assert template.index('id="demo-button"') < template.index('id="live-market-button"')
    assert 'class="hero-action hero-action-primary" id="demo-button"' in template
    assert 'class="hero-action hero-action-secondary" id="live-market-button"' in template
