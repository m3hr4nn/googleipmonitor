"""
Chart Export Service - Microservice 4

Responsibilities:
- Export chart data in multiple formats
- Generate CSV files for Excel analysis
- Create JSON API endpoints
- Save exports to exports/charts/ directory

This service provides data portability and external integration.
"""

import os
import json
import csv
from typing import Dict, List
from datetime import datetime, timezone


class ChartExportService:
    """
    Microservice for exporting chart data.
    Single Responsibility: Multi-format data export.
    """

    def __init__(self, export_dir: str = 'exports/charts'):
        self.export_dir = export_dir
        os.makedirs(export_dir, exist_ok=True)

    def export_to_csv(self, metrics: Dict) -> str:
        """
        Export historical metrics to CSV format.

        Returns:
            Path to generated CSV file
        """
        csv_file = os.path.join(self.export_dir, 'historical_metrics.csv')

        timestamps = metrics.get('timestamps', [])
        total_ranges = metrics.get('total_ranges', [])
        ipv4_counts = metrics.get('ipv4_counts', [])
        ipv6_counts = metrics.get('ipv6_counts', [])
        daily_added = metrics.get('daily_added', [])
        daily_removed = metrics.get('daily_removed', [])

        try:
            with open(csv_file, 'w', newline='') as f:
                writer = csv.writer(f, lineterminator='\n')

                # Write header
                writer.writerow([
                    'Date',
                    'Total Ranges',
                    'IPv4 Count',
                    'IPv6 Count',
                    'Daily Added',
                    'Daily Removed',
                    'Net Change'
                ])

                # Write data rows
                for i in range(len(timestamps)):
                    net_change = daily_added[i] - daily_removed[i] if i < len(daily_added) and i < len(daily_removed) else 0
                    writer.writerow([
                        timestamps[i],
                        total_ranges[i] if i < len(total_ranges) else 0,
                        ipv4_counts[i] if i < len(ipv4_counts) else 0,
                        ipv6_counts[i] if i < len(ipv6_counts) else 0,
                        daily_added[i] if i < len(daily_added) else 0,
                        daily_removed[i] if i < len(daily_removed) else 0,
                        net_change
                    ])

            print(f"✅ CSV export: {csv_file}")
            return csv_file

        except Exception as e:
            print(f"❌ Error exporting CSV: {e}")
            return ""

    def export_to_json(self, metrics: Dict) -> str:
        """
        Export metrics to JSON format (API-friendly).

        Returns:
            Path to generated JSON file
        """
        json_file = os.path.join(self.export_dir, 'historical_metrics.json')

        try:
            export_data = {
                'data': {
                    'timestamps': metrics.get('timestamps', []),
                    'total_ranges': metrics.get('total_ranges', []),
                    'ipv4_counts': metrics.get('ipv4_counts', []),
                    'ipv6_counts': metrics.get('ipv6_counts', []),
                    'daily_added': metrics.get('daily_added', []),
                    'daily_removed': metrics.get('daily_removed', [])
                },
                'summary': metrics.get('summary', {}),
                'metadata': {
                    'exported_at': datetime.now().isoformat(),
                    'service': 'ChartExportService',
                    'version': '1.1.0',
                    'format': 'json'
                }
            }

            with open(json_file, 'w') as f:
                json.dump(export_data, f, indent=2)

            print(f"✅ JSON export: {json_file}")
            return json_file

        except Exception as e:
            print(f"❌ Error exporting JSON: {e}")
            return ""

    def generate_exports_index(self) -> str:
        """
        Generate an index.html page for chart exports directory.

        Returns:
            Path to generated index file
        """
        index_file = os.path.join(self.export_dir, 'index.html')

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="theme-color" content="#05060d">
    <title>Google IP Monitor // Telemetry Vault</title>
    <link rel="stylesheet" href="../../styles.css">
</head>
<body>
    <a class="skip-link" href="#telemetry-exports">Skip to content</a>
    <div class="ambient-glow glow-a" aria-hidden="true"></div>
    <div class="ambient-glow glow-b" aria-hidden="true"></div>
    <div class="scanline-overlay" aria-hidden="true"></div>

    <header class="site-header">
        <div class="header-content">
            <a class="brand" href="../../index.html" aria-label="Google IP Monitor home">
                <span class="brand-mark" aria-hidden="true">
                    <svg viewBox="0 0 32 32" role="img"><path d="M4 8V4h4M28 8V4h-4M4 24v4h4M28 24v4h-4"/><circle cx="16" cy="16" r="5"/><path d="M16 5v4M16 23v4M5 16h4M23 16h4"/></svg>
                </span>
                <span class="brand-copy"><strong>NETGRID<span>//</span>TELEMETRY</strong><small>historical vault</small></span>
            </a>
            <div class="last-update"><a href="../../index.html" style="color: var(--cyan); text-decoration: none;">← BACK TO DASHBOARD</a></div>
        </div>
    </header>

    <main class="container" id="telemetry-exports">
        <div class="content">
            <div class="changes-section">
                <div class="section-header">
                    <div><span class="section-kicker">// telemetry archive</span><h2>Historical data exports</h2></div>
                    <span class="badge">2 formats</span>
                </div>

                <div class="export-grid export-grid-compact">
                    <a href="historical_metrics.csv" download class="export-card">
                        <span class="export-icon" aria-hidden="true">CSV</span>
                        <span class="export-card-copy"><h3>Historical CSV</h3><p>Excel-compatible spreadsheet</p></span>
                        <span class="download-badge">.csv ↗</span>
                    </a>

                    <a href="historical_metrics.json" download class="export-card">
                        <span class="export-icon" aria-hidden="true">JSON</span>
                        <span class="export-card-copy"><h3>Historical JSON</h3><p>API-friendly format</p></span>
                        <span class="download-badge">.json ↗</span>
                    </a>
                </div>
            </div>
        </div>

        <footer class="footer">
            <p>// GENERATED {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')} · NODE: GITHUB_PAGES</p>
            <p>Google IP Monitor · Historical Analytics Exports</p>
        </footer>
    </main>
</body>
</html>"""

        try:
            with open(index_file, 'w') as f:
                f.write(html)

            print(f"✅ Export index: {index_file}")
            return index_file

        except Exception as e:
            print(f"❌ Error generating export index: {e}")
            return ""

    def export_all(self, metrics: Dict) -> Dict:
        """
        Execute all export operations.

        Returns:
            Dict containing paths to all generated exports
        """
        exports = {
            'csv': self.export_to_csv(metrics),
            'json': self.export_to_json(metrics),
            'index': self.generate_exports_index()
        }

        return exports

    def run(self, metrics: Dict) -> Dict:
        """
        Execute the chart export service.

        Args:
            metrics: Aggregated metrics from DataAggregatorService

        Returns:
            Dict containing paths to exported files
        """
        print("📤 Exporting chart data...")
        exports = self.export_all(metrics)
        print(f"✅ Exported {len([v for v in exports.values() if v])} files")

        return exports


def main():
    """Standalone execution for testing"""
    import os

    # Load metrics from cache
    metrics_file = 'cache/metrics.json'
    if not os.path.exists(metrics_file):
        print("❌ No metrics cache found. Run aggregator_service.py first.")
        return

    with open(metrics_file, 'r') as f:
        metrics = json.load(f)

    service = ChartExportService()
    exports = service.run(metrics)

    print("\n" + "="*50)
    print("Chart Export Service - Results")
    print("="*50)
    for format_name, file_path in exports.items():
        status = "✅" if file_path else "❌"
        print(f"{status} {format_name}: {file_path}")
    print("="*50)


if __name__ == '__main__':
    main()
