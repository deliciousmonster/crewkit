"""Builds a crew from a CrewConfig: one agent per (role, model) with its knowledge and tools. CrewAI is the
optional `crewkit[run]` extra, so it is imported when a crew is built, not at module load."""
from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from crewkit.crew.config import CrewConfig
from crewkit.inference import models
from crewkit.inference.llm import llm

if TYPE_CHECKING:
    from crewai import Agent, Crew


def built_in() -> dict:
    """The CrewAI tools every crew may bind; an unbuilt binding is skipped."""
    from crewai_tools import DirectoryReadTool, FileReadTool, FileWriterTool, ScrapeWebsiteTool

    return {c.__name__: c for c in (DirectoryReadTool, FileReadTool, FileWriterTool, ScrapeWebsiteTool)}


# Keys this layout adds to CrewAI's agent and task schemas, removed before CrewAI sees them.
AGENT_EXTRAS = ("tier", "model")
TASK_EXTRAS = ("agent", "tier", "model", "context", "track", "runtime", "gate")


def build_agent(cfg: CrewConfig, role: str, inputs: dict, model: str | None = None, registry=None) -> Agent:
    """`model`: a reference crewkit.inference.models resolves (default: the role's own)."""
    registry = {**built_in(), **(registry or {})}
    config = {k: v for k, v in cfg.agents[role].items() if k not in AGENT_EXTRAS}
    # Knowledge goes in as an input, since CrewAI reads a bare {name} in a backstory as a placeholder.
    inputs[f"knowledge_{role}"] = cfg.knowledge(role, inputs)
    config["backstory"] = config.get("backstory", "") + "\n\n{knowledge_" + role + "}"
    # CrewAI refuses a manager that holds tools; two capabilities binding one class give it once.
    classes = [] if role == cfg.manager else dict.fromkeys(b["class"] for b in cfg.tool_bindings(role) if b["class"] in registry)
    tools = [registry[name]() for name in classes]
    from crewai import Agent

    return Agent(config=config, llm=llm(cfg.models, model or models.for_role(cfg.models, cfg.agents, role).text, cfg.key_file), tools=tools)


def build_crew(cfg: CrewConfig, names: list[str], inputs: dict, registry=None, gates=None) -> Crew:
    from crewai import Crew, Process, Task

    if unknown := [n for n in names if n not in cfg.tasks]:
        raise SystemExit(f"unknown tasks: {', '.join(unknown)}")
    skipped = [n for n in names if cfg.tasks[n].get("runtime") == "claude_code"]
    for name in skipped:
        print(f"skipped {name}: runs under Claude Code only", file=sys.stderr)
    names = [n for n in names if n not in skipped]
    if not names:
        raise SystemExit("every task named runs under Claude Code only")
    workers: dict = {}
    built: dict = {}
    for name in names:
        spec = cfg.tasks[name]
        role = spec.get("agent")
        key = (role, models.for_task(cfg.models, cfg.agents, cfg.tasks, name).text) if role else None
        if key and key not in workers:
            workers[key] = build_agent(cfg, role, inputs, key[1], registry)
        # A task whose named context isn't in this run reads every earlier output instead, CrewAI's default.
        context = [built[n] for n in spec.get("context", []) if n in built]
        config = {k: v for k, v in spec.items() if k not in TASK_EXTRAS}
        extra = {"context": context} if context or not built else {}
        if spec.get("gate"):
            if spec["gate"] not in (gates or {}):
                raise SystemExit(f"task {name}: no gate {spec['gate']} registered")
            extra["guardrail"] = gates[spec["gate"]](inputs)
        built[name] = Task(config=config, agent=workers.get(key), name=name, **extra)
    hierarchical = cfg.crew.get("process") == "hierarchical"
    crew = Crew(
        agents=list(workers.values()),
        tasks=list(built.values()),
        process=Process.hierarchical if hierarchical else Process.sequential,
        manager_agent=build_agent(cfg, cfg.manager, inputs, registry=registry) if hierarchical and cfg.manager else None,
    )
    if hierarchical:
        # Kickoff fills placeholders in crew.agents only; the manager kept {request} literal on 2026-10-15.
        crew.manager_agent.interpolate_inputs(inputs)
        # The manager ran tasks with tools CrewAI copied onto it (2026-10-15); validation refills them, so clear here.
        for task in crew.tasks:
            object.__setattr__(task, "tools", [])
    return crew


def describe(crew: Crew) -> str:
    manager = crew.manager_agent
    lines = [f"manager {manager.role.strip()} on {manager.llm.model}"] if manager else []
    lines += [f"agent {a.role.strip()} on {a.llm.model}, tools {[t.name for t in a.tools]}" for a in crew.agents]
    lines += [f"task {t.name} -> {t.agent.role.strip() if t.agent else 'manager'}" for t in crew.tasks]
    return "\n".join(lines)
