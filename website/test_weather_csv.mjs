// node --test website/test_weather_csv.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { convert, dateReader, decode, EXCEL, guessColumns, guessDate, mergeDays, readClock, readNumber, readTable } from "./ide/weather-csv.js";

const load = (text, options) => {
  const table = readTable(text, options);
  const columns = guessColumns(table);
  return { ...convert(table, columns), table, columns, fields: columns.map(({ field }) => field), units: columns.map(({ unit }) => unit) };
};
const iso = (format, text) => {
  const time = dateReader(format)(text);
  return time == null ? null : new Date(time).toISOString().slice(0, 10);
};

test("a Spanish export with semicolons, decimal commas and other units needs no settings", () => {
  const { table, fields, units, days, warnings, error } = load(
    "Estación;Fecha;Temp. Máxima (°F);Temp. Mínima (°F);Precipitación (cm);Viento (m/s);Radiación solar (W/m²)\r\n"
    + "LE;30/01/2024;86,0;50,0;1,25;2,5;250\r\nLE;31/01/2024;95,0;59,0;0,0;1,0;300\r\nLE;01/02/2024;;59,0;0,0;1,0;300\r\n");
  assert.equal(error, "");
  assert.equal(table.separator, ";");
  assert.equal(table.decimal, ",");
  assert.deepEqual(fields, ["", "date", "tmax", "tmin", "rain", "wind", "srad"]);
  assert.deepEqual(units, ["", "DD/MM/YYYY", "°F", "°F", "cm", "m/s", "W/m²"]);
  assert.deepEqual(days[0], { date: "2024-01-30", tmax: 30, tmin: 10, rain: 12.5, wind: 216, srad: 21.6 });
  assert.deepEqual(days[2], { date: "2024-02-01", tmin: 15, rain: 0, wind: 86.4, srad: 25.92 });
  assert.deepEqual(warnings, []);
});

test("NASA POWER: notes above the names, year and day of year, -999 as missing", () => {
  const { table, fields, days, warnings } = load(
    "-BEGIN HEADER-\nNASA/POWER Source Native Resolution Daily Data\nLocation: latitude -34.3 longitude -57.7\n"
    + "ALLSKY_SFC_SW_DWN     CERES SYN1deg All Sky Surface (MJ/m^2/day)\n-END HEADER-\n"
    + "YEAR,DOY,T2M_MAX,T2M_MIN,PRECTOTCORR,ALLSKY_SFC_SW_DWN,RH2M,WS2M\n"
    + "2024,365,30.1,18.2,0.0,25.5,60.1,2.0\n2024,366,31,19,4.2,-999,61,2\n2025,1,29,17,0,24,59,2\n");
  assert.equal(table.header, 5);
  assert.deepEqual(fields, ["year", "doy", "tmax", "tmin", "rain", "srad", "rhum", "wind"]);
  assert.deepEqual(days.map(({ date }) => date), ["2024-12-30", "2024-12-31", "2025-01-01"]);
  assert.equal("srad" in days[1], false);
  assert.equal(days[0].wind, 172.8);
  assert.equal(warnings.length, 1);
  assert.match(warnings[0], /does not name these units.*Wind \(m\/s\)/);
});

test("hourly readings become highs, lows, totals and means", () => {
  let text = "Timestamp,AirTemp_C,Rain_mm,SolarRad_W/m2,RH\n";
  for (const day of [1, 2]) {
    for (let hour = 0; hour < 24; hour++) {
      if (day === 2 && hour === 23) continue;
      text += `2024-03-0${day} ${String(hour).padStart(2, "0")}:00,${10 + hour},0.5,${hour > 5 && hour < 18 ? 500 : -1},80\n`;
    }
  }
  const { fields, days, warnings } = load(text);
  assert.deepEqual(fields, ["date", "tair", "rain", "srad", "rhum"]);
  assert.deepEqual(days[0], { date: "2024-03-01", tmax: 33, tmin: 10, rain: 12, srad: 21.6, rhum: 80 });
  assert.match(warnings[0], /24 readings a day/);
  assert.match(warnings.join(), /1 day with fewer readings/);
});

