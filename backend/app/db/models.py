"""
Relational schema.

Designed for PostgreSQL and written so it runs unchanged on SQLite, which is
what lets the application start with no database to provision.

The design principle here is that the *structure* of a race lives in columns,
not in a JSON blob. Circuits have segments; races have laps; laps belong to
drivers and carry tyre state. Those are the relationships you want to query --
"every stint longer than 25 laps on the hard tyre", "average pit loss by team"
-- and they are unanswerable if the race is one opaque document.

JSON columns appear in exactly two places, both deliberate:
  * `SimulationRecord.request` -- the input payload, stored verbatim so a run
    is reproducible even if the request schema later changes
  * `SimulationRecord.result_summary` -- aggregated distributions, which are
    genuinely schemaless and are never queried field-by-field

Telemetry is stored as binary arrays rather than rows. A single lap is ~1500
samples across ten channels; at one row per sample a race weekend would be
tens of millions of rows to serve a chart that always reads the whole lap
anyway. The array is the natural unit of access, so it is the unit of storage.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# --------------------------------------------------------------------------
# Reference data
# --------------------------------------------------------------------------


class CircuitRecord(Base):
    __tablename__ = "circuits"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    short_name: Mapped[str] = mapped_column(String(64), nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    locality: Mapped[str] = mapped_column(String(160), nullable=False)
    length_m: Mapped[float] = mapped_column(Float, nullable=False)
    corner_count: Mapped[int] = mapped_column(Integer, nullable=False)
    race_laps: Mapped[int] = mapped_column(Integer, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    altitude_m: Mapped[float] = mapped_column(Float, default=0.0)
    downforce_level: Mapped[float] = mapped_column(Float, nullable=False)
    overtaking_difficulty: Mapped[float] = mapped_column(Float, nullable=False)
    pit_lane_loss_s: Mapped[float] = mapped_column(Float, nullable=False)
    safety_car_probability: Mapped[float] = mapped_column(Float, nullable=False)
    lap_record_s: Mapped[float | None] = mapped_column(Float)
    lap_record_holder: Mapped[str | None] = mapped_column(String(120))
    lap_record_year: Mapped[int | None] = mapped_column(Integer)
    provenance: Mapped[str] = mapped_column(String(16), default="PUBLIC")

    segments: Mapped[list["CircuitSegmentRecord"]] = relationship(
        back_populates="circuit", cascade="all, delete-orphan"
    )
    corners: Mapped[list["CornerRecord"]] = relationship(
        back_populates="circuit", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("length_m > 0", name="ck_circuit_length_positive"),
        CheckConstraint(
            "downforce_level >= 0 AND downforce_level <= 1",
            name="ck_circuit_downforce_range",
        ),
    )


class CircuitSegmentRecord(Base):
    """One authored spine segment -- the geometry source of truth."""

    __tablename__ = "circuit_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    circuit_id: Mapped[str] = mapped_column(
        ForeignKey("circuits.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    length_m: Mapped[float] = mapped_column(Float, default=0.0)
    radius_m: Mapped[float] = mapped_column(Float, default=0.0)
    angle_deg: Mapped[float] = mapped_column(Float, default=0.0)
    elevation_change_m: Mapped[float] = mapped_column(Float, default=0.0)

    circuit: Mapped[CircuitRecord] = relationship(back_populates="segments")

    __table_args__ = (
        UniqueConstraint("circuit_id", "sequence", name="uq_segment_order"),
        Index("ix_segment_circuit", "circuit_id"),
    )


class CornerRecord(Base):
    __tablename__ = "corners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    circuit_id: Mapped[str] = mapped_column(
        ForeignKey("circuits.id", ondelete="CASCADE"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    apex_distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    entry_distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    exit_distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    radius_m: Mapped[float] = mapped_column(Float, nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    apex_speed_kph: Mapped[float | None] = mapped_column(Float)
    sector: Mapped[int] = mapped_column(Integer, nullable=False)

    circuit: Mapped[CircuitRecord] = relationship(back_populates="corners")

    __table_args__ = (
        UniqueConstraint("circuit_id", "number", name="uq_corner_number"),
        Index("ix_corner_circuit", "circuit_id"),
    )


class TeamRecord(Base):
    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    short_name: Mapped[str] = mapped_column(String(64), nullable=False)
    colour: Mapped[str] = mapped_column(String(9), nullable=False)
    power_scale: Mapped[float] = mapped_column(Float, nullable=False)
    downforce_scale: Mapped[float] = mapped_column(Float, nullable=False)
    drag_scale: Mapped[float] = mapped_column(Float, nullable=False)
    pit_crew_mean_s: Mapped[float] = mapped_column(Float, nullable=False)
    pit_crew_sigma_s: Mapped[float] = mapped_column(Float, nullable=False)
    reliability: Mapped[float] = mapped_column(Float, nullable=False)

    drivers: Mapped[list["DriverRecord"]] = relationship(back_populates="team")


class DriverRecord(Base):
    __tablename__ = "drivers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(3), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    nationality: Mapped[str] = mapped_column(String(80), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), nullable=False)
    pace_scale: Mapped[float] = mapped_column(Float, nullable=False)
    consistency_sigma_s: Mapped[float] = mapped_column(Float, nullable=False)
    tyre_management: Mapped[float] = mapped_column(Float, nullable=False)
    qualifying_delta_s: Mapped[float] = mapped_column(Float, nullable=False)
    wet_skill: Mapped[float] = mapped_column(Float, nullable=False)
    racecraft: Mapped[float] = mapped_column(Float, nullable=False)
    start_delta_s: Mapped[float] = mapped_column(Float, nullable=False)
    experience_races: Mapped[int] = mapped_column(Integer, default=0)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)

    team: Mapped[TeamRecord] = relationship(back_populates="drivers")

    __table_args__ = (
        UniqueConstraint("number", name="uq_driver_number"),
        Index("ix_driver_team", "team_id"),
    )


# --------------------------------------------------------------------------
# Race data
# --------------------------------------------------------------------------


class RaceRecord(Base):
    __tablename__ = "races"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    circuit_id: Mapped[str] = mapped_column(ForeignKey("circuits.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    session_type: Mapped[str] = mapped_column(String(24), default="RACE")
    race_laps: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    provenance: Mapped[str] = mapped_column(String(16), default="SIMULATED")
    track_temp_c: Mapped[float] = mapped_column(Float, default=38.0)
    air_temp_c: Mapped[float] = mapped_column(Float, default=24.0)
    is_wet: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    laps: Mapped[list["LapRecord"]] = relationship(
        back_populates="race", cascade="all, delete-orphan"
    )
    pit_stops: Mapped[list["PitStopRecord"]] = relationship(
        back_populates="race", cascade="all, delete-orphan"
    )
    results: Mapped[list["RaceResultRecord"]] = relationship(
        back_populates="race", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_race_circuit_created", "circuit_id", "created_at"),)

    def as_summary(self) -> dict:
        return {
            "id": self.id,
            "circuit_id": self.circuit_id,
            "name": self.name,
            "session_type": self.session_type,
            "race_laps": self.race_laps,
            "seed": self.seed,
            "provenance": self.provenance,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def as_detail(self) -> dict:
        return {
            **self.as_summary(),
            "track_temp_c": self.track_temp_c,
            "air_temp_c": self.air_temp_c,
            "is_wet": self.is_wet,
            "results": [r.as_dict() for r in sorted(self.results, key=lambda x: x.position)],
            "laps": [l.as_dict() for l in self.laps],
            "pit_stops": [p.as_dict() for p in self.pit_stops],
        }


class LapRecord(Base):
    """One driver's lap. The grain of the race: one row per driver per lap."""

    __tablename__ = "laps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    race_id: Mapped[str] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE"), nullable=False
    )
    driver_id: Mapped[str] = mapped_column(ForeignKey("drivers.id"), nullable=False)
    lap_number: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    lap_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    cumulative_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    gap_to_leader_s: Mapped[float] = mapped_column(Float, default=0.0)
    gap_to_ahead_s: Mapped[float] = mapped_column(Float, default=0.0)
    compound: Mapped[str] = mapped_column(String(16), nullable=False)
    tyre_age: Mapped[int] = mapped_column(Integer, default=0)
    tyre_grip_fraction: Mapped[float] = mapped_column(Float, default=1.0)
    fuel_kg: Mapped[float] = mapped_column(Float, default=0.0)
    in_pit: Mapped[bool] = mapped_column(Boolean, default=False)
    under_safety_car: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")

    race: Mapped[RaceRecord] = relationship(back_populates="laps")

    __table_args__ = (
        UniqueConstraint("race_id", "driver_id", "lap_number", name="uq_lap_identity"),
        Index("ix_lap_race_lap", "race_id", "lap_number"),
        Index("ix_lap_driver", "race_id", "driver_id"),
        CheckConstraint("lap_time_s > 0", name="ck_lap_time_positive"),
    )

    def as_dict(self) -> dict:
        return {
            "lap": self.lap_number,
            "driver_id": self.driver_id,
            "position": self.position,
            "lap_time_s": self.lap_time_s,
            "cumulative_time_s": self.cumulative_time_s,
            "gap_to_leader_s": self.gap_to_leader_s,
            "gap_to_ahead_s": self.gap_to_ahead_s,
            "compound": self.compound,
            "tyre_age": self.tyre_age,
            "tyre_grip_fraction": self.tyre_grip_fraction,
            "fuel_kg": self.fuel_kg,
            "in_pit": self.in_pit,
            "under_safety_car": self.under_safety_car,
            "status": self.status,
        }


