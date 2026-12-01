
from dataclasses import dataclass

from framework.config.failure_policy import FailurePolicy


@dataclass(frozen=True)
class SourceSpec:
    """Registration object for a configuration source."""

    source: object
    failure_policy: FailurePolicy

    def __post_init__(self) -> None:
        if not callable(getattr(self.source, "get_config", None)):
            raise TypeError(
                "source must provide a callable get_config() method."
            )

        if not isinstance(self.failure_policy, FailurePolicy):
            raise TypeError(
                "failure_policy must be a FailurePolicy member."
            )
