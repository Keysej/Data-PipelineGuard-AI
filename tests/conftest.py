# core/database modules read required secrets from os.environ at import
# time (matching the "no hardcoded secrets" rule). Tests never call the real
# Anthropic/SendGrid/Postgres services, but importing those modules still
# needs the names present - conftest is collected before any test module, so
# these defaults land before anything under backend/ gets imported.
import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/test")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("SENDGRID_API_KEY", "test-key")
os.environ.setdefault("ALERT_FROM_EMAIL", "alerts@pipelineguard.dev")
os.environ.setdefault("ALERT_TO_EMAIL", "oncall@example.com")
