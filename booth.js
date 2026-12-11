'use strict';

(() => {
  // Set an approved public BOOTH item URL here when the product is released.
  const itemUrls = {
    cut: '',
    script: '',
    subtitle: '',
  };

  for (const link of document.querySelectorAll('[data-booth]')) {
    let url;
    try {
      url = new URL(itemUrls[link.dataset.booth]);
    } catch {
      continue;
    }
    if (url.protocol !== 'https:' || url.port || url.username || url.password) continue;
    if (url.hostname !== 'booth.pm' && !url.hostname.endsWith('.booth.pm')) continue;
    if (!/^\/(?:ja\/|en\/)?items\/\d+\/?$/.test(url.pathname) || url.search || url.hash) continue;
    link.href = url.href;
    link.hidden = false;
  }
})();
