import presets


def test_builtin_presets_exist():
    items = presets.all_presets()
    assert len(items) >= 7
    assert any("bauhaus" in (it.get("style") or "") for it in items)


def test_palette_hex_known():
    assert len(presets.PALETTE_HEX["classic"]) >= 3
