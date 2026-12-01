from framework.api import ApiClient, ApiResponseValidator


def test_api_package_exports_public_classes():
    assert ApiClient.__name__ == "ApiClient"
    assert ApiResponseValidator.__name__ == "ApiResponseValidator"


def test_api_package_defines_public_exports():
    from framework import api

    assert api.__all__ == [
        "ApiClient",
        "ApiResponseValidator",
    ]