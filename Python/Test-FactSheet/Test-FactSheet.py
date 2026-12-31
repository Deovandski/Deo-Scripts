#!/usr/bin/env python3
"""Checks what a game made against a list of facts and limits: is it still the same place?

Usage:
    python3 Test-FactSheet.py example-sheet.json                              # is the fact sheet itself whole?
    python3 Test-FactSheet.py example-sheet.json --made castle.json           # what a game made; exit 1 when a limit is broken
    python3 Test-FactSheet.py example-sheet.json --write-examples examples    # one that keeps every limit, and one broken file a limit
    python3 Test-FactSheet.py example-sheet.json --test-examples examples     # the good one passes, and each broken one is caught

A place that changes (a castle whose rooms move every night, a cave that shifts)
can be in several games, each in its own engine and its own look. The fact sheet
says what is true about it, what its limits are and what each game may decide.
A game writes what it made in a small JSON file, and this says which limits it
breaks. It reads the two files and never the game's code, so it is the same
check for every engine.

Needs Python 3.8 or newer, and facts.schema.json and made.schema.json beside it.

Ported from Vraki Atlas (Deovandski/vraki-atlas: tools/facts.ts, src/facts/).
The file format is the same, so its fact sheets work here too.
"""
import argparse
import json
import math
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FORMAT = 1
ENOUGH = 20            # how many days of each state the check wants before it compares averages
LISTS = ("facts", "changes", "states", "groups", "rooms", "beings", "fixed", "effects", "limits", "free")
# Which list the `about` of a limit's test is in.
ABOUT = {"at-most-beings": "beings", "at-most-rooms": "rooms", "at-least-group": "groups", "groups-joined": "groups",
         "average-way": "fixed", "changes": "changes"}


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ the shape of a file

def misfits(value, shape, at="the file"):
    """Does a value have the shape a schema file gives? It knows only what the two schemas use. Returns what is wrong."""
    if "enum" in shape and value not in shape["enum"]:
        return [f"{at} is {json.dumps(value)}, not one of {', '.join(shape['enum'])}"]
    kind = shape.get("type")
    if kind == "array":
        if not isinstance(value, list):
            return [f"{at} is not a list"]
        return [m for i, v in enumerate(value) for m in
                misfits(v, shape["items"], f"{at}, {(v.get('id') if isinstance(v, dict) else None) or f'line {i + 1}'}")]
    if kind == "object":
        if not isinstance(value, dict):
            return [f"{at} is not a set of fields"]
        known = shape["properties"]
        return ([f'{at} has no "{k}"' for k in shape["required"] if k not in value]
                + [f'{at} has an unknown "{k}"' for k in value if k not in known]
                + [m for k in value if k in known for m in misfits(value[k], known[k], f"{at}, {k}")])
    if kind == "integer":
        whole = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value == int(value)
        if whole and value >= shape.get("minimum", value) and abs(value) < 2 ** 53:
            return []
        return [f"{at} is not a whole number" + (f" from {shape['minimum']} up" if "minimum" in shape else "")]
    if not isinstance(value, str):
        return [f"{at} is not text"]
    if "pattern" in shape and ("\n" in value or not re.search(shape["pattern"], value)):
        return [f'{at} is "{value}": an id is small letters, numbers and dashes']
    return []


def problems(f):
    """Everything wrong with a fact sheet: its shape, ids used twice, and names that point at nothing."""
    out = misfits(f, read(os.path.join(HERE, "facts.schema.json")))
    if out:
        return out
    ids = {name: [r["id"] for r in f[name]] for name in LISTS}
    out += [f'{name}: the id "{i}" is used twice' for name in LISTS for i in sorted(set(ids[name])) if ids[name].count(i) > 1]

    def need(where, id, who):
        if id not in ids[where]:
            out.append(f'{who} points at "{id}", which is not in {where}')
    if f["format"] != FORMAT:
        out.append(f"it has format {f['format']}, and this check reads format {FORMAT}")
    for name in ("facts", "rooms", "beings", "fixed", "effects", "limits"):
        out += [f'{name}: "{r["id"]}" says it is written, with no source' for r in f[name] if r["basis"] == "written" and not r["source"]]
    for r in f["rooms"]:
        need("groups", r["group"], f'the room "{r["id"]}"')
    if not any(r["group"] == "way" for r in f["rooms"]):
        out.append('no room is in the group "way", the ways in and through')
    for r in f["fixed"]:
        need("rooms", r["room"], f'the fixed spot "{r["id"]}"')
    for name, word in (("changes", "change"), ("effects", "effect"), ("limits", "limit")):
        for r in f[name]:
            need("facts", r["because"], f'the {word} "{r["id"]}"')
    for i, s in enumerate(f["states"]):
        if s["level"] != i + 1:
            out.append(f'the states are not in order: "{s["id"]}" is number {i + 1} and has level {s["level"]}')
    for r in f["limits"]:
        if r["test"] not in TESTS:
            out.append(f'the limit "{r["id"]}" uses the test "{r["test"]}", which the check doesn\'t know')
        if r["test"] in ABOUT:
            need(ABOUT[r["test"]], r["about"], f'the limit "{r["id"]}"')
    return out


