// ── Chart renderer & Time-Window Controller ──────────────────────────────────
(function () {
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const W = 900, H = 240;
  const PAD = { top: 14, right: 16, bottom: 36, left: 44 };

  let currentView = '24h';
  let currentDate = new Date();

  function makeSvgEl(tag, attrs) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    return el;
  }

  function formatIsoDate(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }

  function getMonday(d) {
    const dt = new Date(d);
    const day = dt.getDay(); // 0 is Sun, 1 is Mon
    const diff = dt.getDate() - day + (day === 0 ? -6 : 1);
    return new Date(dt.getFullYear(), dt.getMonth(), diff);
  }

  function updateViewButtons() {
    document.querySelectorAll('.view-btn').forEach(btn => {
      if (btn.dataset.view === currentView) {
        btn.classList.add('active');
      } else {
        btn.classList.remove('active');
      }
    });
  }

  function setView(newView) {
    if (newView === currentView) return;
    const oldView = currentView;
    currentView = newView;

    if (newView === '24h') {
      currentDate = new Date();
    } else if (newView === 'day') {
      if (oldView === '24h') {
        currentDate = new Date();
      } else if (oldView === 'week') {
        currentDate = getMonday(currentDate);
      } else if (oldView === 'month') {
        currentDate = new Date(currentDate.getFullYear(), currentDate.getMonth(), 1);
      }
    } else if (newView === 'week') {
      if (oldView === '24h') {
        currentDate = new Date();
      } else if (oldView === 'day') {
        // Keep currentDate (the week that day is a part of)
      } else if (oldView === 'month') {
        currentDate = new Date(currentDate.getFullYear(), currentDate.getMonth(), 1);
      }
    } else if (newView === 'month') {
      if (oldView === '24h') {
        currentDate = new Date();
      } else if (oldView === 'day') {
        // Keep currentDate (month that day is part of)
      } else if (oldView === 'week') {
        currentDate = getMonday(currentDate);
      }
    }

    updateViewButtons();
    loadChart();
  }

  function navigate(step) {
    if (currentView === 'day') {
      currentDate.setDate(currentDate.getDate() + step);
    } else if (currentView === 'week') {
      currentDate.setDate(currentDate.getDate() + (step * 7));
    } else if (currentView === 'month') {
      currentDate = new Date(currentDate.getFullYear(), currentDate.getMonth() + step, 1);
    }
    loadChart();
  }

  // ── Shared X-axis renderer (used by main chart and outdoor chart) ─────────
  function drawXAxis(svg, view, tStart, tEnd, txFn, W_px, H_px, pad) {
    if (view === '24h') {
      const tStartDate = new Date(tStart);
      let firstHour = new Date(tStartDate);
      firstHour.setMinutes(0, 0, 0, 0);
      firstHour.setTime(firstHour.getTime() + 3600 * 1000);
      if (firstHour.getHours() % 2 !== 0) {
        firstHour.setTime(firstHour.getTime() + 3600 * 1000);
      }
      for (let t = firstHour.getTime(); t < tEnd; t += 3600 * 1000) {
        const x = txFn(t);
        const hr = new Date(t).getHours();
        const isEven = (hr % 2 === 0);
        if (isEven) {
          svg.appendChild(makeSvgEl('line', {
            x1: x, y1: pad.top, x2: x, y2: H_px - pad.bottom,
            stroke: '#e5e7eb', 'stroke-width': '1',
          }));
          const lbl = makeSvgEl('text', {
            x: x, y: H_px - pad.bottom + 14,
            'text-anchor': 'middle', 'font-size': '11', fill: '#888',
          });
          lbl.textContent = hr.toString().padStart(2, '0') + ':00';
          svg.appendChild(lbl);
        } else {
          svg.appendChild(makeSvgEl('line', {
            x1: x, y1: H_px - pad.bottom, x2: x, y2: H_px - pad.bottom + 4,
            stroke: '#cbd5e1', 'stroke-width': '1',
          }));
        }
      }
    } else if (view === 'day') {
      for (let hr = 0; hr <= 24; hr++) {
        const t = tStart + hr * 3600 * 1000;
        const x = txFn(t);
        const isEven = (hr % 2 === 0);
        if (isEven) {
          svg.appendChild(makeSvgEl('line', {
            x1: x, y1: pad.top, x2: x, y2: H_px - pad.bottom,
            stroke: '#e5e7eb', 'stroke-width': '1',
          }));
          const lbl = makeSvgEl('text', {
            x: x, y: H_px - pad.bottom + 14,
            'text-anchor': 'middle', 'font-size': '11', fill: '#888',
          });
          lbl.textContent = hr.toString().padStart(2, '0') + ':00';
          svg.appendChild(lbl);
        } else {
          svg.appendChild(makeSvgEl('line', {
            x1: x, y1: H_px - pad.bottom, x2: x, y2: H_px - pad.bottom + 4,
            stroke: '#cbd5e1', 'stroke-width': '1',
          }));
        }
      }
    } else if (view === 'week') {
      const dayNames = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
      for (let i = 0; i < 7; i++) {
        const dayStart = tStart + i * 24 * 3600 * 1000;
        const x = txFn(dayStart);
        svg.appendChild(makeSvgEl('line', {
          x1: x, y1: pad.top, x2: x, y2: H_px - pad.bottom,
          stroke: '#e5e7eb', 'stroke-width': '1',
        }));
        const dDate = new Date(dayStart);
        const lbl = makeSvgEl('text', {
          x: x + 4, y: H_px - pad.bottom + 14,
          'text-anchor': 'start', 'font-size': '11', fill: '#888',
        });
        lbl.textContent = dayNames[i] + ' ' + dDate.getDate();
        svg.appendChild(lbl);
        const noon = dayStart + 12 * 3600 * 1000;
        const noonX = txFn(noon);
        svg.appendChild(makeSvgEl('line', {
          x1: noonX, y1: H_px - pad.bottom, x2: noonX, y2: H_px - pad.bottom + 4,
          stroke: '#cbd5e1', 'stroke-width': '1',
        }));
      }
    } else if (view === 'month') {
      const mStart = new Date(tStart);
      const year = mStart.getFullYear();
      const month = mStart.getMonth();
      const daysInMonth = new Date(year, month + 1, 0).getDate();
      for (let d = 1; d <= daysInMonth; d++) {
        const dTime = new Date(year, month, d).getTime();
        const x = txFn(dTime);
        if (d % 2 === 0) {
          svg.appendChild(makeSvgEl('line', {
            x1: x, y1: pad.top, x2: x, y2: H_px - pad.bottom,
            stroke: '#e5e7eb', 'stroke-width': '1',
          }));
          const lbl = makeSvgEl('text', {
            x: x, y: H_px - pad.bottom + 14,
            'text-anchor': 'middle', 'font-size': '11', fill: '#888',
          });
          lbl.textContent = String(d);
          svg.appendChild(lbl);
        } else {
          svg.appendChild(makeSvgEl('line', {
            x1: x, y1: H_px - pad.bottom, x2: x, y2: H_px - pad.bottom + 4,
            stroke: '#cbd5e1', 'stroke-width': '1',
          }));
        }
      }
    }
  }

  function renderChart(data) {
    const svg = document.getElementById('tempChart');
    const emptyMsg = document.getElementById('chartEmpty');

    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const pts = (data && data.points) ? data.points : [];
    const targetTemp = (data && data.target_temp !== undefined) ? data.target_temp : 22.8;
    const view = (data && data.view) ? data.view : currentView;

    if (pts.length === 0) {
      emptyMsg.style.display = '';
    } else {
      emptyMsg.style.display = 'none';
    }
    svg.style.display = '';

    // Parse start and end timestamps into local epoch ms
    const tStart = data.start_iso ? new Date(data.start_iso).getTime() : (Date.now() - 24 * 3600 * 1000);
    const tEnd   = data.end_iso   ? new Date(data.end_iso).getTime()   : Date.now();

    // Value domain: snap to whole degrees (floor min, ceil max), 1°C ticks
    let vMin, vMax;
    if (pts.length > 0) {
      const allVals = pts.flatMap(p => [p.room_temp, p.ac_set_temp, p.target_room_temp, p.average_temp]).filter(v => v !== null && v !== undefined && !isNaN(v));
      if (allVals.length > 0) {
        vMin = Math.floor(Math.min(...allVals));
        vMax = Math.ceil(Math.max(...allVals));
      } else {
        vMin = Math.floor(targetTemp - 2);
        vMax = Math.ceil(targetTemp + 2);
      }
    } else {
      vMin = Math.floor(targetTemp - 2);
      vMax = Math.ceil(targetTemp + 2);
    }
    if (vMin === vMax) {
      vMin -= 1;
      vMax += 1;
    }

    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top  - PAD.bottom;

    function tx(epochMs) {
      if (tEnd <= tStart) return PAD.left;
      return PAD.left + ((epochMs - tStart) / (tEnd - tStart)) * plotW;
    }
    function ty(val) {
      return PAD.top + plotH - ((val - vMin) / (vMax - vMin)) * plotH;
    }

    // ── Grid lines & Y-axis labels (1°C per tick) ─────────────────────────
    for (let val = vMin; val <= vMax; val++) {
      const y = ty(val);
      svg.appendChild(makeSvgEl('line', {
        x1: PAD.left, y1: y, x2: W - PAD.right, y2: y,
        stroke: '#e5e7eb', 'stroke-width': '1',
      }));
      const lbl = makeSvgEl('text', {
        x: PAD.left - 5, y: y + 4,
        'text-anchor': 'end', 'font-size': '11', fill: '#888',
      });
      lbl.textContent = String(val);
      svg.appendChild(lbl);
    }

    // ── X-axis ticks & grid lines per view ─────────────────────────────────
    drawXAxis(svg, view, tStart, tEnd, tx, W, H, PAD);

    // ── Clip rect so lines don't overflow plot area ───────────────────────
    const clipId = 'chartClip';
    const defs = makeSvgEl('defs', {});
    const clip = makeSvgEl('clipPath', { id: clipId });
    clip.appendChild(makeSvgEl('rect', {
      x: PAD.left, y: PAD.top, width: plotW, height: plotH,
    }));
    defs.appendChild(clip);
    svg.appendChild(defs);

    // Segmented polyline builder (breaks across missing data gaps)
    function buildPolylineSegments(series, color, dasharray, maxGapMs) {
      if (series.length < 1) return;

      const chunks = [];
      let curChunk = [series[0]];
      for (let i = 1; i < series.length; i++) {
        if (series[i][0] - series[i - 1][0] > maxGapMs) {
          chunks.push(curChunk);
          curChunk = [];
        }
        curChunk.push(series[i]);
      }
      if (curChunk.length > 0) chunks.push(curChunk);

      for (const chunk of chunks) {
        if (chunk.length === 1) {
          const [t, v] = chunk[0];
          svg.appendChild(makeSvgEl('circle', {
            cx: tx(t), cy: ty(v), r: '2.5',
            fill: color,
            'clip-path': 'url(#' + clipId + ')',
          }));
          continue;
        }
        const pointsStr = chunk.map(([t, v]) => tx(t).toFixed(1) + ',' + ty(v).toFixed(1)).join(' ');
        const attrs = {
          points: pointsStr,
          fill: 'none',
          stroke: color,
          'stroke-width': '2',
          'stroke-linejoin': 'miter',
          'stroke-linecap': 'square',
          'clip-path': 'url(#' + clipId + ')',
        };
        if (dasharray) attrs['stroke-dasharray'] = dasharray;
        svg.appendChild(makeSvgEl('polyline', attrs));
      }
    }

    function parseTS(s) {
      return new Date(s).getTime();
    }

    let maxGapMs = 30 * 60 * 1000;
    if (view === 'week') maxGapMs = 2 * 3600 * 1000;
    if (view === 'month') maxGapMs = 6 * 3600 * 1000;

    if (pts.length > 0) {
      const targetSeries = pts.map(p => [parseTS(p.timestamp), (p.target_room_temp !== undefined && p.target_room_temp !== null) ? p.target_room_temp : targetTemp]);
      const avgSeries    = pts.filter(p => p.average_temp !== null && p.average_temp !== undefined).map(p => [parseTS(p.timestamp), p.average_temp]);
      const acSeries     = pts.map(p => [parseTS(p.timestamp), p.ac_set_temp]);
      const roomSeries   = pts.map(p => [parseTS(p.timestamp), p.room_temp]);

      buildPolylineSegments(targetSeries, '#16a34a', '7,4', maxGapMs);
      buildPolylineSegments(avgSeries,    '#38bdf8', '4,3', maxGapMs);
      buildPolylineSegments(acSeries,     '#f59e0b', null, maxGapMs);
      buildPolylineSegments(roomSeries,   '#2563eb', null, maxGapMs);
    } else {
      // Fallback target temp: horizontal dashed line across full width
      const targetY = ty(targetTemp);
      svg.appendChild(makeSvgEl('line', {
        x1: PAD.left, y1: targetY, x2: W - PAD.right, y2: targetY,
        stroke: '#16a34a', 'stroke-width': '2',
        'stroke-dasharray': '7,4',
        'clip-path': 'url(#' + clipId + ')',
      }));
    }

    // Axes borders
    svg.appendChild(makeSvgEl('line', {
      x1: PAD.left, y1: PAD.top, x2: PAD.left, y2: H - PAD.bottom,
      stroke: '#cbd5e1', 'stroke-width': '1',
    }));
    svg.appendChild(makeSvgEl('line', {
      x1: PAD.left, y1: H - PAD.bottom, x2: W - PAD.right, y2: H - PAD.bottom,
      stroke: '#cbd5e1', 'stroke-width': '1',
    }));
  }

  // ── Outdoor temperature chart renderer ───────────────────────────────────
  function renderOutdoorChart(data) {
    const svg = document.getElementById('outdoorChart');
    if (!svg) return; // feature disabled — element not in DOM
    const emptyMsg = document.getElementById('outdoorChartEmpty');

    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const odPts = (data && data.points)
      ? data.points.filter(p => p.outdoor_temp !== null && p.outdoor_temp !== undefined)
      : [];
    const view = (data && data.view) ? data.view : currentView;

    if (odPts.length === 0) {
      if (emptyMsg) emptyMsg.style.display = '';
      svg.style.display = '';
      return;
    }
    if (emptyMsg) emptyMsg.style.display = 'none';
    svg.style.display = '';

    const tStart = data.start_iso ? new Date(data.start_iso).getTime() : (Date.now() - 24 * 3600 * 1000);
    const tEnd   = data.end_iso   ? new Date(data.end_iso).getTime()   : Date.now();
    const plotW  = W - PAD.left - PAD.right;
    const plotH  = H - PAD.top  - PAD.bottom;

    // Y-axis domain
    const vals = odPts.map(p => p.outdoor_temp);
    let vMin = Math.floor(Math.min(...vals));
    let vMax = Math.ceil(Math.max(...vals));
    if (vMin === vMax) { vMin -= 1; vMax += 1; }
    const span = vMax - vMin;

    // Tick rules: major gridline step and optional minor step
    let majorStep, minorStep;
    if (span <= 10)      { majorStep = 1; minorStep = null; }
    else if (span <= 20) { majorStep = 2; minorStep = 1; }
    else                 { majorStep = 5; minorStep = 1; }

    function tx(epochMs) {
      if (tEnd <= tStart) return PAD.left;
      return PAD.left + ((epochMs - tStart) / (tEnd - tStart)) * plotW;
    }
    function ty(val) {
      return PAD.top + plotH - ((val - vMin) / (vMax - vMin)) * plotH;
    }

    // Minor cross-ticks on Y axis + light gridlines
    if (minorStep !== null) {
      let mv = Math.ceil(vMin / minorStep) * minorStep;
      for (; mv <= vMax; mv += minorStep) {
        if (mv % majorStep === 0) continue;
        const y = ty(mv);
        svg.appendChild(makeSvgEl('line', {
          x1: PAD.left - 4, y1: y, x2: PAD.left, y2: y,
          stroke: '#cbd5e1', 'stroke-width': '1',
        }));
        svg.appendChild(makeSvgEl('line', {
          x1: PAD.left, y1: y, x2: W - PAD.right, y2: y,
          stroke: '#f1f5f9', 'stroke-width': '1',
        }));
      }
    }

    // Major gridlines and Y-axis labels
    let mv2 = Math.ceil(vMin / majorStep) * majorStep;
    for (; mv2 <= vMax; mv2 += majorStep) {
      const y = ty(mv2);
      svg.appendChild(makeSvgEl('line', {
        x1: PAD.left, y1: y, x2: W - PAD.right, y2: y,
        stroke: '#e5e7eb', 'stroke-width': '1',
      }));
      const lbl = makeSvgEl('text', {
        x: PAD.left - 5, y: y + 4,
        'text-anchor': 'end', 'font-size': '11', fill: '#888',
      });
      lbl.textContent = String(mv2);
      svg.appendChild(lbl);
    }

    // X-axis (identical scale/ticks to main chart)
    drawXAxis(svg, view, tStart, tEnd, tx, W, H, PAD);

    // Clip rect
    const clipId = 'outdoorClip';
    const defs = makeSvgEl('defs', {});
    const clip = makeSvgEl('clipPath', { id: clipId });
    clip.appendChild(makeSvgEl('rect', {
      x: PAD.left, y: PAD.top, width: plotW, height: plotH,
    }));
    defs.appendChild(clip);
    svg.appendChild(defs);

    // Gap threshold (same as main chart)
    let maxGapMs = 30 * 60 * 1000;
    if (view === 'week')  maxGapMs = 2 * 3600 * 1000;
    if (view === 'month') maxGapMs = 6 * 3600 * 1000;

    // Build segmented polyline (break on gaps)
    const series = odPts.map(p => [new Date(p.timestamp).getTime(), p.outdoor_temp]);
    const chunks = [];
    if (series.length > 0) {
      let cur = [series[0]];
      for (let i = 1; i < series.length; i++) {
        if (series[i][0] - series[i - 1][0] > maxGapMs) { chunks.push(cur); cur = []; }
        cur.push(series[i]);
      }
      if (cur.length > 0) chunks.push(cur);
    }
    for (const chunk of chunks) {
      if (chunk.length === 1) {
        const [t, v] = chunk[0];
        svg.appendChild(makeSvgEl('circle', {
          cx: tx(t).toFixed(1), cy: ty(v).toFixed(1), r: '2.5',
          fill: '#f97316', 'clip-path': 'url(#' + clipId + ')',
        }));
        continue;
      }
      const pts_str = chunk.map(([t, v]) => tx(t).toFixed(1) + ',' + ty(v).toFixed(1)).join(' ');
      svg.appendChild(makeSvgEl('polyline', {
        points: pts_str, fill: 'none',
        stroke: '#f97316', 'stroke-width': '2',
        'stroke-linejoin': 'miter', 'stroke-linecap': 'square',
        'clip-path': 'url(#' + clipId + ')',
      }));
    }

    // Axes borders
    svg.appendChild(makeSvgEl('line', {
      x1: PAD.left, y1: PAD.top, x2: PAD.left, y2: H - PAD.bottom,
      stroke: '#cbd5e1', 'stroke-width': '1',
    }));
    svg.appendChild(makeSvgEl('line', {
      x1: PAD.left, y1: H - PAD.bottom, x2: W - PAD.right, y2: H - PAD.bottom,
      stroke: '#cbd5e1', 'stroke-width': '1',
    }));
  }

  function loadChart() {
    const url = `/api/chart?view=${currentView}&date=${formatIsoDate(currentDate)}`;
    fetch(url)
      .then(r => r.json())
      .then(data => {
        const chartNav = document.getElementById('chartNav');
        const navTitle = document.getElementById('navTitle');
        const navNext = document.getElementById('navNext');
        const chartTitle = document.getElementById('chartTitle');

        if (currentView === '24h') {
          chartNav.style.display = 'none';
          chartTitle.textContent = 'Last 24 Hours';
        } else {
          chartNav.style.display = 'flex';
          chartTitle.textContent = currentView.charAt(0).toUpperCase() + currentView.slice(1);
          navTitle.textContent = data.label || '';
          navNext.disabled = !data.can_go_next;
        }

        renderChart(data);
        renderOutdoorChart(data);
      })
      .catch(() => {});
  }

  // Button handlers
  document.querySelectorAll('.view-btn').forEach(btn => {
    btn.addEventListener('click', () => setView(btn.dataset.view));
  });
  document.getElementById('navPrev').addEventListener('click', () => navigate(-1));
  document.getElementById('navNext').addEventListener('click', () => navigate(1));

  // Initial load
  loadChart();

  // Expose loadChart for auto-refresh
  window._loadChart = loadChart;
})();
