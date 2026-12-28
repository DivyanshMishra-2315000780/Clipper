# Gate 3 distribution boundary

Use one authoritative PostgreSQL workflow row per intent and a one-to-one delivery extension. An immutable transition log and ID-only outbox share the source transaction. The independent publisher pool never starts inside an API replica. The local poller claims directly from PostgreSQL. A transport may forward outbox notifications at least once without changing job authority.

Separate the login issuer from channel authorization. A new restricted role mediates workspace commands with session membership and MFA. Local credentials use Fernet data keys wrapped by a separate operator-supplied key. Production requires managed key wrapping and rotation. The upload protocol accepts only an injected test transport. Real-channel OAuth requires explicit operator configuration and a user-initiated browser flow. Never allow a synthetic provider to surface as a connected production identity.
