# Get-DateWeather

The weather of any place on any day, worked out from the date alone. Nothing is saved: the same rules, the same day and the same spot give the same weather in every game, on every website and on every computer, so a save file never holds any weather and a forecast is the same question about a later day. The steps come in Python, JavaScript and Godot, with 400 worked examples to prove that all three agree, and to test a copy in any other language.

It comes from [Vraki Atlas](https://github.com/Deovandski/vraki-atlas/tree/main/weather), where the games set in one world share one weather. The rules here are for a made-up island.

> [!IMPORTANT]
> Copy `example-weather.json` and make it yours before you use it in a game: `seed` (any whole number up to 4294967295), your calendar under `seasons`, your `climates` and your `places`. **After release, don't change them:** a change to a rule changes the weather of days that players have already seen.

## What it does / what it touches

- **Gives,** for a day, a part of the day and a spot on your map: the weather (`clear`, `cloudy`, `rain`, `storm`, `fog` or `snow`), the temperature, the humidity, how wet it is, and whether there is fog.
- **Weather moves.** Big fronts and small showers drift over the map, so two towns side by side share a storm, and it reaches the next one later.
- **The odds are yours.** Each climate says how likely each weather is in each season.
- Changes nothing, except with `--write-examples`, which writes that one file.
- **Left out on purpose:** the wind, the mountains and the decades of warm and cool years. They belong to Vraki's world; they are in the [Atlas's own weather folder](https://github.com/Deovandski/vraki-atlas/tree/main/weather).

## Requirements

- The script and `date_weather.py`: Python 3.8 or newer, nothing to install.
- `date_weather.mjs`: any current browser, or Node.
- `date_weather.gd`: Godot 4. Tested in 4.7.2.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| [`Get-DateWeather.py`](Get-DateWeather.py) | The command: look at the weather, count the odds, write and check examples |
| [`date_weather.py`](date_weather.py) | The steps, for a Python game or tool |
| [`date_weather.mjs`](date_weather.mjs) | The same steps, for websites and Node |
| [`date_weather.gd`](date_weather.gd) | The same steps, for Godot |
| [`example-weather.json`](example-weather.json) | The rules of a made-up island: five climates and five places |
| [`examples.json`](examples.json) | 400 worked examples for those rules |
| [`check-examples.mjs`](check-examples.mjs), [`check_examples.gd`](check_examples.gd) | Check the JavaScript and the Godot copy against the examples |

## Setup

Put your rules file and the one file for your language in your game.

```gdscript
var w := DateWeather.new(JSON.parse_string(FileAccess.get_file_as_string("res://weather.json")))
var now := w.at(day, slot, 420, 610, w.climate("coast"))   # {kind, temp, humidity, wet, fog}
```

```js
import { makeWeather } from './date_weather.mjs';
const w = makeWeather(rules);                              // the parsed JSON
const now = w.at(day, slot, 420, 610, w.climate('coast'));
```

`day` is the year times the days in a year, plus the day of the year minus 1. `slot` is the part of the day, from 0 at midnight; there are as many as `day_curve` has numbers. Keep what `climate()` gives you instead of asking for it at every step.

## How to run it

**Option A: look at one place**

```bash
python3 Get-DateWeather.py example-weather.json --place cloudgate --year 12 --day 340 --forecast 7
python3 Get-DateWeather.py example-weather.json --at 400,650,coast --year 12 --day 200 --every-slot
```

**Option B: see what your rules do,** before anyone plays with them

```bash
python3 Get-DateWeather.py my-weather.json --odds
```

**Option C: write examples for your rules, and check every copy**

```bash
python3 Get-DateWeather.py my-weather.json --write-examples examples.json
python3 Get-DateWeather.py my-weather.json --check-examples examples.json
node check-examples.mjs my-weather.json examples.json
godot --headless --script check_examples.gd -- my-weather.json examples.json
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `rules` | (required) | The rules file |
| `--place NAME` | none | One of the places in the rules |
| `--at X,Y,CLIMATE` | none | Any spot, with one of the climates |
| `--year`, `--day` | `0`, `1` | The date. Days start at 1 |
| `--slot` | noon | The part of the day, from 0 |
| `--forecast DAYS` | `1` | This many days in a row |
| `--every-slot` | off | Every part of the day |
| `--json` | off | Print JSON |
| `--odds` | off | How often each weather comes at noon, by season, in each place |
| `--years` | `20` | How many years `--odds` counts |
| `--write-examples FILE`, `--count` | none, `400` | Write worked examples |
| `--check-examples FILE` | none | Check them |

## Reading the results

- One line per moment: `year 12, day 342, slot 12: rain      1.1 degrees   72% humidity`.
- `--odds` gives a table per place. Expect a few points of difference from your numbers: some years are wetter than others.
- Exit code 1 when an example comes out different, 2 when the rules file isn't whole (it says what is missing) or the place isn't in it, 0 otherwise.

## How to modify it

The rules file does most of it:

| Field | What it is |
|---|---|
| `seed` | One number for the whole world. Another number, another history |
| `seasons` | Two or more, each with its `days`. They add up to your year |
| `day_curve` | How warm each part of the day is, from midnight, about -1 to 1. 24 numbers make hours; 4 make night, morning, afternoon and evening |
| `drift` | How far the weather moves in a day, on your map's x and y |
| `spell` | About how many days a spell of weather lasts |
| `size` | How big fronts, showers, wet areas, fog banks and warm areas are, in map units |
| `snow_at` | Rain and storms at this temperature or below fall as snow |
| `cold_snap` | Optional: how strong cold spells are in each season, how deep they `drop`, and how much milder the other days are (`lift`) |
| `climates` | See below |
| `places` | Your towns: `x`, `y` and a climate. Only this command reads them |

In a climate, `temperature`, `humidity` and `odds` have one entry per season. A line of `odds` is the chance of clear, cloudy, rain, storm and fog, and adds up to 100; snow is cold rain. `swing` is how much the day warms up and cools down. Optional: `steady` (below 1, the temperature changes less from day to day), `lag` (the day warms up this many slots later), `every_day` (rain at the same hours each day) and `always_fog`.

**Changing the steps themselves:** make the same change, in the same order, in `date_weather.py`, `date_weather.mjs` and `date_weather.gd`, write the examples again and run all three checks. Use only whole-number hashing, + - * / and square roots: `sin`, `exp` and `pow` differ between computers.
