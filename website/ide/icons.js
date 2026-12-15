/*
 * The pictures of the example cards on the home page.
 *
 * Each icon is the path data of a 24 × 24 line drawing (stroked, not filled), like the other
 * icons of the IDE. To give an example an icon, set "icon" in examples/examples.json to one of
 * these names; to add an icon, add a line here.
 */

const ICONS = {
  // Crops
  wheat:
    "M12 21V8M12 8c-2-1-2-4 0-5 2 1 2 4 0 5zM12 13c-3 0-4-2-4-4 2 0 4 1 4 4zM12 13c3 0 4-2 4-4-2 0-4 1-4 4z" +
    "M12 18c-3 0-4-2-4-4 2 0 4 1 4 4zM12 18c3 0 4-2 4-4-2 0-4 1-4 4z",
  maize:
    "M12 3c2.5 0 4 3 4 8s-1.5 8-4 8-4-3-4-8 1.5-8 4-8zM10 7h4M9.5 11h5M10 15h4" +
    "M8 14c-3 1-4 4-4 7 3-1 5-3 6-5M16 14c3 1 4 4 4 7-3-1-5-3-6-5",
  sprout: "M12 21v-9M12 12c0-4-3-7-8-7 0 4 3 7 8 7zM12 10c0-3 2.5-6 7-6 0 3.5-2.5 6-7 6z",
  rows:
    "M3 20h18M7 20v-5M7 15c-2 0-3-1-3-3 2 0 3 1 3 3zM7 15c2 0 3-1 3-3-2 0-3 1-3 3z" +
    "M17 20v-5M17 15c-2 0-3-1-3-3 2 0 3 1 3 3zM17 15c2 0 3-1 3-3-2 0-3 1-3 3z",
  // Management
  calendar: "M4 6h16v14H4zM4 10h16M8 3v5M16 3v5M8 14h2M14 14h2M8 17h2",
  drop: "M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z",
  coin:
    "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM15 8.5c-.5-1-1.6-1.5-3-1.5-1.7 0-3 .9-3 2.2 0 3 6 1.6 6 4.6" +
    " 0 1.3-1.3 2.2-3 2.2-1.4 0-2.6-.6-3-1.6M12 5.5V7M12 17v1.5",
  // Weather and soil
  rain: "M7 15a4 4 0 0 1 .5-8 5 5 0 0 1 9.5 1.5A3.5 3.5 0 0 1 17 15zM8 18l-1 2M12 18l-1 2M16 18l-1 2",
  thermometer: "M14 14.5V5a2 2 0 0 0-4 0v9.5a4 4 0 1 0 4 0zM12 9v7",
  pin: "M12 21s-7-6.5-7-12a7 7 0 0 1 14 0c0 5.5-7 12-7 12zM12 6.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  soilwater: "M12 3c3 4 4.5 6 4.5 8a4.5 4.5 0 0 1-9 0c0-2 1.5-4 4.5-8zM3 18h18M5 21h14",
  flask: "M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3M7.5 15h9",
  // Analysis
  bars: "M4 20h16M7 20v-6M12 20V8M17 20V10",
  sliders: "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M14 4v4M8 10v4M16 16v4",
  check: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.5l3 3 5-6",
  line: "M4 4v16h16M7 15l4-5 3 3 5-6",
  layers: "M12 4l9 4-9 4-9-4zM3 12l9 4 9-4M3 16l9 4 9-4",
  // Files
  table: "M4 4h16v16H4zM4 9h16M4 14h16M10 4v16",
  download: "M12 4v11M7 10l5 5 5-5M4 20h16",
};

/** An `<svg>` element with the icon `name`, or the sprout when there is no such icon. */
export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name] ?? ICONS.sprout);
  svg.append(path);
  return svg;
}
