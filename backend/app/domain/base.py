"""Base for every model that crosses the API boundary.

`json_schema_serialization_defaults_required` marks defaulted fields as required in response
schemas (the server always sends them), so generated TypeScript types don't make them optional.
"""

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)
