import pytest
from pydantic import ValidationError

from agent.evidence.comparability import assess
from agent.evidence.models import AEQuery
from agent.evidence.parsers import parse_label_evidence, parse_trial_evidence
from eval.conflicts.dataset import (
    ConflictDataset,
    load_extraction,
    load_samples,
    sample_class,
)
from mcp_servers.lit.models import LabelSectionResult, TrialAdverseEventsResult


@pytest.mark.parametrize("sample", load_samples(), ids=lambda sample: sample.id)
def test_annotated_classification(sample):
    comparison = assess(sample.query, sample.records)
    actual = sample_class(comparison)
    print(f"{sample.id} → {actual}")
    assert actual == sample.label
    if sample.label == "false_conflict":
        (pair,) = comparison.pairs
        assert pair.intervals_overlap is False
        if sample.id == "codebreak-200-severity-and-attribution":
            assert pair.reasons == ["severity", "attribution"]
        else:
            assert pair.reasons == ["dose", "trial", "phase", "severity", "attribution"]
    if sample.label == "missing":
        (gap,) = comparison.gaps
        assert gap.drug == "adagrasib"
        assert {item.evidence_id: item.reasons for item in gap.near_misses} == (
            {"ae-c78e5945a4": ["severity", "attribution"]}
            if sample.id == "missing-phase-3-adagrasib-aggregate"
            else {
                "ae-9e5b8983b2": ["phase", "severity", "attribution"],
                "ae-70a8e73c63": ["severity", "attribution"],
            }
        )


def test_dataset_rejects_duplicate_ids_and_wrong_class_counts():
    samples = load_samples()
    with pytest.raises(ValidationError, match="Duplicate conflict sample IDs"):
        ConflictDataset.model_validate([*samples[:-1], samples[0]])
    with pytest.raises(ValidationError, match="Expected two samples per class"):
        ConflictDataset.model_validate(samples[:-1])


async def test_recorded_samples_match_replay_and_annotations(replayed_tool_message):
    checked = set()
    for sample in load_samples():
        for record in sample.records:
            if record.evidence_id in checked or record.source_id.startswith(
                "SYNTHETIC:"
            ):
                continue
            query = AEQuery(
                drugs=[record.drug], terms=[] if record.term is None else [record.term]
            )
            if record.source_type == "trial":
                params = {"nct_id": record.source_id}
                if record.term is not None:
                    params["term"] = record.term
                message = await replayed_tool_message(
                    "get_trial_adverse_events", **params
                )
                result = TrialAdverseEventsResult.model_validate(
                    message.artifact["structured_content"]
                )
                actual = parse_trial_evidence(result, query)
            elif record.source_type == "label":
                message = await replayed_tool_message(
                    "get_label_section",
                    drug=record.drug,
                    fields=["adverse_reactions_table"],
                )
                label = LabelSectionResult.model_validate(
                    message.artifact["structured_content"]
                )
                actual, discarded = parse_label_evidence(label, query)
                assert discarded == []
            else:
                actual = load_extraction()
            assert record in actual
            checked.add(record.evidence_id)
