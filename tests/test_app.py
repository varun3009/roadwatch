"""API/settings/persistence regression checks, without requiring a webcam."""
import copy
import io
import tempfile
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from roadwatch.config import defaults, validate_config
from roadwatch.storage import Store
from roadwatch import app as module


@pytest.fixture
def client(tmp_path, monkeypatch):
    from roadwatch.config import ConfigStore
    from roadwatch.engine import Engine
    configuration = ConfigStore(tmp_path / "config.json")
    storage = Store(tmp_path / "db.sqlite3")
    worker = Engine(module.ROOT, configuration, module.catalog, storage)
    monkeypatch.setattr(module, "config_store", configuration)
    monkeypatch.setattr(module, "store", storage)
    monkeypatch.setattr(module, "engine", worker)
    with TestClient(module.app) as test:
        yield test


def test_config_rejects_invalid_and_unknown():
    config = defaults()
    config["calibration"]["height_m"] = -2
    with pytest.raises(ValueError):
        validate_config(config)
    with pytest.raises(ValueError):
        validate_config({"detection": {"confidence": float("nan")}})
    with pytest.raises(ValueError):
        validate_config({"detection": {"frame_stride": 1.5}})
    with pytest.raises(ValueError):
        validate_config({"pose": {"made_up": True}})


def test_upload_processing_reserves_inference_and_configuration(client, monkeypatch):
    monkeypatch.setattr(module.submission_service, "active", lambda: True)
    response = client.post("/api/session/start", json={"source_type": "dataset", "recording_id": "33"})
    assert response.status_code == 409
    assert "upload" in response.json()["detail"]
    assert client.post("/api/config", json=defaults()).status_code == 409


def test_config_and_probe(client):
    response = client.post("/api/config", json=defaults())
    assert response.status_code == 200
    assert response.json()["calibration"]["verified"] is False
    probe = client.post("/api/calibration/probe", json={"u": 360, "v": 900})
    assert probe.status_code == 200
    assert probe.json()["valid"]
    assert probe.json()["provisional"]
    assert probe.json()["latitude"] is None
    assert client.post("/api/calibration/probe", json={"u": -1, "v": 5}).status_code == 422


def test_sources_and_live_pose_validation(client):
    assert client.post("/api/session/start", json={"source_type": "dataset", "recording_id": "missing"}).status_code == 422
    assert client.post("/api/session/start", json={"source_type": "file", "source": "../outside.mp4"}).status_code == 422
    assert client.post("/api/session/start", json={"source_type": "camera", "source": "0", "pose_mode": "dataset"}).status_code == 422
    assert client.post("/api/pose", json={"latitude": 24, "longitude": 88, "heading_deg": None}).status_code == 422
    assert client.post("/api/pose", json={"latitude": 24, "longitude": 88, "heading_deg": 0, "accuracy_m": 4}).status_code == 200


def test_reference_upload_and_persistence(client):
    payload = b"lat,lon,type\n24.37570,88.62258,Pothole\n24.3,88.6,Crack\n"
    response = client.post("/api/references/import", files={"file": ("survey.csv", payload, "text/csv")})
    assert response.status_code == 200
    assert response.json()["imported_count"] == 2
    assert len(module.store.references()) == 2
    again = client.post("/api/references/import", files={"file": ("survey.csv", payload, "text/csv")})
    assert again.status_code == 200
    assert len(module.store.references()) == 2
    assert client.post("/api/references/import", files={"file": ("bad.exe", b"x")}).status_code == 422


def test_export_saved_hazard_and_formula_escape(client):
    module.store.start_session("test", "fixture", {})
    module.store.save_hazard("test", {"id": "test:1", "session_id": "test", "class_name": "=HYPERLINK(1)",
                                       "latitude": 24, "longitude": 88, "observations": 1,
                                       "match": {"reference_id": "ref1", "distance_m": 2}})
    text = client.get("/api/export.csv").text
    assert "ref1" in text
    assert "'=HYPERLINK(1)" in text
    assert client.get("/api/hazards").json()["hazards"][0]["id"] == "test:1"


def test_saved_hazard_thumbnail_still_serves_evidence(client):
    module.store.start_session("test", "fixture", {})
    module.store.save_hazard("test", {"id": "test:1", "class_name": "Pothole"})
    module.store.save_evidence("test:1", b"first jpeg", {"frame_index": 3})
    hazard = client.get("/api/hazards").json()["hazards"][0]
    response = client.get(hazard["thumbnail_url"])
    assert response.content == b"first jpeg"
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/evidence/999.jpg").status_code == 404


