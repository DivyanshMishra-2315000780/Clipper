"""Explicit hosted application factory. No local settings or implicit migrations."""
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from backend.tenant.api import create_app
from backend.tenant.oidc import OIDC


def create_tenant_app():
    reader, writer = (make_url(os.environ[key]) for key in ("CLIPPER_READER_DSN", "CLIPPER_IDENTITY_DSN"))
    if (reader.drivername != "postgresql+psycopg" or writer.drivername != reader.drivername
            or not reader.username or not writer.username or reader.username == writer.username
            or reader.database != writer.database):
        raise ValueError("Use separate PostgreSQL reader and identity roles for the same tenant database")
    provider = OIDC(
        origin=os.environ["CLIPPER_ORIGIN"], issuer=os.environ["CLIPPER_OIDC_ISSUER"],
        authorization_url=os.environ["CLIPPER_OIDC_AUTHORIZATION_URL"], token_url=os.environ["CLIPPER_OIDC_TOKEN_URL"],
        jwks_url=os.environ["CLIPPER_OIDC_JWKS_URL"], client_id=os.environ["CLIPPER_OIDC_CLIENT_ID"],
        client_secret=os.environ["CLIPPER_OIDC_CLIENT_SECRET"], mfa_acr=os.getenv("CLIPPER_OIDC_MFA_ACR"),
    )
    return create_app(
        create_engine(reader, hide_parameters=True, pool_pre_ping=True),
        identity=create_engine(writer, hide_parameters=True, pool_pre_ping=True),
        oidc=provider, frontend=Path(__file__).resolve().parents[2] / "frontend" / "dist-tenant",
    )
