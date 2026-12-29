"""Explicit hosted application factory. No local settings or implicit migrations."""
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from backend.delivery.grants import Google, Vault
from backend.tenant.api import create_app
from backend.tenant.oidc import OIDC


def create_tenant_app():
    reader, writer = (make_url(os.environ[key]) for key in ("CLIPPER_READER_DSN", "CLIPPER_IDENTITY_DSN"))
    if (reader.drivername != "postgresql+psycopg" or writer.drivername != reader.drivername
            or not reader.username or not writer.username or reader.username == writer.username
            or (reader.database,reader.host,reader.port) != (writer.database,writer.host,writer.port)):
        raise ValueError("Use separate PostgreSQL reader and identity roles for the same tenant database")
    provider = OIDC(
        origin=os.environ["CLIPPER_ORIGIN"], issuer=os.environ["CLIPPER_OIDC_ISSUER"],
        authorization_url=os.environ["CLIPPER_OIDC_AUTHORIZATION_URL"], token_url=os.environ["CLIPPER_OIDC_TOKEN_URL"],
        jwks_url=os.environ["CLIPPER_OIDC_JWKS_URL"], client_id=os.environ["CLIPPER_OIDC_CLIENT_ID"],
        client_secret=os.environ["CLIPPER_OIDC_CLIENT_SECRET"], mfa_acr=os.getenv("CLIPPER_OIDC_MFA_ACR"),
    )
    distribution = google = None
    if os.getenv("CLIPPER_DISTRIBUTION_DSN"):
        dsn = make_url(os.environ["CLIPPER_DISTRIBUTION_DSN"])
        if (dsn.drivername != reader.drivername or not dsn.username
                or dsn.username in {reader.username, writer.username}
                or (dsn.database, dsn.host, dsn.port) != (reader.database, reader.host, reader.port)):
            raise ValueError("Configure a dedicated restricted distribution role on the tenant database")
        distribution = create_engine(dsn, hide_parameters=True, pool_pre_ping=True)
        if os.getenv("CLIPPER_GOOGLE_CLIENT_ID"):
            google = Google(provider.origin, os.environ["CLIPPER_GOOGLE_CLIENT_ID"],
                            os.environ["CLIPPER_GOOGLE_CLIENT_SECRET"], Vault(os.environ["CLIPPER_VAULT_KEY"]))
    return create_app(
        create_engine(reader, hide_parameters=True, pool_pre_ping=True),
        identity=create_engine(writer, hide_parameters=True, pool_pre_ping=True),
        archive_root=Path(os.environ["CLIPPER_REVIEW_ARCHIVE"]) if os.getenv("CLIPPER_REVIEW_ARCHIVE") else None,
        oidc=provider, distribution=distribution, google=google, frontend=Path(__file__).resolve().parents[2] / "frontend" / "dist-tenant",
    )
