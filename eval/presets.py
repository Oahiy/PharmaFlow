"""Graph settings for the Task 12 comparison runs."""

from agent.config import GraphSettings

PRESETS = {
    "single-baseline": GraphSettings(
        mode="single", trim_tool_fields=True, summarize_history=True
    ),
    "multi-default": GraphSettings(
        mode="multi", trim_tool_fields=True, summarize_history=True
    ),
    "multi-no-compression": GraphSettings(
        mode="multi", structured_worker_results=False
    ),
    "multi-skills-inline": GraphSettings(
        mode="multi",
        trim_tool_fields=True,
        summarize_history=True,
        skills_mode="inline",
    ),
}


def config_name(graph: GraphSettings) -> str:
    for name, preset in PRESETS.items():
        if graph == preset:
            return name
    return (
        f"{graph.mode}-trim-{int(graph.trim_tool_fields)}"
        f"-structured-{int(graph.structured_worker_results)}"
        f"-summary-{int(graph.summarize_history)}-{graph.skills_mode}"
    )