@pytest.mark.parametrize("source_type, source_label", [("camera", "Live camera"), ("replay_detection", "Detection replay")])
def test_hazard_report_survives_detection_updates_and_includes_evidence(client, source_type, source_label):
    module.store.start_session("report", source_type, {})
    detection = {"id": "report:1", "source_type": source_type, "class_name": "Pothole", "confidence": 0.8,
                 "latitude": 24.0, "longitude": 88.0, "first_video_time_s": 1.25}
    module.store.save_hazard("report", detection)
    report_url = "/api/hazard-report?hazard_id=report%3A1"
    incident_url = "/api/incident-report?hazard_id=report%3A1"
    assert client.get(report_url).json()["severity"] == "medium"
    assert "No evidence frames saved" in client.get(incident_url).text

    details = {"title": "  Road damage  ", "address": "Main St", "notes": "<script>alert(1)</script>", "severity": "high"}
    saved = client.put(report_url, json=details)
    assert saved.status_code == 200
    assert saved.json()["title"] == "Road damage"
    assert client.put(report_url, json=details).json()["reported_at"] == saved.json()["reported_at"]
    assert client.put(report_url, json={**details, "severity": "urgent"}).status_code == 422
    assert client.put(report_url, json={**details, "latitude": 12}).status_code == 422

    module.store.save_hazard("report", {**detection, "confidence": 0.95})
    frame = module.store.save_evidence("report:1", b"jpeg", {"frame_index": 9, "time_s": 1.25})
    stored = client.get(report_url).json()
    assert stored["confidence"] == 0.95
    assert stored["severity"] == "high"
    assert stored["notes"] == details["notes"]
    incident = client.get(incident_url)
    assert incident.status_code == 200
    for text in (source_label, "Road damage", "Main St", "24.000000, 88.000000", "95%", "1.25 s", frame["url"], "&lt;script&gt;"):
        assert text in incident.text
    assert "<script>" not in incident.text


def test_reporting_unknown_hazard_returns_404(client):
    assert client.get("/api/hazard-report?hazard_id=missing").status_code == 404
    assert client.put("/api/hazard-report?hazard_id=missing", json={}).status_code == 404
    assert client.get("/api/incident-report?hazard_id=missing").status_code == 404


def test_cross_origin_control_rejected(client):
    response = client.post("/api/session/stop", headers={"Origin": "https://unrelated.invalid"})
    assert response.status_code == 403


def test_saved_hazards_weather_uses_live_detection_hour_and_reuses_local_cache(client, monkeypatch):
    for identity, stamp in (("first", "2025-07-25 02:31:00"), ("second", "2025-07-25 03:20:00")):
        module.store.save_hazard("session", {"id": identity, "source_type": "camera",
                                             "latitude": 24.3757, "longitude": 88.6226})
        with module.store.connect() as db:
            db.execute("UPDATE hazards SET created_at=? WHERE id=?", (stamp, identity))
    module.store.save_hazard("session", {"id": "no-time", "latitude": 24.3757, "longitude": 88.6226})
    calls = []

    def weather(url, *, params, timeout):
        calls.append((url, params))
        return httpx.Response(200, request=httpx.Request("GET", url), json={"hourly": {
            "time": ["2025-07-25T02:00", "2025-07-25T03:00"],
            "weather_code": [61, 3], "temperature_2m": [25.5, 26],
        }})

    monkeypatch.setattr("roadwatch.weather.httpx.get", weather)
    saved = client.get("/api/hazards").json()
    assert {"Pothole", "Longitudinal crack", "Unknown"} <= set(saved["hazard_types"])
    assert {"Clear", "Rain", "Snow", "Unknown"} <= set(saved["weather_conditions"])
    rows = {row["id"]: row for row in saved["hazards"]}
    assert rows["no-time"]["hazard_category"] == "Unknown"
    assert rows["first"]["detected_at"] == "2025-07-25T02:31:00+00:00"
    assert rows["first"]["detection_time_basis"] == "live"
    assert rows["first"]["weather_status"] == "pending"
    assert rows["no-time"]["weather_status"] == "unavailable"
    assert calls == []
    first = client.post("/api/hazard-weather", params={"hazard_id": "first"}).json()["weather"]
    second = client.post("/api/hazard-weather", params={"hazard_id": "second"}).json()["weather"]
    assert first == {"condition": "Rain", "temperature_c": 25.5, "time_utc": "2025-07-25T02:00:00Z",
                     "source": "Open-Meteo"}
    assert second["condition"] == "Overcast"
    assert len(calls) == 1
    url, params = calls[0]
    assert url == "https://archive-api.open-meteo.com/v1/archive"
    assert (params["latitude"], params["longitude"], params["start_date"]) == (24.38, 88.62, "2025-07-25")
    assert client.get("/api/hazards").json()["hazards"][-1]["weather"] == first

    # Editing report details keeps the source time and its cached weather.
    assert client.put("/api/hazard-report?hazard_id=first", json={"title": "Updated"}).status_code == 200
    assert client.get("/api/hazards").json()["hazards"][-1]["weather"] == first


