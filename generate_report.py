import json
import os
from datetime import datetime, timezone
from glob import glob

from services.chart_api_gateway import ChartAPIGateway


FIREWALL_EXPORTS = [
    ('exports/iptables.sh', 'iptables + ipset', 'Linux firewall rules · O(1) lookups', '>_', '.sh'),
    ('exports/nftables.conf', 'nftables', 'Linux interval sets and rules', '{nft}', '.conf'),
    ('exports/ufw-rules.sh', 'UFW', 'Ubuntu/Debian firewall rules', '[ufw]', '.sh'),
    ('exports/aws-security-group.json', 'AWS Security Group', 'Grouped IPv4/IPv6 permissions', 'AWS:SG', '.json'),
    ('exports/aws-waf-ipset-v4.json', 'AWS WAF IP Set v4', 'WAFv2 IPv4 set · 10k CIDRs', 'WAF4', '.json'),
    ('exports/aws-waf-ipset-v6.json', 'AWS WAF IP Set v6', 'WAFv2 IPv6 set · 10k CIDRs', 'WAF6', '.json'),
    ('exports/azure-nsg.json', 'Azure NSG', 'Grouped sourceAddressPrefixes rules', 'AZ:NS', '.json'),
    ('exports/cloudflare-list.json', 'Cloudflare IP List', 'Custom list payload for Lists API', 'CF:IP', '.json'),
    ('exports/cisco-acl.txt', 'Cisco ACL', 'Cisco IOS access lists', 'IOS', '.txt'),
    ('exports/pfsense-alias.txt', 'pfSense', 'Firewall alias import', 'PF', '.txt'),
    ('exports/mikrotik.rsc', 'MikroTik', 'RouterOS address lists', 'MTK', '.rsc'),
    ('exports/terraform.tf', 'Terraform', 'CIDR locals for any provider', 'TF', '.tf'),
    ('exports/ansible-playbook.yml', 'Ansible', 'Deploys an nftables table', 'ANS', '.yml'),
    ('exports/plain-text.txt', 'Plain text', 'Simple prefix list', 'TXT', '.txt'),
    ('exports/export.csv', 'CSV', 'Spreadsheet compatible', 'CSV', '.csv'),
    ('exports/export.json', 'JSON', 'Structured data', 'JSON', '.json'),
]


def extract_prefixes(data):
    """Return unique IPv4 and IPv6 prefixes from a Google snapshot."""
    if not data:
        return set()

    prefixes = set()
    for source in ('cloud', 'goog'):
        if not data.get(source):
            continue
        for entry in data[source].get('prefixes', []):
            prefixes.update(
                value for key, value in entry.items()
                if key in ('ipv4Prefix', 'ipv6Prefix')
            )
    return prefixes


