import os
import json
import time
import requests
from glob import glob
from datetime import datetime, timezone
from typing import Dict, Optional, Set, Tuple


class GoogleIPMonitor:
    FETCH_ATTEMPTS = 4
    RETRY_BASE_DELAY = 1.0
    RETRY_MAX_DELAY = 16.0
    REQUEST_TIMEOUT = 15

    def __init__(self):
        self.urls = {
            'cloud': 'https://www.gstatic.com/ipranges/cloud.json',
            'goog': 'https://www.gstatic.com/ipranges/goog.json'
        }
        self.data_dir = 'data'
        self.telegram_token = os.getenv('TELEGRAM_BOT_TOKEN')
        self.telegram_chat_id = os.getenv('TELEGRAM_CHAT_ID')
        self.changes_log = os.path.join(self.data_dir, 'changes.jsonl')

        # Create data directory if it doesn't exist
        os.makedirs(self.data_dir, exist_ok=True)

    @staticmethod
    def utc_now_iso() -> str:
        return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    def fetch_url(self, name: str, url: str) -> Optional[Dict]:
        """Fetch a single URL with exponential backoff retries."""
        last_error = None
        for attempt in range(1, self.FETCH_ATTEMPTS + 1):
            try:
                response = requests.get(url, timeout=self.REQUEST_TIMEOUT)
                response.raise_for_status()
                return response.json()
            except Exception as e:
                last_error = e
                if attempt >= self.FETCH_ATTEMPTS:
                    break

                delay = min(
                    self.RETRY_BASE_DELAY * (2 ** (attempt - 1)),
                    self.RETRY_MAX_DELAY
                )
                response = getattr(e, 'response', None)
                if response is not None:
                    retry_after = response.headers.get('Retry-After')
                    if retry_after:
                        try:
                            delay = min(float(retry_after), self.RETRY_MAX_DELAY)
                        except ValueError:
                            pass
                print(
                    f"Error fetching {name} (attempt {attempt}/{self.FETCH_ATTEMPTS}): "
                    f"{e}; retrying in {delay:.1f}s"
                )
                time.sleep(delay)

        print(f"Error fetching {name} after {self.FETCH_ATTEMPTS} attempts: {last_error}")
        return None

    def fetch_ip_data(self) -> Dict:
        """Fetch current IP data from Google, retrying failed endpoints."""
        return {name: self.fetch_url(name, url) for name, url in self.urls.items()}

    def resolve_failed_sources(
        self, current_data: Dict, previous_data: Optional[Dict]
    ) -> Tuple[Optional[Dict], list]:
        """Fill failed endpoints with last-known data, or abort if unavailable.

        A partial fetch failure must never overwrite a good snapshot with null
        data. If a failed source has a previous value, reuse it and flag the
        source as stale; otherwise return None so the caller aborts the run.
        """
        stale_sources = []
        for source in self.urls:
            if current_data.get(source) is not None:
                continue
            if previous_data and previous_data.get(source):
                current_data[source] = previous_data[source]
                stale_sources.append(source)
                print(
                    f"Warning: fetch failed for '{source}'; "
                    "using last-known snapshot for this source"
                )
            else:
                print(
                    f"Fatal: fetch failed for '{source}' and no previous "
                    "snapshot is available"
                )
                return None, stale_sources
        return current_data, stale_sources

    def save_data(self, data: Dict, date: str):
        """Save IP data to the daily rollup atomically."""
        filename = os.path.join(self.data_dir, f'{date}.json')
        temp_filename = f'{filename}.tmp'
        with open(temp_filename, 'w') as f:
            json.dump(data, f, indent=2)
        os.replace(temp_filename, filename)
        print(f"Saved data to {filename}")

    def load_data(self, date: str) -> Dict:
        """Load IP data from file"""
        filename = os.path.join(self.data_dir, f'{date}.json')
        if not os.path.exists(filename):
            return None
        with open(filename, 'r') as f:
            return json.load(f)

    def load_latest_snapshot(self, current_date: str) -> Tuple[Optional[str], Optional[Dict]]:
        """Load the most recent snapshot available before this run.

        The workflow runs multiple times per day, while daily rollups use a
        date-only filename. On a same-day rerun, the existing file therefore
        represents the previous run and must be loaded before it is replaced.
        """
        current_filename = f'{current_date}.json'
        snapshot_files = sorted(
            filename for filename in glob(os.path.join(self.data_dir, '*.json'))
            if os.path.basename(filename) <= current_filename
        )

        if not snapshot_files:
            return None, None

        latest_file = snapshot_files[-1]
        snapshot_date = os.path.splitext(os.path.basename(latest_file))[0]
        with open(latest_file, 'r') as f:
            return snapshot_date, json.load(f)

    def load_last_event(self) -> Optional[Dict]:
        """Return the most recent entry from the append-only event log."""
        if not os.path.exists(self.changes_log):
            return None

        last_event = None
        with open(self.changes_log, 'r') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    last_event = json.loads(line)
                except json.JSONDecodeError:
                    continue
        return last_event

    def append_change_event(self, event: Dict):
        """Append a comparison event to data/changes.jsonl."""
        with open(self.changes_log, 'a') as f:
            f.write(json.dumps(event, sort_keys=True) + '\n')

    def extract_prefixes(self, data: Dict) -> Set[str]:
        """Extract all IP prefixes from data"""
        prefixes = set()

        if not data:
            return prefixes

        if data.get('cloud'):
            for prefix_entry in data['cloud'].get('prefixes', []):
                if 'ipv4Prefix' in prefix_entry:
                    prefixes.add(prefix_entry['ipv4Prefix'])
                if 'ipv6Prefix' in prefix_entry:
                    prefixes.add(prefix_entry['ipv6Prefix'])

        if data.get('goog'):
            for prefix_entry in data['goog'].get('prefixes', []):
                if 'ipv4Prefix' in prefix_entry:
                    prefixes.add(prefix_entry['ipv4Prefix'])
                if 'ipv6Prefix' in prefix_entry:
                    prefixes.add(prefix_entry['ipv6Prefix'])

        return prefixes

    def compare_data(self, old_data: Dict, new_data: Dict) -> Dict:
        """Compare two datasets and find differences"""
        if not new_data:
            return {
                'added': [],
                'removed': [],
                'total_current': 0,
                'total_previous': 0,
                'has_baseline': False,
                'has_changes': False
            }

        new_prefixes = self.extract_prefixes(new_data)

        if not old_data:
            return {
                'added': [],
                'removed': [],
                'total_current': len(new_prefixes),
                'total_previous': 0,
                'has_baseline': False,
                'has_changes': False
            }

        old_prefixes = self.extract_prefixes(old_data)

        added = new_prefixes - old_prefixes
        removed = old_prefixes - new_prefixes

        return {
            'added': sorted(list(added)),
            'removed': sorted(list(removed)),
            'total_current': len(new_prefixes),
            'total_previous': len(old_prefixes),
            'has_baseline': True,
            'has_changes': (
                len(added) > 0
                or len(removed) > 0
                or len(new_prefixes) != len(old_prefixes)
            )
        }

    def format_report(self, comparison: Dict, today: str, yesterday: str) -> str:
        """Format comparison results as a readable report"""
        report = f"📊 Google IP Ranges Report\n"
        report += f"📅 Date: {today}\n"
        report += f"{'='*40}\n\n"

        if not comparison['has_changes']:
            if comparison.get('has_baseline', False):
                report += "✅ No changes detected\n"
            else:
                report += "ℹ️ No previous snapshot available; baseline saved\n"
            report += f"📦 Total IP ranges: {comparison['total_current']}\n"
        else:
            report += "🔔 Changes detected!\n\n"

            if comparison['added']:
                report += f"➕ Added ({len(comparison['added'])}):\n"
                for ip in comparison['added'][:10]:  # Limit to first 10
                    report += f"  • {ip}\n"
                if len(comparison['added']) > 10:
                    report += f"  ... and {len(comparison['added']) - 10} more\n"
                report += "\n"

            if comparison['removed']:
                report += f"➖ Removed ({len(comparison['removed'])}):\n"
                for ip in comparison['removed'][:10]:  # Limit to first 10
                    report += f"  • {ip}\n"
                if len(comparison['removed']) > 10:
                    report += f"  ... and {len(comparison['removed']) - 10} more\n"
                report += "\n"

            report += f"📊 Statistics:\n"
            report += f"  Previous: {comparison['total_previous']} ranges\n"
            report += f"  Current: {comparison['total_current']} ranges\n"
            report += f"  Net change: {comparison['total_current'] - comparison['total_previous']:+d}\n"

        return report

    def send_telegram_message(self, message: str):
        """Send message to Telegram"""
        if not self.telegram_token or not self.telegram_chat_id:
            print("Telegram credentials not set")
            return False

        url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
        payload = {
            'chat_id': self.telegram_chat_id,
            'text': message,
            'parse_mode': 'HTML'
        }

        try:
            response = requests.post(url, json=payload, timeout=10)
            response.raise_for_status()
            print("Telegram message sent successfully")
            return True
        except Exception as e:
            print(f"Error sending Telegram message: {e}")
            return False

    def run(self):
        """Main execution flow"""
        timestamp = self.utc_now_iso()
        today = timestamp[:10]

        print(f"Fetching Google IP data for {timestamp}...")
        current_data = self.fetch_ip_data()

        # Load the previous run before replacing today's daily rollup.
        previous_date, previous_data = self.load_latest_snapshot(today)
        if previous_date:
            print(f"Comparing with previous snapshot: {previous_date}")
        else:
            print("No previous snapshot found; creating a baseline")

        # Keep last-known data for failed endpoints, or abort safely.
        current_data, stale_sources = self.resolve_failed_sources(
            current_data, previous_data
        )
        if current_data is None:
            print("Aborting without saving to protect the stored snapshot.")
            raise SystemExit(1)

        # Compare against the previous run (not the previous day).
        comparison = self.compare_data(previous_data, current_data)

        # Save the daily rollup only after comparison succeeds, so same-day
        # runs retain a usable baseline for the next run.
        self.save_data(current_data, today)

        previous_event = self.load_last_event()
        event = {
            'timestamp': timestamp,
            'date': today,
            'previous_timestamp': (
                previous_event.get('timestamp')
                if previous_event else previous_date
            ),
            'has_baseline': comparison['has_baseline'],
            'has_changes': comparison['has_changes'],
            'added': comparison['added'],
            'removed': comparison['removed'],
            'total_previous': comparison['total_previous'],
            'total_current': comparison['total_current'],
            'stale_sources': stale_sources,
        }
        self.append_change_event(event)

        # Generate report
        report = self.format_report(
            comparison, timestamp, previous_date or 'baseline'
        )
        if stale_sources:
            report += f"\n⚠️ Stale sources reused: {', '.join(stale_sources)}\n"
        print("\n" + report)

        # Send to Telegram
        self.send_telegram_message(report)


if __name__ == '__main__':
    monitor = GoogleIPMonitor()
    monitor.run()
