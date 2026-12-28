// "Get the Android app": this page only has words and drawings, so there is little to do here.
import { languageMenu, readJson, setText, showLanguage } from "/site.js";

const [site, words] = await Promise.all([readJson("/site.json"), readJson("/app/strings.json")]);

function draw(language) {
  showLanguage(language, site);
  for (const element of document.querySelectorAll("[data-text]")) setText(element, words[language][element.dataset.text]);
}

draw(languageMenu(draw));
