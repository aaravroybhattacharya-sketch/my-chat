(() => {
  const year = document.getElementById('year');
  if (year) year.textContent = new Date().getFullYear();

  const menuButton = document.querySelector('.menu-toggle');
  const mobileMenu = document.querySelector('.mobile-menu');
  if (menuButton && mobileMenu) {
    menuButton.addEventListener('click', () => {
      const isExpanded = menuButton.getAttribute('aria-expanded') === 'true';
      menuButton.setAttribute('aria-expanded', String(!isExpanded));
      menuButton.setAttribute('aria-label', isExpanded ? 'Open navigation' : 'Close navigation');
      mobileMenu.hidden = isExpanded;
    });
    mobileMenu.querySelectorAll('a').forEach(link => link.addEventListener('click', () => {
      mobileMenu.hidden = true;
      menuButton.setAttribute('aria-expanded', 'false');
      menuButton.setAttribute('aria-label', 'Open navigation');
    }));
  }

  // The download CTA activates automatically after the compiled installer is
  // uploaded to /downloads/MyChatSetup.exe on the website host.
  const installerPath = 'downloads/MyChatSetup.exe';
  const buttons = document.querySelectorAll('.download-button');
  const status = document.querySelector('.download-status');

  fetch(installerPath, { method: 'HEAD', cache: 'no-store' })
    .then(response => {
      if (!response.ok) throw new Error('Installer not available');
      buttons.forEach(button => {
        button.classList.remove('is-pending');
        button.removeAttribute('aria-disabled');
        button.removeAttribute('tabindex');
        const label = button.querySelector('.download-label');
        if (label) label.textContent = 'Download for Windows';
        button.setAttribute('download', 'MyChatSetup.exe');
      });
      if (status) status.textContent = 'Windows 10/11 · 64-bit · MyChatSetup.exe';
    })
    .catch(() => {
      buttons.forEach(button => {
        button.classList.add('is-pending');
        button.setAttribute('aria-disabled', 'true');
        button.setAttribute('tabindex', '-1');
        button.addEventListener('click', event => event.preventDefault());
        const label = button.querySelector('.download-label');
        if (label) label.textContent = 'Windows installer coming soon';
      });
      if (status) status.textContent = 'Windows 10/11 · 64-bit · Installer not published yet';
    });
})();
