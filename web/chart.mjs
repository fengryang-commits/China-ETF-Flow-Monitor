const NS = "http://www.w3.org/2000/svg";
const palette = {line: "#386b9a", gain: "#007a69", loss: "#a04437", grid: "#d8e4e9", axis: "#8299a4"};

function svgNode(tag, attrs, text) {
  const element = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (text != null) element.textContent = text;
  return element;
}

function scale(points, top, bottom, includeZero = true, minPad = 1) {
  const present = points.filter(value => value != null);
  if (includeZero) present.push(0);
  if (!present.length) present.push(100);
  let min = Math.min(...present), max = Math.max(...present);
  const pad = (max - min) * 0.13 || Math.max(minPad, Math.abs(max) * .02);
  min -= pad;
  max += pad;
  return {min, max, y: value => bottom - (value - min) * (bottom - top) / (max - min)};
}

function pathFor(points, x, y, breaks) {
  let last = false;
  return points.map((value, i) => {
    if (value == null) {
      last = false;
      return "";
    }
    const token = (last && !breaks?.[i] ? "L" : "M") + x(i) + " " + y(value);
    last = true;
    return token;
  }).join(" ");
}

function addLine(svg, points, x, y, stroke, gaps) {
  svg.append(svgNode("path", {d: pathFor(points, x, y, gaps), fill: "none", stroke, "stroke-width": 2}));
  points.forEach((value, i) => {
    if (value == null) return;
    const joinsPrevious = points[i - 1] != null && !gaps?.[i];
    const joinsNext = points[i + 1] != null && !gaps?.[i + 1];
    if (!joinsPrevious && !joinsNext) svg.append(svgNode("circle", {cx: x(i), cy: y(value), r: 3, fill: stroke}));
  });
}

export function drawHistory(host, series, onInspect, {showShares = false, bands = [], initialPoint} = {}) {
  const width = Math.max(246, host.clientWidth);
  const left = 44, right = width - 34;
  const unit = (right - left) / Math.max(series.length, 1);
  const x = i => left + unit * (i + .5);
  const bar = showShares ? [] : series.map(row => row.daily.value == null ? null : row.daily.value / 1e8);
  const mainLine = series.map(row => {
    const value = showShares ? row.shares : row.cumulative;
    return value == null ? null : value / 1e8;
  });
  const breaks = showShares ? series.map(row => row.conversion) : undefined;
  const index = series.map(row => row.index);
  const flowScale = scale(bar, 15, 146);
  const mainScale = scale(mainLine, 15, 146, !showShares);
  const indexScale = scale(index, 179, 263, false);
  const svg = svgNode("svg", {viewBox: "0 0 " + width + " 294", height: 294, "aria-hidden": "true"});
  for (const band of bands) {
    const color = band.direction > 0 ? palette.gain : palette.loss;
    svg.append(svgNode("rect", {x: left + unit * band.start, y: 15,
      width: unit * (band.end - band.start + 1), height: 248, fill: color, "fill-opacity": .13,
      stroke: color, "stroke-opacity": .4, class: "flow-signal-band"}));
  }
  const line = (x1, y1, x2, y2, stroke, extra = {}) =>
    svg.append(svgNode("line", {x1, y1, x2, y2, stroke, ...extra}));
  const label = (xValue, y, content, extra = {}) =>
    svg.append(svgNode("text", {x: xValue, y, ...extra}, content));
  const axis = (s, showRight) => {
    for (const i of [0, .5, 1]) {
      const value = s.min + (s.max - s.min) * i;
      const y = s.y(value);
      if (!showRight) line(left, y, right, y, palette.grid);
      label(showRight ? right + 4 : left - 5, y + 4, value.toFixed(Math.abs(value) < 10 ? 1 : 0),
        {"text-anchor": showRight ? "start" : "end", style: showRight ? "fill:" + palette.line : ""});
    }
  };
  if (showShares) {
    if (mainLine.some(value => value != null)) axis(mainScale, false);
    else label(left, 80, "该区间无场内份额观测");
  } else {
    axis(flowScale, false);
    axis(mainScale, true);
    line(left, flowScale.y(0), right, flowScale.y(0), palette.axis);
  }
  if (index.some(value => value != null)) axis(indexScale, false);
  label(left, 169, "跟踪指数 · 基准 100");
  for (let i = 0; i < bar.length; i++) {
    const value = bar[i];
    if (value == null || value === 0) continue;
    const y = flowScale.y(value), zero = flowScale.y(0);
    svg.append(svgNode("rect", {x: x(i) - unit * .34, y: Math.min(y, zero),
      width: Math.max(.7, unit * .68), height: Math.max(.75, Math.abs(y - zero)),
      fill: value > 0 ? palette.gain : palette.loss,
      opacity: series[i].daily.count === series[i].daily.expected ? .84 : .35}));
  }
  for (const [points, transform, stroke, gaps] of [[mainLine, mainScale, palette.line, breaks],
    [index, indexScale, "#234e68"]]) {
    addLine(svg, points, x, transform.y, stroke, gaps);
  }
  series.forEach((row, i) => {
    if (row.holderEvidence) {
      line(x(i), 15, x(i), 263, "#775096",
        {"stroke-dasharray": "3 3", "class": "holder-chart-mark"});
      svg.append(svgNode("rect", {x: x(i) - 3.5, y: 8.5, width: 7, height: 7,
        fill: "#775096", transform: "rotate(45 " + x(i) + " 12)"}));
    }
    if (showShares && row.contrarian && mainLine[i] != null) {
      const y = mainScale.y(mainLine[i]);
      svg.append(svgNode("rect", {x: x(i) - 2.7, y: y - 2.7, width: 5.4, height: 5.4,
        fill: "#946609", stroke: "#fff", "stroke-width": 1, "class": "contrarian-chart-mark",
        transform: "rotate(45 " + x(i) + " " + y + ")"}));
    }
  });

  inspectChart(host, svg, series, onInspect, {width, left, right, top: 15, bottom: 263, initialPoint});
}

