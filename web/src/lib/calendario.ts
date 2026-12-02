// Los tres tiempos de la preparación para El Niño 2026-2027. Lo usan «Qué viene en 2027» y «Cómo prepararnos»,
// para que las dos páginas digan siempre lo mismo.
export const CALENDARIO = [
  {
    id: "ahora", cuando: "Ahora (oct–dic 2026)", icono: "target", scene: "cal_ahora" as const,
    que: "El mar frente a Perú ya está muy caliente. Es la ventana para preparar: limpiar quebradas y drenes, revisar stock de pruebas y camas, mapear criaderos y a las familias sin agua por red.",
    alt: "Un calendario con el día de hoy marcado; una persona limpia una quebrada y aparecen cajas de suministros",
  },
  {
    id: "verano", cuando: "Verano (ene–mar 2027)", icono: "flood", scene: "cal_verano" as const,
    que: "Temporada de lluvias con el mar aún caliente: mayor riesgo de lluvias extremas, inundaciones y huaicos, y de dengue y leptospirosis después de cada lluvia. Alerta y respuesta.",
    alt: "Un calendario de verano con nube de lluvia fuerte, una casa con costales de arena y una baliza de alerta encendida",
  },
  {
    id: "otono", cuando: "Otoño (abr–jun 2027)", icono: "calendar", scene: "cal_otono" as const,
    que: "NOAA ve más probable que El Niño global vaya pasando a neutral, pero el pronóstico para el mar frente a Perú tiene mucha dispersión en esos meses. Vigilar y no bajar la guardia.",
    alt: "Un calendario de otoño con el sol saliendo tras una nube, un termómetro que baja y una lupa que vigila el río",
  },
];
