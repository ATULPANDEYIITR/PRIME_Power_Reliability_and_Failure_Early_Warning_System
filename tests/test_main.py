from fastapi import FastAPI

from main import app


def test_main_exports_the_fastapi_application() -> None:
    assert isinstance(app, FastAPI)
    assert app.title.startswith("PRIME")
