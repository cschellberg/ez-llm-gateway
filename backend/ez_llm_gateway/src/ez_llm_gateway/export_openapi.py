"""Write the OpenAPI (Swagger) description of the API to a file.

    python -m ez_llm_gateway.export_openapi                  # writes docs/openapi.json
    python -m ez_llm_gateway.export_openapi -o api.json

The file can be opened in https://editor.swagger.io or uploaded to SwaggerHub. The running
server serves the same description live at /openapi.json, with Swagger UI at /docs.
"""
import argparse
import json
from pathlib import Path

from ez_llm_gateway.app import app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=Path("docs/openapi.json"))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
