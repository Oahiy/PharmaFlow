import sys

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import ValidationError

from agent.config import AgentSettings, GraphSettings, LLMSettings
from agent.evidence.comparability import assess
from agent.evidence.extraction import extract_batch
from agent.evidence.models import AEQuery
from agent.llm import create_extraction_llm
from mcp_servers.lit.models import TextExcerpt
from scripts import check_ae_extraction


def result_message(name, payload, *, status="success"):
    return ToolMessage(
        content="工具结果",
        name=name,
        tool_call_id=name,
        status=status,
        artifact={"structured_content": payload},
    )


def article_message(pmid, title, abstract):
    return result_message(
        "search_pubmed",
        {
            "request": {"query": "adverse events", "max_results": 5},
            "total_count": 1,
            "returned_count": 1,
            "results": [
                {
                    "pmid": pmid,
                    "title": title,
                    "record_type": "journal_article",
                    "abstract": TextExcerpt.from_text(abstract).model_dump(),
                }
            ],
        },
    )


@pytest.mark.parametrize(
    ("pmid", "terms", "severities"),
    [
        ("36764316", [], ["grade_3_or_higher", "serious"]),
        ("36764316", ["diarrhea"], ["grade_3_or_higher"]),
        ("40783289", [], ["grade_3_or_higher"]),
    ],
)
async def test_pubmed_extraction_matches_manual_annotations(
    pmid,
    terms,
    severities,
    task8_model,
    extraction_reply,
    corpus_matches,
    annotated_pubmed_record,
):
    entries = [
        annotated_pubmed_record(pmid, None if not terms else terms[0], severity)
        for severity in severities
    ]
    expected, raw = zip(*entries, strict=True)
    model = task8_model(replies={"AEExtractor": [extraction_reply(*raw)]})
    message = result_message("search_evidence", corpus_matches(pmid))
    batch = await extract_batch(
        [message], None, AEQuery(drugs=[expected[0].drug], terms=terms), model, {}
    )
    assert batch.records == list(expected)
    assert batch.discarded == []
    assert batch.through == 1 and len(batch.documents) == 1
    ((messages, bound),) = model.received["AEExtractor"]
    system = messages[0].text
    assert bound == ("AEExtraction",)
    assert system.index("| METHODS") < system.index("| FINDINGS")
    assert '<data kind="ae_query">' in system
    assert '<data kind="document">' in system


