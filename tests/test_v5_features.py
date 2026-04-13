"""TermLite v5.0 Tests for all new features."""
import pytest, asyncio, sys, os, json, time, struct, socket, shutil

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["TERMLITE_DATA"] = "/tmp/termlite_test_v5"
if os.path.exists("/tmp/termlite_test_v5"):
    shutil.rmtree("/tmp/termlite_test_v5")

class TestCopilot:
    def test_local_disk(self):
        from backend.copilot import analyze_local, CopilotContext
        r = analyze_local("disk full", CopilotContext(last_commands=["df -h"], last_output="100% /dev/sda1"))
        assert "du" in r or "df" in r

    def test_local_permission(self):
        from backend.copilot import analyze_local, CopilotContext
        r = analyze_local("help", CopilotContext(last_output="Permission denied"))
        assert "sudo" in r.lower() or "permission" in r.lower()

    def test_local_connection(self):
        from backend.copilot import analyze_local, CopilotContext
        r = analyze_local("why", CopilotContext(last_output="connection refused"))
        assert "port" in r.lower() or "ss" in r

    def test_local_oom(self):
        from backend.copilot import analyze_local, CopilotContext
        r = analyze_local("help", CopilotContext(last_output="Out of memory: killed"))
        assert "free" in r or "memory" in r.lower()

    def test_local_generic(self):
        from backend.copilot import analyze_local, CopilotContext
        r = analyze_local("what", CopilotContext(last_commands=["ls"]))
        assert "ls" in r

    def test_local_no_context(self):
        from backend.copilot import analyze_local, CopilotContext
        r = analyze_local("help", CopilotContext())
        assert "No context" in r or "command" in r.lower()

    
    def test_get_suggestion(self):
        from backend.copilot import get_suggestion, CopilotContext
        r = asyncio.run(get_suggestion("fix", CopilotContext(last_output="disk full")))
        assert r["source"] == "local"
        assert "suggestion" in r

    def test_history(self):
        from backend.copilot import get_history
        assert isinstance(get_history(5), list)

    def test_pattern_count(self):
        from backend.copilot import BUILTIN_PATTERNS
        assert len(BUILTIN_PATTERNS) >= 8

    def test_context_fields(self):
        from backend.copilot import CopilotContext
        c = CopilotContext(host="10.0.0.1", cwd="/home", user="root")
        assert c.host == "10.0.0.1"

class TestTopology:
    def test_empty(self):
        from backend.netprobe.topology import build_topology
        assert build_topology([])["nodes"] == []

    def test_single(self):
        from backend.netprobe.topology import build_topology
        t = build_topology([{"host":"10.0.0.1","open_ports":[{"port":22},{"port":80}],"os_guess":"Linux"}])
        assert len(t["nodes"]) == 1
        assert t["nodes"][0]["port_count"] == 2

    def test_multi(self):
        from backend.netprobe.topology import build_topology
        t = build_topology([{"host":"a","open_ports":[],"os_guess":"Linux"},{"host":"b","open_ports":[],"os_guess":"Windows"}])
        assert len(t["nodes"]) == 2

    def test_svg_output(self):
        from backend.netprobe.topology import build_topology, generate_svg
        svg = generate_svg(build_topology([{"host":"x","open_ports":[{"port":22}],"os_guess":"Linux"}]))
        assert "<svg" in svg and "x" in svg

    def test_svg_colors(self):
        from backend.netprobe.topology import build_topology, generate_svg
        scans = [{"host":"a","open_ports":[],"os_guess":"Linux"},{"host":"b","open_ports":[],"os_guess":"Windows 10"},
                 {"host":"c","open_ports":[],"os_guess":"macOS"}]
        svg = generate_svg(build_topology(scans))
        assert "#22c55e" in svg and "#3b82f6" in svg and "#a855f7" in svg

    def test_svg_legend(self):
        from backend.netprobe.topology import generate_svg
        assert "Linux" in generate_svg({"nodes":[],"edges":[]})

    def test_save_load(self):
        from backend.netprobe.topology import save_layout, load_layout
        save_layout("t1", {"nodes":[{"id":"x"}],"edges":[]})
        assert load_layout("t1")["nodes"][0]["id"] == "x"

    def test_load_missing(self):
        from backend.netprobe.topology import load_layout
        assert load_layout("nonexistent_xyz") is None

    def test_edges_svg(self):
        from backend.netprobe.topology import generate_svg
        topo = {"nodes":[{"id":"a","x":100,"y":100,"os":"","ports":[],"port_count":0,"label":"a"},
                         {"id":"b","x":200,"y":200,"os":"","ports":[],"port_count":0,"label":"b"}],
                "edges":[{"from":"a","to":"b"}]}
        assert "<line" in generate_svg(topo)