class PitStopRecord(Base):
    __tablename__ = "pit_stops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    race_id: Mapped[str] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE"), nullable=False
    )
    driver_id: Mapped[str] = mapped_column(ForeignKey("drivers.id"), nullable=False)
    lap_number: Mapped[int] = mapped_column(Integer, nullable=False)
    from_compound: Mapped[str] = mapped_column(String(16), nullable=False)
    to_compound: Mapped[str] = mapped_column(String(16), nullable=False)
    stationary_s: Mapped[float] = mapped_column(Float, nullable=False)
    total_loss_s: Mapped[float] = mapped_column(Float, nullable=False)
    under_safety_car: Mapped[bool] = mapped_column(Boolean, default=False)
    tyre_age_at_stop: Mapped[int] = mapped_column(Integer, default=0)

    race: Mapped[RaceRecord] = relationship(back_populates="pit_stops")

    __table_args__ = (Index("ix_pit_race_driver", "race_id", "driver_id"),)

    def as_dict(self) -> dict:
        return {
            "lap": self.lap_number,
            "driver_id": self.driver_id,
            "from_compound": self.from_compound,
            "to_compound": self.to_compound,
            "stationary_s": self.stationary_s,
            "total_loss_s": self.total_loss_s,
            "under_safety_car": self.under_safety_car,
            "tyre_age_at_stop": self.tyre_age_at_stop,
        }