async def test_extraction_records_reasons_and_filters_nonquery_items(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    raw | {"quotes": ["This sentence was invented."]},
                    raw | {"quotes": [raw["quotes"][0], raw["quotes"][1].lower()]},
                    raw | {"affected": 5},
                    raw | {"trial": "CodeBreaK 900"},
                    raw | {"dose": "999 mg once daily"},
                    raw | {"percent": 40},
                    raw | {"drug": "Docetaxel", "quotes": ["Irrelevant drug."]},
                    raw | {"term": "Diarrhoea", "quotes": ["Irrelevant term."]},
                    raw,
                )
            ]
        }
    )
    batch = await extract_batch(
        [result_message("search_evidence", corpus_matches("36764316"))],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    assert batch.records == [expected]
    assert [item.reason for item in batch.discarded] == [
        "quote_not_found",
        "quote_not_found",
        "number_not_in_quote",
        "trial_not_found",
        "dose_not_found",
        "invalid_record",
    ]
    assert all(item.source_id == "PMID:36764316" for item in batch.discarded)
    assert batch.discarded[0].detail == "This sentence was invented."
    assert "affected=5" in batch.discarded[2].detail
    assert "percent 40 differs" in batch.discarded[-1].detail


async def test_unverified_arm_rejects_only_its_candidate(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    raw | {"arm": None}, raw | {"arm": "invented arm"}, raw
                )
            ]
        }
    )
    batch = await extract_batch(
        [result_message("search_evidence", corpus_matches("36764316"))],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    assert batch.records == [expected]
    assert [item.reason for item in batch.discarded] == [
        "invalid_record",
        "invalid_record",
    ]
    assert "无法在文档中核实组名 None" in batch.discarded[0].detail
    assert "invented arm" in batch.discarded[1].detail


async def test_scope_must_match_the_extracted_rate_in_a_shared_quote(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    raw | {"severity": "serious"},
                    raw | {"attribution": "all_cause"},
                    raw,
                )
            ]
        }
    )
    batch = await extract_batch(
        [result_message("search_evidence", corpus_matches("36764316"))],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    assert batch.records == [expected]
    assert [item.reason for item in batch.discarded] == ["scope_not_verified"] * 2


async def test_verified_quote_order_and_full_arm_come_from_the_source(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    raw | {"arm": "sotorasib", "quotes": list(reversed(raw["quotes"]))}
                )
            ]
        }
    )
    batch = await extract_batch(
        [result_message("search_evidence", corpus_matches("36764316"))],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    assert batch.records == [expected]
    assert batch.discarded == []


async def test_primary_report_identifies_trial_when_retrieval_lacks_methods(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    payload = corpus_matches("36764316")
    findings = [
        chunk
        for chunk in payload["results"]
        if chunk["citation_id"] == "pubmed:36764316:2"
    ]
    payload["results"] = findings
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    raw | {"trial": None, "dose": None, "indication": None}
                )
            ]
        }
    )
    batch = await extract_batch(
        [result_message("search_evidence", payload)],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    assert batch.records == [expected.model_copy(update={"dose": None})]
    assert batch.discarded == []


async def test_new_methods_chunk_completes_a_previously_extracted_paper(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    payload = corpus_matches("36764316")

    def chunk_message(index):
        results = [
            item
            for item in payload["results"]
            if item["citation_id"] == f"pubmed:36764316:{index}"
        ]
        return result_message("search_evidence", payload | {"results": results})

    findings = chunk_message(2)
    methods = chunk_message(1)
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(raw | {"trial": None, "dose": None}),
                extraction_reply(raw),
            ]
        }
    )
    query = AEQuery(drugs=["sotorasib"], terms=[])
    original = await extract_batch([findings], None, query, model, {})
    assert original.records == [expected.model_copy(update={"dose": None})]
    updated = await extract_batch([findings, methods], original, query, model, {})
    assert updated.records == [expected]
    assert updated.discarded == []
    assert len(updated.documents) == 2
    system = model.received["AEExtractor"][1][0][0].text
    assert system.index("| METHODS") < system.index("| FINDINGS")
    repeated = await extract_batch(
        [findings, methods, methods], updated, query, model, {}
    )
    assert repeated.documents == updated.documents
    assert repeated.through == 3
    assert len(model.received["AEExtractor"]) == 2


