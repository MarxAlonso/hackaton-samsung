// Animaciones 3D (hechas con Blender, ver web/blender/). Sirven tanto para páginas Astro como para
// paneles que se dibujan con JavaScript. Se reproducen solo cuando están en pantalla y respetan
// «reducir movimiento» (se muestra la imagen fija y la persona decide si la reproduce).
import { icon } from "./icons";

export type SceneName =
  | "hero" | "ciudadano" | "autoridad" | "plan" | "impacto" | "nino2027" | "modelo"
  | "riesgo_alto" | "riesgo_medio" | "riesgo_bajo" | "casos" | "accion"
  | "simulador" | "lluvias" | "establecimientos" | "analisis"
  | "eda" | "lepto" | "dengue_casa" | "ira" | "calor" | "alertas" | "comunidad" | "asistente"
  | "agua_red" | "suministros" | "ajuste" | "cult_arroz" | "cult_mango" | "cult_banano" | "cult_frutales"
  | "cult_transporte" | "cult_poblacion" | "cult_agroexp" | "desconocido"
  | "cal_ahora" | "cal_verano" | "cal_otono" | "mar_serie" | "noaa_enfen" | "escala" | "techo" | "mochila" | "salud" | "limpieza" | "preparacion";

export function sceneSize(name: string): [number, number] {
  if (name === "hero" || name === "preparacion") return name === "hero" ? [1280, 800] : [800, 600];
  if (name.startsWith("riesgo_") || name.startsWith("cult_") || name.startsWith("cal_") || ["casos", "accion", "eda", "lepto", "dengue_casa", "ira", "calor", "alertas", "comunidad", "asistente", "agua_red", "suministros", "ajuste", "desconocido", "mar_serie", "noaa_enfen", "escala", "techo", "mochila", "salud", "limpieza"].includes(name)) return [600, 400];
  return [800, 600];
}

/** HTML de una animación. `alt` describe lo que se ve, para quien no puede verlo. */
export function sceneHtml(name: SceneName, alt: string, cls = "", eager = false) {
  const [w, h] = sceneSize(name);
  return `<div class="scene3d ${cls}" data-scene="${name}" style="aspect-ratio:${w}/${h}">
    <video muted loop playsinline preload="${eager ? "auto" : "none"}" poster="/media/${name}.webp" width="${w}" height="${h}" role="img" aria-label="${alt}">
      <source src="/media/${name}.webm" type="video/webm" /><source src="/media/${name}.mp4" type="video/mp4" />
    </video>
    <button type="button" class="scene-btn no-print" aria-pressed="false" aria-label="Pausar la animación" title="Pausar o reproducir">
      <span class="i-pause" aria-hidden="true"></span><span class="i-play" aria-hidden="true">${icon("arrowRight", 14)}</span>
    </button>
  </div>`;
}

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
let io: IntersectionObserver | null = null;

/** Activa las animaciones que todavía no se activaron dentro de `root`. */
export function initScenes(root: ParentNode = document) {
  root.querySelectorAll<HTMLElement>(".scene3d:not([data-ready])").forEach((box) => {
    box.dataset.ready = "1";
    const video = box.querySelector("video")!, btn = box.querySelector<HTMLButtonElement>(".scene-btn")!;
    let wanted = !still(), visible = false;
    const sync = () => {
      if (wanted && visible) video.play().catch(() => {});
      else video.pause();
      box.classList.toggle("paused", !wanted);
      btn.setAttribute("aria-pressed", String(!wanted));
      btn.setAttribute("aria-label", wanted ? "Pausar la animación" : "Reproducir la animación");
    };
    btn.addEventListener("click", () => { wanted = !wanted; sync(); });
    box.addEventListener("scene-visible", (e) => { visible = (e as CustomEvent<boolean>).detail; sync(); });
    io ??= new IntersectionObserver((entries) => {
      for (const en of entries) en.target.dispatchEvent(new CustomEvent("scene-visible", { detail: en.isIntersecting }));
    }, { threshold: 0.15 });
    io.observe(box);
  });
}
