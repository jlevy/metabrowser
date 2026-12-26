"""The shape of every model a provider store keeps, and the digest of them in its id.

A build keeps a repository's GitHub data in the store its provider format's id names
(:mod:`metabrowser.builtin_plugins.github.provider_format`), and that id is made only of
literals this repository's source spells, so that nothing a dependency renders can move
it. A model's shape is not such a literal: it is what its classes say once Pydantic has
read them. So the id holds a digest of the shapes, ``PROVIDER_SHAPES``, and this module
keeps that literal true. It reads every model a store keeps, says what each admits, and
fails when the digest of that is not the one the id is made from. A model that changes
shape then moves the id by one pasted line, and two branches that change a model
differently get two ids, where two that each raised a version number by one would share
a store.

The reading is this module's own, of what Pydantic documents about a model's fields and
what ``typing`` says of a type. A JSON Schema is not read: releases of Pydantic word one
model's schema differently, and a digest of the wording would move on an upgrade.
Spellings that mean one thing read as one: ``X | None`` and ``Optional[X]``, a type and
an alias of it, a constraint on a field and the same one inside ``Annotated``, a
``StringConstraints`` and its parts, and fields in any order.

The digest follows what a store's bytes depend on and nothing else. A model is told from
another by its shape, never its name, so renaming a model or moving it to another module
moves no id; ``tests/golden/github-provider-shapes.txt`` shows the same shapes by name,
for a reader. Two things are outside what this reads, and are said here so that nobody
takes the digest for more than it is:

- A validator's body. A validator is named, so adding, removing, or renaming one moves
  the digest, and an edit inside one does not.
- A record a module builds by hand around a model, such as the one a repository's
  activity is kept in. Only the version that record declares reaches the id, through the
  gate in ``tests/test_github_provider_format.py``.

Anything else a kept model says that this module does not know how to read is refused by
name (:class:`Unread`), never skipped, so a construct that arrives is a decision.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import importlib
import pkgutil
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from types import UnionType
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    Optional,
    TypeAliasType,
    Union,
    get_args,
    get_origin,
)

import pytest
from annotated_types import Ge, MaxLen, MinLen
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    create_model,
    field_validator,
    model_validator,
)
from pydantic.fields import FieldInfo

from metabrowser.builtin_plugins import github
from metabrowser.builtin_plugins.github import provider_format
from tests.golden_harness import check_golden

PLUGIN: Final = github.__name__
GOLDEN: Final = "github-provider-shapes.txt"

type Model = type[BaseModel]

# Every model a provider store keeps as JSON, and what it is kept as. A model one of
# these holds is kept with it and is not listed.
_KEPT: Final[dict[str, str]] = {
    "activity.RepoActivityPayload": "a repository's activity, in its record",
    "contributors.ContributorProfile": "a contributor's profile row",
    "contributors._ContributorsRefreshOp": "the outcome of a contributors refresh",
    "issue_catalog.IssueCatalogState": "the issues catalog's checkpoint",
    "issue_list.IssueListRow": "an issue's row in the list",
    "issue_record.IssueRecord": "an issue's record, a payload",
    "issue_timeline._StoredIssueTimeline": "an issue's timeline, a payload",
    "provider_seed.StoreBirth": "the record that a store was reset, format.json",
    "pull_catalog.CatalogRefreshTiming": "how long a list refresh took",
    "pull_catalog.CatalogState": "the catalog's checkpoint",
    "pull_catalog.CatalogVacuumRecord": "when the catalog was last compacted",
    "pull_commits.PullCommitList": "a pull request's commits, a payload",
    "pull_core_cache.CachedCore": "a pull request's prepared core, a payload",
    "pull_core_cache.CachedCoreFailure": "the last failure to prepare cores",
    "pull_labels.LabelCache": "a repository's labels, a payload",
    "pull_list.PullFileList": "a pull request's changed files, a payload",
    "pull_list.PullListRow": "a pull request's row in the list",
    "pull_record.PullRecord": "a pull request's record, a payload",
    "pull_record.PullRefreshStamp": "the outcome of a refresh, beside what it refreshed",
    "pull_record.PullRefreshTiming": "how long a pull request's refresh took",
    "pull_snapshot_cache.SnapshotBinding": "a pull request's kept snapshots",
    "pull_stack_retained.RetainedStackPair": "a stack's kept snapshots",
    "pull_stacks.StackCache": "a repository's stacks, a payload",
    "pull_status.PullChecks": "a pull request's checks, a payload",
    "pull_status.PullStatus": "a pull request's status row",
    "pull_status_scan.ScanStamp": "the outcome of a status scan",
    "pull_status_store.CheckProbes": "what a pull request's checks were asked",
    "pull_status_store.StatusOutcome": "the outcome of a status refresh",
    "pull_timeline._StoredTimeline": "a pull request's timeline, a payload",
    "releases.RepoReleasesBlob": "a repository's releases, a payload",
    "repo_metadata.ReleaseNotesBlob": "a release's notes, a payload",
    "repo_metadata.RepoMetadataPayload": "a repository's metadata row",
}
# Models of the plugin that no provider store keeps, and why not.
_NOT_KEPT: Final[dict[str, str]] = {
    "guided_review.Collection": "read from a pull request's description for each answer",
    "guided_review.CollectionComparison": "part of a guide, which is read for each answer",
    "guided_review.CollectionGroup": "part of a guide, which is read for each answer",
    "guided_review.CollectionItem": "part of a guide, which is read for each answer",
    "guided_review.CollectionReference": "part of a guide, which is read for each answer",
    "issue_list.IssueSummary": "what an issues list answers with, made from a kept row",
    "issue_timeline.IssueTimelineRequest": "the body of a request",
    "pull_list.PullRequestSummary": "what a list answers with, made from a kept row",
    "pull_manifest._ManifestRecord": (
        "kept in the manifest bank beside a repository store, which is no provider store "
        "and which clearing a repository's GitHub data leaves"
    ),
    "pull_readiness.Readiness": "worked out from a status and its checks for each answer",
    "pull_readiness.Requirement": "part of a readiness, which is worked out for each answer",
    "pull_timeline.TimelineRequest": "the body of a request",
}

# What a model's configuration says that none of its stored bytes depend on: whether an
# instance can be assigned to, and the prose and annotations of a JSON Schema.
_NOT_DATA: Final = frozenset({"frozen", "json_schema_extra", "title"})
# The constraints Pydantic documents for ``Field`` and ``StringConstraints``, by the
# attribute each is held as, however a release groups them.
_CONSTRAINTS: Final = frozenset(
    {
        "allow_inf_nan",
        "decimal_places",
        "ge",
        "gt",
        "le",
        "lt",
        "max_digits",
        "max_length",
        "min_length",
        "multiple_of",
        "pattern",
        "strict",
        "strip_whitespace",
        "to_lower",
        "to_upper",
    }
)
# What a field can say of itself that no kept model does. One that did would write or
# admit other bytes, so it is refused until it is read.
_NOT_SAID_OF_A_FIELD: Final = ("alias", "validation_alias", "serialization_alias", "exclude")
# The types a kept model's values end in.
_LEAVES: Final[dict[object, str]] = {
    str: "str",
    int: "int",
    bool: "bool",
    type(None): "none",
    AwareDatetime: "datetime with a zone",
}
_CONTAINERS: Final = (tuple, list, dict, set, frozenset)


class Unread(AssertionError):
    """A kept model says something this module does not know how to read."""


class _Unknown(Exception):
    """What it is that is not read, before the model that says it is known."""


def name_of(model: Model) -> str:
    """``<module>.<class>``, with the module given from the plugin when it is inside it."""

    return f"{model.__module__.removeprefix(PLUGIN + '.')}.{model.__qualname__}"


def _value(value: object) -> str:
    """A default, a constraint's value, or a ``Literal``'s, as Python writes it."""

    if value is None or isinstance(value, (bool, int, str)):
        return repr(value)
    if isinstance(value, tuple):
        return f"({', '.join(_value(item) for item in value)})"  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    raise _Unknown(f"a value of {type(value).__name__}, {value!r}")


def _peel(annotation: object) -> tuple[object, list[object]]:
    """*annotation* without its aliases and its ``Annotated``, and what those said of it.

    In the order it applies: what an alias says comes before what is said of the alias.
    """

    said: list[object] = []
    while True:
        if isinstance(annotation, TypeAliasType):
            annotation = annotation.__value__
        elif get_origin(annotation) is Annotated:
            said[:0] = annotation.__metadata__  # pyright: ignore[reportAttributeAccessIssue]
            annotation = annotation.__origin__  # pyright: ignore[reportAttributeAccessIssue]
        else:
            return annotation, said


def _called(function: object) -> str:
    """A check's function by name, with what a ``partial`` gives it."""

    if isinstance(function, functools.partial):
        given = [_value(argument) for argument in function.args]
        given += [f"{name}={_value(value)}" for name, value in sorted(function.keywords.items())]
        return f"{_called(function.func)}({', '.join(given)})"
    name: object = getattr(function, "__name__", None)
    if not isinstance(name, str) or name == "<lambda>":
        raise _Unknown(f"a check by a function with no name, {function!r}")
    return name