@pytest.mark.parametrize(
    ("quote", "claimed_scope", "verified"),
    [
        (
            "Serious all-cause adverse events affected 20 (20%) of 100 sotorasib patients.",
            {"severity": "serious", "attribution": "all_cause", "indication": "NSCLC"},
            True,
        ),
        (
            "Adverse events in 20 (20%) of 100 sotorasib patients were not considered treatment-related.",
            {
                "severity": "any_grade",
                "attribution": "treatment_related",
                "indication": None,
            },
            False,
        ),
        (
            (
                "Serious all-cause adverse events affected 20 (20%) of 100 sotorasib patients, "
                "whereas serious treatment-related adverse events affected 5 (5%) of 100 controls."
            ),
            {
                "severity": "serious",
                "attribution": "treatment_related",
                "indication": None,
            },
            False,
        ),
        (
            (
                "Adverse events affected 20 (20%) of 100 sotorasib patients, "
                "of which five were considered treatment-related."
            ),
            {
                "severity": "any_grade",
                "attribution": "treatment_related",
                "indication": None,
            },
            False,
        ),
        (
            "Grade 3 or 4 treatment-related adverse events affected 20 (20%) of 100 sotorasib patients.",
            {
                "severity": "grade_3_or_higher",
                "attribution": "treatment_related",
                "indication": None,
            },
            False,
        ),
        (
            "Serious all-cause adverse events affected 20 (20%) of 100 sotorasib patients.",
            {"severity": "serious", "attribution": "all_cause", "indication": "CRC"},
            False,
        ),
    ],
)
async def test_pubmed_scope_uses_the_rate_statement_and_study_population(
    quote, claimed_scope, verified, task8_model, extraction_reply
):
    title = "Sotorasib in non-small-cell lung cancer"
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    {
                        "drug": "sotorasib",
                        "arm": "sotorasib",
                        "trial": None,
                        "dose": None,
                        "combination_with": [],
                        "term": None,
                        "affected": 20,
                        "at_risk": 100,
                        "percent": 20,
                        "quotes": [quote],
                        **claimed_scope,
                    }
                )
            ]
        }
    )
    batch = await extract_batch(
        [article_message("123", title, quote)],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    if verified:
        (record,) = batch.records
        assert record.rate == 0.2 and record.indication == "NSCLC"
        assert batch.discarded == []
    else:
        assert batch.records == []
        assert [item.reason for item in batch.discarded] == ["scope_not_verified"]


@pytest.mark.parametrize(
    ("wording", "severity", "attribution"),
    [
        ("Adverse events of any cause", "any_grade", "all_cause"),
        ("Adverse events irrespective of causality", "any_grade", "all_cause"),
        (
            "Grade 3-5 treatment-related adverse events",
            "grade_3_or_higher",
            "treatment_related",
        ),
        ("Grades 3–5 treatment-related AEs", "grade_3_or_higher", "treatment_related"),
        ("≥Grade 3 treatment-related AEs", "grade_3_or_higher", "treatment_related"),
        (
            "Grade three or higher treatment-related AEs",
            "grade_3_or_higher",
            "treatment_related",
        ),
        ("Treatment-related AEs", "any_grade", "treatment_related"),
        (
            "Treatment resulted in treatment-related AEs that",
            "any_grade",
            "treatment_related",
        ),
    ],
)
async def test_pubmed_recognizes_alternate_severity_and_attribution_wording(
    wording, severity, attribution, task8_model, extraction_reply
):
    quote = f"{wording} occurred in 7.1% of sotorasib patients."
    batch = await extract_rate_fixture(
        task8_model, extraction_reply, quote, severity=severity, attribution=attribution
    )
    (record,) = batch.records
    assert (record.severity, record.attribution, record.percent) == (
        severity,
        attribution,
        7.1,
    )
    assert batch.discarded == []


async def extract_rate_fixture(
    task8_model, extraction_reply, quote, *, query_terms=(), **fields
):
    record = {
        "drug": "sotorasib",
        "arm": "sotorasib",
        "trial": None,
        "dose": None,
        "combination_with": [],
        "indication": None,
        "term": None,
        "severity": "any_grade",
        "attribution": "treatment_related",
        "affected": None,
        "at_risk": None,
        "percent": 7.1,
        "quotes": [quote],
    }
    model = task8_model(replies={"AEExtractor": [extraction_reply(record | fields)]})
    query = AEQuery(drugs=["sotorasib"], terms=list(query_terms))
    return await extract_batch(
        [article_message("123", "Safety of sotorasib", quote)],
        None,
        query,
        model,
        {},
    )


@pytest.mark.parametrize(
    "quote",
    [
        "TRAEs led to discontinuation in 7.1% of patients.",
        "Treatment-related AEs resulted in dose reduction in 7.1% of patients.",
        "Treatment interruptions due to TRAEs were reported in 7.1% of patients.",
        "In 7.1% of patients, TRAEs led to discontinuation.",
        "TRAEs occurred in 20% of patients and led to treatment interruption in 7.1%.",
        "TRAEs occurred in 20% of patients and 7.1% discontinued treatment.",
    ],
)
async def test_pubmed_rejects_treatment_changes_as_event_incidence(
    quote, task8_model, extraction_reply
):
    batch = await extract_rate_fixture(task8_model, extraction_reply, quote)
    assert batch.records == []
    assert [item.reason for item in batch.discarded] == ["scope_not_verified"]


async def test_pubmed_keeps_incidence_reported_alongside_treatment_changes(
    task8_model, extraction_reply
):
    quote = "TRAEs occurred in 20% of patients and led to discontinuation in 7.1%."
    batch = await extract_rate_fixture(task8_model, extraction_reply, quote, percent=20)
    assert [record.percent for record in batch.records] == [20]
    assert batch.discarded == []


async def test_pubmed_keeps_graded_incidence_when_discontinuation_has_its_own_rate(
    task8_model, extraction_reply
):
    quote = (
        "Treatment-related AEs occurred in 97.4% of the patients - grade 1 or 2 in 52.6% "
        "and grade 3 or higher in 44.8% (including two grade 5 events) - and resulted in "
        "drug discontinuation in 6.9% of patients."
    )
    batch = await extract_rate_fixture(
        task8_model, extraction_reply, quote, percent=44.8, severity="grade_3_or_higher"
    )
    assert [record.percent for record in batch.records] == [44.8]
    assert batch.discarded == []


async def test_pubmed_grade_three_or_five_still_excludes_grade_four(
    task8_model, extraction_reply
):
    quote = "Grade 3 or 5 treatment-related AEs occurred in 7.1% of patients."
    batch = await extract_rate_fixture(
        task8_model, extraction_reply, quote, severity="grade_3_or_higher"
    )
    assert batch.records == []
    assert [item.reason for item in batch.discarded] == ["scope_not_verified"]


async def test_pubmed_british_spelling_survives_american_term_query(
    task8_model, extraction_reply
):
    quote = "Treatment-related dyspnoea occurred in 7.1% of patients."
    batch = await extract_rate_fixture(
        task8_model, extraction_reply, quote, query_terms=["dyspnea"], term="dyspnoea"
    )
    (record,) = batch.records
    assert (record.term, record.term_key) == ("dyspnoea", "dyspnea")
    assert batch.discarded == []


async def test_pubmed_does_not_treat_sleep_interruption_as_a_treatment_change(
    task8_model, extraction_reply
):
    quote = "Treatment-related sleep interruption occurred in 7.1% of patients."
    batch = await extract_rate_fixture(
        task8_model,
        extraction_reply,
        quote,
        query_terms=["sleep interruption"],
        term="sleep interruption",
    )
    assert [record.term for record in batch.records] == ["sleep interruption"]
    assert batch.discarded == []


async def test_pubmed_results_supersede_same_rate_in_conclusion(
    task8_model, extraction_reply, corpus_matches
):
    result = {
        "drug": "sotorasib",
        "arm": "Patients",
        "trial": "NCT03600883",
        "dose": None,
        "combination_with": [],
        "indication": "SOLID_TUMORS",
        "term": None,
        "severity": "grade_3_to_4",
        "attribution": "treatment_related",
        "percent": 11.6,
    }
    full = result | {
        "affected": 15,
        "at_risk": 129,
        "quotes": [
            "A total of 129 patients (59 with NSCLC, 42 with colorectal cancer, and 28 with other tumors) were included in dose escalation and expansion cohorts.",
            "A total of 73 patients (56.6%) had treatment-related adverse events; 15 patients (11.6%) had grade 3 or 4 events.",
        ],
    }
    percentage_only = result | {
        "affected": None,
        "at_risk": None,
        "quotes": [
            "Grade 3 or 4 treatment-related toxic effects occurred in 11.6% of the patients."
        ],
    }
    model = task8_model(
        replies={"AEExtractor": [extraction_reply(percentage_only, full)]}
    )
    batch = await extract_batch(
        [result_message("search_evidence", corpus_matches("32955176"))],
        None,
        AEQuery(drugs=["sotorasib"], terms=[]),
        model,
        {},
    )
    (record,) = batch.records
    assert (record.affected, record.sample_size, record.percent, record.quote) == (
        15,
        129,
        11.6,
        " … ".join(full["quotes"]),
    )
    assert batch.discarded == []


async def test_extraction_preflight_ignores_nonpubmed_and_seen_text(
    task8_model, extraction_reply, corpus_matches, annotated_pubmed_record
):
    expected, raw = annotated_pubmed_record("36764316")
    model = task8_model(replies={"AEExtractor": [extraction_reply(raw)]})
    query = AEQuery(drugs=["sotorasib"], terms=[])
    messages = [
        result_message(
            "search_evidence",
            corpus_matches(
                "40783289", "NCT04303780", "c80a362c-7ac3-4894-a076-0691e68ef8c1"
            ),
        ),
        result_message("search_pubmed", None, status="error"),
        article_message("123", "Sotorasib efficacy", "Progression-free survival."),
    ]
    skipped = await extract_batch(messages, None, query, model, {})
    assert model.received == {}
    assert skipped.documents == skipped.records == skipped.discarded == []
    hit = result_message("search_evidence", corpus_matches("36764316"))
    messages.extend([hit, hit.model_copy()])
    first = await extract_batch(messages, skipped, query, model, {})
    messages.append(hit.model_copy())
    second = await extract_batch(messages, first, query, model, {})
    assert len(model.received["AEExtractor"]) == 1
    assert first.documents == second.documents and len(second.documents) == 1
    assert second.records == [expected]
    assert second.through == len(messages)


async def test_search_pubmed_title_and_abstract_are_one_document(
    task8_model, extraction_reply
):
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    {
                        "drug": "AMG-510",
                        "arm": "AMG 510",
                        "trial": "NCT11112222",
                        "indication": None,
                        "dose": None,
                        "combination_with": [],
                        "term": "alanine aminotransferase increased",
                        "severity": "any_grade",
                        "attribution": None,
                        "affected": 2,
                        "at_risk": 10,
                        "percent": None,
                        "quotes": [
                            "Increased alanine aminotransferase in 2 of 10 participants."
                        ],
                    }
                )
            ]
        }
    )
    title = "AMG 510 in NCT11112222"
    abstract = "Increased alanine aminotransferase in 2 of 10 participants."
    batch = await extract_batch(
        [article_message("123", title, abstract)],
        None,
        AEQuery(drugs=["sotorasib"], terms=["alanine aminotransferase increased"]),
        model,
        {},
    )
    (record,) = batch.records
    assert record.source_id == "PMID:123"
    assert record.trial_id == "NCT11112222"
    assert record.phase is record.trial_name is None
    assert record.rate == 0.2


