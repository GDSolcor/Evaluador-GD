/**
 * Evaluador GD en Cloudflare: este Worker corre el contenedor del Evaluador (Dockerfile de la raíz del repositorio)
 * y le pasa cada petición. No tiene dirección pública (workers_dev: false): solo lo llama la Ruta de desarrollo GD
 * por service binding (EVALUADOR_SERVICIO), con la identidad firmada con GD_PORTAL_SECRETO.
 *
 * Secretos (npx wrangler secret put <NOMBRE>): EVALUADOR_DB_URL (cadena «Session pooler» de Supabase)
 * y GD_PORTAL_SECRETO (el mismo que tiene la Ruta).
 */
import { Container, getContainer } from "@cloudflare/containers";

interface Env {
  EVALUADOR: DurableObjectNamespace<Evaluador>;
  EVALUADOR_DB_URL: string;
  GD_PORTAL_SECRETO: string;
  EVALUADOR_URL_PUBLICA?: string;
  VERSION?: { id: string };
}

export class Evaluador extends Container<Env> {
  defaultPort = 8765;
  // Se apaga tras 2 horas sin uso; la siguiente visita lo vuelve a encender (tarda unos segundos)
  sleepAfter = "2h";
  // Necesita salir a internet: Supabase, Microsoft Graph y las fuentes de datos públicas
  enableInternet = true;

  constructor(ctx: ConstructorParameters<typeof Container<Env>>[0], env: Env) {
    super(ctx, env);
    this.envVars = {
      EVALUADOR_DB_URL: env.EVALUADOR_DB_URL,
      GD_PORTAL_SECRETO: env.GD_PORTAL_SECRETO,
      EVALUADOR_URL_PUBLICA: env.EVALUADOR_URL_PUBLICA ?? "",
    };
  }

  override onStop(params: { exitCode: number; reason: string }) {
    console.log(`Evaluador GD (contenedor) se detuvo: código ${params.exitCode}, motivo ${params.reason}`);
  }

  override onError(error: unknown) {
    console.error("Evaluador GD (contenedor):", error);
    throw error;
  }

  override async fetch(req: Request): Promise<Response> {
    // El contenedor toma los secretos y la imagen solo al arrancar: si cambiaron (secretos nuevos o versión publicada
    // nueva), lo apaga para que arranque de nuevo con lo vigente
    const huella = await huellaSecretos(this.env);
    if ((await this.ctx.storage.get<string>("huella_secretos")) !== huella) {
      console.log("Evaluador GD: secretos o versión nuevos, se reinicia el contenedor");
      try {
        await this.destroy();
      } catch {
        // no estaba encendido
      }
      await this.ctx.storage.put("huella_secretos", huella);
    }
    // El primer arranque (descargar la imagen, conectar con Supabase y restaurar archivos) pasa de los 20 s que
    // espera la librería por defecto: se le dan hasta 3 minutos. Si ya está encendido, vuelve de inmediato.
    await this.startAndWaitForPorts({
      ports: 8765,
      cancellationOptions: { instanceGetTimeoutMS: 60_000, portReadyTimeoutMS: 180_000 },
    });
    return super.fetch(req);
  }
}

async function huellaSecretos(env: Env): Promise<string> {
  const datos = new TextEncoder().encode(`${env.EVALUADOR_DB_URL}\n${env.GD_PORTAL_SECRETO}\n${env.EVALUADOR_URL_PUBLICA ?? ""}\n${env.VERSION?.id ?? ""}`);
  const h = await crypto.subtle.digest("SHA-256", datos);
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export default {
  async fetch(req: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    if (!env.EVALUADOR_DB_URL || !env.GD_PORTAL_SECRETO) {
      return new Response("Evaluador GD sin configurar: faltan EVALUADOR_DB_URL o GD_PORTAL_SECRETO", { status: 503 });
    }
    // Una sola instancia: el Evaluador guarda sesiones y archivos en Postgres, pero conviene un solo proceso
    const contenedor = getContainer(env.EVALUADOR, "principal");
    const res = await contenedor.fetch(req);
    if (res.headers.get("X-Evaluador-Arranque") === "fallido") {
      // El Evaluador no arrancó: deja el error en el registro (wrangler tail evaluador-gd) y lo devuelve tal cual
      console.error(await res.clone().text());
      // Lo apaga para que la siguiente visita lo arranque de nuevo (con la última imagen) en vez de seguir en error
      ctx.waitUntil(contenedor.destroy().catch((e) => console.error("No se pudo apagar el contenedor:", e)));
    }
    return res;
  },
} satisfies ExportedHandler<Env>;
