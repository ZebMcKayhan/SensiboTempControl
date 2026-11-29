// ── Target Temperature Controller ───────────────────────────────────────────
(function () {
  const cfg = window.DASHBOARD_CONFIG || {};
  let currentTarget = cfg.target;
  window._currentTarget = currentTarget;
  const minTemp = cfg.minTemp;
  const maxTemp = cfg.maxTemp;
  const minRel = cfg.minRel;
  const maxRel = cfg.maxRel;

  function updateButtonStates(val) {
    const upBtn = document.getElementById('targetUpBtn');
    const downBtn = document.getElementById('targetDownBtn');
    if (upBtn) upBtn.disabled = val >= maxTemp;
    if (downBtn) downBtn.disabled = val <= minTemp;
  }

  function updateDynamicLimits(val) {
    const limitsEl = document.getElementById('hero_limits_range');
    if (!limitsEl) return;
    const base = Math.floor(val);
    const low = Math.max(minTemp, base + minRel);
    const high = Math.min(maxTemp, base + maxRel);
    limitsEl.textContent = `${low}° – ${high}°C`;
  }

  function adjustTarget(delta) {
    const nextTarget = Math.round((currentTarget + delta) * 10) / 10;
    if (nextTarget < minTemp || nextTarget > maxTemp) return;

    const upBtn = document.getElementById('targetUpBtn');
    const downBtn = document.getElementById('targetDownBtn');
    if (upBtn) upBtn.disabled = true;
    if (downBtn) downBtn.disabled = true;

    fetch('/api/target_temp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ delta: delta })
    })
    .then(r => {
      if (!r.ok) {
        return r.json().then(d => { throw new Error(d.error || 'Update failed'); });
      }
      return r.json();
    })
    .then(data => {
      currentTarget = data.target_room_temp;
      window._currentTarget = currentTarget;
      const targetEl = document.getElementById('target_temp');
      if (targetEl) targetEl.textContent = Number(currentTarget).toFixed(1);
      const cfgTargetEl = document.getElementById('cfg_target');
      if (cfgTargetEl) cfgTargetEl.textContent = Number(currentTarget).toFixed(1) + ' °C';
      updateButtonStates(currentTarget);
      updateDynamicLimits(currentTarget);
      if (window._loadChart) window._loadChart();
    })
    .catch(err => {
      alert('Could not update target temperature: ' + err.message);
      updateButtonStates(currentTarget);
    });
  }

  const upBtn = document.getElementById('targetUpBtn');
  const downBtn = document.getElementById('targetDownBtn');
  if (upBtn) upBtn.addEventListener('click', () => adjustTarget(0.1));
  if (downBtn) downBtn.addEventListener('click', () => adjustTarget(-0.1));

  updateButtonStates(currentTarget);
  updateDynamicLimits(currentTarget);

  window._updateTargetUI = function (val) {
    currentTarget = val;
    window._currentTarget = val;
    updateButtonStates(val);
    updateDynamicLimits(val);
  };
})();
