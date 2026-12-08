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


def released(ctx, slug, tags) -> None:
    """SLUG's releases, one for each tag. A release names a commit, so a repository that has
    one holds a README at least: GitHub makes no release in an empty repository."""
    built = world(ctx, slug)
    built["releases"] = [{"tag": tag} for tag in tags]
    if tags:
        built.setdefault("files", {}).setdefault("README.md", f"# {slug.split('/')[-1]}\n")


def recorded(ctx, slug, then) -> None:
    """Call `then(name)` once `slug` is declared, with the name the code under test calls it:
    the same replaying, the test org's recording. For a stand-in the code reaches by that name
    (a local git remote, say)."""
    world(ctx, slug)
    ctx.github_after = [*getattr(ctx, "github_after", []), (slug, then)]


def written(ctx, slug) -> None:
    """SLUG is what the test org can't hold (a private repository with rulesets, another plan, a
    personal account): no world is declared for it, and the scenario's cassette, written by hand,
    alone answers for it, by its own name in both modes."""
    world(ctx, slug)
    ctx.github_written = {*getattr(ctx, "github_written", set()), slug}


def usually(ctx, **settings) -> None:
    """Settings each public repository of the scenario has unless a Given says otherwise: what
    a feature takes for granted that a new repository in the test org lacks."""
    ctx.github_usual = {**getattr(ctx, "github_usual", {}), **settings}


def declare_worlds(ctx, request) -> None:
    """Declare each repository the Givens built, once, before the first When, each public one
    with the scenario's usual settings (`usually`) where its Givens set none."""
    unmade = set(getattr(ctx, "github_written", set()))
    if getattr(getattr(ctx, "tape", None), "written", False):
        unmade |= set(worlds(ctx))  # a cassette written by hand answers for every one of them
    usual = getattr(ctx, "github_usual", {})
    for slug, built in worlds(ctx).items():
        settings = built.setdefault("settings", {})
        if settings.get("visibility", "public") == "public":
            for key, value in usual.items():
                settings.setdefault(key, value)
        if slug not in unmade:
            declare(ctx, slug, built, request)
    ctx.github_worlds = {}
    for slug, then in getattr(ctx, "github_after", []):
        then(slug if slug in unmade else repositories(ctx)[slug].recorded)
    ctx.github_after = []