@pytest.mark.parametrize("malformed", ["schema", "tool_args"])
async def test_model_failure_includes_raw_reply(
    task8_model, extraction_reply, corpus_matches, malformed
):
    if malformed == "schema":
        reply = extraction_reply({"drug": "sotorasib"})
    else:
        reply = AIMessage(
            content="抽取原始回复",
            additional_kwargs={
                "tool_calls": [
                    {
                        "id": "bad",
                        "type": "function",
                        "function": {"name": "AEExtraction", "arguments": "{ broken"},
                    }
                ],
            },
        )
    model = task8_model(replies={"AEExtractor": [reply]})
    with pytest.raises(ValueError, match="AEExtractor 输出无效.*抽取原始回复"):
        await extract_batch(
            [result_message("search_evidence", corpus_matches("36764316"))],
            None,
            AEQuery(drugs=["sotorasib"], terms=[]),
            model,
            {},
        )


async def test_invalid_successful_tool_result_is_a_contract_error(task8_model):
    with pytest.raises(ValidationError, match="SearchEvidenceResult"):
        await extract_batch(
            [result_message("search_evidence", {"results": []})],
            None,
            AEQuery(drugs=["sotorasib"], terms=[]),
            task8_model(replies={}),
            {},
        )


def test_cheap_model_falls_back_to_main_model_and_reuses_endpoint_and_key():
    main = LLMSettings(
        base_url="https://example.invalid/v1",
        api_key="test",
        model="strong",
        disable_thinking=True,
    )
    params = {
        "database_url": "postgresql://localhost/test",
        "llm": main,
        "graph": GraphSettings(mode="multi"),
    }
    fallback = AgentSettings.model_validate(params)
    assert fallback.extraction_llm == main
    assert fallback.extraction_llm.model == "strong"
    settings = AgentSettings.model_validate(params | {"cheap_model": "cheap"})
    extraction = settings.extraction_llm
    assert extraction.model == "cheap"
    assert extraction.base_url == main.base_url
    assert extraction.api_key == main.api_key
    model = create_extraction_llm(settings)
    assert model.extra_body == {"thinking": {"type": "disabled"}}
    assert settings.summary_llm is None
    single = AgentSettings.model_validate(params | {"graph": GraphSettings()})
    assert single.extraction_llm is None