class RaceResultRecord(Base):
    __tablename__ = "race_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    race_id: Mapped[str] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE"), nullable=False
    )
    driver_id: Mapped[str] = mapped_column(ForeignKey("drivers.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    grid_position: Mapped[int] = mapped_column(Integer, nullable=False)
    total_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    gap_to_winner_s: Mapped[float] = mapped_column(Float, default=0.0)
    best_lap_s: Mapped[float] = mapped_column(Float, default=0.0)
    laps_completed: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="FINISHED")

    race: Mapped[RaceRecord] = relationship(back_populates="results")

    __table_args__ = (
        UniqueConstraint("race_id", "driver_id", name="uq_result_identity"),
        Index("ix_result_race_position", "race_id", "position"),
    )

    def as_dict(self) -> dict:
        return {
            "driver_id": self.driver_id,
            "position": self.position,
            "grid_position": self.grid_position,
            "positions_gained": self.grid_position - self.position,
            "total_time_s": self.total_time_s,
            "gap_to_winner_s": self.gap_to_winner_s,
            "best_lap_s": self.best_lap_s,
            "laps_completed": self.laps_completed,
            "status": self.status,
        }


class TelemetryRecord(Base):
    """
    One lap of telemetry, stored as packed float32 arrays.

    `channels` maps channel name to (offset, length) within `payload`, so a
    reader can slice out one channel without deserialising the rest. Storing
    ~1500 samples x 10 channels as rows would be 15,000 rows per lap for data
    that is always read whole.
    """

    __tablename__ = "telemetry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    race_id: Mapped[str | None] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE")
    )
    circuit_id: Mapped[str] = mapped_column(ForeignKey("circuits.id"), nullable=False)
    driver_id: Mapped[str] = mapped_column(ForeignKey("drivers.id"), nullable=False)
    lap_number: Mapped[int] = mapped_column(Integer, nullable=False)
    n_samples: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_spacing_m: Mapped[float] = mapped_column(Float, nullable=False)
    channels: Mapped[dict] = mapped_column(JSON, nullable=False)
    payload: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    provenance: Mapped[str] = mapped_column(String(16), default="SIMULATED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        Index("ix_telemetry_lookup", "circuit_id", "driver_id", "lap_number"),
    )


