"""Pure First-Principles Mechanistic League of Legends Physics Engine.

Zero win/loss outcome ingestion. Zero per-champion or per-pair empirical lookup tables.
All evaluations flow strictly from champion stats, spell kits, item economy clocks,
spatial-temporal Lanchester combat simulation, and explicit macro kit rules.
"""

from parline.physics.engine import (
    PhysicsDraftResult,
    PurePhysicsEngine,
)

__all__ = ["PurePhysicsEngine", "PhysicsDraftResult"]
