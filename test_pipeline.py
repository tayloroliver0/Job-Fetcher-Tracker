"""Tests for the database layer, the RemoteOK normaliser and the menu loop.

test_project.py (the original CS50P tests) covers the top-level functions.
These cover Pipeline, which had no tests, and the bugs they turned up.
Every test uses a throwaway database, so jt.db is never touched.
"""
import pytest
import requests

import project
from project import Pipeline


def make_job(id, title="Analyst", company="Acme", category="business",
             description="Plain text", salary="Not Listed", job_type="full_time",
             location="Worldwide"):
    return {
        "id": id,
        "title": title,
        "company_name": company,
        "salary": salary,
        "job_type": job_type,
        "candidate_required_location": location,
        "category": category,
        "description": description,
    }


@pytest.fixture
def pipe(tmp_path):
    p = Pipeline(dbpath=str(tmp_path / "test.db"))
    yield p
    p.con.close()


@pytest.fixture
def loaded(pipe):
    pipe.store_jobs([
        make_job(1, title="Sales Engineer", company="Alpha", category="sales"),
        make_job(2, title="Data Analyst", company="Beta", category="data",
                 description="SQL and dashboards"),
        make_job(3, title="Support Lead", company="Gamma", category="support",
                 location="USA only"),
    ])
    return pipe


# ---------- storing ----------

def test_store_jobs_returns_number_added(pipe):
    assert pipe.store_jobs([make_job(1), make_job(2)]) == 2


def test_store_jobs_skips_duplicates(pipe):
    pipe.store_jobs([make_job(1), make_job(2)])
    added = pipe.store_jobs([make_job(2), make_job(3)])
    assert added == 1
    assert len(pipe.list_jobs()) == 3


def test_store_jobs_cleans_html(pipe):
    pipe.store_jobs([make_job(1, description="<p>Hello <b>world</b></p>")])
    assert pipe.list_jobs()[0].description == "Hello world"


def test_store_jobs_handles_missing_description(pipe):
    pipe.store_jobs([make_job(1, description=None)])
    assert pipe.list_jobs()[0].description == ""


def test_store_nothing_adds_nothing(pipe):
    assert pipe.store_jobs([]) == 0
    assert pipe.list_jobs() == []


# ---------- browsing ----------

def test_list_jobs_no_filters_returns_everything(loaded):
    assert len(loaded.list_jobs()) == 3


def test_list_jobs_by_category(loaded):
    jobs = loaded.list_jobs(category="data")
    assert [j.id for j in jobs] == [2]


def test_list_jobs_category_must_match_exactly(loaded):
    assert loaded.list_jobs(category="dat") == []


def test_list_jobs_keyword_matches_title_company_and_description(loaded):
    assert [j.id for j in loaded.list_jobs(keyword="Sales")] == [1]
    assert [j.id for j in loaded.list_jobs(keyword="Gamma")] == [3]
    assert [j.id for j in loaded.list_jobs(keyword="dashboards")] == [2]


def test_list_jobs_keyword_is_case_insensitive(loaded):
    assert [j.id for j in loaded.list_jobs(keyword="data analyst")] == [2]


def test_list_jobs_category_and_keyword_combine(loaded):
    assert loaded.list_jobs(category="sales", keyword="Beta") == []
    assert [j.id for j in loaded.list_jobs(category="data", keyword="SQL")] == [2]


def test_list_jobs_treats_quotes_as_text_not_sql(loaded):
    assert loaded.list_jobs(keyword="x'; DROP TABLE Jobs; --") == []
    assert len(loaded.list_jobs()) == 3


# ---------- tracker ----------

def test_add_application(loaded):
    loaded.add_application(trackjobid="1")
    row = loaded.cur.execute("SELECT Job_ID, Status, Notes FROM Applications").fetchone()
    assert row == (1, None, None)


def test_add_application_twice_is_rejected(loaded, capsys):
    loaded.add_application(trackjobid="1")
    loaded.add_application(trackjobid="1")
    assert "ALREADY EXISTS" in capsys.readouterr().out
    assert loaded.cur.execute("SELECT COUNT(*) FROM Applications").fetchone()[0] == 1