test("Campbell logger: names below the notes of the program, and three rows of heading", () => {
  const { table, fields, units, warnings } = load(`"TOA5","CR1000X","CR1000X","1234","Std.05"
"TIMESTAMP","RECORD","AirTC_Avg","SlrkW_Avg","Rain_mm_Tot"
"TS","RN","Deg C","kW/m^2","mm"
"","","Avg","Avg","Tot"
"2024-01-01 01:00:00",1,20.1,0,0
"2024-01-01 02:00:00",2,19.1,0,0.2
`);
  assert.deepEqual([table.header, table.first], [1, 4]);
  assert.deepEqual(fields, ["date", "", "tair", "srad", "rain"]);
  assert.deepEqual(units, ["YYYY-MM-DD", "", "°C", "kW/m²", "mm"]);
  assert.doesNotMatch(warnings.join(), /does not name/);
});

test("logger files with a row of units, and tenths of a unit", () => {
  const { table, fields, units, days } = load("DATE,TMAX,TMIN,PRCP\n,0.1 °C,0.1 °C,0.1 mm\n20240105,250,-99,0\n20240106,261,-12,34\n");
  assert.equal(table.first, 2);
  assert.deepEqual(fields, ["date", "tmax", "tmin", "rain"]);
  assert.deepEqual(units, ["YYYYMMDD", "0.1 °C", "0.1 °C", "0.1 mm"]);
  assert.deepEqual(days, [
    { date: "2024-01-05", tmax: 25, tmin: -9.9, rain: 0 }, { date: "2024-01-06", tmax: 26.1, tmin: -1.2, rain: 3.4 },
  ]);
});

test("rows without names keep the former order, and columns without a name can be assigned", () => {
  assert.deepEqual(load("2026-01-01,18.5,29,16,0\n2026-01-02,20,30,17,3").days[1],
    { date: "2026-01-02", srad: 20, tmax: 30, tmin: 17, rain: 3 });
  const table = readTable("2026-01-01\t5\n2026-01-02\t6");
  assert.equal(table.header, -1);
  const columns = guessColumns(table);
  assert.match(convert(table, columns).error, /at least one weather variable/);
  columns[1] = { field: "rain", unit: "in" };
  assert.deepEqual(convert(table, columns).days[0], { date: "2026-01-01", rain: 127 });
});

test("date formats, including custom ones", () => {
  assert.equal(iso("DD/MM/YYYY", "3-2-2024 14:00"), "2024-02-03");
  assert.equal(iso("MM/DD/YYYY", "3/2/2024"), "2024-03-02");
  assert.equal(iso("DD-MMM-YYYY", "05-ene-2024"), "2024-01-05");
  assert.equal(iso("MMM DD, YYYY", "Dec 31, 2023"), "2023-12-31");
  assert.equal(iso("YYDDD", "81365"), "1981-12-31");
  assert.equal(iso("YYYYDDD", "2023366"), null);
  assert.equal(iso("DD/MM/YYYY", "31/02/2024"), null);
  assert.equal(iso("DD/MM/YYYY", "01/02/24"), null);
  assert.equal(iso(EXCEL, "45292"), "2024-01-01");
  assert.equal(iso("YYYY.DDMM", "2024.0503"), "2024-03-05");
  assert.equal(iso("YYYY-MM-DD", "2024-01-05T00:00:00Z"), "2024-01-05");
  assert.equal(dateReader("DD/MM"), null);
  assert.equal(dateReader("("), null);
  assert.equal(guessDate(["01/02/2024", "02/02/2024"]).format, "DD/MM/YYYY");
  assert.equal(guessDate(["01/31/2024", "02/01/2024"]).format, "MM/DD/YYYY");
  assert.equal(guessDate(["02/01/2024", "02/02/2024", "02/03/2024"]).format, "MM/DD/YYYY");
  assert.equal(guessDate(["02/01/2024"]).ambiguous, true);
  assert.equal(guessDate(["24001", "24002"]).format, "YYDDD");
});

test("numbers and missing values", () => {
  assert.equal(readNumber("1.234,5", ","), 1234.5);
  assert.equal(readNumber("1,234.5"), 1234.5);
  assert.equal(readNumber("-0,5", ","), -0.5);
  for (const text of ["", "-99", "-99.9", "-999", "NA", "NaN", "---", "s/d"]) assert.equal(readNumber(text), null, text);
  assert.equal(readNumber("-9.9"), -9.9);
  assert.equal(readNumber("12 mm"), undefined);
});

