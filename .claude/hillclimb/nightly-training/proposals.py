"""Candidate setup proposal generation for the nightly search loop."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from config.nightly_training_constants import (
    ALL_COARSE_MODEL_CANDIDATES,
    ALL_CORE_BUILT_IN_TOOLS,
    BINARY_ABLATION_DIVISOR,
)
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
            each_hook for each_hook in incumbent.enabled_hooks if each_hook not in drop_hooks
        ),
        enabled_rules=tuple(
            each_rule for each_rule in incumbent.enabled_rules if each_rule not in drop_rules
        ),
        enabled_skills=tuple(
            each_skill
            for each_skill in incumbent.enabled_skills
            if each_skill not in drop_skills
        ),
        enabled_plugins=tuple(
            each_plugin
            for each_plugin in incumbent.enabled_plugins
            if each_plugin not in drop_plugins
        ),
    )


def _reaction_proposals(
    incumbent: SetupConfig, all_reactions: Sequence[ReactionHypothesis]
) -> list[Proposal]:
    proposals: list[Proposal] = []
    for each_reaction in all_reactions:
        candidate = _apply_reaction_to_setup(incumbent, each_reaction)
        if candidate.config_digest == incumbent.config_digest:
            continue
        proposals.append(
            Proposal(
                phase="reaction-hypothesis",
                hypothesis=each_reaction.note
                or f"Test user reaction {each_reaction.reaction_id}",
                setup=candidate,
            )
        )
    return proposals


def _coarse_proposals(incumbent: SetupConfig) -> list[Proposal]:
    proposals: list[Proposal] = []
    if incumbent.mcp_servers != "none" or incumbent.built_in_tools is None:
        proposals.append(
            Proposal(
                phase="coarse-tools",
                hypothesis="Disable MCP servers and restrict built-in tools to core coding tools to cut fixed prompt prefix cost",
                setup=replace(
                    incumbent,
                    name="prune-tools-no-mcp",
                    built_in_tools=ALL_CORE_BUILT_IN_TOOLS,
                    mcp_servers="none",
                ),
            )
        )
    for each_model, each_effort in ALL_COARSE_MODEL_CANDIDATES:
        if incumbent.model == each_model and incumbent.reasoning_effort == each_effort:
            continue
        proposals.append(
            Proposal(
                phase="coarse-model",
                hypothesis=f"Switch to {each_model} at {each_effort} effort to test tasks_per_dollar",
                setup=replace(
                    incumbent,
                    name=f"{each_model}-{each_effort}",
                    model=each_model,
                    reasoning_effort=each_effort,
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
    return proposals


def _binary_group_ablation(
    incumbent: SetupConfig,
    kind: str,
    field_name: str,
    all_group: tuple[str, ...],
) -> list[Proposal]:
    if len(all_group) > 1:
        half = len(all_group) // BINARY_ABLATION_DIVISOR
        first_half = all_group[:half]
        second_half = all_group[half:]
        return [
            Proposal(
                phase=f"ablation-{kind}-split",
                hypothesis=f"Drop first half of {kind}s ({len(first_half)} entries) via binary ablation",
                setup=replace(
                    incumbent,
                    name=f"drop-{kind}s-first-half",
                    **{field_name: second_half},
                ),
            ),
            Proposal(
                phase=f"ablation-{kind}-split",
                hypothesis=f"Drop second half of {kind}s ({len(second_half)} entries) via binary ablation",
                setup=replace(
                    incumbent,
                    name=f"drop-{kind}s-second-half",
                    **{field_name: first_half},
                ),
            ),
        ]
    if len(all_group) == 1:
        return [
            Proposal(
                phase=f"ablation-{kind}-single",
                hypothesis=f"Drop single {kind} {all_group[0]} to verify it earns positive value",
                setup=replace(
                    incumbent,
                    name=f"drop-{kind}-{all_group[0]}",
                    **{field_name: ()},
                ),
            )
        ]
    return []


def _ablation_proposals(incumbent: SetupConfig) -> list[Proposal]:
    proposals: list[Proposal] = []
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
    for each_kind, each_field_name, each_group in (
        ("hook", "enabled_hooks", incumbent.enabled_hooks),
        ("rule", "enabled_rules", incumbent.enabled_rules),
        ("skill", "enabled_skills", incumbent.enabled_skills),
    ):
        proposals.extend(
            _binary_group_ablation(incumbent, each_kind, each_field_name, each_group)
        )
    return proposals


def generate_search_proposals(
    incumbent: SetupConfig,
    all_reactions: Sequence[ReactionHypothesis] = (),
) -> list[Proposal]:
    """Generate ordered search and ablation proposals from the current incumbent setup.

    Args:
        incumbent: Current best SetupConfig.
        all_reactions: Stored reaction hypotheses prioritized before coarse search.

    Returns:
        Ordered list of candidate Proposal records.
    """
    return [
        *_reaction_proposals(incumbent, all_reactions),
        *_coarse_proposals(incumbent),
        *_ablation_proposals(incumbent),
    ]