class TestRotation:
    def test_length(self):
        from backend.rotation import generate_password
        assert len(generate_password(32)) == 32

    def test_default(self):
        from backend.rotation import generate_password
        assert len(generate_password()) == 24

    def test_unique(self):
        from backend.rotation import generate_password
        assert len({generate_password() for _ in range(100)}) == 100

    def test_history(self):
        from backend.rotation import get_rotation_history
        assert isinstance(get_rotation_history(10), list)

class TestRecordings:
    def test_create(self):
        from backend.recordings import SessionRecorder
        r = SessionRecorder("10.0.0.1", "admin")
        assert r.rec_id and r.host == "10.0.0.1"

    def test_output(self):
        from backend.recordings import SessionRecorder, get_recording
        r = SessionRecorder("10.0.0.2", "root")
        r.record_output("hello\n"); r.record_output("world\n")
        assert r.stop()["events"] == 2
        assert get_recording(r.rec_id)[0]["o"] == "hello\n"

    def test_input(self):
        from backend.recordings import SessionRecorder, get_recording
        r = SessionRecorder("10.0.0.3", "u")
        r.record_input("ls\n"); r.stop()
        assert get_recording(r.rec_id)[0]["i"] == "ls\n"

    def test_list(self):
        from backend.recordings import list_recordings
        assert len(list_recordings()) >= 1

    def test_delete(self):
        from backend.recordings import SessionRecorder, delete_recording, get_recording
        r = SessionRecorder("10.0.0.4", "d"); r.record_output("x"); r.stop()
        assert delete_recording(r.rec_id) is True
        assert get_recording(r.rec_id) == []

    def test_html_export(self):
        from backend.recordings import SessionRecorder, export_html
        r = SessionRecorder("10.0.0.5", "h"); r.record_output("$ whoami\n"); r.stop()
        html = export_html(r.rec_id)
        assert "<!DOCTYPE html>" in html and "xterm" in html and "10.0.0.5" in html

    def test_timestamps(self):
        from backend.recordings import SessionRecorder, get_recording
        r = SessionRecorder("10.0.0.6", "t"); r.record_output("a"); time.sleep(0.02); r.record_output("b"); r.stop()
        ev = get_recording(r.rec_id)
        assert ev[1]["t"] >= ev[0]["t"]

class TestAnnotations:
    def test_add(self):
        from backend.annotations import add_annotation
        a = add_annotation("host", "10.0.0.1", "Important", tags=["prod"])
        assert a["text"] == "Important" and "prod" in a["tags"]

    def test_filter_type(self):
        from backend.annotations import add_annotation, get_annotations
        add_annotation("scan", "s1", "note")
        assert all(a["target_type"]=="scan" for a in get_annotations(target_type="scan"))

    def test_search(self):
        from backend.annotations import add_annotation, get_annotations
        add_annotation("host", "x", "deployed microservice", tags=["deploy"])
        assert len(get_annotations(search="microservice")) >= 1

    def test_search_tag(self):
        from backend.annotations import add_annotation, get_annotations
        add_annotation("metric", "cpu", "spike", tags=["incident"])
        assert len(get_annotations(search="incident")) >= 1

    def test_delete(self):
        from backend.annotations import add_annotation, delete_annotation
        a = add_annotation("host", "d", "temp")
        assert delete_annotation(a["id"]) is True

    def test_update(self):
        from backend.annotations import add_annotation, update_annotation
        a = add_annotation("host", "u", "orig")
        assert update_annotation(a["id"], text="updated", pinned=True)

