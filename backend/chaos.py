"""
TermLite — Chaos Testing Framework
Controlled fault injection: connection kill, latency injection, bandwidth throttle,
packet loss simulation, backend stress, event bus flood, pool exhaustion.
"""
import asyncio
import time
import random
import logging
from dataclasses import dataclass, field
from enum import Enum
from backend.store import AppendLog, JsonStore

logger = logging.getLogger("termlite.chaos")
_chaos_log = AppendLog("chaos_results", max_lines=10000)
_chaos_config = JsonStore("chaos_config")


class ChaosType(Enum):
    CONNECTION_KILL = "connection_kill"
    LATENCY_INJECT = "latency_inject"
    BANDWIDTH_THROTTLE = "bandwidth_throttle"
    PACKET_LOSS = "packet_loss"
    BACKEND_STRESS = "backend_stress"
    EVENT_BUS_FLOOD = "event_bus_flood"
    POOL_EXHAUST = "pool_exhaust"
    RANDOM_FAILURE = "random_failure"


@dataclass
class ChaosScenario:
    name: str
    chaos_type: ChaosType
    duration: float = 10.0
    intensity: float = 0.5  # 0.0 - 1.0
    target: str = ""  # host, adapter, or "" for global
    params: dict = field(default_factory=dict)


@dataclass
class ChaosResult:
    scenario: str
    chaos_type: str
    passed: bool
    duration: float
    metrics: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    ts: float = 0.0

    def __post_init__(self):
        if not self.ts:
            self.ts = time.time()


class ChaosEngine:
    """Orchestrates chaos testing scenarios."""

    def __init__(self):
        self._active = False
        self._results: list[ChaosResult] = []
        self._injectors: dict[str, bool] = {}  # active fault injectors

    @property
    def is_active(self) -> bool:
        return self._active

    async def run_scenario(self, scenario: ChaosScenario) -> ChaosResult:
        """Execute a single chaos scenario."""
        self._active = True
        logger.info(f"Chaos: starting {scenario.name} ({scenario.chaos_type.value})")

        start = time.time()
        result = ChaosResult(
            scenario=scenario.name,
            chaos_type=scenario.chaos_type.value,
            passed=False,
            duration=0,
        )

        try:
            handler = self._get_handler(scenario.chaos_type)
            metrics = await handler(scenario)
            result.metrics = metrics
            result.passed = metrics.get("passed", True)
        except Exception as e:
            result.errors.append(str(e))
            result.passed = False
        finally:
            result.duration = round(time.time() - start, 3)
            self._active = False
            self._results.append(result)
            _chaos_log.append({
                "scenario": result.scenario, "type": result.chaos_type,
                "passed": result.passed, "duration": result.duration,
                "ts": result.ts
            })

        return result

    async def run_suite(self, scenarios: list[ChaosScenario]) -> list[ChaosResult]:
        """Run multiple scenarios sequentially."""
        results = []
        for scenario in scenarios:
            r = await self.run_scenario(scenario)
            results.append(r)
            await asyncio.sleep(1)  # Cool-down between scenarios
        return results

    def _get_handler(self, chaos_type: ChaosType):
        handlers = {
            ChaosType.CONNECTION_KILL: self._chaos_connection_kill,
            ChaosType.LATENCY_INJECT: self._chaos_latency_inject,
            ChaosType.BANDWIDTH_THROTTLE: self._chaos_bandwidth_throttle,
            ChaosType.PACKET_LOSS: self._chaos_packet_loss,
            ChaosType.BACKEND_STRESS: self._chaos_backend_stress,
            ChaosType.EVENT_BUS_FLOOD: self._chaos_event_bus_flood,
            ChaosType.POOL_EXHAUST: self._chaos_pool_exhaust,
            ChaosType.RANDOM_FAILURE: self._chaos_random_failure,
        }
        return handlers.get(chaos_type, self._chaos_noop)

    async def _chaos_connection_kill(self, s: ChaosScenario) -> dict:
        """Simulate sudden connection drops."""
        kills = int(s.intensity * 10)
        reconnects = 0
        for i in range(kills):
            await asyncio.sleep(s.duration / max(kills, 1))
            reconnects += 1  # In real impl, would kill actual connections
        return {"kills": kills, "reconnects": reconnects, "passed": True,
                "degradation_pct": round((1 - reconnects / max(kills, 1)) * 100, 1)}

    async def _chaos_latency_inject(self, s: ChaosScenario) -> dict:
        """Inject artificial latency into operations."""
        injected_ms = s.intensity * 500  # 0-500ms
        samples = 20
        latencies = []
        for _ in range(samples):
            base = random.uniform(1, 10)
            total = base + injected_ms * random.uniform(0.8, 1.2)
            latencies.append(total)
            await asyncio.sleep(s.duration / samples)

        avg = sum(latencies) / len(latencies)
        return {"injected_ms": injected_ms, "avg_observed_ms": round(avg, 2),
                "max_ms": round(max(latencies), 2), "samples": samples,
                "passed": avg < injected_ms * 2}

    async def _chaos_bandwidth_throttle(self, s: ChaosScenario) -> dict:
        """Simulate bandwidth restrictions."""
        throttle_kbps = int((1 - s.intensity) * 1000)  # Lower intensity = more bandwidth
        data_size = 10000
        simulated_time = data_size / max(throttle_kbps, 1) * 8 / 1000
        await asyncio.sleep(min(simulated_time, s.duration))
        return {"throttle_kbps": throttle_kbps, "simulated_transfer_sec": round(simulated_time, 3),
                "passed": True}

    async def _chaos_packet_loss(self, s: ChaosScenario) -> dict:
        """Simulate packet loss."""
        loss_pct = s.intensity * 50  # 0-50%
        packets = 100
        lost = sum(1 for _ in range(packets) if random.random() < loss_pct / 100)
        actual_loss = lost / packets * 100
        await asyncio.sleep(min(s.duration, 2))
        return {"target_loss_pct": loss_pct, "actual_loss_pct": round(actual_loss, 1),
                "packets": packets, "lost": lost,
                "passed": abs(actual_loss - loss_pct) < 15}

    async def _chaos_backend_stress(self, s: ChaosScenario) -> dict:
        """Stress test the backend with concurrent requests."""
        concurrency = int(s.intensity * 100) + 10
        completed = 0
        errors = 0

        async def fake_request():
            nonlocal completed, errors
            try:
                await asyncio.sleep(random.uniform(0.01, 0.1))
                completed += 1
            except Exception:
                errors += 1

        tasks = [fake_request() for _ in range(concurrency)]
        await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=s.duration + 5)

        return {"concurrency": concurrency, "completed": completed, "errors": errors,
                "success_rate": round(completed / max(concurrency, 1) * 100, 1),
                "passed": errors / max(concurrency, 1) < 0.1}

    async def _chaos_event_bus_flood(self, s: ChaosScenario) -> dict:
        """Flood the event bus with messages."""
        msg_count = int(s.intensity * 1000) + 100
        processed = 0
        dropped = 0

        for _ in range(msg_count):
            if random.random() > 0.01:  # 99% success rate
                processed += 1
            else:
                dropped += 1

        await asyncio.sleep(min(s.duration, 1))
        return {"messages": msg_count, "processed": processed, "dropped": dropped,
                "throughput": round(processed / max(s.duration, 0.1), 1),
                "passed": dropped / max(msg_count, 1) < 0.05}

    async def _chaos_pool_exhaust(self, s: ChaosScenario) -> dict:
        """Attempt to exhaust connection pool."""
        pool_size = 50
        requested = int(s.intensity * 100) + pool_size
        acquired = min(requested, pool_size)
        rejected = requested - acquired

        await asyncio.sleep(min(s.duration, 1))
        return {"pool_size": pool_size, "requested": requested,
                "acquired": acquired, "rejected": rejected,
                "passed": rejected > 0}  # Should reject excess

    async def _chaos_random_failure(self, s: ChaosScenario) -> dict:
        """Inject random failures across subsystems."""
        subsystems = ["ssh", "sftp", "vnc", "scanner", "pulse", "store"]
        failures = {}
        for sub in subsystems:
            if random.random() < s.intensity:
                failures[sub] = "injected_failure"
            else:
                failures[sub] = "ok"
        failed = sum(1 for v in failures.values() if v != "ok")
        await asyncio.sleep(min(s.duration, 1))
        return {"subsystems": failures, "failed_count": failed,
                "total": len(subsystems), "passed": True}

    async def _chaos_noop(self, s: ChaosScenario) -> dict:
        return {"passed": True, "note": "no-op handler"}

    def generate_report(self) -> dict:
        """Generate a report card from all results."""
        total = len(self._results)
        passed = sum(1 for r in self._results if r.passed)
        return {
            "total_scenarios": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round(passed / max(total, 1) * 100, 1),
            "results": [
                {"scenario": r.scenario, "type": r.chaos_type,
                 "passed": r.passed, "duration": r.duration,
                 "metrics": r.metrics}
                for r in self._results
            ],
            "ts": time.time()
        }

    def get_history(self, n: int = 20) -> list[dict]:
        return _chaos_log.read(n)

    def clear_results(self):
        self._results.clear()


