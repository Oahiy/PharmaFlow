import pytest

from agent.evidence.comparability import assess, intervals_overlap, wilson_interval
from agent.evidence.models import AEEvidence, AEQuery, unique_evidence
from agent.evidence.report import comparison_data, render_ae_report
from eval.conflicts.dataset import load_extraction


@pytest.mark.parametrize(
    ("rate", "n", "expected"),
    [
        (56 / 169, 169, (0.26483588, 0.40538213)),
        (0, 10, (0.0, 0.27753280)),
        (1, 10, (0.72246720, 1.0)),
    ],
)
def test_wilson_interval(rate, n, expected):
    assert wilson_interval(rate, n) == pytest.approx(expected, abs=1e-8)


def test_intervals_overlap_at_an_inclusive_endpoint():
    assert intervals_overlap((0.1, 0.3), (0.3, 0.5))
    assert intervals_overlap((0.3, 0.5), (0.1, 0.3))
    assert not intervals_overlap((0.1, 0.2), (0.3, 0.5))


@pytest.fixture
def base_record():
    return next(
        record for record in load_extraction() if record.evidence_id == "ae-bd94fa09cb"
    )


def changed(record, **fields):
    return AEEvidence.model_validate(
        record.model_dump(exclude={"evidence_id"}) | fields
    )


@pytest.mark.parametrize(
    ("delta", "reasons"),
    [
        ({"combination_with": ["panitumumab"]}, ["regimen"]),
        ({"dose": None}, ["dose"]),
        ({"dose": "240 mg QD"}, ["dose"]),
        ({"trial_id": None}, ["trial"]),
        ({"trial_id": "NCT01111111", "phase": "PHASE2"}, ["trial", "phase"]),
        ({"indication": None}, ["indication"]),
        ({"indication": "OTHER"}, ["indication"]),
        ({"severity": "grade_3_to_4"}, ["severity"]),
        ({"attribution": None}, ["attribution"]),
        ({"sample_size": None}, ["sample_size"]),
    ],
)
def test_pair_dimensions(base_record, delta, reasons):
    other = changed(base_record, source_id="PMID:123", **delta)
    query = AEQuery(drugs=["sotorasib"], terms=[])
    (pair,) = assess(query, [base_record, other]).pairs
    assert pair.reasons == reasons
    assert pair.verdict == "not_comparable"
    assert pair.intervals_overlap is (None if "sample_size" in reasons else True)


def test_same_trial_does_not_require_separate_phase_match(base_record):
    other = changed(
        base_record, source_id="PMID:123", phase=None, affected=58, percent=34
    )
    query = AEQuery(drugs=["sotorasib"], terms=[])
    (pair,) = assess(query, [base_record, other]).pairs
    assert pair.reasons == []
    assert pair.intervals_overlap
    assert pair.verdict == "consistent"


def test_deduplication_and_cross_source_pairing(base_record):
    duplicate = changed(base_record, arm="AMG 510")
    same_source = changed(base_record, severity="serious", affected=18, percent=11)
    different_term = changed(base_record, source_id="PMID:123", term="Diarrhoea")
    query = AEQuery(drugs=["sotorasib"], terms=[])
    comparison = assess(query, [base_record, duplicate, same_source, different_term])
    assert comparison.records == [base_record, same_source, different_term]
    assert comparison.matching_ids == [base_record.evidence_id, same_source.evidence_id]
    assert comparison.pairs == []


def test_deduplication_keeps_the_record_completed_by_methods(base_record):
    findings = changed(
        base_record, trial_id=None, trial_name=None, phase=None, dose=None
    )
    query = AEQuery(drugs=["sotorasib"], terms=[], phase="PHASE3")
    assert assess(query, [findings]).gaps
    for records in ([findings, base_record], [base_record, findings]):
        comparison = assess(query, records)
        assert comparison.records == [base_record]
        assert comparison.matching_ids == [base_record.evidence_id]
        assert comparison.gaps == []

    other_dose = changed(findings, dose="240 mg QD")
    assert assess(query, [other_dose, base_record]).records == [other_dose]


