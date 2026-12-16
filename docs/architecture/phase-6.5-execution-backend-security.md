# PRAMAN Phase 6.5 — Production Execution Backend Security Specification

**Status:** Architecture specification
**Phase:** 6.5
**Initial backend candidate:** Docker Engine with gVisor (`runsc`)
**Initial production platform:** Linux
**Development platform:** Windows remains supported
**Implementation status:** Foundational execution, authorization, audit, snapshot, worker orchestration, and runtime-inspection components implemented. Production execution backend and independently verified operating-system-level isolation not yet implemented.

---

## 1. Purpose

PRAMAN currently has execution authorization, approval consumption, audit lifecycle, execution contracts, worker orchestration, source snapshot construction, and snapshot verification.

However, the existing execution infrastructure does not yet include a concrete production backend that executes untrusted workloads while enforcing and independently verifying operating-system-level isolation.

Existing Docker and gVisor inspection components provide preliminary runtime evidence. They do not themselves execute workloads, establish container isolation, or independently authenticate the Docker daemon and its host.

The purpose of Phase 6.5 is to implement a real execution backend that safely executes approved test workloads while treating repository-controlled code as untrusted.

The initial implementation candidate is Docker Engine configured with the gVisor OCI runtime (`runsc`).

The implementation must preserve the existing `ExecutionBackendProtocol` and integrate with the current authorization and audit architecture.

**A declared security setting is not an enforced security control.**

---

## 2. Security Objectives

The production backend must:

1. Accept only validated and authorized execution requests.
2. Independently verify the materialized source snapshot.
3. Verify the actual execution image and runtime configuration.
4. Execute only the approved operation and test paths.
5. Enforce filesystem isolation.
6. Enforce network restrictions.
7. Enforce CPU, memory, process, scratch-space, output, and time limits.
8. Prevent untrusted workloads from accessing host credentials and management interfaces.
9. Terminate workloads and descendant processes after timeout or cancellation.
10. Collect bounded execution metadata.
11. Clean up execution resources reliably.
12. Fail closed whenever a required security guarantee cannot be established.

---

## 3. Protected Assets

The following assets require protection:

- PRAMAN host process and operating environment.
- Docker daemon and host management interfaces.
- Approval records and execution authorizations.
- Audit journal and execution lifecycle records.
- Approved source snapshots.
- Trusted execution images and dependencies.
- Runtime configuration and isolation policies.
- Host filesystem and credentials.
- Host CPU, memory, storage, and process resources.
- Other executions and their data.

---

## 4. Threat Model

Repository-controlled test code must be considered potentially malicious.

Examples include code attempting to:

- Read files outside its approved workspace.
- Access host credentials, environment variables, or secrets.
- Modify host files.
- Access Docker sockets or management APIs.
- Establish unauthorized network connections.
- Access other containers or executions.
- Spawn excessive processes.
- Consume excessive CPU or memory.
- Exhaust disk space.
- Produce unlimited output.
- Continue running after timeout.
- Manipulate pytest configuration or plugin loading.
- Exploit runtime, container, or operating-system vulnerabilities.

The backend must assume that test code and repository-controlled configuration are untrusted.

---

## 5. Trust Boundaries

### 5.1 Trusted host boundary

The trusted host is responsible for:

- Authorization.
- Approval validation.
- Approval consumption.
- Audit lifecycle management.
- Backend selection.
- Runtime preflight checks.
- Container creation and destruction.
- Resource monitoring.
- Result validation.

Untrusted worker code must not receive host management privileges.

### 5.2 Backend boundary

The backend translates a validated execution request into a restricted runtime configuration.

It must independently verify that the effective configuration matches the approved execution environment.

### 5.3 Untrusted worker boundary

The worker executes repository-controlled test code.

It must not be trusted with:

- Host filesystem access.
- Host credentials.
- Docker management interfaces.
- Unrestricted networking.
- Host namespaces.
- Privileged execution.
- Unbounded resources.

---

## 6. Trusted Execution Image

The execution image must be identified by an immutable OCI digest.

The backend must verify:

- Actual image digest.
- Expected Python version.
- Expected dependency fingerprint.
- Trusted launcher availability.
- Required test execution tooling.
- Image provenance and integrity.

Image tags alone are insufficient because tags can move.

The worker must not be allowed to substitute its own image or launcher.

Image construction and dependency installation should be reproducible and separately verified.

---

