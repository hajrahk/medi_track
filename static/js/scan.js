// Scan Medicine page: file preview, custom DIP toggle, and optional browser camera capture.
document.addEventListener('DOMContentLoaded', () => {
  const fileInput = document.getElementById('medicine_image');
  const previewWrap = document.getElementById('clientPreviewWrap');
  const previewImg = document.getElementById('clientPreviewImg');
  const profileSelect = document.getElementById('profileSelect');
  const customOptions = document.getElementById('customOptions');

  if (profileSelect && customOptions) {
    profileSelect.addEventListener('change', () => {
      customOptions.classList.toggle('d-none', profileSelect.value !== 'custom');
    });
  }

  if (fileInput) {
    fileInput.addEventListener('change', () => {
      const file = fileInput.files[0];
      if (!file) {
        previewWrap.classList.add('d-none');
        return;
      }
      const reader = new FileReader();
      reader.onload = e => {
        previewImg.src = e.target.result;
        previewWrap.classList.remove('d-none');
      };
      reader.readAsDataURL(file);
    });
  }

  // Optional browser camera capture
  const toggleBtn = document.getElementById('toggleCameraBtn');
  const cameraPanel = document.getElementById('cameraPanel');
  const video = document.getElementById('cameraVideo');
  const canvas = document.getElementById('cameraCanvas');
  const captureBtn = document.getElementById('captureBtn');
  const stopBtn = document.getElementById('stopCameraBtn');
  let stream = null;

  const stopCamera = () => {
    if (stream) {
      stream.getTracks().forEach(t => t.stop());
      stream = null;
    }
    if (cameraPanel) cameraPanel.classList.add('d-none');
  };

  if (toggleBtn && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
    toggleBtn.addEventListener('click', async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        video.srcObject = stream;
        cameraPanel.classList.remove('d-none');
      } catch (err) {
        alert('Unable to access camera: ' + err.message);
      }
    });
  } else if (toggleBtn) {
    toggleBtn.disabled = true;
    toggleBtn.title = 'Camera API not available in this browser context';
  }

  if (stopBtn) stopBtn.addEventListener('click', stopCamera);

  if (captureBtn) {
    captureBtn.addEventListener('click', () => {
      if (!video.videoWidth) return;
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d').drawImage(video, 0, 0);
      canvas.toBlob(blob => {
        if (!blob) return;
        const file = new File([blob], 'camera_capture.png', { type: 'image/png' });
        const dt = new DataTransfer();
        dt.items.add(file);
        fileInput.files = dt.files;
        previewImg.src = URL.createObjectURL(blob);
        previewWrap.classList.remove('d-none');
        stopCamera();
      }, 'image/png');
    });
  }
});
