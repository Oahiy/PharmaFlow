import pytest

from agent.evidence.comparability import assess
from agent.evidence.models import AEQuery, TrialTableCoverage
from agent.evidence.parsers import (
    parse_label_evidence,
    parse_trial_evidence,
    trial_table_coverage,
)
from eval.conflicts.dataset import load_extraction
from mcp_servers.lit.models import LabelSectionResult, TrialAdverseEventsResult
from rag.label_tables import parse_label_tables


@pytest.mark.parametrize("nct_id", ["NCT04303780", "NCT04685135"])
@pytest.mark.parametrize("terms", [[], ["diarrhea"]])
async def test_trial_rates_from_replay(replayed_tool_message, nct_id, terms):
    request = {"nct_id": nct_id}
    if terms:
        request["term"] = "Diarrhoea"
    message = await replayed_tool_message("get_trial_adverse_events", **request)
    result = TrialAdverseEventsResult.model_validate(
        message.artifact["structured_content"]
    )
    query = AEQuery(drugs=["sotorasib", "adagrasib"], terms=terms)
    expected = [
        record
        for record in load_extraction()
        if record.source_id == nct_id and record.term_key in query.term_keys
    ]
    assert parse_trial_evidence(result, query) == expected
    if nct_id == "NCT04303780":
        assert result.adverse_events.groups.results[0].dose == "75 mg/m2 Q3W"


async def test_trial_term_filter_normalizes_spelling_and_tracks_coverage(
    replayed_tool_message,
):
    message = await replayed_tool_message(
        "get_trial_adverse_events", nct_id="NCT04685135", term="Diarrhea"
    )
    result = TrialAdverseEventsResult.model_validate(
        message.artifact["structured_content"]
    )
    query = AEQuery(drugs=["adagrasib"], terms=["Diarrhoea", "Pneumonitis"])
    records = parse_trial_evidence(result, query)
    assert {(record.term, record.severity) for record in records} == {
        ("Diarrhoea", "serious"),
        ("Diarrhoea", "non_serious"),
    }
    coverage = list(trial_table_coverage(result, query))
    assert {(item.term, item.category) for item in coverage} == {
        ("diarrhea", "serious"),
        ("diarrhea", "other"),
    }
    assert all(item.returned_count == item.matched_count for item in coverage)


@pytest.mark.parametrize("spelling", ["Dyspnea", "Dyspnoea"])
async def test_dyspnea_from_recording_resolves_the_gap(spelling, replayed_tool_message):
    message = await replayed_tool_message(
        "get_trial_adverse_events", nct_id="NCT04685135", term=spelling
    )
    result = TrialAdverseEventsResult.model_validate(
        message.artifact["structured_content"]
    )
    query = AEQuery(drugs=["adagrasib"], terms=["dyspnea"])
    coverage = list(trial_table_coverage(result, query))
    assert {
        (entry.term, entry.category, entry.matched_count, entry.returned_count)
        for entry in coverage
    } == {
        ("dyspnea", "serious", 1, 1),
        ("dyspnea", "other", 1, 1),
    }
    records = parse_trial_evidence(result, query)
    assert {
        (record.term, record.severity, record.sample_size) for record in records
    } == {
        ("Dyspnoea", "serious", 298),
        ("Dyspnoea", "non_serious", 298),
    }
    previous_coverage = TrialTableCoverage.model_validate(
        {
            "nct_id": "NCT04685135",
            "term": "dyspnoea",
            "category": "serious",
            "drugs": ["adagrasib"],
            "returned_count": 50,
            "matched_count": 171,
        }
    )
    comparison = assess(
        query, records, trial_table_coverage=[previous_coverage, *coverage]
    )
    assert comparison.gaps == []
    assert comparison.incomplete_trial_tables == []


async def test_completed_empty_trial_lookup_leaves_a_real_evidence_gap(
    replayed_tool_message,
):
    tool = "get_trial_adverse_events"
    nct_id = "NCT04685135"
    term = "Hypothetical unreported term"
    query = AEQuery(drugs=["adagrasib"], terms=[term], severity="serious")
    broad = await replayed_tool_message(tool, nct_id=nct_id)
    focused = await replayed_tool_message(
        tool, nct_id=nct_id, term=term, category="serious"
    )
    coverage = [
        item
        for message in (broad, focused)
        for item in trial_table_coverage(
            TrialAdverseEventsResult.model_validate(
                message.artifact["structured_content"]
            ),
            query,
        )
    ]
    assert [(item.returned_count, item.matched_count) for item in coverage] == [
        (50, 171),
        (0, 0),
    ]
    assert assess(query, [], trial_table_coverage=coverage[:1]).gaps == []
    comparison = assess(query, [], trial_table_coverage=coverage)
    assert comparison.incomplete_trial_tables == []
    assert [(gap.drug, gap.term_key) for gap in comparison.gaps] == [
        ("adagrasib", term.casefold())
    ]