## 7. Source Snapshot Integrity

The existing snapshot builder and verifier provide a foundation for trusted source materialization.

The backend must:

1. Receive the authorized source snapshot.
2. Verify its manifest and file contents.
3. Verify the snapshot immediately before execution.
4. Mount the approved source read-only.
5. Prevent untrusted worker code from modifying the host snapshot.
6. Ensure that the source used for execution is the source that was verified.

Verification followed by unrestricted filesystem access is insufficient.

The design must address time-of-check/time-of-use (TOCTOU) risks between verification, mounting, and execution.

The existing snapshot verifier does not itself provide filesystem isolation or immutability.

---

## 8. Container and Runtime Security

The initial implementation will evaluate Docker Engine with gVisor (`runsc`).

The backend must enforce and verify:

- The expected gVisor runtime is actually used.
- No privileged container execution.
- No Docker socket or host management API exposure.
- No unnecessary Linux capabilities.
- No host PID, network, or IPC namespaces.
- No unnecessary host filesystem mounts.
- Read-only root filesystem.
- Read-only approved source mount.
- Bounded writable scratch storage.
- Non-root worker identity where supported.
- No-new-privileges.
- Restrictive security configuration.
- Explicit resource limits.
- Reliable container termination and cleanup.

The backend must not trust a runtime name or configuration string as proof that isolation is active.

The effective runtime configuration must be independently checked.

Docker and the host runtime remain part of the trusted computing base.

---

## 9. Network Isolation

The existing network policies are:

- `DENY_ALL`
- `LOOPBACK_ONLY`

Their semantics must be defined precisely.

The implementation must distinguish:

- Container loopback access.
- Host loopback access.
- Access to other containers.
- Access to host services.
- External network access.

`DENY_ALL` must prevent unauthorized network communication.

`LOOPBACK_ONLY` must have explicit, documented behavior. It must not accidentally permit host or external network access.

If the backend cannot enforce a requested network policy, it must reject the execution request.

A Docker network setting alone must not be assumed to prove every required network boundary.

---

## 10. Resource Enforcement

The backend must enforce the approved environment limits.

| Resource | Required enforcement |
|---|---|
| CPU | CPU quota or equivalent |
| Memory | Hard memory limit |
| Processes | Process/PID limit |
| Scratch storage | Bounded writable storage |
| Output | Bounded captured output |
| Execution time | Enforced timeout |
| Descendant processes | Termination after timeout or cancellation |

Resource enforcement must be performed by the host/runtime boundary, not merely by checks inside the worker.

The backend must not rely exclusively on cooperative behavior from test code.

---

## 11. Pytest Execution Controls

PRAMAN must control how pytest is launched.

The backend must:

- Use a trusted launcher.
- Use a controlled working directory.
- Use a controlled environment.
- Disable automatic third-party plugin autoload unless explicitly approved.
- Use trusted pytest configuration.
- Pass only approved test paths.
- Reject arbitrary shell commands and caller-supplied execution arguments.
- Avoid uncontrolled host environment inheritance.

Repository-controlled `conftest.py`, test modules, and imports remain untrusted.

The existing `pytest.ini` setting:

```ini
[pytest]
testpaths = tests
```

is not an authorization boundary.

Pytest configuration and plugin behavior must not be treated as proof that only approved code can execute.

The sandbox must contain repository-controlled execution behavior.

---

## 12. Execution Lifecycle

The intended backend lifecycle is:

1. Receive the validated worker request.
2. Revalidate request contracts.
3. Verify authorization data consistency.
4. Verify the materialized source snapshot.
5. Check host and runtime availability.
6. Verify the expected execution image.
7. Validate the requested isolation and resource policies.
8. Create a fresh isolated worker.
9. Verify effective runtime configuration.
10. Start the trusted launcher.
11. Monitor execution time and resource consumption.
12. Terminate the worker and descendants when required.
13. Collect bounded result metadata.
14. Remove temporary execution resources.
15. Return a validated `WorkerExecutionResult`.

Every failure must be handled explicitly.

The backend must never silently downgrade isolation.

---

## 13. Failure Handling

The backend must fail closed when:

