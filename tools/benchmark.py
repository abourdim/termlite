"""
TermLite — Performance Benchmark Suite
WebSocket throughput, max connections, metric ingestion, DB queries, store ops.
"""
import asyncio
import time
import json
import os
import sys
import statistics

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("TERMLITE_DATA", "/tmp/termlite_bench")

from backend.store import JsonStore, AppendLog
from backend.pulse.timeline import timeline
from backend.pulse.correlation import CorrelationEngine


def benchmark(name: str, fn, iterations: int = 1000, warmup: int = 50):
    """Run a benchmark and return statistics."""
    # Warmup
    for _ in range(warmup):
        fn()

    times = []
    for _ in range(iterations):
        start = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - start
        times.append(elapsed * 1000)  # ms

    return {
        "name": name,
        "iterations": iterations,
        "min_ms": round(min(times), 4),
        "max_ms": round(max(times), 4),
        "avg_ms": round(statistics.mean(times), 4),
        "median_ms": round(statistics.median(times), 4),
        "p95_ms": round(sorted(times)[int(iterations * 0.95)], 4),
        "p99_ms": round(sorted(times)[int(iterations * 0.99)], 4),
        "stddev_ms": round(statistics.stdev(times), 4) if len(times) > 1 else 0,
        "ops_per_sec": round(1000 / statistics.mean(times), 1),
    }


def bench_json_store_write():
    store = JsonStore("bench_json")
    data = {"host": "10.0.0.1", "port": 22, "status": "ok", "ts": time.time()}

    def fn():
        store.add(data)

    return benchmark("JsonStore.add", fn, iterations=500)


def bench_json_store_read():
    store = JsonStore("bench_json_read")
    for i in range(100):
        store.add({"key": f"item_{i}", "value": i, "ts": time.time()})

    def fn():
        store.all()

    return benchmark("JsonStore.all (100 items)", fn)


def bench_json_store_find():
    store = JsonStore("bench_json_find")
    for i in range(200):
        store.add({"host": f"10.0.0.{i % 50}", "port": 22 + (i % 10), "ts": time.time()})

    def fn():
        store.find(host="10.0.0.25")

    return benchmark("JsonStore.find", fn, iterations=500)


def bench_append_log_write():
    log = AppendLog("bench_log", max_lines=50000)

    def fn():
        log.append({"event": "test", "value": 42, "ts": time.time()})

    return benchmark("AppendLog.append", fn, iterations=2000)


def bench_append_log_read():
    log = AppendLog("bench_log_read", max_lines=50000)
    for i in range(1000):
        log.append({"event": "test", "seq": i, "ts": time.time()})

    def fn():
        log.read(100)

    return benchmark("AppendLog.read (100 from 1000)", fn, iterations=500)


def bench_timeline():
    def fn():
        timeline.add("bench.event", host="10.0.0.1", detail="test", severity="info")

    return benchmark("Timeline.add", fn, iterations=1000)


def bench_correlation():
    import random
    engine = CorrelationEngine()
    values = [random.gauss(50, 10) + i * 0.1 for i in range(100)]

    def fn():
        engine.analyze_temporal("cpu_usage", values)

    return benchmark("Correlation.analyze_temporal (100 pts)", fn, iterations=200)


def bench_correlation_cross():
    import random
    engine = CorrelationEngine()
    metrics = {
        "cpu": [random.gauss(50, 10) for _ in range(50)],
        "memory": [random.gauss(60, 5) for _ in range(50)],
        "latency": [random.gauss(20, 8) for _ in range(50)],
    }

    def fn():
        engine.analyze_cross_metric(metrics)

    return benchmark("Correlation.cross_metric (3 metrics)", fn, iterations=200)


def bench_json_serialize():
    data = {
        "hosts": [
            {"ip": f"10.0.0.{i}", "ports": list(range(20)), "os": "Linux", "alive": True}
            for i in range(50)
        ]
    }

    def fn():
        json.dumps(data)

    return benchmark("JSON serialize (50 hosts)", fn, iterations=2000)


def bench_json_deserialize():
    data = json.dumps({
        "hosts": [
            {"ip": f"10.0.0.{i}", "ports": list(range(20)), "os": "Linux", "alive": True}
            for i in range(50)
        ]
    })

    def fn():
        json.loads(data)

    return benchmark("JSON deserialize (50 hosts)", fn, iterations=2000)


def run_all():
    """Run all benchmarks and print results."""
    print("=" * 70)
    print("TermLite Performance Benchmark Suite")
    print("=" * 70)

    benchmarks = [
        bench_json_store_write,
        bench_json_store_read,
        bench_json_store_find,
        bench_append_log_write,
        bench_append_log_read,
        bench_timeline,
        bench_correlation,
        bench_correlation_cross,
        bench_json_serialize,
        bench_json_deserialize,
    ]

    results = []
    for bench_fn in benchmarks:
        try:
            result = bench_fn()
            results.append(result)
            print(f"\n  {result['name']}")
            print(f"    avg: {result['avg_ms']:.3f}ms | p95: {result['p95_ms']:.3f}ms | p99: {result['p99_ms']:.3f}ms")
            print(f"    ops/sec: {result['ops_per_sec']:,.0f} | min: {result['min_ms']:.3f}ms | max: {result['max_ms']:.3f}ms")
        except Exception as e:
            print(f"\n  {bench_fn.__name__}: FAILED ({e})")

    print("\n" + "=" * 70)
    print(f"Completed {len(results)} benchmarks")
    print("=" * 70)

    return results


if __name__ == "__main__":
    import shutil
    if os.path.exists("/tmp/termlite_bench"):
        shutil.rmtree("/tmp/termlite_bench")
    run_all()
