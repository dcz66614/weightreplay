from decimal import Decimal


def test_package_import_and_version():
    import weightreplay

    assert weightreplay.__version__ == "1.0.0"


def test_decimal_arithmetic():
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")
