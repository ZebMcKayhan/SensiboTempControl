// ── Events table rebuilder ────────────────────────────────────────────────────
function rebuildEventsTable(rows) {
  const wrap = document.getElementById('events-wrap');
  if (!wrap) return;
  if (!rows || rows.length === 0) {
    wrap.innerHTML = '<p style="color:#888;font-size:0.85rem">No changes logged yet.</p>';
    return;
  }
  const cols = ['timestamp','target_room_temp','room_temp','average_temp','ac_set_temp','ac_action','fan_action'];
  const heads = ['Timestamp','Target °C','Room °C','Avg °C','AC Set °C','AC Action','Fan Action'];
  let html = '<table><thead><tr>' +
    heads.map(h => '<th>' + h + '</th>').join('') +
    '</tr></thead><tbody>';
  for (const r of rows) {
    html += '<tr>' + cols.map(c => '<td>' + (r[c] ?? '') + '</td>').join('') + '</tr>';
  }
  html += '</tbody></table>';
  wrap.innerHTML = html;
}

// ── Outdoor temp status box updater ──────────────────────────────────────────
function updateOutdoorTempDisplay(temp, timeIso) {
  const tempEl = document.getElementById('outdoor_temp');
  const timeEl = document.getElementById('outdoor_temp_time');
  if (!tempEl) return; // feature disabled — element not in DOM
  if (temp === null || temp === undefined || timeIso === null || timeIso === undefined) {
    tempEl.textContent = '—';
    if (timeEl) timeEl.textContent = '';
    return;
  }
  // API time is "YYYY-MM-DDTHH:MM" — append seconds for reliable Date parsing
  const isoStr = (typeof timeIso === 'string' && timeIso.length === 16) ? timeIso + ':00' : timeIso;
  const apiTime = new Date(isoStr);
  const ageMs = Date.now() - apiTime.getTime(); // negative = future timestamp
  tempEl.textContent = (ageMs > 3600 * 1000) ? 'N/A' : Number(temp).toFixed(1);
  if (timeEl) {
    const h = String(apiTime.getHours()).padStart(2, '0');
    const m = String(apiTime.getMinutes()).padStart(2, '0');
    timeEl.textContent = h + ':' + m;
  }
}

// ── Countdown / auto-refresh loop ─────────────────────────────────────────────
(function () {
  let countdown = 300;
  const countEl = document.getElementById('countdown');
  setInterval(() => {
    countdown--;
    if (countEl) countEl.textContent = countdown;
    if (countdown <= 0) {
      countdown = 300;

      // Refresh status
      fetch('/api/status').then(r => r.json()).then(d => {
        const set = (id, v) => { const el = document.getElementById(id); if(el && v !== undefined) el.textContent = v; };
        set('room_temp',   d.room_temp   ?? '—');
        set('avg_temp',    (d.avg_temp !== undefined && d.avg_temp !== null) ? Number(d.avg_temp).toFixed(2) : '—');
        set('ac_set_temp', d.ac_set_temp ?? '—');
        set('ac_fan',      d.ac_fan      ?? '—');
        set('ac_mode',     d.ac_mode     ?? '—');
        set('last_checked',d.last_checked ?? '—');
        updateOutdoorTempDisplay(d.outdoor_temp ?? null, d.outdoor_temp_time ?? null);
        if (d.target_room_temp !== undefined) {
          set('target_temp', Number(d.target_room_temp).toFixed(1));
          const cfgTargetEl = document.getElementById('cfg_target');
          if (cfgTargetEl) cfgTargetEl.textContent = Number(d.target_room_temp).toFixed(1) + ' °C';
          if (window._updateTargetUI) window._updateTargetUI(d.target_room_temp);
        }
      }).catch(() => {});

      // Refresh chart (maintains currently selected view and date)
      if (window._loadChart) window._loadChart();

      // Refresh events table
      fetch('/api/events').then(r => r.json()).then(rebuildEventsTable).catch(() => {});
    }
  }, 1000);
})();

// ── Force Update button ───────────────────────────────────────────────────────
(function () {
  const btn = document.getElementById('forceUpdateBtn');
  const statusEl = document.getElementById('forceUpdateStatus');
  if (!btn) return;

  let clearTimer = null;

  function setStatus(text, type) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.className = 'force-status' + (type ? ' ' + type : '');
    if (clearTimer) {
      clearTimeout(clearTimer);
      clearTimer = null;
    }
    if (text && type === 'is-ok') {
      clearTimer = setTimeout(() => {
        statusEl.textContent = '';
        statusEl.className = 'force-status';
      }, 10000);
    }
  }

  btn.addEventListener('click', () => {
    btn.disabled = true;
    const origText = btn.textContent;
    btn.textContent = 'Sending…';
    setStatus('', '');

    fetch('/api/force_update', { method: 'POST' })
      .then(async r => {
        if (r.redirected) {
          throw new Error('Session expired — please log in again');
        }
        const data = await r.json().catch(() => ({}));
        if (!r.ok) {
          throw new Error(data.error || 'Force update failed');
        }
        return data;
      })
      .then(data => {
        const st = data.ac_state || {};
        const set = (id, v) => { const el = document.getElementById(id); if (el && v !== undefined && v !== null) el.textContent = v; };
        set('ac_set_temp', st.targetTemperature);
        set('ac_fan', st.fanLevel);
        set('ac_mode', st.mode);

        const changed = Array.isArray(data.changed_properties) && data.changed_properties.length > 0
          ? data.changed_properties.join(', ')
          : 'none';
        const tempPart = st.targetTemperature !== undefined && st.targetTemperature !== null ? `${st.targetTemperature}°C` : '';
        const modePart = st.mode || '';
        const fanPart = st.fanLevel || '';
        const summary = [tempPart, modePart, fanPart].filter(Boolean).join(', ');
        setStatus(`Sent (${summary}) · status: ${data.command_status}, changed: ${changed}`, 'is-ok');
      })
      .catch(err => {
        setStatus(err.message || 'Force update failed', 'is-error');
      })
      .finally(() => {
        btn.disabled = false;
        btn.textContent = origText;
      });
  });
})();
