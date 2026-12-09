from datetime import datetime, timedelta
import json

import httpx
import pytest

from planning_aux import azae
from planning_aux.auth import AuthenticationError, LogoutError
from planning_aux.planning import Intervention, UnknownPlanningInfo


ROW = {
    "id": 123,
    "type_planning": 0,
    "type_intervention": "MAD-Direct 5.5% 2024",
    "presta_status": "not_started",
    "validated": False,
    "effective": False,
    "beneficiaire": "  EXEMPLE   Camille ",
    "start": "2026-12-03 08:00:00",
    "end": "2026-12-03 09:30:00",
}

USER = {
    "token": "test-token",
    "user_type": "Usager",
    "usagers_contact": {"test": {}},
    "agence": {"code_etablissement": "test-agency"},
    "infos": {"matricule": "test-account"},
}


def mock_client(monkeypatch, handler):
    client = httpx.Client(base_url=azae.API_URL, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(azae.httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(azae, "get_password", lambda entry: "test-password")
    return client


def test_parses_times_duration_and_intervenant():
    assert azae.parse_interventions([ROW], month="2026-12") == [
        Intervention("123", "EXEMPLE Camille", datetime(2026, 12, 3, 8), timedelta(minutes=90), False),
    ]


def test_cancelled_prestations_are_excluded_but_completed_are_kept():
    cancelled = {**ROW, "validated": True}
    completed = {**ROW, "id": 456, "validated": True, "effective": True, "presta_status": "completed"}
    assert [item.source_id for item in azae.parse_interventions([cancelled, completed], month="2026-12")] == ["456"]


@pytest.mark.parametrize("change", [
    {"id": True}, {"id": None}, {"type_planning": 2}, {"type_intervention": "Nouveau produit"},
    {"presta_status": "new"}, {"presta_status": {}}, {"validated": "false"},
    {"effective": None}, {"beneficiaire": None}, {"start": "invalid"},
    {"end": "2026-12-03 08:00:00"}, {"start": "2026-11-03 08:00:00"},
])
def test_unknown_information_is_not_silently_ignored(change):
    with pytest.raises(UnknownPlanningInfo):
        azae.parse_interventions([{**ROW, **change}], month="2026-12")


def test_empty_planning_is_distinct_from_invalid_payload_and_duplicate_ids():
    assert azae.parse_interventions([], month="2026-12") == []
    for payload in ({}, [None], [ROW, ROW]):
        with pytest.raises(UnknownPlanningInfo):
            azae.parse_interventions(payload, month="2026-12")


@pytest.mark.parametrize(("month", "expected_end"), [
    ("2026-12", "2026-12-31"),
    ("2027-01", "2027-01-31"),
    ("2027-02", "2027-02-28"),
    ("2028-02", "2028-02-29"),
])
def test_fetches_requested_month_and_logs_out(monkeypatch, month, expected_end):
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path == "/api/login":
            assert json.loads(request.content) == {"email": "test-login", "password": "test-password"}
            return httpx.Response(200, json={"data": {"user": USER}})
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.url.path == "/api/logout":
            return httpx.Response(200, json={})
        assert request.url.path == "/api/get_liste_heures"
        assert json.loads(request.content) == {
            "type": "Usager", "code_agence": "test-agency", "matricule": "test-account",
            "matricules": None, "start": month + "-01", "end": expected_end,
        }
        return httpx.Response(200, json=[{
            **ROW, "start": month + "-03 08:00:00", "end": month + "-03 09:30:00",
        }])

    client = mock_client(monkeypatch, handler)
    assert len(azae.get_interventions("test-login", month=month)) == 1
    assert requests == ["/api/login", "/api/get_liste_heures", "/api/logout"]
    assert "Authorization" not in client.headers
    assert client.is_closed


@pytest.mark.parametrize("failure", ["http", "json", "format", "context", "logout"])
def test_failure_is_explicit_and_authenticated_session_is_closed(monkeypatch, failure):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.url.path == "/api/login":
            user = {**USER, "user_type": "Salarié"} if failure == "context" else USER
            return httpx.Response(200, json={"data": {"user": user}})
        if request.url.path == "/api/logout":
            return httpx.Response(503 if failure == "logout" else 200)
        if failure == "http":
            return httpx.Response(503)
        if failure == "json":
            return httpx.Response(200, text="invalid")
        return httpx.Response(200, json={} if failure == "format" else [ROW])

    client = mock_client(monkeypatch, handler)
    error = httpx.HTTPStatusError if failure == "http" else LogoutError if failure == "logout" else UnknownPlanningInfo
    with pytest.raises(error):
        azae.get_interventions("test-login", month="2026-12")
    assert paths[-1] == "/api/logout"
    assert client.is_closed


def test_refused_login_does_not_fetch_planning(monkeypatch):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(401)

    mock_client(monkeypatch, handler)
    with pytest.raises(AuthenticationError):
        azae.get_interventions("test-login", month="2026-12")
    assert paths == ["/api/login"]
