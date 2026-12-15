"""Профили допуска. Пороги — данные, а не константы внутри алгоритмов."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Profile:
    id: str
    title: str
    good_cents: float
    out_cents: float
    scoop_ms: float
    # None — вибрато не требуется. Число — ожидается на нотах длиннее этого порога.
    vibrato_expected_ms: float | None
    # None — коридор не задан (строгое сравнение с эталоном).
    vibrato_extent: tuple[float, float] | None
    noise_penalty: str
    flat_phrase_notice: bool
    vibrato_follows_reference: bool = False
    weights: tuple[float, float, float, float] = (0.45, 0.25, 0.15, 0.15)

    def to_public(self) -> dict:
        data = asdict(self)
        extent = data["vibrato_extent"]
        data["vibrato_extent"] = list(extent) if extent else None
        data["weights"] = list(self.weights)
        return data


PROFILES: dict[str, Profile] = {
    "classical": Profile(
        "classical",
        "Классика",
        good_cents=20,
        out_cents=45,
        scoop_ms=150,
        vibrato_expected_ms=400,
        vibrato_extent=(30, 80),
        noise_penalty="high",
        flat_phrase_notice=True,
    ),
    "pop": Profile(
        "pop",
        "Поп / эстрада",
        good_cents=25,
        out_cents=50,
        scoop_ms=120,
        vibrato_expected_ms=None,
        vibrato_extent=(15, 60),
        noise_penalty="low",
        flat_phrase_notice=True,
    ),
    "jazz": Profile(
        "jazz",
        "Джаз / блюз",
        good_cents=35,
        out_cents=70,
        scoop_ms=250,
        vibrato_expected_ms=None,
        vibrato_extent=(20, 90),
        noise_penalty="low",
        flat_phrase_notice=False,
    ),
    "rock": Profile(
        "rock",
        "Рок",
        good_cents=30,
        out_cents=55,
        scoop_ms=100,
        vibrato_expected_ms=None,
        vibrato_extent=(10, 50),
        noise_penalty="none",
        flat_phrase_notice=False,
    ),
    "strict": Profile(
        "strict",
        "Строго по эталону",
        good_cents=15,
        out_cents=35,
        scoop_ms=60,
        vibrato_expected_ms=None,
        vibrato_extent=None,
        noise_penalty="if_reference_clean",
        flat_phrase_notice=False,
        vibrato_follows_reference=True,
    ),
}


def get_profile(name: str) -> Profile:
    key = (name or "pop").strip().lower()
    if key not in PROFILES:
        known = ", ".join(PROFILES)
        raise KeyError(f"Неизвестный профиль «{name}». Доступны: {known}.")
    return PROFILES[key]
