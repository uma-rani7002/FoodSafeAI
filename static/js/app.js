/* ============================================================
   FoodSafeAI — Shared Application JavaScript
   ============================================================ */

'use strict';

/* ---- Theme Toggle ---- */
(function initTheme() {
  const saved = localStorage.getItem('fsai-theme') || 'light';
  document.documentElement.setAttribute('data-theme', saved);
})();

function toggleTheme() {
  const current = document.documentElement.getAttribute('data-theme') || 'light';
  const next = current === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('fsai-theme', next);
  const btn = document.getElementById('theme-toggle-btn');
  if (btn) {
    btn.setAttribute('aria-label', next === 'dark' ? 'Switch to light mode' : 'Switch to dark mode');
    btn.innerHTML = next === 'dark'
      ? `<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><path stroke-linecap="round" d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>`
      : `<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;
  }
}

/* ---- Mobile Nav Toggle ---- */
function initNavToggle() {
  const toggle = document.getElementById('nav-toggle');
  const nav    = document.getElementById('navbar-nav');
  if (!toggle || !nav) return;
  toggle.addEventListener('click', () => {
    const open = nav.classList.toggle('open');
    toggle.classList.toggle('open', open);
    toggle.setAttribute('aria-expanded', open);
  });
  // Close on outside click
  document.addEventListener('click', (e) => {
    if (!toggle.contains(e.target) && !nav.contains(e.target)) {
      nav.classList.remove('open');
      toggle.classList.remove('open');
    }
  });
}

/* ---- Toast Notifications ---- */
function showToast(msg, type = 'info', duration = 4000) {
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toast-container';
    document.body.appendChild(container);
  }
  const icons = {
    success: `<svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>`,
    error:   `<svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`,
    warning: `<svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5"><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
    info:    `<svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  };
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `<span style="flex-shrink:0;color:var(--color-${type === 'info' ? 'primary' : (type === 'success' ? 'safe' : (type === 'error' ? 'unsafe' : 'caution'))})">${icons[type] || icons.info}</span><span>${msg}</span>`;
  container.appendChild(toast);
  setTimeout(() => {
    toast.classList.add('fade-out');
    setTimeout(() => toast.remove(), 350);
  }, duration);
}

/* ---- Loading Overlay ---- */
const loadingMessages = [
  'Preparing your image\u2026',
  'Identifying possible ingredients\u2026',
  'Comparing with your health profile\u2026',
  'Checking for allergen conflicts\u2026',
  'Preparing your safety report\u2026'
];

let loadingMsgIndex = 0;
let loadingMsgTimer  = null;

function showLoading(initialMsg) {
  const overlay = document.getElementById('loading-overlay');
  const msgEl   = document.getElementById('loading-msg');
  if (!overlay) return;
  loadingMsgIndex = 0;
  if (msgEl) msgEl.textContent = initialMsg || loadingMessages[0];
  overlay.classList.add('active');
  loadingMsgTimer = setInterval(() => {
    loadingMsgIndex = (loadingMsgIndex + 1) % loadingMessages.length;
    if (msgEl) msgEl.textContent = loadingMessages[loadingMsgIndex];
  }, 2200);
}

function hideLoading() {
  const overlay = document.getElementById('loading-overlay');
  if (overlay) overlay.classList.remove('active');
  if (loadingMsgTimer) { clearInterval(loadingMsgTimer); loadingMsgTimer = null; }
}

/* ---- Image Upload Preview ---- */
function initImageUpload(inputId, previewContainerId, removeId) {
  const input     = document.getElementById(inputId);
  const container = document.getElementById(previewContainerId);
  const removeBtn = document.getElementById(removeId);
  const zone      = document.getElementById('upload-zone');
  if (!input || !container) return;

  function showPreview(file) {
    if (!file || !file.type.startsWith('image/')) {
      showToast('Please select a valid image file (JPG, PNG, WEBP)', 'error');
      return false;
    }
    if (file.size > 10 * 1024 * 1024) {
      showToast('Image must be under 10 MB', 'error');
      return false;
    }
    const reader = new FileReader();
    reader.onload = (e) => {
      container.innerHTML = `
        <div class="img-preview-wrap">
          <img src="${e.target.result}" alt="Food preview" id="food-preview-img">
          <button type="button" class="img-preview-remove" id="${removeId}" aria-label="Remove image">&times;</button>
        </div>`;
      document.getElementById(removeId)?.addEventListener('click', clearPreview);
      if (zone) zone.style.display = 'none';
    };
    reader.readAsDataURL(file);
    return true;
  }

  function clearPreview() {
    input.value = '';
    container.innerHTML = '';
    if (zone) zone.style.display = '';
    // Also clear camera-captured data
    const camDataInput = document.getElementById('camera_image_data');
    if (camDataInput) camDataInput.value = '';
    const camMeta = document.getElementById('camera_captured');
    if (camMeta) camMeta.value = '';
  }

  input.addEventListener('change', (e) => {
    const f = e.target.files[0];
    if (f) showPreview(f);
  });

  // Drag and drop
  if (zone) {
    ['dragenter','dragover'].forEach(evt => zone.addEventListener(evt, (e) => {
      e.preventDefault(); zone.classList.add('drag-over');
    }));
    ['dragleave','drop'].forEach(evt => zone.addEventListener(evt, (e) => {
      e.preventDefault(); zone.classList.remove('drag-over');
    }));
    zone.addEventListener('drop', (e) => {
      const f = e.dataTransfer.files[0];
      if (f) {
        const dt = new DataTransfer();
        dt.items.add(f);
        input.files = dt.files;
        showPreview(f);
      }
    });
  }

  // Expose clearPreview globally for camera use
  window.clearImagePreview = clearPreview;
}

/* ---- Allergy Row Builder ---- */
function addAllergyRow(name, severity) {
  const container = document.getElementById('allergy-container');
  if (!container) return;
  const row = document.createElement('div');
  row.className = 'allergy-row';
  row.style.cssText = 'display:grid;grid-template-columns:1.3fr 1.5fr auto;gap:10px;margin-bottom:10px;align-items:center;';
  const sevVal = severity || 'Moderate (Hives / Digestive distress)';
  row.innerHTML = `
    <input type="text" class="form-control" name="allergen_name[]" value="${escapeHtml(name || '')}" placeholder="Allergen name" autocomplete="off">
    <select class="form-control" name="allergen_severity[]">
      <option value="Mild (Minor discomfort)"${sevVal.includes('Mild') ? ' selected' : ''}>Mild — Minor discomfort</option>
      <option value="Moderate (Hives / Digestive distress)"${sevVal.includes('Moderate') ? ' selected' : ''}>Moderate — Hives / Digestive</option>
      <option value="Severe (Anaphylactic / Life-threatening)"${sevVal.includes('Severe') ? ' selected' : ''}>Severe — Anaphylactic / Life-threatening</option>
    </select>
    <button type="button" class="btn btn-sm" style="background:var(--sev-severe-bg);color:var(--sev-severe-text);padding:9px 12px;" 
      onclick="this.parentElement.remove()" aria-label="Remove allergen">&times;</button>`;
  container.appendChild(row);
}

function escapeHtml(str) {
  const d = document.createElement('div');
  d.appendChild(document.createTextNode(str));
  return d.innerHTML;
}

/* ---- Copy to Clipboard ---- */
function copyToClipboard(text, successMsg) {
  navigator.clipboard.writeText(text).then(() => {
    showToast(successMsg || 'Copied to clipboard!', 'success');
  }).catch(() => {
    showToast('Could not copy — please copy manually.', 'warning');
  });
}

/* ---- Confirm Dialog ---- */
function confirmAction(msg, onConfirm) {
  if (window.confirm(msg)) onConfirm();
}

/* ---- Expandable Sections ---- */
function initExpandables() {
  document.querySelectorAll('[data-expandable]').forEach(trigger => {
    trigger.addEventListener('click', () => {
      const target = document.getElementById(trigger.dataset.expandable);
      if (!target) return;
      const isOpen = !target.classList.contains('hidden');
      target.classList.toggle('hidden', isOpen);
      const icon = trigger.querySelector('.expand-icon');
      if (icon) icon.style.transform = isOpen ? 'rotate(0deg)' : 'rotate(180deg)';
    });
  });
}

/* ---- Active Nav Highlighting ---- */
function initActiveNav() {
  const path = window.location.pathname;
  document.querySelectorAll('.navbar-nav .nav-link').forEach(link => {
    const href = link.getAttribute('href');
    if (href && (path === href || (href !== '/' && path.startsWith(href)))) {
      link.classList.add('active');
    }
  });
}

/* ---- Init on DOM Ready ---- */
document.addEventListener('DOMContentLoaded', () => {
  initNavToggle();
  initActiveNav();
  initExpandables();

  // Flash messages auto-dismiss
  document.querySelectorAll('.alert[data-auto-dismiss]').forEach(el => {
    setTimeout(() => {
      el.style.transition = 'opacity 0.5s';
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 500);
    }, 5000);
  });
});
