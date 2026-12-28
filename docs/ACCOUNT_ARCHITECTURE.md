# Destination boundaries

The hosted account key is workspace UUID plus destination UUID. Provider and external profile/channel ID are unique within the workspace. The grant has its own subject, provider and encrypted credential. One grant can back multiple destination records via a composite tenant/provider foreign key. The YouTube connector deliberately resolves a single channel per consent. Other providers need their own verified enumeration. Disconnect removes only the selected binding. The last detached grant is locally disabled. Provider-wide revocation has a different blast radius and requires separate review.

The migration retains timezone and paused state. New workspaces default to Asia/Kolkata. New credentials start paused and manual. Per-account JSON rules are validated by the server, changed with version preconditions and checked against each approved delivery. Account metrics store observations keyed by destination and remote ID. Revenue storage separates statement, revision, period, kind and currency. No settlement ingestion or revenue projection is enabled.

Grant mutation, credential refresh and publication checks never infer a channel from a platform. Local SQLite remains a legacy compatibility boundary. Do not connect it to the tenant worker. Unassigned history remains inert.

## Read permissions

GET /api/v1/workspaces/{wid}/accounts/{aid}/performance verifies the current membership, MFA where required, and the exact account in workspace scope. Owners, administrators, analysts and publishers can review up to 250 observations. Owners and administrators alone receive the latest revision for up to 100 statement keys. A missing counter is null. Do not infer revenue from views. The existing operator role needs the additional SELECT grants on account_samples and account_revenue in operator.sql.
