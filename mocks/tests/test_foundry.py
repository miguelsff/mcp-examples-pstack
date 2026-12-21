def test_scenario_catalog_rejects_extra_query_parameters(client):
    assert client.request("GET", "/foundry/scenarios").status_code == 200
    response = client.request("GET", "/foundry/scenarios?extra=1")
    assert response.status_code == 422
    assert response.json() == {"code": "invalid_input"}
