import os
import json
from datetime import datetime, timezone
from glob import glob


def utc_timestamp():
    """Return the current UTC timestamp for export headers."""
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')


class FirewallRulesGenerator:
    EXPORT_CARDS = [
        ('iptables.sh', 'iptables + ipset', 'Linux firewall rules with O(1) ipset lookups', '🐧', 'Download .sh'),
        ('nftables.conf', 'nftables', 'Linux nftables sets and rules', '🐧', 'Download .conf'),
        ('ufw-rules.sh', 'UFW', 'Ubuntu/Debian Uncomplicated Firewall rules', '🛡️', 'Download .sh'),
        ('aws-security-group.json', 'AWS Security Group', 'Amazon Web Services (60-rule default quota applies)', '☁️', 'Download .json'),
        ('aws-waf-ipset-v4.json', 'AWS WAF IP Set (IPv4)', 'WAFv2 IP set, up to 10,000 CIDRs', '☁️', 'Download .json'),
        ('aws-waf-ipset-v6.json', 'AWS WAF IP Set (IPv6)', 'WAFv2 IP set, up to 10,000 CIDRs', '☁️', 'Download .json'),
        ('azure-nsg.json', 'Azure NSG', 'Grouped NSG rules using sourceAddressPrefixes', '🔷', 'Download .json'),
        ('cloudflare-list.json', 'Cloudflare IP List', 'Custom IP list payload for the Lists API', '🧡', 'Download .json'),
        ('cisco-acl.txt', 'Cisco ACL', 'Cisco IOS access lists', '🌐', 'Download .txt'),
        ('pfsense-alias.txt', 'pfSense', 'pfSense firewall alias', '🛡️', 'Download .txt'),
        ('mikrotik.rsc', 'MikroTik', 'RouterOS address-list script', '🔧', 'Download .rsc'),
        ('terraform.tf', 'Terraform', 'Reusable locals with IPv4/IPv6 CIDR lists', '🏗️', 'Download .tf'),
        ('ansible-playbook.yml', 'Ansible', 'Playbook that deploys an nftables table', '⚙️', 'Download .yml'),
        ('plain-text.txt', 'Plain Text', 'Simple text list', '📄', 'Download .txt'),
        ('export.csv', 'CSV', 'Comma-separated values', '📊', 'Download .csv'),
        ('export.json', 'JSON', 'Structured JSON data', '📦', 'Download .json'),
    ]

    def __init__(self):
        self.data_dir = 'data'
        self.export_dir = 'exports'
        os.makedirs(self.export_dir, exist_ok=True)

    def load_latest_data(self):
        """Load the most recent IP data"""
        data_files = sorted(glob(os.path.join(self.data_dir, '*.json')))
        if not data_files:
            print("No data files found")
            return None

        latest_file = data_files[-1]
        print(f"Loading data from: {latest_file}")

        with open(latest_file, 'r') as f:
            return json.load(f)

    def extract_prefixes(self, data):
        """Extract IPv4 and IPv6 prefixes separately"""
        ipv4_prefixes = []
        ipv6_prefixes = []

        if data.get('cloud'):
            for p in data['cloud'].get('prefixes', []):
                if 'ipv4Prefix' in p:
                    ipv4_prefixes.append(p['ipv4Prefix'])
                if 'ipv6Prefix' in p:
                    ipv6_prefixes.append(p['ipv6Prefix'])

        if data.get('goog'):
            for p in data['goog'].get('prefixes', []):
                if 'ipv4Prefix' in p:
                    ipv4_prefixes.append(p['ipv4Prefix'])
                if 'ipv6Prefix' in p:
                    ipv6_prefixes.append(p['ipv6Prefix'])

        return sorted(set(ipv4_prefixes)), sorted(set(ipv6_prefixes))

    def generate_iptables(self, ipv4_prefixes, ipv6_prefixes):
        """Generate ipset-backed iptables rules for O(1) packet matching."""
        lines = [
            "#!/bin/bash",
            "# Google IP Ranges - iptables rules backed by ipset",
            f"# Generated: {utc_timestamp()}",
            "# Requires: iptables, ip6tables and ipset (apt install ipset / dnf install ipset)",
            "# ipset keeps the ranges in hash tables so packets are matched in O(1)",
            "# instead of walking a linear chain of hundreds of iptables rules.",
            "set -euo pipefail",
            "",
            'IPSET_V4="google_ips_v4"',
            'IPSET_V6="google_ips_v6"',
            "",
            "# Create the sets if needed, then flush and reload them.",
            'ipset create "$IPSET_V4" hash:net family inet hashsize 2048 maxelem 65536 -exist',
            'ipset create "$IPSET_V6" hash:net family inet6 hashsize 1024 maxelem 65536 -exist',
            'ipset flush "$IPSET_V4"',
            'ipset flush "$IPSET_V6"',
            "",
            "# IPv4 ranges",
        ]
        for ip in ipv4_prefixes:
            lines.append(f'ipset add "$IPSET_V4" {ip} -exist')

        lines.extend(["", "# IPv6 ranges"])
        for ip in ipv6_prefixes:
            lines.append(f'ipset add "$IPSET_V6" {ip} -exist')

        lines.extend([
            "",
            "# Add the set-matching jump rules once (idempotently).",
            'iptables -C INPUT -m set --match-set "$IPSET_V4" src -j ACCEPT 2>/dev/null || \\',
            '    iptables -I INPUT -m set --match-set "$IPSET_V4" src -j ACCEPT',
            'ip6tables -C INPUT -m set --match-set "$IPSET_V6" src -j ACCEPT 2>/dev/null || \\',
            '    ip6tables -I INPUT -m set --match-set "$IPSET_V6" src -j ACCEPT',
        ])
        return "\n".join(lines)

    @staticmethod
    def _nft_set_lines(name, addr_type, prefixes):
        """Render an nftables interval set block."""
        lines = [
            f"    set {name} {{",
            f"        type {addr_type}",
            "        flags interval",
            "        elements = {",
        ]
        if prefixes:
            lines.append(",\n".join(f"            {ip}" for ip in prefixes))
        lines.extend([
            "        }",
            "    }",
        ])
        return lines

    def generate_nftables(self, ipv4_prefixes, ipv6_prefixes):
        """Generate an nftables configuration with interval sets."""
        lines = [
            "#!/usr/sbin/nft -f",
            "# Google IP Ranges - nftables configuration",
            f"# Generated: {utc_timestamp()}",
            "# Load with: nft -f nftables.conf",
            "",
            "table inet google_ips {",
        ]
        if ipv4_prefixes:
            lines.extend(self._nft_set_lines("google_ips_v4", "ipv4_addr", ipv4_prefixes))
            lines.append("")
        if ipv6_prefixes:
            lines.extend(self._nft_set_lines("google_ips_v6", "ipv6_addr", ipv6_prefixes))
            lines.append("")

        lines.extend([
            "    chain input {",
            "        type filter hook input priority 0; policy accept;",
        ])
        if ipv4_prefixes:
            lines.append("        ip saddr @google_ips_v4 accept")
        if ipv6_prefixes:
            lines.append("        ip6 saddr @google_ips_v6 accept")
        lines.extend([
            "    }",
            "}",
        ])
        return "\n".join(lines)

    def generate_ufw(self, ipv4_prefixes, ipv6_prefixes):
        """Generate UFW rules (one rule per CIDR)."""
        lines = [
            "#!/bin/bash",
            "# Google IP Ranges - UFW rules",
            f"# Generated: {utc_timestamp()}",
            "# Note: UFW stores one rule per CIDR, which adds "
            f"{len(ipv4_prefixes) + len(ipv6_prefixes)} rules.",
            "# For large lists prefer the nftables or iptables + ipset export.",
            "set -euo pipefail",
            "",
        ]
        for ip in ipv4_prefixes:
            lines.append(f"ufw allow from {ip} comment 'Google IPv4'")
        for ip in ipv6_prefixes:
            lines.append(f"ufw allow from {ip} comment 'Google IPv6'")
        return "\n".join(lines)

    def generate_aws_security_group(self, ipv4_prefixes, ipv6_prefixes):
        """Generate AWS Security Group JSON with prefixes grouped into arrays."""
        rules = {
            "Description": (
                "Google IP Ranges Security Group. AWS counts every CIDR block as one "
                "rule (default quota: 60 inbound rules per group), so large lists need "
                "a quota increase or the AWS WAF IP set export."
            ),
            "GroupName": "google-ip-ranges",
            "IpPermissions": []
        }

        if ipv4_prefixes:
            rules["IpPermissions"].append({
                "IpProtocol": "-1",
                "IpRanges": [
                    {"CidrIp": ip, "Description": "Google IP Range"}
                    for ip in ipv4_prefixes
                ],
            })

        if ipv6_prefixes:
            rules["IpPermissions"].append({
                "IpProtocol": "-1",
                "Ipv6Ranges": [
                    {"CidrIpv6": ip, "Description": "Google IPv6 Range"}
                    for ip in ipv6_prefixes
                ],
            })

        return json.dumps(rules, indent=2)

    def generate_aws_waf_ipset(self, version, prefixes):
        """Generate an AWS WAFv2 IP set payload for one IP version."""
        suffix = 'v4' if version == 'IPV4' else 'v6'
        payload = {
            "Name": f"google-ip-ranges-{suffix}",
            "Scope": "REGIONAL",
            "IPAddressVersion": version,
            "Addresses": prefixes,
        }
        return json.dumps(payload, indent=2)

    def generate_azure_nsg(self, ipv4_prefixes, ipv6_prefixes):
        """Generate Azure NSG JSON grouped into sourceAddressPrefixes rules.

        Azure allows up to 4,000 prefixes per rule, so the ranges are chunked
        to stay within that limit instead of creating one rule per prefix.
        """
        rules = {"securityRules": []}
        max_prefixes_per_rule = 4000

        def add_rules(base_name, prefixes, start_priority):
            for chunk_index, offset in enumerate(
                range(0, len(prefixes), max_prefixes_per_rule)
            ):
                chunk = prefixes[offset:offset + max_prefixes_per_rule]
                name = (
                    base_name if chunk_index == 0
                    else f"{base_name}_{chunk_index + 1}"
                )
                rules["securityRules"].append({
                    "name": name,
                    "properties": {
                        "protocol": "*",
                        "sourcePortRange": "*",
                        "destinationPortRange": "*",
                        "sourceAddressPrefixes": chunk,
                        "destinationAddressPrefix": "*",
                        "access": "Allow",
                        "priority": start_priority + chunk_index,
                        "direction": "Inbound"
                    }
                })

        add_rules("AllowGoogleIPv4", ipv4_prefixes, 100)
        add_rules("AllowGoogleIPv6", ipv6_prefixes, 2000)

        return json.dumps(rules, indent=2)

    def generate_cloudflare_list(self, ipv4_prefixes, ipv6_prefixes):
        """Generate a Cloudflare custom IP list payload for the Lists API."""
        items = [
            {"ip": ip, "comment": "Google IPv4"} for ip in ipv4_prefixes
        ]
        items.extend(
            {"ip": ip, "comment": "Google IPv6"} for ip in ipv6_prefixes
        )
        payload = {
            "name": "google_ip_ranges",
            "kind": "ip",
            "description": f"Google IP ranges - generated {utc_timestamp()}",
            "items": items,
        }
        return json.dumps(payload, indent=2)

    def generate_cisco_acl(self, ipv4_prefixes, ipv6_prefixes):
        """Generate Cisco ACL configuration"""
        rules = []
        rules.append("! Google IP Ranges - Cisco ACL")
        rules.append(f"! Generated: {utc_timestamp()}")
        rules.append("!")
        rules.append("ip access-list extended GOOGLE-IPS-V4")

        for ip in ipv4_prefixes:
            # Convert CIDR to wildcard mask
            network, prefix = ip.split('/')
            prefix_int = int(prefix)
            wildcard_bits = 32 - prefix_int
            wildcard = '.'.join([str((0xFFFFFFFF >> (32 - wildcard_bits)) >> (i * 8) & 0xFF)
                                for i in range(3, -1, -1)])
            rules.append(f" permit ip {network} {wildcard} any")

        rules.append("!")
        rules.append("ipv6 access-list GOOGLE-IPS-V6")
        for ip in ipv6_prefixes:
            rules.append(f" permit ipv6 {ip} any")

        rules.append("!")

        return "\n".join(rules)

    def generate_pfsense(self, ipv4_prefixes, ipv6_prefixes):
        """Generate pfSense alias configuration"""
        rules = []
        rules.append("# Google IP Ranges - pfSense Alias")
        rules.append(f"# Generated: {utc_timestamp()}")
        rules.append("# Import via Firewall > Aliases > Import")
        rules.append("")

        rules.append("# IPv4 Networks")
        for ip in ipv4_prefixes:
            rules.append(ip)

        rules.append("")
        rules.append("# IPv6 Networks")
        for ip in ipv6_prefixes:
            rules.append(ip)

        return "\n".join(rules)

    def generate_terraform(self, ipv4_prefixes, ipv6_prefixes):
        """Generate Terraform locals containing the CIDR lists."""
        def render_list(name, values):
            entries = ",\n".join(f'    "{value}"' for value in values)
            body = f"\n{entries}\n  " if entries else ""
            return f"  {name} = [{body}]"

        return "\n".join([
            "# Google IP Ranges - Terraform locals",
            f"# Generated: {utc_timestamp()}",
            "# Reference local.google_ipv4_cidrs / local.google_ipv6_cidrs from",
            "# security group, firewall or WAF resources.",
            "",
            "locals {",
            render_list("google_ipv4_cidrs", ipv4_prefixes),
            "",
            render_list("google_ipv6_cidrs", ipv6_prefixes),
            "}",
            "",
        ])

    def generate_ansible(self, ipv4_prefixes, ipv6_prefixes):
        """Generate an Ansible playbook that deploys an nftables table."""
        ipv4_yaml = "\n".join(f'      - "{ip}"' for ip in ipv4_prefixes)
        ipv6_yaml = "\n".join(f'      - "{ip}"' for ip in ipv6_prefixes)
        return f"""---
# Google IP Ranges - Ansible playbook (nftables)
# Generated: {utc_timestamp()}
- name: Allow Google IP ranges via nftables
  hosts: all
  become: true
  vars:
    google_ipv4_ranges:
{ipv4_yaml}
    google_ipv6_ranges:
{ipv6_yaml}
  tasks:
    - name: Install nftables
      ansible.builtin.package:
        name: nftables
        state: present

    - name: Ensure nftables include directory exists
      ansible.builtin.file:
        path: /etc/nftables.d
        state: directory
        mode: "0755"

    - name: Deploy Google IP nftables table
      ansible.builtin.copy:
        dest: /etc/nftables.d/google-ips.nft
        mode: "0644"
        content: |
          table inet google_ips {{
            set google_ips_v4 {{
              type ipv4_addr
              flags interval
              elements = {{ {{{{ google_ipv4_ranges | join(', ') }}}} }}
            }}
            set google_ips_v6 {{
              type ipv6_addr
              flags interval
              elements = {{ {{{{ google_ipv6_ranges | join(', ') }}}} }}
            }}
            chain input {{
              type filter hook input priority 0; policy accept;
              ip saddr @google_ips_v4 accept
              ip6 saddr @google_ips_v6 accept
            }}
          }}
      notify: Reload nftables

  handlers:
    - name: Reload nftables
      ansible.builtin.service:
        name: nftables
        state: reloaded
"""

    def generate_plain_text(self, ipv4_prefixes, ipv6_prefixes):
        """Generate plain text list"""
        rules = []
        rules.append(f"Google IP Ranges - Plain Text")
        rules.append(f"Generated: {utc_timestamp()}")
        rules.append(f"Total IPv4: {len(ipv4_prefixes)}")
        rules.append(f"Total IPv6: {len(ipv6_prefixes)}")
        rules.append("")
        rules.append("=== IPv4 Ranges ===")
        rules.extend(ipv4_prefixes)
        rules.append("")
        rules.append("=== IPv6 Ranges ===")
        rules.extend(ipv6_prefixes)

        return "\n".join(rules)

    def generate_csv(self, ipv4_prefixes, ipv6_prefixes):
        """Generate CSV format"""
        lines = []
        lines.append("type,prefix,description")

        for ip in ipv4_prefixes:
            lines.append(f"IPv4,{ip},Google IP Range")

        for ip in ipv6_prefixes:
            lines.append(f"IPv6,{ip},Google IP Range")

        return "\n".join(lines)

    def generate_json_export(self, ipv4_prefixes, ipv6_prefixes):
        """Generate JSON export"""
        data = {
            "generated_at": utc_timestamp(),
            "total_ranges": len(ipv4_prefixes) + len(ipv6_prefixes),
            "ipv4": {
                "count": len(ipv4_prefixes),
                "ranges": ipv4_prefixes
            },
            "ipv6": {
                "count": len(ipv6_prefixes),
                "ranges": ipv6_prefixes
            }
        }
        return json.dumps(data, indent=2)

    def generate_mikrotik(self, ipv4_prefixes, ipv6_prefixes):
        """Generate MikroTik RouterOS script"""
        rules = []
        rules.append("# Google IP Ranges - MikroTik RouterOS")
        rules.append(f"# Generated: {utc_timestamp()}")
        rules.append("")
        rules.append("# Create address list")
        rules.append("/ip firewall address-list")

        for ip in ipv4_prefixes:
            rules.append(f"add list=google-ips address={ip} comment=\"Google IPv4\"")

        rules.append("")
        rules.append("/ipv6 firewall address-list")
        for ip in ipv6_prefixes:
            rules.append(f"add list=google-ips-v6 address={ip} comment=\"Google IPv6\"")

        return "\n".join(rules)

    def generate_all(self):
        """Generate all firewall formats"""
        print("Loading latest IP data...")
        data = self.load_latest_data()
        if not data:
            return

        ipv4_prefixes, ipv6_prefixes = self.extract_prefixes(data)
        print(f"Found {len(ipv4_prefixes)} IPv4 and {len(ipv6_prefixes)} IPv6 ranges")

        formats = {
            'iptables.sh': self.generate_iptables,
            'nftables.conf': self.generate_nftables,
            'ufw-rules.sh': self.generate_ufw,
            'aws-security-group.json': self.generate_aws_security_group,
            'aws-waf-ipset-v4.json': lambda v4, v6: self.generate_aws_waf_ipset('IPV4', v4),
            'aws-waf-ipset-v6.json': lambda v4, v6: self.generate_aws_waf_ipset('IPV6', v6),
            'azure-nsg.json': self.generate_azure_nsg,
            'cloudflare-list.json': self.generate_cloudflare_list,
            'cisco-acl.txt': self.generate_cisco_acl,
            'pfsense-alias.txt': self.generate_pfsense,
            'mikrotik.rsc': self.generate_mikrotik,
            'terraform.tf': self.generate_terraform,
            'ansible-playbook.yml': self.generate_ansible,
            'plain-text.txt': self.generate_plain_text,
            'export.csv': self.generate_csv,
            'export.json': self.generate_json_export
        }

        for filename, generator in formats.items():
            output = generator(ipv4_prefixes, ipv6_prefixes)
            filepath = os.path.join(self.export_dir, filename)
            with open(filepath, 'w') as f:
                f.write(output)
            print(f"✅ Generated: {filepath}")

        # Generate index.html for exports directory
        self.generate_exports_index(ipv4_prefixes, ipv6_prefixes, len(formats))
        print(f"✅ Generated: {os.path.join(self.export_dir, 'index.html')}")

    def generate_exports_index(self, ipv4_prefixes, ipv6_prefixes, format_count=None):
        """Generate an index page for the exports directory"""
        if format_count is None:
            format_count = len(self.EXPORT_CARDS)

        cards = []
        for filename, title, description, icon, badge in self.EXPORT_CARDS:
            cards.append(f"""
                    <a href="{filename}" download class="export-card">
                        <div class="export-icon">{icon}</div>
                        <h3>{title}</h3>
                        <p>{description}</p>
                        <span class="download-badge">{badge}</span>
                    </a>""")
        cards_html = "\n".join(cards)

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Google IP Monitor - Firewall Rules Export</title>
    <link rel="stylesheet" href="../styles.css">
