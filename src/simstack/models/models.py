import base64
import logging
from typing import List, Optional, TypeVar

from simstack.models.document import EmbeddedModel, Field, Model

from simstack.models.parameters import Parameters
from simstack.models.pickle_models import FunctionPickle

logger = logging.getLogger("Models")

T = TypeVar("T")


class ModelMapping(Model):
    """
    name: shorthand - must be unique
    mapping: full name - path relative to project root in module.module.class/function format
    """

    name: str
    mapping: str
    version: Optional[str] = None
    repository_revision: Optional[str] = None
    repository_version: Optional[int] = None
    commit_sha: Optional[str] = None
    registration_extras: List[str] = Field(default_factory=list)
    previous_versions_count: int = 0
    json_schema: Optional[str] = None
    value_schema: Optional[str] = None
    ui_schema: Optional[str] = None


class DataMapping(EmbeddedModel):
    name: str
    mapping: str
    description: Optional[str] = ""
    version: Optional[str] = None


class NodeModel(Model):
    name: str
    function_mapping: str
    version: Optional[str] = None
    repository_revision: Optional[str] = None
    repository_version: Optional[int] = None
    commit_sha: Optional[str] = None
    registration_extras: List[str] = Field(default_factory=list)
    previous_versions_count: int = 0
    input_mappings: List[DataMapping]
    result_mappings: List[DataMapping] = Field(default_factory=list)
    called_nodes: List[str] = Field(default_factory=list)
    description: Optional[str] = ""
    favorite: bool = False
    default_parameters: Parameters
    # Reference to FunctionPickle if available.
    pickle_function: Optional[FunctionPickle] = None

    model_config = {
        "json_encoders": {bytes: lambda b: base64.b64encode(b).decode("ascii")},
    }
