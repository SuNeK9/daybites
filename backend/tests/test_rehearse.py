import json
import sqlite3
from contextlib import closing

import pytest

from rehearse import run


def test_standalone_snapshot(tmp_path):
    path = tmp_path / "snapshot.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
        CREATE TABLE ledgers(account,data);
        CREATE TABLE requests(account,id);
        CREATE TABLE analysis_usage(account,day,count);
        CREATE TABLE analysis_bonus(account,day,extra);
        CREATE TABLE token_usage(account,input,cached,output,missing,metered,started);
        CREATE TABLE feedback(account,row_id,id,message,created_at);
        CREATE TABLE feedback_images(feedback_id,jpeg);
        CREATE TABLE feedback_references(record_id,version,referenced_at);
        INSERT INTO requests VALUES ('a','r');
        INSERT INTO analysis_usage VALUES ('a','2026-12-01',2);
        INSERT INTO analysis_bonus VALUES ('a','2026-12-01',1);
        INSERT INTO token_usage VALUES ('a',100,5,10,1,2,'2026-12-01');
        INSERT INTO feedback VALUES ('a',1,'f','test','2026-12-01');
        INSERT INTO feedback_images VALUES(1,x'FF');
        INSERT INTO feedback_references VALUES(1,'v','2026-12-02');
        """)
        db.execute(
            "INSERT INTO ledgers VALUES('a',?)",
            (
                json.dumps(
                    {"ledger": {"entries": []}, "undo": {"ledger": {"entries": []}}}
                ),
            ),
        )
        db.commit()
    before = path.read_bytes()
    summary = run(path)
    assert (
        summary["accounts"] == summary["references"] == summary["analysis_bonus"] == 1
    )
    assert summary["tokens"] == 110
    assert path.read_bytes() == before
    (tmp_path / "snapshot.db-wal").write_bytes(b"unmerged")
    with pytest.raises(ValueError, match="standalone"):
        run(path)
