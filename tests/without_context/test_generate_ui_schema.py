import pytest
from odmantic import EmbeddedModel, Model, Reference
from pydantic import ValidationError

from simstack.models import SpecificDataSetSelection, StringData, simstack_model


def test_generate_ui_schema_uses_nested_model_import_path():
    @simstack_model
    class NestedPluginModel(EmbeddedModel):
        value: str = "default"

    @simstack_model
    class ParentModel(Model):
        nested: NestedPluginModel

    ui_schema = ParentModel.ui_schema()

    assert ui_schema["nested"] == {
        "ui:field": "GenericFormField",
        "ui:options": {
            "model": f"{NestedPluginModel.__module__}.NestedPluginModel",
            "accordion": "true",
        },
    }


@simstack_model
class SpecificDataSetSelectionInput(Model):
    preset: SpecificDataSetSelection = Reference()


def test_specific_dataset_selection_schema_and_form_seed():
    schema = SpecificDataSetSelection.json_schema()
    input_ui_schema = SpecificDataSetSelectionInput.ui_schema()
    preset = SpecificDataSetSelection.from_dict(
        {
            "dataset_type": {"value": "spectra"},
            "dataset_name": {"value": "sample"},
            "section_name": {"value": "default"},
        }
    )
    input_model = SpecificDataSetSelectionInput(preset=preset)

    assert schema["required"] == ["dataset_type"]
    assert input_ui_schema["preset"] == {
        "ui:field": "GenericFormField",
        "ui:options": {
            "model": "simstack.models.dataset.SpecificDataSetSelection",
            "accordion": "true",
        },
    }
    assert isinstance(input_model.preset.dataset_type, StringData)
    assert isinstance(input_model.preset.dataset_name, StringData)
    assert isinstance(input_model.preset.section_name, StringData)
    assert input_model.preset.dataset_type.value == "spectra"


def test_specific_dataset_selection_accepts_omitted_and_blank_optionals():
    omitted = SpecificDataSetSelection(dataset_type=StringData(value="spectra"))
    blank = SpecificDataSetSelection(
        dataset_type=StringData(value="spectra"),
        dataset_name=StringData(value="  "),
        section_name={"value": "\t"},
    )

    assert omitted.dataset_name is None
    assert omitted.section_name is None
    assert blank.dataset_name is None
    assert blank.section_name is None


def test_specific_dataset_selection_requires_dataset_type():
    with pytest.raises(ValidationError):
        SpecificDataSetSelection()


@pytest.mark.parametrize("value", ["", " ", "\t\n"])
def test_specific_dataset_selection_rejects_blank_dataset_type(value):
    with pytest.raises(ValidationError, match="dataset_type must not be blank"):
        SpecificDataSetSelection(dataset_type=StringData(value=value))
