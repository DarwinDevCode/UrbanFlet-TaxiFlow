import { AuthProvider, aplicarDensidadInicial, aplicarSidebarTonoInicial, aplicarTamanoTextoInicial, aplicarTemaInicial, configureApiClient } from "@urbanflet/shared-ui";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";

configureApiClient(import.meta.env.VITE_API_URL ?? "http://localhost:8000");
aplicarTemaInicial();
aplicarTamanoTextoInicial();
aplicarDensidadInicial();
aplicarSidebarTonoInicial();

// Si se publica una versión nueva con el portal abierto, los archivos de las
// pantallas aún no abiertas cambian de nombre: se recarga para obtenerlos.
window.addEventListener("vite:preloadError", () => window.location.reload());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <App />
    </AuthProvider>
  </StrictMode>,
);
