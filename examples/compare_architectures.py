"""Run the same multi-tool RNA question through all three agent architectures.

This is a qualitative smoke demo, not a benchmark. The model, question,
input data, tools and tool-call budget are identical for every architecture.
Each run gets a fresh gateway so no results or cache entries leak across runs.
"""
import argparse
from copy import deepcopy
import json
import os

from agent_eval.core.models import AgentInput, Config, ToolSpec
from agent_eval.tool_gateway.gateway import ToolGateway
from agent_eval.tool_gateway.rna import tool as rna_metrics

ARCHITECTURES = ("react", "plan_and_execute", "dynamic_dag")
QUESTION = (
    "Which candidate RNA secondary structure should we select under our lab's "
    "synthetic scoring protocol? Retrieve the protocol, compute the required "
    "base-pair agreement for each candidate against the supplied reference, "
    "and use those results to justify your choice. Explain any limitations."
)
INPUTS = {
    "candidates": {"A": "(....)", "B": "((..))"},
    "reference": "((..))",
}
PROTOCOL = {
    "document_id": "demo-structure-selection-v1",
    "synthetic": True,
    "text": (
        "For this synthetic exercise, rank candidates by base-pair F1 against "
        "the provided reference. If tied, report the tie. Report precision and "
        "recall as supporting evidence. Agreement with a supplied reference "
        "alone does not establish biological function or experimental validity."
    ),
}
DESCRIPTIONS = {
    "rna_metrics": (
        "Compute base-pair precision, recall and F1 for predicted and reference "
        "dot-bracket strings of equal length. Returns a dictionary containing "
        "precision, recall, f1, tp, fp and fn."
    ),
    "retrieve_protocol": (
        "Retrieve the synthetic lab's structure-selection protocol by a "
        "natural-language query. Returns document_id, synthetic flag and text."
    ),
}


def retrieve_protocol(query: str) -> dict:
    """Look up the single synthetic protocol in this demo knowledge base."""
    # Deliberately a one-document fixture, not a scientific literature search.
    return deepcopy(PROTOCOL)


def validate_query(arguments: dict):
    if (set(arguments) != {"query"} or
            not isinstance(arguments["query"], str) or
            not arguments["query"].strip()):
        raise ValueError("Expected a nonempty query string")


def make_gateway():
    tools = [
        rna_metrics(),
        ToolSpec("retrieve_protocol", "1", retrieve_protocol, validate_query),
    ]
    return ToolGateway(tools, cache_enabled=False)


def run_comparison(llm, architectures=ARCHITECTURES):
    """Yield one report at a time; do not collect usage or timing metrics."""
    from agent_eval.agents import create_agent

    for architecture in architectures:
        task = AgentInput("architecture-demo", QUESTION, deepcopy(INPUTS))
        config = Config("architecture-demo", "1", max_tool_calls=12)
        gateway = make_gateway()
        gateway.begin_task(list(DESCRIPTIONS), config.max_tool_calls)

        try:
            agent = create_agent(
                architecture, llm=llm, gateway=gateway,
                tool_descriptions=DESCRIPTIONS, max_rounds=12,
            )
            response = agent.run(task, config)
            report = {
                "architecture": architecture,
                "status": response.status,
                "answer": response.answer,
                "decisions": response.decisions,
            }
        except Exception as exc:
            # A provider or architecture failure must not prevent comparison
            # with the remaining architectures.
            report = {
                "architecture": architecture,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }

        # Show actual calls, not just the model's proposed plan. Do not emit
        # gateway latency, cache statistics, usage or other performance metrics.
        report["tool_calls"] = [
            {key: event[key] for key in ("tool", "arguments", "status", "error")
             if key in event}
            for event in gateway.events
        ]
        yield report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gpt-4o-mini")
    parser.add_argument("--architecture", choices=ARCHITECTURES)
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the shared question and tools without API calls")
    args = parser.parse_args()
    architectures = (args.architecture,) if args.architecture else ARCHITECTURES
    print(json.dumps({
        "model": args.model,
        "architectures": architectures,
        "question": QUESTION,
        "inputs": INPUTS,
        "tools": DESCRIPTIONS,
    }, indent=2), flush=True)
    if args.dry_run:
        return 0

    if not os.environ.get("OPENAI_API_KEY", "").strip():
        parser.error("Export OPENAI_API_KEY before running the live demo.")
    try:
        from langchain_openai import ChatOpenAI
    except ImportError:
        parser.error("Install the optional integrations and langchain-openai first.")

    # Function-calling structured output supports the existing agent schemas,
    # including arbitrary dictionaries of tool arguments. Set strict=False
    # because those schemas do not enforce a fixed set of argument keys.
    class DemoModel:
        def __init__(self, model):
            self.model = model

        def with_structured_output(self, schema):
            return self.model.with_structured_output(
                schema, method="function_calling", strict=False)

        def invoke(self, messages):
            return self.model.invoke(messages)

    llm = DemoModel(ChatOpenAI(model=args.model, temperature=0, timeout=60))
    failed = False
    for report in run_comparison(llm, architectures):
        print(json.dumps(report, indent=2, default=str), flush=True)
        failed = failed or report["status"] != "ok"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
