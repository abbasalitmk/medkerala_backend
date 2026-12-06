import pytest
from django.core.management import call_command


@pytest.mark.django_db
def test_districts_fixture_and_language(api_client):
    call_command("loaddata", "districts")

    resp_en = api_client.get("/api/v1/districts/")
    assert resp_en.status_code == 200
    data_en = resp_en.json()
    assert len(data_en) == 14
    assert data_en[0]["code"] == "TVM"
    assert data_en[0]["name"] == "Thiruvananthapuram"
    assert data_en[-1]["code"] == "KSD"

    resp_ml = api_client.get("/api/v1/districts/", HTTP_ACCEPT_LANGUAGE="ml")
    assert resp_ml.status_code == 200
    data_ml = resp_ml.json()
    assert data_ml[0]["name"] == "തിരുവനന്തപുരം"
