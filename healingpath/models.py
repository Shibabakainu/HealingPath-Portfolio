"""Data models used by the deterministic recommendation engine."""

from dataclasses import dataclass


def _validate_range(name: str, value: float, minimum: float, maximum: float) -> None:
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")


def _validate_integer(name: str, value: int, minimum: int, maximum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer.")
    _validate_range(name, value, minimum, maximum)


@dataclass(frozen=True)
class CurrentState:
    """Questionnaire answers that describe the user's current condition.

    ``social_need`` expresses interaction preference: -5 means strongly
    prefers being alone, 0 is neutral, and +5 means strongly prefers social
    interaction.
    """

    stress_level: int
    cognitive_fatigue: int
    social_need: int

    def __post_init__(self) -> None:
        _validate_integer("stress_level", self.stress_level, 0, 10)
        _validate_integer("cognitive_fatigue", self.cognitive_fatigue, 0, 10)
        _validate_integer("social_need", self.social_need, -5, 5)


@dataclass(frozen=True)
class Preferences:
    """Longer-term environmental preferences supplied by the user profile."""

    green_pref: float
    water_pref: float
    open_pref: float

    def __post_init__(self) -> None:
        _validate_range("green_pref", self.green_pref, 0, 1)
        _validate_range("water_pref", self.water_pref, 0, 1)
        _validate_range("open_pref", self.open_pref, 0, 1)


@dataclass(frozen=True)
class Spot:
    """A nature spot and the attributes used to evaluate it."""

    spot_id: str
    spot_name: str
    greenery: float
    water: float
    tree_density: float
    quietness: float
    openness: float
    distance_min: float
    difficulty: int

    def __post_init__(self) -> None:
        if not self.spot_id:
            raise ValueError("spot_id must not be empty.")
        if not self.spot_name:
            raise ValueError("spot_name must not be empty.")
        for name in ("greenery", "water", "tree_density", "quietness", "openness"):
            _validate_range(name, getattr(self, name), 0, 1)
        if self.distance_min < 0:
            raise ValueError("distance_min must be zero or greater.")
        _validate_integer("difficulty", self.difficulty, 1, 10)

    @property
    def vector(self) -> tuple[float, float, float, float, float]:
        """Return the five-dimensional environmental attribute vector."""
        return (
            self.greenery,
            self.water,
            self.tree_density,
            self.quietness,
            self.openness,
        )