# ------------------------------------------------------------------ the tests a limit can name

class Untested(Exception):
    """Too little in the file to tell."""


def total(d, of):
    return sum(x["count"] for x in d["lives"] if of(x))


def each(m, ok):
    return [f"day {d['day']}" for d in m["days"] if not ok(d)]


def mean(n):
    return sum(n) / len(n)


def neighbours(d):
    near = {r["id"]: [] for r in d["rooms"]}
    for w in d["ways"]:
        near[w["a"]].append((w["b"], w["steps"]))
        near[w["b"]].append((w["a"], w["steps"]))
    return near


def distances(d, starts):
    """The shortest way from any start to each room, in steps."""
    near, far, open_ = neighbours(d), {}, {s: 0 for s in starts}
    while open_:
        id = min(open_, key=open_.get)
        far[id] = n = open_.pop(id)
        for to, steps in near[id]:
            if to not in far and n + steps < open_.get(to, math.inf):
                open_[to] = n + steps
    return far


def plan(d):
    """The same rooms joined the same way, whatever order they are listed in. Who is inside doesn't count."""
    return (sorted((r["id"], r["kind"], r["floor"]) for r in d["rooms"]), sorted(sorted((w["a"], w["b"])) for w in d["ways"]))


def by_id(rows, id):
    return next((r for r in rows if r["id"] == id), None)


def known_rooms(m, limit, f):
    groups = {g["id"] for g in f["groups"]}

    def ok(r):
        kind = by_id(f["rooms"], r["kind"])
        return kind["group"] == r["group"] if kind else r["group"] in groups
    return each(m, lambda d: all(ok(r) for r in d["rooms"]))


def known_beings(m, limit, f):
    known = {b["id"] for b in f["beings"]}
    return each(m, lambda d: all(x["own"] == 1 or x["being"] in known for x in d["lives"]))


def all_reached(m, limit, f):
    return each(m, lambda d: len(distances(d, d["starts"])) == len(d["rooms"]))


def changes(m, limit, f):
    every = by_id(f["changes"], limit["about"])["every"]
    days = {d["day"]: d for d in m["days"]}
    pairs = [(d, days[d["day"] + every]) for d in m["days"] if d["day"] + every in days]
    if not pairs:
        raise Untested(f"it needs two days, {every} apart")
    return [f"day {b['day']}" for a, b in pairs if plan(a) == plan(b)]


def rises_with_state(m, limit, f):
    hostile = {b["id"] for b in f["beings"] if b["hostile"] == 1}
    by = [[total(d, lambda x: x["own"] == 1 or x["being"] in hostile) for d in m["days"] if d["state"] == s["id"]] for s in f["states"]]
    if any(len(n) < ENOUGH for n in by):
        raise Untested(f"it needs {ENOUGH} days of each state")
    return [f"{f['states'][i]['name']} ({mean(by[i]):.1f}) is not above {f['states'][i - 1]['name']} ({mean(by[i - 1]):.1f})"
            for i in range(1, len(by)) if not mean(by[i]) > mean(by[i - 1])]


def at_most_beings(m, limit, f):
    return each(m, lambda d: total(d, lambda x: x["being"] == limit["about"]) <= limit["number"])


def at_most_rooms(m, limit, f):
    return each(m, lambda d: sum(r["kind"] == limit["about"] for r in d["rooms"]) <= limit["number"])


def at_least_group(m, limit, f):
    return each(m, lambda d: sum(r["group"] == limit["about"] for r in d["rooms"]) >= limit["number"])


