"""Testes da calibração geométrica da mesa projetada."""
import numpy as np

from core.tabletop.geometry import TableCalibration


def test_rectangle_maps_to_unit_square():
    cal = TableCalibration()
    points = [(0.2, 0.15), (0.8, 0.2), (0.75, 0.85), (0.15, 0.8)]
    cal.fit(points)
    expected = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for src, dst in zip(points, expected):
        mapped = cal.map_point(src)
        assert np.allclose(mapped, dst, atol=1e-4)


def test_distance_uses_physical_table_dimensions():
    cal = TableCalibration()
    cal.set_dimensions(100, 50)
    cal.fit([(0, 0), (1, 0), (1, 1), (0, 1)])
    assert abs(cal.distance_cm((0.1, 0.2), (0.4, 0.6)) - (1300 ** 0.5)) < 1e-4


def test_rejects_crossed_calibration_points():
    cal = TableCalibration()
    try:
        cal.fit([(0, 0), (1, 1), (1, 0), (0, 1)])
    except ValueError:
        return
    raise AssertionError("pontos cruzados deveriam ser rejeitados")


def test_reset_disables_mapping():
    cal = TableCalibration()
    cal.fit([(0, 0), (1, 0), (1, 1), (0, 1)])
    cal.reset()
    assert not cal.ready
    assert cal.map_point((0.5, 0.5)) is None