class TestWorkflows:
    def test_list(self):
        from backend.workflows import list_workflows
        assert isinstance(list_workflows(), list)

    def test_create(self):
        from backend.workflows import _workflows
        wf = _workflows.add({"name":"t","actions":[{"type":"wait","params":{"seconds":0}}]})
        assert wf["name"] == "t"

    
    def test_wait(self):
        from backend.workflows import execute_action
        assert asyncio.run(execute_action({"type":"wait","params":{"seconds":0}},{}))["success"]

    
    def test_cond_eq(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"condition","params":{"field":"rc","op":"==","value":"0"}},{"rc":"0"}))
        assert r["success"]

    
    def test_cond_neq(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"condition","params":{"field":"rc","op":"!=","value":"0"}},{"rc":"1"}))
        assert r["success"]

    
    def test_cond_gt(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"condition","params":{"field":"load","op":">","value":"10"}},{"load":"15"}))
        assert r["success"]

    
    def test_cond_contains(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"condition","params":{"field":"out","op":"contains","value":"ok"}},{"out":"all ok"}))
        assert r["success"]

    
    def test_timeline_action(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"timeline_event","params":{"event_type":"test"}},{}))
        assert r["success"]

    
    def test_metric_action(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"record_metric","params":{"host":"w","metric":"cpu","value":"42"}},{}))
        assert r["success"]

    
    def test_unknown(self):
        from backend.workflows import execute_action
        r = asyncio.run(execute_action({"type":"nope","params":{}},{}))
        assert not r["success"]

    def test_action_types(self):
        from backend.workflows import ACTIONS
        assert len(ACTIONS) >= 7

    def test_runs(self):
        from backend.workflows import get_runs
        assert isinstance(get_runs(), list)

class TestThemes:
    def test_presets(self):
        from backend.themes import PRESETS
        for name in ["mosque-gold","zellige","andalus","alhambra","medina"]:
            assert name in PRESETS

    def test_preset_keys(self):
        from backend.themes import PRESETS
        for n, t in PRESETS.items():
            assert "bg" in t and "fg" in t and "accent" in t, f"{n} missing keys"

    def test_set_get(self):
        from backend.themes import set_theme, get_theme
        t = set_theme("zellige")
        assert t["preset"] == "zellige" and "#041c2c" in t["bg"]

    def test_css_vars(self):
        from backend.themes import get_css_vars, set_theme
        set_theme("andalus")
        css = get_css_vars()
        assert ":root{" in css and "--bg" in css

    def test_list_presets(self):
        from backend.themes import list_presets
        p = list_presets()
        assert p["mosque-gold"] == "Mosque Gold"

class TestCryptoTransfer:
    def test_generate(self):
        from backend.crypto_transfer import generate_key
        assert len(generate_key()) == 44

    def test_derive(self):
        from backend.crypto_transfer import derive_key
        k, s = derive_key("test")
        assert len(k) == 44

    def test_derive_deterministic(self):
        import base64
        from backend.crypto_transfer import derive_key
        k1, s1 = derive_key("p")
        k2, _ = derive_key("p", base64.b64decode(s1))
        assert k1 == k2

    def test_roundtrip(self):
        from backend.crypto_transfer import generate_key, encrypt_bytes, decrypt_bytes
        k = generate_key()
        assert decrypt_bytes(encrypt_bytes(b"hello", k), k) == b"hello"

    def test_large(self):
        from backend.crypto_transfer import generate_key, encrypt_bytes, decrypt_bytes
        k = generate_key(); d = os.urandom(100000)
        assert decrypt_bytes(encrypt_bytes(d, k), k) == d

    def test_wrong_key(self):
        from backend.crypto_transfer import generate_key, encrypt_bytes, decrypt_bytes
        with pytest.raises(Exception):
            decrypt_bytes(encrypt_bytes(b"x", generate_key()), generate_key())

    def test_file(self, tmp_path):
        from backend.crypto_transfer import generate_key, encrypt_file, decrypt_file
        k = generate_key()
        (tmp_path/"t.txt").write_bytes(b"TermLite v5")
        encrypt_file(str(tmp_path/"t.txt"), str(tmp_path/"t.enc"), k)
        decrypt_file(str(tmp_path/"t.enc"), str(tmp_path/"t.dec"), k)
        assert (tmp_path/"t.dec").read_bytes() == b"TermLite v5"

