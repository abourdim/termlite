"""
TermLite — Pulse Correlation Engine
Temporal correlation (recurring patterns, cross-metric, degradation trends),
cross-host correlation (simultaneous slowdowns, firewall changes, router issues),
and insight generation (natural language summaries, severity ranking).
"""
import time
import math
import logging
from dataclasses import dataclass, field
from collections import defaultdict
from backend.store import AppendLog, JsonStore

logger = logging.getLogger("termlite.pulse.correlation")
_correlation_log = AppendLog("correlations", max_lines=20000)
_insights_store = JsonStore("insights")


@dataclass
class Correlation:
    id: str
    correlation_type: str  # temporal, cross_metric, cross_host, degradation
    sources: list[str] = field(default_factory=list)
    confidence: float = 0.0  # 0.0 - 1.0
    description: str = ""
    severity: str = "info"  # info, warning, critical
    ts: float = 0.0
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.ts:
            self.ts = time.time()


@dataclass
class Insight:
    id: str
    title: str
    summary: str
    severity: str = "info"
    correlations: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    ts: float = 0.0

    def __post_init__(self):
        if not self.ts:
            self.ts = time.time()


class CorrelationEngine:
    """Analyzes metrics and events for patterns and correlations."""

    def __init__(self):
        self._correlations: list[Correlation] = []
        self._insights: list[Insight] = []
        self._counter = 0

    def _next_id(self, prefix: str = "corr") -> str:
        self._counter += 1
        return f"{prefix}_{int(time.time())}_{self._counter}"

    def analyze_temporal(self, metric_name: str, values: list[float],
                        timestamps: list[float] = None) -> list[Correlation]:
        """Find temporal patterns in a single metric series."""
        correlations = []
        if len(values) < 5:
            return correlations

        # Trend detection (linear regression)
        n = len(values)
        x = list(range(n))
        x_mean = sum(x) / n
        y_mean = sum(values) / n
        numerator = sum((x[i] - x_mean) * (values[i] - y_mean) for i in range(n))
        denominator = sum((x[i] - x_mean) ** 2 for i in range(n))

        if denominator > 0:
            slope = numerator / denominator
            # Normalize slope relative to mean
            rel_slope = slope / max(abs(y_mean), 0.001)

            if abs(rel_slope) > 0.05:  # >5% change per unit
                direction = "increasing" if slope > 0 else "decreasing"
                severity = "warning" if abs(rel_slope) > 0.15 else "info"
                c = Correlation(
                    id=self._next_id("trend"),
                    correlation_type="degradation",
                    sources=[metric_name],
                    confidence=min(abs(rel_slope) * 5, 1.0),
                    description=f"{metric_name} is {direction} (slope: {slope:.4f}/unit)",
                    severity=severity,
                    metadata={"slope": slope, "relative_slope": rel_slope, "direction": direction}
                )
                correlations.append(c)

        # Spike detection (z-score)
        if n >= 10:
            mean = sum(values) / n
            std = math.sqrt(sum((v - mean) ** 2 for v in values) / n) if n > 1 else 0
            if std > 0:
                spikes = []
                for i, v in enumerate(values):
                    z = (v - mean) / std
                    if abs(z) > 2.5:
                        spikes.append({"index": i, "value": v, "z_score": round(z, 2)})
                if spikes:
                    c = Correlation(
                        id=self._next_id("spike"),
                        correlation_type="temporal",
                        sources=[metric_name],
                        confidence=min(len(spikes) / n * 10, 1.0),
                        description=f"{len(spikes)} anomalous spikes in {metric_name}",
                        severity="warning" if len(spikes) > 2 else "info",
                        metadata={"spikes": spikes, "mean": round(mean, 2), "std": round(std, 2)}
                    )
                    correlations.append(c)

        # Periodicity detection (simple autocorrelation)
        if n >= 20:
            best_lag = 0
            best_corr = 0
            for lag in range(2, min(n // 2, 50)):
                pairs = [(values[i], values[i + lag]) for i in range(n - lag)]
                if not pairs:
                    continue
                x_vals = [p[0] for p in pairs]
                y_vals = [p[1] for p in pairs]
                xm = sum(x_vals) / len(x_vals)
                ym = sum(y_vals) / len(y_vals)
                num = sum((x_vals[i] - xm) * (y_vals[i] - ym) for i in range(len(pairs)))
                dx = math.sqrt(sum((v - xm) ** 2 for v in x_vals))
                dy = math.sqrt(sum((v - ym) ** 2 for v in y_vals))
                if dx > 0 and dy > 0:
                    r = num / (dx * dy)
                    if r > best_corr:
                        best_corr = r
                        best_lag = lag

            if best_corr > 0.7:
                c = Correlation(
                    id=self._next_id("period"),
                    correlation_type="temporal",
                    sources=[metric_name],
                    confidence=best_corr,
                    description=f"{metric_name} shows periodic pattern (period ~{best_lag} samples)",
                    severity="info",
                    metadata={"period": best_lag, "autocorrelation": round(best_corr, 3)}
                )
                correlations.append(c)

        self._correlations.extend(correlations)
        return correlations

    def analyze_cross_metric(self, metrics: dict[str, list[float]]) -> list[Correlation]:
        """Find correlations between different metrics."""
        correlations = []
        names = list(metrics.keys())

        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a = metrics[names[i]]
                b = metrics[names[j]]
                min_len = min(len(a), len(b))
                if min_len < 5:
                    continue

                a = a[:min_len]
                b = b[:min_len]

                r = self._pearson(a, b)
                if abs(r) > 0.7:
                    direction = "positively" if r > 0 else "inversely"
                    c = Correlation(
                        id=self._next_id("xmetric"),
                        correlation_type="cross_metric",
                        sources=[names[i], names[j]],
                        confidence=abs(r),
                        description=f"{names[i]} and {names[j]} are {direction} correlated (r={r:.3f})",
                        severity="info",
                        metadata={"pearson_r": round(r, 3), "samples": min_len}
                    )
                    correlations.append(c)

        self._correlations.extend(correlations)
        return correlations

    def analyze_cross_host(self, host_metrics: dict[str, dict[str, list[float]]]) -> list[Correlation]:
        """Find simultaneous patterns across hosts."""
        correlations = []
        hosts = list(host_metrics.keys())

        for i in range(len(hosts)):
            for j in range(i + 1, len(hosts)):
                common_metrics = set(host_metrics[hosts[i]].keys()) & set(host_metrics[hosts[j]].keys())
                for metric in common_metrics:
                    a = host_metrics[hosts[i]][metric]
                    b = host_metrics[hosts[j]][metric]
                    min_len = min(len(a), len(b))
                    if min_len < 5:
                        continue

                    r = self._pearson(a[:min_len], b[:min_len])
                    if abs(r) > 0.8:
                        c = Correlation(
                            id=self._next_id("xhost"),
                            correlation_type="cross_host",
                            sources=[f"{hosts[i]}:{metric}", f"{hosts[j]}:{metric}"],
                            confidence=abs(r),
                            description=f"Simultaneous {metric} pattern on {hosts[i]} and {hosts[j]}",
                            severity="warning" if abs(r) > 0.9 else "info",
                            metadata={"hosts": [hosts[i], hosts[j]], "metric": metric, "pearson_r": round(r, 3)}
                        )
                        correlations.append(c)

        self._correlations.extend(correlations)
        return correlations

    def generate_insights(self) -> list[Insight]:
        """Generate natural language insights from correlations."""
        insights = []

        # Group by type
        by_type = defaultdict(list)
        for c in self._correlations:
            by_type[c.correlation_type].append(c)

        # Degradation trends
        degs = by_type.get("degradation", [])
        if degs:
            critical = [d for d in degs if d.severity == "warning"]
            if critical:
                sources = [d.sources[0] for d in critical[:3]]
                insight = Insight(
                    id=self._next_id("insight"),
                    title="Performance Degradation Detected",
                    summary=f"{len(critical)} metric(s) showing degradation trend: {', '.join(sources)}",
                    severity="warning",
                    correlations=[d.id for d in critical],
                    suggestions=[
                        "Check resource usage on affected hosts",
                        "Review recent configuration changes",
                        "Consider scaling or load balancing"
                    ]
                )
                insights.append(insight)

        # Cross-host patterns
        xhosts = by_type.get("cross_host", [])
        if xhosts:
            insight = Insight(
                id=self._next_id("insight"),
                title="Cross-Host Pattern Detected",
                summary=f"{len(xhosts)} metric(s) showing simultaneous changes across hosts — possible shared infrastructure issue",
                severity="warning" if any(x.severity == "warning" for x in xhosts) else "info",
                correlations=[x.id for x in xhosts],
                suggestions=[
                    "Check shared network equipment (router, switch, firewall)",
                    "Verify DNS and upstream connectivity",
                    "Review recent infrastructure changes"
                ]
            )
            insights.append(insight)

        # Spikes
        spikes = [c for c in by_type.get("temporal", []) if "spike" in c.id]
        if spikes:
            insight = Insight(
                id=self._next_id("insight"),
                title="Anomalous Spikes",
                summary=f"Detected anomalous spikes in {len(spikes)} metric(s)",
                severity="info",
                correlations=[s.id for s in spikes],
                suggestions=["Investigate spike timing for external events", "Set up alerts for these thresholds"]
            )
            insights.append(insight)

        self._insights.extend(insights)

        # Persist insights
        for ins in insights:
            _insights_store.add({
                "title": ins.title, "summary": ins.summary,
                "severity": ins.severity, "suggestions": ins.suggestions,
                "ts": ins.ts
            })

        return insights

    def get_correlations(self, min_confidence: float = 0.0) -> list[dict]:
        return [
            {"id": c.id, "type": c.correlation_type, "sources": c.sources,
             "confidence": c.confidence, "description": c.description,
             "severity": c.severity, "metadata": c.metadata, "ts": c.ts}
            for c in self._correlations if c.confidence >= min_confidence
        ]

    def get_insights(self) -> list[dict]:
        return [
            {"id": i.id, "title": i.title, "summary": i.summary,
             "severity": i.severity, "suggestions": i.suggestions, "ts": i.ts}
            for i in self._insights
        ]

    def clear(self):
        self._correlations.clear()
        self._insights.clear()

    @staticmethod
    def _pearson(a: list[float], b: list[float]) -> float:
        n = len(a)
        if n == 0:
            return 0
        am = sum(a) / n
        bm = sum(b) / n
        num = sum((a[i] - am) * (b[i] - bm) for i in range(n))
        da = math.sqrt(sum((v - am) ** 2 for v in a))
        db = math.sqrt(sum((v - bm) ** 2 for v in b))
        if da == 0 or db == 0:
            return 0
        return num / (da * db)


# Global engine
correlation_engine = CorrelationEngine()
