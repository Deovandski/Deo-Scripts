#!/usr/bin/env python3
"""The weather of any place on any day, worked out from the date alone, with nothing saved.

Usage:
    python3 Get-DateWeather.py example-weather.json --place lantern-bay --year 12 --day 200
    python3 Get-DateWeather.py example-weather.json --place cloudgate --year 12 --day 340 --forecast 7
    python3 Get-DateWeather.py example-weather.json --at 400,650,coast --year 12 --day 200 --every-slot
    python3 Get-DateWeather.py example-weather.json --odds
    python3 Get-DateWeather.py example-weather.json --write-examples examples.json
    python3 Get-DateWeather.py example-weather.json --check-examples examples.json

The rules file is one small JSON file: a fixed number (the seed), the seasons,
and the climates with their temperature, humidity and odds. The same rules and
the same date give the same weather in every game and on every computer.

Put date_weather.py, date_weather.mjs (websites, Node) or date_weather.gd
(Godot) in your game: this script is for looking at the rules, writing them and
testing a copy. Needs Python 3.8 or newer, and nothing else.

Ported from Vraki Atlas (Deovandski/vraki-atlas, weather/), without the parts
that belong to its world: the wind, the mountains and the decades of warm and
cool years.
"""
import argparse
import json
import sys
from collections import Counter

from date_weather import SKIES, Weather, problems

KINDS = SKIES + ("snow",)


def examples(w, count):
    """Worked examples on days, places and climates that a small whole-number generator picks: the same rules always
    write the same file."""
    state = 1

    def pick(n):
        nonlocal state
        state = state * 48271 & 0xffffffff
        return state // 65536 % n
    ids = list(w.data["climates"])
    for i in range(count):
        day = pick(1100) * w.length + pick(w.length) + (w.length * 700 if i % 10 else -w.length * 1200)
        slot, x, y, climate = pick(w.slots), pick(4000), pick(2000), ids[i % len(ids)]
        q = w.at(day, slot, x, y, w.climate(climate))
        yield [day, slot, x, y, climate, q["kind"], round(q["temp"], 6), round(q["humidity"], 6), round(q["wet"], 6), q["fog"]]


def write_examples(w, path, count):
    rows = [json.dumps(e, separators=(",", ":")) for e in examples(w, count)]
    about = ("Worked examples: [day, slot, x, y, climate, weather, degrees, humidity, wetness, whether there is fog]. A copy of "
             "the steps in another language has to give the same weather on every line, and the numbers to the last digit "
             "shown here.")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('{\n "_about": %s,\n "examples": [\n  %s\n ]\n}\n' % (json.dumps(about), ",\n  ".join(rows)))
    print(f"{path}: {len(rows)} examples")


def check_examples(w, path):
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)["examples"]
    wrong = 0
    for day, slot, x, y, climate, kind, *numbers, fog in rows:
        q = w.at(day, slot, x, y, w.climate(climate)) if climate in w.data["climates"] else {}
        same = q and (q["kind"], q["fog"]) == (kind, fog)
        if not same or any(abs(q[k] - n) > 1e-6 for k, n in zip(("temp", "humidity", "wet"), numbers)):
            wrong += 1
            print(f"day {day}, slot {slot}, {climate}: {q or 'no such climate'}, and the example says {kind} {numbers}",
                  file=sys.stderr)
    print(f"{len(rows) - wrong} of {len(rows)} examples come out the same")
    return 1 if wrong else 0


