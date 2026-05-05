# AGENTS

- Este proyecto procesa facturas electronicas DIAN.
- La fuente principal de datos es el XML, no el PDF.
- Nunca duplicar facturas.
- CUFE es la llave principal de deduplicacion.
- Si no hay CUFE, usar `hash_xml` y llave alternativa.
- `message_id` controla correos, no facturas.
- `sha256` controla adjuntos, no facturas.
- Toda nueva funcionalidad debe tener pruebas.
- No quemar credenciales.
- No cambiar rutas de Windows sin actualizar `README.md`.
- No eliminar archivos originales.
- Mantener compatibilidad con Windows.
- El modo `--local-folder` debe seguir funcionando siempre para pruebas.

