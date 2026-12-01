# 0005: Account recovery, quota overview, and proxy diagnostics

Status: pending-verification

- Owner: Control panel
- Created: 2026-12-01
- Updated: 2026-12-01

## Problem and outcome

Administrators need to see the quota distribution for the current Account
filters, recover a specific Codex credential, and compare how the default and
fallback egress routes respond before saving their configuration.

## Current behavior and scope

- The Accounts list owns the active filters. Its response includes a pool
  projection across all matching rows. Quota categories and reset timestamps use
  the same quota projection as account rows.
- OAuth begins and finishes in the existing admin routes. Reauthorization
  targets an existing Upstream Account and updates its credentials in place.
- The Proxy page presents configured and draft references separately and uses
  existing group and single-egress probes.
- Upstream quotas remain limited to the data already maintained by this project.
  Credential provider and proxy transport support stay within existing boundaries.

## Ownership and interfaces

| Concern | Owner | Interface |
| --- | --- | --- |
| Quota classification | Account view | List response quota overview |
| Credential identity and update | AccountService | Target and generation checks, existing rotation transaction |
| OAuth session | OAuthLoginService | Start, finish and cancel commands |
| Refresh coordination | Account Repository and coordination repository | Lease keyed by Refresh Token fingerprint |
| Proxy transport | Proxy Settings | Resolved egress and fixed-target probe |
| Presentation | Accounts and Proxy views | Responsive layout and transient input state |

## Persistence and failure behavior

Existing repositories retain ownership. The refresh lease uses the existing
coordination table. OAuth sessions expire in memory. Target mismatch or stale
credentials leave the original record intact. A late egress probe result gets
displayed only with the matching configuration.

## Acceptance and verification

| Outcome | Evidence |
| --- | --- |
| Quota follows filters across pages | Projection tests and browser smoke |
| OAuth errors retain input and a successful grant updates the original row | Session and browser tests |
| Refresh lease excludes another process holding the same fingerprint | SQLite coordination test |
| Default and fallback egress show separate diagnostics | Browser smoke with mock probe results |

The work uses the existing authority boundaries. Rollback reverts the control
panel and its additive API fields; credential updates remain valid account
records.