class TestDHCP:
    def test_ip_conv(self):
        from backend.dhcp import ip_to_int, int_to_ip, ip_to_bytes
        assert int_to_ip(ip_to_int("192.168.1.1")) == "192.168.1.1"
        assert ip_to_bytes("10.0.0.1") == b'\x0a\x00\x00\x01'

    def test_mac_fmt(self):
        from backend.dhcp import mac_bytes_to_str
        assert mac_bytes_to_str(b'\xaa\xbb\xcc\xdd\xee\xff'+b'\x00'*10) == "aa:bb:cc:dd:ee:ff"

    def test_init_pool(self):
        from backend.dhcp import init_pool, config, _pool
        config.pool_start="192.168.100.100"; config.pool_end="192.168.100.110"
        init_pool(); assert len(_pool) == 11

    def test_find_ip(self):
        from backend.dhcp import init_pool, find_available_ip, config
        config.pool_start="192.168.200.1"; config.pool_end="192.168.200.5"
        init_pool()
        assert find_available_ip("aa:bb:cc:dd:ee:ff") is not None

    def test_assign_find(self):
        from backend.dhcp import init_pool, assign_ip, find_available_ip, config
        config.pool_start="192.168.201.1"; config.pool_end="192.168.201.3"
        init_pool(); assign_ip("192.168.201.1","aa:bb:cc:00:00:01","h1")
        assert find_available_ip("aa:bb:cc:00:00:01") == "192.168.201.1"

    def test_release(self):
        from backend.dhcp import init_pool, assign_ip, release_ip, config, _pool
        config.pool_start="192.168.202.1"; config.pool_end="192.168.202.2"
        init_pool(); assign_ip("192.168.202.1","aa:bb:cc:00:00:02")
        release_ip("aa:bb:cc:00:00:02"); assert _pool["192.168.202.1"].mac == ""

    def test_exhaustion(self):
        from backend.dhcp import init_pool, assign_ip, find_available_ip, config
        config.pool_start="192.168.203.1"; config.pool_end="192.168.203.1"
        init_pool(); assign_ip("192.168.203.1","aa:bb:cc:00:00:03")
        assert find_available_ip("aa:bb:cc:00:00:99") is None

    def test_build_options(self):
        from backend.dhcp import build_options, OFFER
        opts = build_options(OFFER)
        assert b'\x35\x01\x02' in opts and opts[-1:] == b'\xff'

    def test_response_struct(self):
        from backend.dhcp import build_response, ACK, config, init_pool
        config.pool_start="192.168.204.1"; config.pool_end="192.168.204.1"; init_pool()
        req = struct.pack("BBBB",1,1,6,0)+struct.pack("!I",0x1234)+b'\x00'*4+b'\x00'*16+b'\xaa'*6+b'\x00'*10+b'\x00'*192
        resp = build_response(req, ACK, "192.168.204.1")
        assert len(resp) >= 300 and resp[0] == 2

    def test_parse_options(self):
        from backend.dhcp import parse_options
        opts = parse_options(b'\x35\x01\x01\xff')
        assert opts[53] == b'\x01'

    def test_status(self):
        from backend.dhcp import get_dhcp_status
        s = get_dhcp_status()
        assert "running" in s and "total_ips" in s

    def test_leases(self):
        from backend.dhcp import get_leases
        assert isinstance(get_leases(), list)

    def test_log(self):
        from backend.dhcp import get_dhcp_log
        assert isinstance(get_dhcp_log(), list)

    def test_msg_names(self):
        from backend.dhcp import MSG_NAMES, DISCOVER, OFFER, REQUEST, ACK, NAK, RELEASE
        assert MSG_NAMES[DISCOVER]=="DISCOVER" and MSG_NAMES[ACK]=="ACK"

