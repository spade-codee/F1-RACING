"""
Data provider abstraction.

The platform must not care where its data comes from. Today everything is
synthetic or derived from the physical models; tomorrow a caller may want to
back the same interfaces with a public timing dataset or a stored historical
race. That swap must not require touching the simulation engines, the API
routes or a single line of frontend code.

    DataProvider (protocol)
        |
        +-- SyntheticDataProvider   generated from the physical models  [default]
        +-- HistoricalDataProvider  replays stored sessions from the database
        +-- PublicDataProvider      adapter for a public motorsport dataset

Every payload carries a `provenance` field so the UI can label it honestly.
A provider that cannot serve a request raises `DataNotAvailable` rather than
inventing a plausible answer -- fabricating data would defeat the entire point
of the provenance system.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterable, Protocol


class DataNotAvailable(Exception):
    """
    Raised when a provider genuinely has no data for a request.

    Deliberately an exception rather than an empty result: callers must decide
    how to present the absence, and a silent empty list is indistinguishable
    from a legitimately empty dataset.
    """

    def __init__(self, resource: str, reason: str = "") -> None:
        self.resource = resource
        self.reason = reason
        super().__init__(f"No data available for {resource}" + (f": {reason}" if reason else ""))


@dataclass(frozen=True)
class ProviderCapabilities:
    """What a provider can actually serve, so the UI can adapt."""

    circuits: bool = False
    drivers: bool = False
    telemetry: bool = False
    historical_races: bool = False
    live_timing: bool = False
    weather: bool = False


class DataProvider(ABC):
    """
    The interface every data source implements.

    Methods return plain dictionaries rather than ORM objects or Pydantic
    models so a provider never has to import the API layer -- the dependency
    points one way, from the API into the providers.
    """

    name: str = "abstract"
    provenance: str = "ESTIMATED"

    @abstractmethod
    def capabilities(self) -> ProviderCapabilities: ...

    @abstractmethod
    def list_circuits(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def get_circuit(self, circuit_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def list_drivers(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def get_driver(self, driver_id: str) -> dict[str, Any]: ...

    def get_telemetry(self, circuit_id: str, driver_id: str, lap: int) -> dict[str, Any]:
        raise DataNotAvailable(
            f"telemetry/{circuit_id}/{driver_id}/{lap}",
            f"{self.name} provider does not serve telemetry",
        )

    def list_races(self) -> list[dict[str, Any]]:
        raise DataNotAvailable("races", f"{self.name} provider has no race history")

    def get_race(self, race_id: str) -> dict[str, Any]:
        raise DataNotAvailable(f"races/{race_id}", f"{self.name} provider has no race history")


class SyntheticDataProvider(DataProvider):
    """
    Default provider: everything is generated from the physical models.

    This is what makes the application work with zero configuration. It serves
    circuits (integrated geometry plus derived characteristics), drivers (the
    synthetic entry list) and telemetry (solved from the lap-time model).
    """

    name = "synthetic"
    provenance = "SIMULATED"

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            circuits=True, drivers=True, telemetry=True, weather=True
        )

    def list_circuits(self) -> list[dict[str, Any]]:
        from .circuits.loader import list_circuits
        from ..schemas.circuit import circuit_summary

        return [circuit_summary(c).model_dump() for c in list_circuits()]

    def get_circuit(self, circuit_id: str) -> dict[str, Any]:
        from .circuits.loader import load_circuit
        from ..schemas.circuit import circuit_detail

        try:
            return circuit_detail(load_circuit(circuit_id)).model_dump()
        except KeyError as exc:
            raise DataNotAvailable(f"circuits/{circuit_id}") from exc

    def list_drivers(self) -> list[dict[str, Any]]:
        from ..schemas.driver import driver_summary
        from .entrants import DRIVERS

        return [driver_summary(d).model_dump() for d in DRIVERS]

    def get_driver(self, driver_id: str) -> dict[str, Any]:
        from ..schemas.driver import driver_detail
        from .entrants import DRIVERS_BY_ID

        driver = DRIVERS_BY_ID.get(driver_id)
        if driver is None:
            raise DataNotAvailable(f"drivers/{driver_id}")
        return driver_detail(driver).model_dump()

    def get_telemetry(self, circuit_id: str, driver_id: str, lap: int) -> dict[str, Any]:
        from ..schemas.telemetry import telemetry_payload
        from ..telemetry.synthesizer import generate_lap

        try:
            return telemetry_payload(
                generate_lap(circuit_id, driver_id, lap_number=lap)
            ).model_dump()
        except KeyError as exc:
            raise DataNotAvailable(f"telemetry/{circuit_id}/{driver_id}/{lap}") from exc


class HistoricalDataProvider(DataProvider):
    """
    Serves races previously stored in the database.

    Implemented as a thin read layer over the `races`, `laps` and `telemetry`
    tables. Present so that simulated races can be persisted and re-served
    through exactly the same interface as any other source.
    """

    name = "historical"
    provenance = "SIMULATED"

    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(historical_races=True, telemetry=True)

    def list_circuits(self) -> list[dict[str, Any]]:
        raise DataNotAvailable("circuits", "historical provider defers to the synthetic library")

    def get_circuit(self, circuit_id: str) -> dict[str, Any]:
        raise DataNotAvailable(f"circuits/{circuit_id}")

    def list_drivers(self) -> list[dict[str, Any]]:
        raise DataNotAvailable("drivers")

    def get_driver(self, driver_id: str) -> dict[str, Any]:
        raise DataNotAvailable(f"drivers/{driver_id}")

    def list_races(self) -> list[dict[str, Any]]:
        from ..db.models import RaceRecord

        with self._session_factory() as session:
            rows = session.query(RaceRecord).order_by(RaceRecord.created_at.desc()).all()
            return [row.as_summary() for row in rows]

    def get_race(self, race_id: str) -> dict[str, Any]:
        from ..db.models import RaceRecord

        with self._session_factory() as session:
            row = session.get(RaceRecord, race_id)
            if row is None:
                raise DataNotAvailable(f"races/{race_id}")
            return row.as_detail()


class PublicDataProvider(DataProvider):
    """
    Adapter placeholder for a public motorsport dataset.

    NOT IMPLEMENTED, deliberately. It exists to fix the shape of the seam: a
    real implementation supplies a base URL and a mapping from that source's
    identifiers onto this platform's, and nothing else in the codebase
    changes. Until one is wired up, every method raises `DataNotAvailable`
    rather than silently falling back to synthetic data, because a silent
    fallback is precisely how fabricated data ends up presented as real.

    Integration checklist for whoever implements this:
      1. map the source's circuit and driver identifiers to ours
      2. resample telemetry onto our uniform distance grid
      3. set `provenance = "PUBLIC"` on everything served
      4. register it in `get_provider()` below
    """

    name = "public"
    provenance = "PUBLIC"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = base_url

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities()

    def _unavailable(self, resource: str):
        raise DataNotAvailable(
            resource,
            "no public data adapter is configured -- see PublicDataProvider docstring",
        )

    def list_circuits(self) -> list[dict[str, Any]]:
        self._unavailable("circuits")

    def get_circuit(self, circuit_id: str) -> dict[str, Any]:
        self._unavailable(f"circuits/{circuit_id}")

    def list_drivers(self) -> list[dict[str, Any]]:
        self._unavailable("drivers")

    def get_driver(self, driver_id: str) -> dict[str, Any]:
        self._unavailable(f"drivers/{driver_id}")


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------

_PROVIDERS: dict[str, DataProvider] = {}


def get_provider(name: str = "synthetic") -> DataProvider:
    """Resolve a provider by name, constructing it on first use."""
    if name in _PROVIDERS:
        return _PROVIDERS[name]

    if name == "synthetic":
        provider: DataProvider = SyntheticDataProvider()
    elif name == "historical":
        from ..db.session import session_scope

        provider = HistoricalDataProvider(session_scope)
    elif name == "public":
        provider = PublicDataProvider()
    else:
        raise KeyError(f"unknown data provider: {name!r}")

    _PROVIDERS[name] = provider
    return provider


def available_providers() -> list[dict[str, Any]]:
    """Describe every provider, for the settings page."""
    descriptions = []
    for name in ("synthetic", "historical", "public"):
        try:
            provider = get_provider(name)
            caps = provider.capabilities()
        except Exception:  # pragma: no cover - defensive, provider construction
            continue
        descriptions.append(
            {
                "name": name,
                "provenance": provider.provenance,
                "capabilities": {
                    "circuits": caps.circuits,
                    "drivers": caps.drivers,
                    "telemetry": caps.telemetry,
                    "historical_races": caps.historical_races,
                    "live_timing": caps.live_timing,
                    "weather": caps.weather,
                },
            }
        )
    return descriptions
