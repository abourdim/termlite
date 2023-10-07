"""
TermLite — Circuit Breaker Pattern
State machine: closed → open → half-open per adapter/host.
Prevents cascading failures by fast-failing when a host is unresponsive.
"""
import time
import logging
from enum import Enum
from dataclasses import dataclass, field
from backend.store import JsonStore

logger = logging.getLogger("termlite.circuit_breaker")
_cb_store = JsonStore("circuit_breakers")

class CBState(Enum):
    CLOSED = "closed"        # Normal — requests pass through
    OPEN = "open"            # Tripped — requests fast-fail
    HALF_OPEN = "half_open"  # Probing — one request allowed to test recovery


@dataclass
class CircuitBreaker:
    name: str
    failure_threshold: int = 5
    recovery_timeout: float = 30.0
    half_open_max: int = 1
    state: CBState = CBState.CLOSED
    failure_count: int = 0
    success_count: int = 0
    last_failure_time: float = 0.0
    last_state_change: float = 0.0
    half_open_attempts: int = 0
    total_trips: int = 0

    def __post_init__(self):
        self.last_state_change = time.time()

    def can_execute(self) -> bool:
        """Check if a request should be allowed through."""
        if self.state == CBState.CLOSED:
            return True
        if self.state == CBState.OPEN:
            if time.time() - self.last_failure_time >= self.recovery_timeout:
                self._transition(CBState.HALF_OPEN)
                return True
            return False
        if self.state == CBState.HALF_OPEN:
            return self.half_open_attempts < self.half_open_max
        return False

    def record_success(self):
        """Record a successful request."""
        if self.state == CBState.HALF_OPEN:
            self.success_count += 1
            logger.info(f"Circuit {self.name}: half-open success, closing")
            self._transition(CBState.CLOSED)
        self.failure_count = 0
        self.half_open_attempts = 0

    def record_failure(self):
        """Record a failed request."""
        self.failure_count += 1
        self.last_failure_time = time.time()

        if self.state == CBState.HALF_OPEN:
            logger.warning(f"Circuit {self.name}: half-open failure, re-opening")
            self._transition(CBState.OPEN)
            self.total_trips += 1
        elif self.state == CBState.CLOSED:
            if self.failure_count >= self.failure_threshold:
                logger.warning(f"Circuit {self.name}: threshold reached ({self.failure_count}), opening")
                self._transition(CBState.OPEN)
                self.total_trips += 1

    def force_open(self):
        """Manually trip the breaker."""
        self._transition(CBState.OPEN)
        self.total_trips += 1

    def force_close(self):
        """Manually reset the breaker."""
        self._transition(CBState.CLOSED)
        self.failure_count = 0

    def _transition(self, new_state: CBState):
        old = self.state
        self.state = new_state
        self.last_state_change = time.time()
        if new_state == CBState.HALF_OPEN:
            self.half_open_attempts = 0
        elif new_state == CBState.CLOSED:
            self.failure_count = 0
            self.half_open_attempts = 0
        logger.debug(f"Circuit {self.name}: {old.value} → {new_state.value}")

    def status(self) -> dict:
        return {
            "name": self.name,
            "state": self.state.value,
            "failure_count": self.failure_count,
            "failure_threshold": self.failure_threshold,
            "recovery_timeout": self.recovery_timeout,
            "last_failure": self.last_failure_time,
            "last_state_change": self.last_state_change,
            "total_trips": self.total_trips,
        }


class CircuitBreakerRegistry:
    """Global registry of all circuit breakers."""

    def __init__(self):
        self._breakers: dict[str, CircuitBreaker] = {}

    def get_or_create(self, name: str, **kwargs) -> CircuitBreaker:
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(name=name, **kwargs)
        return self._breakers[name]

    def get(self, name: str) -> CircuitBreaker | None:
        return self._breakers.get(name)

    def all_status(self) -> list[dict]:
        return [cb.status() for cb in self._breakers.values()]

    def reset_all(self):
        for cb in self._breakers.values():
            cb.force_close()

    def remove(self, name: str):
        self._breakers.pop(name, None)

    def open_breakers(self) -> list[str]:
        return [n for n, cb in self._breakers.items() if cb.state == CBState.OPEN]

    def save_state(self):
        for cb in self._breakers.values():
            existing = _cb_store.find(name=cb.name)
            data = cb.status()
            if existing:
                _cb_store.update(existing[0]["id"], data)
            else:
                _cb_store.add(data)

    def load_state(self):
        for item in _cb_store.all():
            name = item.get("name", "")
            if name:
                cb = self.get_or_create(name)
                cb.total_trips = item.get("total_trips", 0)


# Global registry
registry = CircuitBreakerRegistry()
