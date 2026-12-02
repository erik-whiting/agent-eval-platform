# Experimental agent architectures

Three provider-neutral orchestration strategies implement the existing
Runtime.run(AgentInput, Config) contract. Install the optional integrations
extra and your chosen LangChain provider package. Supply a chat model that
supports with_structured_output and invoke.

    from agent_eval.agents import create_agent
    # llm: configured LangChain chat model
    # gateway: existing ToolGateway populated with ToolSpec objects
    # task: AgentInput; config: Config
    gateway.begin_task(allowed_tool_names, config.max_tool_calls)
    agent = create_agent("dynamic_dag", llm=llm, gateway=gateway)
    response = agent.run(task, config)

The caller initializes the gateway for each task, including cache policy.
Knowledge retrieval is an ordinary tool if registered and allowed.
Tool descriptions can be supplied as a mapping from tool name to description.
Use the same model, gateway configuration and descriptions for comparisons.

- ReAct: incremental structured action/observation loop.
- Plan-and-Execute: ordered subtasks, ReAct execution, adaptive replanning.
- Dynamic DAG: generated dependencies, validation, topological scheduling,
  output references, and replanning. Serial execution for gateway safety.

These are standalone experimental runtimes, not yet wired into the existing
CLI/configuration registry. Outputs contain free-text answers rather than
the offline evaluator's task-specific answer schema; use appropriate
evaluators before collecting comparative results. Provider token/cost
accounting and parallel scheduling are not implemented.
