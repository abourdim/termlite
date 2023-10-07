"""
TermLite v5 — Lite DHCP Server
Minimal DHCP server for lab/pentest environments.
Assigns IPs from a pool, tracks leases, logs to timeline.
UDP port 67 (server) / 68 (client).

DHCP message format (simplified):
  op(1) htype(1) hlen(1) hops(1) xid(4) secs(2) flags(2)
  ciaddr(4) yiaddr(4) siaddr(4) giaddr(4)
  chaddr(16) sname(64) file(128)
  magic_cookie(4) options(variable)
"""
import asyncio
import base64
import json
import struct
import time
import socket
import logging
from collections import deque
from pathlib import Path
from dataclasses import dataclass, field
from backend.store import JsonStore, AppendLog
from backend.pulse.timeline import timeline

CONF_FILE = Path.home() / ".config" / "termlite" / "dhcp.conf"

logger = logging.getLogger("termlite.dhcp")
_leases = JsonStore("dhcp_leases")
_dhcp_log = AppendLog("dhcp_log", max_lines=50000)
_running = False
_transport = None
_protocol = None
_frames: deque = deque(maxlen=200)
_frame_id = 0

MAGIC_COOKIE = b'\x63\x82\x53\x63'

# DHCP Message Types
DISCOVER = 1
OFFER = 2
REQUEST = 3
DECLINE = 4
ACK = 5
NAK = 6
RELEASE = 7
INFORM = 8

MSG_NAMES = {1: "DISCOVER", 2: "OFFER", 3: "REQUEST", 4: "DECLINE",
             5: "ACK", 6: "NAK", 7: "RELEASE", 8: "INFORM"}

# DHCP option code → (name, parser_type)
# parser_type: "ip", "ips", "u8", "u16", "u32", "str", "hex", "msgtype", "bytes"
OPTION_NAMES = {
    1: ("Subnet Mask", "ip"), 2: ("Time Offset", "u32"),
    3: ("Router", "ips"), 4: ("Time Server", "ips"),
    6: ("DNS Server", "ips"), 12: ("Hostname", "str"),
    15: ("Domain Name", "str"), 26: ("MTU", "u16"),
    28: ("Broadcast Address", "ip"), 33: ("Static Route", "ips"),
    42: ("NTP Server", "ips"), 43: ("Vendor Specific", "hex"),
    50: ("Requested IP", "ip"), 51: ("Lease Time", "u32"),
    53: ("Message Type", "msgtype"), 54: ("Server Identifier", "ip"),
    55: ("Parameter Request List", "bytes"), 57: ("Max Message Size", "u16"),
    58: ("Renewal Time (T1)", "u32"), 59: ("Rebinding Time (T2)", "u32"),
    60: ("Vendor Class", "str"), 61: ("Client Identifier", "hex"),
    81: ("FQDN", "str"), 119: ("Domain Search", "str"),
    121: ("Classless Static Route", "hex"), 255: ("End", "none"),
}

OP_NAMES = {1: "BOOTREQUEST", 2: "BOOTREPLY"}
HTYPE_NAMES = {1: "Ethernet (10Mb)", 6: "IEEE 802", 15: "Frame Relay"}


def _parse_option_value(code: int, raw: bytes) -> str:
    """Parse a DHCP option value into a human-readable string."""
    info = OPTION_NAMES.get(code)
    ptype = info[1] if info else "hex"
    try:
        if ptype == "ip" and len(raw) == 4:
            return socket.inet_ntoa(raw)
        if ptype == "ips" and len(raw) >= 4:
            return ", ".join(socket.inet_ntoa(raw[i:i+4]) for i in range(0, len(raw), 4))
        if ptype == "u8" and len(raw) >= 1:
            return str(raw[0])
        if ptype == "u16" and len(raw) >= 2:
            return str(struct.unpack("!H", raw[:2])[0])
        if ptype == "u32" and len(raw) >= 4:
            return str(struct.unpack("!I", raw[:4])[0])
        if ptype == "str":
            return raw.decode("utf-8", errors="replace")
        if ptype == "msgtype" and len(raw) >= 1:
            return MSG_NAMES.get(raw[0], str(raw[0]))
        if ptype == "bytes":
            return ", ".join(str(b) for b in raw)
    except Exception:
        pass
    return raw.hex()