def groups_joined(m, limit, f):
    """On each floor, the rooms of a group are joined, straight or through rooms of the group `about` and ways in and out."""
    between = {limit["about"], "way"}

    def ok(d):
        near, by, done = neighbours(d), {r["id"]: r for r in d["rooms"]}, set()
        for r in d["rooms"]:
            key = (r["floor"], r["group"])
            if r["group"] in between or key in done:
                continue
            done.add(key)
            got, line = {r["id"]}, [r["id"]]
            while line:
                for to, _ in near[line.pop()]:
                    n = by[to]
                    if to not in got and n["floor"] == r["floor"] and (n["group"] == r["group"] or n["group"] in between):
                        got.add(to)
                        line.append(to)
            if any((x["floor"], x["group"]) == key and x["id"] not in got for x in d["rooms"]):
                return False
        return True
    return each(m, ok)


def has_fixed(m, limit, f):
    """Every fixed spot is there, once, as its own kind of room, and people come in by exactly the ones that are ways in."""
    def ok(d, x):
        here = [r for r in d["rooms"] if r["fixed"] == x["id"]]
        return len(here) == 1 and here[0]["kind"] == x["room"] and (here[0]["id"] in d["starts"]) == (x["way_in"] == 1)
    return each(m, lambda d: all(ok(d, x) for x in f["fixed"]))


def average_way(m, limit, f):
    """From each way in, the shortest way to a fixed spot is `number` steps on average, give or take `within`. A way in that
    doesn't lead there that day is left out, as long as another one does."""
    if len(m["days"]) < ENOUGH:
        raise Untested(f"it needs {ENOUGH} days")
    steps = []
    for d in m["days"]:
        spot = next((r["id"] for r in d["rooms"] if r["fixed"] == limit["about"]), "")
        there = [far[spot] for far in (distances(d, [s]) for s in d["starts"]) if spot in far]
        if not there:
            return ["some days it can't be reached"]
        steps += there
    return [] if abs(mean(steps) - limit["number"]) <= limit["within"] else [f"it is {mean(steps):.1f}"]


# A new test is a function above, a line here and in facts.schema.json, and a way to break it in BREAK.
TESTS = {"known-rooms": known_rooms, "known-beings": known_beings, "all-reached": all_reached, "changes": changes,
         "rises-with-state": rises_with_state, "at-most-beings": at_most_beings, "at-most-rooms": at_most_rooms,
         "at-least-group": at_least_group, "groups-joined": groups_joined, "has-fixed": has_fixed, "average-way": average_way}


def check(f, m):
    """What a game made, against its fact sheet. `always` limits that don't hold are broken. A `usually` limit may differ
    when the file says why under `reasons`."""
    out = {"unreadable": misfits(m, read(os.path.join(HERE, "made.schema.json"))),
           "broken": [], "unexplained": [], "explained": [], "untested": []}
    odd = out["unreadable"]
    if odd:
        return out
    if m["format"] != FORMAT:
        odd.append(f"it has format {m['format']}, and this check reads format {FORMAT}")
    if m["place"] != f["place"]:
        odd.append(f'it is for "{m["place"]}", not "{f["place"]}"')
    if not m["days"]:
        odd.append("it has no days")
    states = {s["id"] for s in f["states"]} or {""}
    for d in m["days"]:
        if d["state"] not in states:
            odd.append(f'day {d["day"]} has the state "{d["state"]}", which {f["name"]} doesn\'t have')
        ids = {r["id"] for r in d["rooms"]}
        if len(ids) != len(d["rooms"]):
            odd.append(f"day {d['day']} uses a room id twice")
        if not d["starts"] or not {*d["starts"], *(w[k] for w in d["ways"] for k in "ab"), *(x["room"] for x in d["lives"])} <= ids:
            odd.append(f"day {d['day']} has no way in, or names a room it doesn't have")
    if odd:
        return out
    for limit in f["limits"]:
        found = {"limit": limit["id"], "says": limit["says"]}
        reason = next((r["says"] for r in m["reasons"] if r["limit"] == limit["id"] and r["says"].strip()), None)
        try:
            where = TESTS[limit["test"]](m, limit, f)
        except Untested as e:
            out["untested"].append({**found, "where": [str(e)]})
            continue
        if not where:
            continue
        found["where"] = where
        if limit["strength"] == "always":
            out["broken"].append(found)
        elif reason:
            out["explained"].append({**found, "reason": reason})
        else:
            out["unexplained"].append(found)
    return out


# ------------------------------------------------------------------ examples, made only from the fact sheet