@pytest.mark.parametrize(
    ("base_url", "cheap_model", "expected"),
    [
        ("https://example.invalid/v1", "qwen", None),
        (
            "https://example.invalid/v1",
            "deepseek-flash",
            {"thinking": {"type": "disabled"}},
        ),
        ("https://api.deepseek.com/v1", "cheap", {"thinking": {"type": "disabled"}}),
    ],
)
def test_extraction_thinking_uses_its_model_and_provider(
    base_url, cheap_model, expected
):
    settings = AgentSettings(
        database_url="postgresql://localhost/test",
        llm=LLMSettings(base_url=base_url, api_key="test", model="strong"),
        graph=GraphSettings(mode="multi"),
        cheap_model=cheap_model,
    )
    assert create_extraction_llm(settings).extra_body == expected


def test_extraction_check_names_invalid_model_variable(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["check_ae_extraction.py"])
    monkeypatch.setattr(check_ae_extraction, "load_environment", lambda: None)
    monkeypatch.setenv("LLM_CHEAP_MODEL", "  ")

    with pytest.raises(SystemExit) as error:
        check_ae_extraction.main()

    assert error.value.code == 2
    diagnostic = capsys.readouterr().err
    assert "LLM_CHEAP_MODEL" in diagnostic
    assert "type=string_too_short" in diagnostic


