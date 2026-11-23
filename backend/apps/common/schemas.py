"""Schema base classes for the API layer.

The frontend speaks camelCase and the ORM speaks snake_case. Rather than
maintain two names for every field, every schema derives from
:class:`CamelSchema`, which serialises with a camelCase alias and accepts
either form on input. The TypeScript interfaces in
``frontend/src/lib/types.ts`` are therefore the serialised shape with no
hand-written mapping in between — which is the point, because a hand-written
mapping is where a field quietly goes missing.
"""

from __future__ import annotations

from typing import Annotated, Any

from ninja import Router, Schema
from pydantic import ConfigDict, Field


def to_camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(word.capitalize() for word in rest)


class CamelSchema(Schema):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        ser_json_timedelta="float",
        # Serialise with the alias, always. django-ninja's `by_alias` defaults
        # to False per operation, so without this an alias generator affects
        # only what the API *accepts* and every response goes out in
        # snake_case — the one half of the contract nobody tests by hand.
        serialize_by_alias=True,
    )


class CamelRouter(Router):
    """The router every module uses. Two defaults, both of them about contracts.

    **camelCase responses.** django-ninja decides serialisation aliasing per
    operation and defaults it to ``False``, which would mean the alias
    generator on :class:`CamelSchema` governed only what the API accepts while
    every response went out in snake_case. That is the half of the contract no
    hand-written test notices and every frontend does. Defaulting it here
    keeps the two halves in step without 150 decorators repeating themselves —
    and an individual operation can still pass ``by_alias`` to override it.

    **Literal paths before parameterised ones.** django-ninja emits URL
    patterns in declaration order and Django resolves on first match, so
    ``/{case_id}`` declared above ``/search`` swallows it: the literal path is
    read as an id, and the request answers 404 — or 405 when the methods
    differ. That is a route silently unreachable, which no service-layer test
    can see, so the order is settled here rather than left to the order
    somebody happened to write the handlers in.
    """

    def add_api_operation(self, path, methods, view_func, *, by_alias=None, **kwargs):  # type: ignore[no-untyped-def]
        result = super().add_api_operation(
            path,
            methods,
            view_func,
            by_alias=True if by_alias is None else by_alias,
            **kwargs,
        )
        self._order_paths()
        return result

    def _order_paths(self) -> None:
        """Re-sort registered paths so a literal segment always wins.

        The key marks each segment 0 for a literal and 1 for a parameter, so
        comparing two paths compares them segment by segment with literals
        first. The sort is stable, so paths that cannot shadow each other keep
        the order they were written in — which is the order the OpenAPI
        document lists them in, and that order is for a reader.
        """

        def key(path: str) -> tuple[int, ...]:
            return tuple(
                1 if segment.startswith("{") else 0
                for segment in path.strip("/").split("/")
                if segment
            )

        ordered = sorted(self.path_operations.items(), key=lambda item: key(item[0]))
        self.path_operations = dict(ordered)


class Page[T](CamelSchema):
    """A page of results.

    Total is always returned: the data tables in the console show "showing N
    of M", and a client that has to guess at the total paginates badly.
    """

    items: list[T]
    total: int
    limit: int
    offset: int


class Ok(CamelSchema):
    ok: bool = True


class Created(CamelSchema):
    id: str


class ErrorDetail(CamelSchema):
    """The error envelope every non-2xx response uses.

    ``code`` is for the client to branch on and is stable; ``message`` and
    ``message_ar`` are for a person to read. Both languages are returned
    because the console renders whichever matches the active locale without a
    second round trip (FR-I18N-04).
    """

    code: str
    message: str
    message_ar: str = ""
    field: str | None = None
    detail: dict[str, Any] | None = None


Limit = Annotated[int, Field(ge=1, le=200)]
Offset = Annotated[int, Field(ge=0)]
