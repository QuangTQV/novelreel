"""Các video của cùng một bộ truyện dùng chung hồ sơ: sửa ở một video thì các video khác đổi theo."""

import json

from . import project, story

FIELDS = ("look", "role", "address", "aliases")


def family(key: str) -> list[str]:
    """Các dự án nối với `key` qua “Tiếp theo của”, xa mấy đời cũng tính, không gồm chính nó."""
    links: dict[str, set] = {}
    for path in project.home().glob("*/project.json"):
        try:
            before = (project.load(path.parent.name).get("after") or {}).get("key")
        except (ValueError, OSError, json.JSONDecodeError):
            continue
        if before:  # video trước đã xóa vẫn nối được các video sau với nhau
            links.setdefault(before, set()).add(path.parent.name)
            links.setdefault(path.parent.name, set()).add(before)
    seen, waiting = {key}, [key]
    while waiting:
        for near in links.get(waiting.pop(), ()):
            if near not in seen:
                seen.add(near)
                waiting.append(near)
    return sorted(k for k in seen - {key} if (project.home() / k / "project.json").exists())


def _table(says: str) -> dict:
    return {a.strip(): b.strip() for a, sep, b in (line.partition("=") for line in (says or "").splitlines()) if sep and a.strip()}


def _apply(p: dict, old: dict, new: dict, moves: list[tuple[str, str]]) -> None:
    """Chỉ đổi chỗ còn giống hệt bản cũ, để không ghi đè phần đã sửa riêng cho video này."""
    now = dict(moves)
    for was, name in moves:
        mine = {q["name"]: q for q in p["people"]}
        if was in mine and name in mine:
            story.join(p, name, was)
        elif was in mine:
            mine[was]["name"] = name
            story.rename(p, was, name, everywhere=True)
    before = {now.get(q["name"], q["name"]): q for q in reversed(old["people"])}
    for q in new["people"]:
        target, last = next((x for x in p["people"] if x["name"] == q["name"]), None), before.get(q["name"])
        for field in FIELDS if target and last else ():
            if q.get(field) != last.get(field) and (target.get(field) or "") == (last.get(field) or ""):
                target[field] = q.get(field)

    def pairs(data):
        return {(now.get(k["from"], k["from"]), now.get(k["to"], k["to"]), k["since"]): (k["self"], k["call"]) for k in data.get("pairs", [])}

    was, fresh, names = pairs(old), pairs(new), {q["name"] for q in p["people"]}
    mine = p.setdefault("pairs", [])
    for at, said in was.items():
        if fresh.get(at) == said:
            continue
        for k in [k for k in mine if (k["from"], k["to"]) == at[:2] and (k["self"], k["call"]) == said]:
            if at in fresh:
                k["self"], k["call"] = fresh[at]
            elif k["since"] in (at[2], 0):
                mine.remove(k)
    for (a, b, since), said in fresh.items():
        if (a, b, since) not in was and {a, b} <= names and not any((k["from"], k["to"], k["since"]) == (a, b, since) for k in mine):
            mine.append({"from": a, "to": b, "self": said[0], "call": said[1], "since": since})

    looks = {q["name"]: q["look"] for q in old["places"]}
    for q in new["places"]:
        for target in p["places"]:
            if target["name"] == q["name"] and q["name"] in looks and target["look"] == looks[q["name"]]:
                target["look"] = q["look"]
    if p.get("style", "") == old.get("style", ""):
        p["style"] = new.get("style", "")
    was, fresh, own = _table(old.get("says", "")), _table(new.get("says", "")), _table(p.get("says", ""))
    merged = dict(own)
    for name in {**was, **fresh}:
        if fresh.get(name) != was.get(name) and own.get(name) == was.get(name):
            merged.pop(name, None)
            if name in fresh:
                merged[name] = fresh[name]
    if merged != own:
        p["says"] = "\n".join(f"{a} = {b}" for a, b in merged.items())


def spread(key: str, old: dict, new: dict, moves: list[tuple[str, str]]) -> int:
    """Đưa các chỗ vừa sửa ở `key` sang video cùng bộ. Trả về số video có thay đổi."""
    if not moves and all(old.get(k) == new.get(k) for k in ("people", "pairs", "places", "style", "says")):
        return 0
    changed = 0
    for other in family(key):
        with project.LOCK:
            before = json.dumps(project.load(other), sort_keys=True)
            changed += json.dumps(project.edit(other, lambda p: _apply(p, old, new, moves)), sort_keys=True) != before
    return changed
