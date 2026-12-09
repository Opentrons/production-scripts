"""MongoDB owns the failure list; archives are on-demand supporting evidence."""
import json

import mongomock
import pytest

from modules.test_failures import service as service_module
from modules.test_failures.analysis import FailureAnalysisService
from modules.test_failures.mongo_reports import read_mongo_reports
from modules.test_failures.service import TestFailureService as FailureService
from test_failure_analysis import analyze
from test_test_failures import SERIAL, REPORT_RUN_ID, bundle, write_bundle


@pytest.fixture
def uploaded(tmp_path, monkeypatch):
    database = mongomock.MongoClient().tests
    monkeypatch.setattr(service_module, "is_simulating", lambda: False)
    monkeypatch.setattr(service_module, "read_mongo_reports", lambda database_override=None: read_mongo_reports(database))
    reports = FailureService(tmp_path / "archives", tmp_path / "index.sqlite3", stable_seconds=0, mongo_reports=True)
    return database, reports


def insert_failure(database, **changes):
    return database.pipette_8ch_assembly_qc.insert_one({
        "sn": SERIAL, "failure": "Pressure failed", "total_result": "PASS",
        "assembly_qc_run_id": REPORT_RUN_ID, "assembly_qc": True, "current_speed": False,
        **changes,
    }).inserted_id


def sole_report(reports):
    devices = reports.list_devices()["devices"]
    assert len(devices) == 1
    assert devices[0]["report_count"] == 1
    return reports.repository.get_report(devices[0]["reports"][0]["id"])


def test_refresh_reads_only_database_even_when_archive_directory_missing(uploaded, monkeypatch):
    database, reports = uploaded
    insert_failure(database)
    monkeypatch.setattr(reports.scanner, "scan", lambda **kwargs: pytest.fail("Refresh must not scan archives"))
    status = reports.scan()
    assert status["source_status"] == status["mongo_status"] == "available"
    assert sole_report(reports)["source_format"] == "test_report"


def test_legacy_log_only_devices_hidden_and_not_written_back(uploaded):
    database, reports = uploaded
    write_bundle(reports.root)
    legacy = FailureService(reports.root, reports.repository.path, stable_seconds=0)
    legacy.scan()
    assert legacy.list_devices()["total"] == 1
    assert reports.list_devices()["total"] == 0
    insert_failure(database)
    reports.scan()
    assert sole_report(reports)["source_format"] == "test_report"
    pending = reports.repository.pending_writebacks("tests", 0, 100)
    assert [item[0]["source_format"] for item in pending] == ["test_report"]
    assert reports.repository.archived_reports()  # Historical evidence is preserved.


def test_cleared_database_failure_removes_entry_despite_existing_logs(uploaded):
    database, reports = uploaded
    document_id = insert_failure(database)
    write_bundle(reports.root)
    reports.scan()
    report = sole_report(reports)
    reports.associate_archives(report)
    database.pipette_8ch_assembly_qc.update_one({"_id": document_id}, {"$set": {"failure": "N/A"}})
    reports.scan()
    assert reports.list_devices()["total"] == 0
    assert reports.repository.get_report(report["id"])["inactive"]


def test_analysis_associates_only_exact_device_mode_and_run(uploaded, tmp_path):
    database, reports = uploaded
    insert_failure(database)
    write_bundle(reports.root)
    write_bundle(reports.root, bundle(report_run_id="other-run"), name="other-run")
    write_bundle(reports.root, bundle(mode="current_speed"), name="other-mode")
    other = bundle()
    other["trace"]["identity"]["actual_pipettes"]["LEFT"]["serial"] = "OTHER-SN"
    write_bundle(reports.root, other, name="other-device")
    reports.scan()
    report = sole_report(reports)
    assert not reports.repository.archived_reports()  # No eager ingestion.
    agent = FailureAnalysisService(reports, tmp_path / "analysis")
    result = analyze(agent, report["id"])
    assert result["status"] == "complete", result
    archives = result["result"]["associated_archives"]
    assert len(archives) == 1
    assert archives[0]["mode"] == "assembly_qc"
    assert archives[0]["report_run_id"] == REPORT_RUN_ID
    assert len(reports.repository.archived_reports()) == 1
    assert sole_report(reports)["id"] == report["id"]
    assert any("qc: " in reference for reference in result["result"]["evidence"]["evidence_catalog"])


def test_missing_archives_uses_database_evidence(uploaded, tmp_path):
    database, reports = uploaded
    insert_failure(database)
    reports.scan()
    report = sole_report(reports)
    result = analyze(FailureAnalysisService(reports, tmp_path / "analysis"), report["id"])
    assert result["status"] == "complete", result
    assert result["result"]["associated_archives"] == []
    assert result["result"]["evidence"]["evidence_catalog"]["MongoDB.failure"] == ["Pressure failed"]


