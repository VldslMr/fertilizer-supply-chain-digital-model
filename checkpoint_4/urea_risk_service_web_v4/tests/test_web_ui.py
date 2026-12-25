"""Web UI is additive: the original API root and static page are both available."""
def test_web_ui(client):
    page = client.get("/ui/")
    assert page.status_code == 200
    assert "Морская доставка" in page.text
    assert client.get("/ui/app.js").status_code == 200
    assert client.get("/ui/style.css").status_code == 200
    assert client.get("/").json()["docs"] == "/docs"