def test_percentage_without_sample_size_is_merged_into_the_same_cohort(base_record):
    summary = changed(
        base_record, arm="Sotorasib Group", affected=None, sample_size=None
    )
    assert unique_evidence([summary, base_record]) == [base_record]
    assert unique_evidence([base_record, summary]) == [base_record]


@pytest.mark.parametrize(
    "difference",
    [
        {"arm": "sotorasib expansion cohort"},
        {"dose": "240 mg QD"},
        {"source_id": "PMID:123"},
        {"indication": "CRC"},
        {"severity": "serious"},
        {"attribution": "all_cause"},
        {"affected": 57},
        {"percent": 32},
    ],
)
def test_percentage_only_report_is_retained_when_cohort_or_rate_differs(
    base_record, difference
):
    summary = changed(
        base_record, **({"affected": None, "sample_size": None} | difference)
    )
    assert unique_evidence([summary, base_record]) == [summary, base_record]


def test_percentage_only_report_is_retained_for_ambiguous_denominators(base_record):
    summary = changed(base_record, affected=None, sample_size=None)
    other = changed(base_record, affected=66, sample_size=200)
    records = [summary, base_record, other]
    assert unique_evidence(records) == records


def test_gaps_and_head_to_head_use_the_requested_scope(base_record):
    comparator = changed(
        base_record,
        drug="adagrasib",
        combination_with=["panitumumab"],
        phase=None,
        indication="CRC",
        severity="serious",
        attribution=None,
    )
    query = AEQuery(
        drugs=["sotorasib", "adagrasib"],
        terms=[],
        phase="PHASE3",
        indication="NSCLC",
        severity="grade_3_or_higher",
        attribution="treatment_related",
    )
    comparison = assess(query, [base_record, comparator])
    assert comparison.matching_ids == [base_record.evidence_id]
    assert comparison.head_to_head_trials == ["NCT04303780"]
    (gap,) = comparison.gaps
    assert (gap.drug, gap.term_key) == ("adagrasib", None)
    (near_miss,) = gap.near_misses
    assert near_miss.evidence_id == comparator.evidence_id
    assert near_miss.reasons == [
        "regimen",
        "phase",
        "indication",
        "severity",
        "attribution",
    ]
    assert assess(query, [base_record]).head_to_head_trials == []
    assert (
        assess(
            AEQuery(drugs=["sotorasib"], terms=[]), [base_record]
        ).head_to_head_trials
        == []
    )


def test_report_identifies_related_rows_and_summarizes_unrelated_differences():
    query = AEQuery(
        drugs=["sotorasib", "adagrasib"],
        terms=["diarrhea"],
        phase="PHASE3",
        indication="NSCLC",
        severity="grade_3_or_higher",
        attribution="treatment_related",
    )
    comparison = assess(
        query, [record for record in load_extraction() if record.term_key == "diarrhea"]
    )
    report = "\n\n".join(render_ae_report(comparison, []))
    differences = report.split("#### 口径不同")[1].split("#### 证据缺失")[0]
    assert "是否符合查询口径 | 行号 |" in report
    assert "（表中第 " in differences
    assert "另有 " in differences and "双方均超出查询口径" in differences
    assert "看似冲突" not in differences
    visible = comparison_data(comparison)["pairs"]
    assert 0 < len(visible) < len(comparison.pairs)
    assert all(
        {pair["left_id"], pair["right_id"]}.intersection(comparison.matching_ids)
        for pair in visible
    )


