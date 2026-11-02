"""Regression boundaries preserve execution evidence for noncomputable inputs."""
import math

import pytest

from app import lesson_pipeline as pipeline


@pytest.mark.parametrize("x", [[0, 1e-200, 2e-200], [0, 5e-324, 1e-323]])
def test_underflowed_x_variance_is_rejected_before_execution(x):
    params = {"x": x, "y": [1, 2, 3]}
    assert len(set(x)) == 3
    assert pipeline.validate_interaction_params("regression-lab-v1", params) == [
        "regression x variance is too small to compute; rescale x values"
    ]
    with pytest.raises(ValueError, match="variance is too small"):
        pipeline.regression(params)


@pytest.mark.parametrize("x,expected_slope", [
    ([1, 2, 3], 1),
    ([0, 1e-13, 2e-13], 1e13),
    ([0, 1e-160, 2e-160], 1e160),
])
def test_normal_and_small_computable_variances_remain_supported(x, expected_slope):
    params = {"x": x, "y": [1, 2, 3]}
    assert pipeline.validate_interaction_params("regression-lab-v1", params) == []
    result = pipeline.regression(params)
    assert result["sxx"] > 0
    assert result["slope"] == pytest.approx(expected_slope, rel=2e-5)
    assert result["fitted"] == pytest.approx([1, 2, 3], rel=2e-5)
    assert all(math.isfinite(result[key]) for key in ("slope", "intercept", "sse", "r2"))
    assert all(check["passed"] for check in pipeline._output_checks("regression-lab-v1", params, result))


@pytest.mark.parametrize("underflow_in_case", [False, True])
def test_underflow_is_recorded_as_failed_execution_evidence(underflow_in_case):
    regular = {"x": [0, 1, 2], "y": [1, 2, 3]}
    underflowed = {"x": [0, 1e-200, 2e-200], "y": [1, 2, 3]}
    resource = {"blueprint_item_id": "regression_1", "template_id": "regression-lab-v1",
                "params": regular if underflow_in_case else underflowed}
    plan = {"items": [{"item_id": "regression_1", "test_cases": [{
        "name": "Tiny distinct coordinates",
        "parameter_changes_json": '{"x":[0,1e-200,2e-200]}',
        "expected_behavior": "Explain coordinates too small for this floating-point calculation.",
    }]}]}
    report = pipeline.execute_resources([resource], plan)
    assert report["passed"] is False
    item = report["items"][0]
    assert item["status"] == "failed"
    evidence = item["design_cases"][0] if underflow_in_case else item
    assert evidence["output"] is None
    assert any("variance is too small" in error for error in evidence["errors"])
    if underflow_in_case:
        assert evidence["status"] == "invalid_parameters"
