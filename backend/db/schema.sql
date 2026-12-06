-- PROCEDURES table for the runbook API (Oracle Autonomous Database).
--
-- Run as the application user (runbook_app):
--   python -m backend.db.schema --yes        (from the repo root, env vars set)
-- or paste into Database Actions > SQL and use "Run Script".
--
-- Idempotent: each block skips work that is already done, so re-running is safe.
-- Blocks are separated by a line containing only "/".
--
-- Columns mirror the Procedure model (backend/models.py) exactly. The four list
-- fields are JSON arrays of strings stored in CLOBs with an IS JSON check.
-- Current data sizes are far below these limits (longest title 92 bytes,
-- longest list 588 bytes).

DECLARE
    already_exists EXCEPTION;
    PRAGMA EXCEPTION_INIT(already_exists, -955);  -- ORA-00955: name is already used
BEGIN
    EXECUTE IMMEDIATE q'[
        CREATE TABLE procedures (
            id          VARCHAR2(20 CHAR)    NOT NULL,
            title       VARCHAR2(400 CHAR)   NOT NULL,
            category    VARCHAR2(200 CHAR)   NOT NULL,
            severity    VARCHAR2(40 CHAR)    NOT NULL,
            symptom     VARCHAR2(1000 CHAR)  NOT NULL,
            escalate_to VARCHAR2(200 CHAR)   NOT NULL,
            keywords    CLOB                 NOT NULL,
            checks      CLOB                 NOT NULL,
            resolution  CLOB                 NOT NULL,
            escalate_if CLOB                 NOT NULL,
            CONSTRAINT procedures_pk          PRIMARY KEY (id),
            CONSTRAINT procedures_id_format   CHECK (REGEXP_LIKE(id, '^rb-[0-9]+$')),
            CONSTRAINT procedures_keywords_js CHECK (keywords IS JSON),
            CONSTRAINT procedures_checks_js   CHECK (checks IS JSON),
            CONSTRAINT procedures_resolut_js  CHECK (resolution IS JSON),
            CONSTRAINT procedures_escal_js    CHECK (escalate_if IS JSON)
        )
    ]';
EXCEPTION
    WHEN already_exists THEN NULL;
END;
/
