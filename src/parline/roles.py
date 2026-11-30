"""Canonical 5-role ordering."""

ROLE_ORDER: tuple[str, ...] = ("top", "jng", "mid", "bot", "sup")
ROLE_INDEX: dict[str, int] = {r: i for i, r in enumerate(ROLE_ORDER)}
