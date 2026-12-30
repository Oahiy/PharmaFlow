"""Serialize and render verified adverse-event evidence for Reporter."""

from collections import Counter
from collections.abc import Iterable

from pydantic import JsonValue

from .comparability import Interval, evidence_interval
from .models import (
    AEComparison,
    AEEvidence,
    Dimension,
    DiscardedExtraction,
    PairFinding,
)

_DIMENSIONS = {
    "regimen": "用药方案",
    "dose": "剂量",
    "trial": "试验",
    "phase": "分期",
    "indication": "人群",
    "severity": "严重程度",
    "attribution": "归因",
    "sample_size": "样本量",
}
_SEVERITIES = {
    "any_grade": "任意级别",
    "grade_3_or_higher": "≥3 级",
    "grade_3_to_4": "3–4 级",
    "serious": "严重",
    "non_serious": "非严重",
}
_ATTRIBUTIONS = {"treatment_related": "治疗相关", "all_cause": "全因"}
_PHASES = {
    "PHASE1": "I 期",
    "PHASE1_PHASE2": "I/II 期",
    "PHASE2": "II 期",
    "PHASE3": "III 期",
    "PHASE4": "IV 期",
}
_POPULATIONS = {
    "NSCLC": "NSCLC",
    "CRC": "CRC",
    "PDAC": "PDAC",
    "SOLID_TUMORS": "实体瘤",
    "OTHER": "其他",
}
_DISCARD_REASONS = {
    "quote_not_found": "引句无法在原文中核实",
    "number_not_in_quote": "数字无法在引句中核实",
    "trial_not_found": "试验无法在原文中核实",
    "dose_not_found": "剂量无法在原文中核实",
    "scope_not_verified": "发生率口径无法在原文中核实",
    "invalid_record": "记录校验未通过",
    "label_table_unparsed": "说明书表格无法解析",
}
_TABLE_COLUMNS = (
    "药物",
    "出处",
    "试验（分期）",
    "组别 / 剂量",
    "人群",
    "N",
    "不良事件",
    "口径",
    "发生率（95% CI）",
    "是否符合查询口径",
    "行号",
)
_NOT_REPORTED = "未报告"


def _primary_difference(pair: PairFinding, matches: set[str]) -> bool:
    left_in, right_in = pair.left_id in matches, pair.right_id in matches
    return (left_in and right_in) or (
        (left_in or right_in) and "trial" not in pair.reasons
    )


def _partition_pairs(
    pairs: Iterable[PairFinding], matches: set[str]
) -> tuple[list[PairFinding], int, int]:
    """Select visible pairs and count collapsed cross-trial and out-of-scope pairs."""
    relevant = [pair for pair in pairs if pair.verdict != "consistent"]
    has_primary = any(
        pair.verdict == "not_comparable" and _primary_difference(pair, matches)
        for pair in relevant
    )
    visible: list[PairFinding] = []
    collapsed_cross_trial = 0
    both_outside = 0
    for pair in relevant:
        if pair.verdict == "conflict":
            visible.append(pair)
            continue
        if pair.left_id not in matches and pair.right_id not in matches:
            both_outside += 1
            continue
        if has_primary and not _primary_difference(pair, matches):
            collapsed_cross_trial += 1
            continue
        visible.append(pair)
    return visible, collapsed_cross_trial, both_outside


def comparison_data(comparison: AEComparison) -> dict[str, JsonValue]:
    output = comparison.model_dump(mode="json", exclude={"records", "pairs"})
    output["records"] = [
        {
            **record.model_dump(mode="json", exclude={"quote"}),
            "rate": record.rate,
            "interval_95": list(interval)
            if (interval := evidence_interval(record)) is not None
            else None,
        }
        for record in comparison.records
    ]
    matches = set(comparison.matching_ids)
    visible, _, _ = _partition_pairs(comparison.pairs, matches)
    output["pairs"] = [pair.model_dump(mode="json") for pair in visible]
    return output