</head>
<body>
    <header class="header">
        <div class="header-content">
            <div class="header-left">
                <div class="logo">
                    <span class="logo-icon">🔥</span>
                    <h1>Firewall Rules Export</h1>
                </div>
            </div>
            <div class="header-right">
                <a href="../index.html" style="color: var(--accent-blue); text-decoration: none;">← Back to Dashboard</a>
            </div>
        </div>
    </header>

    <div class="container">
        <div class="content">
            <div class="stats">
                <div class="stat-card">
                    <h3>IPv4 Ranges</h3>
                    <div class="number">{len(ipv4_prefixes):,}</div>
                </div>
                <div class="stat-card">
                    <h3>IPv6 Ranges</h3>
                    <div class="number">{len(ipv6_prefixes):,}</div>
                </div>
                <div class="stat-card">
                    <h3>Export Formats</h3>
                    <div class="number">{format_count}</div>
                </div>
            </div>

            <div class="changes-section">
                <div class="section-header">
                    <h2>Available Export Formats</h2>
                </div>

                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(350px, 1fr)); gap: 16px;">{cards_html}
                </div>
            </div>
        </div>
    </div>

    <style>
        .export-card {{
            background-color: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            padding: 24px;
            text-decoration: none;
            display: flex;
            flex-direction: column;
            align-items: center;
            text-align: center;
            transition: all 0.2s ease;
            cursor: pointer;
        }}

        .export-card:hover {{
            background-color: var(--bg-tertiary);
            border-color: var(--accent-blue);
            transform: translateY(-4px);
            box-shadow: 0 8px 16px rgba(0,0,0,0.3);
        }}

        .export-icon {{
            font-size: 48px;
            margin-bottom: 12px;
        }}

        .export-card h3 {{
            color: var(--text-primary);
            font-size: 18px;
            font-weight: 500;
            margin-bottom: 8px;
        }}

        .export-card p {{
            color: var(--text-secondary);
            font-size: 14px;
            margin-bottom: 16px;
        }}

        .download-badge {{
            background-color: var(--accent-blue);
            color: var(--bg-primary);
            padding: 8px 16px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 500;
        }}

        .export-card:hover .download-badge {{
            background-color: var(--accent-green);
        }}
    </style>
</body>
</html>"""

        filepath = os.path.join(self.export_dir, 'index.html')
        with open(filepath, 'w') as f:
            f.write(html)


if __name__ == '__main__':
    generator = FirewallRulesGenerator()
    generator.generate_all()
