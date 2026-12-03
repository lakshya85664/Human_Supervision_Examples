# Human Supervision in Code
## Build Practical Examples for Human Supervision in Code

## 1. Project Overview

This project demonstrates how to implement human supervision in AI agent workflows. It provides a structured mechanism for deciding when an action can execute automatically, when it requires sampled human review, and when explicit human approval is mandatory.

The system is designed around the principle that high-impact or uncertain actions should not be executed solely on the basis of an AI-generated decision.

The implementation uses Python, typed data models, configurable YAML policies, approval management, controlled execution, and evidence recording.

### Key Features

- Risk-based action classification.
- Configurable supervision policies.
- Automatic execution for eligible low-risk actions.
- Sampled human review for medium-risk actions.
- Mandatory approval for high-risk actions.
- Authorized reviewer validation.
- Self-approval prevention.
- Review timeout and expiration handling.
- Duplicate request and decision protection.
- Request fingerprint validation.
- Controlled action execution.
- Evidence traces and JSON snapshots.
- Automated unit, scenario, and policy tests.

## 2. Project Objectives

1. Implement a practical human-supervision workflow.
2. Define clear boundaries between autonomous and human-approved actions.
3. Prevent unauthorized or duplicate decisions.
4. Handle reviewer timeouts and rejected requests safely.
5. Record evidence for auditing and debugging.
6. Validate the implementation through automated tests.

## 3. Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.13.9 | Core implementation |
| PyYAML | Loading risk policies |
| Pytest | Automated testing |
| Dataclasses | Structured request and result models |
| Enum | Controlled action and status values |
| SHA-256 | Request fingerprinting and deterministic sampling |
| JSON / JSONL | Evidence snapshots and event traces |

## 4. Architecture

| Module | Responsibility |
|---|---|
| `models.py` | Request, decision, result, and status models |
| `classifier.py` | Risk classification and policy validation |
| `routing.py` | Determines the supervision route |
| `approval.py` | Reviewer authorization, decisions, and timeouts |
| `executor.py` | Validates authorization and simulates actions |
| `workflow.py` | Coordinates the complete supervision process |
| `evidence.py` | Records workflow events and JSON snapshots |

### High-Level Workflow

```text
Incoming Request
       |
       v
Request Validation
       |
       v
Risk Classification
       |
       v
Supervision Routing
       |
       +-------------------------+
       |            |            |
       v            v            v
 Policy Allowed  Sampled      Mandatory
                 Review       Approval
       |            |            |
       v            v            v
 Automatic      Review Queue   Review Queue
 Execution          |            |
                    v            v
               Human Decision / Timeout
                    |
              +-----+-----+
              |           |
              v           v
           Approved    Rejected /
              |         Expired
              v           |
         Execution       No Execution
              |
              v
        Evidence Recording
```

## 5. Risk Classification and Policies

The risk configuration is maintained in `policies/risk_routes.yaml`.

| Action | Impact | Reversibility | Supervision |
|---|---|---|---|
| Password Reset | Low | Reversible | Policy Allowed |
| Customer Refund | Medium | Reversible | Sampled Review |
| Account Closure | High | Not reversible | Mandatory Approval |

### Confidence Threshold

The default minimum confidence for automatic action is `0.80`. Requests below this threshold are escalated to mandatory human approval.

Additional escalation conditions include:

- The request impact exceeds the policy's allowed impact.
- The action does not satisfy the required reversibility condition.
- The request confidence is below the configured threshold.

The policy file is validated when the classifier is initialized. Invalid configuration values are rejected rather than silently accepted.

### Sampled Review

The workflow supports configurable sampling through `sample_rate`.

- `1.0` means all eligible requests are selected for review.
- `0.5` means approximately half are selected.
- `0.0` means none are selected.

Sampling is deterministic based on the request ID, making behavior reproducible during testing.

## 6. Human Approval and Safety Controls

The approval manager enforces the human decision boundary.

- **Reviewer authorization:** Only reviewers in the authorized reviewer set can submit decisions.
- **Self-approval prevention:** A requester cannot approve their own request.
- **Timeout handling:** A review expires if no decision is received before its deadline; the request is not executed.
- **Duplicate protection:** Duplicate request submissions, repeated decisions, and duplicate execution are prevented.
- **Request integrity:** A SHA-256 fingerprint binds the human decision to the original request. Relevant request changes after submission cause the approval process to reject the modified request.

| Decision | Workflow Outcome |
|---|---|
| Approve | Request becomes eligible for controlled execution |
| Reject | Request is blocked |
| No response | Request remains pending until expiration |
| Unauthorized reviewer | Decision is rejected |
| Duplicate decision | Duplicate operation is rejected |

## 7. Controlled Action Execution

The `ActionExecutor` simulates three business actions:

- Password reset link generation.
- Customer refund recording.
- Account closure recording.

Execution is permitted only when the workflow status and approval requirements are satisfied. For approved requests, the executor validates the associated human decision and request fingerprint.

The implementation uses simulated side effects. It does not connect to real customer accounts, payment systems, or production services.

## 8. Evidence and Auditability

The evidence module records workflow events and request snapshots.

```text
evidence/
├── traces/
│   └── workflow_events.jsonl
└── snapshots/
    └── request-specific JSON snapshots
```

The JSONL trace records events such as:

- `request_processed`
- `review_requested`
- `human_approved`
- `human_rejected`
- `review_expired`

Snapshots preserve relevant request metadata, workflow results, and human decision information. Sensitive request payload values are excluded from evidence serialization.

The evidence supports debugging, review, and basic audit inspection. It is not a tamper-proof or transactionally guaranteed audit system.

