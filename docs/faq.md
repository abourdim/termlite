# TermLite FAQ

## DHCP Server

### DHCP won't start: "Failed to fetch"

The browser cannot reach the DHCP API endpoint. Common causes:

- **Server not running** — Start TermLite first: `python -m backend.main`
- **Auth token expired** — The UI will auto-prompt for your password. If not, go to Settings and log in manually.
- **Wrong port** — Ensure you're accessing the correct TermLite port (default 8443).

### DHCP won't start: "Permission denied"

DHCP uses UDP port 67, which is a privileged port (< 1024). You need one of:

```bash
# Option 1: Grant capability to Python binary (recommended)
sudo setcap cap_net_bind_service=+ep $(which python3)

# Option 2: Run as root (not recommended)
sudo python -m backend.main
```

For Docker, add capabilities in `docker-compose.yml`:

```yaml
cap_add:
  - NET_BIND_SERVICE
  - NET_ADMIN
```

### DHCP won't start: "Port 67 bind failed: Address already in use"

Another DHCP server is already using port 67. Check and stop it:

```bash
# Find what's using port 67
sudo ss -ulnp | grep :67

# Common culprits
sudo systemctl stop isc-dhcp-server
sudo systemctl stop dnsmasq
```

### How do I change DHCP configuration?

Two ways — both use the same config file (`~/.config/termlite/dhcp.conf`):

**Web UI:**
1. Go to the DHCP tab
2. Edit the fields (Pool Start, Pool End, Subnet, Gateway, DNS, Domain, Lease, Server IP)
3. Click **Save Config**
4. Restart DHCP server to apply changes

**TUI (terminal):**
```bash
python tools/dhcp_config.py          # Interactive editor
python tools/dhcp_config.py --show   # View current config
```

### How do I test DHCP without a real client?

```bash
# Find your network interface name
ip -br link show

# Send a DHCP discover
sudo nmap --script broadcast-dhcp-discover -e <interface>
# Example: sudo nmap --script broadcast-dhcp-discover -e wlp3s0
```

You should see a DHCPOFFER response with your configured pool, gateway, DNS, etc.

### DHCP in Docker

DHCP broadcasts don't work with Docker's default bridge networking. You need:

```yaml
services:
  termlite:
    network_mode: host
    cap_add:
      - NET_BIND_SERVICE
      - NET_ADMIN
```

`network_mode: host` lets the container send/receive broadcast packets on the host network.

### Leases show 0 after a DHCP discover

Normal. `nmap --script broadcast-dhcp-discover` only does a DISCOVER (gets an OFFER) but never sends a REQUEST. No lease is actually assigned. A real DHCP client (e.g. `dhclient`) will complete the full DORA handshake (Discover → Offer → Request → Ack).

## General

### How do I reset my password?

Delete the vault file and restart:

```bash
rm ~/.local/share/termlite/vault.json
```

On next login, a new vault will be initialized with whatever password you enter.

### Where is data stored?

| Data | Location |
|------|----------|
| DHCP config | `~/.config/termlite/dhcp.conf` |
| Vault (credentials) | `~/.local/share/termlite/vault.json` |
| Leases, logs, scans | `~/.local/share/termlite/` |
| Docker data | `/data` (mounted volume) |

### How do I run TermLite on a different port?

```bash
TERMLITE_PORT=9090 python -m backend.main
```

Or in Docker:

```yaml
environment:
  - TERMLITE_PORT=9090
```