def example(f, day, state, salt=0):
    """One day of the place, plain on purpose: a middle room on each floor, and a wing or two of rooms in a row beside it.
    The same day and state always give the same rooms. It shows what the limits allow. A game makes its own."""
    dice = random.Random(f"{f['place']} {day} {state} {salt}")

    def below(n):
        return int(dice.random() * n)

    def most(test, about):
        return min([x["number"] for x in f["limits"] if x["test"] == test and x["about"] == about], default=math.inf)
    d = {"day": day, "state": state, "starts": [], "rooms": [], "ways": [], "lives": []}
    used = {}
    loose = next((x["about"] for x in f["limits"] if x["test"] == "groups-joined"), "way")
    fixed_kinds = {x["room"] for x in f["fixed"]}

    def add(kind, floor, fixed=""):
        id = f"{floor}-{sum(r['floor'] == floor for r in d['rooms']) + 1}"
        d["rooms"].append({"id": id, "kind": kind["id"], "group": kind["group"], "floor": floor, "fixed": fixed})
        used[kind["id"]] = used.get(kind["id"], 0) + 1
        return id

    def join(a, b, steps=1):
        d["ways"].append({"a": a, "b": b, "steps": steps})

    def kind_of(group):
        """A kind of room of a group that is still allowed. One with a limit is a rare find."""
        free = [k for k in f["rooms"] if k["group"] == group and k["id"] not in fixed_kinds and used.get(k["id"], 0) < most("at-most-rooms", k["id"])]
        common = [k for k in free if most("at-most-rooms", k["id"]) == math.inf]
        pool = free if free and (not common or not below(4)) else common
        return pool[below(len(pool))] if pool else None
    way = [k for k in f["rooms"] if k["group"] == "way"]
    for x in (x for x in f["fixed"] if x["way_in"] == 1):
        d["starts"].append(add(by_id(f["rooms"], x["room"]), 1, x["id"]))
    if not d["starts"]:
        d["starts"].append(add(way[0], 1))

    wings = [g["id"] for g in f["groups"] if g["id"] not in ("way", loose)]
    before = d["starts"]
    for floor in (1, 2):
        hub = add(kind_of(loose) or way[-1], floor)
        for b in before:
            join(b, hub)
        for _ in range(below(2)):
            kind = kind_of(loose)
            if kind:
                join(hub, add(kind, floor))
        for group in dice.sample(wings, min(len(wings), 1 + below(2))):
            last = hub
            for _ in range(2 + below(3)):
                kind = kind_of(group)
                if kind:
                    id = add(kind, floor)
                    join(last, id)
                    last = id
        before = [hub]
    for x in (x for x in f["limits"] if x["test"] == "at-least-group"):
        while sum(r["group"] == x["about"] for r in d["rooms"]) < x["number"] and kind_of(x["about"]):
            join(before[0], add(kind_of(x["about"]), 2))
    # The spots that never move, each on a floor of its own.
    for i, x in enumerate(x for x in f["fixed"] if x["way_in"] != 1):
        id = add(by_id(f["rooms"], x["room"]), 3 + i, x["id"])
        far = next((q for q in f["limits"] if q["test"] == "average-way" and q["about"] == x["id"]), None)
        if far:
            steps = max(1, far["number"] + (0, 1, -1)[day % 3] * min(1, far["within"]))
            for s in d["starts"]:
                join(s, id, steps)
        else:
            join(before[0], id)
    # Who is there: nobody by the way in, and more as the state gets worse. A being with a limit stays under it.
    level = (by_id(f["states"], state) or {"level": 1})["level"]
    inside = [r["id"] for r in d["rooms"] if r["group"] != "way"] or [d["rooms"][-1]["id"]]
    enemies = [b for b in f["beings"] if b["hostile"] == 1]
    many, left = [b for b in enemies if most("at-most-beings", b["id"]) == math.inf], 4 * level + below(3)
    for b in enemies:
        cap = most("at-most-beings", b["id"])
        for _ in range(0 if cap == math.inf else min(cap, left)):
            if below(10) < level + 2:
                d["lives"].append({"room": inside[below(len(inside))], "being": b["id"], "count": 1, "own": 0})
                left -= 1
    while many and left > 0:
        count = min(left, 1 + below(3))
        d["lives"].append({"room": inside[below(len(inside))], "being": many[below(len(many))]["id"], "count": count, "own": 0})
        left -= count
    for b in (b for b in f["beings"] if b["hostile"] != 1):
        if not below(2) and most("at-most-beings", b["id"]) >= 1:
            d["lives"].append({"room": inside[below(len(inside))], "being": b["id"], "count": 1, "own": 0})
    return d