@pytest.mark.parametrize("cheap_value", [None, ""])
def test_extraction_settings_fall_back_to_main_model_when_cheap_unset(
    monkeypatch, cheap_value
):
    for name, value in {
        "LLM_BASE_URL": "https://example.invalid/v1",
        "LLM_API_KEY": "test",
        "LLM_MODEL": "strong",
        "LLM_DISABLE_THINKING": "true",
    }.items():
        monkeypatch.setenv(name, value)
    if cheap_value is None:
        monkeypatch.delenv("LLM_CHEAP_MODEL", raising=False)
    else:
        monkeypatch.setenv("LLM_CHEAP_MODEL", cheap_value)
    settings = LLMSettings.extraction_from_env()
    assert settings.model == "strong"
    assert str(settings.base_url) == "https://example.invalid/v1"
    assert settings.api_key.get_secret_value() == "test"
    assert settings.thinking_disabled


def test_extraction_settings_load_the_explicit_model_from_env(monkeypatch):
    for name, value in {
        "LLM_BASE_URL": "https://example.invalid/v1",
        "LLM_API_KEY": "test",
        "LLM_MODEL": "strong",
        "LLM_DISABLE_THINKING": "true",
        "LLM_CHEAP_MODEL": "  cheap  ",
    }.items():
        monkeypatch.setenv(name, value)
    settings = LLMSettings.extraction_from_env()
    assert settings.model == "cheap"
    assert str(settings.base_url) == "https://example.invalid/v1"
    assert settings.api_key.get_secret_value() == "test"
    assert settings.thinking_disabled


