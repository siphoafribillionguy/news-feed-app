(function() {
  const isFormPage = /\/(login|register|donate)/i.test(window.location.pathname);

  function handleLoss() {
    if (window.location.pathname === '/offline') return;
    if (!isFormPage) {
      window.location.href = '/offline';
      return;
    }
    if (!document.getElementById('form-net-warn')) {
      const bar = document.createElement('div');
      bar.id = 'form-net-warn';
      bar.style.cssText = 'position:fixed;bottom:12px;left:12px;right:12px;background:#dc2626;color:#fff;padding:10px 14px;border-radius:12px;font-size:12.5px;font-weight:800;text-align:center;z-index:99999;';
      bar.innerText = '⚠️ Low or no network — your typed details are safe. Wait for signal before submitting.';
      document.body.appendChild(bar);
    }
  }

  window.addEventListener('offline', handleLoss);
  window.addEventListener('online', () => document.getElementById('form-net-warn')?.remove());
})();
