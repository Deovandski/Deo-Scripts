class_name DateWeather
extends RefCounted
## Weather worked out from the date alone: the same steps, in the same order, as date_weather.py and date_weather.mjs.
##
##   var w := DateWeather.new(data)                          # example-weather.json, parsed
##   w.at(day, slot, x, y, w.climate("coast"))               # {kind, temp, humidity, wet, fog}
##
## day is year * (days in a year) + (day of the year - 1), and may be negative. slot is which part of the day it is: 0 is
## midnight, and there are as many as the data's day_curve has numbers. x and y are on your map.
##
## Only whole-number hashing, + - * / and square roots are used, so every computer and every language gives the same
## answer. Keep it so: a change to a step goes in all three files, and the examples are written again.

const U := 0xffffffff
const ROOT3 := 1.7320508075688772
## How much of a bell curve lies below 0, 1/8, 2/8 ... 4: a table, because exp() differs between computers.
const PHI: Array[float] = [0.5, 0.549738, 0.598706, 0.646170, 0.691462, 0.734014, 0.773373, 0.809213, 0.841345, 0.869705,
	0.894350, 0.915434, 0.933193, 0.947919, 0.959941, 0.969604, 0.977250, 0.983207, 0.987776, 0.991226, 0.993790, 0.995638,
	0.996975, 0.997931, 0.998650, 0.999116, 0.999423, 0.999630, 0.999767, 0.999856, 0.999912, 0.999947, 1.0]

var data: Dictionary
var seed_: int
var days: Array[int] = []
var curve: Array[float] = []
var mids: Array[float] = []
var length := 0
var share: Array = []


func _init(from: Dictionary) -> void:
	data = from
	seed_ = int(data.seed)
	for v in data.day_curve:
		curve.append(float(v))
	for s in data.seasons:
		days.append(int(s.days))
		mids.append(length + int(s.days) / 2.0)
		length += int(s.days)
	# How much of each season's average comes from its own middle and from its neighbours'.
	for m in days.size():
		var row := []
		row.resize(days.size())
		row.fill(0.0)
		share.append(row)
	var d := 0
	for m in days.size():
		var n := days[m]
		for i in n:
			var s := season(d)
			share[m][s[0]] += (1.0 - s[2]) / n
			share[m][s[1]] += s[2] / n
			d += 1


## lowbias32, a hash of a whole number.
static func bias(x: int) -> int:
	x &= U
	x ^= x >> 16
	x = (x * 0x7feb352d) & U
	x ^= x >> 15
	x = (x * 0x846ca68b) & U
	return x ^ (x >> 16)


static func smooth(f: float) -> float:
	return f * f * (3.0 - 2.0 * f)


## How much of a bell curve lies below z.
static func below(z: float) -> float:
	var q := minf(absf(z), 4.0) * 8.0
	var i := mini(floori(q), 31)
	var v := PHI[i] + (PHI[i + 1] - PHI[i]) * (q - i)
	return 1.0 - v if z < 0.0 else v


static func mix(v: Array, s: Array) -> float:
	return float(v[s[0]]) + (float(v[s[1]]) - float(v[s[0]])) * s[2]


## [season, next season, how far between their middles] of a day of the year.
func season(doy: float) -> Array:
	var last := days.size() - 1
	for m in range(last, -1, -1):
		if doy >= mids[m]:
			var after: float = mids[0] + length if m == last else mids[m + 1]
			return [m, (m + 1) % days.size(), smooth((doy - mids[m]) / (after - mids[m]))]
	return [last, 0, smooth((doy + length - mids[last]) / (mids[0] + length - mids[last]))]


## What the middles of the seasons must be, so that each season's average is the number asked for.
func solve(v: Array) -> Array:
	var a := v.map(func(n: Variant) -> float: return float(n))
	for r in 40:
		for m in a.size():
			var rest := float(v[m])
			for n in a.size():
				if n != m:
					rest = rest - share[m][n] * a[n]
			a[m] = rest / share[m][m]
	return a


## A climate of the data, ready for at(). `over` changes some of its fields.
func climate(id: String, over := {}) -> Dictionary:
	var c: Dictionary = data.climates[id].duplicate()
	c.merge(over, true)
	c.t = solve(c.temperature)
	c.h = solve(c.humidity)
	c.o = []
	for k in 5:
		c.o.append(c.odds.map(func(r: Array) -> float: return float(r[k]) / 100.0))
	return c


