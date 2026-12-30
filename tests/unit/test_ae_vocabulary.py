import pytest
from pydantic import ValidationError

from agent.evidence.models import AEEvidence, AEQuery
from agent.evidence.registry import (
    TrialContext,
    caption_trial_name,
    find_trial,
    infer_phase,
    infer_trial_indication,
    lookup_trial,
    phase_from_list,
    trial_acronyms_from_pubmed,
    trial_acronyms_from_title,
)
from mcp_servers.lit.vocabulary import (
    canonical_drug,
    drugs_in,
    normalize_dose,
    term_key,
)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("AMG 510", "sotorasib"),
        ("AMG-510", "sotorasib"),
        ("LUMAKRAS", "sotorasib"),
        ("MRTX849", "adagrasib"),
        ("KRAZATI", "adagrasib"),
        ("Docetaxel", "docetaxel"),
    ],
)
def test_drug_alias(name, expected):
    assert canonical_drug(name) == expected


def test_drugs_in_matches_aliases_as_words():
    assert drugs_in("AMG‑510 versus MRTX 849") == {"sotorasib", "adagrasib"}
    assert drugs_in("MRTX8491 and xLUMAKRAS") == set()
    assert AEQuery(drugs=["AMG-510", "LUMAKRAS", "Krazati"], terms=[]).drugs == [
        "sotorasib",
        "adagrasib",
    ]


def test_drugs_in_matches_arbitrary_candidate_drugs():
    assert drugs_in(
        "Osimertinib 80 mg QD versus Trastuzumab-deruxtecan",
        ["osimertinib", "trastuzumab deruxtecan"],
    ) == {"osimertinib", "trastuzumab deruxtecan"}
    assert drugs_in("Osimertinibx and ---", ["osimertinib", "---"]) == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("received 960 mg of AMG 510 orally via tablets once a day (QD)", "960 mg QD"),
        ("a starting dose of 600 mg twice a day (BID)", "600 mg BID"),
        (
            r"75 mg/m\^2 via intravenous infusion once every 3 weeks (Q3W)",
            "75 mg/m2 Q3W",
        ),
        ("75 mg/m² Q3W", "75 mg/m2 Q3W"),
        ("960 mg once daily or 600 mg twice daily", "960 mg QD"),
        ("600 mg orally", None),
        ("once daily", None),
    ],
)
def test_dose(text, expected):
    assert normalize_dose(text) == expected


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("  Diarrhoea, ", "diarrhea"),
        ("Increased alanine   aminotransferase", "alanine aminotransferase increased"),
        ("Alanine aminotransferase increased", "alanine aminotransferase increased"),
        ("Decreased appetite", "appetite decreased"),
        (
            "Anaemia / Oedema / Haemorrhage / Oesophagitis",
            "anemia / edema / hemorrhage / esophagitis",
        ),
        ("ALT", "alt"),
    ],
)
def test_normalized_term(term, expected):
    assert term_key(term) == expected


@pytest.mark.parametrize(
    ("recorded_term", "american"),
    [
        ("Dyspnoea", "dyspnea"),
        ("Dyspnoea exertional", "dyspnea exertional"),
        ("Haematuria", "hematuria"),
        ("Haemophagocytic lymphohistiocytosis", "hemophagocytic lymphohistiocytosis"),
        ("Haemoptysis", "hemoptysis"),
        ("Hepatic ischaemia", "hepatic ischemia"),
        ("Hyperglycaemia", "hyperglycemia"),
        ("Hyperkalaemia", "hyperkalemia"),
        ("Hypertransaminasaemia", "hypertransaminasemia"),
        ("Hyperuricaemia", "hyperuricemia"),
        ("Hypoalbuminaemia", "hypoalbuminemia"),
        ("Hypocalcaemia", "hypocalcemia"),
        ("Hypoglycaemia", "hypoglycemia"),
        ("Hypokalaemia", "hypokalemia"),
        ("Hypomagnesaemia", "hypomagnesemia"),
        ("Hyponatraemia", "hyponatremia"),
        ("Hypophosphataemia", "hypophosphatemia"),
        ("Hypoproteinaemia", "hypoproteinemia"),
        ("Intestinal ischaemia", "intestinal ischemia"),
        ("Ischaemic stroke", "ischemic stroke"),
        ("Myocardial ischaemia", "myocardial ischemia"),
        ("Peripheral ischaemia", "peripheral ischemia"),
        ("Shock haemorrhagic", "shock hemorrhagic"),
        ("Transient ischaemic attack", "transient ischemic attack"),
        ("Tumour hyperprogression", "tumor hyperprogression"),
        ("Tumour pain", "tumor pain"),
    ],
)
def test_british_spellings_in_recorded_trial_tables(recorded_term, american):
    assert term_key(recorded_term) == term_key(american) == american


def test_spelling_rules_do_not_replace_unrelated_terms():
    assert term_key("Leuconostoc infection") == "leuconostoc infection"
    assert term_key("Leucocytosis") == "leukocytosis"
    assert term_key("Tachypnoea") == "tachypnea"


@pytest.mark.parametrize(
    ("name", "nct"),
    [
        ("NCT03600883", "NCT03600883"),
        ("(CodeBreaK 100)", "NCT03600883"),
        ("CodeBreak-200", "NCT04303780"),
        ("CodeBreak300", "NCT05198934"),
        ("data in KRYSTAL 1", "NCT03785249"),
        ("(KRYSTAL-12)", "NCT04685135"),
        ("KRYSTAL-123", None),
    ],
)
def test_find_trial(name, nct):
    trial = find_trial(name)
    assert (None if trial is None else trial.nct_id) == nct


