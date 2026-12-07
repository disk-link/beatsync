import json


def test_load_keeps_style(tmp_path):
    import project_io
    p = str(tmp_path / "b.bsproj")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"format": "beatsync-project", "version": 1,
                   "style": "hud"}, f)
    back = project_io.load(p)
    assert back["style"] == "hud"
    assert back.get("palette", "") == ""


def test_rejects_foreign_json(tmp_path):
    import pytest

    import project_io
    p = str(tmp_path / "c.bsproj")
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"hello": 1}, f)
    with pytest.raises(ValueError):
        project_io.load(p)
