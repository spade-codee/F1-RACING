"""
Circuit library.

DATA HONESTY NOTE
-----------------
Lap distance, corner count, sector split, DRS zone count and elevation range
are taken from public circuit information. The *geometry* -- the specific radii
and arc angles that make up each spine -- is an APPROXIMATION authored for this
platform. It reproduces the recognisable shape, the corner sequence and the
relative character of each circuit (Monza's long straights and heavy braking,
Monaco's low-speed density, Suzuka's esses and figure-of-eight crossover), but
it is not a survey. Corner speeds computed from it are MODEL OUTPUT against
approximate geometry, not measured data.

Straight lengths are normalised so the integrated lap matches the published
distance exactly (see `track.normalise_to_length`); radii and angles are used
as authored. Every circuit's arcs sum to the turning number of its topology:
-360 degrees for a clockwise loop, +360 for anticlockwise, and 0 for Suzuka,
whose figure-of-eight crossover makes it the one closed circuit on the
calendar with zero net rotation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...models.track import SpineSegment, arc, straight


@dataclass(frozen=True)
class CircuitDefinition:
    """Authored description of one circuit, before geometry integration."""

    id: str
    name: str
    short_name: str
    country: str
    country_code: str
    locality: str
    published_length_m: float
    published_corner_count: int
    race_laps: int
    direction: str  # CLOCKWISE / ANTICLOCKWISE
    altitude_m: float
    # Aerodynamic trim the field would realistically run here, 0 = min drag.
    downforce_level: float
    # Difficulty of completing a pass, 0 = trivial (Monza), 1 = near-impossible.
    overtaking_difficulty: float
    pit_lane_loss_s: float  # total time lost vs staying out, excl. stationary
    pit_lane_length_m: float
    safety_car_probability: float  # per race, public historical base rate
    lap_record_s: float | None
    lap_record_holder: str | None
    lap_record_year: int | None
    sector_fractions: tuple[float, float]
    drs_zones: tuple[tuple[str, float, float], ...]
    pit_entry_fraction: float
    pit_exit_fraction: float
    spine: tuple[SpineSegment, ...]
    notes: str = ""

    @property
    def authored_turn_deg(self) -> float:
        return sum(s.angle_deg for s in self.spine if s.kind == "ARC")


# ==========================================================================
# Silverstone -- fast, flowing, high tyre energy
# ==========================================================================

SILVERSTONE = CircuitDefinition(
    id="silverstone",
    name="Silverstone Circuit",
    short_name="Silverstone",
    country="United Kingdom",
    country_code="GB",
    locality="Silverstone, Northamptonshire",
    published_length_m=5891.0,
    published_corner_count=18,
    race_laps=52,
    direction="CLOCKWISE",
    altitude_m=153.0,
    downforce_level=0.58,
    overtaking_difficulty=0.30,
    pit_lane_loss_s=19.8,
    pit_lane_length_m=395.0,
    safety_car_probability=0.34,
    lap_record_s=87.097,
    lap_record_holder="Max Verstappen",
    lap_record_year=2020,
    sector_fractions=(0.325, 0.655),
    drs_zones=(
        ("Wellington Straight", 0.205, 0.315),
        ("Hangar Straight", 0.590, 0.700),
        ("Hamilton Straight", 0.920, 0.995),
    ),
    pit_entry_fraction=0.930,
    pit_exit_fraction=0.055,
    notes=(
        "Sustained high-speed cornering through Copse and the Maggotts/Becketts "
        "complex makes this the highest lateral-energy circuit in the library; "
        "the tyre model's severity index is correspondingly high."
    ),
    spine=(
        arc(210, -52, 1, "Abbey", elevation_change_m=-3.0),
        straight(130),
        arc(380, 22, 2, "Farm Curve"),
        straight(230, elevation_change_m=-4.0),
        arc(42, -108, 3, "Village"),
        straight(35),
        arc(36, 128, 4, "The Loop"),
        straight(45),
        arc(105, 40, 5, "Aintree"),
        straight(760, elevation_change_m=2.0),  # Wellington Straight
        arc(75, 88, 6, "Brooklands"),
        straight(25),
        arc(58, -195, 7, "Luffield"),
        straight(60),
        arc(260, -30, 8, "Woodcote"),
        straight(300),  # National Straight
        arc(190, -70, 9, "Copse", elevation_change_m=2.0),
        straight(180),
        arc(118, 52, 10, "Maggotts"),
        straight(20),
        arc(74, -72, 11, "Becketts"),
        straight(15),
        arc(70, 70, 12, "Becketts Left"),
        straight(25),
        arc(130, -58, 13, "Chapel", elevation_change_m=-3.0),
        straight(770),  # Hangar Straight
        arc(145, -88, 14, "Stowe", elevation_change_m=-5.0),
        straight(260),
        arc(48, 62, 15, "Vale"),
        straight(30),
        arc(70, -95, 16, "Club"),
        straight(15),
        arc(180, -72, 17, "Club Exit", elevation_change_m=4.0),
        straight(200),
        arc(400, 18, 18, "Abbey Approach", elevation_change_m=7.0),
        straight(640),  # Hamilton Straight to the line
    ),
)


# ==========================================================================
# Monza -- minimum drag, heavy braking, low tyre energy
# ==========================================================================

MONZA = CircuitDefinition(
    id="monza",
    name="Autodromo Nazionale Monza",
    short_name="Monza",
    country="Italy",
    country_code="IT",
    locality="Monza, Lombardy",
    published_length_m=5793.0,
    published_corner_count=11,
    race_laps=53,
    direction="CLOCKWISE",
    altitude_m=162.0,
    downforce_level=0.08,
    overtaking_difficulty=0.16,
    pit_lane_loss_s=21.2,
    pit_lane_length_m=430.0,
    safety_car_probability=0.29,
    lap_record_s=80.329,
    lap_record_holder="Rubens Barrichello",
    lap_record_year=2004,
    sector_fractions=(0.330, 0.650),
    drs_zones=(
        ("Main Straight", 0.905, 0.995),
        ("Curva Grande", 0.100, 0.185),
        ("Back Straight", 0.520, 0.610),
    ),
    pit_entry_fraction=0.945,
    pit_exit_fraction=0.060,
    notes=(
        "The lowest-downforce configuration in the library. Roughly 78% of the "
        "lap is spent at full throttle, so the model runs a minimum-drag aero "
        "trim; the consequence is very low lateral energy and correspondingly "
        "low tyre degradation."
    ),
    spine=(
        straight(640),  # exit of Parabolica onto the main straight
        arc(28, -95, 1, "Variante del Rettifilo", elevation_change_m=-1.0),
        straight(50),
        arc(32, 88, 2, "Rettifilo Exit"),
        straight(590),
        arc(320, -34, 3, "Curva Grande"),
        straight(560),
        arc(38, 92, 4, "Variante della Roggia"),
        straight(45),
        arc(42, -85, 5, "Roggia Exit"),
        straight(310),
        arc(105, -78, 6, "Lesmo 1", elevation_change_m=2.0),
        straight(180),
        arc(88, -82, 7, "Lesmo 2", elevation_change_m=-2.0),
        straight(720),  # Serraglio to Ascari
        arc(115, 62, 8, "Variante Ascari"),
        straight(60),
        arc(78, -96, 9, "Ascari Right"),
        straight(55),
        arc(150, 68, 10, "Ascari Exit"),
        straight(920),  # back straight to Parabolica
        arc(155, -200, 11, "Curva Parabolica", elevation_change_m=1.0),
    ),
)


# ==========================================================================
# Spa-Francorchamps -- long, fast, big elevation
# ==========================================================================

SPA = CircuitDefinition(
    id="spa",
    name="Circuit de Spa-Francorchamps",
    short_name="Spa",
    country="Belgium",
    country_code="BE",
    locality="Stavelot, Wallonia",
    published_length_m=7004.0,
    published_corner_count=19,
    race_laps=44,
    direction="CLOCKWISE",
    altitude_m=401.0,
    downforce_level=0.38,
    overtaking_difficulty=0.22,
    pit_lane_loss_s=18.4,
    pit_lane_length_m=370.0,
    safety_car_probability=0.42,
    lap_record_s=106.286,
    lap_record_holder="Valtteri Bottas",
    lap_record_year=2018,
    sector_fractions=(0.290, 0.660),
    drs_zones=(
        ("Kemmel Straight", 0.150, 0.270),
        ("Start/Finish Straight", 0.925, 0.998),
    ),
    pit_entry_fraction=0.905,
    pit_exit_fraction=0.050,
    notes=(
        "The longest circuit in the library and the largest elevation range "
        "(about 100 m). Eau Rouge/Raidillon is authored as a compression "
        "through a steep climb; the vehicle model treats it as a high-speed "
        "corner sequence, which understates the real aerodynamic load that "
        "the vertical curvature generates."
    ),
    spine=(
        arc(22, -125, 1, "La Source"),
        straight(180, elevation_change_m=-12.0),
        arc(160, 60, 2, "Eau Rouge", elevation_change_m=8.0),
        straight(60, elevation_change_m=12.0),
        arc(180, -55, 3, "Raidillon", elevation_change_m=18.0),
        straight(80, elevation_change_m=10.0),
        arc(420, 20, 4, "Raidillon Exit", elevation_change_m=6.0),
        straight(980, elevation_change_m=12.0),  # Kemmel Straight
        arc(72, -92, 5, "Les Combes"),
        straight(55),
        arc(66, 100, 6, "Malmedy"),
        straight(120, elevation_change_m=-8.0),
        arc(55, -105, 7, "Rivage", elevation_change_m=-14.0),
        straight(150, elevation_change_m=-16.0),
        arc(210, 56, 8, "Alternator", elevation_change_m=-10.0),
        straight(420, elevation_change_m=-12.0),
        arc(185, -48, 9, "Pouhon Entry", elevation_change_m=-8.0),
        arc(150, -62, 10, "Pouhon Exit", elevation_change_m=-4.0),
        straight(340, elevation_change_m=4.0),
        arc(92, 78, 11, "Fagnes", elevation_change_m=6.0),
        straight(70),
        arc(78, -74, 12, "Fagnes Exit"),
        straight(230, elevation_change_m=8.0),
        arc(108, 46, 13, "Campus", elevation_change_m=6.0),
        straight(80),
        arc(58, -112, 14, "Campus Exit"),
        straight(300, elevation_change_m=4.0),
        arc(300, -30, 15, "Blanchimont Entry", elevation_change_m=2.0),
        straight(240),
        arc(300, -34, 16, "Blanchimont"),
        straight(420, elevation_change_m=6.0),
        arc(34, 88, 17, "Bus Stop Chicane"),
        straight(40),
        arc(38, -96, 18, "Bus Stop Exit"),
        straight(60),
        arc(260, 25, 19, "Pit Straight Kink", elevation_change_m=8.0),
        straight(560, elevation_change_m=14.0),
    ),
)


# ==========================================================================
# Suzuka -- figure-of-eight, sustained direction changes
# ==========================================================================

SUZUKA = CircuitDefinition(
    id="suzuka",
    name="Suzuka International Racing Course",
    short_name="Suzuka",
    country="Japan",
    country_code="JP",
    locality="Suzuka, Mie Prefecture",
    published_length_m=5807.0,
    published_corner_count=18,
    race_laps=53,
    direction="CLOCKWISE",
    altitude_m=45.0,
    downforce_level=0.72,
    overtaking_difficulty=0.62,
    pit_lane_loss_s=21.6,
    pit_lane_length_m=420.0,
    safety_car_probability=0.38,
    lap_record_s=90.983,
    lap_record_holder="Lewis Hamilton",
    lap_record_year=2019,
    sector_fractions=(0.335, 0.690),
    drs_zones=(
        ("Main Straight", 0.930, 0.998),
        ("Back Straight", 0.640, 0.720),
    ),
    pit_entry_fraction=0.915,
    pit_exit_fraction=0.058,
    notes=(
        "The only figure-of-eight layout on the calendar: the back section "
        "crosses over the pit straight, so the spine's arcs sum to zero net "
        "rotation rather than a full turn. The first-sector esses put "
        "continuous alternating lateral load into the tyre, which the severity "
        "index picks up as high tyre energy despite modest peak speeds."
    ),
    spine=(
        arc(95, -78, 1, "Turn 1", elevation_change_m=4.0),
        straight(90, elevation_change_m=3.0),
        arc(130, -52, 2, "Turn 2", elevation_change_m=2.0),
        straight(150, elevation_change_m=4.0),
        arc(76, 46, 3, "S Curve 1", elevation_change_m=3.0),
        straight(40),
        arc(70, -48, 4, "S Curve 2", elevation_change_m=3.0),
        straight(40),
        arc(74, 50, 5, "S Curve 3", elevation_change_m=2.0),
        straight(40),
        arc(68, -46, 6, "S Curve 4", elevation_change_m=2.0),
        straight(60),
        arc(112, 44, 7, "Dunlop Curve", elevation_change_m=-2.0),
        straight(210, elevation_change_m=-6.0),
        arc(62, -68, 8, "Degner 1", elevation_change_m=-4.0),
        straight(90),
        arc(48, -92, 9, "Degner 2", elevation_change_m=-3.0),
        straight(300, elevation_change_m=-6.0),
        arc(26, 165, 10, "Hairpin"),
        straight(340, elevation_change_m=4.0),
        arc(210, 42, 11, "Turn 12", elevation_change_m=3.0),
        straight(120),
        arc(165, 52, 12, "Spoon Entry", elevation_change_m=2.0),
        straight(60),
        arc(72, 88, 13, "Spoon Exit"),
        straight(1120, elevation_change_m=-4.0),  # back straight / crossover
        arc(480, -30, 14, "130R Entry"),
        arc(285, -48, 15, "130R"),
        straight(280, elevation_change_m=2.0),
        arc(34, -88, 16, "Casio Triangle"),
        straight(45),
        arc(40, 96, 17, "Casio Exit"),
        straight(140),
        arc(260, -33, 18, "Final Corner", elevation_change_m=2.0),
        straight(520, elevation_change_m=-2.0),
    ),
)


# ==========================================================================
# Monaco -- maximum downforce, minimum speed, near-zero overtaking
# ==========================================================================

MONACO = CircuitDefinition(
    id="monaco",
    name="Circuit de Monaco",
    short_name="Monaco",
    country="Monaco",
    country_code="MC",
    locality="Monte Carlo",
    published_length_m=3337.0,
    published_corner_count=19,
    race_laps=78,
    direction="CLOCKWISE",
    altitude_m=17.0,
    downforce_level=1.00,
    overtaking_difficulty=0.96,
    pit_lane_loss_s=17.2,
    pit_lane_length_m=310.0,
    safety_car_probability=0.62,
    lap_record_s=72.909,
    lap_record_holder="Lewis Hamilton",
    lap_record_year=2021,
    sector_fractions=(0.320, 0.665),
    drs_zones=(("Start/Finish Straight", 0.915, 0.995),),
    pit_entry_fraction=0.880,
    pit_exit_fraction=0.045,
    notes=(
        "Maximum-downforce trim and by far the lowest average speed. Track "
        "position dominates: the overtaking difficulty index is set near 1.0, "
        "so the race model will almost never resolve a pass on pace alone. "
        "Historically the highest safety-car rate on the calendar, which the "
        "strategy engine reflects in its baseline assumption."
    ),
    spine=(
        arc(48, -55, 1, "Sainte Devote", elevation_change_m=2.0),
        straight(310, elevation_change_m=22.0),  # Beau Rivage climb
        arc(140, 75, 2, "Beau Rivage", elevation_change_m=12.0),
        straight(80, elevation_change_m=6.0),
        arc(52, 105, 3, "Massenet", elevation_change_m=2.0),
        straight(60),
        arc(58, -55, 4, "Casino Square", elevation_change_m=-2.0),
        straight(90, elevation_change_m=-6.0),
        arc(38, -50, 5, "Mirabeau Haute", elevation_change_m=-8.0),
        straight(70, elevation_change_m=-8.0),
        arc(18, -175, 6, "Grand Hotel Hairpin", elevation_change_m=-6.0),
        straight(80, elevation_change_m=-8.0),
        arc(42, -45, 7, "Mirabeau Bas", elevation_change_m=-6.0),
        straight(60, elevation_change_m=-4.0),
        arc(46, -70, 8, "Portier", elevation_change_m=-2.0),
        straight(120),
        arc(300, -20, 9, "Tunnel Entry"),
        straight(340),  # Tunnel
        arc(420, 25, 10, "Tunnel Exit"),
        straight(180),
        arc(30, 90, 11, "Nouvelle Chicane"),
        straight(45),
        arc(34, -70, 12, "Chicane Exit"),
        straight(160),
        arc(120, 75, 13, "Tabac"),
        straight(90),
        arc(56, 75, 14, "Swimming Pool Entry"),
        straight(35),
        arc(52, -55, 15, "Swimming Pool"),
        straight(70),
        arc(44, -60, 16, "Swimming Pool Exit"),
        straight(40),
        arc(48, 80, 17, "La Rascasse Entry"),
        straight(50),
        arc(20, -170, 18, "La Rascasse"),
        straight(60),
        arc(36, -60, 19, "Anthony Noghes"),
        straight(300, elevation_change_m=4.0),
    ),
)


ALL_CIRCUITS: tuple[CircuitDefinition, ...] = (
    SILVERSTONE,
    MONZA,
    SPA,
    SUZUKA,
    MONACO,
)

CIRCUITS_BY_ID: dict[str, CircuitDefinition] = {c.id: c for c in ALL_CIRCUITS}