## 9. Project Structure

```text
Human_Supervision_Examples/
├── policies/
│   └── risk_routes.yaml
├── src/
│   └── supervision_examples/
│       ├── models.py
│       ├── classifier.py
│       ├── routing.py
│       ├── approval.py
│       ├── executor.py
│       ├── workflow.py
│       └── evidence.py
├── tests/
│   ├── unit/
│   ├── scenario/
│   └── policy/
├── evidence/
│   ├── traces/
│   └── snapshots/
├── reports/
├── scenarios/
├── README.md
├── pyproject.toml
├── requirements.txt
└── .gitignore
```

## 10. Setup and Installation

### Prerequisites

- Python 3.11 or newer.
- pip.
- Windows CMD or another terminal.

### Create and Activate Virtual Environment

```cmd
python -m venv .venv
.venv\Scripts\activate
```

### Install Dependencies

```cmd
python -m pip install -r requirements.txt
```

## 11. Running the Tests

Run the complete test suite:

```cmd
python -m pytest -v
```

Run a concise test summary:

```cmd
python -m pytest -q
```

Run individual test groups:

```cmd
python -m pytest tests\unit -v
python -m pytest tests\scenario -v
python -m pytest tests\policy -v
```

### Verified Test Results

The completed implementation passed **119 automated tests**.

| Test Group | Tests Passed |
|---|---:|
| Data Models | 24 |
| Routing | 10 |
| Approval Management | 15 |
| Action Executor | 12 |
| Workflow Scenarios | 14 |
| Policy Classification | 24 |
| Evidence Unit Tests | 12 |
| Workflow Evidence Integration | 8 |
| **Total** | **119** |

These results reflect the verified test run during project development.

## 12. Privacy and Security Considerations

The implementation includes several basic safety controls:

- Request payload values are excluded from evidence records.
- Credential-like payload keys are rejected during request validation.
- Reviewer authorization is checked before accepting a decision.
- Self-approval is prevented.
- Request fingerprints protect approval binding.
- Expired and rejected requests do not execute.

A basic evidence-field scan was also performed to check for forbidden credential-related field names.

This is not a complete privacy or security assessment. Free-text reviewer reasons are not automatically scrubbed for personal information or secrets.

## 13. Limitations

This project is a practical demonstration rather than a production deployment.

1. Actions are simulated and are not connected to real business systems.
2. Reviewer interaction uses Python interfaces and a deterministic adapter rather than a production user interface.
3. Evidence files use local filesystem storage rather than a centralized, tamper-resistant audit service.
4. Evidence writes and simulated business execution are not part of one atomic transaction.
5. Free-text reviewer reasons require additional privacy filtering.
6. The approval manager uses in-memory state, so pending requests are not automatically restored after application restart.
7. Deterministic sampling is suitable for reproducible demonstrations but may need a different strategy for production workloads.

## 14. Future Improvements

Potential improvements include:

- A secure reviewer dashboard with accessible approval controls.
- Email or notification integration for pending reviews.
- Persistent approval state using a database.
- Tamper-resistant audit logging.
- Transactional execution and recovery mechanisms.
- Automated PII and secret detection in reviewer comments.
- Role-based permissions and reviewer separation of duties.
- Monitoring dashboards and operational alerts.

### Selected Hardening Improvement

A valuable next step is to make evidence recording more resilient.

A production implementation should use durable event storage and a transactional outbox or equivalent recovery mechanism so that an executed action cannot lose its corresponding audit event if evidence storage fails.

This improvement should be accompanied by a regression test that simulates evidence-storage failure and verifies that execution state can be reconciled safely.

## 15. Conclusion

This project demonstrates how human supervision can be integrated into an agent workflow through explicit risk classification, approval boundaries, reviewer authorization, timeout handling, duplicate protection, controlled execution, and evidence recording.

The central lesson is that autonomy should be proportional to risk. Low-risk actions may be automated under defined policies, while uncertain or high-impact actions should remain under meaningful human control.

---

## 16. Project Reflection

Building this Human Supervision in Code project helped me understand why human oversight is an essential part of reliable AI agent systems. An autonomous agent may be capable of making decisions quickly, but its decisions can still be uncertain, incorrect, or unsafe. Therefore, a production-oriented workflow needs clearly defined boundaries between automatic execution and human intervention.

I implemented a risk-based classification system that separates password resets, customer refunds, and account closures into different supervision routes. I learned how confidence thresholds, impact levels, and reversibility influence whether an action should proceed automatically or require human approval.

The approval manager was particularly useful for understanding practical safety controls. I implemented authorized reviewer validation, self-approval prevention, timeout handling, duplicate-decision protection, and request fingerprint verification. These mechanisms helped demonstrate how a human decision can be securely associated with the exact request being reviewed.

I also implemented evidence recording through JSONL event traces and JSON snapshots. This helped me understand the importance of maintaining a record of workflow decisions without unnecessarily exposing sensitive request payloads.

Testing was an important part of the project. I created unit tests, policy tests, scenario tests, and evidence integration tests. The completed implementation passed 119 automated tests, covering normal execution paths as well as invalid requests, unauthorized decisions, rejected approvals, timeouts, duplicate operations, and evidence handling.

One important lesson was that passing tests does not automatically make a system production-ready. The current implementation uses simulated actions, in-memory approval state, and local evidence files. A real deployment would require durable storage, stronger privacy filtering, reliable recovery, and secure reviewer interfaces.

Overall, this project improved my understanding of human-in-the-loop systems and reinforced the principle that AI autonomy must be balanced with accountability, safety, and human authority.