## One die for a corner of the grid: four even dice added up, close to a bell curve around 0 with a spread of 1.
func die(salt: int, i: int, j: int, k: int) -> float:
	var h := bias(bias(bias(bias(seed_ + salt) + i) + j) + k)
	var g := bias(h + 0x9e3779b9)
	return (((h & 65535) + (h >> 16) + (g & 65535) + (g >> 16)) / 65536.0 - 2.0) * ROOT3


## Smooth noise between the corners. Dividing by the length of the weights keeps the spread 1 everywhere.
func noise(salt: int, x: float, y: float, t: float) -> float:
	var i := floori(x)
	var j := floori(y)
	var k := floori(t)
	var a := smooth(x - i)
	var b := smooth(y - j)
	var c := smooth(t - k)
	var total := 0.0
	var len := 0.0
	for p in 8:
		var w := (a if p & 1 else 1.0 - a) * (b if p & 2 else 1.0 - b) * (c if p & 4 else 1.0 - c)
		if w > 0.0:
			total = total + w * die(salt, i + (p & 1), j + (p >> 1 & 1), k + (p >> 2))
			len = len + w * w
	return total / sqrt(len)


## How wet it is: big fronts and small showers that drift over the map, and slow wet or dry times.
func fronts(t: float, x: float, y: float) -> float:
	var s := float(data.spell)
	var front := float(data.size.front)
	var shower := float(data.size.shower)
	var wide := float(data.size.wet)
	var u := x - float(data.drift[0]) * t
	var v := y - float(data.drift[1]) * t
	return 0.82 * noise(11, u / front, v / front, t / (2.0 * s)) + 0.5 * noise(23, u / shower, v / shower, t / s) + 0.2785677655436824 * noise(37, x / wide, y / wide, t / 120.0)


## How likely clear, cloudy, rain, storm and fog are at that time of the year (0 to 1). Snow is cold rain.
func odds(day: int, slot: int, c: Dictionary) -> Array:
	var s := season(posmod(day, length) + slot / float(curve.size()))
	return c.o.map(func(v: Array) -> float: return mix(v, s))


func at(day: int, slot: int, x: float, y: float, c: Dictionary) -> Dictionary:
	var slots := curve.size()
	var t := day + slot / float(slots)
	var s := season(posmod(day, length) + slot / float(slots))
	var wet := fronts(t, x, y)
	var u := below(wet)
	var clear := mix(c.o[0], s)
	var cloudy := mix(c.o[1], s)
	var rain := mix(c.o[2], s)
	var fog := mix(c.o[4], s)
	var dry := clear + cloudy + fog
	var foggy := float(data.size.fog)
	var kind := ""
	if u >= dry + rain:
		kind = "storm"
	elif u >= dry:
		kind = "rain"
	elif c.get("always_fog", false) or below(noise(53, x / foggy, y / foggy, t / 2.0)) < fog / dry:
		kind = "fog"
	else:
		kind = "clear" if u < dry * clear / (clear + cloudy) else "cloudy"
	if c.has("every_day") and kind != "storm":
		for h in c.every_day.slots:   # numbers read from JSON are floats here
			if int(h) == slot:
				kind = c.every_day.weather
	var moody := float(data.size.mood)
	var mood := -0.4 * wet + 0.9165151389911680 * noise(71, x / moody, y / moody, t / 5.0)
	var steady := float(c.get("steady", 1.0))
	var temp := mix(c.t, s) + steady * 2.6 * mood + float(c.swing) * curve[(slot + slots - int(c.get("lag", 0))) % slots]
	if data.has("cold_snap"):
		var snap: Dictionary = data.cold_snap
		var cold := smooth(clampf((-0.5 - mood) * 2.0, 0.0, 1.0))
		temp = temp + steady * mix(snap.seasons, s) * (float(snap.lift) - float(snap.drop) * cold)
	if temp <= float(data.snow_at) and kind in ["rain", "storm"]:
		kind = "snow"
	return {"kind": kind, "temp": temp, "humidity": clampf(mix(c.h, s) + 6.0 * wet, 5.0, 100.0), "wet": wet, "fog": kind == "fog" or bool(c.get("always_fog", false))}
