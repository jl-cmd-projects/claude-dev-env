"""Candidate setup proposal generation for the nightly search loop."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from models import ReactionHypothesis, SetupConfig


@dataclass(frozen=True)
class Proposal:
    """One candidate setup change and the hypothesis behind it."""

    phase: str
    hypothesis: str
    setup: SetupConfig
    baseline: SetupConfig | None = None


def _apply_reaction_to_setup(
    incumbent: SetupConfig, reaction: ReactionHypothesis
) -> SetupConfig:
    drop_hooks = set(reaction.drop_hooks)
    drop_rules = set(reaction.drop_rules)
    drop_skills = set(reaction.drop_skills)
    drop_plugins = set(reaction.drop_plugins)
    return replace(
        incumbent,
        name=f"reaction-{reaction.reaction_id}",
        model=reaction.model if reaction.model is not None else incumbent.model,
        reasoning_effort=(
            reaction.reasoning_effort
            if reaction.reasoning_effort is not None
            else incumbent.reasoning_effort
        ),
        enabled_hooks=tuple(
            item for item in incumbent.enabled_hooks if item not in drop_hooks
        ),
        enabled_rules=tuple(
            item for item in incumbent.enabled_rules if item not in drop_rules
        ),
        enabled_skills=tuple(
            item for item in incumbent.enabled_skills if item not in drop_skills
        ),
        enabled_plugins=tuple(
            item for item in incumbent.enabled_plugins if item not in drop_plugins
        ),
    )


def generate_search_proposals(
    incumbent: SetupConfig,
    reactions: Sequence[ReactionHypothesis] = (),
) -> list[Proposal]:
    """Generate ordered search and ablation proposals from the current incumbent setup."""
    proposals: list[Proposal] = []

    for reaction in reactions:
        candidate = _apply_reaction_to_setup(incumbent, reaction)
        if candidate.config_digest == incumbent.config_digest:
            continue
        proposals.append(
            Proposal(
                phase="reaction-hypothesis",
                hypothesis=reaction.note
                or f"Test user reaction {reaction.reaction_id}",
                setup=candidate,
            )
        )

    if incumbent.mcp_servers != "none" or incumbent.built_in_tools is None:
        proposals.append(
            Proposal(
                phase="coarse-tools",
                hypothesis="Disable MCP servers and restrict built-in tools to core coding tools to cut fixed prompt prefix cost",
                setup=replace(
                    incumbent,
                    name="prune-tools-no-mcp",
                    built_in_tools=("Read", "Edit", "Write", "Glob", "Grep", "Bash"),
                    mcp_servers="none",
                ),
            )
        )

    for model, effort in (
        ("sonnet", "medium"),
        ("sonnet", "high"),
        ("haiku", "high"),
        ("opus", "medium"),
    ):
        if incumbent.model == model and incumbent.reasoning_effort == effort:
            continue
        proposals.append(
            Proposal(
                phase="coarse-model",
                hypothesis=f"Switch to {model} at {effort} effort to test tasks per plan dollar",
                setup=replace(
                    incumbent,
                    name=f"{model}-{effort}",
                    model=model,
                    reasoning_effort=effort,
                ),
            )
        )

    if "lean-start" not in incumbent.enabled_plugins:
        proposals.append(
            Proposal(
                phase="coarse-plugins",
                hypothesis="Enable lean-start plugin to shorten skill listings and defer rarely used tools",
                setup=replace(
                    incumbent,
                    name="enable-lean-start",
                    enabled_plugins=tuple(
                        sorted((*incumbent.enabled_plugins, "lean-start"))
                    ),
                ),
            )
        )

    if incumbent.enabled_skills:
        proposals.append(
            Proposal(
                phase="ablation-skills",
                hypothesis="Remove all skills to test whether skill catalog tokens earn their cost",
                setup=replace(incumbent, name="drop-all-skills", enabled_skills=()),
            )
        )
    if incumbent.enabled_rules:
        proposals.append(
            Proposal(
                phase="ablation-rules",
                hypothesis="Remove all rules to test whether rule instructions earn their cost",
                setup=replace(incumbent, name="drop-all-rules", enabled_rules=()),
            )
        )
    if incumbent.enabled_hooks:
        proposals.append(
            Proposal(
                phase="ablation-hooks",
                hypothesis="Remove all hooks to test whether hook overhead earns its cost",
                setup=replace(incumbent, name="drop-all-hooks", enabled_hooks=()),
            )
        )

    for kind, field_name, items in (
        ("hook", "enabled_hooks", incumbent.enabled_hooks),
        ("rule", "enabled_rules", incumbent.enabled_rules),
        ("skill", "enabled_skills", incumbent.enabled_skills),
    ):
        if len(items) > 1:
            half = len(items) // 2
            first_half = items[:half]
            second_half = items[half:]
            proposals.append(
                Proposal(
                    phase=f"ablation-{kind}-split",
                    hypothesis=f"Drop first half of {kind}s ({len(first_half)} items) via binary ablation",
                    setup=replace(
                        incumbent,
                        name=f"drop-{kind}s-first-half",
                        **{field_name: second_half},
                    ),
                )
            )
            proposals.append(
                Proposal(
                    phase=f"ablation-{kind}-split",
                    hypothesis=f"Drop second half of {kind}s ({len(second_half)} items) via binary ablation",
                    setup=replace(
                        incumbent,
                        name=f"drop-{kind}s-second-half",
                        **{field_name: first_half},
                    ),
                )
            )
        elif len(items) == 1:
            proposals.append(
                Proposal(
                    phase=f"ablation-{kind}-single",
                    hypothesis=f"Drop single {kind} {items[0]} to verify it earns positive value",
                    setup=replace(
                        incumbent, name=f"drop-{kind}-{items[0]}", **{field_name: ()}
                    ),
                )
            )

    return proposals