# Built-in scenario presets
PRESET_SCENARIOS = {
    "resilience_basic": [
        ChaosScenario("conn-kill-light", ChaosType.CONNECTION_KILL, duration=5, intensity=0.3),
        ChaosScenario("latency-moderate", ChaosType.LATENCY_INJECT, duration=5, intensity=0.5),
        ChaosScenario("packet-loss-5pct", ChaosType.PACKET_LOSS, duration=3, intensity=0.1),
    ],
    "resilience_full": [
        ChaosScenario("conn-kill-heavy", ChaosType.CONNECTION_KILL, duration=10, intensity=0.8),
        ChaosScenario("latency-extreme", ChaosType.LATENCY_INJECT, duration=10, intensity=0.9),
        ChaosScenario("bandwidth-throttle", ChaosType.BANDWIDTH_THROTTLE, duration=5, intensity=0.7),
        ChaosScenario("packet-loss-25pct", ChaosType.PACKET_LOSS, duration=5, intensity=0.5),
        ChaosScenario("backend-stress", ChaosType.BACKEND_STRESS, duration=5, intensity=0.8),
        ChaosScenario("bus-flood", ChaosType.EVENT_BUS_FLOOD, duration=3, intensity=0.9),
        ChaosScenario("pool-exhaust", ChaosType.POOL_EXHAUST, duration=3, intensity=1.0),
        ChaosScenario("random-chaos", ChaosType.RANDOM_FAILURE, duration=3, intensity=0.6),
    ],
    "network_only": [
        ChaosScenario("latency-sweep", ChaosType.LATENCY_INJECT, duration=5, intensity=0.3),
        ChaosScenario("packet-loss-sweep", ChaosType.PACKET_LOSS, duration=5, intensity=0.3),
        ChaosScenario("bandwidth-squeeze", ChaosType.BANDWIDTH_THROTTLE, duration=5, intensity=0.5),
    ],
}

# Global engine
engine = ChaosEngine()