test("problems are reported, never hidden", () => {
  const { warnings, days } = load("date,tmax,tmin,rain\n2024-01-01,30,10,0\n2024-01-01,31,11,5\n2024-01-04,oops,12,0\n2024-01-05,9,12,0\nTotal,,,5\n");
  const all = warnings.join("\n");
  assert.equal(days.length, 3);
  assert.equal(days[0].tmax, 30);
  for (const expected of [/1 row repeating a date/, /Total/, /row 4: oops/, /2 days missing/, /low above the high/, /solar radiation/]) assert.match(all, expected);
  const table = readTable("date,tmax\n2024-01-01,300\n2024-01-02,301");
  assert.match(convert(table, [{ field: "date", unit: "YYYY-MM-DD" }, { field: "tmax", unit: "°C" }]).error, /Check its unit/);
  assert.match(convert(table, [{ field: "tmax", unit: "K" }, { field: "tmax", unit: "K" }]).error, /Two columns/);
  assert.match(convert(table, [{ field: "", unit: "" }, { field: "tmax", unit: "K" }]).error, /column of the date/);
  assert.throws(() => readTable(" \n"), /no rows/);
});

test("merging keeps the values that the file does not have", () => {
  const days = mergeDays([{ date: "2024-01-02", rain: 4, tmax: 20 }, { date: "2024-01-03", rain: 1 }],
    [{ date: "2024-01-01", tmax: 25 }, { date: "2024-01-02", tmax: 22 }]);
  assert.deepEqual(days, [
    { date: "2024-01-01", tmax: 25 }, { date: "2024-01-02", rain: 4, tmax: 22 }, { date: "2024-01-03", rain: 1 },
  ]);
});

test("encodings of Excel, and a workbook that is not text", () => {
  assert.equal(decode(new Uint8Array([0x41, 0xf1, 0x6f])), "Año");
  assert.equal(decode(new Uint8Array([0xff, 0xfe, 0x41, 0])), "A");
  assert.throws(() => decode(new Uint8Array([0x50, 0x4b, 3, 4])), /Save the sheet as CSV/);
});

const daily = (rain, ...rows) => `Date,Srad (MJ/m²),Tmax (°C),Tmin (°C),Rain (${rain})\n` + rows.join("\n") + "\n";

test("water per area is not a depth in metres", () => {
  for (const unit of ["kg/m^2", "kg/m²", "kg m-2", "kg m^-2", "l/m²"]) {
    const { days, units } = load(daily(unit, "2024-01-01,21,29,16,1"));
    assert.deepEqual([units[4], days[0].rain], ["mm", 1], unit);
  }
  assert.equal(load("Date,Rain at 1 m (mm)\n2024-01-01,3").days[0].rain, 3);
  assert.equal(load(daily("m", "2024-01-01,21,29,16,0.012")).days[0].rain, 12);
});

test("three digits after a comma are decimals or thousands only when that is certain", () => {
  assert.equal(readNumber("0,125"), 0.125);
  assert.equal(load(daily("mm", '2024-01-01,21,29,16,"0,125"')).days[0].rain, 0.13);
  assert.equal(load(daily("mm", '2024-01-01,21,29,16,"1,250"', '2024-01-02,21,29,16,"0,5"')).days[0].rain, 1.25);
  assert.equal(load("Date,Srad (kJ/m²)\n2024-01-01,\"12,234.5\"\n2024-01-02,\"12,235\"").days[1].srad, 12.24);
  // Nothing in the file tells: the import waits for the decimal sign.
  const text = daily("mm", '2024-01-01,21,29,16,"1,250"');
  const unsure = load(text);
  assert.match(unsure.error, /1,250.*Choose the decimal sign/);
  assert.deepEqual([unsure.days, unsure.table.decimal], [[], ""]);
  assert.equal(load(text, { decimal: "," }).days[0].rain, 1.25);
  assert.equal(load(text, { decimal: "." }).days[0].rain, 1250);
  assert.match(load("Fecha;Lluvia (mm)\n2024-01-01;1.250").error, /Choose the decimal sign/);
  assert.equal(load("Fecha,Lluvia (mm)\n2024-01-01,1.250").days[0].rain, 1.25);
});

