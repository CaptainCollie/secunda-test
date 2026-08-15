import uvicorn


def main() -> None:
    uvicorn.run("test_a.infrastructure.api.app:app", host="0.0.0.0", port=8000)
