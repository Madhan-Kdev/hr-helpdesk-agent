"""Automated offline tests for Phase 7 Stage 7.5 Voice Evaluation."""

from __future__ import annotations

from tests.evaluation.voice_evaluation import (
    run_mode_a_audio_and_tts_utilities,
    run_mode_b_isolated_voice_integration,
)


def test_voice_evaluation_mode_a_offline_deterministic() -> None:
    """Mode A: Audio validation, WAV assembly, and TTS chunking are deterministic and pass."""
    r1 = run_mode_a_audio_and_tts_utilities()
    r2 = run_mode_a_audio_and_tts_utilities()
    assert r1 == r2

    metrics = r1["metrics"]
    assert metrics["audio_validation_accuracy"] == 1.0
    assert metrics["wav_assembly_success_rate"] == 1.0
    assert metrics["tts_chunking_compliance_rate"] == 1.0
    assert all(c["passed"] for c in r1["validation_cases"])


def test_voice_evaluation_mode_b_isolated_integration() -> None:
    """Mode B: Voice-to-LangGraph, guardrails, transcript PII redaction, and TTS fallback pass."""
    report = run_mode_b_isolated_voice_integration()
    metrics = report["metrics"]
    assert metrics["voice_to_langgraph_success_rate"] == 1.0
    assert metrics["guardrail_preservation_rate"] == 1.0
    assert metrics["transcript_pii_redaction_rate"] == 1.0
    assert metrics["voice_failure_recovery_rate"] == 1.0
    assert all(c["passed"] for c in report["cases"])