test("repeated daily rows are never added up without asking", () => {
  const row = "2024-01-01,21,29,16,3";
  const { table, columns, error, repeated, days } = load(daily("mm", row, row));
  assert.deepEqual([repeated, days], [true, []]);
  assert.match(error, /several rows and no time/);
  const first = convert(table, columns, { repeats: "first" });
  assert.deepEqual(first.days, [{ date: "2024-01-01", srad: 21, tmax: 29, tmin: 16, rain: 3 }]);
  assert.match(first.warnings.join(), /1 row repeating a date/);
  assert.equal(convert(table, columns, { repeats: "combine" }).days[0].rain, 6);
  // The same time in every row does not tell readings apart either.
  assert.equal(load(daily("mm", row, row).replaceAll("2024-01-01", "2024-01-01 00:00")).repeated, true);
});

const hourly = (date, from, to, line) => Array.from({ length: to - from }, (_, i) => line(date, from + i)).join("");

test("the time can be in its own column, and copies of a reading count once", () => {
  const rows = hourly("2024-01-01", 0, 24, (date, hour) => `2024,1,1,${hour},${hour},1\n`);
  const { fields, days, warnings } = load("YEAR,MO,DY,HR,T2M,PRECTOTCORR\n" + rows + rows);
  assert.deepEqual(fields, ["year", "month", "day", "time", "tair", "rain"]);
  assert.deepEqual(days, [{ date: "2024-01-01", tmax: 23, tmin: 0, rain: 24 }]);
  assert.match(warnings.join(), /24 rows repeating a date and time/);
  assert.deepEqual(load("Fecha;HR;Lluvia\n2024-01-01;80;0\n2024-01-02;90;1").fields, ["date", "rhum", "rain"]);
});

test("radiation needs the whole day, and totals have to be possible", () => {
  const heading = "Date,Srad (W/m²),Air temperature (°C),Rain (mm)\n";
  const short = load(heading + "2024-01-01 10:00,800,18,0\n2024-01-01 11:00,900,20,0\n");
  assert.deepEqual(short.days, [{ date: "2024-01-01", tmax: 20, tmin: 18, rain: 0 }]);
  assert.match(short.warnings.join(), /Solar radiation: 1 day without readings for the 24 hours/);
  assert.match(short.warnings.join(), /1 day with fewer readings than a full day/);
  const reading = (watts) => (date, hour) => `${date} ${String(hour).padStart(2, "0")}:00,${hour > 5 && hour < 18 ? watts : 0},20,0\n`;
  const full = load(heading + hourly("2024-01-01", 0, 24, reading(600)));
  assert.equal(full.days[0].srad, 25.92);
  assert.doesNotMatch(full.warnings.join(), /24 hours|fewer/);
  const over = load(heading + hourly("2024-01-01", 0, 24, reading(1300)));
  assert.equal("srad" in over.days[0], false);
  assert.match(over.warnings.join(), /1 daily total above 50 MJ\/m²/);
});

test("custom date formats with any punctuation, and wrong ones, never throw", () => {
  assert.equal(iso("YYYY_MM_DD", "2024_01_05"), "2024-01-05");
  assert.equal(iso("YYYY:MM:DD", "2024:01:05 10:30:00"), "2024-01-05");
  assert.equal(iso("YYYY-MM-DD HH:mm", "2024-01-05 10:30"), "2024-01-05");
  assert.equal(iso("(YYYY)[MM]{DD}*", "(2024)[01]{05}*"), "2024-01-05");
  for (const format of ["", "[", "\\", "YYYY_MM", "YYYY-MM-DD-DD", "Y:M:D", "(?<"]) assert.equal(dateReader(format), null, format);
  const table = readTable("d,r\n2024_01_05,1");
  assert.match(convert(table, [{ field: "date", unit: "YYYY_[" }, { field: "rain", unit: "mm" }]).error, /format of the dates/);
});

test("times of day", () => {
  assert.equal(readClock("2024-01-01T13:30:00Z"), 810);
  assert.equal(readClock("1/2/2024 1:05 PM"), 785);
  assert.equal(readClock("45292.5"), 720);
  assert.equal(readClock("2024-01-01"), null);
  assert.deepEqual(["7", "0730", "7:30", "12:00 AM", "25", "x"].map((text) => readClock(text, true)), [420, 450, 450, 0, null, null]);
});
