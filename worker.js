/**
 * Cloudflare Worker: server-side Cloudflare Turnstile verification.
 * Configure secrets:
 *   npx wrangler secret put TURNSTILE_SECRET_KEY
 * Set ALLOWED_ORIGIN to the exact GitHub Pages origin:
 *   https://gefest87908-ux.github.io
 */
const corsHeaders = origin => ({
  "Access-Control-Allow-Origin": origin,
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Vary": "Origin"
});

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    const allowedOrigin = env.ALLOWED_ORIGIN || "https://gefest87908-ux.github.io";
    if (origin !== allowedOrigin) return new Response("Forbidden", { status: 403 });
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(allowedOrigin) });
    }
    if (request.method !== "POST") {
      return Response.json({ success: false, error: "method_not_allowed" }, {
        status: 405, headers: corsHeaders(allowedOrigin)
      });
    }
    if (!env.TURNSTILE_SECRET_KEY) {
      return Response.json({ success: false, error: "server_not_configured" }, {
        status: 503, headers: corsHeaders(allowedOrigin)
      });
    }
    try {
      const body = await request.json();
      const token = typeof body.token === "string" ? body.token : "";
      if (!token || token.length > 2048) {
        return Response.json({ success: false, error: "missing_token" }, {
          status: 400, headers: corsHeaders(allowedOrigin)
        });
      }
      const form = new FormData();
      form.append("secret", env.TURNSTILE_SECRET_KEY);
      form.append("response", token);
      const ip = request.headers.get("CF-Connecting-IP");
      if (ip) form.append("remoteip", ip);
      const verification = await fetch(
        "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        { method: "POST", body: form }
      );
      const result = await verification.json();
      return Response.json({ success: result.success === true }, {
        status: result.success ? 200 : 400,
        headers: corsHeaders(allowedOrigin)
      });
    } catch {
      return Response.json({ success: false, error: "verification_error" }, {
        status: 400, headers: corsHeaders(allowedOrigin)
      });
    }
  }
};
