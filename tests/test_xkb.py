from keylayout import xkb


def test_descriptions_match_umbriel_runtime_names():
    assert xkb.description("latam") == "Spanish (Latin American)"
    assert xkb.description("us") == "English (US)"
    assert xkb.description("es") == "Spanish"
    assert xkb.description("latam(dvorak)") == "Spanish (Latin American, Dvorak)"
    assert xkb.description("us(dvorak)") == "English (Dvorak)"


def test_reverse_lookup_by_description():
    assert xkb.code_for_name("Spanish (Latin American)") == "latam"
    assert xkb.code_for_name("English (US)") == "us"
    assert xkb.code_for_name("latam") == "latam"
    assert xkb.code_for_name("Spanish (Latin American, Dvorak)") == "latam(dvorak)"
    assert xkb.code_for_name("English (Dvorak)") == "us(dvorak)"
    assert xkb.code_for_name("no existe") is None


def test_parse_spec():
    assert xkb.parse_spec("latam") == ("latam", "")
    assert xkb.parse_spec("latam(dvorak)") == ("latam", "dvorak")
    assert xkb.parse_spec(" latam( dvorak ) ") == ("latam", "dvorak")
    assert xkb.normalize_spec(" latam( dvorak ) ") == "latam(dvorak)"


def test_variants_in_catalog_and_pseudo_layouts_excluded():
    specs = {e.spec for e in xkb.catalog()}
    assert "latam(dvorak)" in specs
    assert "us(dvorak)" in specs
    assert "us(colemak)" in specs
    assert "es(nodeadkeys)" in specs
    assert "custom" not in specs
    assert all(e.code != "custom" for e in xkb.catalog())
    assert xkb.is_valid_spec("us(dvorak)")
    assert not xkb.is_valid_spec("custom")
    assert not xkb.is_valid_spec("latam(noexiste)")
    assert len(xkb.catalog()) > 400


def test_search_filters_by_code_and_name():
    codes = [e.code for e in xkb.search("latam")]
    assert "latam" in codes
    assert all(
        "latam" in e.code or "latam" in e.description.lower() or "latam" in e.spec
        for e in xkb.search("LATAM")
    )
    dvorak = xkb.search("dvorak")
    assert any(e.spec == "latam(dvorak)" for e in dvorak)
    assert any(e.spec == "us(dvorak)" for e in dvorak)
    assert xkb.search("") == list(xkb.catalog())
    assert len(xkb.catalog()) > 50


def test_unknown_code_falls_back_to_code():
    assert xkb.description("xyzzz") == "xyzzz"