def examples(f, days):
    """`days` of every state in turn, as the file a game would hand to the check. No two days are the same."""
    out, seen = [], []
    for state in [s["id"] for s in f["states"]] or [""]:
        for _ in range(days):
            for salt in range(100):
                d = example(f, len(out) + 1, state, salt)
                if plan(d) not in seen:
                    break
            seen.append(plan(d))
            out.append(d)
    return {"format": FORMAT, "place": f["place"], "revision": f["revision"], "game": "Test-FactSheet, the example", "reasons": [], "days": out}


# Breaks one limit of a file that kept them all, on its second day `d`, and nothing else.

def loners(d):
    """Rooms at the end of a row that aren't fixed: changing one doesn't come between two others."""
    ends = [w[k] for w in d["ways"] for k in "ab"]
    return [r for r in d["rooms"] if not r["fixed"] and r["group"] != "way" and ends.count(r["id"]) == 1]


def far_room(d, id, kind, group, floor, from_):
    d["rooms"].append({"id": id, "kind": kind, "group": group, "floor": floor, "fixed": ""})
    if from_:
        d["ways"].append({"a": from_, "b": id, "steps": 1})
    return id


def break_known_rooms(m, d, limit, f):
    far_room(d, "far-1", "swimming-pool", "garden", 99, d["starts"][0])


def break_known_beings(m, d, limit, f):
    d["lives"].append({"room": d["rooms"][-1]["id"], "being": "nobody-knows-it", "count": 1, "own": 0})


def break_all_reached(m, d, limit, f):
    kind = loners(d)[0]
    far_room(d, "cut-off", kind["kind"], kind["group"], 99, None)


def break_changes(m, d, limit, f):
    every = by_id(f["changes"], limit["about"])["every"]
    first = m["days"][0]
    d.update({k: json.loads(json.dumps(first[k])) for k in ("starts", "rooms", "ways", "lives")}, day=first["day"] + every)


def break_rises_with_state(m, d, limit, f):
    enemy = next(b["id"] for b in f["beings"] if b["hostile"] == 1)
    for day in m["days"]:
        day["lives"] = [{"room": day["rooms"][-1]["id"], "being": enemy, "count": 1, "own": 0}]


def break_at_most_beings(m, d, limit, f):
    d["lives"] = [{"room": d["rooms"][-1]["id"], "being": limit["about"], "count": limit["number"] + 1, "own": 0}]


def break_at_most_rooms(m, d, limit, f):
    group = by_id(f["rooms"], limit["about"])["group"]
    for i in range(limit["number"] + 1 - sum(r["kind"] == limit["about"] for r in d["rooms"])):
        far_room(d, f"far-{i + 1}", limit["about"], group, 99 + i, d["starts"][0])


def break_at_least_group(m, d, limit, f):
    """One other group takes over, so the wings still hold."""
    fixed = {x["room"] for x in f["fixed"]}
    other = next(r for r in f["rooms"] if r["group"] not in (limit["about"], "way") and r["id"] not in fixed
                 and not any(x["test"] == "at-most-rooms" and x["about"] == r["id"] for x in f["limits"]))
    for r in d["rooms"]:
        if r["group"] != "way" and not r["fixed"]:
            r.update(kind=other["id"], group=other["group"])


def break_groups_joined(m, d, limit, f):
    """Two rooms of one group, with a room of another group between them."""
    a, b = [next(r for r in f["rooms"] if r["group"] == g["id"]) for g in f["groups"]
            if g["id"] not in ("way", limit["about"]) and any(r["group"] == g["id"] for r in f["rooms"])][:2]
    last = d["starts"][0]
    for i, k in enumerate((a, b, a)):
        last = far_room(d, f"far-{i + 1}", k["id"], k["group"], 99, last)


def break_has_fixed(m, d, limit, f):
    for r in d["rooms"]:
        r["fixed"] = ""


def break_average_way(m, d, limit, f):
    for day in m["days"]:
        for w in day["ways"]:
            w["steps"] += limit["number"] + limit["within"] + 1


