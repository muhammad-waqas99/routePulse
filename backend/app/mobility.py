from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush

from types import MappingProxyType
from typing import Iterator, Mapping

from app.schemas.network import Network, Route
from app.schemas.scenario import Scenario
from app.simulation.travel_time import segment_duration_min


@dataclass(frozen=True, order=True)
class Movement:
    minutes: int
    distance: float


MovementMatrix = Mapping[tuple[str, str], Movement]


def links(route: Route) -> Iterator[tuple[str, str]]:
    return zip(route.stop_ids, route.stop_ids[1:])


def movement_matrix(network: Network, scenario: Scenario) -> MovementMatrix:
    closed = {frozenset(pair) for pair in scenario.closed_links}
    edges = []
    for route in network.routes:
        for index, (origin, destination) in enumerate(links(route)):
            if frozenset((origin, destination)) in closed:
                continue
            minutes = segment_duration_min(route, index, scenario)
            distance = route.segment_distance_km[index]
            edges.append((origin, destination, minutes, distance))
    return _shortest_paths(tuple(network.stops_by_id), tuple(edges))


@lru_cache(maxsize=16)
def _shortest_paths(
    stops: tuple[str, ...], edges: tuple[tuple[str, str, int, float], ...],
) -> MovementMatrix:
    graph = {stop: [] for stop in stops}
    for origin, destination, minutes, distance in edges:
        graph[origin].append((destination, minutes, distance))
        graph[destination].append((origin, minutes, distance))

    matrix = {}
    for source in graph:
        pending = [(0, 0.0, source)]
        while pending:
            minutes, distance, stop = heappop(pending)
            if (source, stop) in matrix:
                continue
            matrix[source, stop] = Movement(minutes, distance)
            for target, duration, length in graph[stop]:
                if (source, target) not in matrix:
                    heappush(pending, (minutes + duration, distance + length, target))
    return MappingProxyType(matrix)


def apply_closures(network: Network, scenario: Scenario) -> Network:
    if not scenario.closed_links:
        return network
    closed = {frozenset(pair) for pair in scenario.closed_links}
    matrix = movement_matrix(network, scenario)
    routes = []
    for route in network.routes:
        times = list(route.segment_travel_min)
        distances = list(route.segment_distance_km)
        for index, pair in enumerate(links(route)):
            if frozenset(pair) not in closed:
                continue
            detour = matrix.get(pair)
            if detour is None:
                raise ValueError(f"No detour for closed link {pair}")
            times[index] = detour.minutes / scenario.travel_time_multipliers.get(route.route_id, 1)
            distances[index] = detour.distance
        routes.append(route.model_copy(update={
            "segment_travel_min": times, "segment_distance_km": distances,
        }))
    return network.model_copy(update={"routes": routes})
