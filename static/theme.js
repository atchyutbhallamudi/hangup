// Chooses the light or dark colours. It runs before the page is drawn, so a dark page never flashes white.
{
  const system = matchMedia("(prefers-color-scheme: dark)");
  const show = () => {
    const theme = localStorage.getItem("theme") ?? (system.matches ? "dark" : "light");
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]:not([data-fixed])')?.setAttribute("content", theme === "dark" ? "#18212d" : "#ffffff");
  };
  show();
  system.addEventListener("change", show);
  addEventListener("storage", show); // changed in another tab
  addEventListener("theme", show); // changed with the button in the top bar
}
