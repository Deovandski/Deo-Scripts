// Weather worked out from the date alone: the same steps, in the same order, as date_weather.py and date_weather.gd.
// Runs in Node and in a browser.
//
//   import { makeWeather } from './date_weather.mjs';
//   const W = makeWeather(data);                          // example-weather.json, parsed
//   W.at(day, slot, x, y, W.climate('coast'));            // { kind, temp, humidity, wet, fog }
//
// day is year * (days in a year) + (day of the year - 1), and may be negative. slot is which part of the day it is: 0 is
// midnight, and there are as many as the data's day_curve has numbers. x and y are on your map.
//
// Only whole-number hashing, + - * / and square roots are used, so every computer and every language gives the same
// answer. Keep it so: a change to a step goes in all three files, and the examples are written again.

const ROOT3 = 1.7320508075688772;
// How much of a bell curve lies below 0, 1/8, 2/8 ... 4: a table, because exp() differs between computers.
const PHI = [
  0.5, 0.549738, 0.598706, 0.64617, 0.691462, 0.734014, 0.773373, 0.809213, 0.841345, 0.869705, 0.89435, 0.915434,
  0.933193, 0.947919, 0.959941, 0.969604, 0.97725, 0.983207, 0.987776, 0.991226, 0.99379, 0.995638, 0.996975,
  0.997931, 0.99865, 0.999116, 0.999423, 0.99963, 0.999767, 0.999856, 0.999912, 0.999947, 1,
];

const u32 = (n) => ((n % 4294967296) + 4294967296) % 4294967296;
const smooth = (f) => f * f * (3 - 2 * f);
const mix = (v, s) => v[s[0]] + (v[s[1]] - v[s[0]]) * s[2];

/** lowbias32, a hash of a whole number. */
function bias(n) {
  let x = u32(n);
  x = (x ^ (x >>> 16)) >>> 0;
  x = Math.imul(x, 0x7feb352d) >>> 0;
  x = (x ^ (x >>> 15)) >>> 0;
  x = Math.imul(x, 0x846ca68b) >>> 0;
  return (x ^ (x >>> 16)) >>> 0;
}

/** How much of a bell curve lies below z. */
function below(z) {
  const q = Math.min(Math.abs(z), 4) * 8;
  const i = Math.min(Math.floor(q), 31);
  const v = PHI[i] + (PHI[i + 1] - PHI[i]) * (q - i);
  return z < 0 ? 1 - v : v;
}