@pytest.fixture
def evidence_fields():
    return {
        "drug": "sotorasib",
        "combination_with": [],
        "source_type": "pubmed",
        "source_id": "PMID:36764316",
        "trial_id": "NCT04303780",
        "trial_name": "CodeBreaK 200",
        "phase": "PHASE3",
        "indication": "NSCLC",
        "arm": "sotorasib",
        "dose": "960 mg QD",
        "sample_size": 169,
        "term": None,
        "severity": "grade_3_or_higher",
        "attribution": "treatment_related",
        "affected": 56,
        "percent": 33,
        "quote": "n=56 [33%]",
    }


def test_evidence_id_from_before_affix_normalization_can_be_restored(evidence_fields):
    legacy = AEEvidence.model_validate(
        evidence_fields | {"term": "Dyspnoea", "evidence_id": "ae-a5b63b3d8e"}
    )
    british = AEEvidence.model_validate(evidence_fields | {"term": "Dyspnoea"})
    american = AEEvidence.model_validate(evidence_fields | {"term": "Dyspnea"})
    assert legacy.evidence_id == "ae-a5b63b3d8e"
    assert british.evidence_id == american.evidence_id != legacy.evidence_id
    assert legacy.dedup_key == british.dedup_key == american.dedup_key
    with pytest.raises(ValidationError, match="evidence_id must be"):
        AEEvidence.model_validate(legacy.model_dump() | {"affected": 57})


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"affected": 170}, "affected must be <= sample_size"),
        ({"percent": 47}, "differs"),
        ({"sample_size": None, "percent": None}, "provide percent"),
    ],
)
def test_evidence_numeric_validation(evidence_fields, change, error):
    with pytest.raises(ValidationError, match=error):
        AEEvidence.model_validate(evidence_fields | change)


def test_evidence_id_and_rate(evidence_fields):
    original = AEEvidence.model_validate(evidence_fields)
    same_rate = AEEvidence.model_validate(
        evidence_fields | {"drug": "AMG-510", "arm": "AMG 510"}
    )
    assert original.evidence_id == same_rate.evidence_id == "ae-bd94fa09cb"
    assert original.rate == 56 / 169
    assert AEEvidence.model_validate(original.model_dump()) == original
    percent_only = AEEvidence.model_validate(evidence_fields | {"affected": None})
    assert percent_only.rate == 0.33


def test_phase_and_indication_inference():
    assert phase_from_list(["PHASE3"]) == "PHASE3"
    assert phase_from_list(["PHASE1", "PHASE2"]) == "PHASE1_PHASE2"
    assert phase_from_list(["PHASE2", "PHASE3"]) is None
    assert phase_from_list(["EARLY_PHASE1"]) is None
    assert infer_phase("In this double-blind, phase 3 trial") == "PHASE3"
    assert infer_phase("A randomized phase-III study") == "PHASE3"
    assert infer_phase("A phase Ib/II open-label trial") == "PHASE1_PHASE2"
    assert infer_phase("An adaptive phase 2/3 trial") is None
    assert infer_phase("Earlier phase 2 results led to a phase 3 trial") is None
    assert (
        infer_trial_indication(
            ["Carcinoma, Non-Small-Cell Lung", "Neoplasm Metastasis"],
            "Study of Drug X",
        )
        == "NSCLC"
    )
    assert (
        infer_trial_indication(
            ["Lung Neoplasms"],
            "Osimertinib in Untreated Non-Small Cell Lung Cancer (FLAURA)",
        )
        == "NSCLC"
    )
    assert (
        infer_trial_indication(
            ["Melanoma"], "Pembrolizumab in Advanced Melanoma (KEYNOTE-006)"
        )
        == "OTHER"
    )
    assert infer_trial_indication(["NSCLC", "CRC"], "Basket trial") is None


def test_trial_acronym_and_dynamic_lookup():
    assert trial_acronyms_from_title(
        "AZD9291 Versus Gefitinib in Non-Small Cell Lung Cancer (FLAURA)"
    ) == ["FLAURA"]
    assert trial_acronyms_from_title(
        "A Clinical Study of Calderasib in NSCLC (MK-1084-007/KANDLELIT-007)"
    ) == ["MK-1084-007", "KANDLELIT-007"]
    assert trial_acronyms_from_pubmed(
        "Osimertinib in Untreated EGFR-Mutated NSCLC\n"
        "(Funded by AstraZeneca; FLAURA ClinicalTrials.gov number, NCT02296125.)",
        "NCT02296125",
        exclude=("osimertinib", "tagrisso"),
    ) == ["FLAURA"]
    assert (
        caption_trial_name(
            "Table 8. Adverse Reactions Occurring in ≥10% of Patients Receiving TAGRISSO in FLAURA",
            exclude=("osimertinib", "tagrisso"),
        )
        == "FLAURA"
    )
    assert (
        caption_trial_name(
            "Table 12. Adverse Reactions Occurring in ≥10% of Patients Receiving TAGRISSO in AURA3",
            exclude=("osimertinib", "tagrisso"),
        )
        == "AURA3"
    )
    assert (
        caption_trial_name(
            "Table 4. Adverse Reactions in EGFR-Mutated NSCLC",
            exclude=("osimertinib", "tagrisso"),
        )
        == "Table 4"
    )
    flaura = TrialContext(
        nct_id="NCT02296125", name="FLAURA", phase="PHASE3", indication="NSCLC"
    )
    assert lookup_trial("Receiving TAGRISSO in FLAURA", [flaura]) == flaura
    assert lookup_trial("Receiving TAGRISSO in FLAURA2", [flaura]) is None
    assert lookup_trial("Receiving TAGRISSO in FLAURA-2", [flaura]) is None
    assert lookup_trial("Receiving TAGRISSO in AURA3", [flaura]) is None
