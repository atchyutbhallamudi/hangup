// "Get the Android app": this page only has words and drawings, so there is little to do here.
import { languageMenu, readJson, setText, showLanguage, showOpenCode } from "/site.js";

const [site, words] = await Promise.all([readJson("/site.json"), readJson("/app/strings.json")]);

function draw(language) {
  showLanguage(language, site);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, words[language][element.dataset.text]);
}

draw(languageMenu(draw));

const { open_code: code } = await readJson("/api/health").catch(() => ({}));
showOpenCode(code);
if (code) setText(document.querySelector(".typed"), code); // the drawing of the app shows it too
