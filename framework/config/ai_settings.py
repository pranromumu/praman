
import re
from dataclasses import dataclass


_MAX_TIMEOUT_SECONDS = 300
_MAX_EVIDENCE_EVENTS = 100
_MAX_OUTPUT_TOKENS = 8192


@dataclass(frozen=True)
class AISettings:
    """Configuration for optional AI-assisted analysis."""

    ENABLED: bool = False
    PROVIDER: str = "openai"
    MODEL: str = ""
    TIMEOUT_SECONDS: int = 30
    MAX_EVIDENCE_EVENTS: int = 20
    MAX_OUTPUT_TOKENS: int = 1500
    ALLOW_EXTERNAL_DATA: bool = False

    def __post_init__(self) -> None:
        """Normalize and validate AI settings."""

        if isinstance(self.PROVIDER, str):
            object.__setattr__(
                self,
                "PROVIDER",
                self.PROVIDER.strip().lower(),
            )

        if isinstance(self.MODEL, str):
            object.__setattr__(
                self,
                "MODEL",
                self.MODEL.strip(),
            )

        self.validate()

    def get_validation_errors(self) -> list[str]:
        errors = []

        if not isinstance(self.ENABLED, bool):
            errors.append("ENABLED must be a boolean.")

        if not isinstance(self.PROVIDER, str) or not re.fullmatch(
            r"[a-z][a-z0-9_-]*",
            self.PROVIDER,
        ):
            errors.append(
                "PROVIDER must be a valid provider identifier."
            )

        if not isinstance(self.MODEL, str):
            errors.append("MODEL must be a string.")

        if self.ENABLED and not self.MODEL:
            errors.append(
                "MODEL must be configured when AI is enabled."
            )

        limits = (
            (
                "TIMEOUT_SECONDS",
                self.TIMEOUT_SECONDS,
                _MAX_TIMEOUT_SECONDS,
            ),
            (
                "MAX_EVIDENCE_EVENTS",
                self.MAX_EVIDENCE_EVENTS,
                _MAX_EVIDENCE_EVENTS,
            ),
            (
                "MAX_OUTPUT_TOKENS",
                self.MAX_OUTPUT_TOKENS,
                _MAX_OUTPUT_TOKENS,
            ),
        )

        for name, value, maximum in limits:
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
            ):
                errors.append(
                    f"{name} must be an integer greater than 0."
                )
            elif value > maximum:
                errors.append(
                    f"{name} must not exceed {maximum}."
                )

        if not isinstance(self.ALLOW_EXTERNAL_DATA, bool):
            errors.append(
                "ALLOW_EXTERNAL_DATA must be a boolean."
            )

        if self.ENABLED and not self.ALLOW_EXTERNAL_DATA:
            errors.append(
                "ALLOW_EXTERNAL_DATA must be explicitly enabled "
                "before AI analysis can be used."
            )

        return errors

    def validate(self) -> None:
        errors = self.get_validation_errors()

        if errors:
            raise ValueError(
                "AI configuration validation failed:\n"
                + "\n".join(f"- {error}" for error in errors)
            )

    @classmethod
    def from_config(
        cls,
        config: dict | None = None,
    ) -> "AISettings":
        """Build AI settings from a configuration dictionary."""

        if config is None:
            return cls()

        if not isinstance(config, dict):
            raise ValueError(
                "AI configuration must be a dictionary."
            )

        allowed_fields = {
            "enabled",
            "provider",
            "model",
            "timeout_seconds",
            "max_evidence_events",
            "max_output_tokens",
            "allow_external_data",
        }

        unknown_fields = set(config) - allowed_fields

        if unknown_fields:
            raise ValueError(
                "Unexpected AI configuration field(s): "
                f"{sorted(unknown_fields, key=str)}"
            )

        return cls(
            ENABLED=config.get("enabled", False),
            PROVIDER=config.get("provider", "openai"),
            MODEL=config.get("model", ""),
            TIMEOUT_SECONDS=config.get("timeout_seconds", 30),
            MAX_EVIDENCE_EVENTS=config.get(
                "max_evidence_events",
                20,
            ),
            MAX_OUTPUT_TOKENS=config.get(
                "max_output_tokens",
                1500,
            ),
            ALLOW_EXTERNAL_DATA=config.get(
                "allow_external_data",
                False,
            ),
        )