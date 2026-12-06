"""Settings: repository selection and secret handling (no database needed)."""

import pytest

from backend.config import ConfigError, load_settings

SECRET = "s3cret-Passw0rd"
DSN = "(description=(address=(protocol=tcps)(port=1521)(host=db.example.invalid))(connect_data=(service_name=x)))"
ORACLE_ENV = {
    "RUNBOOK_REPOSITORY": "oracle",
    "RUNBOOK_DB_USER": "runbook_app",
    "RUNBOOK_DB_PASSWORD": SECRET,
    "RUNBOOK_DB_DSN": DSN,
}


def test_default_is_json_without_database():
    settings = load_settings({})
    assert settings.repository == "json" and settings.database is None


def test_json_ignores_database_variables():
    assert load_settings({**ORACLE_ENV, "RUNBOOK_REPOSITORY": "json"}).database is None


def test_oracle_reads_database_variables():
    settings = load_settings({**ORACLE_ENV, "RUNBOOK_REPOSITORY": " Oracle "})
    assert settings.repository == "oracle"
    assert (settings.database.user, settings.database.password, settings.database.dsn) == ("runbook_app", SECRET, DSN)


def test_unknown_repository_is_rejected():
    with pytest.raises(ConfigError, match="RUNBOOK_REPOSITORY"):
        load_settings({"RUNBOOK_REPOSITORY": "mysql"})


def test_missing_database_variables_are_named_not_valued():
    env = {**ORACLE_ENV, "RUNBOOK_DB_PASSWORD": "", "RUNBOOK_DB_DSN": " "}
    with pytest.raises(ConfigError) as info:
        load_settings(env)
    message = str(info.value)
    assert "RUNBOOK_DB_PASSWORD" in message and "RUNBOOK_DB_DSN" in message
    assert "RUNBOOK_DB_USER" not in message and "runbook_app" not in message


def test_secrets_are_not_in_repr():
    text = repr(load_settings(ORACLE_ENV))
    assert SECRET not in text and DSN not in text and "db.example.invalid" not in text
    assert "runbook_app" in text
