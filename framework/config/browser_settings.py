
from dataclasses import dataclass


@dataclass(frozen=True)
class BrowserSettings:
    """Configuration for Playwright browser contexts."""

    VIEWPORT_WIDTH: int = 1280
    VIEWPORT_HEIGHT: int = 720
    LOCALE: str = "en-US"
    TIMEZONE_ID: str = "UTC"
    IGNORE_HTTPS_ERRORS: bool = False

    def __post_init__(self) -> None:
        """Normalize and validate browser settings at construction."""

        if isinstance(self.LOCALE, str):
            object.__setattr__(self, "LOCALE", self.LOCALE.strip())

        if isinstance(self.TIMEZONE_ID, str):
            object.__setattr__(
                self,
                "TIMEZONE_ID",
                self.TIMEZONE_ID.strip(),
            )

        self.validate()

    def get_validation_errors(self) -> list[str]:
        errors = []

        for name, value in (
            ("VIEWPORT_WIDTH", self.VIEWPORT_WIDTH),
            ("VIEWPORT_HEIGHT", self.VIEWPORT_HEIGHT),
        ):
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value <= 0
            ):
                errors.append(
                    f"{name} must be an integer greater than 0."
                )

        if not isinstance(self.LOCALE, str) or not self.LOCALE:
            errors.append("LOCALE must be a non-empty string.")

        if not isinstance(self.TIMEZONE_ID, str) or not self.TIMEZONE_ID:
            errors.append("TIMEZONE_ID must be a non-empty string.")

        if not isinstance(self.IGNORE_HTTPS_ERRORS, bool):
            errors.append("IGNORE_HTTPS_ERRORS must be a boolean.")

        return errors

    def validate(self) -> None:
        errors = self.get_validation_errors()

        if errors:
            raise ValueError(
                "Browser configuration validation failed:\n"
                + "\n".join(f"- {error}" for error in errors)
            )

    @classmethod
    def from_config(cls, config: dict | None = None) -> "BrowserSettings":
        if config is None:
            return cls()

        if not isinstance(config, dict):
            raise ValueError(
                "Browser settings configuration must be a dictionary."
            )

        allowed_fields = {
            "viewport",
            "locale",
            "timezone_id",
            "ignore_https_errors",
        }

        unknown_fields = set(config) - allowed_fields

        if unknown_fields:
            raise ValueError(
                "Unexpected browser settings field(s): "
                f"{sorted(unknown_fields, key=str)}"
            )

        viewport = config.get("viewport", {})

        if not isinstance(viewport, dict):
            raise ValueError("Browser viewport must be a dictionary.")

        unknown_viewport_fields = set(viewport) - {"width", "height"}

        if unknown_viewport_fields:
            raise ValueError(
                "Unexpected viewport field(s): "
                f"{sorted(unknown_viewport_fields, key=str)}"
            )

        return cls(
            VIEWPORT_WIDTH=viewport.get("width", 1280),
            VIEWPORT_HEIGHT=viewport.get("height", 720),
            LOCALE=config.get("locale", "en-US"),
            TIMEZONE_ID=config.get("timezone_id", "UTC"),
            IGNORE_HTTPS_ERRORS=config.get(
                "ignore_https_errors",
                False,
            ),
        )
