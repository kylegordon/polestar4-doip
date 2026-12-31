"""Extended diagnostic session: which modules may be asked to enter it.

Asking a module for the extended session (UDS 10 03) is not a read: it changes the module's state until the
tester goes quiet or sends 10 01. It is refused everywhere except `./p4 xscan`, and there only for modules
listed in `catalogue/sessions.yaml`, each with who approved it and why.

Modules in BUILTIN_NEVER cannot be listed. A module goes there only when it has proved dangerous or unreliable on
this car (owner 2026-12-27), so far only the driver assistance computer. Every other module, brakes and airbags
included, is held back by not being listed: it takes the owner's approval by name. The file is validated strictly,
as hazards.yaml is: a bad entry stops the tool instead of quietly widening or losing the rule. A missing file allows
no module.
"""
import os

import yaml

BUILTIN_NEVER = {
    0x1301: "the driver assistance computer has been knocked off the network by plain reads",
}

_CACHE: dict[tuple[str, float | None], dict[int, str]] = {}


def catalogue_path() -> str:
    return os.path.join(os.environ.get("P4_ROOT", os.getcwd()), "catalogue", "sessions.yaml")


def clear_cache() -> None:
    _CACHE.clear()


def load(path: str | None = None) -> dict[int, str]:
    """Modules allowed into the extended session, with the approval text. Cached until the file changes."""
    path = path or catalogue_path()
    try:
        mtime = os.stat(path).st_mtime
    except OSError:
        mtime = None
    key = (path, mtime)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    out: dict[int, str] = {}
    if mtime is not None:
        try:
            with open(path) as f:
                doc = yaml.safe_load(f)
        except (OSError, yaml.YAMLError) as e:
            raise ValueError("cannot read %s: %s" % (path, e)) from e
        doc = [] if doc is None else doc
        if not isinstance(doc, list):
            raise ValueError("%s must be a list of modules" % path)
        for n, raw in enumerate(doc, 1):
            if not isinstance(raw, dict):
                raise ValueError("%s: entry %d is not a mapping" % (path, n))
            extra = set(raw) - {"module", "approved", "why"}
            if extra:
                raise ValueError("%s: entry %d: unknown keys %s" % (path, n, sorted(extra)))
            if not isinstance(raw.get("module"), str):
                raise ValueError("%s: entry %d: module must be a quoted hex string" % (path, n))
            try:
                module = int(raw["module"], 16)
            except ValueError:
                raise ValueError("%s: entry %d: module %r is not hex" % (path, n, raw["module"]))
            for field in ("approved", "why"):
                if not raw.get(field) or not isinstance(raw[field], str):
                    raise ValueError("%s: entry %d: %s is required" % (path, n, field))
            if module in BUILTIN_NEVER:
                raise ValueError("%s: entry %d: %04X can never be listed (%s)" % (path, n, module, BUILTIN_NEVER[module]))
            if module in out:
                raise ValueError("%s: entry %d duplicates %04X" % (path, n, module))
            out[module] = "%s: %s" % (raw["approved"], raw["why"])
    _CACHE[key] = out
    return out


def refusal(target: int) -> str | None:
    """Why `target` may not be asked to change session, or None if it is listed."""
    if target in BUILTIN_NEVER:
        return "%04X can never be asked for the extended session: %s" % (target, BUILTIN_NEVER[target])
    if target not in load():
        if not os.path.exists(catalogue_path()):
            return "%04X is not listed: %s is missing" % (target, catalogue_path())
        return "%04X is not listed in catalogue/sessions.yaml" % target
    return None