class TestDHCPFrames:
    def test_dissect_discover(self):
        from backend.dhcp import dissect_frame, MAGIC_COOKIE
        pkt = struct.pack("BBBB", 1, 1, 6, 0) + struct.pack("!I", 0xABCD1234)
        pkt += struct.pack("!HH", 0, 0)  # secs, flags
        pkt += b'\x00' * 4 * 4  # ciaddr, yiaddr, siaddr, giaddr
        pkt += b'\xaa\xbb\xcc\xdd\xee\xff' + b'\x00' * 10  # chaddr
        pkt += b'\x00' * 64 + b'\x00' * 128  # sname, file
        pkt += MAGIC_COOKIE
        pkt += b'\x35\x01\x01\x0c\x04test\xff'  # opt 53=DISCOVER, opt 12=test
        f = dissect_frame(pkt, "IN", "0.0.0.0", "255.255.255.255", 68, 67)
        assert f["direction"] == "IN"
        assert f["layers"]["dhcp"]["op"]["value"] == 1
        assert f["layers"]["dhcp"]["xid"] == "0xabcd1234"
        assert f["layers"]["dhcp"]["chaddr"] == "aa:bb:cc:dd:ee:ff"
        opts = {o["code"]: o for o in f["layers"]["dhcp"]["options"]}
        assert opts[53]["value"] == "DISCOVER"
        assert opts[12]["value"] == "test"
        assert len(f["hex"]) > 0
        assert f["raw_b64"]

    def test_dissect_offer(self):
        from backend.dhcp import dissect_frame, MAGIC_COOKIE, config
        pkt = struct.pack("BBBB", 2, 1, 6, 0) + struct.pack("!I", 0x1111)
        pkt += struct.pack("!HH", 0, 0)
        pkt += b'\x00' * 4  # ciaddr
        pkt += socket.inet_aton("192.168.1.50")  # yiaddr
        pkt += socket.inet_aton(config.server_ip)  # siaddr
        pkt += b'\x00' * 4  # giaddr
        pkt += b'\x11\x22\x33\x44\x55\x66' + b'\x00' * 10
        pkt += b'\x00' * 64 + b'\x00' * 128
        pkt += MAGIC_COOKIE
        pkt += b'\x35\x01\x02\x33\x04\x00\x00\x0e\x10\xff'  # OFFER, lease=3600
        f = dissect_frame(pkt, "OUT", config.server_ip, "255.255.255.255", 67, 68)
        assert f["layers"]["dhcp"]["op"]["meaning"] == "BOOTREPLY"
        assert f["layers"]["dhcp"]["yiaddr"] == "192.168.1.50"

    def test_capture_ring_buffer(self):
        from backend.dhcp import _frames, clear_frames
        clear_frames()
        assert len(_frames) == 0

    def test_get_frames(self):
        from backend.dhcp import get_frames, clear_frames
        clear_frames()
        assert isinstance(get_frames(), list)

    def test_option_parser(self):
        from backend.dhcp import _parse_option_value
        assert _parse_option_value(53, b'\x01') == "DISCOVER"
        assert _parse_option_value(1, socket.inet_aton("255.255.255.0")) == "255.255.255.0"
        assert _parse_option_value(51, struct.pack("!I", 3600)) == "3600"
        assert _parse_option_value(12, b"myhost") == "myhost"
        assert _parse_option_value(6, socket.inet_aton("8.8.8.8") + socket.inet_aton("8.8.4.4")) == "8.8.8.8, 8.8.4.4"

    def test_hex_dump_format(self):
        from backend.dhcp import dissect_frame, MAGIC_COOKIE
        pkt = struct.pack("BBBB", 1, 1, 6, 0) + struct.pack("!I", 0)
        pkt += b'\x00' * 232 + MAGIC_COOKIE + b'\x35\x01\x01\xff'
        f = dissect_frame(pkt, "IN", "0.0.0.0", "255.255.255.255", 68, 67)
        assert f["hex"][0].startswith("0000")
        assert len(f["hex"]) >= 15

