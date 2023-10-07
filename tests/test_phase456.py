"""TermLite Phase 4/5/6 Tests — Circuit breakers, chaos, network tools,
correlation engine, timeline queries, retention, docsite, PWA, CI, benchmarks."""
import pytest, asyncio, sys, os, json, time, shutil, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["TERMLITE_DATA"] = "/tmp/termlite_test_phase456"
if os.path.exists("/tmp/termlite_test_phase456"):
    shutil.rmtree("/tmp/termlite_test_phase456")


# ── Phase 4: Circuit Breaker ──────────────────────────────────────

class TestCircuitBreaker:
    def test_initial_state_closed(self):
        from backend.circuit_breaker import CircuitBreaker, CBState
        cb = CircuitBreaker(name="test-ssh")
        assert cb.state == CBState.CLOSED
        assert cb.can_execute()

    def test_open_on_threshold(self):
        from backend.circuit_breaker import CircuitBreaker, CBState
        cb = CircuitBreaker(name="test-open", failure_threshold=3)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CBState.CLOSED
        cb.record_failure()
        assert cb.state == CBState.OPEN
        assert not cb.can_execute()

    def test_half_open_after_timeout(self):
        from backend.circuit_breaker import CircuitBreaker, CBState
        cb = CircuitBreaker(name="test-half", failure_threshold=2, recovery_timeout=0.1)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CBState.OPEN
        time.sleep(0.15)
        assert cb.can_execute()  # Transitions to half-open
        assert cb.state == CBState.HALF_OPEN

    def test_close_on_success_in_half_open(self):
        from backend.circuit_breaker import CircuitBreaker, CBState
        cb = CircuitBreaker(name="test-close", failure_threshold=2, recovery_timeout=0.1)
        cb.record_failure()
        cb.record_failure()
        time.sleep(0.15)
        cb.can_execute()  # → half-open
        cb.record_success()
        assert cb.state == CBState.CLOSED

    def test_reopen_on_failure_in_half_open(self):
        from backend.circuit_breaker import CircuitBreaker, CBState
        cb = CircuitBreaker(name="test-reopen", failure_threshold=2, recovery_timeout=0.1)
        cb.record_failure()
        cb.record_failure()
        time.sleep(0.15)
        cb.can_execute()  # → half-open
        cb.record_failure()
        assert cb.state == CBState.OPEN

    def test_force_open_close(self):
        from backend.circuit_breaker import CircuitBreaker, CBState
        cb = CircuitBreaker(name="test-force")
        cb.force_open()
        assert cb.state == CBState.OPEN
        assert cb.total_trips == 1
        cb.force_close()
        assert cb.state == CBState.CLOSED

    def test_status(self):
        from backend.circuit_breaker import CircuitBreaker
        cb = CircuitBreaker(name="test-status")
        s = cb.status()
        assert s["name"] == "test-status"
        assert s["state"] == "closed"
        assert "failure_count" in s

    def test_registry(self):
        from backend.circuit_breaker import CircuitBreakerRegistry
        reg = CircuitBreakerRegistry()
        cb1 = reg.get_or_create("host-a")
        cb2 = reg.get_or_create("host-a")
        assert cb1 is cb2
        assert len(reg.all_status()) >= 1
        reg.reset_all()

    def test_registry_open_breakers(self):
        from backend.circuit_breaker import CircuitBreakerRegistry
        reg = CircuitBreakerRegistry()
        cb = reg.get_or_create("fail-host", failure_threshold=1)
        cb.record_failure()
        assert "fail-host" in reg.open_breakers()


# ── Phase 4: Chaos Testing ────────────────────────────────────────

