from dataclasses import dataclass
from typing import Any, List


@dataclass(frozen=True)
class VersionedSource:
    source: Any
    source_version: int
    supported_versions: List[int]

    def __post_init__(self):
        if not isinstance(self.source_version, int) or isinstance(
            self.source_version, bool
        ):
            raise ValueError("source_version must be an integer.")

        if (
            not isinstance(self.supported_versions, list)
            or not self.supported_versions
        ):
            raise ValueError(
                "supported_versions must be a non-empty list."
            )

        for version in self.supported_versions:
            if not isinstance(version, int) or isinstance(version, bool):
                raise ValueError(
                    f"Invalid supported version type: {type(version).__name__}."
                )

        if self.source_version not in self.supported_versions:
            raise ValueError(
                "source_version must be included in supported_versions."
            )

        object.__setattr__(
            self,
            "supported_versions",
            list(self.supported_versions),
        )