def dissect_frame(data: bytes, direction: str, src_ip: str, dst_ip: str,
                  src_port: int, dst_port: int) -> dict:
    """Deep-parse a DHCP packet into Wireshark-like structured layers."""
    global _frame_id
    _frame_id += 1

    op, htype, hlen, hops = struct.unpack_from("BBBB", data, 0)
    xid = struct.unpack("!I", data[4:8])[0]
    secs, flags = struct.unpack("!HH", data[8:12])
    ciaddr = bytes_to_ip(data[12:16])
    yiaddr = bytes_to_ip(data[16:20])
    siaddr = bytes_to_ip(data[20:24])
    giaddr = bytes_to_ip(data[24:28])
    chaddr = mac_bytes_to_str(data[28:44])
    sname = data[44:108].rstrip(b'\x00').decode("ascii", errors="replace")
    boot_file = data[108:236].rstrip(b'\x00').decode("ascii", errors="replace")

    options_raw = parse_options(data[240:]) if len(data) > 240 else {}
    msg_type_val = options_raw.get(53, b'\x00')[0]
    msg_type_name = MSG_NAMES.get(msg_type_val, f"Unknown({msg_type_val})")

    parsed_opts = []
    for code, raw in options_raw.items():
        info = OPTION_NAMES.get(code, (f"Option {code}", "hex"))
        parsed_opts.append({
            "code": code,
            "name": info[0],
            "value": _parse_option_value(code, raw),
            "raw": raw.hex(),
            "length": len(raw),
        })
    parsed_opts.sort(key=lambda o: o["code"])

    hex_lines = []
    for off in range(0, len(data), 16):
        chunk = data[off:off+16]
        hex_part = " ".join(f"{b:02x}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        hex_lines.append(f"{off:04x}  {hex_part:<48s}  {ascii_part}")

    summary = f"{msg_type_name} {'from' if direction == 'IN' else 'to'} {chaddr}"

    return {
        "id": _frame_id,
        "ts": time.time(),
        "direction": direction,
        "summary": summary,
        "src_ip": src_ip, "dst_ip": dst_ip,
        "src_port": src_port, "dst_port": dst_port,
        "length": len(data),
        "layers": {
            "udp": {"src_port": src_port, "dst_port": dst_port, "length": len(data) + 8},
            "dhcp": {
                "op": {"value": op, "meaning": OP_NAMES.get(op, str(op))},
                "htype": {"value": htype, "meaning": HTYPE_NAMES.get(htype, str(htype))},
                "hlen": hlen, "hops": hops,
                "xid": f"0x{xid:08x}",
                "secs": secs,
                "flags": {"value": f"0x{flags:04x}", "broadcast": bool(flags & 0x8000)},
                "ciaddr": ciaddr, "yiaddr": yiaddr,
                "siaddr": siaddr, "giaddr": giaddr,
                "chaddr": chaddr,
                "sname": sname, "file": boot_file,
                "options": parsed_opts,
            },
        },
        "hex": hex_lines,
        "raw_b64": base64.b64encode(data).decode(),
    }


def _capture_frame(data: bytes, direction: str, addr: tuple, resp_ip: str = None):
    """Capture a frame into the ring buffer."""
    if direction == "IN":
        src_ip, dst_ip = addr[0] if addr else "0.0.0.0", config.server_ip
        src_port, dst_port = 68, 67
    else:
        src_ip, dst_ip = config.server_ip, "255.255.255.255"
        src_port, dst_port = 67, 68
    try:
        frame = dissect_frame(data, direction, src_ip, dst_ip, src_port, dst_port)
        _frames.append(frame)
    except Exception as e:
        logger.debug(f"Frame capture error: {e}")


def _load_conf() -> dict:
    """Load defaults from dhcp.conf if it exists."""
    if CONF_FILE.exists():
        try:
            return json.loads(CONF_FILE.read_text())
        except Exception as e:
            logging.getLogger("termlite.dhcp").warning(f"Failed to load {CONF_FILE}: {e}")
    return {}

_conf = _load_conf()


@dataclass
class DHCPConfig:
    pool_start: str = _conf.get("pool_start", "192.168.100.100")
    pool_end: str = _conf.get("pool_end", "192.168.100.200")
    subnet_mask: str = _conf.get("subnet_mask", "255.255.255.0")
    gateway: str = _conf.get("gateway", "192.168.100.1")
    dns: str = _conf.get("dns", "8.8.8.8")
    domain: str = _conf.get("domain", "termlite.local")
    lease_time: int = _conf.get("lease_time", 3600)
    server_ip: str = _conf.get("server_ip", "192.168.100.1")


@dataclass
class Lease:
    ip: str
    mac: str
    hostname: str = ""
    expires: float = 0
    offered: bool = False

    @property
    def expired(self) -> bool:
        return time.time() > self.expires


config = DHCPConfig()
_pool: dict[str, Lease] = {}  # ip -> Lease
_reservations: dict[str, dict] = {}  # mac -> {"ip": str, "hostname": str}


def _load_reservations():
    """Load static reservations from config into _reservations dict."""
    global _reservations
    _reservations = {}
    conf = _load_conf()
    for r in conf.get("reservations", []):
        mac = r.get("mac", "").lower().strip()
        ip = r.get("ip", "").strip()
        hostname = r.get("hostname", "").strip()
        if mac and ip:
            _reservations[mac] = {"ip": ip, "hostname": hostname}
    if _reservations:
        logger.info(f"Loaded {len(_reservations)} DHCP reservations")


def _is_reserved_ip(ip: str) -> bool:
    """Check if an IP is statically reserved for any MAC."""
    return any(r["ip"] == ip for r in _reservations.values())


_load_reservations()


def ip_to_bytes(ip: str) -> bytes:
    return socket.inet_aton(ip)


def bytes_to_ip(b: bytes) -> str:
    return socket.inet_ntoa(b)


def mac_bytes_to_str(b: bytes) -> str:
    return ":".join(f"{x:02x}" for x in b[:6])


def ip_to_int(ip: str) -> int:
    return struct.unpack("!I", socket.inet_aton(ip))[0]


def int_to_ip(n: int) -> str:
    return socket.inet_ntoa(struct.pack("!I", n))


def init_pool():
    """Initialize IP pool from config."""
    _pool.clear()
    _load_reservations()
    start = ip_to_int(config.pool_start)
    end = ip_to_int(config.pool_end)
    for i in range(start, end + 1):
        ip = int_to_ip(i)
        _pool[ip] = Lease(ip=ip, mac="", expires=0)
    # Ensure reserved IPs exist in pool even if outside range
    for mac, res in _reservations.items():
        rip = res["ip"]
        if rip not in _pool:
            _pool[rip] = Lease(ip=rip, mac="", expires=0)
    # Load existing leases
    for lease in _leases.all():
        if lease.get("ip") in _pool:
            _pool[lease["ip"]] = Lease(
                ip=lease["ip"], mac=lease.get("mac", ""),
                hostname=lease.get("hostname", ""), expires=lease.get("expires", 0)
            )
    logger.info(f"DHCP pool: {config.pool_start} - {config.pool_end} ({len(_pool)} addresses, {len(_reservations)} reserved)")


def find_available_ip(mac: str) -> str | None:
    """Find an IP for this MAC. Check reservations first, then existing lease, then free."""
    # Check static reservations first
    mac_lower = mac.lower()
    if mac_lower in _reservations:
        return _reservations[mac_lower]["ip"]
    # Check for existing lease for this MAC
    for ip, lease in _pool.items():
        if lease.mac == mac and not lease.expired:
            return ip
    # Find free IP — skip reserved IPs
    for ip, lease in _pool.items():
        if not lease.mac or lease.expired:
            if _is_reserved_ip(ip):
                continue
            return ip
    return None


def assign_ip(ip: str, mac: str, hostname: str = "") -> Lease:
    lease = _pool.get(ip, Lease(ip=ip, mac=mac))
    lease.mac = mac
    lease.hostname = hostname
    lease.expires = time.time() + config.lease_time
    lease.offered = False
    _pool[ip] = lease
    # Persist
    existing = _leases.find(ip=ip)
    data = {"ip": ip, "mac": mac, "hostname": hostname, "expires": lease.expires}
    if existing:
        _leases.update(existing[0]["id"], data)
    else:
        _leases.add(data)
    return lease


def release_ip(mac: str):
    for ip, lease in _pool.items():
        if lease.mac == mac:
            lease.mac = ""
            lease.expires = 0
            existing = _leases.find(ip=ip)
            if existing:
                _leases.delete(existing[0]["id"])


def parse_options(data: bytes) -> dict:
    """Parse DHCP options from packet."""
    opts = {}
    i = 0
    while i < len(data):
        opt = data[i]
        if opt == 255:  # End
            break
        if opt == 0:  # Pad
            i += 1
            continue
        if i + 1 >= len(data):
            break
        length = data[i + 1]
        if i + 2 + length > len(data):
            break
        opts[opt] = data[i + 2:i + 2 + length]
        i += 2 + length
    return opts


def build_options(msg_type: int, lease_time: int = None) -> bytes:
    """Build DHCP options."""
    opts = b""
    # Message type (53)
    opts += struct.pack("BBB", 53, 1, msg_type)
    # Server ID (54)
    opts += struct.pack("BB", 54, 4) + ip_to_bytes(config.server_ip)
    # Lease time (51)
    lt = lease_time or config.lease_time
    opts += struct.pack("BB", 51, 4) + struct.pack("!I", lt)
    # Subnet mask (1)
    opts += struct.pack("BB", 1, 4) + ip_to_bytes(config.subnet_mask)
    # Router (3)
    opts += struct.pack("BB", 3, 4) + ip_to_bytes(config.gateway)
    # DNS (6)
    opts += struct.pack("BB", 6, 4) + ip_to_bytes(config.dns)
    # Domain (15)
    domain = config.domain.encode()
    opts += struct.pack("BB", 15, len(domain)) + domain
    # End
    opts += b'\xff'
    return opts


def build_response(request: bytes, msg_type: int, yiaddr: str) -> bytes:
    """Build DHCP response packet."""
    # Parse request header
    op, htype, hlen, hops = struct.unpack_from("BBBB", request, 0)
    xid = request[4:8]
    flags = request[10:12]
    chaddr = request[28:44]

    # Build response
    pkt = struct.pack("BBBB", 2, htype, hlen, 0)  # op=REPLY
    pkt += xid
    pkt += struct.pack("!HH", 0, 0)  # secs, flags
    pkt += b'\x00\x00\x00\x00'  # ciaddr
    pkt += ip_to_bytes(yiaddr)  # yiaddr
    pkt += ip_to_bytes(config.server_ip)  # siaddr
    pkt += b'\x00\x00\x00\x00'  # giaddr
    pkt += chaddr  # chaddr (16 bytes)
    pkt += b'\x00' * 64  # sname
    pkt += b'\x00' * 128  # file
    pkt += MAGIC_COOKIE
    pkt += build_options(msg_type)
    # Pad to minimum
    if len(pkt) < 300:
        pkt += b'\x00' * (300 - len(pkt))
    return pkt


class DHCPProtocol(asyncio.DatagramProtocol):
    def __init__(self):
        self.transport = None

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if len(data) < 240:
            return
        try:
            self._handle(data, addr)
        except Exception as e:
            logger.error(f"DHCP error: {e}")

    def _handle(self, data: bytes, addr: tuple):
        op = data[0]
        if op != 1:  # Not a request
            return

        xid = struct.unpack("!I", data[4:8])[0]
        chaddr = data[28:44]
        mac = mac_bytes_to_str(chaddr)

        # Check magic cookie
        if data[236:240] != MAGIC_COOKIE:
            return

        # Capture incoming frame
        _capture_frame(data, "IN", addr)

        options = parse_options(data[240:])
        msg_type = options.get(53, b'\x01')[0]

        # Hostname (option 12)
        hostname = options.get(12, b"").decode("utf-8", errors="replace")

        _dhcp_log.append({"type": MSG_NAMES.get(msg_type, "?"),
                           "mac": mac, "hostname": hostname, "xid": xid,
                           "ts": time.time()})

        if msg_type == DISCOVER:
            ip = find_available_ip(mac)
            if not ip:
                logger.warning(f"DHCP: no IPs available for {mac}")
                return
            # Mark as offered
            _pool[ip].mac = mac
            _pool[ip].offered = True
            _pool[ip].hostname = hostname
            response = build_response(data, OFFER, ip)
            self.transport.sendto(response, ("255.255.255.255", 68))
            _capture_frame(response, "OUT", addr, ip)
            logger.info(f"DHCP OFFER {ip} → {mac}")
            timeline.add("dhcp.offer", host=ip, detail=f"mac={mac} host={hostname}", severity="info")

        elif msg_type == REQUEST:
            # Requested IP (option 50)
            req_ip_bytes = options.get(50)
            if req_ip_bytes:
                req_ip = socket.inet_ntoa(req_ip_bytes)
            else:
                req_ip = find_available_ip(mac)

            if req_ip and req_ip in _pool and (_pool[req_ip].mac == mac or _pool[req_ip].expired):
                lease = assign_ip(req_ip, mac, hostname)
                response = build_response(data, ACK, req_ip)
                self.transport.sendto(response, ("255.255.255.255", 68))
                _capture_frame(response, "OUT", addr, req_ip)
                logger.info(f"DHCP ACK {req_ip} → {mac} ({hostname})")
                timeline.add("dhcp.ack", host=req_ip,
                              detail=f"mac={mac} host={hostname} lease={config.lease_time}s",
                              severity="info")
            else:
                response = build_response(data, NAK, "0.0.0.0")
                self.transport.sendto(response, ("255.255.255.255", 68))
                _capture_frame(response, "OUT", addr)
                logger.info(f"DHCP NAK → {mac}")

        elif msg_type == RELEASE:
            release_ip(mac)
            logger.info(f"DHCP RELEASE from {mac}")
            timeline.add("dhcp.release", detail=f"mac={mac}", severity="info")


async def start_dhcp(cfg: dict = None) -> dict:
    global _running, _transport, _protocol, config
    if _running:
        return {"ok": False, "error": "DHCP server is already running"}
    if cfg:
        config = DHCPConfig(**{k: v for k, v in cfg.items() if hasattr(config, k)})
    # Validate pool
    try:
        start_int = ip_to_int(config.pool_start)
        end_int = ip_to_int(config.pool_end)
        if start_int > end_int:
            return {"ok": False, "error": f"Pool start {config.pool_start} is greater than pool end {config.pool_end}"}
        if end_int - start_int > 10000:
            return {"ok": False, "error": "Pool too large (max 10000 addresses)"}
        socket.inet_aton(config.gateway)
        socket.inet_aton(config.dns)
        socket.inet_aton(config.server_ip)
    except socket.error as e:
        return {"ok": False, "error": f"Invalid IP address: {e}"}
    init_pool()
    try:
        loop = asyncio.get_running_loop()
        _transport, _protocol = await loop.create_datagram_endpoint(
            DHCPProtocol, local_addr=("0.0.0.0", 67),
            allow_broadcast=True
        )
        _running = True
        timeline.add("dhcp.start", detail=f"pool {config.pool_start}-{config.pool_end}", severity="info")
        logger.info("DHCP server started")
        return {"ok": True}
    except PermissionError:
        logger.error("DHCP start failed: need root or CAP_NET_BIND_SERVICE for port 67")
        return {"ok": False, "error": "Permission denied — run as root or grant CAP_NET_BIND_SERVICE"}
    except OSError as e:
        logger.error(f"DHCP start failed: {e}")
        return {"ok": False, "error": f"Port 67 bind failed: {e}"}
    except Exception as e:
        logger.error(f"DHCP start failed: {e}")
        return {"ok": False, "error": str(e)}


async def stop_dhcp():
    global _running, _transport
    if _transport:
        _transport.close()
        _transport = None
    _running = False
    timeline.add("dhcp.stop", severity="info")


def get_dhcp_status() -> dict:
    total = len(_pool)
    leased = sum(1 for l in _pool.values() if l.mac and not l.expired)
    return {
        "running": _running,
        "pool_start": config.pool_start, "pool_end": config.pool_end,
        "total_ips": total, "leased": leased, "available": total - leased,
        "reserved": len(_reservations),
        "subnet": config.subnet_mask, "gateway": config.gateway,
        "dns": config.dns, "domain": config.domain,
        "lease_time": config.lease_time,
        "server_ip": config.server_ip,
    }


def get_leases() -> list[dict]:
    return [{"ip": l.ip, "mac": l.mac, "hostname": l.hostname,
             "expires": l.expires, "expired": l.expired,
             "remaining": max(0, int(l.expires - time.time()))}
            for l in _pool.values() if l.mac]


def get_dhcp_log(n: int = 100) -> list[dict]:
    return _dhcp_log.read(n)


def clear_dhcp_log():
    _dhcp_log.clear()


def list_interfaces() -> list[dict]:
    """List network interfaces (excluding lo)."""
    ifaces = []
    try:
        for idx, name in socket.if_nameindex():
            if name == "lo":
                continue
            ifaces.append({"name": name, "index": idx})
    except OSError:
        pass
    return ifaces


def save_dhcp_conf(cfg: dict) -> bool:
    """Save DHCP config to ~/.config/termlite/dhcp.conf.
       Merges with existing file to preserve reservations and other keys."""
    try:
        CONF_FILE.parent.mkdir(parents=True, exist_ok=True)
        existing = {}
        if CONF_FILE.exists():
            try:
                existing = json.loads(CONF_FILE.read_text())
            except Exception:
                pass
        existing.update(cfg)
        CONF_FILE.write_text(json.dumps(existing, indent=2) + "\n")
        logger.info(f"DHCP config saved to {CONF_FILE}")
        return True
    except Exception as e:
        logger.error(f"Failed to save DHCP config: {e}")
        return False


def get_reservations() -> list[dict]:
    """Return all static reservations."""
    return [{"mac": mac, **info} for mac, info in _reservations.items()]


def add_reservation(mac: str, ip: str, hostname: str = "") -> dict:
    """Add a static reservation. Persists to dhcp.conf."""
    import re
    mac = mac.lower().strip()
    ip = ip.strip()
    if not re.match(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$', mac):
        raise ValueError(f"Invalid MAC address: {mac}")
    try:
        socket.inet_aton(ip)
    except socket.error:
        raise ValueError(f"Invalid IP address: {ip}")
    if mac in _reservations:
        raise ValueError(f"MAC {mac} already has a reservation")
    if _is_reserved_ip(ip):
        raise ValueError(f"IP {ip} is already reserved")
    _reservations[mac] = {"ip": ip, "hostname": hostname}
    _save_reservations()
    logger.info(f"Added DHCP reservation: {mac} -> {ip} ({hostname})")
    return {"mac": mac, "ip": ip, "hostname": hostname}


def delete_reservation(mac: str) -> bool:
    """Remove a static reservation by MAC. Persists to dhcp.conf."""
    mac = mac.lower().strip()
    if mac not in _reservations:
        return False
    del _reservations[mac]
    _save_reservations()
    logger.info(f"Deleted DHCP reservation: {mac}")
    return True


def _save_reservations():
    """Write current _reservations back to dhcp.conf."""
    conf = _load_conf()
    conf["reservations"] = [
        {"mac": mac, "ip": info["ip"], "hostname": info.get("hostname", "")}
        for mac, info in _reservations.items()
    ]
    save_dhcp_conf(conf)


def get_frames() -> list[dict]:
    """Return captured DHCP frames (without raw_b64 for listing)."""
    return list(_frames)


def clear_frames():
    """Clear captured frames."""
    _frames.clear()