@pytest.mark.parametrize(
    ("title", "expected_accepted"),
    [
        ("Pembrolizumab in Metastatic Melanoma (NCT01866319)", True),
        ("Pembrolizumab in Metastatic NSCLC (NCT01866319)", False),
    ],
)
async def test_other_indication_passes_only_when_known_tumors_absent(
    task8_model, extraction_reply, title, expected_accepted
):
    quote = "Grade 3 or higher treatment-related adverse events occurred in 37 (13%) of 278 patients in the pembrolizumab group."
    model = task8_model(
        replies={
            "AEExtractor": [
                extraction_reply(
                    {
                        "drug": "pembrolizumab",
                        "arm": "pembrolizumab group",
                        "trial": "NCT01866319",
                        "indication": "OTHER",
                        "dose": None,
                        "combination_with": [],
                        "term": None,
                        "severity": "grade_3_or_higher",
                        "attribution": "treatment_related",
                        "affected": 37,
                        "at_risk": 278,
                        "percent": 13,
                        "quotes": [quote],
                    }
                )
            ]
        }
    )
    batch = await extract_batch(
        [article_message("999001", title, quote)],
        None,
        AEQuery(drugs=["pembrolizumab"], terms=[]),
        model,
        {},
    )
    if expected_accepted:
        (record,) = batch.records
        assert (record.drug, record.trial_id, record.indication, record.affected) == (
            "pembrolizumab",
            "NCT01866319",
            "OTHER",
            37,
        )
        assert batch.discarded == []
    else:
        assert batch.records == []
        (discarded,) = batch.discarded
        assert discarded.reason == "scope_not_verified"
        assert "indication=OTHER" in discarded.detail


def _flaura_trial_message(nct_id="NCT02296125", drug_arm="Osimertinib 80 mg"):
    return result_message(
        "get_trial_adverse_events",
        {
            "nct_id": nct_id,
            "category": "all",
            "term": "Diarrhoea",
            "has_results": True,
            "adverse_events": {
                "frequencyThreshold": "5",
                "timeFrame": None,
                "description": None,
                "groups": {
                    "total_count": 1,
                    "returned_count": 1,
                    "results": [
                        {
                            "nct_id": nct_id,
                            "group_id": "EG000",
                            "title": drug_arm,
                            "dose": "80 mg QD",
                            "deaths_num_affected": None,
                            "deaths_num_at_risk": None,
                            "serious_num_affected": 60,
                            "serious_num_at_risk": 279,
                            "other_num_affected": 250,
                            "other_num_at_risk": 279,
                        }
                    ],
                },
                "serious": {
                    "total_count": 1,
                    "matched_count": 1,
                    "returned_count": 1,
                    "results": [
                        {
                            "nct_id": nct_id,
                            "term": "Diarrhoea",
                            "organ_system": "Gastrointestinal",
                            "source_vocabulary": "MedDRA",
                            "assessment_type": "SYSTEMATIC_ASSESSMENT",
                            "stats": {
                                "total_count": 1,
                                "returned_count": 1,
                                "results": [
                                    {
                                        "group_id": "EG000",
                                        "num_affected": 3,
                                        "num_at_risk": 279,
                                        "num_events": 3,
                                    }
                                ],
                            },
                        }
                    ],
                },
                "other": None,
            },
        },
    )