def _display(value: str | int | None) -> str:
    return _NOT_REPORTED if value is None else str(value)


def _dimension_values(record: AEEvidence) -> dict[Dimension, str]:
    return {
        "regimen": "单药"
        if not record.combination_with
        else " + ".join((record.drug, *record.combination_with)),
        "dose": _display(record.dose),
        "trial": _display(record.trial_id),
        "phase": _NOT_REPORTED if record.phase is None else _PHASES[record.phase],
        "indication": _NOT_REPORTED
        if record.indication is None
        else _POPULATIONS[record.indication],
        "severity": _SEVERITIES[record.severity],
        "attribution": _NOT_REPORTED
        if record.attribution is None
        else _ATTRIBUTIONS[record.attribution],
        "sample_size": _display(record.sample_size),
    }


def _ci_text(interval: Interval | None) -> str:
    if interval is None:
        return "区间未计算"
    lower, upper = interval
    return f"95% CI {lower:.1%}–{upper:.1%}"


def _rate_text(record: AEEvidence, interval: Interval | None) -> str:
    rate = f"{record.rate:.1%}" if record.percent is None else f"{record.percent:g}%"
    detail = []
    if record.affected is not None and record.sample_size is not None:
        detail.append(f"{record.affected}/{record.sample_size}")
    detail.append(_ci_text(interval))
    if interval is not None and record.affected is None:
        detail.append("按报告百分比与 N 计算")
    return f"{rate}（{'，'.join(detail)}）"


def _table_row(values: Iterable[str]) -> str:
    cells = [value.replace("|", r"\|").replace("\n", " ") for value in values]
    return "| " + " | ".join(cells) + " |"


def _record_row(
    record: AEEvidence, matches: set[str], interval: Interval | None, number: int
) -> str:
    dims = _dimension_values(record)
    trial = " / ".join(
        part for part in (record.trial_name, record.trial_id) if part is not None
    )
    return _table_row(
        (
            " + ".join((record.drug, *record.combination_with)),
            record.source_id,
            f"{trial if trial else _NOT_REPORTED}（{dims['phase']}）",
            f"{record.arm} / {dims['dose']}",
            dims["indication"],
            dims["sample_size"],
            "汇总" if record.term is None else record.term,
            f"{dims['severity']} / {dims['attribution']}",
            _rate_text(record, interval),
            "是" if record.evidence_id in matches else "否",
            str(number),
        )
    )