class TestFrontendV5:
    @pytest.fixture(autouse=True)
    def load(self):
        with open(os.path.join(os.path.dirname(__file__),"..","frontend","index.html")) as f:
            self.html = f.read()

    def test_version(self):
        assert "v6" in self.html

    def test_tabs(self):
        for t in ["Dashboard","Sessions","Scans","Topology","Timeline","Pulse","SFTP","Vault","Honeypot","DHCP","Recordings","Workflows","Notes","Copilot"]:
            assert t in self.html, f"Missing tab: {t}"

    def test_dhcp_fields(self):
        for f in ["dh-start","dh-end","dh-mask","dh-gw","dh-dns","dh-dom","dh-lease"]:
            assert f in self.html

    def test_dhcp_frames_ui(self):
        assert "dhcp-frames" in self.html and "frame-viewer" in self.html
        assert "loadDHCPFrames" in self.html and "showFrameDetail" in self.html
        assert "frame-tree" in self.html and "frame-hex" in self.html

    def test_copilot(self):
        assert "cp-q" in self.html and "askPanel" in self.html

    def test_palette(self):
        assert "palette" in self.html and "filterPal" in self.html

    def test_palette_cmds(self):
        assert self.html.count("{n:'") >= 25

    def test_theme(self):
        assert "applyTheme" in self.html

    def test_recordings(self):
        assert "rec-list" in self.html and "loadRecs" in self.html

    def test_workflows(self):
        assert "wf-builder" in self.html and "saveWorkflow" in self.html

    def test_annotations(self):
        assert "ann-form" in self.html and "saveAnnotation" in self.html

    def test_rotate(self):
        assert "rotateFromVault" in self.html

    def test_copilot_float(self):
        assert "cp-float" in self.html

    def test_encrypt(self):
        assert "sftp-encrypt" in self.html or "Encrypt" in self.html

    def test_share(self):
        assert "shareSession" in self.html

    def test_reconn(self):
        assert "reconn" in self.html and "Session held" in self.html

    def test_xss(self):
        assert "esc(" in self.html

    def test_css_vars(self):
        assert "--bg:" in self.html and "--fg:" in self.html

class TestFeaturesRouter:
    def test_exists(self):
        from backend.routers.features import router
        assert router is not None

    def test_routes(self):
        from backend.routers.features import router
        assert len([r for r in router.routes]) >= 25

    def test_copilot_paths(self):
        from backend.routers.features import router
        paths = [r.path for r in router.routes if hasattr(r,'path')]
        assert "/api/copilot/ask" in paths

    def test_dhcp_paths(self):
        from backend.routers.features import router
        paths = [r.path for r in router.routes if hasattr(r,'path')]
        for p in ["/api/dhcp/start","/api/dhcp/stop","/api/dhcp/status","/api/dhcp/leases"]:
            assert p in paths

    def test_topology_paths(self):
        from backend.routers.features import router
        paths = [r.path for r in router.routes if hasattr(r,'path')]
        assert "/api/topology" in paths and "/api/topology/svg" in paths

class TestV5App:
    def test_version(self):
        from backend.main import app
        assert app.version == "1.1"

    def test_route_count(self):
        from backend.main import app
        routes = [r for r in app.routes if hasattr(r,'path')]
        assert len(routes) >= 90, f"Only {len(routes)} routes"

    def test_v5_integrated(self):
        from backend.main import app
        paths = [r.path for r in app.routes if hasattr(r,'path')]
        for p in ["/api/copilot/ask","/api/topology","/api/dhcp/status","/api/recordings","/api/workflows","/api/annotations","/api/themes","/api/rotate"]:
            assert p in paths, f"Missing: {p}"
