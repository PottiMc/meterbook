import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { initI18n } from "./i18n";
import { installScrollAnchoring } from "./lib/scrollAnchor";
import "@fontsource-variable/inter/opsz.css";
import "./styles/index.css";

installScrollAnchoring();

// The active language is a lazy chunk: load it before the first render.
void initI18n().then(() => {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
