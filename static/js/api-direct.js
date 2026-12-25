/* Direct-mode replacement for api.js used only when building the standalone
 * root index.html. The server-backed api.js stays available for local use. */
export { directApi as api } from "./direct-engine.js";