@pytest.mark.parametrize("drug", ["sotorasib", "adagrasib"])
async def test_openfda_rates_from_replay(replayed_tool_message, drug):
    message = await replayed_tool_message(
        "get_label_section", drug=drug, fields=["adverse_reactions_table"]
    )
    result = LabelSectionResult.model_validate(message.artifact["structured_content"])
    query = AEQuery(
        drugs=[drug],
        terms=["diarrhoea", "pneumonia", "hepatotoxicity", "ALT increased"],
    )
    records, discarded = parse_label_evidence(result, query)
    expected = [
        record
        for record in load_extraction()
        if record.source_type == "label" and record.drug == drug
    ]
    assert sorted(records, key=lambda record: record.evidence_id) == sorted(
        expected, key=lambda record: record.evidence_id
    )
    assert discarded == []
    assert parse_label_evidence(result, AEQuery(drugs=[drug], terms=[])) == ([], [])


async def test_unrecognized_label_header_preserves_caption_and_row(
    replayed_tool_message,
):
    message = await replayed_tool_message(
        "get_label_section", drug="adagrasib", fields=["adverse_reactions_table"]
    )
    payload = message.artifact["structured_content"]
    excerpt = payload["results"][0]["sections"]["results"][0]["content"]["results"][0]
    excerpt["text"] = (
        "<table><caption>Example table</caption><thead>"
        "<tr><th>Reaction</th><th>Unrecognized arm</th></tr></thead>"
        "<tr><td>Diarrhea</td><td>5</td></tr></table>"
    )
    result = LabelSectionResult.model_validate(payload)
    records, (discarded,) = parse_label_evidence(
        result, AEQuery(drugs=["adagrasib"], terms=["diarrhea"])
    )
    assert records == []
    assert discarded.reason == "label_table_unparsed"
    assert (
        discarded.detail == "Example table\nReaction | Unrecognized arm\nDiarrhea | 5"
    )


async def test_label_bad_data_row_is_discarded_without_losing_other_rows(
    replayed_tool_message,
):
    message = await replayed_tool_message(
        "get_label_section", drug="sotorasib", fields=["adverse_reactions_table"]
    )
    payload = message.artifact["structured_content"]
    content = payload["results"][0]["sections"]["results"][0]["content"]
    excerpt = content["results"][0]
    content.update(results=[excerpt], returned_count=1, total_count=1)
    excerpt["text"] = (
        "<table><caption>CodeBreaK 100 NSCLC</caption><thead>"
        "<tr><th rowspan='2'>Adverse Reaction</th><th colspan='2'>LUMAKRAS N = 204</th></tr>"
        "<tr><th>All Grades</th><th>Grades 3 to 4</th></tr></thead>"
        "<tr><td>Diarrhea</td><td>42</td><td>5</td></tr>"
        "<tr><td>Pneumonia</td><td>12</td><td>unknown</td></tr>"
        "<tr><td>Hepatotoxicity</td><td>25</td></tr></table>"
    )
    records, discarded = parse_label_evidence(
        LabelSectionResult.model_validate(payload),
        AEQuery(drugs=["sotorasib"], terms=["diarrhea", "pneumonia", "hepatotoxicity"]),
    )
    assert [(record.term, record.percent) for record in records] == [
        ("Diarrhea", 42),
        ("Diarrhea", 5),
    ]
    assert [(item.reason, item.detail) for item in discarded] == [
        ("label_table_unparsed", "CodeBreaK 100 NSCLC\nPneumonia | 12 | unknown"),
        ("label_table_unparsed", "CodeBreaK 100 NSCLC\nHepatotoxicity | 25"),
    ]


def test_label_grid_expands_spans_and_leaves_flattened_text_intact():
    (table,) = parse_label_tables(
        "<table><caption>Adverse Reactions<footnote>Source note.</footnote></caption>"
        "<thead><tr><th rowspan='2'>Reaction</th><th colspan='2'>Drug N = 20</th></tr>"
        "<tr><th>All Grades</th><th>Grades 3 to 4</th></tr></thead>"
        "<tr><td colspan='3'>Gastrointestinal</td></tr>"
        "<tr><td>Diarrhea<footnote>Grouped term.</footnote></td>"
        "<td>10</td><td>5</td></tr></table>"
    )
    assert table.caption == "Adverse Reactions Source note."
    assert table.headers == ("Reaction | Drug N = 20", "All Grades | Grades 3 to 4")
    assert table.rows == ("Gastrointestinal", "Diarrhea Grouped term. | 10 | 5")
    assert table.grid == (
        ("Reaction", "Drug N = 20", "Drug N = 20"),
        ("Reaction", "All Grades", "Grades 3 to 4"),
        ("Gastrointestinal", "Gastrointestinal", "Gastrointestinal"),
        ("Diarrhea", "10", "5"),
    )