def _attributes(item: object) -> dict[str, object]:
    if dataclasses.is_dataclass(item) and not isinstance(item, type):
        return {field.name: getattr(item, field.name) for field in dataclasses.fields(item)}
    if hasattr(item, "__dict__"):
        return dict(vars(item))
    raise _Unknown(f"what {type(item).__name__} says of a value")


def _said(metadata: Iterable[object]) -> str:
    """What *metadata* constrains, as ``{name=value, …; check, …}``, or nothing.

    Constraints are gathered by name from whatever object holds them, so one release's
    ``MaxLen`` and another's general metadata read the same; checks keep their order.
    """

    constraints: dict[str, str] = {}
    checks: list[str] = []

    def take(item: object) -> None:
        if isinstance(item, FieldInfo):
            checks.extend(_what_a_field_says(item))
            for inner in item.metadata:
                take(inner)
            return
        function = getattr(item, "func", None)
        if callable(function):
            checks.append(f"{type(item).__name__} {_called(function)}")
            return
        for name, value in _attributes(item).items():
            if value is None:
                continue
            if name not in _CONSTRAINTS:
                raise _Unknown(f"{type(item).__name__}.{name} = {value!r}")
            written = _value(value.pattern if isinstance(value, re.Pattern) else value)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
            if constraints.setdefault(name, written) != written:
                raise _Unknown(f"{name} given twice, as {constraints[name]} and as {written}")

    for item in metadata:
        take(item)
    parts = [", ".join(f"{name}={constraints[name]}" for name in sorted(constraints))]
    parts += ["; ".join(checks)] if checks else []
    return f" {{{'; '.join(part for part in parts if part)}}}" if constraints or checks else ""


