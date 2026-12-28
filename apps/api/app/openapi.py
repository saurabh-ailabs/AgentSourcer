"""Print the API's OpenAPI schema (input for packages/api-client): python -m app.openapi"""

import json

from app.main import app

print(json.dumps(app.openapi(), indent=2))