def show_odds(w, years):
    """How often each weather really comes, at noon, over many years: the quickest way to see what a rule does."""
    noon = w.slots // 2
    spots = w.data.get("places") or {c: {"x": 0, "y": 0, "climate": c} for c in w.data["climates"]}
    for id, p in spots.items():
        c, day = w.climate(p["climate"]), 0
        print(f"\n{id} ({p['climate']})   " + "".join(f"{k:>8}" for k in KINDS) + "     degrees (least, average, most)")
        for i, s in enumerate(w.data["seasons"]):
            got = [w.at(y * w.length + day + d, noon, p["x"], p["y"], c) for y in range(years) for d in range(s["days"])]
            kinds, temps = Counter(q["kind"] for q in got), [q["temp"] for q in got]
            print(f"  {s.get('name', f'season {i + 1}'):<{len(id) + len(p['climate']) + 4}}"
                  + "".join(f"{100 * kinds[k] / len(got):>7.0f}%" for k in KINDS)
                  + f"     {round(min(temps))}, {sum(temps) / len(temps):.1f}, {round(max(temps))}")
            day += s["days"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("rules", help="The weather rules, such as example-weather.json")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--place", help="One of the places in the rules")
    where.add_argument("--at", metavar="X,Y,CLIMATE", help="Any spot of the map, with a climate of the rules")
    ap.add_argument("--year", type=int, default=0, help="Default 0")
    ap.add_argument("--day", type=int, default=1, help="The day of the year, from 1. Default 1")
    ap.add_argument("--slot", type=int, help="Which part of the day, from 0 (midnight). Default: noon")
    ap.add_argument("--forecast", type=int, default=1, metavar="DAYS", help="This many days in a row")
    ap.add_argument("--every-slot", action="store_true", help="Every part of the day instead of one")
    ap.add_argument("--json", action="store_true", help="Print the weather as JSON")
    ap.add_argument("--odds", action="store_true", help="How often each weather comes, by season")
    ap.add_argument("--years", type=int, default=20, help="How many years --odds counts. Default 20")
    ap.add_argument("--write-examples", metavar="FILE", help="Write worked examples, to test a copy in another language")
    ap.add_argument("--count", type=int, default=400, help="How many examples to write. Default 400")
    ap.add_argument("--check-examples", metavar="FILE", help="Exit 1 when an example comes out different")
    args = ap.parse_args()

    try:
        with open(args.rules, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        print(f"{args.rules}: {e}", file=sys.stderr)
        return 2
    wrong = problems(data)
    if wrong:
        print(f"{args.rules} isn't whole:\n  " + "\n  ".join(wrong), file=sys.stderr)
        return 2
    w = Weather(data)

    if args.write_examples:
        write_examples(w, args.write_examples, args.count)
        return 0
    if args.check_examples:
        return check_examples(w, args.check_examples)
    if args.odds:
        show_odds(w, max(1, args.years))
        return 0

    if args.at:
        try:
            x, y, climate = args.at.split(",")
            spot = {"x": float(x), "y": float(y), "climate": climate.strip()}
        except ValueError:
            ap.error("--at is x,y,climate, such as 400,650,coast")
    elif args.place:
        spot = data.get("places", {}).get(args.place)
    else:
        ap.error("say where with --place or --at, or use --odds")
    if not spot or spot["climate"] not in data["climates"]:
        print(f"Not in the rules. Places: {', '.join(data.get('places', {})) or 'none'}. "
              f"Climates: {', '.join(data['climates'])}.", file=sys.stderr)
        return 2
    slot = w.slots // 2 if args.slot is None else args.slot
    if not 0 <= slot < w.slots:
        ap.error(f"--slot goes from 0 to {w.slots - 1}")
    c, first = w.climate(spot["climate"]), args.year * w.length + args.day - 1
    got = []
    for day in range(first, first + max(1, args.forecast)):
        for part in range(w.slots) if args.every_slot else [slot]:
            q = w.at(day, part, spot["x"], spot["y"], c)
            got.append({"year": day // w.length, "day": day % w.length + 1, "slot": part, **q})
    if args.json:
        print(json.dumps(got, indent=1))
    else:
        for q in got:
            fog = ", in the fog" if q["fog"] and q["kind"] != "fog" else ""
            print(f"year {q['year']}, day {q['day']:>3}, slot {q['slot']:>2}: {q['kind']:<6} {q['temp']:>6.1f} degrees  "
                  f"{q['humidity']:>3.0f}% humidity{fog}")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
