from anpr.vote import PlateVoter


def voter(*reads):
    v = PlateVoter()
    for text, conf, width in reads:
        v.add(text, conf, width)
    return v


def test_empty():
    assert PlateVoter().result() is None


def test_each_character_is_voted_even_if_no_reading_is_ever_right():
    result = voter(
        ("XA01AB1234", 0.9, 120),
        ("KX01AB1234", 0.9, 120),
        ("KA0XAB1234", 0.9, 120),
        ("KA01AB1234", 0.1, 120),
        ("KA01AB123X", 0.9, 120),
    ).result()
    assert result.text == "KA01AB1234"
    assert result.reads == 5
    assert 0.5 < result.agreement < 1.0


def test_dominant_length_wins():
    result = voter(("KA01AB123", 0.9, 120), ("KA01AB1234", 0.8, 120), ("KA01AB1234", 0.8, 120))
    assert result.result().text == "KA01AB1234"


def test_large_plates_outweigh_many_tiny_ones():
    result = voter(("KA01AB1111", 0.9, 30), ("KA01AB1111", 0.9, 30), ("KA01AB2222", 0.9, 150))
    assert result.result().text == "KA01AB2222"
    assert result.result().confidence == 0.9
