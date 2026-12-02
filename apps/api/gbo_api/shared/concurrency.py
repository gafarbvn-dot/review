"""ETag / If-Match helpers based on each row's `row_version`."""

from __future__ import annotations

from typing import Annotated

from fastapi import Header

from gbo_api.shared.errors import ApiError

IfMatchHeader = Annotated[
    str | None,
    Header(
        alias="If-Match",
        description="ETag from a previous read; the update is rejected with 412 if the record changed.",
    ),
]


def etag(row_version: int) -> str:
    return f'"{row_version}"'


def check_if_match(if_match: str | None, current_version: int) -> None:
    if if_match is None:
        return
    candidates = {tag.strip().removeprefix("W/") for tag in if_match.split(",")}
    if "*" in candidates or etag(current_version) in candidates:
        return
    raise ApiError(
        412,
        "PRECONDITION_FAILED",
        "This record was changed by someone else. Reload it and try again.",
        details={"current_etag": etag(current_version)},
    )
