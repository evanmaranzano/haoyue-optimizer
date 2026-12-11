from __future__ import annotations

from haoyue_optimizer.core.models import Optimization
from haoyue_optimizer.optimizations import debloat
from haoyue_optimizer.optimizations import defender
from haoyue_optimizer.optimizations import disk
from haoyue_optimizer.optimizations import gaming
from haoyue_optimizer.optimizations import network
from haoyue_optimizer.optimizations import privacy
from haoyue_optimizer.optimizations import scheduled_tasks
from haoyue_optimizer.optimizations import services
from haoyue_optimizer.optimizations import system


def get_optimizations() -> list[Optimization]:
    items: list[Optimization] = []
    items.extend(defender.get_optimizations())
    items.extend(privacy.get_optimizations())
    items.extend(system.get_optimizations())
    items.extend(gaming.get_optimizations())
    items.extend(disk.get_optimizations())
    items.extend(network.get_optimizations())
    items.extend(services.get_optimizations())
    items.extend(scheduled_tasks.get_optimizations())
    items.extend(debloat.get_optimizations())
    return items
