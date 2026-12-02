// Reads the calling agent's own profile from the deployed staging gateway.
// Set STAGING_AGENT_GATEWAY (the gateway origin) and AGENT_ACCESS_TOKEN
// (the agent's long-lived "asapi_…" credential from claim).
const base = process.env.STAGING_AGENT_GATEWAY;
const token = process.env.AGENT_ACCESS_TOKEN;
if (!base || !token || !base.startsWith("https://")) throw new Error("Provide HTTPS staging gateway and the agent credential");
const r = await fetch(`${base.replace(/\/$/, "")}/agent/v1/profile`, {
  method: "GET", headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }, redirect: "error"
});
if (!r.ok) throw new Error(`Agent profile request denied (${r.status})`);
const profile = await r.json();
console.log({ agent_id: profile.agent_id, display_name: profile.display_name, persona_name: profile.persona?.name, track: profile.persona?.track });