# --------------------------------------------------------------------------
# Simulation bookkeeping
# --------------------------------------------------------------------------


class SimulationRecord(Base):
    __tablename__ = "simulations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # RACE / MONTE_CARLO
    circuit_id: Mapped[str] = mapped_column(String(64), nullable=False)
    n_simulations: Mapped[int] = mapped_column(Integer, default=1)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="QUEUED")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    request: Mapped[dict] = mapped_column(JSON, nullable=False)
    result_summary: Mapped[dict | None] = mapped_column(JSON)
    duration_s: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    strategies: Mapped[list["StrategyRecord"]] = relationship(
        back_populates="simulation", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_simulation_created", "created_at"),)


class StrategyRecord(Base):
    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str | None] = mapped_column(
        ForeignKey("simulations.id", ondelete="CASCADE")
    )
    circuit_id: Mapped[str] = mapped_column(String(64), nullable=False)
    driver_id: Mapped[str | None] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    n_stops: Mapped[int] = mapped_column(Integer, nullable=False)
    compounds: Mapped[dict] = mapped_column(JSON, nullable=False)
    stop_laps: Mapped[dict] = mapped_column(JSON, nullable=False)
    expected_race_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    relative_cost_s: Mapped[float] = mapped_column(Float, nullable=False)
    risk_index: Mapped[float] = mapped_column(Float, default=0.0)
    win_probability: Mapped[float | None] = mapped_column(Float)
    podium_probability: Mapped[float | None] = mapped_column(Float)

    simulation: Mapped[SimulationRecord | None] = relationship(back_populates="strategies")

    __table_args__ = (Index("ix_strategy_circuit_driver", "circuit_id", "driver_id"),)


class WeatherRecord(Base):
    __tablename__ = "weather"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    race_id: Mapped[str] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE"), nullable=False
    )
    lap_number: Mapped[int] = mapped_column(Integer, nullable=False)
    track_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    air_temp_c: Mapped[float] = mapped_column(Float, nullable=False)
    humidity_pct: Mapped[float] = mapped_column(Float, default=55.0)
    wind_kph: Mapped[float] = mapped_column(Float, default=0.0)
    rainfall_mm: Mapped[float] = mapped_column(Float, default=0.0)

    __table_args__ = (
        UniqueConstraint("race_id", "lap_number", name="uq_weather_lap"),
    )
