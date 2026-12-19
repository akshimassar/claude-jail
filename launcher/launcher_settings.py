"""The Launcher's settings file, launcher.yaml: its form (SETTINGS_SCHEMA, a JSON Schema) and how it is
read. What the settings mean is in claude-launcher's docstring (Settings file)."""
import os
import re
from types import SimpleNamespace

import jsonschema
import yaml

# What the settings file may hold; read_settings makes each object with properties a node of the
# config tree (config.files.copy, config.env), with the missing ones empty or their default
STRINGS = {"type": "array", "items": {"type": "string"}}
STRING_MAP = {"type": "object", "propertyNames": {"type": "string"},
              "additionalProperties": {"type": "string"}}
SETTINGS_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "files": {
            "type": "object", "additionalProperties": False,
            "properties": {"copy": STRING_MAP, "read": STRINGS, "write": STRINGS},
        },
        "env": STRING_MAP,
        "api_recorder": {
            "type": "object", "additionalProperties": False,
            "properties": {"enabled": {"type": "boolean", "default": False},
                           "keep_days": {"type": "integer", "minimum": 1, "default": 7}},
        },
    },
}
VAR_RE = re.compile(r"\$(?:(\w+)|\{(\w+)\})", re.ASCII)


class SettingsError(Exception):
    """The settings file cannot be used: the launcher stops."""


def expand(value):
    """*value* with $VAR and ${VAR} replaced from the launcher's environment; an undefined
    variable is a SettingsError."""
    def var(m):
        name = m.group(1) or m.group(2)
        if name not in os.environ:
            raise SettingsError(f"'{value}': ${name} is not defined")
        return os.environ[name]
    return VAR_RE.sub(var, value)


class Loader(yaml.SafeLoader):
    """Refuses a key given twice, of which YAML would take the last."""

    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in mapping:
                raise yaml.constructor.ConstructorError(
                    None, None, f"the key '{key}' is given twice", key_node.start_mark)
            mapping[key] = True
        return super().construct_mapping(node, deep)


def read_settings(path):
    """(config, warnings): the settings in *path* as a tree after SETTINGS_SCHEMA, the strings
    with the variables expanded, and the warnings, on read and write paths that are missing. A
    SettingsError when the file cannot be read, does not fit the schema or uses a variable that is
    not defined."""
    try:
        data = yaml.load(path.read_text(), Loader)
    except (OSError, ValueError, TypeError, yaml.YAMLError) as e:  # ValueError: no UTF-8, no date
        raise SettingsError(f"cannot read the launcher's settings {path}: {e}") from None
    if data is None:  # an empty file
        data = {}
    errors = [f"{': '.join(map(str, e.absolute_path)) or 'the top level'}: {e.message}"
              for e in jsonschema.Draft202012Validator(SETTINGS_SCHEMA).iter_errors(data)]
    if errors:
        raise SettingsError(f"{path}: {'; '.join(errors)}")

    def tree(schema, value):
        if "properties" in schema:
            return SimpleNamespace(**{name: tree(sub, (value or {}).get(name))
                                      for name, sub in schema["properties"].items()})
        if schema["type"] == "object":
            return {expand(k): expand(v) for k, v in (value or {}).items()}
        if schema["type"] == "array":
            return [expand(v) for v in value or []]
        return schema["default"] if value is None else value
    try:
        config = tree(SETTINGS_SCHEMA, data)
    except SettingsError as e:
        raise SettingsError(f"{path}: {e}") from None
    warnings = []
    for key in ("read", "write"):
        for value in getattr(config.files, key):
            if not os.path.exists(value):
                warnings.append(f"{path}: files: {key}: '{value}' does not exist (yet)")
    return config, warnings
