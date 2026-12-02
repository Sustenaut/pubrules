"""A scenario's GitHub repositories, built up by its Givens and declared before its first When
(integrations.testing.github's `declare`): for steps that each add one part of a world, where a
scenario's docstring would repeat what the step's words already say."""

from __future__ import annotations

from integrations.testing.github import declare, repositories


def worlds(ctx) -> dict:
    """The scenario's GitHub repositories, by name, as its Givens have built them so far."""
    if getattr(ctx, "github_worlds", None) is None:
        ctx.github_worlds = {}
    return ctx.github_worlds


def world(ctx, slug) -> dict:
    """One repository's world, public unless a step says otherwise: GitHub's free plan has no
    rulesets on a private repository."""
    return worlds(ctx).setdefault(slug, {"settings": {"visibility": "public"}})


def recorded(ctx, slug, then) -> None:
    """Call `then(name)` once `slug` is declared, with the name the code under test calls it:
    the same replaying, the test org's recording. For a stand-in the code reaches by that name
    (a local git remote, say)."""
    world(ctx, slug)
    ctx.github_after = [*getattr(ctx, "github_after", []), (slug, then)]


def declare_worlds(ctx, request) -> None:
    """Declare each repository the Givens built, once, before the first When."""
    for slug, built in worlds(ctx).items():
        declare(ctx, slug, built, request)
    ctx.github_worlds = {}
    for slug, then in getattr(ctx, "github_after", []):
        then(repositories(ctx)[slug].recorded)
    ctx.github_after = []
