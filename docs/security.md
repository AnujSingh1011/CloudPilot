# Milestone 9 · Platform security

This is an authenticated, local Kind lab. Project roles apply to the CloudPilot portal. They do not change the Windows login, GitHub permissions or Kubernetes credentials. The portal uses no external identity provider, SaaS vault, AWS credentials or billable AWS resources.

## First sign-in

In a private PowerShell terminal at the repository root, install the locked dependencies and initialize the local owner.

```powershell
uv sync --locked
.\.venv\Scripts\python.exe -m portal.owner
```

Enter a unique passphrase of 15 to 128 characters twice. The command reads it interactively. Keep it out of chat, scripts and command arguments. If the [portal](http://127.0.0.1:8788/) is already running, its setup screen will switch to sign-in automatically. Otherwise [start the portal](platform.md#start-locally). The username is **owner**. There is no default password or browser-based owner registration.

Running the owner command again resets this passphrase and invalidates the previous owner's session. Treat access to the project files and local shell as administrative access. Run one server process only.

## Teams and project policies

The owner starts with the `platform` team and `core` project. Pre-existing sandbox receipts and activity without a project belong to `core`. The original GitOps checkout and its aggregate health are visible to signed-in users and read-only for everyone.

| Role | Scope | Allowed operations |
| --- | --- | --- |
| Owner | All projects | Manage teams, projects, accounts, vault and audit. Start drills, connect to sandboxes, submit changes and review another user's requests. |
| Developer | Assigned team's projects | View project resources and request deployment, update, rollback or removal. Every change goes to review. |
| Reviewer | Assigned team's projects | Inspect project resources and approve or reject other users' requests. |
| Viewer | Assigned team's projects | Inspect project resources and activity. |

1. Open **Security → Directory** to create a team. Open **Reviews → Create project**, choose its team and set a replica limit from one to three. A project is protected by default. The built-in standard project allows the owner to act directly for solo operation.
2. In **Directory**, invite a member by username, team and role. Copy the one-use invitation shown for 30 seconds and share it privately. It expires after 15 minutes. Reissuing an unused invitation replaces its code.
3. The member chooses **Activate an invitation**, enters the code and chooses a passphrase. Use separate browser profiles to practice distinct roles. Disable a member to invalidate sessions and pending changes. Reinvite a disabled account to change its role or team.
4. Submit a change in the selected project. For a protected project, even the owner needs another reviewer. An independent reviewer or owner can inspect the exact saved request in **Reviews**. The server rejects self-approval, expired or reused requests, changed revisions, invalid roles and over-limit replicas.
5. Requests expire after 30 minutes. Approval starts the worker. Check **Activity** for the actual rollout result. A failed operation requires a fresh request. After a restart, inspect the receipt and cluster before retrying an interrupted operation.

A project belongs to one team and each member belongs to one team. Team names, project names and member names use lowercase letters, digits and hyphens, start with a letter and contain 2–24 characters. Sandbox names are unique across the local cluster. Project settings are fixed at creation in this version. The four-sandbox platform limit and existing per-namespace quotas still apply.

## Credentials and secrets

- [Argon2id password hashing](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) uses the argon2-cffi library. The single-process limiter pauses sign-in after ten failed checks in one minute, including failed vault reauthentication.
- An opaque token lives in browser session storage and is sent in the Authorization header. The server stores its digest in memory. Sessions expire after eight hours or on sign-out, another sign-in for that account, account revocation, passphrase reset or server restart. Sign out before sharing a computer. Keep the portal on loopback and protect the browser profile from untrusted extensions.
- **Security → Vault** stores project-labelled local test values. Use uppercase names such as `LAB_TOKEN`. The owner can rotate a value by storing the same name, reveal it with passphrase confirmation or delete it. Reveal closes after 30 seconds. The portal does not automatically inject vault contents into workloads.
- Vault values are encrypted with [Fernet](https://cryptography.io/en/latest/fernet/). On Windows the key is protected using [current-user DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) in `.local/vault.dpapi`. POSIX uses an owner-only `.local/vault.key` for the lab. Keep the database and its matching key together in protected backups. Losing access to either can make stored values unrecoverable. An account with access to both can decrypt values.
- The security database is `.local/security.sqlite3`. The local deployment receipts remain in `.local/platform.json`. Never commit, publish or attach these files. The public workflow uses temporary databases and synthetic accounts.

## Audit and verification

**Security → Audit** displays the last 150 events. The SQLite log records authentication events, role invitations, approval decisions, blocked operations, deployment outcomes and secret operations. The application excludes raw secrets and passphrases. SQLite triggers reject audit updates and deletions. Someone who controls the host or schema can still alter local evidence. The log is separate from the bounded deployment activity feed.

Run the same policy checks as CI with `uv run --frozen pytest -q tests/test_security.py tests/test_portal.py`. CI also scans the locked Python development dependencies used by the portal. To exercise the approval path on Kind, use a developer account and an independent reviewer, deploy one replica, confirm no work starts before review, approve and verify rollout health, then request and approve removal.

For a shared production installation, add independent organization identities with MFA, TLS, per-service Kubernetes credentials, external audit retention and a managed secrets service. The existing Grafana, OpenCost and service forwards remain separate local endpoints. Portal sign-in does not authenticate those endpoints.