def _what_a_field_says(field: FieldInfo) -> list[str]:
    """What *field* says beyond its type, its constraints, and its default.

    Which member of a union a named field picks, and that a value is sometimes left out
    of what is written: the function that decides when is not read, as no check's is.
    """

    for attribute in _NOT_SAID_OF_A_FIELD:
        if getattr(field, attribute, None) is not None:
            raise _Unknown(f"a field's {attribute}, {getattr(field, attribute)!r}")
    says: list[str] = []
    discriminator: object = getattr(field, "discriminator", None)
    if isinstance(discriminator, str):
        says.append(f"told apart by {discriminator}")
    elif discriminator is not None:
        raise _Unknown(f"a discriminator that is no field's name, {discriminator!r}")
    if getattr(field, "exclude_if", None) is not None:
        says.append("left out of what is written when its exclude_if says so")
    return says


def _shape(annotation: object, more: Iterable[object], refer: Callable[[Model], str]) -> str:
    """The type *annotation* names with everything said of it, *more* included."""

    bare, inside = _peel(annotation)
    said = _said([*inside, *more])
    origin = get_origin(bare)
    if origin in (Union, UnionType):
        shape = " | ".join(_shape(member, (), refer) for member in get_args(bare))
        return f"({shape}){said}" if said else shape
    if origin is Literal:
        shape = f"literal[{', '.join(_value(value) for value in get_args(bare))}]"
    elif origin in _CONTAINERS:
        members = (
            "..." if member is Ellipsis else _shape(member, (), refer) for member in get_args(bare)
        )
        shape = f"{origin.__name__}[{', '.join(members)}]"
    elif isinstance(bare, type) and issubclass(bare, BaseModel):
        shape = refer(bare)
    elif bare in _LEAVES:
        shape = _LEAVES[bare]
    else:
        raise _Unknown(f"the type {bare!r}")
    return shape + said