def load_last_event(log_path='data/changes.jsonl'):
    """Return the last event from the append-only change log, if any."""
    if not os.path.exists(log_path):
        return None

    last_event = None
    with open(log_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                last_event = json.loads(line)
            except json.JSONDecodeError:
                continue
    return last_event


def render_ip_items(prefixes, limit=100):
    """Render a bounded list of prefixes for the dashboard."""
    items = ''.join(
        f'<div class="ip-item"><code>{prefix}</code></div>'
        for prefix in prefixes[:limit]
    )
    if len(prefixes) > limit:
        items += (
            f'<div class="ip-more">// {len(prefixes) - limit} more prefixes '
            'in the export files</div>'
        )
    return items


def render_changes(added, removed):
    """Render the change state for the latest monitoring run."""
    if not added and not removed:
        return '''
                <div class="no-changes">
                    <div class="no-changes-icon" aria-hidden="true">OK</div>
                    <div>
                        <h3>No anomalies detected</h3>
                        <p>Google&rsquo;s published ranges match the previous monitoring run.</p>
                    </div>
                </div>'''

    return f'''
                <div class="change-grid">
                    <article class="change-box added">
                        <div class="change-box-header">
                            <div class="change-box-title">
                                <span class="change-icon" aria-hidden="true">+</span>
                                <h3>Added ranges</h3>
                            </div>
                            <span class="count-badge">+{len(added)}</span>
                        </div>
                        <div class="ip-list">{render_ip_items(added) or '<div class="empty-state"><p>No ranges added</p></div>'}</div>
                    </article>
                    <article class="change-box removed">
                        <div class="change-box-header">
                            <div class="change-box-title">
                                <span class="change-icon" aria-hidden="true">−</span>
                                <h3>Removed ranges</h3>
                            </div>
                            <span class="count-badge">−{len(removed)}</span>
                        </div>
                        <div class="ip-list">{render_ip_items(removed) or '<div class="empty-state"><p>No ranges removed</p></div>'}</div>
                    </article>
                </div>'''


def render_export_cards():
    cards = []
    for href, title, description, glyph, ext in FIREWALL_EXPORTS:
        cards.append(f'''
                <a href="{href}" download class="export-card">
                    <span class="export-icon" aria-hidden="true">{glyph}</span>
                    <span class="export-card-copy"><h3>{title}</h3><p>{description}</p></span>
                    <span class="download-badge">{ext} ↗</span>
                </a>''')
    return ''.join(cards)


def generate_html_report():
    data_dir = 'data'

    print("\n🚀 Initializing Chart API Gateway...")
    chart_result = ChartAPIGateway().run()

    data_files = sorted(glob(os.path.join(data_dir, '*.json')))
    if not data_files:
        print("No data files found")
        return

    if len(data_files) >= 2:
        previous_file, current_file = data_files[-2:]
    else:
        previous_file = current_file = data_files[-1]

    print(f"Using files: {previous_file} and {current_file}")

    with open(current_file, 'r') as file:
        current_data = json.load(file)
    with open(previous_file, 'r') as file:
        previous_data = json.load(file)

    current_day = os.path.basename(current_file).replace('.json', '')
    current_date = current_day
    previous_date = os.path.basename(previous_file).replace('.json', '')
    current_prefixes = extract_prefixes(current_data)
    previous_prefixes = extract_prefixes(previous_data)
    current_ipv4 = sorted(prefix for prefix in current_prefixes if ':' not in prefix)
    current_ipv6 = sorted(prefix for prefix in current_prefixes if ':' in prefix)
    stale_sources = []

    # Prefer the latest monitor event so the dashboard shows the same
    # run-to-run delta that monitor.py just sent to Telegram.
    last_event = load_last_event(os.path.join(data_dir, 'changes.jsonl'))
    if last_event and last_event.get('date') == current_day:
        added = sorted(last_event.get('added', []))
        removed = sorted(last_event.get('removed', []))
        previous_total = last_event.get('total_previous', 0)
        previous_date = last_event.get('previous_timestamp') or 'baseline'
        current_date = last_event.get('timestamp', current_date)
        stale_sources = last_event.get('stale_sources', [])
    else:
        added = sorted(current_prefixes - previous_prefixes)
        removed = sorted(previous_prefixes - current_prefixes)
        previous_total = len(previous_prefixes)

    total_changes = len(added) + len(removed)
    net_change = len(current_prefixes) - previous_total
    change_class = 'positive' if net_change >= 0 else 'negative'
    generated_at = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    stale_block = ''
    if stale_sources:
        stale_block = (
            '<div class="alert-strip" role="status">// STALE FEED // last-known '
            f'snapshot reused for: {", ".join(stale_sources)}</div>'
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="theme-color" content="#05060d">
    <meta name="description" content="Google IP Monitor tracks Google Cloud and public IP range changes with live analytics and firewall rule exports.">
    <title>Google IP Monitor // NETGRID</title>
    <link rel="stylesheet" href="styles.css">
    {chart_result.get('cdn_script', '')}
</head>
<body>
    <a class="skip-link" href="#overview">Skip to content</a>
    <div class="ambient-glow glow-a" aria-hidden="true"></div>
    <div class="ambient-glow glow-b" aria-hidden="true"></div>
    <div class="scanline-overlay" aria-hidden="true"></div>

    <header class="site-header">
        <div class="header-content">
            <a class="brand" href="#overview" aria-label="Google IP Monitor home">
                <span class="brand-mark" aria-hidden="true">
                    <svg viewBox="0 0 32 32" role="img"><path d="M4 8V4h4M28 8V4h-4M4 24v4h4M28 24v4h-4"/><circle cx="16" cy="16" r="5"/><path d="M16 5v4M16 23v4M5 16h4M23 16h4"/></svg>
                </span>
                <span class="brand-copy"><strong>NETGRID<span>//</span>GOOGLE_IP</strong><small>network intelligence node</small></span>
            </a>
            <nav class="header-nav" aria-label="Dashboard sections">
                <a href="#overview"><span>01</span>Overview</a>
                <a href="#analytics"><span>02</span>Analytics</a>
                <a href="#changes"><span>03</span>Changes</a>
                <a href="#exports"><span>04</span>Exports</a>
            </nav>
            <div class="last-update" role="status"><span class="status-dot" aria-hidden="true"></span><span>SYNC {generated_at}</span></div>
        </div>
    </header>

    <main class="page-shell">
        <section class="hero" id="overview">
            <div class="hero-copy">
                <span class="eyebrow"><span class="eyebrow-pulse" aria-hidden="true"></span> live network telemetry // 3h sync</span>
                <h1>GOOGLE IP<br><span class="glitch" data-text="MONITOR.">MONITOR.</span></h1>
                <p>Real-time surveillance of Google Cloud and public IP ranges. Detect every addition and removal, trace historical telemetry, and deploy ready-to-fire firewall exports.</p>
                <div class="hero-actions">
                    <a class="button button-primary" href="#analytics">Open telemetry <span aria-hidden="true">↓</span></a>
                    <a class="button button-secondary" href="#exports">Firewall exports <span aria-hidden="true">↗</span></a>
                </div>
            </div>
            <div class="hero-panel glass-panel">
                <div class="panel-topline"><span>NODE_STATUS // CLOUD+GOOG</span><span class="live-pill"><span class="status-dot" aria-hidden="true"></span>ONLINE</span></div>
                <div class="signal-visual" aria-hidden="true">
                    <div class="signal-grid"></div>
                    <div class="signal-ring ring-one"></div>
                    <div class="signal-ring ring-two"></div>
                    <div class="signal-core"><span>SYNC</span><strong>3H</strong></div>
                </div>
                <ul class="terminal-readout" aria-label="Monitor status details">
                    <li><span>sources</span><strong>cloud.json / goog.json</strong></li>
                    <li><span>last run</span><strong>{current_date}</strong></li>
                    <li><span>baseline</span><strong>{previous_date}</strong></li>
                    <li><span>stale feed</span><strong>{', '.join(stale_sources) if stale_sources else 'none'}</strong></li>
                </ul>
                <div class="hero-panel-footer">
                    <div><strong>{len(current_prefixes):,}</strong><span>active ranges</span></div>
                    <div><strong>{total_changes:,}</strong><span>latest changes</span></div>
                </div>
            </div>
        </section>

        <section class="snapshot-section" aria-labelledby="snapshot-title">
            <div class="section-intro">
                <div><span class="section-kicker">// 01 // snapshot</span><h2 id="snapshot-title">Grid telemetry</h2></div>
                <p>Comparing <strong>{previous_date}</strong> → <strong>{current_date}</strong></p>
            </div>
            {stale_block}
            <div class="stats">
                <article class="stat-card previous"><div class="stat-card-top"><span class="stat-icon" aria-hidden="true">B</span><span>Baseline</span></div><h3>Previous snapshot</h3><div class="number">{previous_total:,}</div><p>{previous_date}</p></article>
                <article class="stat-card current"><div class="stat-card-top"><span class="stat-icon" aria-hidden="true">C</span><span class="live-label">Live</span></div><h3>Current ranges</h3><div class="number">{len(current_prefixes):,}</div><p>{current_date}</p></article>
                <article class="stat-card change"><div class="stat-card-top"><span class="stat-icon" aria-hidden="true">Δ</span><span>Delta</span></div><h3>Net change</h3><div class="number {change_class}">{net_change:+d}</div><p>last run</p></article>
                <article class="stat-card ipv4-card"><div class="stat-card-top"><span class="stat-icon" aria-hidden="true">V4</span><span>Protocol</span></div><h3>IPv4 ranges</h3><div class="number">{len(current_ipv4):,}</div><p>active prefixes</p></article>
                <article class="stat-card ipv6-card"><div class="stat-card-top"><span class="stat-icon" aria-hidden="true">V6</span><span>Protocol</span></div><h3>IPv6 ranges</h3><div class="number">{len(current_ipv6):,}</div><p>active prefixes</p></article>
            </div>
        </section>

        {chart_result.get('charts_section', '')}

        <section class="changes-section" id="changes">
            <div class="section-header"><div><span class="section-kicker">// 03 // diff monitor</span><h2>Latest payload diff</h2></div><span class="badge">{total_changes} changes // last run</span></div>
            {render_changes(added, removed)}
        </section>

        <section class="exports-section" id="exports">
            <div class="section-header"><div><span class="section-kicker">// 04 // payload vault</span><h2>Firewall rule exports</h2></div><span class="badge">{len(FIREWALL_EXPORTS)} formats</span></div>
            <p class="section-description">Take the latest Google ranges into your security stack. Every file regenerates on each monitoring run. <a class="inline-link" href="exports/index.html">Open the full export matrix ↗</a></p>
            <div class="export-grid">{render_export_cards()}
            </div>
            <div class="analytics-exports">
                <div class="section-header compact-header"><div><span class="section-kicker">// raw telemetry</span><h2>Historical data exports</h2></div><span class="badge">2 formats</span></div>
                <div class="export-grid export-grid-compact">
                    <a href="exports/charts/historical_metrics.csv" download class="export-card compact"><span class="export-icon" aria-hidden="true">CSV</span><span class="export-card-copy"><h3>Historical CSV</h3><p>Excel-compatible trends</p></span><span class="download-badge">.csv ↗</span></a>
                    <a href="exports/charts/historical_metrics.json" download class="export-card compact"><span class="export-icon" aria-hidden="true">JSON</span><span class="export-card-copy"><h3>Historical JSON</h3><p>API-friendly metrics</p></span><span class="download-badge">.json ↗</span></a>
                </div>
            </div>
        </section>

        <footer class="footer">
            <p>// GENERATED {generated_at} · NODE: GITHUB_PAGES</p>
            <p>Monitoring Google Cloud and public IP ranges · <a href="https://github.com/m3hr4nn/googleipmonitor" target="_blank" rel="noopener">source on GitHub ↗</a> · <a href="exports/index.html">all exports ↗</a></p>
        </footer>
    </main>
</body>
</html>"""

    with open('index.html', 'w') as file:
        clean_html = '\n'.join(line.rstrip() for line in html.splitlines()) + '\n'
        file.write(clean_html)

    print("✅ HTML report generated: index.html")


if __name__ == '__main__':
    generate_html_report()