def test_report_groups_repeated_near_misses_by_source_and_reason(base_record):
    label_rows = [
        changed(
            base_record,
            source_type="label",
            source_id="label-set-1",
            trial_id=None,
            trial_name=f"Table {index}",
            phase=None,
            indication=None,
            affected=None,
            sample_size=100 + index,
            percent=20 + index,
            arm=f"Drug (N={100 + index})",
            term="Diarrhea",
            severity="any_grade",
            attribution=None,
        )
        for index in range(6)
    ]
    combo_row = changed(
        label_rows[0],
        combination_with=["chemotherapy"],
        arm="Drug with Chemotherapy (N=150)",
        sample_size=150,
        percent=35,
    )
    trial_rows = [
        changed(
            base_record,
            source_type="trial",
            source_id="NCT99999999",
            trial_id="NCT99999999",
            trial_name=None,
            phase=None,
            indication=None,
            arm=f"Cohort {index}",
            term="Diarrhoea",
            severity="serious",
            attribution="all_cause",
            affected=index + 1,
            sample_size=100,
            percent=None,
        )
        for index in range(2)
    ]
    query = AEQuery(
        drugs=["sotorasib"], terms=["diarrhea"], phase="PHASE3", indication="NSCLC"
    )
    comparison = assess(query, [*label_rows, combo_row, *trial_rows])
    report = "\n\n".join(render_ae_report(comparison, []))
    missing = report.split("#### 证据缺失")[1]
    assert (
        "label-set-1 的分期为未报告、人群为未报告（表中第 1、2、3 等共 6 行）。"
        in missing
    )
    assert (
        "label-set-1 的用药方案为sotorasib + chemotherapy、分期为未报告、人群为未报告（表中第 7 行）。"
        in missing
    )
    assert "NCT99999999 的分期为未报告、人群为未报告（表中第 8、9 行）。" in missing
    assert len([line for line in missing.splitlines() if line.startswith("  - ")]) == 3


def test_report_collapses_cross_trial_out_of_scope_pairs_when_primary_pairs_exist(
    base_record,
):
    flaura_label = changed(
        base_record,
        drug="osimertinib",
        source_type="label",
        source_id="tagrisso-label",
        trial_id="NCT02296125",
        trial_name="FLAURA",
        phase="PHASE3",
        indication="NSCLC",
        arm="TAGRISSO (N=279)",
        dose=None,
        sample_size=279,
        term="Diarrhea",
        severity="any_grade",
        attribution=None,
        affected=None,
        percent=58,
    )
    other_label_tables = [
        changed(
            flaura_label,
            trial_id=None,
            trial_name=trial_name,
            phase=None,
            indication=None,
            arm=f"TAGRISSO ({trial_name})",
            sample_size=size,
            percent=pct,
        )
        for trial_name, size, pct in (("LAURA", 143, 36), ("AURA3", 279, 41))
    ]
    flaura_trial = changed(
        flaura_label,
        source_type="trial",
        source_id="NCT02296125",
        arm="Osimertinib 80 mg (Global Cohort)",
        dose="80 mg QD",
        term="Diarrhoea",
        severity="non_serious",
        attribution="all_cause",
        affected=167,
        percent=None,
    )
    query = AEQuery(
        drugs=["osimertinib"], terms=["diarrhea"], phase="PHASE3", indication="NSCLC"
    )
    comparison = assess(query, [flaura_label, *other_label_tables, flaura_trial])
    report = "\n\n".join(render_ae_report(comparison, []))
    differences = report.split("#### 口径不同")[1].split("#### 证据缺失")[0]
    bullets = [line for line in differences.splitlines() if line.startswith("- ")]
    assert len(bullets) == 2
    assert "tagrisso-label / NCT02296125" in bullets[0]
    assert "另有 2 对跨试验且含查询口径外记录的对比未逐条展开。" in bullets[1]
    assert len(comparison_data(comparison)["pairs"]) == 1

    # Without any primary pair, cross-trial differences involving a matching record still expand.
    fallback = assess(query, [*other_label_tables, flaura_trial])
    fallback_diff = (
        "\n\n".join(render_ae_report(fallback, []))
        .split("#### 口径不同")[1]
        .split("#### 证据缺失")[0]
    )
    assert "未逐条展开" not in fallback_diff
    assert (
        len([line for line in fallback_diff.splitlines() if line.startswith("- ")]) == 2
    )
