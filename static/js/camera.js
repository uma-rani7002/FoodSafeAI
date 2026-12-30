/* ============================================================
   FoodSafeAI — Camera Module
   Uses browser MediaDevices API — no server video streaming.
   Only the captured still frame is sent for analysis.
   ============================================================ */

'use strict';

const Camera = (() => {
  let stream = null;
  let videoEl = null;
  let canvasEl = null;

  /* --- Open Camera --- */
  async function open() {
    const modal = document.getElementById('camera-modal');
    if (!modal) return;

    videoEl  = document.getElementById('camera-video');
    canvasEl = document.getElementById('camera-canvas');

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showCameraError('Your browser does not support camera access. Please use the file upload option.');
      return;
    }

    // Show modal first so the video element is visible
    modal.classList.add('active');

    // Hide captured preview, show video
    _showPhase('video');

    try {
      // Prefer rear camera on mobile, fall back to any camera
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false
      });
      videoEl.srcObject = stream;
      videoEl.play();
    } catch (err) {
      let msg = 'Could not access camera.';
      if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
        msg = 'Camera permission was denied. Please allow camera access in your browser settings and try again.';
      } else if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
        msg = 'No camera found on this device. Please use the file upload option.';
      } else if (err.name === 'NotReadableError') {
        msg = 'Camera is in use by another application. Please close other apps and try again.';
      }
      showCameraError(msg);
      close();
    }
  }

  /* --- Capture Photo --- */
  function capture() {
    if (!videoEl || !canvasEl || !stream) return;

    const w = videoEl.videoWidth  || 640;
    const h = videoEl.videoHeight || 480;
    canvasEl.width  = w;
    canvasEl.height = h;

    const ctx = canvasEl.getContext('2d');
    ctx.drawImage(videoEl, 0, 0, w, h);

    const dataURL = canvasEl.toDataURL('image/jpeg', 0.92);

    // Render captured preview
    const preview = document.getElementById('camera-captured-preview');
    if (preview) {
      preview.src = dataURL;
      preview.style.display = 'block';
    }

    // Store data URL in hidden input for form submission
    const dataInput = document.getElementById('camera_image_data');
    if (dataInput) dataInput.value = dataURL;

    const capturedFlag = document.getElementById('camera_captured');
    if (capturedFlag) capturedFlag.value = '1';

    // Stop the video stream immediately after capture
    _stopStream();
    _showPhase('captured');
  }

  /* --- Retake --- */
  function retake() {
    // Clear previous capture
    const dataInput = document.getElementById('camera_image_data');
    if (dataInput) dataInput.value = '';
    const capturedFlag = document.getElementById('camera_captured');
    if (capturedFlag) capturedFlag.value = '';

    const preview = document.getElementById('camera-captured-preview');
    if (preview) { preview.src = ''; preview.style.display = 'none'; }

    // Re-open stream
    open();
  }

  /* --- Use Photo --- */
  function usePhoto() {
    const dataInput = document.getElementById('camera_image_data');
    const dataURL   = dataInput ? dataInput.value : '';
    if (!dataURL) { showToast('No photo captured. Please try again.', 'error'); return; }

    // Show preview in the main upload area
    const previewContainer = document.getElementById('image-preview-container');
    const uploadZone       = document.getElementById('upload-zone');
    if (previewContainer) {
      previewContainer.innerHTML = `
        <div class="img-preview-wrap">
          <img src="${dataURL}" alt="Captured food photo" style="max-height:240px;border-radius:var(--radius-md);">
          <button type="button" class="img-preview-remove" onclick="Camera.cancelPhoto()" aria-label="Remove photo">&times;</button>
        </div>
        <p style="font-size:12px;color:var(--color-text-muted);margin-top:8px;text-align:center;">
          <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="vertical-align:middle;margin-right:4px;"><path d="M23 19a2 2 0 01-2 2H3a2 2 0 01-2-2V8a2 2 0 012-2h4l2-3h6l2 3h4a2 2 0 012 2z"/><circle cx="12" cy="13" r="4"/></svg>
          Camera photo captured
        </p>`;
    }
    if (uploadZone) uploadZone.style.display = 'none';

    close();
    showToast('Photo captured — ready to analyze.', 'success');
  }

  /* --- Cancel / Close --- */
  function close() {
    _stopStream();
    const modal = document.getElementById('camera-modal');
    if (modal) modal.classList.remove('active');
    _showPhase('idle');
  }

  /* --- Cancel Photo (remove from main form) --- */
  function cancelPhoto() {
    const dataInput = document.getElementById('camera_image_data');
    if (dataInput) dataInput.value = '';
    const capturedFlag = document.getElementById('camera_captured');
    if (capturedFlag) capturedFlag.value = '';

    const previewContainer = document.getElementById('image-preview-container');
    if (previewContainer) previewContainer.innerHTML = '';

    const uploadZone = document.getElementById('upload-zone');
    if (uploadZone) uploadZone.style.display = '';

    // Also clear file input
    const fileInput = document.getElementById('image-file-input');
    if (fileInput) fileInput.value = '';

    showToast('Photo removed.', 'info');
  }

  /* --- Internal helpers --- */
  function _stopStream() {
    if (stream) {
      stream.getTracks().forEach(track => track.stop());
      stream = null;
    }
    if (videoEl) { videoEl.srcObject = null; }
  }

  function _showPhase(phase) {
    const videoPhase    = document.getElementById('camera-phase-video');
    const capturedPhase = document.getElementById('camera-phase-captured');
    if (!videoPhase || !capturedPhase) return;
    if (phase === 'video') {
      videoPhase.style.display = '';
      capturedPhase.style.display = 'none';
    } else if (phase === 'captured') {
      videoPhase.style.display = 'none';
      capturedPhase.style.display = '';
    } else {
      videoPhase.style.display = 'none';
      capturedPhase.style.display = 'none';
    }
  }

  function showCameraError(msg) {
    const errEl = document.getElementById('camera-error-msg');
    if (errEl) { errEl.textContent = msg; errEl.style.display = ''; }
    else        { showToast(msg, 'error', 7000); }
  }

  // Stop camera when page is unloaded / navigated away
  window.addEventListener('beforeunload', _stopStream);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) _stopStream();
  });

  return { open, capture, retake, usePhoto, close, cancelPhoto };
})();