async def test_dynamic_trial_from_pubmed_enriches_trial_and_label_in_same_batch(
    task8_model, extraction_reply
):
    flaura_html = (
        "<table><caption>Table 8. Adverse Reactions Receiving TAGRISSO in FLAURA</caption>"
        "<thead><tr><th rowspan='2'>Adverse Reaction</th>"
        "<th colspan='2'>TAGRISSO (N=279)</th></tr>"
        "<tr><th>All Grades (%)</th><th>Grade ≥3 (%)</th></tr></thead>"
        "<tr><td>Diarrhea</td><td>58</td><td>2.2</td></tr></table>"
    )
    aura3_html = (
        "<table><caption>Table 12. Adverse Reactions Receiving TAGRISSO in AURA3</caption>"
        "<thead><tr><th rowspan='2'>Adverse Reaction</th>"
        "<th colspan='2'>TAGRISSO (N=279)</th></tr>"
        "<tr><th>All Grades (%)</th><th>Grades 3-4 (%)</th></tr></thead>"
        "<tr><td>Diarrhea</td><td>41</td><td>1.1</td></tr></table>"
    )
    label_msg = result_message(
        "get_label_section",
        {
            "request": {"drug": "osimertinib", "fields": ["adverse_reactions_table"]},
            "total_count": 1,
            "returned_count": 1,
            "results": [
                {
                    "set_id": "tagrisso-set-id",
                    "effective_time": "20260101",
                    "brand_names": ["TAGRISSO"],
                    "sections": {
                        "total_count": 1,
                        "returned_count": 1,
                        "results": [
                            {
                                "status": "present",
                                "field": "adverse_reactions_table",
                                "set_id": "tagrisso-set-id",
                                "content": {
                                    "total_count": 2,
                                    "returned_count": 2,
                                    "results": [
                                        {
                                            "text": flaura_html,
                                            "original_length": len(flaura_html),
                                            "truncated": False,
                                        },
                                        {
                                            "text": aura3_html,
                                            "original_length": len(aura3_html),
                                            "truncated": False,
                                        },
                                    ],
                                },
                            }
                        ],
                    },
                }
            ],
        },
    )
    pubmed_msg = article_message(
        "29151359",
        "Osimertinib in Untreated EGFR-Mutated Advanced Non-Small-Cell Lung Cancer",
        "In this double-blind, phase 3 trial, adverse events of grade 3 or higher were less frequent with osimertinib. "
        "(Funded by AstraZeneca; FLAURA ClinicalTrials.gov number, NCT02296125.)",
    )
    query = AEQuery(
        drugs=["osimertinib"], terms=["diarrhea"], phase="PHASE3", indication="NSCLC"
    )
    model = task8_model(replies={"AEExtractor": [extraction_reply()]})
    batch = await extract_batch(
        [_flaura_trial_message(), label_msg, pubmed_msg], None, query, model, {}
    )
    by_tag = {
        (r.source_type, r.trial_name, r.severity): (r.trial_id, r.phase, r.indication)
        for r in batch.records
    }
    assert by_tag == {
        ("trial", "FLAURA", "serious"): ("NCT02296125", "PHASE3", "NSCLC"),
        ("label", "FLAURA", "any_grade"): ("NCT02296125", "PHASE3", "NSCLC"),
        ("label", "FLAURA", "grade_3_or_higher"): ("NCT02296125", "PHASE3", "NSCLC"),
        ("label", "AURA3", "any_grade"): (None, None, None),
        ("label", "AURA3", "grade_3_to_4"): (None, None, None),
    }
    comparison = assess(query, batch.records)
    assert comparison.gaps == []
    assert len(comparison.matching_ids) == 3


async def test_search_trials_enriches_previous_batch_records_incrementally(task8_model):
    trial_msg = _flaura_trial_message(
        nct_id="NCT01866319", drug_arm="Pembrolizumab 10 mg/kg"
    )
    search_msg = result_message(
        "search_trials",
        {
            "request": {"condition": "Melanoma", "drug": "pembrolizumab"},
            "total_count": 1,
            "returned_count": 1,
            "results": [
                {
                    "nct_id": "NCT01866319",
                    "title": "Study to Evaluate Safety and Efficacy of Pembrolizumab in Advanced Melanoma (KEYNOTE-006)",
                    "overall_status": "COMPLETED",
                    "conditions": {
                        "total_count": 1,
                        "returned_count": 1,
                        "results": ["Melanoma"],
                    },
                    "interventions": None,
                    "phases": {
                        "total_count": 1,
                        "returned_count": 1,
                        "results": ["PHASE3"],
                    },
                }
            ],
        },
    )
    query = AEQuery(
        drugs=["pembrolizumab"], terms=["diarrhea"], phase="PHASE3", indication="OTHER"
    )
    model = task8_model(replies={})
    first = await extract_batch([trial_msg], None, query, model, {})
    (initial,) = first.records
    assert (initial.trial_name, initial.phase, initial.indication) == (None, None, None)

    second = await extract_batch([trial_msg, search_msg], first, query, model, {})
    (upgraded,) = second.records
    assert (
        upgraded.trial_id,
        upgraded.trial_name,
        upgraded.phase,
        upgraded.indication,
    ) == (
        "NCT01866319",
        "KEYNOTE-006",
        "PHASE3",
        "OTHER",
    )
    assert assess(query, second.records).gaps == []