def _checks(model: Model) -> list[str]:
    """The validators *model* declares, by kind, mode, name, and the fields they check."""

    declared: Any = model.__pydantic_decorators__
    for kind in (
        "computed_fields",
        "field_serializers",
        "model_serializers",
        "validators",
        "root_validators",
    ):
        if getattr(declared, kind):
            raise _Unknown(f"its {kind.replace('_', ' ')}, {sorted(getattr(declared, kind))}")
    checks = [
        f"checked {found.info.mode} by {name} on {', '.join(found.info.fields)}"
        for name, found in declared.field_validators.items()
    ]
    checks += [
        f"checked {found.info.mode} by {name}" for name, found in declared.model_validators.items()
    ]
    return sorted(checks)


def lines_of(model: Model, refer: Callable[[Model], str]) -> list[str]:
    """What *model* admits and writes, one line a fact, with *refer* naming a model it holds."""

    try:
        lines: list[str] = []
        config = {key: value for key, value in model.model_config.items() if key not in _NOT_DATA}
        if config:
            lines.append(
                "config " + ", ".join(f"{key}={_value(config[key])}" for key in sorted(config))
            )
        for name, field in sorted(model.model_fields.items()):
            shape = _shape(field.annotation, (field,), refer)
            if field.default_factory is not None:
                shape += " = (made when absent)"
            elif not field.is_required():
                shape += f" = {_value(field.default)}"
            lines.append(f"{name}: {shape}")
        return lines + _checks(model)
    except _Unknown as unknown:
        raise Unread(
            f"{name_of(model)} says something the shapes cannot read: {unknown}. Teach "
            "tests/test_github_provider_shapes.py to read it, so that a change to it moves "
            "the provider format's id."
        ) from unknown


def digests(models: Iterable[Model]) -> dict[Model, str]:
    """The digest of each of *models* and of every model one of them holds.

    A model's digest is of its lines with each model it holds given as that one's
    digest, so no name is in it.
    """

    done: dict[Model, str] = {}
    reading: list[Model] = []

    def digest(model: Model) -> str:
        if model in done:
            return done[model]
        if model in reading:
            raise Unread(f"{name_of(model)} holds itself, which no digest here is defined for")
        reading.append(model)
        lines = lines_of(model, digest)
        reading.pop()
        done[model] = hashlib.sha256("\n".join(lines).encode()).hexdigest()
        return done[model]

    for model in models:
        digest(model)
    return done


def shapes_digest(kept: Iterable[Model]) -> str:
    """One digest of the shapes of *kept* and all they hold, whatever their order or names."""

    kept = list(kept)
    found = digests(kept)
    return hashlib.sha256("\n".join(sorted(found[model] for model in kept)).encode()).hexdigest()


def document(kept: Mapping[Model, str]) -> str:
    """The shapes as a reader meets them: what is kept, then every model by name."""

    lines = [
        "The shape of every model a provider store keeps, as",
        "tests/test_github_provider_shapes.py reads them. The digest is PROVIDER_SHAPES in",
        "src/metabrowser/builtin_plugins/github/provider_format.py, an input of the",
        "provider format's id: a store is shared only by builds with these shapes.",
        "",
        f"shapes {shapes_digest(kept)}",
        "",
        "Kept, each with every model it holds:",
        "",
        *(f"  {name_of(model)}: {kept[model]}" for model in sorted(kept, key=name_of)),
    ]
    for model in sorted(digests(kept), key=name_of):
        lines += ["", name_of(model), *(f"  {line}" for line in lines_of(model, name_of))]
    return "\n".join(lines) + "\n"


def _subclasses(model: Model) -> Iterator[Model]:
    for found in model.__subclasses__():
        yield found
        yield from _subclasses(found)


def plugin_models() -> dict[str, Model]:
    """Every model a module of the plugin defines, by :func:`name_of`."""

    for module in pkgutil.walk_packages(github.__path__, PLUGIN + "."):
        importlib.import_module(module.name)
    return {
        name_of(model): model
        for model in _subclasses(BaseModel)
        if model.__module__.startswith(PLUGIN + ".") and "<locals>" not in model.__qualname__
    }


def unaccounted(
    models: Mapping[str, Model], kept: Mapping[str, str], not_kept: Mapping[str, str]
) -> list[str]:
    """Which of *models* nothing accounts for, and which entry accounts for nothing.

    A model is accounted for when a store keeps it, when a kept model holds it, or when
    *not_kept* says why no store does. A model with no field of its own keeps nothing.
    """

    found = [
        f"{name} is listed as kept, and the plugin defines no such model"
        for name in sorted(set(kept) - set(models))
    ]
    found += [
        f"{name} is listed as not kept, and the plugin defines no such model"
        for name in sorted(set(not_kept) - set(models))
    ]
    names = {model: name for name, model in models.items()}
    reached = digests(models[name] for name in kept if name in models)
    held = {names[model] for model in reached if model in names}
    found += [
        f"{name} is listed as not kept, and a kept model holds it"
        for name in sorted(set(not_kept) & held)
    ]
    found += [
        f"{name} is a model nothing accounts for: list it as kept if a provider store "
        "keeps it, and as not kept, with the reason, if none does"
        for name, model in sorted(models.items())
        if model.model_fields and name not in held and name not in not_kept
    ]
    return found