BREAK = {"known-rooms": break_known_rooms, "known-beings": break_known_beings, "all-reached": break_all_reached,
         "changes": break_changes, "rises-with-state": break_rises_with_state, "at-most-beings": break_at_most_beings,
         "at-most-rooms": break_at_most_rooms, "at-least-group": break_at_least_group, "groups-joined": break_groups_joined,
         "has-fixed": break_has_fixed, "average-way": break_average_way}


def example_files(f):
    """{file name: what is in it}: good.json keeps every limit, and each broken-<limit>.json breaks that one."""
    files = {"good.json": examples(f, ENOUGH)}
    for limit in f["limits"]:
        many = limit["test"] in ("average-way", "rises-with-state")
        m = examples(f, ENOUGH if many else 2 if len(f["states"]) < 2 else 1)
        BREAK[limit["test"]](m, m["days"][1], limit, f)
        files[f"broken-{limit['id']}.json"] = {**m, "game": f"Test-FactSheet, broken on purpose: {limit['id']}"}
    return files


def show(value):
    """The file, one day a line, so two changes to it merge."""
    return "{\n" + ",\n".join(
        f" {json.dumps(k)}: " + ("[\n" + ",\n".join(f"  {json.dumps(r, ensure_ascii=False)}" for r in v) + "\n ]"
                                 if isinstance(v, list) and v else json.dumps(v, ensure_ascii=False))
        for k, v in value.items()) + "\n}\n"


def test_examples(f, folder):
    """The good file has to pass, and each broken one has to break its own limit and no other. Returns what is wrong."""
    wrong = []
    for name in ["good.json"] + [f"broken-{x['id']}.json" for x in f["limits"]]:
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            wrong.append(f"{name} isn't there")
            continue
        r = check(f, read(path))
        if r["unreadable"]:
            wrong.append(f"{name} can't be read: {r['unreadable'][0]}")
            continue
        got, want = [x["limit"] for x in r["broken"] + r["unexplained"]], [name[7:-5]] if name != "good.json" else []
        if got != want:
            wrong.append(f"{name} breaks {', '.join(got) or 'nothing'}, and it should break {', '.join(want) or 'nothing'}")
    return wrong


# ------------------------------------------------------------------ the command line

def say(title, found):
    for x in found:
        more = f" and {len(x['where']) - 5} more" if len(x["where"]) > 5 else ""
        print(f"{title}: {x['limit']}. {x['says']}\n  {', '.join(x['where'][:5])}{more}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sheet", help="The fact sheet, such as example-sheet.json")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--made", metavar="FILE", help="Check what a game made. Exit 1 when a limit is broken")
    what.add_argument("--write-examples", metavar="FOLDER", help="Write good.json and one broken file for each limit")
    what.add_argument("--test-examples", metavar="FOLDER", help="Exit 1 unless the good file passes and each broken one is caught")
    ap.add_argument("--json", action="store_true", help="With --made: print what was found as JSON")
    args = ap.parse_args()
    try:
        f = read(args.sheet)
        wrong = problems(f)
        if wrong:
            print(f"{args.sheet} isn't whole:\n  " + "\n  ".join(wrong), file=sys.stderr)
            return 2
        if args.made:
            r = check(f, read(args.made))
            ok = not (r["unreadable"] or r["broken"] or r["unexplained"])
            if args.json:
                print(json.dumps(r, indent=1, ensure_ascii=False))
                return 0 if ok else 1
            for x in r["unreadable"]:
                print(f"Can't read it: {x}")
            say("Broken", r["broken"])
            say("Give a reason for", r["unexplained"])
            say("Not enough to tell", r["untested"])
            for x in r["explained"]:
                print(f"Different on purpose: {x['limit']}. {x['reason']}")
            if ok:
                print(f"It keeps the limits of {f['name']}.")
            return 0 if ok else 1
        if args.write_examples:
            os.makedirs(args.write_examples, exist_ok=True)
            files = example_files(f)
            for name, value in files.items():
                with open(os.path.join(args.write_examples, name), "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(show(value))
            print(f"{args.write_examples}: {len(files)} files")
        folder = args.write_examples or args.test_examples
        if folder:
            wrong = test_examples(f, folder)
            print("\n".join(wrong) if wrong else f"The good example passes, and each of the {len(f['limits'])} broken ones is caught.")
            return 1 if wrong else 0
        print(f"{f['name']}: whole. {len(f['facts'])} facts, {len(f['limits'])} limits, {len(f['rooms'])} kinds of rooms, revision {f['revision']}.")
        return 0
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
