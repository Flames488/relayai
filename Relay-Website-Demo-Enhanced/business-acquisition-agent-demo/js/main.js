document.addEventListener("DOMContentLoaded", () => {
  const menu = document.getElementById("mobileMenu");
  const links = document.getElementById("navLinks");
  if (menu && links) menu.addEventListener("click", () => links.classList.toggle("open"));
  document.querySelectorAll('a[href^="#"]').forEach(link => {
    link.addEventListener("click", () => links?.classList.remove("open"));
  });
});