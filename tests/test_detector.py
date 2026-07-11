# Tests for failure classification logic (Step 9).
# Each case mirrors the exact error log shape backend/simulator/pipeline_simulator.py
# generates for that failure type, so the classifier is tested against
# realistic input rather than hand-wavy strings.
from core.detector import classify_failure_type
from db.models import FailureType


def test_classifies_timeout():
    error = (
        "ERROR: Pipeline 'Daily Settlement Report' execution exceeded maximum timeout of 3600s. "
        "Job killed by scheduler during task 'extract_and_transform'. Last checkpoint: 48% complete."
    )
    assert classify_failure_type(error) == FailureType.timeout


def test_classifies_schema_mismatch():
    error = (
        "ValidationError: Column 'customer_id' expected type INTEGER but received STRING. "
        "Schema drift detected in source table for pipeline 'Customer ETL'. "
        "Upstream schema version does not match registered contract."
    )
    assert classify_failure_type(error) == FailureType.schema_mismatch


def test_classifies_row_count_drop():
    error = (
        "WARNING: Row count anomaly detected in pipeline 'Customer ETL'. "
        "Expected ~82,829 rows (7-day rolling average), received 8,855 rows (89.3% drop). "
        "Possible upstream data loss."
    )
    assert classify_failure_type(error) == FailureType.row_count_drop


def test_classifies_null_spike():
    error = (
        "DataQualityError: NULL value spike detected in pipeline 'Risk Score Pipeline'. "
        "40.5% NULL rate in key column exceeds threshold of 5%. "
        "Upstream source may be missing required fields."
    )
    assert classify_failure_type(error) == FailureType.null_spike


def test_classifies_dependency_failure():
    error = (
        "DependencyError: Pipeline 'Fraud Detection Feed' cannot proceed — an upstream dependency "
        "has not completed successfully in the last 4 hours. Scheduler sensor timed out waiting "
        "for upstream completion signal."
    )
    assert classify_failure_type(error) == FailureType.dependency_failure


def test_dependency_failure_takes_priority_over_timeout_keyword():
    # The dependency-failure message above also contains "timed out"; dependency
    # must win since it's checked first (see classify_failure_type's docstring).
    error = "DependencyError: upstream dependency timed out waiting for signal."
    assert classify_failure_type(error) == FailureType.dependency_failure


def test_classifies_unknown_for_unrecognized_error():
    error = "Segmentation fault (core dumped)"
    assert classify_failure_type(error) == FailureType.unknown


def test_classifies_unknown_for_missing_error_message():
    assert classify_failure_type(None) == FailureType.unknown