def test_add_application_for_unknown_job_is_rejected(loaded, capsys):
    loaded.add_application(trackjobid="999")
    assert "DOES NOT EXIST" in capsys.readouterr().out
    assert loaded.cur.execute("SELECT COUNT(*) FROM Applications").fetchone()[0] == 0


def test_update_status(loaded):
    loaded.add_application(trackjobid="2")
    loaded.adj_status(trackjobid="2", status="Applied")
    assert loaded.cur.execute("SELECT Status FROM Applications WHERE Job_ID = 2").fetchone()[0] == "Applied"


def test_update_status_can_be_overwritten(loaded):
    loaded.add_application(trackjobid="2")
    loaded.adj_status(trackjobid="2", status="Applied")
    loaded.adj_status(trackjobid="2", status="Interview")
    assert loaded.cur.execute("SELECT Status FROM Applications WHERE Job_ID = 2").fetchone()[0] == "Interview"


def test_update_status_for_untracked_job_says_not_in_tracker(loaded, capsys):
    loaded.adj_status(trackjobid="2", status="Applied")
    assert "IN YOUR TRACKER" in capsys.readouterr().out


def test_add_note(loaded):
    loaded.add_application(trackjobid="3")
    loaded.add_note(trackjobid="3", note="Referral from Sam")
    assert loaded.cur.execute("SELECT Notes FROM Applications WHERE Job_ID = 3").fetchone()[0] == "Referral from Sam"


def test_add_note_for_untracked_job_is_rejected(loaded, capsys):
    loaded.add_note(trackjobid="3", note="hello")
    assert "IN YOUR TRACKER" in capsys.readouterr().out


def test_tracker_survives_a_second_fetch(loaded):
    loaded.add_application(trackjobid="1")
    loaded.adj_status(trackjobid="1", status="Applied")
    loaded.store_jobs([make_job(1), make_job(4)])
    assert loaded.cur.execute("SELECT Status FROM Applications WHERE Job_ID = 1").fetchone()[0] == "Applied"


def test_data_persists_between_sessions(tmp_path):
    path = str(tmp_path / "keep.db")
    first = Pipeline(dbpath=path)
    first.store_jobs([make_job(1)])
    first.add_application(trackjobid="1")
    first.adj_status(trackjobid="1", status="Applied")
    first.con.close()
    second = Pipeline(dbpath=path)
    assert len(second.list_jobs()) == 1
    assert second.cur.execute("SELECT Status FROM Applications").fetchone()[0] == "Applied"
    second.con.close()


# ---------- RemoteOK normalising ----------

REMOTEOK_LEGAL = {"legal": "terms notice, not a job"}


def remoteok_job(id="1234", **over):
    job = {"id": id, "position": "Ops Lead", "company": "OkCo",
           "salary_min": 80000, "salary_max": 120000,
           "location": "Anywhere", "description": "<p>Run ops</p>"}
    job.update(over)
    return job


def patch_sources(monkeypatch, remotive=(), remoteok=()):
    monkeypatch.setattr(project, "fetch_jobs", lambda: list(remotive))
    monkeypatch.setattr(project, "fetch_remoteok_jobs", lambda: list(remoteok))


def remotive_job(id):
    return {"id": id, "title": "Remotive Role", "company_name": "RCo", "salary": "",
            "job_type": "full_time", "candidate_required_location": "USA",
            "category": "business", "description": "<p>x</p>"}


def test_remoteok_job_is_mapped_to_the_shared_shape(monkeypatch):
    patch_sources(monkeypatch, remoteok=[remoteok_job()])
    jobs, fails = project.normfetch_jobs()
    assert fails == []
    assert jobs == [{
        "id": -1234, "title": "Ops Lead", "company_name": "OkCo",
        "salary": "$80000 - $120000", "job_type": None,
        "candidate_required_location": "Anywhere", "category": None,
        "description": "<p>Run ops</p>",
    }]


def test_fetch_remoteok_drops_the_legal_notice(monkeypatch):
    class Resp:
        def raise_for_status(self): pass
        def json(self): return [REMOTEOK_LEGAL, remoteok_job()]
    monkeypatch.setattr(requests, "get", lambda *a, **k: Resp())
    result = project.fetch_remoteok_jobs()
    assert len(result) == 1 and result[0]["position"] == "Ops Lead"


