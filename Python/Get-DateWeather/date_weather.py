"""Weather worked out from the date alone: the same steps, in the same order, as date_weather.mjs and date_weather.gd.

    from date_weather import Weather
    w = Weather(json.load(open("example-weather.json", encoding="utf-8")))
    w.at(day, slot, x, y, w.climate("coast"))      # {"kind", "temp", "humidity", "wet", "fog"}

day is year * (days in a year) + (day of the year - 1), and may be negative. slot is which part of the day it is: 0 is
midnight, and there are as many as the data's day_curve has numbers. x and y are on your map.

Only whole-number hashing, + - * / and square roots are used, so every computer and every language gives the same answer.
Keep it so: a change to a step goes in all three files, and the examples are written again.
"""
import math

U = 0xffffffff
ROOT3 = 1.7320508075688772
# How much of a bell curve lies below 0, 1/8, 2/8 ... 4: a table, because exp() differs between computers.
PHI = [0.5, 0.549738, 0.598706, 0.646170, 0.691462, 0.734014, 0.773373, 0.809213, 0.841345, 0.869705, 0.894350, 0.915434,
       0.933193, 0.947919, 0.959941, 0.969604, 0.977250, 0.983207, 0.987776, 0.991226, 0.993790, 0.995638, 0.996975,
       0.997931, 0.998650, 0.999116, 0.999423, 0.999630, 0.999767, 0.999856, 0.999912, 0.999947, 1]
SKIES = ("clear", "cloudy", "rain", "storm", "fog")


def bias(x):
    """lowbias32, a hash of a whole number."""
    x &= U
    x ^= x >> 16
    x = x * 0x7feb352d & U
    x ^= x >> 15
    x = x * 0x846ca68b & U
    return x ^ x >> 16


def smooth(f):
    return f * f * (3 - 2 * f)


def below(z):
    """How much of a bell curve lies below z."""
    q = min(abs(z), 4) * 8
    i = min(math.floor(q), 31)
    v = PHI[i] + (PHI[i + 1] - PHI[i]) * (q - i)
    return 1 - v if z < 0 else v


def mix(v, s):
    return v[s[0]] + (v[s[1]] - v[s[0]]) * s[2]