def _kept() -> dict[Model, str]:
    models = plugin_models()
    return {models[name]: where for name, where in _KEPT.items()}


def test_every_model_of_the_plugin_is_kept_or_said_not_to_be() -> None:
    """A model a store keeps that nobody listed is a shape the id does not follow."""

    assert unaccounted(plugin_models(), _KEPT, _NOT_KEPT) == []


def test_the_shapes_are_the_ones_the_provider_format_names() -> None:
    """A changed shape with an unchanged id is two builds disagreeing inside one store."""

    digest = shapes_digest(_kept())
    assert digest == provider_format.PROVIDER_SHAPES, (
        "A model a provider store keeps changed shape, or one was added or removed. Set "
        f'PROVIDER_SHAPES in provider_format.py to "{digest}" and record the shapes with '
        f"`make golden-update ONLY=tests/{__name__.rpartition('.')[2]}.py`. The id then "
        "moves, so this build keeps its data in a store of its own and brings over what "
        "an earlier one kept. If no shape was meant to change, the reading of one did: "
        "make it read as before, because a pasted digest moves every reader's store."
    )


def test_golden_provider_shapes() -> None:
    check_golden(GOLDEN, document(_kept()))


# ── The reading ─────────────────────────────────────────────────


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Part(_Strict):
    name: str


type _Name = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class _Thing(_Strict):
    schema_version: Literal[1] = 1
    name: _Name
    count: int = Field(default=0, ge=0)
    part: _Part | None = None
    parts: tuple[_Part, ...] = ()
    labels: dict[str, tuple[int, bool]] = Field(default_factory=dict)


def _one(model: Model) -> str:
    return shapes_digest([model])


class _PartAgain(BaseModel):
    model_config = ConfigDict(frozen=False, extra="forbid", title="Words about it")
    name: str


class _ThingAgain(BaseModel):
    """The same thing under another name, in another order, with other words."""

    model_config = ConfigDict(extra="forbid")
    labels: dict[str, tuple[int, bool]] = Field(default_factory=lambda: {})
    parts: tuple[_PartAgain, ...] = ()
    part: Optional[_PartAgain] = None  # noqa: UP045
    count: Annotated[int, Ge(0)] = 0
    name: Annotated[str, MinLen(1)] = Field(max_length=40, description="What it is called.")
    schema_version: Literal[1] = 1


def test_one_shape_spelled_another_way_reads_the_same() -> None:
    """How a release of Pydantic or of Python holds a shape is not part of the shape."""

    assert _one(_ThingAgain) == _one(_Thing)
    assert _one(_PartAgain) == _one(_Part)


def _with(**fields: Any) -> Model:
    """``_Thing`` with each of *fields*, a type and a default, in place of or beside its own."""

    return create_model("Changed", __base__=_Thing, **fields)


class _Stricter(_Thing):
    model_config = ConfigDict(strict=True)


class _Looser(_Thing):
    model_config = ConfigDict(extra="ignore")


class _Checked(_Thing):
    @field_validator("name")
    @classmethod
    def _no_spaces(cls, value: str) -> str:
        return value


class _CheckedWhole(_Thing):
    @model_validator(mode="after")
    def _agrees(self) -> _CheckedWhole:
        return self


class _OtherPart(_Strict):
    name: str
    size: int = 0


def _is_lower(value: str) -> str:
    return value


