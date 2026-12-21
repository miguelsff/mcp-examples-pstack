from pydantic import BaseModel

from mcp_server.shared.models.transaction import Model as FraudModel


def schema(model: type[BaseModel]) -> dict:
    document = model.model_json_schema()
    # Solo los modelos de fraude necesitan los alias del contrato v1.
    if not issubclass(model, FraudModel):
        return document
    definitions = document.pop("$defs", {})
    aliases = {"TransactionPair": "pair", "Transaction": "transaction"}

    def clean(node: dict):
        if "$ref" in node:
            key = node["$ref"].split("/")[-1]
            if key in aliases:
                node["$ref"] = "#/$defs/" + aliases[key]
            else:
                node.pop("$ref")
                node.update(definitions[key])
        if isinstance(node.get("title"), str):
            node.pop("title")
        for child in node.values():
            if isinstance(child, dict):
                clean(child)
            elif isinstance(child, list):
                for item in child:
                    if isinstance(item, dict):
                        clean(item)

    clean(document)
    if shared := {aliases[k]: v for k, v in definitions.items() if k in aliases}:
        clean(shared)
        document["$defs"] = shared
    document["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return document