export function drawCapComparison(host, series, onInspect, {showAum = false} = {}) {
  const width = Math.max(246, host.clientWidth);
  const left = 49, right = width - (showAum ? 64 : 53), top = 17, bottom = 210;
  const svg = svgNode("svg", {viewBox: `0 0 ${width} ${bottom + 31}`, height: bottom + 31, "aria-hidden": "true"});
  const step = (right - left) / series.length;
  const x = i => left + (i + .5) * step;
  const close = series.map(row => row.close);
  const metric = series.map(row => showAum ? (row.aum == null ? null : row.aum / 1e8) : row.ratio);
  const rightFormat = showAum ? value => value.toLocaleString("zh-CN", {maximumFractionDigits: 2})
    : value => value.toFixed(2) + "%";
  for (const [points, rightAxis, color, format] of [
    [close, false, "#234e68", value => Math.round(value).toLocaleString("zh-CN")],
    [metric, true, palette.gain, rightFormat],
  ]) {
    if (points.every(value => value == null)) continue;
    const s = scale(points, top, bottom, false, rightAxis ? .05 : 1);
    for (const fraction of [0, .25, .5, .75, 1]) {
      const value = s.min + (s.max - s.min) * fraction, y = s.y(value);
      if (!rightAxis) svg.append(svgNode("line", {x1: left, y1: y, x2: right, y2: y, stroke: palette.grid}));
      svg.append(svgNode("text", {x: rightAxis ? right + 6 : left - 6, y: y + 4,
        "text-anchor": rightAxis ? "start" : "end", style: "fill:" + color}, format(value)));
    }
    if (rightAxis && showAum) {
      const segments = [];
      let previous = null;
      points.forEach((value, i) => {
        if (value == null) return;
        if (previous != null && i > previous + 1 && (series[i].aumMonthly || series[previous].aumMonthly)
            && Date.parse(series[i].day) - Date.parse(series[previous].day) <= 38 * 86400000) {
          segments.push(`M${x(previous)} ${s.y(points[previous])}L${x(i)} ${s.y(value)}`);
        }
        previous = i;
      });
      if (segments.length) svg.append(svgNode("path", {d: segments.join(" "), fill: "none",
        stroke: color, "stroke-width": 1.5, "stroke-dasharray": "4 3", class: "monthly-aum-line"}));
    }
    addLine(svg, points, x, s.y, color);
  }
  const years = Date.parse(series.at(-1).day) - Date.parse(series[0].day) > 366 * 86400000;
  inspectChart(host, svg, series, onInspect, {width, left, right, top, bottom,
    tickLabel: years ? day => day.slice(0, 7) : undefined});
}

function inspectChart(host, svg, series, onInspect, {width, left, right, top, bottom, initialPoint,
  tickLabel = day => day.slice(5)}) {
  const unit = (right - left) / series.length;
  const x = i => left + unit * (i + .5);
  const ticks = Math.min(series.length, width < 500 ? 3 : 5);
  for (let j = 0; j < ticks; j++) {
    const i = ticks === 1 ? 0 : Math.round(j * (series.length - 1) / (ticks - 1));
    const tickX = Math.min(right + 7, Math.max(left - 4, x(i)));
    svg.append(svgNode("text", {x: tickX, y: bottom + 23, "text-anchor": "middle"}, tickLabel(series[i].day)));
  }
  const marker = svgNode("line", {y1: top, y2: bottom, stroke: palette.axis, "stroke-dasharray": "4 3"});
  svg.append(marker);
  let selected;
  const inspect = i => {
    const point = Math.max(0, Math.min(series.length - 1, i));
    if (point === selected) return;
    selected = point;
    marker.setAttribute("x1", x(selected));
    marker.setAttribute("x2", x(selected));
    onInspect(series[selected], selected);
  };
  const inspectPointer = event => {
    const bounds = svg.getBoundingClientRect();
    inspect(Math.floor(((event.clientX - bounds.left) * width / bounds.width - left) / unit));
  };
  svg.addEventListener("pointermove", inspectPointer);
  svg.addEventListener("pointerdown", inspectPointer);
  host.onkeydown = event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const targets = {ArrowLeft: selected - 1, ArrowRight: selected + 1, Home: 0, End: series.length - 1};
    inspect(targets[event.key]);
  };
  host.replaceChildren(svg);
  inspect(initialPoint ?? series.length - 1);
}
