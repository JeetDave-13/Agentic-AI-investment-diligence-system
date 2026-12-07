__all__ = [
    "InvestmentAnalysisState",
    "ProgressEvent",
    "build_workflow",
    "run_analysis",
]


def __getattr__(name: str):
    if name == "ProgressEvent":
        from app.graph.events import ProgressEvent

        return ProgressEvent
    if name == "InvestmentAnalysisState":
        from app.graph.state import InvestmentAnalysisState

        return InvestmentAnalysisState
    if name in {"build_workflow", "run_analysis"}:
        from app.graph.workflow import build_workflow, run_analysis

        return {
            "build_workflow": build_workflow,
            "run_analysis": run_analysis,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")