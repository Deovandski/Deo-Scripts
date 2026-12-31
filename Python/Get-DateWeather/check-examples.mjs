// Checks date_weather.mjs against the worked examples:   node check-examples.mjs example-weather.json examples.json
import fs from 'node:fs';
import { makeWeather } from './date_weather.mjs';

const [data, { examples }] = process.argv.slice(2, 4).map((f) => JSON.parse(fs.readFileSync(f, 'utf8')));
const W = makeWeather(data);
let wrong = 0;
for (const [day, slot, x, y, climate, kind, temp, humidity, wet, fog] of examples) {
  const w = W.at(day, slot, x, y, W.climate(climate));
  const near = (a, b) => Math.abs(a - b) <= 0.000001;
  if (w.kind === kind && w.fog === fog && near(w.temp, temp) && near(w.humidity, humidity) && near(w.wet, wet)) continue;
  wrong++;
  console.error(`day ${day}, slot ${slot}, ${climate}: ${JSON.stringify(w)}, and the example says ${kind} ${temp}`);
}
console.log(`${examples.length - wrong} of ${examples.length} examples come out the same`);
process.exit(wrong ? 1 : 0);
