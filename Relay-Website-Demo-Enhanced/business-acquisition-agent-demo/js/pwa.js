// Relay PWA: install prompt + service worker registration.
(() => {
  let deferredPrompt = null;
  const installButton = document.getElementById("installApp");
  const isStandalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  if (isStandalone && installButton) installButton.hidden = true;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault(); deferredPrompt = event;
    if (installButton) installButton.hidden = false;
  });
  installButton?.addEventListener("click", async () => {
    if (!deferredPrompt) {
      const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
      const message = isIOS ? "To install: tap Share, then Add to Home Screen." : "If install is unavailable, open your browser menu and choose Install app or Add to Home screen.";
      const toast = document.getElementById("toast");
      if (toast) { toast.textContent = message; toast.classList.add("show"); setTimeout(() => toast.classList.remove("show"), 4200); }
      return;
    }
    deferredPrompt.prompt();
    await deferredPrompt.userChoice;
    deferredPrompt = null;
  });
  window.addEventListener("appinstalled", () => {
    if (installButton) installButton.hidden = true;
    const toast = document.getElementById("toast");
    if (toast) { toast.textContent = "Relay installed successfully."; toast.classList.add("show"); setTimeout(() => toast.classList.remove("show"), 2600); }
  });
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
    window.addEventListener("load", () => navigator.serviceWorker.register("./sw.js").catch(() => {}));
  }
})();
