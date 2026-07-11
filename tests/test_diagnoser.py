# Tests for prompt construction and response parsing (Step 9).
# These exercise build_diagnosis_prompt and parse_diagnosis_response directly -
# both are pure functions (see their docstrings in diagnoser.py), so no
# database or Anthropic API call is involved. parse_diagnosis_response is fed
# hand-written strings standing in for what Claude's API would return.
import json
from datetime import datetime, timezone

import pytest

from core.diagnoser import build_diagnosis_prompt, parse_diagnosis_response
from db.models import PipelineRun, RunStatus


def _make_run(*, status, row_count=None, execution_time_seconds=None, error_message=None):
    return PipelineRun(
        pipeline_id="11111111-1111-1111-1111-111111111111",
        status=status,
        started_at=datetime(2026, 7, 6, 12, 0, tzinfo=timezone.utc),
        row_count=row_count,
        execution_time_seconds=execution_time_seconds,
        error_message=error_message,
    )


def test_build_diagnosis_prompt_includes_all_context():
    recent_runs = [
        _make_run(status=RunStatus.success, row_count=88_193, execution_time_seconds=22.99),
        _make_run(
            status=RunStatus.failed,
            row_count=7_958,
            execution_time_seconds=6.43,
            error_message="Row count anomaly detected",
        ),
    ]

    prompt = build_diagnosis_prompt(
        pipeline_name="Customer ETL",
        failure_type="row_count_drop",
        raw_error_log="WARNING: Row count anomaly detected in pipeline 'Customer ETL'.",
        recent_runs=recent_runs,
        row_count=7_958,
    )

    assert "Pipeline: Customer ETL" in prompt
    assert "Failure type: row_count_drop" in prompt
    assert "7,958 rows" in prompt
    assert "WARNING: Row count anomaly detected" in prompt
    assert "success" in prompt
    assert "23.0s" in prompt  # 22.99 rendered to one decimal place
    assert "error: Row count anomaly detected" in prompt


def test_build_diagnosis_prompt_with_no_recent_runs():
    prompt = build_diagnosis_prompt(
        pipeline_name="Customer ETL",
        failure_type="timeout",
        raw_error_log="ERROR: timed out",
        recent_runs=[],
        row_count=None,
    )
    assert "No prior run history available for this pipeline." in prompt
    assert "unknown (run failed before completion)" in prompt


def test_parse_diagnosis_response_valid_json():
    response_text = json.dumps(
        {
            "diagnosis": "Upstream source dropped rows before ingestion.",
            "recommendations": [
                {"rank": 1, "action": "Check upstream export job logs.", "reasoning": "Most common cause."},
                {"rank": 2, "action": "Compare row counts at each hop.", "reasoning": "Narrows down the hop."},
                {"rank": 3, "action": "Re-run with verbose logging.", "reasoning": "Confirms the hypothesis."},
            ],
        }
    )

    result = parse_diagnosis_response(response_text)

    assert result.diagnosis == "Upstream source dropped rows before ingestion."
    assert len(result.recommendations) == 3
    assert result.recommendations[0].rank == 1
    assert result.recommendations[0].action == "Check upstream export job logs."


def test_parse_diagnosis_response_strips_markdown_code_fences():
    # Claude is instructed not to use code fences but sometimes does anyway;
    # parse_diagnosis_response should defensively handle it.
    raw_json = json.dumps({"diagnosis": "Schema drift.", "recommendations": []})
    response_text = f"```json\n{raw_json}\n```"

    result = parse_diagnosis_response(response_text)

    assert result.diagnosis == "Schema drift."
    assert result.recommendations == []


def test_parse_diagnosis_response_invalid_json_raises():
    with pytest.raises(json.JSONDecodeError):
        parse_diagnosis_response("this is not json")
