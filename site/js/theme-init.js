// Se ejecuta antes de pintar para evitar el parpadeo del tema.
try {
  var s = JSON.parse(localStorage.getItem("atlas:settings") || "{}");
  if (s.theme === "light" || s.theme === "dark") document.documentElement.dataset.theme = s.theme;
  if (s.density) document.documentElement.dataset.density = s.density;
} catch (e) { /* sin almacenamiento */ }
