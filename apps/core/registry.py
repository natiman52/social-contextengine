import importlib
import pkgutil

_REGISTRY: dict[str, dict[str, type]] = {"source": {}, "ai": {}, "publisher": {}}
_CATEGORIES = frozenset(_REGISTRY)


def register_plugin(category: str, name: str):
    if category not in _CATEGORIES:
        raise ValueError(f"Unknown plugin category {category}")

    def decorator(cls):
        _REGISTRY[category][name] = cls
        cls.plugin_category = category
        cls.plugin_name = name
        return cls

    return decorator


def plugin_names(category: str) -> list[str]:
    return sorted(_REGISTRY.get(category, {}))


def get_plugin(category: str, name: str) -> type:
    try:
        return _REGISTRY[category][name]
    except KeyError as exc:
        raise LookupError(f"No {category} plugin named {name}") from exc


def autodiscover() -> None:
    import plugins

    prefix = plugins.__name__ + "."
    for module_info in pkgutil.walk_packages(plugins.__path__, prefix):
        if module_info.ispkg:
            continue
        importlib.import_module(module_info.name)