- Docker is unavailable.
- gVisor is unavailable.
- The configured runtime does not match the approved profile.
- The image digest does not match.
- Required dependencies are missing or incorrect.
- Snapshot verification fails.
- Filesystem restrictions cannot be enforced.
- Network policy cannot be enforced.
- Resource limits cannot be enforced.
- Runtime configuration differs from the approved configuration.
- Worker startup fails.
- Execution exceeds its timeout.
- Output exceeds its limit.
- Worker termination fails.
- Resource cleanup cannot be confirmed.

A weaker runtime must never be substituted automatically.

Security failures must not be reported as successful test executions.

---

## 14. Adversarial Integration Testing

The production backend must be tested against realistic hostile workloads.

Required categories include:

### Filesystem

- Attempt to read unauthorized host files.
- Attempt to modify host files.
- Attempt to modify approved source.
- Attempt to access unauthorized mounts.
- Attempt to traverse filesystem boundaries.

### Network

- Attempt external network access.
- Attempt host service access.
- Attempt access to other containers.
- Verify exact `DENY_ALL` behavior.
- Verify exact `LOOPBACK_ONLY` behavior.

### Resource exhaustion

- Excessive process creation.
- Memory exhaustion.
- CPU exhaustion.
- Scratch-space exhaustion.
- Excessive output.
- Infinite execution.
- Descendant process survival after timeout.

### Runtime integrity

- Missing runtime.
- Incorrect runtime version.
- Image substitution.
- Incorrect image digest.
- Configuration manipulation.
- Failed container startup.
- Failed cleanup.

### Isolation and lifecycle

- Concurrent executions.
- Cross-execution data access.
- Cancellation.
- Timeout recovery.
- Worker termination.
- Cleanup after infrastructure failure.

Tests must verify actual host and runtime behavior, not only mocked method calls or declared configuration values.

---

## 15. CI Strategy

The existing ordinary test and packaging jobs should remain separate from production isolation integration tests.

A dedicated Linux integration job should be introduced after a concrete backend exists.

The integration environment should:

- Use an ephemeral Linux runner.
- Install a pinned and verified gVisor release.
- Use a trusted execution image.
- Avoid exposing secrets to untrusted test workloads.
- Verify the actual runtime.
- Run adversarial integration tests.
- Preserve diagnostic artifacts without leaking secrets.

Avoid persistent self-hosted runners for workflows executing untrusted pull-request code.

The gVisor installation process and provenance must be reproducible.

---

## 16. Non-Goals

The initial implementation does not promise:

- Production execution on Windows.
- Protection against every possible host-kernel vulnerability.
- Protection against a compromised host administrator.
- Universal isolation against every container escape vulnerability.
- Arbitrary shell-command execution.
- Unrestricted network access.
- Repository-controlled Docker configuration.
- Elimination of every host-level denial-of-service risk.
- Replacement of PRAMAN approval and audit controls.

These limitations must be documented accurately.

---

## 17. Residual Risks

Even after implementation, residual risks will include:

- Host kernel vulnerabilities.
- Docker Engine vulnerabilities.
- gVisor vulnerabilities.
- Execution image supply-chain compromise.
- Dependency supply-chain compromise.
- Host administrator compromise.
- Resource exhaustion outside enforced limits.
- Incorrect host/runtime configuration.
- Unexpected behavior in trusted launcher components.

These risks require continued security review and maintenance.

---

## 18. Acceptance Criteria

Phase 6.5 must not be considered complete until:

1. A concrete backend implements `ExecutionBackendProtocol`.
2. Actual gVisor isolation is used and independently verified.
3. Execution image identity is verified by immutable digest.
4. Snapshot integrity is verified at the execution boundary.
5. Filesystem restrictions are enforced.
6. Network policies are enforced.
7. CPU, memory, process, scratch, output, and time limits are enforced.
8. Descendant processes are terminated reliably.
9. Only the approved execution operation is launched.
10. Failure paths fail closed.
11. Execution resources are cleaned up.
12. Adversarial integration tests pass.
13. Linux CI verifies the backend.
14. Documentation accurately describes implementation and residual risks.

---

## 19. Architectural Principle

PRAMAN must distinguish between:

- A security policy being declared.
- A security policy being validated.
- A security policy being enforced.
- A security policy being independently verified.

These are different responsibilities.

A valid environment profile does not prove a secure runtime.

A valid approval does not prove process isolation.

A verified source snapshot does not prove filesystem immutability.

A backend implementing a protocol does not prove that it enforces the protocol's security requirements.

**Production execution is acceptable only when the required security controls are enforced at the actual execution boundary and supported by meaningful verification evidence.**