class TestChaos:
    def test_engine_creation(self):
        from backend.chaos import ChaosEngine
        eng = ChaosEngine()
        assert not eng.is_active

    @pytest.mark.asyncio
    async def test_connection_kill(self):
        from backend.chaos import ChaosEngine, ChaosScenario, ChaosType
        eng = ChaosEngine()
        s = ChaosScenario("test-kill", ChaosType.CONNECTION_KILL, duration=0.5, intensity=0.3)
        r = await eng.run_scenario(s)
        assert r.passed
        assert r.duration > 0

    @pytest.mark.asyncio
    async def test_latency_inject(self):
        from backend.chaos import ChaosEngine, ChaosScenario, ChaosType
        eng = ChaosEngine()
        s = ChaosScenario("test-latency", ChaosType.LATENCY_INJECT, duration=0.5, intensity=0.3)
        r = await eng.run_scenario(s)
        assert r.metrics.get("injected_ms", 0) > 0

    @pytest.mark.asyncio
    async def test_packet_loss(self):
        from backend.chaos import ChaosEngine, ChaosScenario, ChaosType
        eng = ChaosEngine()
        s = ChaosScenario("test-loss", ChaosType.PACKET_LOSS, duration=0.5, intensity=0.2)
        r = await eng.run_scenario(s)
        assert "actual_loss_pct" in r.metrics

    @pytest.mark.asyncio
    async def test_backend_stress(self):
        from backend.chaos import ChaosEngine, ChaosScenario, ChaosType
        eng = ChaosEngine()
        s = ChaosScenario("test-stress", ChaosType.BACKEND_STRESS, duration=1, intensity=0.5)
        r = await eng.run_scenario(s)
        assert r.metrics.get("completed", 0) > 0

    @pytest.mark.asyncio
    async def test_pool_exhaust(self):
        from backend.chaos import ChaosEngine, ChaosScenario, ChaosType
        eng = ChaosEngine()
        s = ChaosScenario("test-pool", ChaosType.POOL_EXHAUST, duration=0.5, intensity=1.0)
        r = await eng.run_scenario(s)
        assert r.metrics.get("rejected", 0) > 0

    @pytest.mark.asyncio
    async def test_run_suite(self):
        from backend.chaos import ChaosEngine, ChaosScenario, ChaosType
        eng = ChaosEngine()
        suite = [
            ChaosScenario("s1", ChaosType.RANDOM_FAILURE, duration=0.2, intensity=0.3),
            ChaosScenario("s2", ChaosType.EVENT_BUS_FLOOD, duration=0.2, intensity=0.5),
        ]
        results = await eng.run_suite(suite)
        assert len(results) == 2

    def test_report(self):
        from backend.chaos import ChaosEngine
        eng = ChaosEngine()
        report = eng.generate_report()
        assert "total_scenarios" in report
        assert "pass_rate" in report

    def test_presets(self):
        from backend.chaos import PRESET_SCENARIOS
        assert "resilience_basic" in PRESET_SCENARIOS
        assert "resilience_full" in PRESET_SCENARIOS
        assert len(PRESET_SCENARIOS["resilience_full"]) >= 5


# ── Phase 4: Network Tools ────────────────────────────────────────

class TestNetTools:
    def test_ping_stats_all_success(self):
        from backend.nettools import PingResult, ping_stats
        results = [PingResult("host", i, 10 + i, 64, True) for i in range(10)]
        stats = ping_stats(results)
        assert stats["loss_pct"] == 0
        assert stats["avg"] > 0
        assert stats["total"] == 10

    def test_ping_stats_with_loss(self):
        from backend.nettools import PingResult, ping_stats
        results = [PingResult("host", i, 10, 64, i % 2 == 0) for i in range(10)]
        stats = ping_stats(results)
        assert stats["loss_pct"] == 50.0
        assert stats["lost"] == 5

    def test_ping_stats_all_lost(self):
        from backend.nettools import PingResult, ping_stats
        results = [PingResult("host", i, 0, 0, False) for i in range(5)]
        stats = ping_stats(results)
        assert stats["loss_pct"] == 100.0

    def test_wol_valid_mac(self):
        from backend.nettools import wake_on_lan
        r = wake_on_lan("AA:BB:CC:DD:EE:FF")
        assert r["success"]
        assert r["mac"] == "AA:BB:CC:DD:EE:FF"

    def test_wol_invalid_mac(self):
        from backend.nettools import wake_on_lan
        r = wake_on_lan("invalid")
        assert not r["success"]

    def test_wol_dash_format(self):
        from backend.nettools import wake_on_lan
        r = wake_on_lan("AA-BB-CC-DD-EE-FF")
        assert r["success"]

    def test_mtu_result(self):
        from backend.nettools import MTUResult
        m = MTUResult(host="10.0.0.1", mtu=1500, tested_sizes=[500, 1000, 1250, 1500])
        assert m.mtu == 1500
        assert len(m.tested_sizes) == 4

    def test_trace_hop(self):
        from backend.nettools import TraceHop
        h = TraceHop(hop=3, host="router.isp.com", ip="203.0.113.1", rtt_ms=[12.5, 13.1, 12.8])
        assert h.hop == 3
        assert len(h.rtt_ms) == 3