def test_roadsens_observation_clock_and_weather_outage(client, tmp_path, monkeypatch):
    recording_id = "33 (Normal Road)"
    recording = tmp_path / "Raw Data" / recording_id
    recording.mkdir(parents=True)
    (recording / "Accelerometer.csv").write_text(
        "time,seconds_elapsed\n1753414312467035400,0.059035400390625\n"
        "1753414312472416300,0.064416259765625\n", encoding="utf-8"
    )
    monkeypatch.setattr(module, "ROOT", tmp_path)
    module.store.save_hazard("session", {"id": "road", "dataset_id": "roadsens", "recording_id": recording_id,
                                         "first_seen_s": 2, "latitude": 24, "longitude": 88})
    module.store.save_hazard_report("road", {"observed_at": "2002-01-01T00:00:00Z"})
    row = client.get("/api/hazards").json()["hazards"][0]
    assert row["detected_at"] == "2025-07-25T03:31:54.408000+00:00"
    assert row["detection_time_basis"] == "recording"
    assert "observed_at" not in row
    assert client.put("/api/hazard-report?hazard_id=road", json={"observed_at": "2002-01-01T00:00:00Z"}).status_code == 422
    html = client.get("/api/incident-report?hazard_id=road").text
    assert "2025-07-25 03:31:54.408000 UTC (recording time)" in html
    assert "Observed at" not in html
    assert row["weather_status"] == "pending"

    def offline(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr("roadwatch.weather.httpx.get", offline)
    assert client.post("/api/hazard-weather?hazard_id=road").status_code == 503
    assert client.get("/api/hazards").json()["hazards"][0]["weather_status"] == "pending"


def test_comma_saved_hazard_uses_recording_gps_time(client, tmp_path, monkeypatch):
    segment = tmp_path / "datasets" / "comma2k19" / "Chunk_1" / "route" / "0"
    pose = segment / "global_pose"
    pose.mkdir(parents=True)
    np.save(pose / "frame_gps_times.npy", [[2012, 161509.4]])
    monkeypatch.setattr(module, "ROOT", tmp_path)
    module.store.start_session("comma", "dataset", {})
    module.store.session_update("comma", source_path=str(segment / "video.hevc"))
    module.store.save_hazard("comma", {"id": "comma:4", "dataset_id": "comma2k19", "session_id": "comma",
                                       "class_name": "Longitudinal",
                                       "first_video_time_s": 2.5, "latitude": 37.5, "longitude": -122.4})
    row = client.get("/api/hazards").json()["hazards"][0]
    assert row["hazard_category"] == "Longitudinal crack"
    assert row["class_name"] == "Longitudinal"
    assert row["detected_at"] == "2018-07-30T20:51:33.900000+00:00"
    assert row["detection_time_basis"] == "recording"
    assert row["weather_status"] == "pending"


def test_incident_report_opens_as_pdf_with_saved_evidence(client):
    module.store.save_hazard("session", {"id": "report:pdf", "class_name": "Pothole", "title": "Main & Elm",
                                         "notes": "<water>\nVehicle passed safely", "latitude": 24, "longitude": 88})
    image = io.BytesIO()
    Image.new("RGB", (160, 90), "#145548").save(image, format="JPEG")
    module.store.save_evidence("report:pdf", image.getvalue(), {"frame_index": 2, "time_s": 1.4})
    module.store.save_evidence("report:pdf", b"invalid old frame", {"frame_index": 3})
    response = client.get("/api/incident-report.pdf", params={"hazard_id": "report:pdf"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline;")
    assert response.content.startswith(b"%PDF-")
    assert b"/Subtype /Image" in response.content
    assert client.get("/api/incident-report.pdf?hazard_id=missing").status_code == 404


def test_websocket_state(client):
    with client.websocket_connect("/ws") as socket:
        state = socket.receive_json()
        assert state["status"] == "idle"
        assert state["hazards"] == []