_CHANGES: Final[dict[str, Callable[[], Model]]] = {
    "a field arrives": lambda: _with(added=(int, 0)),
    "a field becomes required": lambda: _with(count=(int, ...)),
    "a field becomes optional": lambda: _with(name=(_Name | None, None)),
    "a field's type changes": lambda: _with(count=(str, "0")),
    "a default changes": lambda: _with(count=(Annotated[int, Ge(0)], 1)),
    "a bound changes": lambda: _with(count=(Annotated[int, Ge(1)], 0)),
    "a length changes": lambda: _with(name=(Annotated[str, MinLen(1), MaxLen(41)], ...)),
    "a pattern arrives": lambda: _with(
        name=(Annotated[_Name, StringConstraints(pattern="^a")], ...)
    ),
    "a check arrives on a type": lambda: _with(
        name=(Annotated[_Name, AfterValidator(_is_lower)], ...)
    ),
    "a version is admitted": lambda: _with(schema_version=(Literal[1, 2], 1)),
    "a version is raised": lambda: _with(schema_version=(Literal[2], 2)),
    "a held model changes": lambda: _with(part=(_OtherPart | None, None)),
    "a list's members change": lambda: _with(parts=(tuple[_OtherPart, ...], ())),
    "a mapping's values change": lambda: _with(
        labels=(dict[str, tuple[int, int]], Field(default_factory=dict))
    ),
    "values are no longer coerced": lambda: _Stricter,
    "unknown keys are admitted": lambda: _Looser,
    "a field is checked": lambda: _Checked,
    "the whole is checked": lambda: _CheckedWhole,
}


@pytest.mark.parametrize("change", sorted(_CHANGES))
def test_a_changed_shape_reads_differently(change: str) -> None:
    """Each is a way two builds could write or admit different bytes for one model."""

    assert _one(_CHANGES[change]()) != _one(_Thing)


def test_a_changed_model_changes_every_model_that_holds_it() -> None:
    def holder(held: Model) -> Model:
        inner = create_model("Inner", __base__=_Strict, things=(tuple[held, ...], ...))
        return create_model("Outer", __base__=_Strict, inner=(inner | None, None))

    assert _one(holder(_Thing)) == _one(holder(_ThingAgain))
    assert _one(holder(_Thing)) != _one(holder(_CHANGES["a bound changes"]()))


def test_the_digest_follows_which_models_are_kept_and_not_their_order() -> None:
    assert shapes_digest([_Thing, _Part]) == shapes_digest([_Part, _Thing])
    assert shapes_digest([_Thing, _Part]) != shapes_digest([_Thing])
    assert shapes_digest([_Part, _Part]) != shapes_digest([_Part])


class _Aliased(_Strict):
    name: str = Field(alias="called")


class _Computed(_Strict):
    name: str

    @computed_field
    @property
    def shout(self) -> str:
        return self.name.upper()


class _Floating(_Strict):
    ratio: float


class _Tagged(_Strict):
    name: Annotated[str, Field(json_schema_extra={"x": 1}), object()]


class _SelfHeld(_Strict):
    inside: _SelfHeld | None = None


@pytest.mark.parametrize(
    ("model", "named"),
    [
        (_Aliased, "a field's alias, 'called'"),
        (_Computed, "its computed fields, ['shout']"),
        (_Floating, "the type <class 'float'>"),
        (_Tagged, "what object says of a value"),
        (_SelfHeld, "holds itself"),
    ],
)
def test_what_the_reading_does_not_know_is_refused_by_name(model: Model, named: str) -> None:
    """A construct skipped is a shape the id would not follow."""

    with pytest.raises(Unread) as refused:
        shapes_digest([model])
    assert named in str(refused.value) and name_of(model) in str(refused.value)


# ── The gate ────────────────────────────────────────────────────


class _Empty(BaseModel):
    """A base that holds a configuration and no field."""


def test_the_gate_names_a_model_nothing_accounts_for_and_an_entry_for_nothing() -> None:
    models = {
        "things.Thing": _Thing,
        "things.Part": _Part,
        "things.Other": _OtherPart,
        "things.Base": _Empty,
    }
    assert (
        unaccounted(models, {"things.Thing": "a thing"}, {"things.Other": "made on request"}) == []
    )
    assert unaccounted(models, {"things.Thing": "a thing"}, {}) == [
        "things.Other is a model nothing accounts for: list it as kept if a provider store "
        "keeps it, and as not kept, with the reason, if none does"
    ]
    assert unaccounted(
        models,
        {"things.Thing": "a thing", "things.Gone": "a payload"},
        {
            "things.Other": "made on request",
            "things.Part": "made on request",
            "things.Left": "gone too",
        },
    ) == [
        "things.Gone is listed as kept, and the plugin defines no such model",
        "things.Left is listed as not kept, and the plugin defines no such model",
        "things.Part is listed as not kept, and a kept model holds it",
    ]
