import pytest

from app.models import Aggregation, Operator
from app.service import validate_rule_payload


def test_valid_single_latest_above():
    conds = validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 10, 'aggregation': 'latest'}]})
    assert len(conds) == 1
    assert conds[0].operator is Operator.Above
    assert conds[0].aggregation is Aggregation.Latest


def test_valid_two_conditions_and():
    conds = validate_rule_payload({'logic': 'AND', 'conditions': [
        {'metric': 'a', 'operator': 'above', 'threshold': 1},
        {'metric': 'b', 'operator': 'below', 'threshold': 2, 'aggregation': 'average', 'windowMinutes': 10},
    ]})
    assert len(conds) == 2
    assert conds[1].aggregation is Aggregation.Average
    assert conds[1].windowMinutes == 10


def test_or_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'logic': 'OR', 'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1}]})


def test_three_conditions_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [
            {'metric': 'a', 'operator': 'above', 'threshold': 1},
            {'metric': 'b', 'operator': 'above', 'threshold': 1},
            {'metric': 'c', 'operator': 'above', 'threshold': 1},
        ]})


def test_zero_conditions_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': []})


def test_average_window_below_5_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1, 'aggregation': 'average', 'windowMinutes': 4}]})


def test_average_window_above_60_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1, 'aggregation': 'average', 'windowMinutes': 61}]})


def test_average_window_boundaries_accepted():
    for w in (5, 60):
        conds = validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1, 'aggregation': 'average', 'windowMinutes': w}]})
        assert conds[0].windowMinutes == w


def test_invalid_operator_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'equal', 'threshold': 1}]})


def test_missing_threshold_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'above'}]})


def test_non_dict_payload_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload([])


def test_missing_metric_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [{'operator': 'above', 'threshold': 1}]})


def test_invalid_aggregation_rejected():
    with pytest.raises(ValueError):
        validate_rule_payload({'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1, 'aggregation': 'median'}]})
