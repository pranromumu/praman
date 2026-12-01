
from typing import List

from framework.compatibility.registry import CompatibilityRegistry
from framework.compatibility.negotiation import negotiate_contract
from framework.compatibility.normalization import normalize_v2_source
from framework.compatibility.versioned_source import VersionedSource
from framework.compatibility.policies.version_policy_factory import VersionPolicyFactory

from framework.config.resolver import resolve_config
from framework.config.source_spec import SourceSpec
from framework.config.failure_policy import FailurePolicy
from framework.config.environment import Environment
from framework.config.pipeline_builder import build_standard_pipeline


def build_config_sources(
    file_path: str,
    env: Environment,
    cli_args=None,
) -> list[SourceSpec]:
    """
    Backward-compatible entry point for the standard configuration pipeline.

    Delegates to the canonical builder so source ordering and failure
    policies remain consistent across the framework.
    """
    return build_standard_pipeline(
        file_path=file_path,
        env=env,
        cli_args=cli_args,
    )


def resolve_praman_config(
    versioned_source: VersionedSource,
    praman_supported_versions: List[int],
    environment: str,
    registry: CompatibilityRegistry,
    policy_factory: VersionPolicyFactory,
    version_policy_name: str = "highest",
    failure_policy: FailurePolicy = FailurePolicy.REQUIRED,
) -> dict:
    """
    Orchestrates the compatibility, normalization, and resolution pipeline.
    """

    # 1. Create the version-selection policy.
    version_policy = policy_factory.create_policy(version_policy_name)

    # 2. Negotiate the contract version and adapt if necessary.
    adapted_source = negotiate_contract(
        versioned_source=versioned_source,
        praman_supported_versions=praman_supported_versions,
        registry=registry,
        version_policy=version_policy,
    )

    # 3. Normalize to the parameterless provider contract.
    normalized_provider = normalize_v2_source(
        source=adapted_source,
        environment=environment,
    )

    # 4. Apply the configured failure policy.
    specs = [
        SourceSpec(
            source=normalized_provider,
            failure_policy=failure_policy,
        )
    ]

    # 5. Resolve the configuration.
    return resolve_config(specs)
