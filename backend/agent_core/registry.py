"""Static, versioned pack installation. A prompt cannot load a module."""

from pydantic import ValidationError

from .contracts import Contract, Envelope, Fault


class Registry:
    def __init__(self):
        self._types = {}

    def register(self, pack: str, version: str, event: str, model: type[Contract]):
        key = (pack, version, event)
        if key in self._types or not issubclass(model, Contract):
            raise ValueError("invalid registration")
        self._types[key] = model
        return self

    def validate(self, event: Envelope):
        model = self._types.get((event.pack, event.version, event.kind))
        if model is None:
            raise Fault("unsupported_contract", 422)
        try:
            return model.model_validate(event.body)
        except ValidationError:
            raise Fault("invalid_event", 422) from None