class Weather:
    def __init__(self, data):
        self.data, self.seed, self.days = data, data["seed"], [s["days"] for s in data["seasons"]]
        self.curve, self.slots, self.count = data["day_curve"], len(data["day_curve"]), len(self.days)
        self.mids, self.length = [], 0
        for d in self.days:
            self.mids.append(self.length + d / 2)
            self.length += d
        # How much of each season's average comes from its own middle and from its neighbours'.
        self.share = [[0] * self.count for _ in self.days]
        d = 0
        for m, n in enumerate(self.days):
            for _ in range(n):
                s = self.season(d)
                self.share[m][s[0]] += (1 - s[2]) / n
                self.share[m][s[1]] += s[2] / n
                d += 1

    def season(self, doy):
        """(season, next season, how far between their middles) of a day of the year."""
        mids, last = self.mids, self.count - 1
        for m in range(last, -1, -1):
            if doy >= mids[m]:
                after = mids[0] + self.length if m == last else mids[m + 1]
                return m, (m + 1) % self.count, smooth((doy - mids[m]) / (after - mids[m]))
        return last, 0, smooth((doy + self.length - mids[last]) / (mids[0] + self.length - mids[last]))

    def solve(self, v):
        """What the middles of the seasons must be, so that each season's average is the number asked for."""
        a = list(v)
        for _ in range(40):
            for m in range(self.count):
                rest = v[m]
                for n in range(self.count):
                    if n != m:
                        rest = rest - self.share[m][n] * a[n]
                a[m] = rest / self.share[m][m]
        return a

    def climate(self, id, over=None):
        """A climate of the data, ready for at(). `over` changes some of its fields."""
        c = {**self.data["climates"][id], **(over or {})}
        c["t"], c["h"] = self.solve(c["temperature"]), self.solve(c["humidity"])
        c["o"] = [[r[k] / 100 for r in c["odds"]] for k in range(5)]
        return c

    def die(self, salt, i, j, k):
        """One die for a corner of the grid: four even dice added up, close to a bell curve around 0 with a spread of 1."""
        h = bias(bias(bias(bias(self.seed + salt) + i) + j) + k)
        g = bias(h + 0x9e3779b9)
        return ((h % 65536 + h // 65536 + g % 65536 + g // 65536) / 65536 - 2) * ROOT3

    def noise(self, salt, x, y, t):
        """Smooth noise between the corners. Dividing by the length of the weights keeps the spread 1 everywhere."""
        i, j, k = math.floor(x), math.floor(y), math.floor(t)
        a, b, c = smooth(x - i), smooth(y - j), smooth(t - k)
        total = length = 0
        for p in range(8):
            w = (a if p & 1 else 1 - a) * (b if p & 2 else 1 - b) * (c if p & 4 else 1 - c)
            if w > 0:
                total = total + w * self.die(salt, i + (p & 1), j + (p >> 1 & 1), k + (p >> 2))
                length = length + w * w
        return total / math.sqrt(length)

    def fronts(self, t, x, y):
        """How wet it is: big fronts and small showers that drift over the map, and slow wet or dry times."""
        (dx, dy), s, size = self.data["drift"], self.data["spell"], self.data["size"]
        u, v = x - dx * t, y - dy * t
        return (0.82 * self.noise(11, u / size["front"], v / size["front"], t / (2 * s))
                + 0.5 * self.noise(23, u / size["shower"], v / size["shower"], t / s)
                + 0.2785677655436824 * self.noise(37, x / size["wet"], y / size["wet"], t / 120))

    def odds(self, day, slot, c):
        """How likely clear, cloudy, rain, storm and fog are at that time of the year (0 to 1). Snow is cold rain."""
        s = self.season(day % self.length + slot / self.slots)
        return [mix(v, s) for v in c["o"]]

    def at(self, day, slot, x, y, c):
        t = day + slot / self.slots
        s = self.season(day % self.length + slot / self.slots)
        wet = self.fronts(t, x, y)
        u, size = below(wet), self.data["size"]
        clear, cloudy, rain, storm, fog = (mix(v, s) for v in c["o"])
        dry = clear + cloudy + fog
        if u >= dry + rain:
            kind = "storm"
        elif u >= dry:
            kind = "rain"
        elif c.get("always_fog") or below(self.noise(53, x / size["fog"], y / size["fog"], t / 2)) < fog / dry:
            kind = "fog"
        else:
            kind = "clear" if u < dry * clear / (clear + cloudy) else "cloudy"
        every = c.get("every_day")
        if every and slot in every["slots"] and kind != "storm":
            kind = every["weather"]
        mood = -0.4 * wet + 0.9165151389911680 * self.noise(71, x / size["mood"], y / size["mood"], t / 5)
        steady = c.get("steady", 1)
        temp = mix(c["t"], s) + steady * 2.6 * mood + c["swing"] * self.curve[(slot + self.slots - c.get("lag", 0)) % self.slots]
        snap = self.data.get("cold_snap")
        if snap:
            cold = smooth(min(1, max(0, (-0.5 - mood) * 2)))
            temp = temp + steady * mix(snap["seasons"], s) * (snap["lift"] - snap["drop"] * cold)
        if temp <= self.data["snow_at"] and kind in ("rain", "storm"):
            kind = "snow"
        return {"kind": kind, "temp": temp, "humidity": max(5, min(100, mix(c["h"], s) + 6 * wet)), "wet": wet,
                "fog": kind == "fog" or bool(c.get("always_fog"))}


def problems(data):
    """What is wrong with a file of weather rules, in words."""
    out = []
    if not isinstance(data.get("seed"), int) or not 0 <= data["seed"] <= U:
        out.append("seed: a whole number from 0 to 4294967295")
    seasons = data.get("seasons") or []
    n = len(seasons)
    if n < 2 or any(not isinstance(s.get("days"), int) or s["days"] < 1 for s in seasons):
        out.append("seasons: at least two, each with its days (a whole number)")
    curve = data.get("day_curve") or []
    if len(curve) < 2:
        out.append("day_curve: at least two numbers, from midnight on")
    if len(data.get("drift", [])) != 2:
        out.append("drift: two numbers, how far the weather moves in a day")
    for key in ("front", "shower", "wet", "fog", "mood"):
        if not data.get("size", {}).get(key, 0) > 0:
            out.append(f"size.{key}: a number above 0")
    if not data.get("spell", 0) > 0:
        out.append("spell: a number above 0")
    if "snow_at" not in data:
        out.append("snow_at: at or below how many degrees rain is snow")
    if data.get("cold_snap") and (len(data["cold_snap"].get("seasons", [])) != n or not {"drop", "lift"} <= set(data["cold_snap"])):
        out.append("cold_snap: a number for each season under seasons, a drop and a lift")
    if not data.get("climates"):
        out.append("climates: at least one")
    for id, c in data.get("climates", {}).items():
        for key in ("temperature", "humidity", "odds"):
            if len(c.get(key, [])) != n:
                out.append(f"climates.{id}.{key}: one for each of the {n} seasons")
        for i, row in enumerate(c.get("odds", [])):
            if len(row) != 5 or abs(sum(row) - 100) > 1e-9 or min(row) < 0:
                out.append(f"climates.{id}.odds, line {i + 1}: five chances ({', '.join(SKIES)}) that add up to 100")
            elif not row[0] + row[1] > 0 and not (c.get("always_fog") and row[4] > 0):
                out.append(f"climates.{id}.odds, line {i + 1}: clear and cloudy can't both be 0")
        if "swing" not in c:
            out.append(f"climates.{id}.swing: half the gap between the coldest and the warmest part of the day")
        lag = c.get("lag", 0)
        if not isinstance(lag, int) or not 0 <= lag < max(1, len(curve)):
            out.append(f"climates.{id}.lag: a whole number of slots")
        if c.get("every_day") and not {"weather", "slots"} <= set(c["every_day"]):
            out.append(f"climates.{id}.every_day: a weather and its slots")
    for id, p in data.get("places", {}).items():
        if p.get("climate") not in data.get("climates", {}) or not {"x", "y"} <= set(p):
            out.append(f"places.{id}: x, y and a climate of the list")
    return out
