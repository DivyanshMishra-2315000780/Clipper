# Workspace sign-in boundary

Use a dedicated build and separate FastAPI app to avoid exposing legacy settings, files or embedded workers. Pin one issuer and its HTTPS endpoints in operator configuration. Require server-side authorization code exchange with client_secret_basic, S256 PKCE and an RS256 ID token verified by PyJWT. Browser-bound state, verifier and nonce digests expire in ten minutes. Commit the single-use state update before exchanging a code. Provider failure requires a fresh handshake.

The identity role resolves pre-provisioned issuer and subject pairs and requires membership in the requested workspace. Login creates no users or grants. A session allows discovery of the member's workspaces. Enforce MFA on privileged destination reads via the signed amr value mfa or the configured exact acr. Reload membership on each account request. Sign-out revokes the local session and pending browser handoff. It does not end the identity provider session.

Validate against [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html#IDTokenValidation), [OAuth security guidance](https://www.rfc-editor.org/rfc/rfc9700.html) and [PyJWT API](https://pyjwt.readthedocs.io/en/stable/api.html) before a provider rollout. Keep provider and delivery authorization separate.