export function makeWeather(data) {
  const days = data.seasons.map((s) => s.days);
  const count = days.length;
  const curve = data.day_curve;
  const slots = curve.length;
  const size = data.size;
  const mids = [];
  let length = 0;
  for (const d of days) {
    mids.push(length + d / 2);
    length += d;
  }
  const ofYear = (day) => ((day % length) + length) % length;

  /** [season, next season, how far between their middles] of a day of the year. */
  const season = (doy) => {
    const last = count - 1;
    for (let m = last; m >= 0; m--) {
      if (doy >= mids[m]) {
        const after = m === last ? mids[0] + length : mids[m + 1];
        return [m, (m + 1) % count, smooth((doy - mids[m]) / (after - mids[m]))];
      }
    }
    return [last, 0, smooth((doy + length - mids[last]) / (mids[0] + length - mids[last]))];
  };

  // How much of each season's average comes from its own middle and from its neighbours'.
  const share = days.map(() => days.map(() => 0));
  let d = 0;
  days.forEach((n, m) => {
    for (let i = 0; i < n; i++, d++) {
      const s = season(d);
      share[m][s[0]] += (1 - s[2]) / n;
      share[m][s[1]] += s[2] / n;
    }
  });
  /** What the middles of the seasons must be, so that each season's average is the number asked for. */
  const solve = (v) => {
    const a = v.slice();
    for (let r = 0; r < 40; r++) {
      for (let m = 0; m < count; m++) {
        let rest = v[m];
        for (let n = 0; n < count; n++) if (n !== m) rest = rest - share[m][n] * a[n];
        a[m] = rest / share[m][m];
      }
    }
    return a;
  };
  /** A climate of the data, ready for at(). `over` changes some of its fields. */
  const climate = (id, over = {}) => {
    const c = { ...data.climates[id], ...over };
    return {
      ...c,
      t: solve(c.temperature),
      h: solve(c.humidity),
      o: [0, 1, 2, 3, 4].map((k) => c.odds.map((r) => r[k] / 100)),
    };
  };

  /** One die for a corner of the grid: four even dice added up, close to a bell curve around 0 with a spread of 1. */
  const die = (salt, i, j, k) => {
    const h = bias(bias(bias(bias(data.seed + salt) + i) + j) + k);
    const g = bias(h + 0x9e3779b9);
    return (((h % 65536) + Math.floor(h / 65536) + (g % 65536) + Math.floor(g / 65536)) / 65536 - 2) * ROOT3;
  };
  /** Smooth noise between the corners. Dividing by the length of the weights keeps the spread 1 everywhere. */
  const noise = (salt, x, y, t) => {
    const i = Math.floor(x);
    const j = Math.floor(y);
    const k = Math.floor(t);
    const a = smooth(x - i);
    const b = smooth(y - j);
    const c = smooth(t - k);
    let total = 0;
    let len = 0;
    for (let p = 0; p < 8; p++) {
      const w = (p & 1 ? a : 1 - a) * (p & 2 ? b : 1 - b) * (p & 4 ? c : 1 - c);
      if (w > 0) {
        total = total + w * die(salt, i + (p & 1), j + ((p >> 1) & 1), k + (p >> 2));
        len = len + w * w;
      }
    }
    return total / Math.sqrt(len);
  };
  /** How wet it is: big fronts and small showers that drift over the map, and slow wet or dry times. */
  const fronts = (t, x, y) => {
    const u = x - data.drift[0] * t;
    const v = y - data.drift[1] * t;
    return (
      0.82 * noise(11, u / size.front, v / size.front, t / (2 * data.spell)) +
      0.5 * noise(23, u / size.shower, v / size.shower, t / data.spell) +
      0.2785677655436824 * noise(37, x / size.wet, y / size.wet, t / 120)
    );
  };
  /** How likely clear, cloudy, rain, storm and fog are at that time of the year (0 to 1). Snow is cold rain. */
  const odds = (day, slot, c) => {
    const s = season(ofYear(day) + slot / slots);
    return c.o.map((v) => mix(v, s));
  };

  const at = (day, slot, x, y, c) => {
    const t = day + slot / slots;
    const s = season(ofYear(day) + slot / slots);
    const wet = fronts(t, x, y);
    const u = below(wet);
    const [clear, cloudy, rain, , fog] = c.o.map((v) => mix(v, s));
    const dry = clear + cloudy + fog;
    let kind;
    if (u >= dry + rain) kind = 'storm';
    else if (u >= dry) kind = 'rain';
    else if (c.always_fog || below(noise(53, x / size.fog, y / size.fog, t / 2)) < fog / dry) kind = 'fog';
    else kind = u < (dry * clear) / (clear + cloudy) ? 'clear' : 'cloudy';
    if (c.every_day && c.every_day.slots.includes(slot) && kind !== 'storm') kind = c.every_day.weather;
    const mood = -0.4 * wet + 0.916515138991168 * noise(71, x / size.mood, y / size.mood, t / 5);
    const steady = c.steady ?? 1;
    let temp = mix(c.t, s) + steady * 2.6 * mood + c.swing * curve[(slot + slots - (c.lag ?? 0)) % slots];
    const snap = data.cold_snap;
    if (snap) {
      const cold = smooth(Math.min(1, Math.max(0, (-0.5 - mood) * 2)));
      temp = temp + steady * mix(snap.seasons, s) * (snap.lift - snap.drop * cold);
    }
    if (temp <= data.snow_at && (kind === 'rain' || kind === 'storm')) kind = 'snow';
    const humidity = Math.max(5, Math.min(100, mix(c.h, s) + 6 * wet));
    return { kind, temp, humidity, wet, fog: kind === 'fog' || !!c.always_fog };
  };

  return { at, odds, climate, season, fronts, length, slots };
}