def render_ae_report(
    comparison: AEComparison, discarded: Iterable[DiscardedExtraction]
) -> list[str]:
    records = {record.evidence_id: record for record in comparison.records}
    intervals = {
        identifier: evidence_interval(record) for identifier, record in records.items()
    }
    matches = set(comparison.matching_ids)
    row_numbers = {identifier: number for number, identifier in enumerate(records, 1)}
    table = [
        _table_row(_TABLE_COLUMNS),
        _table_row("---" for _ in _TABLE_COLUMNS),
        *(
            _record_row(record, matches, intervals[identifier], row_numbers[identifier])
            for identifier, record in records.items()
        ),
    ]
    sections = [
        "### 不良事件对比表\n\n"
        + ("\n".join(table) if records else "本轮未取得可列示的发生率记录。"),
        "### 可比性核查",
    ]

    conflicts, differences = [], []
    visible_pairs, collapsed_cross_trial, other_differences = _partition_pairs(
        comparison.pairs, matches
    )
    for pair in visible_pairs:
        left, right = records[pair.left_id], records[pair.right_id]
        event = "汇总" if pair.term_key is None else pair.term_key
        pair_text = (
            f"- {pair.drug} {event} · {left.source_id} / {right.source_id}"
            f"（表中第 {row_numbers[pair.left_id]}、{row_numbers[pair.right_id]} 行）"
        )
        if pair.verdict == "conflict":
            left_ci, right_ci = (
                _ci_text(intervals[pair.left_id]),
                _ci_text(intervals[pair.right_id]),
            )
            conflicts.append(f"{pair_text}（{left_ci} / {right_ci}）。")
        else:
            left_values, right_values = (
                _dimension_values(left),
                _dimension_values(right),
            )
            dims = "、".join(
                f"{_DIMENSIONS[dimension]}（{left_values[dimension]} / {right_values[dimension]}）"
                for dimension in pair.reasons
            )
            differences.append(f"{pair_text}。差异包括{dims}。")
    if collapsed_cross_trial:
        differences.append(
            f"- 另有 {collapsed_cross_trial} 对跨试验且含查询口径外记录的对比未逐条展开。"
        )
    if other_differences:
        differences.append(f"- 另有 {other_differences} 对记录的双方均超出查询口径。")

    query = comparison.query
    scope = ["单药"]
    if query.indication is not None:
        scope.append(_POPULATIONS[query.indication])
    if query.phase is not None:
        scope.append(_PHASES[query.phase])
    if query.severity is not None:
        scope.append(_SEVERITIES[query.severity])
    if query.attribution is not None:
        scope.append(_ATTRIBUTIONS[query.attribution])
    gaps = []
    for gap in comparison.gaps:
        event = "汇总" if gap.term_key is None else gap.term_key
        gaps.append(f"- 缺少 {gap.drug} {event} 的证据（{'、'.join(scope)}）。")
        grouped: dict[tuple[str, str], list[int]] = {}
        for near in gap.near_misses:
            record = records[near.evidence_id]
            values = _dimension_values(record)
            reasons = "、".join(
                f"{_DIMENSIONS[dim]}为{values[dim]}" for dim in near.reasons
            )
            grouped.setdefault((record.source_id, reasons), []).append(
                row_numbers[near.evidence_id]
            )
        for (source_id, reasons), rows in grouped.items():
            if len(rows) == 1:
                row_label = f"表中第 {rows[0]} 行"
            elif len(rows) <= 4:
                row_label = f"表中第 {'、'.join(str(row) for row in rows)} 行"
            else:
                preview = "、".join(str(row) for row in rows[:3])
                row_label = f"表中第 {preview} 等共 {len(rows)} 行"
            gaps.append(f"  - {source_id} 的{reasons}（{row_label}）。")

    gap_status = (
        "登记表检索覆盖仍待核实。"
        if comparison.incomplete_trial_tables
        else "现有记录覆盖查询口径。"
    )
    for title, details, empty in (
        ("冲突", conflicts, "未发现可比记录的区间冲突。"),
        ("口径不同", differences, "未发现口径不同的记录对。"),
        ("证据缺失", gaps, gap_status),
    ):
        sections.append(
            f"#### {title}\n\n" + ("\n".join(details) if details else empty)
        )

    if comparison.incomplete_trial_tables:
        coverage = [
            f"- {table.nct_id} · {'、'.join(table.drugs)} {table.term} · "
            f"{'严重' if table.category == 'serious' else '其他'}事件。"
            f"表格匹配 {table.matched_count} 行，本次返回 {table.returned_count} 行。"
            for table in comparison.incomplete_trial_tables
        ]
        sections.append("#### 登记表截断，覆盖待核实\n\n" + "\n".join(coverage))

    if len(query.drugs) >= 2:
        if comparison.head_to_head_trials:
            trials = "、".join(comparison.head_to_head_trials)
            sections.append(f"已检索证据中的共同试验为 {trials}。")
        else:
            subject = "两药" if len(query.drugs) == 2 else "这些药物"
            sections.append(
                f"已检索证据中{subject}没有头对头试验，跨试验比较只作参考。"
            )
    counts = Counter(item.reason for item in discarded)
    if counts:
        reasons = "、".join(
            f"{_DISCARD_REASONS[reason]} {count} 条"
            for reason, count in sorted(counts.items())
        )
        sections.append(f"丢弃 {counts.total()} 条抽取记录（{reasons}）。")
    return sections