def test_remoteok_missing_optional_fields_do_not_crash(monkeypatch):
    bare = {"id": "7", "position": "P", "company": "C"}
    patch_sources(monkeypatch, remoteok=[bare])
    jobs, fails = project.normfetch_jobs()
    assert fails == []
    assert jobs[0]["salary"] == "Not Listed"
    assert jobs[0]["description"] is None


def test_same_id_from_both_sources_keeps_both_jobs(monkeypatch, pipe):
    # This was a real bug: Remotive job 555 and RemoteOK job 555 are different
    # jobs, and the second one used to be silently discarded.
    patch_sources(monkeypatch, remotive=[remotive_job(555)],
                  remoteok=[remoteok_job(id="555")])
    jobs, _ = project.normfetch_jobs()
    assert pipe.store_jobs(jobs) == 2
    titles = sorted(j.title for j in pipe.list_jobs())
    assert titles == ["Ops Lead", "Remotive Role"]


def test_remotive_failure_still_returns_remoteok(monkeypatch):
    def boom(): raise requests.ConnectionError
    monkeypatch.setattr(project, "fetch_jobs", boom)
    monkeypatch.setattr(project, "fetch_remoteok_jobs", lambda: [remoteok_job()])
    jobs, fails = project.normfetch_jobs()
    assert len(jobs) == 1
    assert [name for name, _ in fails] == ["remotive"]


def test_both_sources_failing_reports_both(monkeypatch):
    def boom(): raise requests.Timeout
    monkeypatch.setattr(project, "fetch_jobs", boom)
    monkeypatch.setattr(project, "fetch_remoteok_jobs", boom)
    jobs, fails = project.normfetch_jobs()
    assert jobs == []
    assert [name for name, _ in fails] == ["remotive", "remoteok"]


def test_clean_salary():
    assert project.clean_salary(min=50000, max=90000) == "$50000 - $90000"
    assert project.clean_salary(min=0, max=0) == "Not Listed"
    assert project.clean_salary(min=None, max=None) == "Not Listed"


def test_clean_description_strips_tags_and_keeps_text():
    out = project.clean_description([{"description": "<ul><li>One</li><li>Two</li></ul>"}])
    assert out[0]["description"] == "OneTwo"


# ---------- the menu ----------

def run_menu(monkeypatch, answers, pipe):
    replies = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(replies))
    monkeypatch.setattr(project, "Pipeline", lambda: pipe)
    with pytest.raises(SystemExit):
        project.main()


def test_menu_fetch_then_exit(monkeypatch, pipe, capsys):
    patch_sources(monkeypatch, remotive=[remotive_job(1), remotive_job(2)])
    run_menu(monkeypatch, ["1", "4"], pipe)
    assert "Fetched 2 listings, 2 new." in capsys.readouterr().out
    assert len(pipe.list_jobs()) == 2


def test_menu_retries_after_a_failed_source(monkeypatch, pipe, capsys):
    calls = {"n": 0}
    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.ConnectionError
        return [remotive_job(9)]
    monkeypatch.setattr(project, "fetch_jobs", flaky)
    monkeypatch.setattr(project, "fetch_remoteok_jobs", lambda: [])
    run_menu(monkeypatch, ["1", "y", "4"], pipe)
    out = capsys.readouterr().out
    assert "ERROR: remotive" in out
    assert len(pipe.list_jobs()) == 1


def test_menu_tracker_flow(monkeypatch, pipe):
    pipe.store_jobs([make_job(5)])
    run_menu(monkeypatch,
             ["3", "5", "1", "2", "Applied", "3", "Sent CV", "5", "4"], pipe)
    row = pipe.cur.execute("SELECT Job_ID, Status, Notes FROM Applications").fetchone()
    assert row == (5, "Applied", "Sent CV")


def test_menu_browse_and_export(monkeypatch, pipe, tmp_path):
    pipe.store_jobs([make_job(1, category="sales"), make_job(2, category="data")])
    out = tmp_path / "short.csv"
    run_menu(monkeypatch, ["2", "sales", "", "y", str(out), "4"], pipe)
    lines = out.read_text().strip().splitlines()
    assert len(lines) == 2  # header plus the one sales job