def test_refresh_preserves_association_but_changed_database_evidence_resets_it(uploaded):
    database, reports = uploaded
    document_id = insert_failure(database)
    write_bundle(reports.root)
    reports.scan()
    report = reports.associate_archives(sole_report(reports))
    assert len(report["archive_evidence"]) == 1
    reports.scan()
    assert sole_report(reports)["archive_evidence"] == report["archive_evidence"]
    database.pipette_8ch_assembly_qc.update_one({"_id": document_id}, {"$set": {"failure": "New failure"}})
    reports.scan()
    assert not sole_report(reports).get("archive_evidence")


def test_mongo_unavailable_keeps_history_without_falling_back_to_logs(uploaded, monkeypatch):
    database, reports = uploaded
    insert_failure(database)
    reports.scan()
    before = reports.list_devices()["devices"]
    monkeypatch.setattr(service_module, "read_mongo_reports", lambda *args: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(reports.scanner, "scan", lambda **kwargs: pytest.fail("Must not fall back to archive scanning"))
    status = reports.scan()
    assert status["source_status"] == status["mongo_status"] == "unavailable"
    assert reports.list_devices()["devices"] == before


def test_archive_changes_invalidate_cache_and_new_evidence_is_reassociated(uploaded, tmp_path):
    database, reports = uploaded
    insert_failure(database)
    path = write_bundle(reports.root)
    reports.scan()
    report = sole_report(reports)
    agent = FailureAnalysisService(reports, tmp_path / "analysis")
    assert analyze(agent, report["id"])["status"] == "complete"
    payload = json.loads(path.read_text())
    payload["failure_details"] = ["Updated pressure failure"]
    path.write_text(json.dumps(payload))
    assert agent.status(report["id"])["status"] == "stale"
    assert analyze(agent, report["id"])["status"] == "complete"
    assert sole_report(reports)["revision"] == report["revision"]


def test_no_run_id_never_borrows_same_serial_archive(uploaded, tmp_path, monkeypatch):
    database, reports = uploaded
    insert_failure(database, assembly_qc_run_id=None)
    write_bundle(reports.root)
    reports.scan()
    monkeypatch.setattr(reports.scanner, "scan", lambda **kwargs: pytest.fail("No run ID cannot associate archives"))
    report = sole_report(reports)
    result = analyze(FailureAnalysisService(reports, tmp_path / "analysis"), report["id"])
    assert result["status"] == "complete"
    assert result["result"]["associated_archives"] == []


def test_model_assessments_keep_matching_finding_and_evidence_references(uploaded, tmp_path, monkeypatch):
    from modules.test_failures.qc_agent import analyzer

    database, reports = uploaded
    insert_failure(database)
    write_bundle(reports.root)
    reports.scan()

    def model_response(prompt, _settings):
        return {"content": {"assessments": [{
            "finding_id": finding["finding_id"], "priority": 2,
            "reasoning": finding["explanation_options"][0], "next_question": finding["question_options"][0],
            "evidence_refs": finding["evidence_refs"],
        } for finding in prompt["findings"]]}}

    monkeypatch.setattr(analyzer, "_request_model", model_response)
    report = sole_report(reports)
    result = analyze(FailureAnalysisService(reports, tmp_path / "analysis", model_enabled=True), report["id"])
    assert result["status"] == "complete", result
    model = result["result"]["model_analysis"]
    assert model["status"] == "completed"
    assert model["assessments"]
    findings = {item["finding_id"]: item for item in result["result"]["evidence"]["deterministic_findings"]}
    for assessment in model["assessments"]:
        assert set(assessment["evidence_refs"]) <= set(findings[assessment["finding_id"]]["evidence_refs"])


def test_confirmation_stays_on_original_mongo_record(uploaded):
    from modules.test_failures.repository import evidence_version
    from modules.test_failures.writeback import write_confirmation

    database, reports = uploaded
    document_id = insert_failure(database)
    write_bundle(reports.root)
    reports.scan()
    device = reports.list_devices()["devices"][0]
    report = reports.associate_archives(sole_report(reports))
    reports.confirm_device(device["id"], "已返修复测", device["version"], "tester", created_by_name="Tester")
    result = write_confirmation(reports, report["id"], report["revision"], evidence_version(report), database=database)
    assert result["status"] == "written"
    current = database.pipette_8ch_assembly_qc.find_one({"_id": document_id})
    assert current["repair_confirmation"] == "已返修复测"
    assert current["total_result"] == "PASS"