# ── Phase 5: Correlation Engine ───────────────────────────────────

class TestCorrelation:
    def test_trend_detection_increasing(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        values = [10 + i * 2 for i in range(30)]
        corrs = eng.analyze_temporal("cpu", values)
        trends = [c for c in corrs if c.correlation_type == "degradation"]
        assert len(trends) > 0
        assert trends[0].metadata["direction"] == "increasing"

    def test_trend_detection_decreasing(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        values = [100 - i * 3 for i in range(30)]
        corrs = eng.analyze_temporal("memory_free", values)
        trends = [c for c in corrs if c.correlation_type == "degradation"]
        assert len(trends) > 0
        assert trends[0].metadata["direction"] == "decreasing"

    def test_spike_detection(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        values = [50] * 20
        values[10] = 200  # big spike
        corrs = eng.analyze_temporal("latency", values)
        spikes = [c for c in corrs if "spike" in c.id]
        assert len(spikes) > 0

    def test_no_pattern_in_flat(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        values = [50.0] * 30
        corrs = eng.analyze_temporal("stable", values)
        trends = [c for c in corrs if c.correlation_type == "degradation"]
        assert len(trends) == 0

    def test_cross_metric_positive(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        metrics = {
            "cpu": list(range(20)),
            "memory": list(range(20)),
        }
        corrs = eng.analyze_cross_metric(metrics)
        assert len(corrs) > 0
        assert corrs[0].metadata["pearson_r"] > 0.9

    def test_cross_metric_inverse(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        metrics = {
            "load": list(range(20)),
            "free_mem": list(range(19, -1, -1)),
        }
        corrs = eng.analyze_cross_metric(metrics)
        assert len(corrs) > 0
        assert corrs[0].metadata["pearson_r"] < -0.9

    def test_cross_host(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        host_metrics = {
            "host-a": {"latency": list(range(20))},
            "host-b": {"latency": list(range(20))},
        }
        corrs = eng.analyze_cross_host(host_metrics)
        assert len(corrs) > 0

    def test_generate_insights(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        # Create strong degradation data (steep slope for warning severity)
        values = [10 + i * 20 for i in range(30)]
        eng.analyze_temporal("cpu_overload", values)
        # Also add spikes for additional insight
        spike_vals = [50] * 25
        spike_vals[5] = 500
        spike_vals[15] = 600
        spike_vals[20] = 550
        eng.analyze_temporal("io_wait", spike_vals)
        insights = eng.generate_insights()
        assert len(insights) > 0
        assert insights[0].title != ""

    def test_get_correlations(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        eng.analyze_temporal("test", list(range(30)))
        corrs = eng.get_correlations()
        assert isinstance(corrs, list)

    def test_pearson(self):
        from backend.pulse.correlation import CorrelationEngine
        r = CorrelationEngine._pearson([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
        assert abs(r - 1.0) < 0.001

    def test_clear(self):
        from backend.pulse.correlation import CorrelationEngine
        eng = CorrelationEngine()
        eng.analyze_temporal("x", list(range(30)))
        eng.clear()
        assert len(eng.get_correlations()) == 0


# ── Phase 5: Timeline Query ──────────────────────────────────────

class TestTimelineQuery:
    def _populate(self):
        from backend.pulse.timeline import timeline
        for i in range(20):
            timeline.add(f"event.{i % 3}", host=f"host-{i % 4}",
                        detail=f"detail {i}", severity=["info", "warning", "critical"][i % 3])

    def test_query_all(self):
        self._populate()
        from backend.pulse.timeline_query import query_timeline, TimelineQuery
        q = TimelineQuery(limit=100)
        result = query_timeline(q)
        assert result["total"] > 0
        assert len(result["events"]) > 0

    def test_query_by_host(self):
        self._populate()
        from backend.pulse.timeline_query import query_timeline, TimelineQuery
        q = TimelineQuery(hosts=["host-0"], limit=100)
        result = query_timeline(q)
        for ev in result["events"]:
            assert ev.get("host") == "host-0"

    def test_query_by_severity(self):
        self._populate()
        from backend.pulse.timeline_query import query_timeline, TimelineQuery
        q = TimelineQuery(severity=["critical"], limit=100)
        result = query_timeline(q)
        for ev in result["events"]:
            assert ev.get("severity") == "critical"

    def test_query_search(self):
        self._populate()
        from backend.pulse.timeline_query import query_timeline, TimelineQuery
        q = TimelineQuery(search="detail", limit=100)
        result = query_timeline(q)
        assert result["total"] > 0

    def test_get_event_types(self):
        self._populate()
        from backend.pulse.timeline_query import get_event_types
        types = get_event_types()
        assert isinstance(types, list)

    def test_get_hosts(self):
        self._populate()
        from backend.pulse.timeline_query import get_hosts_in_timeline
        hosts = get_hosts_in_timeline()
        assert isinstance(hosts, list)

    def test_severity_counts(self):
        self._populate()
        from backend.pulse.timeline_query import get_severity_counts
        counts = get_severity_counts()
        assert "info" in counts
        assert "warning" in counts

    def test_export_json(self):
        self._populate()
        from backend.pulse.timeline_query import export_timeline, TimelineQuery
        q = TimelineQuery(limit=10)
        output = export_timeline(q, format="json")
        data = json.loads(output)
        assert isinstance(data, list)

    def test_export_csv(self):
        self._populate()
        from backend.pulse.timeline_query import export_timeline, TimelineQuery
        q = TimelineQuery(limit=10)
        output = export_timeline(q, format="csv")
        assert "ts,event,host" in output

    def test_export_markdown(self):
        self._populate()
        from backend.pulse.timeline_query import export_timeline, TimelineQuery
        q = TimelineQuery(limit=10)
        output = export_timeline(q, format="markdown")
        assert "# TermLite" in output

    def test_multi_host_overlay(self):
        self._populate()
        from backend.pulse.timeline_query import multi_host_overlay
        result = multi_host_overlay(["host-0", "host-1"])
        assert "host-0" in result["data"]
        assert "host-1" in result["data"]

    def test_bookmarks(self):
        from backend.pulse.timeline_query import add_bookmark, get_bookmarks
        add_bookmark("incident-1", time.time(), "Server crashed")
        bookmarks = get_bookmarks()
        assert any(b.get("name") == "incident-1" for b in bookmarks)


# ── Phase 5: Retention ────────────────────────────────────────────

class TestRetention:
    def test_get_policies(self):
        from backend.pulse.retention import get_policies
        policies = get_policies()
        assert "metrics" in policies
        assert "timeline" in policies
        assert policies["metrics"]["raw_days"] == 7

    def test_set_policy(self):
        from backend.pulse.retention import set_policy, get_policies
        set_policy("metrics", raw_days=14)
        policies = get_policies()
        assert policies["metrics"]["raw_days"] == 14

    def test_enforce_dry_run(self):
        from backend.pulse.retention import enforce_retention
        result = enforce_retention(dry_run=True)
        assert result["dry_run"] is True
        assert isinstance(result["purged"], dict)

    def test_storage_stats(self):
        from backend.pulse.retention import storage_stats
        stats = storage_stats()
        assert "total_bytes" in stats
        assert "file_count" in stats

    def test_aggregate_metrics(self):
        from backend.pulse.retention import aggregate_metrics
        values = [{"value": i * 1.5, "ts": 1000000 + i * 60} for i in range(120)]
        agg = aggregate_metrics("cpu", values, window_minutes=60)
        assert len(agg) > 0
        assert "avg" in agg[0]
        assert "min" in agg[0]
        assert "max" in agg[0]

    def test_aggregate_empty(self):
        from backend.pulse.retention import aggregate_metrics
        assert aggregate_metrics("empty", []) == []


# ── Phase 6: Doc Site Generator ───────────────────────────────────

class TestDocSite:
    def test_generate_site(self):
        from tools.docsite import generate_site
        with tempfile.TemporaryDirectory() as tmpdir:
            docs = os.path.join(tmpdir, "docs")
            out = os.path.join(tmpdir, "site")
            os.makedirs(docs)
            with open(os.path.join(docs, "intro.md"), "w") as f:
                f.write("# Introduction\n\nWelcome to TermLite.\n\n## Getting Started\n\nRun `helm.sh`.\n")
            with open(os.path.join(docs, "api.md"), "w") as f:
                f.write("# API Reference\n\n## Endpoints\n\n- `/health`\n- `/metrics`\n")

            result = generate_site(docs, out)
            assert result["pages"] == 2
            assert os.path.exists(os.path.join(out, "index.html"))
            assert os.path.exists(os.path.join(out, "docs.css"))
            assert os.path.exists(os.path.join(out, "search-index.json"))

    def test_md_to_html(self):
        from tools.docsite import _md_to_html
        html = _md_to_html("# Hello\n\nThis is **bold** and *italic*.\n\n```python\nprint('hi')\n```\n")
        assert "<h1" in html
        assert "<strong>" in html
        assert "<em>" in html
        assert "<pre>" in html

    def test_toc_generation(self):
        from tools.docsite import _generate_toc
        md = "# Title\n## Section 1\n### Sub 1.1\n## Section 2\n"
        toc = _generate_toc(md)
        assert len(toc) == 3  # h2, h3, h2
        assert toc[0]["level"] == 2


# ── Phase 6: PWA ──────────────────────────────────────────────────

class TestPWA:
    def test_service_worker_exists(self):
        sw_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "sw.js")
        assert os.path.exists(sw_path)
        content = open(sw_path).read()
        assert "CACHE_NAME" in content
        assert "install" in content
        assert "fetch" in content

    def test_manifest_exists(self):
        manifest_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "manifest.json")
        assert os.path.exists(manifest_path)
        data = json.load(open(manifest_path))
        assert data["name"] == "TermLite"
        assert data["display"] == "standalone"
        assert len(data["icons"]) >= 3

    def test_manifest_shortcuts(self):
        manifest_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "manifest.json")
        data = json.load(open(manifest_path))
        assert "shortcuts" in data
        names = [s["name"] for s in data["shortcuts"]]
        assert "Terminal" in names


# ── Phase 6: CI/CD ────────────────────────────────────────────────

class TestCICD:
    def test_github_workflow_exists(self):
        ci_path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "ci.yml")
        assert os.path.exists(ci_path)
        content = open(ci_path).read()
        assert "test-linux" in content
        assert "test-msys2" in content
        assert "docker" in content

    def test_workflow_valid_yaml(self):
        import yaml
        ci_path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "ci.yml")
        with open(ci_path) as f:
            data = yaml.safe_load(f)
        assert "jobs" in data
        assert "lint" in data["jobs"]
        assert "test-linux" in data["jobs"]


# ── Phase 6: Benchmarks ──────────────────────────────────────────

class TestBenchmarks:
    def test_benchmark_function(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
        from benchmark import benchmark
        result = benchmark("test-noop", lambda: None, iterations=100, warmup=10)
        assert result["iterations"] == 100
        assert result["avg_ms"] >= 0
        assert result["ops_per_sec"] > 0

    def test_json_store_bench(self):
        from tools.benchmark import bench_json_store_write
        result = bench_json_store_write()
        assert result["avg_ms"] > 0
        assert result["name"] == "JsonStore.add"

    def test_correlation_bench(self):
        from tools.benchmark import bench_correlation
        result = bench_correlation()
        assert result["avg_ms"] > 0


# ── Phase 6: Frontend Updates ─────────────────────────────────────

class TestFrontendPhase6:
    def _html(self):
        path = os.path.join(os.path.dirname(__file__), "..", "frontend", "index.html")
        return open(path).read()

    def test_pwa_manifest_link(self):
        html = self._html()
        assert "manifest.json" in html

    def test_service_worker_registration(self):
        html = self._html()
        assert "serviceWorker" in html or "sw.js" in html

    def test_keyboard_shortcuts(self):
        html = self._html()
        assert "Ctrl" in html or "keydown" in html

    def test_quick_connect(self):
        html = self._html()
        assert "quick-connect" in html or "omnibar" in html or "quickConnect" in html
